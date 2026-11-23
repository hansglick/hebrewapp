"""Tâche « Question » (cf. demande explicite du user), dans le gabarit de la déclinaison : l'application tire
SENTENCES_PER_ROUND phrases des leçons cochées et les écrit au tableau, chacune avec sa cible surlignée (les mots qui
portent l'information demandée, cf. scripts/build_revision_question_targets.py) ; l'élève pose à voix haute la
question qui a cette phrase pour réponse, et dont la réponse est justement la cible. Le prof relève les fautes de
langue, un modèle rapide (cf. judges.judge_sentence) juge si la question vise bien la cible et s'adresse à l'élève (« je » →
« tu », « nous » → « vous »). Réussie, l'application enchaîne d'elle-même ; ratée, le prof commente et l'élève
retente de vive voix ou passe avec « Question suivante ».

Indice : le mot interrogatif en français (« où ? »), seulement à la demande. Une pastille l'offre quand l'élève a
déjà raté la phrase, hésite (plus de HESITATION_SECONDS de silence après la consigne) ou dit qu'il ne sait pas ; le
prof n'en parle jamais.

Page texte (cf. judge_by_app, demande explicite du user) : l'application fait tout, le prof ne parle que dans la
conversation. Un accueil enregistré (plusieurs versions, cf. intros.QUESTION_INTROS), passable par « Passer l'intro » ;
la première phrase s'affiche dès qu'il est fini. Chaque réplique de l'élève est triée (cf. is_attempt) ; une question
est jugée par deux juges, la consigne et la grammaire, et la prononciation en SHARP (cf. question_judges), sauf si elle
est l'une des questions attendues (cf. expected). Réussie : une transition enregistrée (félicitation et annonce de la
suivante, cf. intros.QUESTION_SUCCESS_TEXTS), puis la phrase suivante ; ratée : la phrase de résumé du premier juge en
faute. Les phrases tirées sont aussi diverses que possible (cf. family, draw_items).

Messages propres à la tâche (backend → navigateur, en plus de ceux de session.py) :
  {"type": "exercise", "exercise": {"number": int, "sentence", "spans": [[début, fin]]} | null}
  {"type": "hint", "hint": {"offered": bool, "text": str | null}}
  {"type": "evaluation", "evaluation": {"answer", "errors"} | null}
  {"type": "closing"}, {"type": "score", ...}, {"type": "answering", ...}, {"type": "language", ...},
  {"type": "first_turn_done"}, {"type": "phase", "phase": "done"}   (cf. declension.py)
  {"type": "question", "question": null}                             (fin de la fermeture des fenêtres)
  {"type": "answer_frame"}             (l'élève prend la parole une première fois : la fenêtre « Réponse » apparaît)
Navigateur → backend : {"type": "next"}, {"type": "hint"}, {"type": "language", "language": "he" | "fr"}.
"""

import asyncio
import logging
import random
import time
from dataclasses import dataclass

from fastapi import WebSocket

from app.revision_agent import prompts, question_judges
from app.revision_agent.completion import LATIN_WORD, QUESTION_LATIN_WORDS, hebrew_words
from app.revision_agent.completion_judges import pronunciation_verdict, teacher_note
from app.revision_agent.comprehension import LANGUAGE_TOOL, LANGUAGES
from app.revision_agent.config import DEFAULT_LANGUAGES
from app.revision_agent.evaluation import HEBREW_LETTER, align_error_words, hebrew_answer, letters
from app.revision_agent.expression import ANSWER, CLOSING_SECONDS, RETRY_TOOL, RETRY_VERDICT, TEACHER_IDLE_TIMEOUT
from app.revision_agent.gemini_live import GeminiLive, LiveEvent
from app.revision_agent.completion_judges import PRONUNCIATION_SUMMARY
from app.revision_agent.intros import (CONGRATULATIONS_TEXTS, INTRO_TTS_MODEL, INTRO_VOICE, QUESTION_INTROS,
                                       QUESTION_SKIP, QUESTION_SKIP_TEXTS, QUESTION_SUCCESS, QUESTION_SUCCESS_TEXTS,
                                       RECORDED_LINES)
from app.revision_agent.judges import error_list, judge_sentence, mispronounced, no_fault, sense_errors, teacher_errors
from app.revision_agent.checks import sentence_check
from app.revision_agent.draws import RECENCY_HALF_LIFE, draw
from app.revision_agent.passages import lesson_number
from app.revision_agent.schema import (NO_RESPELL, as_json, farewell, pronunciation_judge, step, teacher, teacher_voice,
                                       transcription)
from app.revision_agent.transcribe import TEACHER_CONTEXT
from app.revision_agent.session import TeacherSession
from app.revision_agent.utterances import lesson_utterances, sentence_key, word_span

log = logging.getLogger("revision_agent.question")

SENTENCES_PER_ROUND = 6  # comme la déclinaison
HESITATION_SECONDS = 5  # silence de l'élève après la consigne au-delà duquel l'indice lui est offert
TEACHER_START_TIMEOUT = 4  # après une réussite, délai laissé au prof pour commencer à féliciter l'élève

NEXT_SENTENCE_TOOL = {
    "name": "phrase_suivante",
    "description": "Passe à la phrase suivante : ferme les fenêtres de la phrase en cours, affiche la nouvelle à "
                   "l'écran de l'élève (sa cible surlignée) et te renvoie l'exercice (phrase, cible, question "
                   "attendue, à ne jamais dire).",
    # Bloquante : le prof attend l'exercice avant de donner la consigne.
}

QUESTION_EVALUATION_TOOL = {
    "name": "evaluer_question",
    "description": "Affiche à l'écran de l'élève l'évaluation de sa question : sa question, ses fautes surlignées et "
                   "commentées.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "nouvel_essai": RETRY_VERDICT,
            "reponse_eleve": ANSWER,
            "fautes_langue": error_list(
                "Chaque faute de langue de la question, dans l'ordre : verbe mal conjugué, accord oublié, mot mal "
                "dit… ([] s'il n'y en a pas). Pas le choix du mot interrogatif ni de la personne : l'application "
                "les juge elle-même"),
        },
        "required": ["nouvel_essai", "reponse_eleve", "fautes_langue"],
    },
    "behavior": "NON_BLOCKING",
}

