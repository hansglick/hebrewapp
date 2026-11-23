"""Tâche « Expression libre », page texte (cf. demande explicite du user), sur le modèle de la tâche « Question » :
l'application fait tout, le prof ne parle que dans la conversation. La page avec Gemini Live garde l'ancienne version
(cf. expression.py).

- Accueil enregistré (plusieurs versions, cf. intros.EXPRESSION_INTROS), passable par « Passer l'intro ».
- Tirage, pendant l'accueil (cf. draw_items) : QUESTIONS_PER_ROUND questions de la leçon choisie et des leçons
  antérieures, celles des leçons récentes plus probables (RECENCY_HALF_LIFE), aussi diverses que possible. Chaque
  question vient des sujets d'expression (revision_topics.json, cf. scripts/build_revision_topics.py) : une question
  naturelle dont une phrase du cours est la réponse type, rangée dans chaque sujet que cette réponse fait pratiquer
  (concept, conjugaison, préposition déclinée).
- Chaque question est affichée et dite par l'application (sa voix à la volée), avec, à gauche, la pastille d'un indice
  (cf. hints_for : un verbe ou un mot de la réponse type absent de la question, en hébreu, ou l'aide d'un concept, en
  français ; un seul, tiré au hasard) et le bouton « ? », qui déroule le cours de chacun de ses sujets.
- Chaque réplique de l'élève est triée par sa langue (cf. question.is_attempt) : une réponse est jugée par deux juges,
  la réponse et la grammaire, et la prononciation en SHARP (cf. expression_judges), abandonnée dès que la grammaire a
  une faute. Réussie : une transition enregistrée, puis la question suivante ; ratée : la phrase de résumé du premier
  juge en faute, puis la conversation.

Messages propres à la tâche (backend → navigateur, en plus de ceux de session.py) :
  {"type": "exercise", "exercise": {"number": int, "question": str, "courses": [{"short", "label", "details",
                                    "course"}]} | null}
  {"type": "hint", "hint": {"offered": bool, "text": str | null, "hebrew": bool}}
  {"type": "closing"}, {"type": "question", "question": null} (fin de la fermeture), {"type": "score", ...},
  {"type": "answering", ...}, {"type": "answer_frame"}, {"type": "phase", "phase": "done"}   (cf. question.py)
  {"type": "exchange", "kind": "evaluation", ...}   (l'évaluation, dans la fenêtre de la réponse, cf. StudentAnswer)
Navigateur → backend : {"type": "next"}, {"type": "hint"}.
"""

import asyncio
import json
import logging
import random
from dataclasses import dataclass, field
from functools import cache

from fastapi import WebSocket

from app.config import DATA_DIR
from app.revision_agent import expression_judges, prompts
from app.revision_agent.checks import sentence_check
from app.revision_agent.completion import QUESTION_LATIN_WORDS
from app.revision_agent.completion_judges import pronunciation_verdict, teacher_note
from app.revision_agent.draws import RECENCY_HALF_LIFE, draw
from app.revision_agent.evaluation import align_error_words, letters
from app.revision_agent.expression import CLOSING_SECONDS
from app.revision_agent.gemini_live import GeminiLive, LiveEvent
from app.revision_agent.intros import (CONGRATULATIONS_TEXTS, EXPRESSION_INTROS, EXPRESSION_SKIP, EXPRESSION_SKIP_TEXTS,
                                       EXPRESSION_SUCCESS, EXPRESSION_SUCCESS_TEXTS, INTRO_TTS_MODEL, INTRO_VOICE,
                                       RECORDED_LINES)
from app.revision_agent.judges import mispronounced
from app.revision_agent.passages import lesson_number
from app.revision_agent.question import is_attempt
from app.revision_agent.schema import (NO_RESPELL, as_json, farewell, pronunciation_judge, step, teacher, teacher_voice,
                                       transcription)
from app.revision_agent.session import TeacherSession
from app.revision_agent.topics import catalogue
from app.revision_agent.transcribe import TEACHER_CONTEXT
from app.revision_agent.utterances import sentence_key
from app.revision_agent.word import lexicon

log = logging.getLogger("revision_agent.expression_text")

QUESTIONS_PER_ROUND = 3
# Les sujets que le tirage cherche à couvrir d'abord, un de chaque (cf. diverse) : un concept et une conjugaison.
PREFERRED_KINDS = ("concept", "conjugaison")

NEXT_QUESTION_TOOL = {
    "name": "question_suivante",
    "description": "L'élève te demande explicitement de passer à la question suivante : l'application la pose "
                   "elle-même.",
}


