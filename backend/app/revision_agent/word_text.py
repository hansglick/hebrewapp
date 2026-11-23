"""Tâche « Mot », page texte (cf. demande explicite du user) : l'élève construit une phrase sous contraintes. Même
déroulé que l'expression libre, page texte (cf. expression_text.ExpressionTextSession, dont la séance hérite) :
l'application fait tout, le prof ne parle que dans la conversation. La page avec Gemini Live garde l'ancienne tâche
(cf. word.py).

- Accueil enregistré (plusieurs versions, cf. intros.WORD_INTROS), passable par « Passer l'intro ».
- Tirage, pendant l'accueil (cf. draw_items) : SENTENCES_PER_ROUND phrases du cours, de la leçon choisie et des leçons
  antérieures, celles des leçons récentes plus probables (cf. draws), aux concepts aussi divers que possible. De chaque
  phrase, ses contraintes possibles (cf. candidates) : ses verbes, ses mots du vocabulaire, ses prépositions (sauf ב et
  ל, trop fréquentes, et את, un concept), ses concepts, et, dès que le cours en a plusieurs, son temps. Mélangées, puis
  les N premières, N tiré entre 1 et MAX_CONSTRAINTS (cf. choose, demande explicite du user) ; un verbe, un mot ou une
  préposition y est, au hasard, sous sa forme de la phrase (à reprendre exactement) ou sous sa forme de base (libre).
- Les contraintes s'affichent en liste ; à côté d'un concept, la pastille « ? » déroule sa fiche ; la pastille de
  l'indice donne la traduction française de la phrase du cours.
- Chaque réplique de l'élève est triée par sa langue (cf. question.is_attempt) : une phrase est jugée par deux juges,
  les contraintes et la grammaire, et la prononciation en SHARP (cf. word_judges), abandonnée dès que la grammaire a
  une faute. Réussie : une transition enregistrée qui annonce la phrase du cours, affichée et dite (cf. demande
  explicite du user : lui ouvrir l'esprit), puis les contraintes suivantes ; ratée : la phrase de résumé du premier
  juge en faute, puis la conversation.

Messages propres à la tâche (backend → navigateur, en plus de ceux de session.py) :
  {"type": "exercise", "exercise": {"number": int, "constraints": [{"type", "name", "value", "note", "text",
                                    "course"}], "example": {"he", "fr"} | null} | null}
  {"type": "hint", "hint": {"offered": bool, "text": str | null, "hebrew": false}}
  et ceux de l'expression libre, page texte (cf. expression_text).
Navigateur → backend : {"type": "next"}, {"type": "hint"}.
"""

import json
import logging
import random
from dataclasses import dataclass, field, replace
from functools import cache

from fastapi import WebSocket

from app.config import DATA_DIR
from app.data_loader import get_dataset
from app.revision_agent import prompts, word_judges
from app.revision_agent.checks import sentence_check
from app.revision_agent.completion import QUESTION_LATIN_WORDS
from app.revision_agent.completion_judges import teacher_note
from app.revision_agent.draws import RECENCY_HALF_LIFE, draw
from app.revision_agent.evaluation import letters
from app.revision_agent.expression_text import ExpressionTextSession, topic_texts, words
from app.revision_agent.gemini_live import GeminiLive
from app.revision_agent.intros import (CONGRATULATIONS_TEXTS, INTRO_TTS_MODEL, INTRO_VOICE, WORD_INTROS, WORD_SKIP,
                                       WORD_SKIP_TEXTS, WORD_SUCCESS, WORD_SUCCESS_TEXTS)
from app.revision_agent.passages import lesson_number
from app.revision_agent.schema import (NO_RESPELL, as_json, farewell, pronunciation_judge, step, teacher, teacher_voice,
                                       transcription)
from app.revision_agent.transcribe import TEACHER_CONTEXT
from app.revision_agent.utterances import lesson_utterances, sentence_key

log = logging.getLogger("revision_agent.word_text")