HESITATION_TOOL = {
    "name": "eleve_bloque",
    "description": "L'élève dit qu'il ne sait pas, qu'il ne trouve pas, ou demande de l'aide pour la phrase en cours.",
}

# La visée de la question : sa contrainte, jugée à part (cf. judges.judge_sentence, demande explicite du user).
TARGET_EXERCISE = ("Exercice : l'élève voit une phrase hébraïque (phrase) dont une partie, la cible, est surlignée ; il "
                   "doit poser à voix haute la question dont la réponse est justement la cible, la phrase en étant la "
                   "réponse naturelle (questions_attendues : la ou les questions attendues). Sa phrase est sa "
                   "question.")
TARGET = {"contrainte": """la question de l'élève vise bien la cible :
  - sa réponse doit être exactement l'information de la cible : un autre mot interrogatif qui demande autre chose
    (« qui ? » au lieu de « où ? ») ou une question sur une autre partie de la phrase est faux ;
  - toute formulation qui demande la même information est juste, même différente des questions attendues
    (« איפה את גרה? », « באיזו עיר את גרה? », « את גרה איפה? »), même avec des mots plus avancés ;
  - la question s'adresse à la personne qui a dit la phrase : une phrase à la 1re personne (אני, אנחנו, לי, שלי…)
    appelle une question à la 2e (« tu », « vous » : את / אתה, אתם / אתן, לך…), et inversement. Garder « je » ou
    « nous » est faux. Le genre suit celui de la phrase quand il s'entend, sinon les deux genres sont justes ;
  - une question fermée (oui / non) ou une simple répétition de la phrase est fausse.
  Les commentaires ne donnent JAMAIS la question attendue, ni le bon mot interrogatif (« ta question porte sur la
  personne, pas sur l'information surlignée », « tu dois t'adresser à lui : pas « je » mais la 2e personne »)."""}


@dataclass
class Item:
    lesson: str
    sentence: str  # la phrase affichée, réponse de la question
    target: list[str]  # morceaux de la phrase qui portent l'information demandée
    spans: list[tuple[int, int]]  # leur position dans sentence
    hint: str  # mot interrogatif en français (« où ? »)
    questions: list[str]  # questions attendues (deux, rarement, pour une même cible)
    interrogative: str

    @property
    def double(self) -> bool:
        """Une question double (deux morceaux de cible : « combien de … et combien de … »)."""
        return len(self.target) > 1


# La famille d'un mot interrogatif (cf. family) : son mot de base, איזו et אילו rangés avec איזה.
INTERROGATIVES = ("מה", "מי", "איפה", "מאיפה", "מתי", "למה", "איך", "כמה", "איזה", "איזו", "אילו", "לאן")
SAME_FAMILY = {"איזו": "איזה", "אילו": "איזה"}
ATTACHED = "בלמ"  # prépositions collées au mot interrogatif (למי, במה, באיזו, ממי)


def family(interrogative: str) -> tuple[str, str]:
    """Le mot interrogatif de base et sa préposition (cf. demande explicite du user : des phrases aussi diverses que
    possible) : « עם אילו חברים » → (איזה, עם), « למי » → (מי, ל), « בן כמה » → (כמה, בן), « איפה » → (איפה, rien)."""
    tokens = interrogative.split()
    for i, token in enumerate(tokens):
        if token in INTERROGATIVES:
            return SAME_FAMILY.get(token, token), " ".join(tokens[:i])
        if len(token) > 2 and token[0] in ATTACHED and token[1:] in INTERROGATIVES:
            return SAME_FAMILY.get(token[1:], token[1:]), " ".join([*tokens[:i], token[0]])
    return interrogative, ""


def items_for(lesson: str, u: dict) -> list[Item]:
    """Un exercice par cible de l'énoncé ; deux questions de même cible n'en font qu'un, qui les accepte toutes deux
    (cf. demande explicite du user)."""
    by_target: dict[tuple[str, ...], list[dict]] = {}
    for q in u.get("questions") or []:
        if q.get("target"):
            by_target.setdefault(tuple(q["target"]), []).append(q)
    items = []
    for target, questions in by_target.items():
        spans = [word_span(u["text"], piece) for piece in target]
        if all(spans):
            items.append(Item(lesson, u["text"], list(target), spans, questions[0]["hint"],
                              [q["he"] for q in questions], questions[0]["interrogative"]))
    return items


def draw_items(lesson: str) -> list[Item]:
    """Les SENTENCES_PER_ROUND phrases de la séance (moins s'il n'y en a pas assez), dans l'ordre du tirage (cf.
    draws.draw, demande explicite du user) : celles de la leçon choisie et des leçons antérieures, chacune tirée selon
    la récence de sa leçon, aussi diverses que possible : d'une famille de mot interrogatif pas encore prise si
    possible, puis d'une préposition pas encore prise (cf. family) ; jamais deux fois la même phrase, ni une simple
    variante (cf. sentence_key) ; une question double au plus."""
    level = lesson_number(lesson)
    if level is None:
        return []

    def novelty(item: Item, picked: list[Item]) -> int:
        base, preposition = family(item.interrogative)
        taken = [family(p.interrogative) for p in picked]
        return 2 * (base not in {b for b, _ in taken}) + (preposition not in {p for _, p in taken})

    items = [i for code, u in lesson_utterances(lesson) for i in items_for(code, u)]
    return draw(items, level, SENTENCES_PER_ROUND, lambda item: item.lesson, novelty,
                allowed=lambda item, picked: not (item.double and any(p.double for p in picked)),
                key=lambda item: sentence_key(item.sentence))


def expected(question: str, item: Item) -> bool:
    """La question de l'élève est-elle l'une des questions attendues, au mot près (sans nikkoud ni ponctuation) ?"""
    said = [w for w in (letters(word) for word in question.split()) if w]
    return any(said == [w for w in (letters(word) for word in q.split()) if w] for q in item.questions)


