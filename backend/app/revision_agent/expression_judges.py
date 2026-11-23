"""Tâche « Expression libre », page texte (cf. demande explicite du user) : la réponse de l'élève jugée par trois juges
en parallèle — la réponse et la grammaire (ici), la prononciation (judges.mispronounced, comme en lecture, config SHARP
seulement) —, puis réunie par le code (cf. aggregate) : réussie sans aucune faute ; ratée, toutes les fautes
s'affichent et l'application dit la phrase de résumé du juge le plus prioritaire (PRIORITY). Chaque juge écrit la
sienne, en hébreu sans nikkoud ; celle de la prononciation est un modèle rempli par le code (cf. completion_judges).

Les deux juges reçoivent la question et la réponse type (la phrase du cours dont la question est tirée) : une
référence, l'élève répond librement, il invente le contenu.

La prononciation est abandonnée dès que la grammaire a une faute (cf. demande explicite du user) ; si seule la réponse
est en faute, ses fautes s'ajoutent à l'écran à leur arrivée, comme en complétion.
"""

import json
import logging

from app.revision_agent.config import EXPRESSION_ANSWER_MODEL, EXPRESSION_GRAMMAR_MODEL
from app.revision_agent.judges import faults
from app.revision_agent.translate import translate

log = logging.getLogger("revision_agent.expression_judges")

# L'ordre des juges (cf. demande explicite du user) : la réplique est celle du premier en faute.
PRIORITY = ("reponse", "grammaire", "prononciation")
NAMES = {"reponse": "Réponse", "grammaire": "Grammaire", "prononciation": "Prononciation"}

EXERCISE = """Tu es professeur d'hébreu. Ton élève, débutant, fait un exercice d'expression libre : on lui pose une
question en hébreu (question), et il y répond à voix haute, librement, par une phrase complète. reponse_type est une
réponse possible, une simple référence : l'élève n'est pas tenu de la suivre, il invente le contenu de sa réponse
(un autre lieu, une autre personne, un autre nombre…), et ni la vérité ni la ressemblance avec reponse_type ne
comptent. reponse_eleve est sa réponse, transcrite de l'oral (ou écrite) : n'en juge JAMAIS l'orthographe, c'est une
transcription (ת et ט, כ et ח, ק et כ, א et ע, ו et ב, ס, ש et צ se valent : סריך est צריך), ni la ponctuation ; lis
chaque mot comme le mot qu'il veut visiblement dire. Chaque juge ne juge que son axe : une faute d'un autre axe ne
compte pas ici."""

COMMENT = """TOUJOURS en français (jamais en hébreu), court et factuel, tout mot hébreu cité écrit en lettres
hébraïques : il nomme la règle
précise enfreinte, pour que l'élève comprenne quoi corriger (« le verbe s'accorde avec אנחנו », « la question
s'adresse à une femme : réponds au féminin ») ; jamais un vague « mot erroné ». Il ne donne JAMAIS la réponse type, ni
la phrase corrigée, ni la forme correcte d'un mot (pas « il faut לה », « dis אנחנו לומדים »)."""

SUMMARY = """- resume : ce que le prof dit ensuite à l'élève, à voix haute, uniquement en hébreu, SANS nikkoud, sans
  aucune lettre latine ni aucun chiffre : une phrase courte et familière, au masculin singulier, qui décrit
  directement le problème, sans compliment ni encouragement avant, sans jamais donner la solution (ni la réponse type,
  ni la phrase corrigée), en le mettant sur la voie : pour une faute de grammaire, la règle en jeu (« הפועל צריך
  להתאים לנושא »), sinon ce qui manque (« תענה במשפט שלם ») ; ne lui propose pas de recommencer. Vide si ok est
  vrai."""