SENTENCES_PER_ROUND = 6  # cf. demande explicite du user
MAX_CONSTRAINTS = 3
# Le temps n'est une contrainte qu'à partir de cette leçon, où le passé arrive (avant, tout est au présent).
TENSES_FROM = lesson_number("0.45")
TENSE_NAMES = {"present": "présent", "past": "passé", "futur": "futur"}
# Préfixes accolés à un mot (ו, ה, ב, ל, מ, ש, כ) : la forme d'un mot dans la phrase, sans eux.
PREFIXES = "ובהלמשכ"
# Prépositions qui ne sont jamais une contrainte (cf. demande explicite du user) : ב et ל, trop fréquentes (ni leurs
# formes déclinées, לי, לו…), et את, déjà le concept 0.14.
EXCLUDED_PREPOSITIONS = {"ב", "ל", "את"}
# Prépositions qui ne se déclinent pas.
UNDECLINABLE = {"כ"}
# Mots du lexique qui ne sont pas une contrainte (cf. demande explicite du user) : les mots outils (interrogatifs,
# démonstratifs, conjonctions, adverbes passe-partout, prépositions, comptées à part), et les noms propres (דוד, rangé
# au lexique comme « oncle », est presque toujours David dans le cours).
FUNCTION_WORDS = {"איפה", "לאן", "מאיפה", "מה", "מי", "מתי", "איך", "כמה", "למה", "גם", "זה", "זאת", "זו", "אלה", "אבל",
                  "רק", "כמובן", "כמעט", "עכשיו", "ביחד", "בבקשה", "כולם", "כן", "לא", "יש", "אין", "של", "על", "עד",
                  "אחרי", "עם", "ליד", "הכי", "כל", "כדי", "פה", "שם", "מאוד", "אז", "או", "גם", "כבר", "עוד", "אחר",
                  "הנה", "בסדר", "תודה", "שלום"}
PROPER_NOUNS = {"ירושלים", "פריז", "צרפת", "אנגליה", "רוסיה", "דוד", "ישראל", "תלאביב", "חיפה", "אילת", "אמריקה",
                "לונדון", "ניויורק"}
# Les concepts du cours (0.01 → 0.32) qui peuvent être une contrainte, écrits à la main (cf. demande explicite du
# user) : leur libellé, et leurs mots clés (une préposition ou un mot qui les porte ne revient pas en plus dans la même
# phrase).
CONCEPTS = {
    "0.07": ("la direction avec ל après un verbe de mouvement", ("ל",)),
    "0.08": ("la possession avec יש ou אין", ("יש", "אין")),
    "0.11": ("la succession dans le temps : אחרי, אחרי ש ou אחר כך", ("אחרי", "אחר")),
    "0.14": ("la particule את devant un objet défini", ("את",)),
    "0.16": ("le superlatif avec הכי", ("הכי",)),
    "0.17": ("un verbe modal, צריך ou יכול, suivi d'un infinitif", ("צריך", "יכול")),
    "0.18": ("une sensation physique avec ל décliné (קר לי…)", ("ל",)),
    "0.19": ("un nombre accordé au nom", ()),
    "0.23": ("l'âge avec בן ou בת et un nombre", ("בן", "בת")),
    "0.26": ("l'appartenance avec של", ("של",)),
    "0.28": ("le mot כל : tous ou chaque", ("כל",)),
    "0.29": ("l'état construit (סמיכות)", ()),
    "0.30": ("כדי suivi d'un infinitif : pour", ("כדי",)),
    "0.31": ("un nombre ordinal accordé", ()),
    "0.32": ("le duel, au suffixe ־יים", ()),
}
TYPE_NAMES = {"verbe": "Verbe", "mot": "Mot", "preposition": "Préposition", "concept": "Concept", "temps": "Temps"}

NEXT_SENTENCE_TOOL = {
    "name": "phrase_suivante",
    "description": "L'élève te demande explicitement de passer à la phrase suivante : l'application affiche elle-même "
                   "les contraintes suivantes.",
}