# Tri de la page texte (cf. demande explicite du user) : la réponse attendue est elle-même une question, en hébreu ;
# seule la langue décide. Une réplique est adressée au prof si elle n'a aucun mot hébreu, ou au moins
# QUESTION_LATIN_WORDS mots en lettres latines (du français), et au moins autant que de mots hébreux (cf.
# completion.is_attempt, sans sa règle des questions en hébreu) ; sinon, c'est une question à juger.
def is_attempt(text: str) -> bool:
    said = hebrew_words(text)
    if not said:
        return False
    latin = LATIN_WORD.findall(text)
    return not (len(latin) >= QUESTION_LATIN_WORDS and len(latin) >= len(said))


def schema(config: str = "sharp") -> dict:
    """Le schéma de la tâche (cf. schema.py), page texte, config SHARP (« sharp ») ou SHARP wo prononciation
    (« sharp_wo_pronunciation » : ni phonétique ni juge de prononciation), sur un exemple : la phrase « אני גרה בתל
    אביב. », sa cible בתל אביב, et une question avec une faute d'accord (גר)."""
    pronunciation = config != "sharp_wo_pronunciation"
    item = Item("0.10", "אני גרה בתל אביב.", ["בתל אביב"], [(7, 15)], "où ?", ["איפה את גרה?"], "איפה")
    inputs = {"phrase": item.sentence, "cible": " … ".join(item.target), "questions_attendues": item.questions}
    heard = "איפה את גר?"
    phonetic = "eifo at gar"
    instructions = prompts.without_language_mode(prompts.question_text_instructions(SENTENCES_PER_ROUND))
    ok = {"ok": True, "commentaire": "", "resume": ""}
    grammar = {"ok": False, "fautes": [{"mot": "גר", "commentaire": "Le verbe ne s'accorde pas avec את, au féminin."}],
               "resume": "שים לב לפועל, הוא לא מתאים לאת."}
    words = [{"mot": mot, "correct": correct, "entendu": correct, "faute": False, "remarque": False}
             for mot, correct in [("איפה", "eifo"), ("את", "at"), ("גר", "gar")]]
    first = {"consigne": ok, "grammaire": {**grammar, "commentaire": ""}}
    shown = question_judges.aggregate(first)
    spoken = transcription(heard, heard, phonetic, item.sentence, TEACHER_CONTEXT, role="4", respell=False)
    if not pronunciation:
        spoken = spoken[:1]
    versions = "\n\n".join(f"{entry['text']}\n{entry['french']}" for entry in QUESTION_INTROS)
    successes = "\n".join(f"{entry['text']} · {entry['french']}" for entry in QUESTION_SUCCESS_TEXTS)
    skips = "\n".join(f"{entry['text']} · {entry['french']}" for entry in QUESTION_SKIP_TEXTS)
    congratulations = "\n".join(f"{entry['text']} · {entry['french']}" for entry in CONGRATULATIONS_TEXTS)

    def judge_step(name: str, role: str, title: str, output: dict) -> dict:
        prompt, _, model, _ = question_judges.JUDGES[name]
        return step("model", role, model=model, source="question_judges.judge", title=title,
                    hint=f"Réflexion « {question_judges.THINKING.get(name, 'minimal')} ».", system=prompt,
                    message=question_judges.judge_request(inputs, heard), output=as_json(output))

    judges = [[judge_step("consigne", "6a · Juge de la consigne", "La question demande-t-elle la cible ?", ok)],
              [judge_step("grammaire", "6b · Juge de la grammaire", "Fautes de langue, mot par mot", grammar)]]
    if pronunciation:
        judges.append([pronunciation_judge("6c · Juge de prononciation", heard, phonetic, words,
                                           what="Les mots sont-ils bien prononcés ? Compare la phonétique entendue (4b) "
                                                "à la prononciation correcte de la transcription. Seules les fautes "
                                                "comptent : les remarques vertes ne s'affichent pas.")])
        aggregation = ("affichage en deux temps : si la consigne ou la grammaire est fausse, l'évaluation s'affiche et "
                       "l'application répond sans attendre la prononciation, dont les fautes s'ajoutent à l'écran à "
                       "leur arrivée ; les deux bonnes, on l'attend",
                       f"prononciation en faute : la réplique est un modèle du code, « {PRONUNCIATION_SUMMARY} »")
    else:
        aggregation = ()
    order = "consigne, grammaire" + (", prononciation" if pronunciation else "")
    return {
        "title": "Question · SHARP" + ("" if pronunciation else " wo prononciation"),
        "intro": "L'élève voit une phrase hébraïque dont une partie, la cible, est surlignée, et pose à voix haute la "
                 f"question dont la réponse est la cible. Mode texte, {SENTENCES_PER_ROUND} phrases par séance. "
                 "L'application accueille l'élève, tire et enchaîne les phrases, trie chaque réplique, et juge "
                 f"elle-même chaque question : {len(judges)} juges en parallèle ({order}), réunis par le code, qui "
                 "choisit la réplique. Le prof ne parle que dans la conversation, quand l'élève lui parle."
                 + ("" if pronunciation else " Ni transcription phonétique ni juge de prononciation."),
        "flow": [
            [[step("code", "0 · Accueil enregistré", source="intros.QUESTION_INTROS · intro",
                   title="L'application accueille l'élève",
                   text=f"Une version sur {len(QUESTION_INTROS)}, tirée au hasard, en hébreu ; sa traduction affichée "
                        "dessous. Sans question finale : la première phrase s'affiche dès qu'elle est dite.",
                   hint=f"Écrite à la main, voix enregistrée ({INTRO_VOICE}, {INTRO_TTS_MODEL}) ; avec un autre "
                        "modèle de voix, le même texte dit à la volée. Le bouton « Passer l'intro › » la coupe et "
                        "affiche aussitôt la première phrase.",
                   parts=(("Les versions", versions),))]],
            [[step("code", "1 · Les phrases", source="question.draw_items · draws.draw · family",
                   title="L'application tire les phrases, aussi diverses que possible",
                   text=f"{SENTENCES_PER_ROUND} phrases de la leçon choisie et des leçons antérieures, chacune avec "
                        "sa cible et la ou les questions attendues (préparées d'avance, cf. "
                        "scripts/build_revision_question_targets.py), chacune tirée selon la récence de sa leçon (son "
                        f"poids divisé par deux tous les {RECENCY_HALF_LIFE} leçons d'écart).",
                   items=("une famille de mot interrogatif différente pour chaque phrase tant qu'il en reste (quoi, "
                          "qui, où, d'où, quand, pourquoi, comment, combien, quel, vers où), איזו et אילו avec איזה",
                          "puis une préposition différente (עם, את, ל, ב, על, בן…)",
                          "jamais deux fois la même phrase, une question double au plus"),
                   hint="Quelques millisecondes, sans modèle : faites au lancement, pendant l'accueil.")]],
            [[step("code", "2 · La phrase s'affiche", source="QuestionSession.serve_sentence · next_sentence",
                   title="La phrase au tableau, sa cible surlignée",
                   text="La première après l'accueil ; les suivantes après la transition. Le prof ne dit rien : il "
                        "reçoit une note (la phrase, sa cible, la question attendue à ne jamais dire).",
                   items=("au tableau, la phrase s'écrit en flux, de droite à gauche, la cible surlignée ; elle "
                          "s'efface au passage à la phrase suivante",
                          f"indice, à la demande : le mot interrogatif en français ; la pastille l'offre après une "
                          f"question ratée, ou {HESITATION_SECONDS} s de silence"),
                   parts=(("Note au prof (exemple)", prompts.question_text_exercise(1, item.sentence, inputs["cible"],
                                                                                    item.questions)),))]],
            [[step("student", "3 · L'élève", title="Pose sa question, ou parle au prof",
                   text="Touche le bouton rond, puis, à « Parlez », dit sa question ; touche le carré pour envoyer. Il "
                        "peut aussi l'écrire, ou corriger la transcription au crayon et la renvoyer.")]],
            spoken,
            [[step("code", "5 · Tri : une question, ou une réplique au prof ?", source="question.is_attempt",
                   title="Le code décide, d'après la langue seulement",
                   text="La réponse attendue est elle-même une question en hébreu : seule la langue compte. La "
                        "réplique est adressée au prof si :",
                   items=("elle n'a aucun mot hébreu",
                          f"ou au moins {QUESTION_LATIN_WORDS} mots en lettres latines (du français), et au moins "
                          "autant que de mots hébreux"),
                   hint="Sinon, c'est une question à juger, même une question au prof posée en hébreu. Adressée au "
                        "prof : il y répond en français, sans donner la solution.",
                   parts=(("Note au prof : adressée au prof", prompts.QUESTION_ADDRESSED),))],
             [step("code", "5b · Une question attendue ?", source="question.expected",
                   title="Identique à une question attendue : réussie sans les juges",
                   text="Au mot près, sans nikkoud ni ponctuation."
                        + (" La prononciation reste jugée." if pronunciation else ""))]],
            judges,
            [[step("code", "7 · Le code réunit les verdicts", source="question_judges.aggregate",
                   title="Le verdict de l'application, et sa réplique",
                   text="Réussie seulement si tous les juges sont bons. Sinon, toutes les fautes s'affichent, et la "
                        f"réplique est la phrase de résumé du premier juge en faute, dans cet ordre : {order}.",
                   items=aggregation + (
                       "fenêtre de la réponse : la question de l'élève, ses mots fautifs surlignés et commentés, et "
                       "une puce par axe en faute (" + ", ".join(d["name"] for d in shown["dimensions"])
                       + (", Prononciation" if pronunciation else "") + ")",
                       "suivi de la séance : question réussie ou ratée"),
                   parts=(("Les verdicts réunis (exemple)", as_json(shown)),))]],
            [[step("bad", "8a · Question ratée", source="QuestionSession.judge · say",
                   text="La phrase de résumé du juge choisi est dite à la place du prof, et gardée dans son historique. "
                        "C'est la conversation : l'élève redonne sa question (de nouveau triée, puis jugée), parle au "
                        "prof, demande l'indice, ou passe avec « Question suivante » (une transition sans "
                        "félicitation, puis la phrase suivante).",
                   hint="Le prof reçoit aussi le verdict, pour expliquer si l'élève lui demande pourquoi.",
                   output=shown["summary"],
                   parts=(("Note au prof (exemple)", teacher_note(shown)),
                          ("Les transitions après « Question suivante »", skips)))],
             [step("good", "8b · Question réussie", source="intros.QUESTION_SUCCESS_TEXTS · line",
                   text="Une transition en hébreu, félicitation et annonce de la suivante, jamais deux fois la même "
                        "dans la séance : sa voix enregistrée, son verbatim et sa traduction affichés. Le prof ne "
                        "répète pas la question. Puis la phrase suivante (étape 2) ; après la dernière, une "
                        "félicitation, puis l'au revoir.",
                   parts=(("Les transitions", successes), ("Les félicitations (après la dernière)", congratulations)))]],
            [[farewell(f"9 · Au revoir (après la phrase {SENTENCES_PER_ROUND})", "he")]],
        ],
        "notes": [
            NO_RESPELL,
            teacher(instructions, prompts.QUESTION_TEXT_START,
                    "Seulement la conversation : il répond aux répliques que l'élève lui adresse. Il n'accueille pas, "
                    "ne donne aucune consigne, ne juge ni ne commente aucune question ; seule fonction : "
                    "phrase_suivante, si l'élève lui demande de passer.", "question", "he", phonetic=False),
            *teacher_voice("תסתכל טוב על החלק המסומן.", "Regarde bien la partie surlignée.",
                           "Ici, איפה demande un lieu.",
                           {"francais": "Ici, איפה demande un lieu.", "hebreu": "כאן איפה שואל על מקום."}),
            "Langue (page texte, sans mode de langue) : le prof répond en français à une réplique que l'élève lui "
            "adresse, les mots hébreux cités en lettres hébraïques ; les répliques de l'application (accueil, "
            "transitions, phrases de résumé des juges, au revoir) sont en hébreu, leur traduction française dessous.",
            "Deux configs : SHARP (avec la prononciation : phonétique 4b et juge 6c, comme en lecture) et SHARP wo "
            "prononciation (sans eux).",
            f"Les messages affichés sont ceux d'un exemple : la phrase « {item.sentence} », sa cible "
            f"« {inputs['cible']} », et la question « {heard} ». Les instructions système sont celles du code actuel.",
        ],
    }


