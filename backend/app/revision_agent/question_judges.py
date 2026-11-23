"""Tâche « Question », page texte (cf. demande explicite du user) : la question de l'élève jugée par trois juges en
parallèle — la consigne et la grammaire (ici), la prononciation (judges.mispronounced, comme en lecture, config SHARP
seulement) —, puis réunie par le code (cf. aggregate) : réussie sans aucune faute ; ratée, toutes les fautes
s'affichent et le prof dit la phrase de résumé du juge le plus prioritaire (PRIORITY). Chaque juge écrit la sienne, en
hébreu sans nikkoud ; celle de la prononciation est un modèle rempli par le code (cf. completion_judges).

Les deux juges reçoivent la ou les questions attendues (questions_attendues, préparées d'avance, cf.
scripts/build_revision_question_targets.py) : une référence, l'élève peut en poser une autre. Une question identique à
l'une d'elles est réussie sans les appeler (cf. QuestionSession.judge).

Affichage en deux temps, comme en complétion : on n'attend la prononciation que si la consigne et la grammaire sont
bonnes ; sinon ses fautes s'ajoutent à l'écran à leur arrivée, et le prof n'en parle pas.
"""

import json
import logging

from app.revision_agent.config import QUESTION_GRAMMAR_MODEL, QUESTION_INSTRUCTION_MODEL
from app.revision_agent.judges import faults
from app.revision_agent.translate import translate

log = logging.getLogger("revision_agent.question_judges")

# L'ordre des juges (cf. demande explicite du user) : la réplique du prof est celle du premier en faute.
PRIORITY = ("consigne", "grammaire", "prononciation")
NAMES = {"consigne": "Consigne", "grammaire": "Grammaire", "prononciation": "Prononciation"}

EXERCISE = """Tu es professeur d'hébreu. Ton élève, débutant, fait un exercice de questions : il voit une phrase
hébraïque (phrase) dont une partie, la cible, est surlignée (cible ; plusieurs morceaux séparés par « … » pour une
question double) ; il doit poser à voix haute la question dont la réponse est justement la cible, la phrase en étant la
réponse naturelle. questions_attendues : la ou les questions préparées pour cette cible, une simple référence, juste :
l'élève peut en poser une autre, formulée autrement. question_eleve est sa question, transcrite de l'oral (ou écrite) :
n'en juge JAMAIS l'orthographe, c'est une transcription (ת et ט, כ et ח, ק et כ, א et ע, ו et ב, ס, ש et צ se
valent : סריך est צריך), ni la ponctuation (le « ? » peut manquer) ; lis chaque mot comme le mot qu'il veut visiblement
dire. Chaque juge ne juge que son axe : une faute d'un autre axe ne compte pas ici."""

COMMENT = """en français, court et factuel, tout mot hébreu cité écrit en lettres hébraïques : il nomme la règle
précise enfreinte, pour que l'élève comprenne quoi corriger (« après כמה vient directement le nom compté », « l'adjectif
d'un nom défini prend lui aussi ה ») ; jamais un vague « ordre des mots incorrect » ou « mot erroné ». Il ne donne
JAMAIS la question attendue, ni la question corrigée, ni la forme correcte d'un mot."""

SUMMARY = """- resume : ce que le prof dit ensuite à l'élève, à voix haute, uniquement en hébreu, SANS nikkoud, sans
  aucune lettre latine ni aucun chiffre : une phrase courte et familière, au masculin singulier, qui décrit
  directement le problème, sans compliment ni encouragement avant, sans jamais donner la solution (ni la question
  attendue, ni la question corrigée), en le mettant sur la voie : pour une faute de grammaire, la règle en jeu (« אחרי
  כמה בא מיד שם העצם »), sinon un indice (« תסתכל טוב על החלק המסומן ») ; ne lui propose pas de recommencer. Vide si ok
  est vrai."""