@dataclass(frozen=True)
class Constraint:
    type: str  # "verbe" | "mot" | "preposition" | "concept" | "temps"
    base: str  # la forme de base (infinitif, entrée du lexique, préposition) ; concept : son id ; temps : son nom
    form: str = ""  # la forme de la phrase, si elle diffère de la base ("" sinon)
    exact: bool = False  # tirée sous la forme de la phrase, à reprendre exactement
    keys: frozenset = frozenset()  # ce qu'elle porte : deux contraintes d'une même phrase n'en partagent jamais

    @property
    def value(self) -> str:
        return self.form if self.exact else self.base

    def note(self) -> str:
        """Ce que l'écran précise à côté de la valeur."""
        if self.exact:
            return "cette forme exacte"
        if self.type == "verbe":
            return "à conjuguer librement"
        if self.type == "mot":
            return "sous la forme de ton choix"
        if self.type == "preposition" and self.base not in UNDECLINABLE:
            return "seule ou déclinée"
        return ""

    def text(self) -> str:
        """En français : le libellé d'un concept, le nom d'un temps."""
        if self.type == "concept":
            return CONCEPTS[self.base][0]
        return TENSE_NAMES.get(self.base, "") if self.type == "temps" else ""

    def for_judge(self) -> str:
        """La contrainte en clair, pour les juges (cf. word_judges.CONSTRAINT_PROMPT)."""
        if self.type == "concept":
            return f"mettre en œuvre le concept : {self.text()}"
        if self.type == "temps":
            return f"conjuguer le verbe de la phrase au {self.text()}"
        what = {"verbe": "le verbe", "mot": "le mot", "preposition": "la préposition"}[self.type]
        if self.exact:
            return f"employer la forme {self.form} exactement sous cette forme ({what} {self.base})"
        free = {"verbe": "conjugué librement (n'importe quelle forme, l'infinitif compris)",
                "mot": "sous n'importe quelle forme (genre, nombre, état construit, préfixe)",
                "preposition": "seule ou déclinée" if self.base not in UNDECLINABLE else "telle quelle"}[self.type]
        return f"employer {what} {self.base}, {free}"

    def for_screen(self) -> dict:
        return {"type": self.type, "name": TYPE_NAMES[self.type],
                "value": self.value if self.type not in ("concept", "temps") else None,
                "note": self.note(), "text": self.text(),
                "course": concept_course(self.base) if self.type == "concept" else None}


@dataclass
class Item:
    lesson: str
    text: str  # la phrase du cours, d'où les contraintes sont tirées
    french: str
    candidates: list[Constraint]
    concepts: list[str]  # ses concepts déjà vus
    constraints: list[Constraint] = field(default_factory=list)  # celles de la séance (cf. choose)

    @property
    def hints(self) -> list[dict]:
        """L'indice : la traduction française de la phrase du cours (cf. demande explicite du user)."""
        return [{"text": self.french, "hebrew": False}] if self.french else []


@cache
def concept_course(concept_id: str) -> dict:
    """La fiche d'un concept, telle que la pastille « ? » la déroule : son cours mis en forme (celui du sujet
    d'expression, cf. expression_text.topic_entry), sinon son explication (item_concept)."""
    concept = get_dataset("concept").get(concept_id) or {}
    title = (concept.get("concept") or CONCEPTS[concept_id][0]).strip().rstrip(".")
    texts = topic_texts().get(f"expression:concept:{concept_id}", {})
    return {"label": title, "short": texts.get("short", CONCEPTS[concept_id][0]),
            "details": texts.get("details", concept.get("explication", "")), "course": texts.get("course")}


@cache
def prepositions() -> dict[tuple[str, str], list[str]]:
    """(phrase, énoncé, en lettres seules) → ses prépositions (revision_phrase_analysis.json)."""
    with open(DATA_DIR / "revision_phrase_analysis.json", encoding="utf-8") as f:
        analysis = json.load(f)
    return {(phrase_id, letters(u["text"])): u.get("preposition") or []
            for phrase_id, utterances in analysis.items() for u in utterances}


@cache
def verb_forms() -> dict[str, dict[str, str]]:
    """Infinitif (sans nikkoud) → {forme conjuguée sans nikkoud : son temps} (item_verbe)."""
    return {verb["pure"]: {letters(c["conjugaison"]): tense for tense, forms in (verb.get("conjugaisons") or {}).items()
                           for c in forms.values()}
            for verb in get_dataset("verbe").values()}