ANSWER_PROMPT = EXERCISE + """
Juge SEULEMENT la réponse : répond-elle à la question posée, par une phrase complète ? La grammaire ne compte PAS DU
TOUT ici : un mauvais genre, un mauvais nombre, un verbe mal accordé ou mal conjugué, une préposition fausse, une
réponse au masculin à une question au féminin, tout cela est juste ici (un autre juge s'en charge). « אני גר בחיפה »
pour « איפה את גרה? », « אני קונים לחם » pour « מה אתה קונה? », « אני לומד עברית » pour « מה אתם לומדים? » sont
justes ici.
- elle répond à la question : elle donne l'information que la question demande (un lieu pour איפה, une personne pour
  מי, un moment pour מתי, une quantité pour כמה, une chose pour מה, une manière pour איך…), quel que soit son contenu :
  « אני גרה בחיפה » répond à « איפה את גרה? », même si reponse_type dit בתל אביב. Pour une question fermée (sans mot
  interrogatif), « כן » ou « לא » suivi d'une phrase complète répond. Une réponse qui parle d'autre chose, ne donne pas
  l'information demandée, se contente de répéter la question, ou dit qu'il ne sait pas (« אני לא יודע »), est fausse ;
- c'est une phrase complète : plus que le seul élément demandé. Avec ou sans verbe, avec ou sans sujet exprimé,
  c'est complet : « אני גרה בתל אביב », « הספר בבית », « יש לה הרבה חברים », « קוראים לו משה » (tournure impersonnelle,
  sans sujet : complète), « למורה שלנו קוראים דני », « אני בתל אביב ». Seul l'élément demandé, sans rien d'autre
  (« בתל אביב », « הרבה », « דני », « לחם », « כן »), est incomplet. Une phrase longue ou enrichie (« ואני אוהבת את
  העיר ») est juste.
- information : d'abord, les mots de reponse_eleve qui donnent l'information demandée, recopiés tels quels ; vide s'il
  n'y en a pas ;
- ok : vrai si la réponse donne l'information demandée, en phrase complète ;
- commentaire : si elle ne l'est pas, ce qui ne va pas (« ta réponse ne dit pas où elle habite », « réponds par une
  phrase complète, pas seulement le lieu »), """ + COMMENT + """ Vide si ok est vrai.
""" + SUMMARY

GRAMMAR_PROMPT = EXERCISE + """
Rappel, les nombres devant un nom (un piège : c'est l'inverse de l'intuition, ne le corrige jamais à tort) : devant un
nom féminin, le nombre est SANS ה final (שתי, שלוש, ארבע, חמש, שש, שבע, שמונה, תשע, עשר : ארבע ילדות, חמש בנות) ;
devant un nom masculin, il est AVEC ה final (שני, שלושה, ארבעה, חמישה, שישה, שבעה, שמונה, תשעה, עשרה : ארבעה ילדים,
חמישה תלמידים). אחד et אחת se placent après le nom.
Juge SEULEMENT la grammaire de la réponse : ni le sens, ni le fait qu'elle réponde à la question, ni qu'elle soit
complète ne comptent ici, un autre juge s'en charge. Sont des fautes : un accord manquant ou erroné (sujet et verbe, nom
et adjectif, nom et démonstratif, nombre et nom…), un verbe mal conjugué ou à une forme inadéquate (mauvaise personne,
mauvais genre ou nombre, infinitif à la place du présent, temps qui ne convient pas), un mot erroné ou inexistant, un
article, une préposition ou une particule manquant, en trop ou erroné (ה, את, ל, ב, של…), une préposition qui ne
convient pas au verbe, un pronom erroné, un ordre des mots ou une structure de phrase incorrects. Relis chaque mot, y
compris ses préfixes (ה, ו, ב, ל, מ, ש).
L'élève endosse le rôle que la question lui donne : une question qui s'adresse à une femme (את, גרה, לך au féminin…)
appelle une réponse au féminin (אני גרה, אני לומדת), à un homme (אתה) une réponse au masculin (אני גר), à plusieurs
(אתם, אתן) une réponse au pluriel (אנחנו גרים) ; une question sur une autre personne (« איפה דוד גר? ») appelle une
réponse qui garde son genre et son nombre (« הוא גר בחיפה »). Répondre dans un autre genre ou nombre que celui que la
question impose est une faute d'accord.
reponse_type montre une forme correcte : une autre formulation correcte n'est pas une faute.
- ok : vrai s'il n'y a aucune faute ;
- fautes : chaque faute, dans l'ordre de la phrase : mot, le mot fautif recopié exactement tel qu'il figure dans
  reponse_eleve (il est surligné à l'écran), et commentaire, l'origine de l'erreur (« mauvaise conjugaison », « il
  manque la préposition »), """ + COMMENT + """ [] si ok est vrai.
""" + SUMMARY