@dataclass
class Item:
    lesson: str  # la leçon de la réponse type
    question: str
    french: str  # la traduction de la question
    answer: str  # la réponse type : la phrase du cours dont la question est tirée
    topics: list[dict] = field(default_factory=list)  # ses sujets : {"id", "kind", "short", "label", "details", "course"}
    hints: list[dict] = field(default_factory=list)  # les indices possibles : {"text", "hebrew": bool}


@cache
def topic_texts() -> dict:
    """Le libellé court et le cours mis en forme de chaque sujet (cf. scripts/format_topic_texts.py)."""
    with open(DATA_DIR / "expression_topic_texts.json", encoding="utf-8") as f:
        return json.load(f)


@cache
def words() -> dict:
    """Le lexique (cf. word.lexicon), construit une seule fois."""
    return lexicon()


@cache
def course_phrases() -> dict:
    """Les phrases du cours et leurs énoncés analysés (cf. scripts/build_revision_course.py)."""
    with open(DATA_DIR / "revision_course.json", encoding="utf-8") as f:
        return json.load(f)["phrases"]


def topic_entry(topic: dict) -> dict:
    """Un sujet, tel que le bouton « ? » l'affiche : son libellé court, et son cours mis en forme, sinon sa règle."""
    texts = topic_texts().get(topic["id"], {})
    return {"id": topic["id"], "kind": topic["id"].split(":")[1], "label": topic["label"],
            "short": texts.get("short", topic["label"]), "details": texts.get("details", topic["rule"]),
            "course": texts.get("course")}


def hints_for(phrase_id: str, answer: str, question: str, level: int) -> list[dict]:
    """Les indices possibles d'une question (cf. demande explicite du user) : chaque verbe (à l'infinitif) et chaque
    mot du vocabulaire de la réponse type absent de la question, en hébreu, et l'aide de chacun de ses concepts déjà
    vus, en français (jamais une conjugaison ni une préposition, trop vagues)."""
    utterance = next((u for u in course_phrases().get(phrase_id, {}).get("utterances", []) if u["he"] == answer), None)
    if utterance is None:
        return []
    asked = {letters(word) for word in question.split()} - {""}
    hints = []
    for occurrence in utterance["vocabulary"]:
        entry = words().get((occurrence["key"].replace(" ", ""), occurrence["kind"]))
        surface = {letters(word) for word in occurrence["surface"].split()} - {""}
        # Pas un mot de deux lettres (גם, זה, של…) : il n'aide pas à construire la réponse.
        if entry and entry["level"] <= level and not surface <= asked and len(letters(entry["hebrew"])) > 2:
            hints.append({"text": entry["hebrew"], "hebrew": True})
    for concept in utterance["concepts"]:
        if (lesson_number(concept["id"]) or 0) <= level and concept.get("concept_tip"):
            hints.append({"text": concept["concept_tip"], "hebrew": False})
    return list({hint["text"]: hint for hint in hints}.values())


@cache
def items_for(lesson: str) -> list[Item]:
    """Toutes les questions d'expression de la leçon et des leçons antérieures, chacune avec tous ses sujets (une
    question est rangée dans chaque sujet que sa réponse fait pratiquer, cf. build_revision_topics) ; calculées une
    fois par leçon, jamais modifiées ensuite."""
    level = lesson_number(lesson)
    if level is None:
        return []
    items: dict[tuple[str, str], Item] = {}
    for topic in catalogue():
        if topic["type"] != "expression" or lesson_number(topic["introduced_in"]) > level:
            continue
        for exercise in topic["exercises"]:
            if lesson_number(exercise["lesson"]) > level:
                continue
            key = (exercise["phrase_id"], exercise["question"]["hebrew"])
            if key not in items:
                items[key] = Item(exercise["lesson"], exercise["question"]["hebrew"], exercise["question"]["french"],
                                  exercise["text"],
                                  hints=hints_for(exercise["phrase_id"], exercise["text"],
                                                  exercise["question"]["hebrew"], level))
            items[key].topics.append(topic_entry(topic))
    return list(items.values())


def novelty(item: Item, picked: list[Item]) -> int:
    """La nouveauté d'une question au tirage : d'abord un concept, puis une conjugaison pas encore couverts
    (PREFERRED_KINDS), puis un sujet nouveau."""
    topics = {t["id"] for p in picked for t in p.topics}
    kinds = {t["kind"] for p in picked for t in p.topics}
    fresh = [t for t in item.topics if t["id"] not in topics]
    return 2 * bool({t["kind"] for t in fresh} & (set(PREFERRED_KINDS) - kinds)) + bool(fresh)