def unprefixed(surface: str, accept) -> str | None:
    """La forme d'un mot de la phrase sans ses préfixes accolés (au plus deux, cf. PREFIXES), la première que accept
    reconnaît ; None si aucune (un mot de plusieurs mots aussi)."""
    if " " in surface.strip():
        return None
    word = letters(surface)
    for k in range(3):
        if k and word[k - 1] not in PREFIXES:
            break
        rest = word[k:]
        if len(rest) >= 2 and accept(rest):
            return rest
    return None


def candidates(phrase_id: str, u: dict, level: int) -> list[Constraint]:
    """Les contraintes possibles d'un énoncé du cours au niveau level (cf. demande explicite du user) : ses verbes (à
    l'infinitif, ou sa forme conjuguée), ses mots du vocabulaire (l'entrée du lexique, ou sa forme dans la phrase), ses
    prépositions (seule, ou sa forme déclinée), ses concepts déjà vus, et son temps (cf. TENSES_FROM)."""
    found: dict[tuple[str, str], Constraint] = {}
    tenses = []
    for occurrence in u["vocabulary"]:
        key = occurrence["key"].replace(" ", "")
        entry = words().get((key, occurrence["kind"]))
        if not entry or entry["level"] > level:
            continue
        if occurrence["kind"] == "verbe":
            forms = verb_forms().get(key, {})
            form = unprefixed(occurrence["surface"], lambda rest: rest in forms or rest == key) or ""
            if form in forms:
                tenses.append(forms[form])
            found.setdefault(("verbe", key), Constraint("verbe", entry["hebrew"], form if form != key else "",
                                                        keys=frozenset({key})))
        elif key not in FUNCTION_WORDS and key not in PROPER_NOUNS and len(letters(key)) >= 2:
            form = unprefixed(occurrence["surface"], lambda rest: rest.startswith(key[:2])) or ""
            found.setdefault(("mot", key), Constraint("mot", entry["hebrew"], form if form != key else "",
                                                      keys=frozenset({key})))
    for declined in u["declined_prepositions"]:
        base = declined["base"]
        if base not in EXCLUDED_PREPOSITIONS:
            found.setdefault(("preposition", base), Constraint("preposition", base, letters(declined["he"]),
                                                               keys=frozenset({base})))
    for base in prepositions().get((phrase_id, letters(u["he"])), []):
        if base not in EXCLUDED_PREPOSITIONS:
            found.setdefault(("preposition", base), Constraint("preposition", base, keys=frozenset({base})))
    for concept in u["concepts"]:
        if concept["id"] in CONCEPTS and (lesson_number(concept["id"]) or 0) <= level:
            found.setdefault(("concept", concept["id"]), Constraint(
                "concept", concept["id"], keys=frozenset({f"concept:{concept['id']}", *CONCEPTS[concept["id"]][1]})))
    if tenses and TENSES_FROM is not None and level >= TENSES_FROM:
        found[("temps", "")] = Constraint("temps", tenses[0], keys=frozenset({"temps"}))
    return list(found.values())


def choose(item: Item) -> list[Constraint]:
    """Les contraintes de la séance (cf. demande explicite du user) : les possibles mélangées, puis les N premières, N
    tiré entre 1 et MAX_CONSTRAINTS ; chacune sous sa forme de la phrase ou sa forme de base, au hasard. Jamais deux
    contraintes qui portent la même chose (cf. Constraint.keys), ni un temps avec une forme verbale exacte (elle le
    fixe déjà)."""
    pool = random.sample(item.candidates, len(item.candidates))
    count = random.randint(1, MAX_CONSTRAINTS)
    chosen: list[Constraint] = []
    used: set[str] = set()
    for constraint in pool:
        if len(chosen) >= count:
            break
        if constraint.keys & used:
            continue
        constraint = replace(constraint, exact=bool(constraint.form) and random.random() < 0.5)
        if constraint.type == "temps" and any(c.type == "verbe" and c.exact for c in chosen):
            continue
        if constraint.type == "verbe" and constraint.exact and any(c.type == "temps" for c in chosen):
            constraint = replace(constraint, exact=False)
        chosen.append(constraint)
        used |= constraint.keys
    return chosen