# La réponse : d'abord les mots qui donnent l'information demandée (information), puis le verdict (cf.
# ANSWER_PROMPT) : le modèle cherche avant de juger.
VERDICT_SCHEMA = {"type": "OBJECT",
                  "properties": {"information": {"type": "STRING"}, "ok": {"type": "BOOLEAN"},
                                 "commentaire": {"type": "STRING"}, "resume": {"type": "STRING"}},
                  "required": ["information", "ok", "commentaire", "resume"],
                  "propertyOrdering": ["information", "ok", "commentaire", "resume"]}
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
    "reponse": (ANSWER_PROMPT, VERDICT_SCHEMA, EXPRESSION_ANSWER_MODEL, "Juge de la réponse"),
    "grammaire": (GRAMMAR_PROMPT, GRAMMAR_SCHEMA, EXPRESSION_GRAMMAR_MODEL, "Juge de la grammaire"),
}
# Leur niveau de réflexion (cf. translate) : la réponse « minimal », la grammaire « low » (cf. demande explicite du
# user).
THINKING = {"reponse": "minimal", "grammaire": "low"}

# Un juge en faute sans résumé (vide) : une remarque générale, sans la solution.
DEFAULT_SUMMARIES = {"reponse": "תענה על השאלה במשפט שלם.", "grammaire": "יש טעות קטנה במשפט, תבדוק אותו שוב."}
FAILED_REPLY = "עוד לא. תקשיב שוב לשאלה ותבדוק את המשפט."


def judge_request(inputs: dict, answer: str) -> str:
    """La demande d'un juge (inputs : question, reponse_type ; aussi pour le schéma de la tâche)."""
    return json.dumps({**inputs, "reponse_eleve": answer}, ensure_ascii=False)


async def judge(name: str, inputs: dict, answer: str) -> dict:
    """Le verdict d'un juge ({"ok", "commentaire", "resume"}, et « fautes » pour la grammaire) ; juste si l'appel
    échoue (la séance continue)."""
    prompt, schema, model, item = JUDGES[name]
    try:
        result = json.loads(await translate(judge_request(inputs, answer), prompt, schema, model, item,
                                            THINKING.get(name, "minimal")))
    except Exception:
        log.exception("Juge %s impossible : %s", name, answer)
        return {"ok": True, "commentaire": "", "resume": "", "fautes": []}
    log.info("%s : %s → %s", name, answer, result)
    verdict = {"ok": bool(result.get("ok", True)), "commentaire": str(result.get("commentaire") or "").strip(),
               "resume": str(result.get("resume") or "").strip(), "fautes": result.get("fautes") or []}
    if name == "grammaire" and verdict["fautes"]:
        verdict["ok"] = False  # une faute relevée fait rater la réponse, même si ok est resté vrai
    return verdict


def errors_of(name: str, verdict: dict) -> list[dict]:
    """Les fautes d'un juge, au format de l'écran : celles de la grammaire, mot par mot ; pour la réponse, son
    commentaire (sans mot surligné)."""
    if verdict["ok"]:
        return []
    if name == "grammaire":
        return faults(verdict["fautes"], "language") or [
            {"word": "", "kind": "language", "comment": "il y a une faute de grammaire dans ta réponse"}]
    return [{"word": "", "kind": "sense",
             "comment": verdict["commentaire"] or "ta réponse ne répond pas à la question par une phrase complète"}]


def aggregate(verdicts: dict[str, dict]) -> dict:
    """Les verdicts des juges réunis (verdicts : nom → verdict, sans « prononciation » s'il n'est pas encore arrivé ou
    pas lancé) : {"ok", "errors", "dimensions", "summary"} ; summary : la réplique, celle du premier juge en faute dans
    l'ordre de PRIORITY (None si la réponse est réussie)."""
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
    if name == "reponse":
        if verdict["ok"]:
            return "réponse complète à la question"
        text = verdict["commentaire"].rstrip(".")
        return (text[:1].lower() + text[1:]) or "ta réponse ne répond pas à la question par une phrase complète"
    count = len(verdict["fautes"]) if not verdict["ok"] else 0
    what = "de grammaire" if name == "grammaire" else "de prononciation"
    if not count and verdict["ok"]:
        return f"pas de faute {what}"
    count = count or 1
    return f"{count} faute{'s' if count > 1 else ''} {what}, surlignée{'s' if count > 1 else ''} dans ta réponse"
