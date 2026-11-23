"""Mode texte : la réponse enregistrée de l'élève, transcrite par un modèle de transcription (cf. demande explicite du
user) avant d'aller au prof comme une réponse écrite."""

import json
import logging
import re

from google import genai
from google.genai import types

from app.config import GEMINI_API_KEY
from app.revision_agent.config import SPELLING_MODEL, TRANSCRIBE_MODEL
from app.revision_agent.phonetics import PHONETIC_CONVENTION
from app.revision_agent.translate import count_response

log = logging.getLogger("revision_agent.transcribe")

_client: genai.Client | None = None
# L'hébreu imposé : en détection automatique, la voix d'un débutant est transcrite en français, voire dans une langue
# au hasard (vérifié) ; une phrase dite en français reste transcrite en français.
CONFIG = types.GenerateContentConfig(audio_transcription_config=types.AudioTranscriptionConfig(language_codes=["he-IL"]))

# Un mot hébreu qui se prononce comme son cousin arabe est parfois écrit en arabe (« يوم » pour « יום », vérifié), et
# le prof ne répond alors plus rien : chaque lettre arabe est remplacée par la lettre hébraïque correspondante, en
# forme finale en fin de mot.
ARABIC_TO_HEBREW = str.maketrans({
    "ا": "א", "أ": "א", "إ": "א", "آ": "א", "ء": "א", "ب": "ב", "ت": "ת", "ث": "ת", "ج": "ג", "ح": "ח", "خ": "כ",
    "د": "ד", "ذ": "ז", "ر": "ר", "ز": "ז", "س": "ס", "ش": "ש", "ص": "צ", "ض": "צ", "ط": "ט", "ظ": "ט", "ع": "ע",
    "غ": "ג", "ف": "פ", "ق": "ק", "ك": "כ", "ل": "ל", "م": "מ", "ن": "נ", "ه": "ה", "ة": "ה", "و": "ו", "ؤ": "ו",
    "ي": "י", "ى": "י", "ئ": "י",
})
ARABIC = re.compile("[\\u0600-\\u06FF]")  # alphabet arabe
FINAL_FORMS = {"כ": "ך", "מ": "ם", "נ": "ן", "פ": "ף", "צ": "ץ"}

# La transcription a souvent la bonne prononciation mais pas la bonne orthographe (« הם תסים לפריז » pour « הם טסים
# לפריז ») : elle est relue d'après le contexte, ce que le prof vient de dire (cf. demande explicite du user). Filet de
# sécurité : un mot corrigé n'est gardé que s'il se prononce comme celui de la transcription (même clé sonore, cf.
# sound_key) ; sinon, le mot transcrit reste. Les fautes de l'élève (accord, mot, forme) restent ainsi pour le prof.
SPELLING_PROMPT = """Voici la transcription automatique de la réponse orale d'un élève débutant en hébreu, et ce que
son professeur venait de lui dire (« Le professeur »), le texte qu'il devait lire à voix haute (« Texte à lire ») ou le
passage du texte qui contient la réponse à la question qu'on lui a posée (« Extrait du texte »).
La prononciation transcrite est juste, mais l'orthographe est parfois fausse : une lettre remplacée par une autre qui
se prononce pareil (ט/ת, כ/ח/ק, ס/שׂ, א/ע/ה, ב/ו), ou une lettre muette en trop ou en moins (א, ה, ע, ו, י).
Corrige uniquement ces fautes d'orthographe, en t'aidant du contexte pour reconnaître le mot que l'élève a prononcé
(« הם תסים לפריז » → « הם טסים לפריז »). Ne change jamais la prononciation d'un mot : ne corrige ni la grammaire, ni
l'accord, ni le choix des mots, ni leur ordre, même s'ils sont faux, car son professeur doit corriger ses fautes. Il a
pu lire autrement que le texte : ne remplace jamais un de ses mots par celui du texte s'il ne se prononce pas pareil
(« שלושה » reste « שלושה » quand le texte dit « שלוש »). Ne touche ni à la ponctuation ni aux mots en lettres latines.
Sans nikkoud.
Réponds uniquement par la transcription, corrigée ou telle quelle, sans guillemets ni commentaire."""
# Clé sonore d'un mot : les lettres qui se prononcent pareil confondues, les formes finales ramenées aux autres ; un
# א, un ה ou un ע en fin de mot font le son « a » (גר / גרה, חמש / חמישה se prononcent autrement), ailleurs ils sont
# muets et supprimés. ו et י restent : ils portent des voyelles (לומד / למד).
SAME_SOUND = str.maketrans({"ט": "ת", "ח": "כ", "ך": "כ", "ק": "כ", "ס": "ש", "ם": "מ", "ן": "נ", "ף": "פ",
                            "ץ": "צ"})