@cache
def items_for(lesson: str) -> list[Item]:
    """Les phrases du cours de la leçon et des leçons antérieures qui ont au moins une contrainte possible ; calculées
    une fois par leçon, jamais modifiées ensuite (les contraintes de la séance sont dans des copies, cf. draw_items)."""
    level = lesson_number(lesson)
    if level is None:
        return []
    items = []
    for code, u in lesson_utterances(lesson):
        if found := candidates(u["id"], u, level):
            concepts = [c.base for c in found if c.type == "concept"]
            items.append(Item(code, u["he"], u.get("fr", ""), found, concepts))
    return items


def novelty(item: Item, picked: list[Item]) -> int:
    """La nouveauté d'une phrase au tirage : d'abord un concept pas encore couvert (cf. demande explicite du user : des
    concepts aussi divers que possible), puis un verbe ou un mot nouveau."""
    concepts = {c for p in picked for c in p.concepts}
    keys = {k for p in picked for c in p.candidates for k in c.keys}
    return 2 * bool(set(item.concepts) - concepts) + bool({k for c in item.candidates for k in c.keys} - keys)


def draw_items(lesson: str, count: int = SENTENCES_PER_ROUND) -> list[Item]:
    """Les phrases de la séance, leurs contraintes tirées (moins s'il n'y en a pas assez ; [] s'il n'y en a aucune à ce
    niveau) : chacune tirée au hasard, pondérée par la récence de sa leçon, parmi les plus nouvelles (cf. novelty,
    draws.draw) ; jamais deux fois la même phrase."""
    level = lesson_number(lesson)
    if level is None:
        return []
    picked = draw(items_for(lesson), level, count, lambda item: item.lesson, novelty,
                  key=lambda item: sentence_key(item.text))
    random.shuffle(picked)
    return [replace(item, constraints=choose(item)) for item in picked]