def draw_items(lesson: str, count: int = QUESTIONS_PER_ROUND) -> list[Item]:
    """Les questions de la séance (moins s'il n'y en a pas assez ; [] s'il n'y en a aucune à ce niveau) : chacune tirée
    au hasard, pondérée par la récence de sa leçon, parmi les plus nouvelles (cf. novelty, draws.draw) ; jamais deux
    fois la même réponse type ni la même question."""
    level = lesson_number(lesson)
    if level is None:
        return []
    picked = draw(items_for(lesson), level, count, lambda item: item.lesson, novelty,
                  allowed=lambda item, picked: all(item.question != p.question for p in picked),
                  key=lambda item: sentence_key(item.answer))
    random.shuffle(picked)
    return picked


def schema(config: str = "sharp") -> dict:
    """Le schéma de la tâche (cf. schema.py), config SHARP (« sharp ») ou SHARP wo prononciation
    (« sharp_wo_pronunciation » : ni phonétique ni juge de prononciation), sur un exemple : la question « איפה את
    גרה? », sa réponse type « אני גרה בתל אביב. », et une réponse avec une faute d'accord (גר)."""
    pronunciation = config != "sharp_wo_pronunciation"
    item = Item("0.01", "איפה את גרה?", "Où habites-tu ?", "אני גרה בתל אביב.",
                hints=[{"text": "לָגוּר", "hebrew": True}])
    inputs = {"question": item.question, "reponse_type": item.answer}
    heard = "אני גר בחיפה."
    phonetic = "ani gar be-haifa"
    instructions = prompts.without_language_mode(prompts.expression_text_instructions(QUESTIONS_PER_ROUND))
    answer_ok = {"information": "בחיפה", "ok": True, "commentaire": "", "resume": ""}
    grammar = {"ok": False, "fautes": [{"mot": "גר", "commentaire": "La question s'adresse à une femme : réponds au "
                                                                   "féminin."}],
               "resume": "השאלה היא לאישה, אז תענה בלשון נקבה."}
    words = [{"mot": mot, "correct": correct, "entendu": correct, "faute": False, "remarque": False}
             for mot, correct in [("אני", "ani"), ("גר", "gar"), ("בחיפה", "be-haifa")]]
    shown = expression_judges.aggregate({"reponse": answer_ok, "grammaire": {**grammar, "commentaire": ""}})
    spoken = transcription(heard, heard, phonetic, item.question, TEACHER_CONTEXT, role="4", respell=False)
    if not pronunciation:
        spoken = spoken[:1]
    versions = "\n\n".join(f"{entry['text']}\n{entry['french']}" for entry in EXPRESSION_INTROS)
    successes = "\n".join(f"{entry['text']} · {entry['french']}" for entry in EXPRESSION_SUCCESS_TEXTS)
    skips = "\n".join(f"{entry['text']} · {entry['french']}" for entry in EXPRESSION_SKIP_TEXTS)
    congratulations = "\n".join(f"{entry['text']} · {entry['french']}" for entry in CONGRATULATIONS_TEXTS)

    def judge_step(name: str, role: str, title: str, output: dict) -> dict:
        prompt, _, model, _ = expression_judges.JUDGES[name]
        return step("model", role, model=model, source="expression_judges.judge", title=title,
                    hint=f"Réflexion « {expression_judges.THINKING.get(name, 'minimal')} ».", system=prompt,
                    message=expression_judges.judge_request(inputs, heard), output=as_json(output))

    judges = [[judge_step("reponse", "6a · Juge de la réponse", "Répond-elle à la question, en phrase complète ?",
                          answer_ok)],
              [judge_step("grammaire", "6b · Juge de la grammaire", "Fautes de langue, mot par mot", grammar)]]
    if pronunciation:
        judges.append([pronunciation_judge("6c · Juge de prononciation", heard, phonetic, words,
                                           what="Les mots sont-ils bien prononcés ? Compare la phonétique entendue (4b) "
                                                "à la prononciation correcte de la transcription. Seules les fautes "
                                                "comptent : les remarques vertes ne s'affichent pas.")])
        aggregation = ("la grammaire en faute : la prononciation est abandonnée, ni attendue ni affichée",
                       "seule la réponse en faute : l'évaluation s'affiche sans attendre la prononciation, dont les "
                       "fautes s'ajoutent à l'écran à leur arrivée ; les deux bonnes, on l'attend",
                       "prononciation en faute : la réplique est un modèle du code, « שים לב להגייה של המילה … »")
    else:
        aggregation = ()
    order = "réponse, grammaire" + (", prononciation" if pronunciation else "")
    return {
        "title": "Expression libre · SHARP" + ("" if pronunciation else " wo prononciation"),
        "intro": "L'application pose une question en hébreu ; l'élève y répond à voix haute, librement, par une phrase "
                 f"complète. Mode texte, {QUESTIONS_PER_ROUND} questions par séance. L'application accueille l'élève, "
                 "tire, affiche et dit les questions, trie chaque réplique, et juge elle-même chaque réponse : "
                 f"{len(judges)} juges en parallèle ({order}), réunis par le code, qui choisit la réplique. Le prof ne "
                 "parle que dans la conversation, quand l'élève lui parle."
                 + ("" if pronunciation else " Ni transcription phonétique ni juge de prononciation."),
        "flow": [
            [[step("code", "0 · Accueil enregistré", source="intros.EXPRESSION_INTROS · intro",
                   title="L'application accueille l'élève",
                   text=f"Une version sur {len(EXPRESSION_INTROS)}, tirée au hasard, en hébreu ; sa traduction "
                        "affichée dessous. Sans question finale : la première question est posée dès qu'il est dit.",
                   hint=f"Écrite à la main, voix enregistrée ({INTRO_VOICE}, {INTRO_TTS_MODEL}) ; avec un autre "
                        "modèle de voix, le même texte dit à la volée. Le bouton « Passer l'intro › » la coupe et pose "
                        "aussitôt la première question.",
                   parts=(("Les versions", versions),))]],
            [[step("code", "1 · Les questions", source="expression_text.draw_items · novelty · draws.draw",
                   title="L'application tire les questions, aussi diverses que possible",
                   text=f"{QUESTIONS_PER_ROUND} questions de la leçon choisie et des leçons antérieures (les sujets "
                        "d'expression, cf. scripts/build_revision_topics.py) : chacune a sa réponse type, une phrase "
                        "du cours, et ses sujets (concepts, conjugaisons, prépositions déclinées).",
                   items=(f"poids d'une question : divisé par deux tous les {RECENCY_HALF_LIFE} leçons d'écart avec la "
                          "leçon choisie",
                          "chacune tirée parmi celles qui apportent le plus de nouveauté : un concept, puis une "
                          "conjugaison pas encore couverts, puis un sujet nouveau",
                          "jamais deux fois la même réponse type"),
                   hint="Quelques millisecondes, sans modèle : faites au lancement, pendant l'accueil.")]],
            [[step("code", "2 · La question", source="ExpressionTextSession.serve_question",
                   title="La question au tableau, dite par l'application",
                   text="La première après l'accueil ; les suivantes après la transition. Sa voix à la volée (même "
                        "modèle TTS que le prof), sa traduction affichée dans la conversation. Le prof ne dit rien : il "
                        "reçoit une note (la question, sa réponse type à ne jamais dire).",
                   items=("à gauche de la question, la pastille de l'indice : un seul, tiré au hasard parmi un verbe "
                          "(à l'infinitif) ou un mot de la réponse type absent de la question, en hébreu, ou l'aide "
                          "d'un concept de la réponse type, en français",
                          "le bouton « ? » déroule le cours de chacun des sujets de la réponse type"),
                   parts=(("Note au prof (exemple)", prompts.expression_text_exercise(1, item.question, item.french,
                                                                                      item.answer)),))]],
            [[step("student", "3 · L'élève", title="Répond par une phrase complète, ou parle au prof",
                   text="Touche le bouton rond, puis, à « Parlez », dit sa réponse ; touche le carré pour envoyer. Il "
                        "peut aussi l'écrire, ou corriger la transcription au crayon et la renvoyer.")]],
            spoken,
            [[step("code", "5 · Tri : une réponse, ou une réplique au prof ?", source="question.is_attempt",
                   title="Le code décide, d'après la langue seulement",
                   text="La réplique est adressée au prof si :",
                   items=("elle n'a aucun mot hébreu",
                          f"ou au moins {QUESTION_LATIN_WORDS} mots en lettres latines (du français), et au moins "
                          "autant que de mots hébreux"),
                   hint="Sinon, c'est une réponse à juger. Une réponse arrivée pendant qu'une autre est jugée est "
                        "ignorée. Adressée au prof : il y répond en français, sans donner la réponse type.",
                   parts=(("Note au prof : adressée au prof", prompts.EXPRESSION_ADDRESSED),))]],
            judges,
            [[step("code", "7 · Le code réunit les verdicts", source="expression_judges.aggregate",
                   title="Le verdict de l'application, et sa réplique",
                   text="Réussie seulement si tous les juges sont bons. Sinon, toutes les fautes s'affichent, et la "
                        f"réplique est la phrase de résumé du premier juge en faute, dans cet ordre : {order}.",
                   items=aggregation + (
                       "fenêtre de la réponse : la réponse de l'élève, ses mots fautifs surlignés et commentés (la "
                       "réponse, qui porte sur toute la phrase, sans mot surligné), et une puce par axe (" + ", ".join(
                           d["name"] for d in shown["dimensions"]) + (", Prononciation" if pronunciation else "") + ")",
                       "suivi de la séance : réponse réussie ou ratée"),
                   parts=(("Les verdicts réunis (exemple)", as_json(shown)),))]],
            [[step("bad", "8a · Réponse ratée", source="ExpressionTextSession.judge · say",
                   text="La phrase de résumé du juge choisi est dite à la place du prof, et gardée dans son historique. "
                        "C'est la conversation : l'élève redonne sa réponse (de nouveau triée, puis jugée), parle au "
                        "prof, prend l'indice, ou passe avec « Question suivante » (une transition sans félicitation, "
                        "puis la question suivante).",
                   hint="Le prof reçoit aussi le verdict, pour expliquer si l'élève lui demande pourquoi.",
                   output=shown["summary"],
                   parts=(("Note au prof (exemple)", teacher_note(shown)),
                          ("Les transitions après « Question suivante »", skips)))],
             [step("good", "8b · Réponse réussie", source="intros.EXPRESSION_SUCCESS_TEXTS · line",
                   text="Une transition en hébreu, félicitation et annonce de la suivante, jamais deux fois la même "
                        "dans la séance : sa voix enregistrée, son verbatim et sa traduction affichés. Puis la question "
                        "suivante (étape 2) ; après la dernière, une félicitation, puis l'au revoir.",
                   parts=(("Les transitions", successes), ("Les félicitations (après la dernière)", congratulations)))]],
            [[farewell(f"9 · Au revoir (après la question {QUESTIONS_PER_ROUND})", "he")]],
        ],
        "notes": [
            NO_RESPELL,
            teacher(instructions, prompts.EXPRESSION_TEXT_START,
                    "Seulement la conversation : il répond aux répliques que l'élève lui adresse. Il n'accueille pas, "
                    "ne pose aucune question, ne juge ni ne commente aucune réponse ; seule fonction : "
                    "question_suivante, si l'élève lui demande de passer.", "expression", "he", phonetic=False),
            *teacher_voice("הַשְּׁאֵלָה הִיא לְאִשָּׁה.", "La question s'adresse à une femme.",
                           "Ici, את montre que la question s'adresse à une femme.",
                           {"francais": "Ici, את montre que la question s'adresse à une femme.",
                            "hebreu": "כאן את מראה שהשאלה היא לאישה."}),
            "Langue (page texte, sans mode de langue) : le prof répond en français à une réplique que l'élève lui "
            "adresse, les mots hébreux cités en lettres hébraïques ; les répliques de l'application (accueil, "
            "questions, transitions, phrases de résumé des juges, au revoir) sont en hébreu, leur traduction française "
            "dessous.",
            "Deux configs : SHARP (avec la prononciation : phonétique 4b et juge 6c, comme en lecture) et SHARP wo "
            "prononciation (sans eux).",
            f"Les messages affichés sont ceux d'un exemple : la question « {item.question} », sa réponse type "
            f"« {item.answer} », et la réponse « {heard} ». Les instructions système sont celles du code actuel.",
        ],
    }