INSTRUCTION_PROMPT = EXERCISE + """
Juge SEULEMENT la consigne : la question de l'élève permet-elle d'obtenir la cible pour réponse ?
- sa réponse doit être exactement l'information de la cible : un mot interrogatif qui demande autre chose (« qui ? » au
  lieu de « où ? »), ou une question sur une autre partie de la phrase, est faux ;
- toute formulation qui demande la même information est juste, même différente des questions attendues (« איפה את
  גרה? », « באיזו עיר את גרה? », « את גרה איפה? »), même avec des mots plus avancés ;
- une question plus générale que les questions attendues est juste, si la cible en est la réponse naturelle : « למי
  קוראים שחר? » pour la cible למורה שלהם (attendue : « לאיזה מורה קוראים שחר? ») ; « מי גר שם? » pour un nom de
  personne. N'exige jamais la précision des questions attendues (איזה, איזו…) ;
- une question double (deux morceaux de cible) doit demander les deux informations ;
- la question s'adresse à la personne qui a dit la phrase : une phrase à la 1re personne (אני, אנחנו, לי, שלי…)
  appelle une question à la 2e (« tu », « vous » : את / אתה, אתם / אתן, לך…), et inversement. Garder « je » ou
  « nous » est faux. Le genre suit celui de la phrase quand il s'entend, sinon les deux genres sont justes ;
- une question fermée (oui / non) ou une simple répétition de la phrase est fausse.
Une faute de grammaire (un accord, une conjugaison, une préposition mal choisie) ne compte pas ici si l'information
demandée reste la bonne : un autre juge s'en charge.
- ok : vrai si la consigne est respectée ;
- commentaire : si elle ne l'est pas, ce qui ne va pas (« ta question porte sur la personne, pas sur l'information
  surlignée », « tu dois t'adresser à lui : pas « je » mais la 2e personne »), """ + COMMENT + """ Vide si ok est
  vrai.
""" + SUMMARY

GRAMMAR_PROMPT = EXERCISE + """
Juge SEULEMENT la grammaire de la question : ni le choix de l'information demandée, ni la personne à qui elle
s'adresse ne comptent ici, un autre juge s'en charge. Sont des fautes : un accord manquant ou erroné (sujet et verbe,
nom et adjectif, mot interrogatif et nom : איזה au masculin, איזו au féminin, אילו au pluriel), un verbe mal conjugué
ou à une forme inadéquate (mauvaise personne, mauvais genre ou nombre, infinitif à la place du présent, temps qui ne
convient pas), un mot erroné ou inexistant, un article, une préposition ou une particule manquant, en trop ou erroné
(ה, את, ל, ב, עם, של…), une préposition qui ne convient pas au verbe (« עם מי », « למי », « לאן »), un pronom erroné, un
ordre des mots ou une structure de question incorrects. Relis chaque mot, y compris ses préfixes (ה, ו, ב, ל, מ, ש).
Les questions attendues montrent une forme correcte : une autre formulation correcte n'est pas une faute.
- ok : vrai s'il n'y a aucune faute ;
- fautes : chaque faute, dans l'ordre de la question : mot, le mot fautif recopié exactement tel qu'il figure dans
  question_eleve (il est surligné à l'écran), et commentaire, l'origine de l'erreur (« mauvaise conjugaison », « il
  manque la préposition »), """ + COMMENT + """ [] si ok est vrai.
""" + SUMMARY

VERDICT_SCHEMA = {"type": "OBJECT",
                  "properties": {"ok": {"type": "BOOLEAN"}, "commentaire": {"type": "STRING"},
                                 "resume": {"type": "STRING"}},
                  "required": ["ok", "commentaire", "resume"]}
GRAMMAR_SCHEMA = {"type": "OBJECT",
                  "properties": {"ok": {"type": "BOOLEAN"},
                                 "fautes": {"type": "ARRAY", "items": {
                                     "type": "OBJECT",
                                     "properties": {"mot": {"type": "STRING"}, "commentaire": {"type": "STRING"}},
                                     "required": ["mot", "commentaire"]}},
                                 "resume": {"type": "STRING"}},
                  "required": ["ok", "fautes", "resume"]}

# Les deux juges écrits ici : leur instruction, leur sortie, leur modèle et leur poste de la facture.
JUDGES = {
    "consigne": (INSTRUCTION_PROMPT, VERDICT_SCHEMA, QUESTION_INSTRUCTION_MODEL, "Juge de la consigne"),
    "grammaire": (GRAMMAR_PROMPT, GRAMMAR_SCHEMA, QUESTION_GRAMMAR_MODEL, "Juge de la grammaire"),
}
# Leur niveau de réflexion (cf. translate) : « low » d'emblée pour les deux (cf. demande explicite du user ; en
# complétion, la grammaire se trompait sans réflexion).
THINKING = {"consigne": "low", "grammaire": "low"}