def schema(config: str = "sharp") -> dict:
    """Le schéma de la tâche (cf. schema.py), config SHARP (« sharp ») ou SHARP wo prononciation
    (« sharp_wo_pronunciation » : ni phonétique ni juge de prononciation), sur un exemple : les contraintes « verbe
    לגור » et « mot עיר », la phrase du cours « הן גרות בעיר גדולה. », et une phrase avec une faute d'accord (גר)."""
    pronunciation = config != "sharp_wo_pronunciation"
    constraints = [Constraint("verbe", "לָגוּר", "גרות", keys=frozenset({"לגור"})),
                   Constraint("mot", "עִיר", keys=frozenset({"עיר"}))]
    item = Item("0.04", "הן גרות בעיר גדולה.", "Elles habitent dans une grande ville.", constraints, [], constraints)
    inputs = {"contraintes": [c.for_judge() for c in constraints], "phrase_exemple": item.text}
    heard = "אני גר בעיר קטנה."
    phonetic = "ani gar be-ir ktana"
    instructions = prompts.without_language_mode(prompts.word_text_instructions(SENTENCES_PER_ROUND))
    checked = {"verifications": [{"contrainte": inputs["contraintes"][0], "mots": "גר", "ok": True, "commentaire": ""},
                                 {"contrainte": inputs["contraintes"][1], "mots": "בעיר", "ok": True,
                                  "commentaire": ""}], "ok": True, "resume": ""}
    grammar = {"ok": False, "fautes": [{"mot": "גר", "commentaire": "le verbe s'accorde avec le sujet : un exemple "
                                                                   "seulement si l'élève est un homme"}],
               "resume": "תבדוק שהפועל מתאים לנושא."}
    found = [{"mot": mot, "correct": correct, "entendu": correct, "faute": False, "remarque": False}
             for mot, correct in [("אני", "ani"), ("גר", "gar"), ("בעיר", "be-ir"), ("קטנה", "ktana")]]
    shown = word_judges.aggregate({"contraintes": checked, "grammaire": {**grammar, "verifications": []}})
    spoken = transcription(heard, heard, phonetic, "", TEACHER_CONTEXT, role="4", respell=False)
    if not pronunciation:
        spoken = spoken[:1]
    versions = "\n\n".join(f"{entry['text']}\n{entry['french']}" for entry in WORD_INTROS)
    successes = "\n".join(f"{entry['text']} · {entry['french']}" for entry in WORD_SUCCESS_TEXTS)
    skips = "\n".join(f"{entry['text']} · {entry['french']}" for entry in WORD_SKIP_TEXTS)
    congratulations = "\n".join(f"{entry['text']} · {entry['french']}" for entry in CONGRATULATIONS_TEXTS)
    concepts = "\n".join(f"{concept_id} · {label}" for concept_id, (label, _) in CONCEPTS.items())

    def judge_step(name: str, role: str, title: str, output: dict) -> dict:
        prompt, _, model, _ = word_judges.JUDGES[name]
        return step("model", role, model=model, source="word_judges.judge", title=title,
                    hint=f"Réflexion « {word_judges.THINKING.get(name, 'minimal')} ».", system=prompt,
                    message=word_judges.judge_request(inputs, heard), output=as_json(output))

    judges = [[judge_step("contraintes", "6a · Juge des contraintes", "Chaque contrainte est-elle respectée ?",
                          checked)],
              [judge_step("grammaire", "6b · Juge de la grammaire", "Fautes de langue, mot par mot", grammar)]]
    if pronunciation:
        judges.append([pronunciation_judge("6c · Juge de prononciation", heard, phonetic, found,
                                           what="Les mots sont-ils bien prononcés ? Compare la phonétique entendue (4b) "
                                                "à la prononciation correcte de la transcription. Seules les fautes "
                                                "comptent : les remarques vertes ne s'affichent pas.")])
        aggregation = ("la grammaire en faute : la prononciation est abandonnée, ni attendue ni affichée",
                       "seules les contraintes en faute : l'évaluation s'affiche sans attendre la prononciation, dont "
                       "les fautes s'ajoutent à l'écran à leur arrivée ; les deux bonnes, on l'attend",
                       "prononciation en faute : la réplique est un modèle du code, « שים לב להגייה של המילה … »")
    else:
        aggregation = ()
    order = "contraintes, grammaire" + (", prononciation" if pronunciation else "")
    return {
        "title": "Mot · SHARP" + ("" if pronunciation else " wo prononciation"),
        "intro": "L'application affiche une, deux ou trois contraintes (un verbe, un mot, une préposition, un concept, "
                 "un temps) ; l'élève dit une phrase de son invention qui les respecte. Mode texte, "
                 f"{SENTENCES_PER_ROUND} phrases par séance. L'application accueille l'élève, tire et affiche les "
                 "contraintes, trie chaque réplique, et juge elle-même chaque phrase : "
                 f"{len(judges)} juges en parallèle ({order}), réunis par le code, qui choisit la réplique. Le prof ne "
                 "parle que dans la conversation, quand l'élève lui parle."
                 + ("" if pronunciation else " Ni transcription phonétique ni juge de prononciation."),
        "flow": [
            [[step("code", "0 · Accueil enregistré", source="intros.WORD_INTROS · intro",
                   title="L'application accueille l'élève",
                   text=f"Une version sur {len(WORD_INTROS)}, tirée au hasard, en hébreu ; sa traduction affichée "
                        "dessous. Les premières contraintes s'affichent dès qu'il est dit.",
                   hint=f"Écrite à la main, voix enregistrée ({INTRO_VOICE}, {INTRO_TTS_MODEL}) ; avec un autre "
                        "modèle de voix, le même texte dit à la volée. Le bouton « Passer l'intro › » la coupe.",
                   parts=(("Les versions", versions),))]],
            [[step("code", "1 · Les phrases et leurs contraintes", source="word_text.draw_items · candidates · choose",
                   title="L'application tire les phrases du cours, puis leurs contraintes",
                   text=f"{SENTENCES_PER_ROUND} phrases du cours, de la leçon choisie et des leçons antérieures. De "
                        "chacune, ses contraintes possibles : ses verbes (à l'infinitif), ses mots du vocabulaire "
                        "(sans mots outils ni noms propres), ses prépositions (sauf ב, ל et את), ses concepts déjà vus, "
                        "et son temps (à partir de la leçon 0.45).",
                   items=(f"poids d'une phrase : divisé par deux tous les {RECENCY_HALF_LIFE} leçons d'écart avec la "
                          "leçon choisie",
                          "chacune tirée parmi celles qui apportent le plus de nouveauté : un concept, puis un verbe ou "
                          "un mot pas encore couverts",
                          f"ses contraintes mélangées, puis les N premières, N tiré entre 1 et {MAX_CONSTRAINTS}",
                          "un verbe, un mot, une préposition : au hasard sa forme de base (libre) ou sa forme dans la "
                          "phrase (à reprendre exactement)",
                          "jamais deux contraintes qui portent le même mot (un concept et sa préposition), ni un temps "
                          "avec une forme verbale exacte"),
                   hint="Quelques millisecondes, sans modèle : faites au lancement, pendant l'accueil.",
                   parts=(("Les concepts (table écrite à la main)", concepts),))]],
            [[step("code", "2 · Les contraintes", source="WordTextSession.serve_question",
                   title="Les contraintes au tableau, en liste",
                   text="Les premières après l'accueil ; les suivantes après la transition. L'application ne dit rien. "
                        "Le prof reçoit une note (les contraintes, la phrase du cours à ne jamais dire).",
                   items=("la pastille de l'indice : la traduction française de la phrase du cours",
                          "à côté d'un concept, la pastille « ? » déroule sa fiche"),
                   parts=(("Note au prof (exemple)",
                           prompts.word_text_exercise(1, [c.for_judge() for c in constraints], item.text,
                                                      item.french)),))]],
            [[step("student", "3 · L'élève", title="Dit sa phrase, ou parle au prof",
                   text="Touche le bouton rond, puis, à « Parlez », dit sa phrase ; touche le carré pour envoyer. Il "
                        "peut aussi l'écrire, ou corriger la transcription au crayon et la renvoyer.")]],
            spoken,
            [[step("code", "5 · Tri : une phrase, ou une réplique au prof ?", source="question.is_attempt",
                   title="Le code décide, d'après la langue seulement",
                   text="La réplique est adressée au prof si :",
                   items=("elle n'a aucun mot hébreu",
                          f"ou au moins {QUESTION_LATIN_WORDS} mots en lettres latines (du français), et au moins "
                          "autant que de mots hébreux"),
                   hint="Sinon, c'est une phrase à juger. Une phrase arrivée pendant qu'une autre est jugée est "
                        "ignorée.",
                   parts=(("Note au prof : adressée au prof", prompts.WORD_ADDRESSED),))]],
            judges,
            [[step("code", "7 · Le code réunit les verdicts", source="word_judges.aggregate",
                   title="Le verdict de l'application, et sa réplique",
                   text="Réussie seulement si tous les juges sont bons. Sinon, toutes les fautes s'affichent, et la "
                        f"réplique est la phrase de résumé du premier juge en faute, dans cet ordre : {order}.",
                   items=aggregation + (
                       "fenêtre de la réponse : la phrase de l'élève, ses mots fautifs surlignés et commentés (une "
                       "contrainte non respectée : les mots en cause, s'il y en a), et une puce par axe (" + ", ".join(
                           d["name"] for d in shown["dimensions"]) + (", Prononciation" if pronunciation else "") + ")",
                       "suivi de la séance : phrase réussie ou ratée"),
                   parts=(("Les verdicts réunis (exemple)", as_json(shown)),))]],
            [[step("bad", "8a · Phrase ratée", source="WordTextSession.judge · say",
                   text="La phrase de résumé du juge choisi est dite à la place du prof. C'est la conversation : "
                        "l'élève redonne sa phrase (à l'oral ou par écrit), parle au prof, prend l'indice, ou passe "
                        "avec « Phrase suivante » (une transition sans félicitation, puis les contraintes suivantes).",
                   hint="Le prof reçoit aussi le verdict, pour expliquer si l'élève lui demande pourquoi.",
                   output=shown["summary"],
                   parts=(("Note au prof (exemple)", teacher_note(shown)),
                          ("Les transitions après « Phrase suivante »", skips)))],
             [step("good", "8b · Phrase réussie", source="WordTextSession.succeed",
                   text="Une transition en hébreu qui annonce la phrase du cours, jamais deux fois la même dans la "
                        "séance (sa voix enregistrée) ; puis la phrase du cours, affichée sous les contraintes et dite "
                        "(sa voix à la volée), sa traduction dessous. Puis les contraintes suivantes ; après la "
                        "dernière, une félicitation, puis l'au revoir.",
                   parts=(("Les transitions", successes), ("Les félicitations (après la dernière)", congratulations)))]],
            [[farewell(f"9 · Au revoir (après la phrase {SENTENCES_PER_ROUND})", "he")]],
        ],
        "notes": [
            NO_RESPELL,
            teacher(instructions, prompts.WORD_TEXT_START,
                    "Seulement la conversation : il répond aux répliques que l'élève lui adresse. Il n'accueille pas, "
                    "n'affiche aucune contrainte, ne juge ni ne commente aucune phrase ; seule fonction : "
                    "phrase_suivante, si l'élève lui demande de passer.", "mot", "he", phonetic=False),
            *teacher_voice("הַפֹּעַל צָרִיךְ לְהַתְאִים לַנּוֹשֵׂא.", "Le verbe doit s'accorder avec le sujet.",
                           "Ici, le verbe s'accorde avec le sujet.",
                           {"francais": "Ici, le verbe s'accorde avec le sujet.",
                            "hebreu": "כאן הפועל מתאים לנושא."}),
            "Deux configs : SHARP (avec la prononciation : phonétique 4b et juge 6c, comme en lecture) et SHARP wo "
            "prononciation (sans eux).",
            f"Les messages affichés sont ceux d'un exemple : la phrase du cours « {item.text} », et la phrase « {heard} "
            "». Les instructions système sont celles du code actuel.",
        ],
    }