FINAL_A = re.compile("[אהע]$")
SILENT = re.compile("[אהע]")
NOT_HEBREW = re.compile("[^א-ת]")
WORD_PARTS = re.compile(r"^(\W*)(.*?)(\W*)$")  # ponctuation avant, mot, ponctuation après

# Lecture, « double route voyelle » (cf. demande explicite du user) : la transcription hébraïque n'a pas de voyelles
# (« lamad » et « lomed » s'écrivent למד) ; un modèle Flash écoute aussi l'audio et l'écrit en lettres latines, voyelles
# comprises, avec la convention de la prononciation attendue (cf. phonetics.py). Il ne reçoit pas le texte à lire : il
# entendrait ce qu'il s'attend à entendre.
PHONETIC_PROMPT = f"""Tu entends un élève débutant lire de l'hébreu à voix haute. Écris en lettres latines exactement
ce qu'il prononce, voyelles comprises, même si c'est faux : ne corrige rien, ne devine pas le mot qu'il voulait lire,
n'ajoute rien. Ce qui n'est pas audible ne s'écrit pas.
{PHONETIC_CONVENTION}
Réponds uniquement par la transcription, sans guillemets ni commentaire."""

PHONETIC_THINKING = {"gemini-3.8-flash": "low"}

# Malgré l'hébreu imposé, la transcription sort parfois en lettres latines (« Hana gera Tel Aviv. », vérifié) ; la
# relecture ne peut alors rien garder (aucune lettre hébraïque à comparer, cf. same_sound). L'élève voit sa réponse en
# hébreu, seule la phonétique est en lettres latines (cf. demande explicite du user) : elle est d'abord réécrite en
# lettres hébraïques, telle que prononcée.
SCRIPT_PROMPT = """Voici la transcription automatique de la réponse orale d'un élève débutant en hébreu. Les mots
hébreux y sont écrits en lettres latines : réécris-les tous en lettres hébraïques, noms propres compris (Tel Aviv,
Hana, David), avec l'orthographe hébraïque usuelle du mot prononcé, sans nikkoud (« Hana gera Tel Aviv. » → « חנה גרה תל אביב. »). Ne corrige rien : ni la grammaire, ni
l'accord, ni le choix des mots, ni leur ordre, n'ajoute ni ne retire aucun mot, et ne traduis jamais. Garde la
ponctuation. Les mots français restent tels quels ; une phrase en français reste entièrement identique, noms propres
compris (« Ils habitent à Tel Aviv. » reste « Ils habitent à Tel Aviv. »).
Un préfixe collé par un tiret s'écrit collé au mot, sans tiret (« le-Israel » → « לישראל »).
Réponds uniquement par la transcription réécrite, sans guillemets ni commentaire."""
HEBREW_LETTER = re.compile("[א-ת]")
LATIN_LETTER = re.compile("[A-Za-zÀ-ÿ]")
# Le modèle supprime parfois le français d'une question mêlée d'hébreu, ou la traduit (« Comment tu dirais je n'ai pas
# froid ? Lo karli ou ein karli ? » → « Lo karli. », vérifié), et le tri la prend alors pour un essai (cf. demande
# explicite du user) : une réécriture qui n'a pas à peu près autant de mots est redemandée une fois, puis écartée (la
# transcription reste en lettres latines).
SCRIPT_WORDS_SLACK = 0.2  # écart de mots toléré (un nom composé écrit autrement…), au moins un mot
SCRIPT_RETRIES = 1


# Une phrase en français (une question au prof) ne passe pas par la réécriture : le modèle y traduit le français qu'il
# cite (« comment on dirait je n'ai pas froid ? » → « … אני לא קר ? », vérifié) ou répond à la question. Elle est
# reconnue à FRENCH_MIN de ces mots, qu'aucun mot hébreu transcrit ne donne (pas « et », את, ni « en », אין, ni « le »,
# « la », ל, לה).
FRENCH_WORDS = {"je", "j'ai", "tu", "il", "elle", "on", "nous", "vous", "ils", "elles", "ne", "n'ai", "n'est", "pas",
                "que", "qu'on", "qu'il", "est-ce", "c'est", "comment", "pourquoi", "quoi", "quel", "quelle", "dit",
                "dire", "dis", "dirais", "dirait", "peut", "peux", "faut", "mot", "phrase", "hébreu", "français",
                "veut", "dans", "pour", "avec", "une", "des", "les", "du", "est", "sais", "comprends", "répéter"}
FRENCH_MIN = 2


def french_words(text: str) -> int:
    return sum(word in FRENCH_WORDS for word in re.findall(r"[a-zà-ÿ][a-zà-ÿ'-]*", text.lower().replace("’", "'")))


