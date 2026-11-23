"""Tâche « Mot », page texte (cf. demande explicite du user) : la phrase de l'élève jugée par deux juges en parallèle —
les contraintes et la grammaire (ici) — et la prononciation (judges.mispronounced, config SHARP seulement), puis réunie
par le code (cf. aggregate) : réussie sans aucune faute ; ratée, toutes les fautes s'affichent, les mots en cause
surlignés, et l'application dit la phrase de résumé du juge le plus prioritaire (PRIORITY). Chaque juge écrit la
sienne, en hébreu sans nikkoud ; celle de la prononciation est un modèle rempli par le code (cf. completion_judges).

Les deux juges reçoivent les contraintes, en clair (cf. word_text.Constraint.for_judge), et la phrase d'exemple du
cours, d'où elles sont tirées : une possibilité, l'élève invente sa propre phrase.

La prononciation est abandonnée dès que la grammaire a une faute (cf. demande explicite du user) ; si seules les
contraintes sont en faute, ses fautes s'ajoutent à l'écran à leur arrivée, comme en complétion.
"""

import json
import logging

from app.revision_agent.config import WORD_CONSTRAINT_MODEL, WORD_GRAMMAR_MODEL
from app.revision_agent.judges import faults
from app.revision_agent.translate import translate

log = logging.getLogger("revision_agent.word_judges")

# L'ordre des juges (cf. demande explicite du user) : la réplique est celle du premier en faute.
PRIORITY = ("contraintes", "grammaire", "prononciation")
NAMES = {"contraintes": "Contraintes", "grammaire": "Grammaire", "prononciation": "Prononciation"}

EXERCISE = """Tu es professeur d'hébreu. Ton élève, débutant, fait un exercice de construction de phrase : on lui
impose une, deux ou trois contraintes (contraintes : employer un verbe, un mot, une préposition, sous une forme libre ou
sous une forme exacte, mettre en œuvre un concept de grammaire, conjuguer à un temps), et il dit à voix haute une phrase
de son invention qui les respecte toutes. phrase_exemple est une phrase du cours qui les respecte, une simple
possibilité : l'élève n'est pas tenu de la suivre, il invente le contenu de sa phrase, et ni la vérité ni la
ressemblance avec phrase_exemple ne comptent. phrase_eleve est sa phrase, transcrite de l'oral (ou écrite) : n'en juge
JAMAIS l'orthographe, c'est une transcription (ת et ט, כ et ח, ק et כ, א et ע, ו et ב, ס, ש et צ se valent : סריך est
צריך), ni la ponctuation ; lis chaque mot comme le mot qu'il veut visiblement dire. Chaque juge ne juge que son axe :
une faute d'un autre axe ne compte pas ici."""

COMMENT = """TOUJOURS en français (jamais en hébreu), court et factuel, tout mot hébreu cité écrit en lettres
hébraïques : il nomme précisément ce qui ne va pas, pour que l'élève comprenne quoi corriger (« le verbe s'accorde avec
אנחנו », « la forme imposée est au pluriel ») ; jamais un vague « mot erroné ». Il ne donne JAMAIS la phrase d'exemple,
ni la phrase corrigée, ni la forme correcte d'un mot qui n'est pas imposée (pas « il faut שלושה », « dis טוב »)."""

SUMMARY = """- resume : ce que le prof dit ensuite à l'élève, à voix haute, uniquement en hébreu, SANS nikkoud, sans
  aucune lettre latine ni aucun chiffre : une phrase courte et familière, au masculin singulier, qui décrit
  directement le problème, sans compliment ni encouragement avant, sans jamais donner la solution (ni la phrase
  d'exemple, ni la phrase corrigée), en le mettant sur la voie : pour une faute de grammaire, la règle en jeu (« הפועל
  צריך להתאים לנושא »), pour une contrainte, ce qui manque (« לא השתמשת בפועל ») ; ne lui propose pas de recommencer.
  Vide si ok est vrai."""