class WordTextSession(ExpressionTextSession):
    KIND = "mot"
    TOOL = NEXT_SENTENCE_TOOL
    SKIPPED_BY_TEACHER = prompts.WORD_SKIPPED_BY_TEACHER
    ADDRESSED = prompts.WORD_ADDRESSED
    SUCCESS = WORD_SUCCESS
    SKIP = WORD_SKIP
    VERDICTS = word_judges
    JUDGE_NAMES = ("contraintes", "grammaire")

    def __init__(self, browser: WebSocket, voice: str, lesson: str, items: list[Item]):
        super().__init__(browser, voice, lesson, items, SENTENCES_PER_ROUND)

    def make_teacher(self, voice: str, count: int) -> GeminiLive:
        return GeminiLive(voice, prompts.without_language_mode(prompts.word_text_instructions(count)),
                          prompts.WORD_TEXT_START, [self.TOOL])

    async def on_started(self) -> None:
        log.info("Séance « mot » (page texte) lancée · voix %s · leçon %s · %s", self.live.voice, self.lesson,
                 [(i.lesson, i.text, [c.for_judge() for c in i.constraints]) for i in self.items])
        await self.to_browser({"type": "score", "score": self.score, "event": None})

    def describe(self, item: Item) -> str:
        return f"{item.text} · contraintes {[c.for_judge() for c in item.constraints]}"

    def exercise_message(self, item: Item, example: bool = False) -> dict:
        return {"number": self.asked, "constraints": [c.for_screen() for c in item.constraints],
                "example": {"he": item.text, "fr": item.french} if example else None,
                "check": sentence_check(item.text, item.lesson, self.lesson)}

    async def serve_question(self) -> None:
        """Les contraintes suivantes à l'écran (l'application ne dit rien), et pour le prof une simple note ; plus de
        phrase : la séance finit, le prof dit l'au revoir fixe (cf. TextTeacher.end)."""
        item = await self.next_question()
        if item is None:
            await self.live.app_message(prompts.NO_MORE_QUESTIONS)
            return
        await self.live.note(prompts.word_text_exercise(self.asked, [c.for_judge() for c in item.constraints],
                                                        item.text, item.french))

    def judge_inputs(self, item: Item) -> dict:
        return {"contraintes": [c.for_judge() for c in item.constraints], "phrase_exemple": item.text}

    async def succeed(self, item: Item) -> None:
        """Phrase réussie : une transition qui annonce la phrase du cours, puis la phrase du cours, affichée sous les
        contraintes et dite (cf. demande explicite du user) ; après la dernière, une félicitation ; puis la suite."""
        await self.say(self.line(self.SUCCESS))
        await self.to_browser({"type": "exercise", "exercise": self.exercise_message(item, example=True)})
        await self.say({"text": item.text, "french": item.french, "hebrew": item.text, "spoken": "he"})
        if self.asked >= len(self.items):
            await self.say(random.choice(self.congratulations))
        await self.serve_question()