# Imposé en hébreu (cf. CONFIG), Transcribe traduit parfois en hébreu une phrase dite en français (« je ne comprends
# pas, je pense qu'il faudrait le mettre au féminin… » → « אני לא מבין פשוט, אני חושב שהיה צריך שזה יהיה בנקבה… »,
# vérifié) : la question au prof passe alors pour une réponse (cf. demande explicite du user). Un modèle Flash-Lite écoute
# la même réponse, en même temps : s'il l'entend en français, sa transcription remplace celle de Transcribe ; seulement
# si elle a au moins FRENCH_MIN mots français (il prend parfois une courte phrase hébraïque pour du français : « לא, לא
# קר לי » → « Lo, lo karli », vérifié).
LANGUAGE_PROMPT = """Tu entends la réponse enregistrée d'un élève francophone qui apprend l'hébreu. Soit il répond à
l'exercice en hébreu, soit il parle à son professeur en français (une question, une remarque), en citant parfois des
mots hébreux.
- langue : « fr » s'il parle surtout français, « he » s'il parle hébreu (même avec un mot français isolé) ;
- transcription : seulement si langue est « fr » : ce qu'il dit, mot pour mot, sans rien corriger ni traduire, les mots
  français en français, les mots hébreux en lettres hébraïques sans nikkoud ; vide si langue est « he »."""
LANGUAGE_SCHEMA = {"type": "OBJECT",
                   "properties": {"langue": {"type": "STRING", "enum": ["fr", "he"]},
                                  "transcription": {"type": "STRING"}},
                   "required": ["langue", "transcription"]}


async def spoken_french(wav: bytes) -> str:
    """La réponse enregistrée, transcrite, si l'élève a parlé français (cf. LANGUAGE_PROMPT) ; vide sinon, ou si
    l'appel échoue."""
    global _client
    _client = _client or genai.Client(api_key=GEMINI_API_KEY)
    try:
        response = await _client.aio.models.generate_content(
            model=SPELLING_MODEL, contents=[types.Part.from_bytes(data=wav, mime_type="audio/wav")],
            config=types.GenerateContentConfig(
                system_instruction=LANGUAGE_PROMPT, temperature=0,
                thinking_config=types.ThinkingConfig(thinking_level="minimal"),
                response_mime_type="application/json", response_schema=LANGUAGE_SCHEMA,
            ),
        )
        count_response("Langue de la réponse", SPELLING_MODEL, response)
        result = json.loads(response.text or "{}")
    except Exception:
        log.exception("langue de la réponse impossible à reconnaître")
        return ""
    text = str(result.get("transcription") or "").strip()
    if result.get("langue") != "fr" or french_words(text) < FRENCH_MIN:
        return ""
    return hebraized(text)


def same_length(text: str, written: str) -> bool:
    before, after = len(text.split()), len(written.split())
    return abs(before - after) <= max(1, round(before * SCRIPT_WORDS_SLACK))


def hebraized(text: str) -> str:
    if not ARABIC.search(text):
        return text
    words = [word.translate(ARABIC_TO_HEBREW) if ARABIC.search(word) else word for word in text.split(" ")]
    words = [re.sub(r"[כמנפצ](?=[^א-ת]*$)", lambda m: FINAL_FORMS[m.group()], word) if word else word
             for word in words]
    result = re.sub(ARABIC, "", " ".join(words))
    log.info("lettres arabes dans la transcription : %s → %s", text, result)
    return result


def sound_key(text: str) -> str:
    return "".join(SILENT.sub("", FINAL_A.sub("a", NOT_HEBREW.sub("", word).translate(SAME_SOUND)))
                   for word in text.split())


def same_sound(heard: str, spelled: str) -> str:
    """La transcription relue, mot à mot : chaque mot corrigé qui ne se prononce pas comme le mot transcrit est remis
    tel qu'il était transcrit ; découpée autrement, la relecture n'est gardée que si le tout se prononce pareil."""
    words, respelled_words = heard.split(), spelled.split()
    if len(words) != len(respelled_words):
        return spelled if sound_key(spelled) == sound_key(heard) else heard

    def kept(old: str, new: str) -> str:
        # La ponctuation de la transcription reste.
        before, _, after = WORD_PARTS.match(old).groups()
        return before + WORD_PARTS.match(new).group(2) + after if sound_key(new) == sound_key(old) else old

    return " ".join(kept(old, new) for old, new in zip(words, respelled_words))


# Ce qu'est le contexte de la relecture (cf. TeacherSession.spelling_label) : ce que le prof vient de dire, ou, en
# lecture, le texte que l'élève lit (cf. demande explicite du user).
TEACHER_CONTEXT = "Le professeur"
TEXT_CONTEXT = "Texte à lire"
EXCERPT_CONTEXT = "Extrait du texte"  # compréhension : le passage qui contient la réponse (cf. ComprehensionSession)