CONSTRAINT_PROMPT = EXERCISE + """
Juge SEULEMENT les contraintes : la phrase emploie-t-elle chacune, de la façon demandée ? La grammaire ne compte PAS ici
(un autre juge s'en charge) : un mot imposé employé dans une phrase mal accordée ou mal construite respecte quand même
sa contrainte.
- Une forme libre (« sous n'importe quelle forme », « conjugué librement », « seule ou déclinée ») est respectée par
  toute forme du mot : un autre genre, un autre nombre, l'état construit, une autre personne, l'infinitif, un préfixe
  accolé (ה, ו, ב, ל, מ, ש, כ). ספרים respecte « le mot ספר », גרות respecte « le verbe לגור », שלה respecte « la
  préposition של ».
- Une forme exacte (« exactement sous cette forme ») n'est respectée que par cette forme précise, un préfixe accolé (ה,
  ו, ב, ל, מ, ש, כ) mis à part : pour « la forme ספרים », הספרים et בספרים la respectent, ספר ne la respecte pas.
- Un concept est respecté si la phrase met vraiment en œuvre l'outil de grammaire décrit, même avec d'autres mots que
  phrase_exemple (« le superlatif avec הכי » : il faut הכי suivi d'un adjectif).
- Un temps est respecté si le verbe conjugué de la phrase est à ce temps.
- verifications : une entrée par contrainte, dans l'ordre reçu : contrainte, recopiée telle quelle ; mots, les mots de
  phrase_eleve qui la mettent en œuvre, ou qui s'en approchent sans la respecter (une autre forme du mot imposé),
  recopiés tels quels, vide s'il n'y en a aucun ; ok, vrai si elle est respectée ; commentaire, si elle ne l'est pas,
  ce qui manque, """ + COMMENT + """ Vide si ok est vrai ;
- ok : vrai si toutes les contraintes sont respectées ;
""" + SUMMARY

GRAMMAR_PROMPT = EXERCISE + """
Rappel, les nombres devant un nom (un piège : c'est l'inverse de l'intuition, ne le corrige jamais à tort) : devant un
nom féminin, le nombre est SANS ה final (שתי, שלוש, ארבע, חמש, שש, שבע, שמונה, תשע, עשר : ארבע ילדות, חמש בנות) ;
devant un nom masculin, il est AVEC ה final (שני, שלושה, ארבעה, חמישה, שישה, שבעה, שמונה, תשעה, עשרה : ארבעה ילדים,
חמישה תלמידים). אחד et אחת se placent après le nom.
Juge SEULEMENT la grammaire de la phrase : ni les contraintes, ni le sens ne comptent ici, un autre juge s'en charge ;
une forme imposée par une contrainte n'est jamais une faute en soi, seuls ses accords avec le reste de la phrase
comptent. Sont des fautes : un accord manquant ou erroné (sujet et verbe, nom et adjectif, nom et démonstratif, nombre et
nom…), un verbe mal conjugué ou à une forme inadéquate (mauvaise personne, mauvais genre ou nombre, infinitif à la place
du présent, temps qui ne convient pas), un mot erroné ou inexistant, un article, une préposition ou une particule
manquant, en trop ou erroné (ה, את, ל, ב, של…), une préposition qui ne convient pas au verbe, un pronom erroné, un
ordre des mots ou une structure de phrase incorrects. Relis chaque mot, y compris ses préfixes (ה, ו, ב, ל, מ, ש).
phrase_exemple montre des formes correctes : une autre formulation correcte n'est pas une faute.
- ok : vrai s'il n'y a aucune faute ;
- fautes : chaque faute, dans l'ordre de la phrase : mot, le mot fautif recopié exactement tel qu'il figure dans
  phrase_eleve (il est surligné à l'écran), et commentaire, l'origine de l'erreur (« mauvaise conjugaison », « il
  manque la préposition »), """ + COMMENT + """ [] si ok est vrai.
""" + SUMMARY

# Les contraintes : d'abord la vérification de chacune, les mots en cause compris (cf. CONSTRAINT_PROMPT), puis le
# verdict : le modèle cherche avant de juger.
CONSTRAINT_SCHEMA = {"type": "OBJECT",
                     "properties": {"verifications": {"type": "ARRAY", "items": {
                         "type": "OBJECT",
                         "properties": {"contrainte": {"type": "STRING"}, "mots": {"type": "STRING"},
                                        "ok": {"type": "BOOLEAN"}, "commentaire": {"type": "STRING"}},
                         "required": ["contrainte", "mots", "ok", "commentaire"],
                         "propertyOrdering": ["contrainte", "mots", "ok", "commentaire"]}},
                                    "ok": {"type": "BOOLEAN"}, "resume": {"type": "STRING"}},
                     "required": ["verifications", "ok", "resume"],
                     "propertyOrdering": ["verifications", "ok", "resume"]}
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
    "contraintes": (CONSTRAINT_PROMPT, CONSTRAINT_SCHEMA, WORD_CONSTRAINT_MODEL, "Juge des contraintes"),
    "grammaire": (GRAMMAR_PROMPT, GRAMMAR_SCHEMA, WORD_GRAMMAR_MODEL, "Juge de la grammaire"),
}
# Leur niveau de réflexion (cf. translate) : « low » pour les deux (formes exactes, accords des nombres).
THINKING = {"contraintes": "low", "grammaire": "low"}