class ExpressionTextSession(TeacherSession):
    # Ce qui change d'une tâche à l'autre du même déroulé (cf. word_text.WordTextSession, la tâche « Mot ») : le nom
    # de l'exercice au suivi, la fonction « passer » du prof, ses notes, les transitions et les juges.
    KIND = "expression"
    TOOL = NEXT_QUESTION_TOOL
    SKIPPED_BY_TEACHER = prompts.EXPRESSION_SKIPPED_BY_TEACHER
    ADDRESSED = prompts.EXPRESSION_ADDRESSED
    SUCCESS = EXPRESSION_SUCCESS
    SKIP = EXPRESSION_SKIP
    VERDICTS = expression_judges
    JUDGE_NAMES = ("reponse", "grammaire")

    def __init__(self, browser: WebSocket, voice: str, lesson: str, items: list, count: int = QUESTIONS_PER_ROUND):
        self.lesson = lesson
        self.items = items[:count]
        # Le prof ne parle que dans la conversation, sans mode de langue (cf. demande explicite du user) ; remplacé
        # par un prof texte (cf. TextTeacher.replacing, routeur).
        super().__init__(browser, self.make_teacher(voice, len(self.items)))
        self.app_judges = True  # l'application juge et répond (cf. routeur : félicitations, transitions)
        self.respell_spoken = False
        self.language_modes = False
        self.asked = 0  # questions déjà servies
        self.answering = False
        self.evaluated = False
        self.closing = False
        self.pending: list[dict] | None = None
        self.heard = ""
        self.score = {self.KIND: {"ok": 0, "ko": 0}}
        self.score_events = 0
        self.finished = False
        self.language = "he"  # sans mode de langue : l'au revoir en hébreu (cf. TeacherSession.to_browser)
        self.judging = False
        self.solved = False  # la question en cours est réussie : l'application enchaîne
        self.attempts = 0  # réponses jugées : la prononciation arrivée en retard ne vaut que pour la dernière
        self.first_served = False  # la première question est posée (après l'accueil, cf. tick)
        self.hint = {"offered": False, "text": None, "hebrew": False}
        self.answer_frame = False
        # Transitions et félicitations, voix comprise (cf. intros.recorded), données par le routeur ; dites à la
        # volée sinon. unused : celles pas encore dites dans la séance (cf. line).
        self.lines: dict[str, list[dict]] = {key: [{**entry, "pcm": None} for entry in texts]
                                             for key, texts in RECORDED_LINES.items()}
        self.congratulations: list[dict] = [{**entry, "pcm": None} for entry in CONGRATULATIONS_TEXTS]
        self.unused: dict[str, list[dict]] = {}

    def make_teacher(self, voice: str, count: int) -> GeminiLive:
        return GeminiLive(voice, prompts.without_language_mode(prompts.expression_text_instructions(count)),
                          prompts.EXPRESSION_TEXT_START, [self.TOOL])

    @property
    def current(self) -> Item | None:
        return self.items[self.asked - 1] if self.asked else None

    async def on_started(self) -> None:
        log.info("Séance « expression libre » (page texte) lancée · voix %s · leçon %s · %s", self.live.voice,
                 self.lesson, [(i.lesson, i.question, i.answer, [t["id"] for t in i.topics], len(i.hints))
                               for i in self.items])
        await self.to_browser({"type": "score", "score": self.score, "event": None})

    async def tick(self, now: float) -> None:
        # L'accueil dit (sa voix jouée), la première question est posée, sans attendre l'élève.
        if (not self.first_served and self.turn.segments and not self.turn.open and self.playback_until <= now
                and not self.judging):
            self.first_served = True
            await self.close_intro()
            self.background.append(asyncio.create_task(self.serve_question()))

    async def record(self, ok: bool) -> None:
        self.score[self.KIND]["ok" if ok else "ko"] += 1
        self.score_events += 1
        await self.to_browser({"type": "score", "score": self.score, "event": {
            "kind": self.KIND, "ok": ok, "question": self.asked, "seq": self.score_events}})

    # --- fonctions du prof ----------------------------------------------------

    async def on_tool_call(self, call: dict) -> None:
        if call["name"] == self.TOOL["name"]:
            # L'élève a demandé au prof de passer à la suite ; l'application l'annonce elle-même.
            await self.live.tool_response(call["id"], call["name"], {"consigne": self.SKIPPED_BY_TEACHER}, silent=True)
            await self.skip_question()
            return
        await super().on_tool_call(call)

    # --- enchaînement ---------------------------------------------------------

    def line(self, key: str) -> dict:
        """Une transition (cf. intros.EXPRESSION_SUCCESS_TEXTS, EXPRESSION_SKIP_TEXTS), jamais deux fois la même dans la
        séance tant qu'il en reste (cf. demande explicite du user)."""
        if not self.unused.get(key):
            self.unused[key] = random.sample(self.lines[key], len(self.lines[key]))
        return self.unused[key].pop()

    async def next_question(self) -> Item | None:
        """Ferme les fenêtres de la question en cours et affiche la suivante (None s'il n'y en a plus : fin)."""
        if self.asked >= len(self.items):
            await self.finish()
            return None
        if self.asked:
            await self.close_windows()
        self.asked += 1
        item = self.current
        log.info("%s %d/%d : %s", self.KIND, self.asked, len(self.items), self.describe(item))
        self.evaluated = self.solved = False
        self.heard = ""
        self.hint = {"offered": bool(item.hints), "text": None, "hebrew": False}
        messages = [{"type": "hint", "hint": self.hint}, {"type": "exercise", "exercise": self.exercise_message(item)}]
        if self.closing:
            self.pending = messages
        else:
            for message in messages:
                await self.to_browser(message)
        await self.set_answering(True)
        return item

    def describe(self, item: Item) -> str:
        return (f"{item.question} · réponse type {item.answer} · sujets {[t['id'] for t in item.topics]} · indices "
                f"{[h['text'] for h in item.hints]}")

    def exercise_message(self, item: Item) -> dict:
        return {"number": self.asked, "question": item.question,
                "courses": [{key: t[key] for key in ("short", "label", "details", "course")} for t in item.topics],
                "check": sentence_check(item.answer, item.lesson, self.lesson)}

    async def serve_question(self) -> None:
        """La question suivante à l'écran, dite par l'application, et pour le prof une simple note (il ne parle pas) ;
        plus de question : la séance finit, le prof dit l'au revoir fixe (cf. TextTeacher.end)."""
        item = await self.next_question()
        if item is None:
            await self.live.app_message(prompts.NO_MORE_QUESTIONS)
            return
        await self.live.note(prompts.expression_text_exercise(self.asked, item.question, item.french, item.answer))
        await self.say({"text": item.question, "french": item.french, "hebrew": item.question, "spoken": "he"})

    async def finish(self) -> None:
        if not self.finished:
            self.finished = True
            await self.set_answering(False)
            await self.to_browser({"type": "hint", "hint": {"offered": False, "text": None, "hebrew": False}})
            await self.to_browser({"type": "phase", "phase": "done"})

    async def close_windows(self) -> None:
        """La fenêtre de la réponse se ferme de bas en haut, puis la question suivante s'écrit au tableau (cf.
        question.py)."""
        await self.to_browser({"type": "closing"})
        self.closing, self.pending = True, None

        async def clear() -> None:
            await asyncio.sleep(CLOSING_SECONDS)
            await self.to_browser({"type": "exercise", "exercise": None})
            await self.to_browser({"type": "question", "question": None})  # fin de la fermeture
            self.closing = False
            if self.pending:
                messages, self.pending = self.pending, None
                for message in messages:
                    await self.to_browser(message)

        self.background.append(asyncio.create_task(clear()))

    async def skip_intro(self) -> None:
        """« Passer l'intro » coupe l'accueil et pose tout de suite la première question (cf.
        TeacherSession.skip_intro)."""
        if not self.intro_skippable:
            return
        log.info("accueil passé par l'élève")
        await self.close_intro()
        await self.cut_teacher()
        if not self.first_served:
            self.first_served = True
            # En tâche de fond : la question dite, le message du navigateur n'attend pas sa voix.
            self.background.append(asyncio.create_task(self.serve_question()))

    async def skip_question(self) -> None:
        """« Question suivante », ou la demande au prof : une transition sans félicitation (pas après la dernière
        question : l'au revoir), puis la question suivante."""
        if not self.first_served:
            self.first_served = True
            await self.close_intro()
        elif self.asked < len(self.items):
            await self.say(self.line(self.SKIP))
        await self.serve_question()

    async def on_browser_message(self, data: dict) -> None:
        if data.get("type") == "hint":
            await self.show_hint()
            return
        # « Question suivante » : après une évaluation, ou pour passer la question en cours.
        if data.get("type") != "next" or not self.current or self.closing or self.finished or self.judging:
            return
        await self.cut_teacher()
        await self.skip_question()

    async def show_hint(self) -> None:
        """L'indice, un seul, tiré au hasard parmi ceux de la question (cf. hints_for, demande explicite du user)."""
        if self.current and self.hint["offered"] and not self.hint["text"] and self.current.hints:
            hint = random.choice(self.current.hints)
            log.info("indice affiché : %s", hint["text"])
            self.hint = {"offered": True, **hint}
            await self.to_browser({"type": "hint", "hint": self.hint})

    async def set_answering(self, answering: bool) -> None:
        self.answering = answering
        await self.to_browser({"type": "answering", "answering": answering})

    async def on_user_text(self, text: str) -> None:
        self.heard += text
        if self.answering and not self.answer_frame and text.strip():
            # Il prend la parole pour répondre : la fenêtre « Réponse » s'ouvre (cf. question.py).
            self.answer_frame = True
            await self.to_browser({"type": "answer_frame"})

    # --- tri et jugement ------------------------------------------------------

    async def on_student_text(self, text: str, spoken: bool = False, corrected: bool = False) -> None:
        if self.judging and text and is_attempt(text):
            # Une réponse arrivée pendant qu'une autre est jugée (envoyée en double) : ignorée, plutôt que partie au
            # prof, qui la prendrait pour une réplique.
            log.info("réponse ignorée, une autre est en cours de jugement : %s", text)
            return
        if (not text or self.started_at is None or self.current is None or self.finished or self.closing
                or self.judging or self.solved):
            await super().on_student_text(text, spoken, corrected)
            return
        attempt = is_attempt(text)
        log.info("tri : %s", "réponse de l'élève" if attempt else "adressée au prof")
        if not attempt:
            self.audio_phonetic = ""  # adressée au prof : sa prononciation n'est pas jugée
            await self.live.note(self.ADDRESSED)
            await super().on_student_text(text, spoken, corrected)
            return
        self.judging = True
        try:
            await self.judge(text, spoken, corrected)
        finally:
            self.judging = False

    async def judge(self, text: str, spoken: bool, corrected: bool) -> None:
        """La réponse de l'élève jugée par les juges en parallèle, réunis par le code (cf. expression_judges). La
        prononciation, lancée en même temps, est abandonnée si la grammaire a une faute (cf. demande explicite du
        user) ; attendue si tout le reste est bon ; si seule la réponse est en faute, ses fautes s'ajoutent à l'écran à
        leur arrivée (cf. late_pronunciation). Réussie : une transition (ou, après la dernière question, une
        félicitation), puis la question suivante ; ratée : la phrase de résumé du juge le plus prioritaire, puis la
        conversation."""
        await self.on_event(LiveEvent("user_text", f"{text} "))
        phonetic = self.audio_phonetic if spoken else ""
        self.audio_phonetic = ""
        await self.live.student_text(text, spoken, corrected, respond=False)
        self.attempts += 1
        item, attempt = self.current, self.attempts
        inputs = self.judge_inputs(item)
        pronunciation = (asyncio.create_task(mispronounced(text, phonetic, self.pronunciation_model))
                         if phonetic and self.pronunciation_model else None)
        if pronunciation:
            self.background.append(pronunciation)
        names = self.JUDGE_NAMES
        verdicts = dict(zip(names, await asyncio.gather(*(self.VERDICTS.judge(name, inputs, text)
                                                          for name in names))))
        if pronunciation and not verdicts["grammaire"]["ok"]:
            log.info("faute de grammaire : prononciation abandonnée")
            pronunciation.cancel()
            pronunciation = None
        elif pronunciation and self.VERDICTS.aggregate(verdicts)["ok"]:
            verdicts["prononciation"] = pronunciation_verdict(await pronunciation)
            pronunciation = None
        result = self.VERDICTS.aggregate(verdicts)
        self.evaluated = True
        await self.show_evaluation(text, result)
        succeeded = result["ok"]
        await self.record(succeeded)
        await self.set_answering(False)
        if succeeded:
            self.solved = True
            self.hint = {**self.hint, "offered": False}
            await self.to_browser({"type": "hint", "hint": self.hint})
            await self.succeed(item)
            return
        if pronunciation:
            self.background.append(asyncio.create_task(self.late_pronunciation(pronunciation, verdicts, text,
                                                                               attempt)))
        # Le prof sait pourquoi, si l'élève le lui demande (cf. completion_judges.teacher_note).
        if note := teacher_note(result):
            await self.live.note(note)
        await self.say({"text": result["summary"] or self.VERDICTS.FAILED_REPLY})

    def judge_inputs(self, item: Item) -> dict:
        """Ce que reçoivent les juges, en plus de la réponse de l'élève."""
        return {"question": item.question, "reponse_type": item.answer}

    async def succeed(self, item: Item) -> None:
        """Réponse réussie : une transition (ou, après la dernière question, une félicitation), puis la suivante."""
        last = self.asked >= len(self.items)
        await self.say(random.choice(self.congratulations) if last else self.line(self.SUCCESS))
        await self.serve_question()

    async def late_pronunciation(self, pronunciation: asyncio.Task, verdicts: dict, text: str, attempt: int) -> None:
        """Affichage en deux temps (cf. question.QuestionSession.late_pronunciation) : les fautes de prononciation,
        arrivées après le verdict, s'ajoutent à l'évaluation affichée ; le prof n'en parle pas."""
        found = await pronunciation
        if attempt != self.attempts or self.closing or self.finished:
            return
        result = self.VERDICTS.aggregate({**verdicts, "prononciation": pronunciation_verdict(found)})
        log.info("prononciation arrivée après le verdict : %s", result["dimensions"][-1])
        await self.show_evaluation(text, result)

    async def show_evaluation(self, text: str, result: dict) -> None:
        """L'évaluation dans la fenêtre de la réponse, sur le verbatim déjà écrit (cf. StudentAnswer), comme en
        complétion : fautes surlignées et commentées, puis les puces."""
        await self.to_browser({"type": "exchange", "kind": "evaluation", "evaluation": {
            "answer": align_error_words(text.strip(), result["errors"]), "errors": result["errors"],
            "dimensions": result["dimensions"]}})

    async def say(self, entry: dict) -> None:
        """Une réplique de l'application ({"text"}, et pour une transition ou une question sa traduction, et sa voix
        enregistrée s'il y en a une), dite à la place du prof et gardée dans son historique (cf. TextTeacher.say)."""
        if entry.get("french"):
            self.known_translations[entry["text"]] = entry
        await self.live.say({"text": entry["text"], "pcm": entry.get("pcm")})