def spelling_request(text: str, context: str, label: str = TEACHER_CONTEXT) -> str:
    """Le message de la relecture de l'orthographe (cf. respelled, et le schéma de chaque tâche)."""
    return f"{label} : {context or '(rien)'}\nTranscription : {text}"


async def respelled(text: str, context: str, label: str = TEACHER_CONTEXT) -> str:
    """L'orthographe de la transcription relue d'après le contexte, sa prononciation inchangée (cf. SPELLING_PROMPT) ;
    telle quelle si la relecture échoue."""
    global _client
    _client = _client or genai.Client(api_key=GEMINI_API_KEY)
    try:
        response = await _client.aio.models.generate_content(
            model=SPELLING_MODEL, contents=spelling_request(text, context, label),
            config=types.GenerateContentConfig(
                system_instruction=SPELLING_PROMPT, temperature=0,
                thinking_config=types.ThinkingConfig(thinking_level="minimal"),
            ),
        )
    except Exception:
        log.exception("relecture de l'orthographe impossible : %s", text)
        return text
    count_response("Relecture de l'orthographe", SPELLING_MODEL, response)
    spelled = hebraized((response.text or "").strip())
    if not spelled:
        return text
    kept = same_sound(text, spelled)
    if kept != text:
        log.info("orthographe relue : %s → %s", text, kept)
    if kept != spelled:
        log.info("relecture écartée, prononciation changée : %s", spelled)
    return kept


async def in_hebrew_letters(text: str) -> str:
    """La transcription, ses mots hébreux en lettres hébraïques (cf. SCRIPT_PROMPT) ; telle quelle si elle est déjà
    surtout en hébreu ou si l'appel échoue."""
    if len(LATIN_LETTER.findall(text)) <= len(HEBREW_LETTER.findall(text)):
        return text
    if french_words(text) >= FRENCH_MIN:
        log.info("transcription en français, gardée telle quelle : %s", text)
        return text
    global _client
    _client = _client or genai.Client(api_key=GEMINI_API_KEY)
    request = text
    for attempt in range(SCRIPT_RETRIES + 1):
        try:
            response = await _client.aio.models.generate_content(
                model=SPELLING_MODEL, contents=request,
                config=types.GenerateContentConfig(
                    system_instruction=SCRIPT_PROMPT, temperature=0,
                    thinking_config=types.ThinkingConfig(thinking_level="minimal"),
                ),
            )
        except Exception:
            log.exception("réécriture en lettres hébraïques impossible : %s", text)
            return text
        count_response("Lettres hébraïques", SPELLING_MODEL, response)
        written = hebraized((response.text or "").strip())
        if not written:
            return text
        if same_length(text, written):
            if written != text:
                log.info("transcription en lettres latines : %s → %s", text, written)
            return written
        log.warning("réécriture en lettres hébraïques sans tous les mots (essai %d) : %s → %s", attempt + 1, text,
                    written)
        request = (f"{text}\n\n(Ta réécriture précédente, « {written} », a perdu ou traduit des mots. Recopie TOUS les "
                   "mots, les mots français tels quels, en réécrivant seulement les mots hébreux.)")
    return text


async def heard_phonetic(wav: bytes, model: str) -> str:
    """Ce que l'élève a prononcé, en lettres latines (cf. PHONETIC_PROMPT) ; vide si l'appel échoue."""
    global _client
    _client = _client or genai.Client(api_key=GEMINI_API_KEY)
    try:
        response = await _client.aio.models.generate_content(
            model=model, contents=[types.Part.from_bytes(data=wav, mime_type="audio/wav")],
            config=types.GenerateContentConfig(
                system_instruction=PHONETIC_PROMPT, temperature=0,
                # gemini-3.8-flash refuse « minimal » (vérifié).
                thinking_config=types.ThinkingConfig(thinking_level=PHONETIC_THINKING.get(model, "minimal")),
            ),
        )
    except Exception:
        log.exception("transcription phonétique impossible")
        return ""
    count_response("Transcription phonétique", model, response)
    return (response.text or "").strip()


async def transcribe(wav: bytes) -> str:
    global _client
    _client = _client or genai.Client(api_key=GEMINI_API_KEY)
    response = await _client.aio.models.generate_content(
        model=TRANSCRIBE_MODEL, contents=[types.Part.from_bytes(data=wav, mime_type="audio/wav")], config=CONFIG)
    count_response("Transcription hébraïque", TRANSCRIBE_MODEL, response, thoughts=False)
    parts = response.candidates[0].content.parts if response.candidates and response.candidates[0].content else []
    return hebraized(" ".join(part.audio_transcription.text.strip() for part in parts or []
                              if part.audio_transcription and part.audio_transcription.text).strip())