# Un juge en faute sans résumé (vide) : une remarque générale, sans la solution.
DEFAULT_SUMMARIES = {"contraintes": "תקרא שוב את ההוראות על המסך.", "grammaire": "יש טעות קטנה במשפט, תבדוק אותו שוב."}
FAILED_REPLY = "עוד לא. תקרא שוב את ההוראות ותבדוק את המשפט."


def judge_request(inputs: dict, sentence: str) -> str:
    """La demande d'un juge (inputs : contraintes, phrase_exemple ; aussi pour le schéma de la tâche)."""
    return json.dumps({**inputs, "phrase_eleve": sentence}, ensure_ascii=False)


async def judge(name: str, inputs: dict, sentence: str) -> dict:
    """Le verdict d'un juge ({"ok", "resume"}, « fautes » pour la grammaire, « verifications » pour les contraintes) ;
    juste si l'appel échoue (la séance continue)."""
    prompt, schema, model, item = JUDGES[name]
    try:
        result = json.loads(await translate(judge_request(inputs, sentence), prompt, schema, model, item,
                                            THINKING.get(name, "minimal")))
    except Exception:
        log.exception("Juge %s impossible : %s", name, sentence)
        return {"ok": True, "resume": "", "fautes": [], "verifications": []}
    log.info("%s : %s → %s", name, sentence, result)
    verifications = [{"contrainte": str(v.get("contrainte") or ""), "mots": str(v.get("mots") or "").strip(),
                      "ok": bool(v.get("ok", True)), "commentaire": str(v.get("commentaire") or "").strip()}
                     for v in result.get("verifications") or [] if isinstance(v, dict)]
    verdict = {"ok": bool(result.get("ok", True)), "resume": str(result.get("resume") or "").strip(),
               "fautes": result.get("fautes") or [], "verifications": verifications}
    if name == "grammaire" and verdict["fautes"]:
        verdict["ok"] = False  # une faute relevée fait rater la phrase, même si ok est resté vrai
    if name == "contraintes" and any(not v["ok"] for v in verifications):
        verdict["ok"] = False  # une contrainte non respectée fait rater la phrase, même si ok est resté vrai
    return verdict


def errors_of(name: str, verdict: dict) -> list[dict]:
    """Les fautes d'un juge, au format de l'écran : celles de la grammaire, mot par mot ; pour les contraintes, une par
    contrainte non respectée, ses mots en cause surlignés s'il y en a."""
    if verdict["ok"]:
        return []
    if name == "grammaire":
        return faults(verdict["fautes"], "language") or [
            {"word": "", "kind": "language", "comment": "il y a une faute de grammaire dans ta phrase"}]
    return [{"word": v["mots"], "kind": "constraint", "comment": v["commentaire"] or "contrainte non respectée"}
            for v in verdict["verifications"] if not v["ok"]] or [
        {"word": "", "kind": "constraint", "comment": "une contrainte n'est pas respectée"}]


def aggregate(verdicts: dict[str, dict]) -> dict:
    """Les verdicts des juges réunis (verdicts : nom → verdict, sans « prononciation » s'il n'est pas encore arrivé ou
    pas lancé) : {"ok", "errors", "dimensions", "summary"} ; summary : la réplique, celle du premier juge en faute dans
    l'ordre de PRIORITY (None si la phrase est réussie)."""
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
    if name == "contraintes":
        missed = sum(not v["ok"] for v in verdict["verifications"])
        if verdict["ok"]:
            return "contraintes respectées"
        missed = missed or 1
        return f"{missed} contrainte{'s' if missed > 1 else ''} non respectée{'s' if missed > 1 else ''}"
    count = len(verdict["fautes"]) if not verdict["ok"] else 0
    what = "de grammaire" if name == "grammaire" else "de prononciation"
    if not count and verdict["ok"]:
        return f"pas de faute {what}"
    count = count or 1
    return f"{count} faute{'s' if count > 1 else ''} {what}, surlignée{'s' if count > 1 else ''} dans ta phrase"