# Un juge en faute sans résumé (vide) : une remarque générale, sans la solution.
DEFAULT_SUMMARIES = {"consigne": "תסתכל שוב על החלק המסומן.", "grammaire": "יש טעות קטנה בשאלה, תבדוק אותה שוב."}
FAILED_REPLY = "עוד לא. תסתכל שוב על החלק המסומן ותבדוק את השאלה."


def judge_request(inputs: dict, question: str) -> str:
    """La demande d'un juge (inputs : phrase, cible, questions_attendues ; aussi pour le schéma de la tâche)."""
    return json.dumps({**inputs, "question_eleve": question}, ensure_ascii=False)


async def judge(name: str, inputs: dict, question: str) -> dict:
    """Le verdict d'un juge ({"ok", "commentaire", "resume"}, et « fautes » pour la grammaire) ; juste si l'appel
    échoue (la séance continue)."""
    prompt, schema, model, item = JUDGES[name]
    try:
        result = json.loads(await translate(judge_request(inputs, question), prompt, schema, model, item,
                                            THINKING.get(name, "minimal")))
    except Exception:
        log.exception("Juge %s impossible : %s", name, question)
        return {"ok": True, "commentaire": "", "resume": "", "fautes": []}
    log.info("%s : %s → %s", name, question, result)
    verdict = {"ok": bool(result.get("ok", True)), "commentaire": str(result.get("commentaire") or "").strip(),
               "resume": str(result.get("resume") or "").strip(), "fautes": result.get("fautes") or []}
    if name == "grammaire" and verdict["fautes"]:
        verdict["ok"] = False  # une faute relevée fait rater la question, même si ok est resté vrai
    return verdict


def passed() -> dict:
    """Le verdict d'un juge qu'on n'a pas appelé : la question est l'une des questions attendues (cf. judge)."""
    return {"ok": True, "commentaire": "", "resume": "", "fautes": []}


def errors_of(name: str, verdict: dict) -> list[dict]:
    """Les fautes d'un juge, au format de l'écran : celles de la grammaire, mot par mot ; pour la consigne, son
    commentaire (sans mot surligné)."""
    if verdict["ok"]:
        return []
    if name == "grammaire":
        return faults(verdict["fautes"], "language") or [
            {"word": "", "kind": "language", "comment": "il y a une faute de grammaire dans ta question"}]
    return [{"word": "", "kind": "sense",
             "comment": verdict["commentaire"] or "ta question ne demande pas l'information surlignée"}]


def aggregate(verdicts: dict[str, dict]) -> dict:
    """Les verdicts des juges réunis (verdicts : nom → verdict, sans « prononciation » s'il n'est pas encore arrivé ou
    pas lancé) : {"ok", "errors", "dimensions", "summary"} ; summary : la réplique du prof, celle du premier juge en
    faute dans l'ordre de PRIORITY (None si la question est réussie)."""
    errors = [e for name in PRIORITY if name in verdicts and name != "prononciation"
              for e in errors_of(name, verdicts[name])]
    if "prononciation" in verdicts:
        errors += faults(verdicts["prononciation"]["fautes"], "pronunciation")
    failed = [name for name in PRIORITY if name in verdicts and not verdicts[name]["ok"]]
    summary = None
    if failed:
        summary = verdicts[failed[0]]["resume"] or DEFAULT_SUMMARIES.get(failed[0], "")
    return {"ok": not failed, "errors": errors, "summary": summary,
            "dimensions": [{"name": NAMES[name], "ok": verdicts[name]["ok"],
                            "text": dimension_text(name, verdicts[name])} for name in PRIORITY if name in verdicts]}


def dimension_text(name: str, verdict: dict) -> str:
    """Le texte d'une puce de l'évaluation (cf. CompletionBoard.Dimensions)."""
    if name == "consigne":
        if verdict["ok"]:
            return "consigne respectée"
        text = verdict["commentaire"].rstrip(".")
        return (text[:1].lower() + text[1:]) or "ta question ne demande pas l'information surlignée"
    count = len(verdict["fautes"]) if not verdict["ok"] else 0
    what = "de grammaire" if name == "grammaire" else "de prononciation"
    if not count and verdict["ok"]:
        return f"pas de faute {what}"
    count = count or 1
    return f"{count} faute{'s' if count > 1 else ''} {what}, surlignée{'s' if count > 1 else ''} dans ta question"