async def judge_target(item: Item, question: str) -> list[dict]:
    """Problèmes de visée de la question de l'élève ([] si elle vise bien la cible, cf. judges.judge_sentence)."""
    judged = await judge_sentence(TARGET_EXERCISE, {"phrase": item.sentence, "cible": " … ".join(item.target),
                                                    "questions_attendues": item.questions}, question, TARGET)
    return sense_errors(judged, "ta question ne demande pas l'information surlignée")


class QuestionSession(TeacherSession):
    def __init__(self, browser: WebSocket, voice: str, lesson: str, items: list[Item]):
        self.lesson = lesson
        self.items = items[:SENTENCES_PER_ROUND]
        tools = [NEXT_SENTENCE_TOOL, QUESTION_EVALUATION_TOOL, HESITATION_TOOL, RETRY_TOOL, LANGUAGE_TOOL]
        super().__init__(browser, GeminiLive(voice, prompts.question_instructions(len(self.items)),
                                             f"{prompts.QUESTION_START} {prompts.language_mode(DEFAULT_LANGUAGES["question"])}",
                                             tools))
        self.asked = 0  # phrases déjà servies
        # Un essai est attendu (phrase donnée, ou nouvel essai) ; hors de cette phase, c'est la conversation.
        self.answering = False
        self.evaluated = False  # la phrase en cours a déjà été évaluée une fois
        self.failed = False  # la phrase en cours a déjà été ratée une fois
        self.closing = False
        self.pending: list[dict] | None = None
        self.heard = ""  # transcription de ce que l'élève a dit depuis la phrase donnée
        self.language = DEFAULT_LANGUAGES["question"]
        self.first_turn_done = False
        self.score = {"question": {"ok": 0, "ko": 0}}
        self.score_events = 0
        self.finished = False
        self.advance_task: asyncio.Task | None = None
        self.intro_cut = False  # cf. declension.py
        # Question non évaluée par le prof (cf. declension.py) ; silence de l'élève (cf. HESITATION_SECONDS).
        self.attempt_at: float | None = None
        self.turn_started_at = 0.0
        self.nudged = 0
        self.given_at = 0.0  # moment où la phrase en cours a été servie
        self.spoke_at = 0.0  # dernière transcription de l'élève
        self.hint = {"offered": False, "text": None}
        self.answer_frame = False  # la fenêtre « Réponse » est apparue
        # Page texte (cf. judge_by_app) : l'application trie et juge les questions de l'élève, et y répond.
        self.app_judges = False
        self.language_modes = True
        self.judging = False
        self.solved = False  # la question en cours est réussie : l'application enchaîne
        self.attempts = 0  # questions jugées : la prononciation arrivée en retard ne vaut que pour la dernière
        self.first_served = False  # la première phrase est affichée (après l'accueil, cf. tick)
        # Ses transitions et félicitations, voix comprise (cf. intros.recorded), données par le routeur ; dites à la
        # volée sinon. unused : celles pas encore dites dans la séance (cf. line).
        self.lines: dict[str, list[dict]] = {key: [{**entry, "pcm": None} for entry in texts]
                                             for key, texts in RECORDED_LINES.items()}
        self.congratulations: list[dict] = [{**entry, "pcm": None} for entry in CONGRATULATIONS_TEXTS]
        self.unused: dict[str, list[dict]] = {}

    @property
    def current(self) -> Item | None:
        return self.items[self.asked - 1] if self.asked else None

    async def on_started(self) -> None:
        log.info("Séance « question » lancée · voix %s · leçon %s · %s", self.live.voice, self.lesson,
                 [(i.sentence, i.target, i.questions, family(i.interrogative)) for i in self.items])
        if self.language_modes:
            await self.to_browser({"type": "language", "language": self.language})
        await self.to_browser({"type": "score", "score": self.score, "event": None})

    async def on_event(self, event) -> None:
        if not self.asked:
            if event.kind == "interrupted":
                self.intro_cut = True
            elif event.kind == "agent_text":
                self.intro_cut = False
        if event.kind == "agent_text" and not self.turn.open:
            self.turn_started_at = time.monotonic()
        await super().on_event(event)
        if event.kind == "turn_complete" and not self.app_judges:
            await self.check_evaluated()

    async def tick(self, now: float) -> None:
        if (not self.first_turn_done and self.turn.segments and not self.turn.open
                and 0 < self.playback_until <= now):
            self.first_turn_done = True
            await self.to_browser({"type": "first_turn_done"})
        # Page texte : l'accueil dit (sa voix jouée), la première phrase s'affiche, sans attendre l'élève.
        if (self.app_judges and not self.first_served and self.turn.segments and not self.turn.open
                and self.playback_until <= now and not self.judging):
            self.first_served = True
            await self.close_intro()
            await self.serve_sentence()
        # Hésitation : la consigne est dite (page texte : la phrase affichée), le prof se tait, l'élève aussi depuis
        # HESITATION_SECONDS.
        if (self.answering and not self.hint["offered"] and not self.closing and self.attempt_at is None
                and (self.app_judges or self.turn_started_at > self.given_at) and not self.turn.open
                and now - max(self.playback_until, self.spoke_at, self.given_at) > HESITATION_SECONDS):
            log.info("l'élève hésite : indice offert")
            await self.offer_hint()

    # --- indice -----------------------------------------------------------------

    async def offer_hint(self) -> None:
        if self.current and not self.hint["offered"] and not self.finished:
            self.hint = {"offered": True, "text": None}
            await self.to_browser({"type": "hint", "hint": self.hint})

    async def show_hint(self) -> None:
        if self.current and self.hint["offered"] and not self.hint["text"]:
            log.info("indice affiché : %s", self.current.hint)
            self.hint = {"offered": True, "text": self.current.hint}
            await self.to_browser({"type": "hint", "hint": self.hint})

    # --- suivi --------------------------------------------------------------------

    async def record(self, ok: bool) -> None:
        self.score["question"]["ok" if ok else "ko"] += 1
        self.score_events += 1
        await self.to_browser({"type": "score", "score": self.score, "event": {
            "kind": "question", "ok": ok, "question": self.asked, "seq": self.score_events}})

    # --- fonctions du prof ----------------------------------------------------

    async def on_tool_call(self, call: dict) -> None:
        name, args = call["name"], call.get("args") or {}
        respond = lambda response, **kw: self.live.tool_response(call["id"], name, response, **kw)  # noqa: E731
        if self.app_judges and name == NEXT_SENTENCE_TOOL["name"]:
            # Page texte : l'élève a demandé au prof de passer à la suite ; l'application l'annonce elle-même.
            await respond({"consigne": prompts.QUESTION_SKIPPED_BY_TEACHER}, silent=True)
            await self.skip_sentence()
            return
        if name == NEXT_SENTENCE_TOOL["name"]:
            if not self.asked and self.intro_cut:
                log.info("première phrase demandée après un accueil coupé : refusée")
                await respond({"consigne": self.in_mode(prompts.INTRO_CUT)})
                return
            if self.asked and self.answering and not self.evaluated:
                log.info("phrase suivante demandée avant toute réponse : refusée")
                await respond({"consigne": self.in_mode(
                    prompts.question_not_evaluated(self.heard.strip()) if self.attempt_at is not None
                    else prompts.QUESTION_STILL_ANSWERING)})
                return
            self.cancel_advance()
            await respond({"consigne": self.in_mode(await self.next_sentence())})
        elif name == QUESTION_EVALUATION_TOOL["name"]:
            if self.current is None:
                await respond({"resultat": self.in_mode(prompts.NOT_RETRYING)})
                return
            if not self.answering:
                verdict = args.get("nouvel_essai")
                log.info("évaluation pendant la conversation : %s", verdict)
                if verdict != "oui":
                    await respond({"resultat": self.in_mode(prompts.ASK_IF_RETRY if verdict == "incertain"
                                                            else prompts.NOT_RETRYING)})
                    return
            await self.evaluate(args, respond)
        elif name == HESITATION_TOOL["name"]:
            await self.offer_hint()
            await respond({"consigne": self.in_mode(prompts.QUESTION_HESITATION)})
        elif name == RETRY_TOOL["name"]:
            if not self.evaluated:
                await respond({"consigne": self.in_mode(prompts.NOTHING_TO_RETRY)})
                return
            await self.to_browser({"type": "evaluation", "evaluation": None})
            self.heard = ""
            await self.set_answering(True)
            await respond({"consigne": self.in_mode(prompts.RETRY_OPENED_EXPRESSION)})
        elif name == LANGUAGE_TOOL["name"]:
            await self.set_language(LANGUAGES.get(args.get("langue"), self.language))
            await respond({"consigne": prompts.language_mode(self.language)})
        else:
            await super().on_tool_call(call)

    async def evaluate(self, args: dict, respond) -> None:
        """Fautes de langue relevées par le prof, visée jugée par le modèle rapide ; l'évaluation s'affiche dans tous
        les cas. Réussie, l'application enchaîne d'elle-même (cf. advance)."""
        item = self.current
        answer = hebrew_answer(args.get("reponse_eleve"), self.heard)
        language, aim, pronunciation = await asyncio.gather(
            teacher_errors(args, {"fautes_langue": "language"}), judge_target(item, answer), self.pronunciation_errors())
        errors = aim + language + pronunciation
        await self.tell_judged(errors)
        self.evaluated = True
        await self.to_browser({"type": "evaluation", "evaluation": {
            "answer": align_error_words(answer, errors), "errors": errors}})
        succeeded = no_fault(errors)
        await self.record(succeeded)
        await self.set_answering(False)
        if not succeeded and not self.failed:
            self.failed = True
            await self.offer_hint()
        await respond({"resultat": self.in_mode(prompts.QUESTION_TASK_SUCCESS if succeeded
                                                else prompts.QUESTION_FAILED)}, when_idle=True)
        if succeeded:
            self.cancel_advance()
            self.advance_task = asyncio.create_task(self.advance())
            self.background.append(self.advance_task)

    async def check_evaluated(self) -> None:
        """Le prof vient de répondre à une question en hébreu de l'élève sans l'évaluer : on le relance, une fois
        (cf. declension.py)."""
        if (self.answering and not self.evaluated and self.attempt_at is not None
                and self.turn_started_at > self.attempt_at and self.nudged != self.asked and not self.finished):
            self.nudged = self.asked
            log.info("question de l'élève non évaluée : relance du prof")
            await self.live.app_message(self.in_mode(prompts.question_not_evaluated(self.heard.strip())))

    # --- enchaînement ---------------------------------------------------------

    async def advance(self) -> None:
        """Sert la phrase suivante dès que le prof a fini de féliciter l'élève (cf. declension.py)."""
        speaking = lambda: self.turn.open or self.playback_until > time.monotonic()  # noqa: E731
        deadline = time.monotonic() + TEACHER_START_TIMEOUT
        while not speaking() and time.monotonic() < deadline:
            await asyncio.sleep(0.1)
        deadline = time.monotonic() + TEACHER_IDLE_TIMEOUT
        while speaking() and time.monotonic() < deadline:
            await asyncio.sleep(0.1)
        if self.closing or self.finished:
            return
        instruction = await self.next_sentence()
        await self.live.app_message(self.in_mode(f"{prompts.NEXT_SENTENCE_AFTER_SUCCESS} {instruction}"))

    def cancel_advance(self) -> None:
        if self.advance_task and not self.advance_task.done() and self.advance_task is not asyncio.current_task():
            self.advance_task.cancel()
        self.advance_task = None

    async def next_sentence(self) -> str:
        """Ferme les fenêtres de la phrase en cours, sert la suivante et renvoie la consigne pour le prof."""
        if self.asked >= len(self.items):
            await self.finish()
            return prompts.NO_MORE_SENTENCES
        if self.asked:
            await self.close_windows()
        self.asked += 1
        item = self.current
        log.info("phrase %d/%d : %s · cible %s · %s", self.asked, len(self.items), item.sentence, item.target,
                 item.questions)
        self.evaluated = self.failed = self.solved = False
        self.heard = ""
        self.attempt_at = None
        self.given_at = time.monotonic()
        self.hint = {"offered": False, "text": None}
        messages = [{"type": "hint", "hint": self.hint},
                    {"type": "exercise", "exercise": {"number": self.asked, "sentence": item.sentence,
                                                      "spans": [list(span) for span in item.spans],
                                                      "check": sentence_check(item.sentence, item.lesson,
                                                                              self.lesson)}}]
        if self.closing:
            self.pending = messages
        else:
            for message in messages:
                await self.to_browser(message)
        await self.set_answering(True)
        if self.app_judges:
            return prompts.question_text_exercise(self.asked, item.sentence, " … ".join(item.target), item.questions)
        return prompts.question_exercise(self.asked, item.sentence, " … ".join(item.target), item.questions)

    async def finish(self) -> None:
        if not self.finished:
            self.finished = True
            await self.set_answering(False)
            await self.to_browser({"type": "hint", "hint": {"offered": False, "text": None}})
            await self.to_browser({"type": "phase", "phase": "done"})

    async def close_windows(self) -> None:
        """La fenêtre de la réponse se ferme de bas en haut, puis la phrase suivante s'écrit au tableau (cf.
        declension.py)."""
        await self.to_browser({"type": "closing"})
        self.closing, self.pending = True, None

        async def clear() -> None:
            await asyncio.sleep(CLOSING_SECONDS)
            await self.to_browser({"type": "evaluation", "evaluation": None})
            await self.to_browser({"type": "exercise", "exercise": None})
            # Fin de la fermeture (cf. useRevisionSession, closing).
            await self.to_browser({"type": "question", "question": None})
            self.closing = False
            if self.pending:
                messages, self.pending = self.pending, None
                for message in messages:
                    await self.to_browser(message)

        self.background.append(asyncio.create_task(clear()))

    async def on_browser_message(self, data: dict) -> None:
        if data.get("type") == "language" and data.get("language") in prompts.LANGUAGE_NAMES:
            if data["language"] != self.language:
                await self.set_language(data["language"])
                speaking = await self.cut_teacher()
                await (self.live.app_message if speaking else self.live.note)(prompts.language_switched(self.language))
            return
        if data.get("type") == "hint":
            await self.show_hint()
            return
        # « Question suivante » : après une évaluation, ou pour passer la phrase en cours.
        if data.get("type") != "next" or not self.current or self.closing or self.finished:
            return
        if self.app_judges:
            await self.cut_teacher()
            await self.skip_sentence()
            return
        self.cancel_advance()
        await self.cut_teacher()
        instruction = await self.next_sentence()
        await self.live.app_message(self.in_mode(f"{prompts.NEXT_SENTENCE_BY_BUTTON} {instruction}"))

    async def set_language(self, language: str) -> None:
        log.info("mode de langue : %s", language)
        self.language = language
        await self.to_browser({"type": "language", "language": language})

    def in_mode(self, message: str) -> str:
        # Sans mode de langue (page texte, cf. language_modes) : le message seul.
        return f"{message} {prompts.language_mode(self.language)}" if self.language_modes else message

    async def set_answering(self, answering: bool) -> None:
        self.answering = answering
        await self.to_browser({"type": "answering", "answering": answering})

    async def on_user_text(self, text: str) -> None:
        self.heard += text
        if self.answering and not self.answer_frame and text.strip():
            # Il prend la parole pour répondre : la fenêtre « Réponse » s'ouvre (cf. demande explicite du user).
            self.answer_frame = True
            await self.to_browser({"type": "answer_frame"})
        now = time.monotonic()
        self.spoke_at = now
        # Un essai : de l'hébreu dit pendant que le prof se tait (pas l'écho de sa voix).
        if self.answering and HEBREW_LETTER.search(text) and self.playback_until <= now:
            self.attempt_at = now

    # --- page texte : l'application accueille, trie, juge et répond -----------

    def judge_by_app(self, instructions: str) -> None:
        """Page texte (cf. demande explicite du user) : plus de mode de langue, ni de relecture de l'orthographe ;
        l'application affiche et enchaîne les phrases, trie chaque réplique de l'élève (question à juger, ou adressée
        au prof, cf. is_attempt), juge elle-même ses questions (cf. question_judges) et y répond ; le prof
        (instructions, sans mode de langue) ne parle que dans la conversation."""
        self.app_judges, self.language_modes, self.language = True, False, "he"
        self.respell_spoken = False
        self.live.instructions = instructions
        self.live.start_message = prompts.QUESTION_TEXT_START
        self.live.tools = [NEXT_SENTENCE_TOOL]

    def line(self, key: str) -> dict:
        """Une transition (cf. intros.QUESTION_SUCCESS_TEXTS, QUESTION_SKIP_TEXTS), jamais deux fois la même dans la
        séance tant qu'il en reste (cf. demande explicite du user)."""
        if not self.unused.get(key):
            self.unused[key] = random.sample(self.lines[key], len(self.lines[key]))
        return self.unused[key].pop()

    async def serve_sentence(self) -> None:
        """La phrase suivante à l'écran, et pour le prof une simple note (il ne parle pas) ; plus de phrase : la séance
        finit, le prof dit l'au revoir fixe (cf. TextTeacher.end)."""
        exercise = await self.next_sentence()
        if self.finished:
            await self.live.app_message(prompts.NO_MORE_SENTENCES)
        else:
            await self.live.note(exercise)

    async def skip_intro(self) -> None:
        """Page texte : « Passer l'intro » coupe l'accueil et affiche tout de suite la première phrase (cf.
        TeacherSession.skip_intro)."""
        if not self.app_judges:
            await super().skip_intro()
            return
        if not self.intro_skippable:
            return
        log.info("accueil passé par l'élève")
        await self.close_intro()
        await self.cut_teacher()
        if not self.first_served:
            self.first_served = True
            await self.serve_sentence()

    async def skip_sentence(self) -> None:
        """« Question suivante », ou la demande au prof : une transition sans félicitation (pas après la dernière
        phrase : l'au revoir), puis la phrase suivante."""
        if not self.first_served:
            self.first_served = True
            await self.close_intro()
        elif self.asked < len(self.items):
            await self.say(self.line(QUESTION_SKIP))
        await self.serve_sentence()

    async def on_student_text(self, text: str, spoken: bool = False, corrected: bool = False) -> None:
        if self.app_judges and self.judging and text and is_attempt(text):
            # Une réponse arrivée pendant qu'une autre est jugée (envoyée en double, vérifié) : ignorée, plutôt que
            # partie au prof, qui la prendrait pour une réplique.
            log.info("réponse ignorée, une autre est en cours de jugement : %s", text)
            return
        if (not self.app_judges or not text or self.started_at is None or self.current is None or self.finished
                or self.closing or self.judging or self.solved):
            await super().on_student_text(text, spoken, corrected)
            return
        attempt = is_attempt(text)
        log.info("tri : %s", "question de l'élève" if attempt else "adressée au prof")
        if not attempt:
            self.audio_phonetic = ""  # adressée au prof : sa prononciation n'est pas jugée
            await self.live.note(prompts.QUESTION_ADDRESSED)
            await super().on_student_text(text, spoken, corrected)
            return
        self.judging = True
        try:
            await self.judge(text, spoken, corrected)
        finally:
            self.judging = False

    async def judge(self, text: str, spoken: bool, corrected: bool) -> None:
        """La question de l'élève jugée par les juges en parallèle, réunis par le code (cf. question_judges) ; l'une
        des questions attendues, réussie sans eux (la prononciation reste jugée). Réussie : une transition (ou, après
        la dernière phrase, une félicitation), puis la phrase suivante ; ratée : la phrase de résumé du juge le plus
        prioritaire, puis la conversation. La prononciation n'est attendue que si les autres juges sont bons ; sinon
        ses fautes s'ajoutent à l'écran à leur arrivée (cf. late_pronunciation)."""
        await self.on_event(LiveEvent("user_text", f"{text} "))
        phonetic = self.audio_phonetic if spoken else ""
        self.audio_phonetic = ""
        await self.live.student_text(text, spoken, corrected, respond=False)
        self.attempts += 1
        item, attempt = self.current, self.attempts
        inputs = {"phrase": item.sentence, "cible": " … ".join(item.target), "questions_attendues": item.questions}
        pronunciation = (asyncio.create_task(mispronounced(text, phonetic, self.pronunciation_model))
                         if phonetic and self.pronunciation_model else None)
        if pronunciation:
            self.background.append(pronunciation)
        names = ("consigne", "grammaire")
        if expected(text, item):
            log.info("question attendue, réussie sans les juges")
            verdicts = {name: question_judges.passed() for name in names}
        else:
            verdicts = dict(zip(names, await asyncio.gather(*(question_judges.judge(name, inputs, text)
                                                              for name in names))))
        if pronunciation and question_judges.aggregate(verdicts)["ok"]:
            verdicts["prononciation"] = pronunciation_verdict(await pronunciation)
            pronunciation = None
        result = question_judges.aggregate(verdicts)
        self.evaluated = True
        await self.show_evaluation(text, result)
        succeeded = result["ok"]
        await self.record(succeeded)
        await self.set_answering(False)
        if succeeded:
            self.solved = True
            self.hint = {**self.hint, "offered": False}
            await self.to_browser({"type": "hint", "hint": self.hint})
            last = self.asked >= len(self.items)
            await self.say(random.choice(self.congratulations) if last else self.line(QUESTION_SUCCESS))
            await self.serve_sentence()
            return
        self.failed = True
        await self.offer_hint()
        if pronunciation:
            self.background.append(asyncio.create_task(self.late_pronunciation(pronunciation, verdicts, text,
                                                                               attempt)))
        # Le prof sait pourquoi, si l'élève le lui demande (cf. completion_judges.teacher_note).
        if note := teacher_note(result):
            await self.live.note(note)
        await self.say({"text": result["summary"] or question_judges.FAILED_REPLY})

    async def late_pronunciation(self, pronunciation: asyncio.Task, verdicts: dict, text: str, attempt: int) -> None:
        """Affichage en deux temps (cf. completion.CompletionSession.late_pronunciation) : les fautes de prononciation,
        arrivées après le verdict, s'ajoutent à l'évaluation affichée ; le prof n'en parle pas."""
        found = await pronunciation
        if attempt != self.attempts or self.closing or self.finished:
            return
        result = question_judges.aggregate({**verdicts, "prononciation": pronunciation_verdict(found)})
        log.info("prononciation arrivée après le verdict : %s", result["dimensions"][-1])
        await self.show_evaluation(text, result)

    async def show_evaluation(self, text: str, result: dict) -> None:
        """L'évaluation dans la fenêtre de la réponse, sur le verbatim déjà écrit (cf. StudentAnswer), comme en
        complétion : fautes surlignées et commentées, puis les puces."""
        await self.to_browser({"type": "exchange", "kind": "evaluation", "evaluation": {
            "answer": align_error_words(text.strip(), result["errors"]), "errors": result["errors"],
            "dimensions": result["dimensions"]}})

    async def say(self, entry: dict) -> None:
        """Une réplique de l'application ({"text"}, et pour une transition sa traduction et sa voix enregistrée), dite
        à la place du prof et gardée dans son historique (cf. TextTeacher.say)."""
        if entry.get("french"):
            self.known_translations[entry["text"]] = entry
        await self.live.say({"text": entry["text"], "pcm": entry.get("pcm")})
