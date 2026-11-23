"""Les fiches concept des chapitres 2 à 4 (leçons 2.01 → 4.09), d'après le tri du user (2026-11-21) : seulement les
concepts « à conserver » et les parties « à conserver » des concepts scindés. Les concepts de conjugaison, de
déclinaison et de vocabulaire sont traités ailleurs (fiches binyan × temps après le relevé des verbes, fiches de
déclinaison, liste verbe + préposition).

Le user laisse les fusions et enrichissements à notre jugement (« mieux vaut enrichir une fiche si seulement quelques
détails ou révisions apparaissent ») :
- fiches nouvelles (CONCEPTS), dont des fusions : 3.01 dans 2.26 (relatives avec ש et pronom de rappel), 2.46 dans
  2.44 (connecteurs logiques), 3.04 dans 3.03a (partager : לחלוק, לחלק, לשתף), 2.29B dans 2.32 (עצם, dont בעצמי ;
  בזכות aura sa fiche de déclinaison, « solution a » du user) ;
- fiches existantes enrichies, par ajouts seulement (ENRICH) : 1.23 ← 2.01 (יכול au passé), 1.11b ← 2.13C (בזמן),
  1.08 ← 2.07 (la possession au futur), 1.20 ← 2.25B (l'accord de כאב), 0.19 ← 2.48 (l'état construit des nombres),
  1.19 ← 2.35 (le binyan פועל, passif du פיעל, employé comme adjectif).
Même forme que les fiches du chapitre 1 (scripts/build_chapter1_cards.py), sans phonétique ni rôles (les rôles
viendront dans un second temps, demande du user).

Le code vérifie chaque fiche comme au chapitre 1 ; une fiche refusée est redemandée une fois avec la raison du refus.
Écrit dans data/element_cards_ch2_4.json (fichier nouveau ; element_cards.json et element_cards_ch1.json ne sont pas
touchés) : {clé: fiche}, chaque fiche avec « chapitres2_4 » : {"statut": "nouvelle" | "enrichie", "lecons": [...]} ;
dans une fiche enrichie, les points ajoutés portent « ajout » : la leçon. Une fiche enrichie part de sa version la plus
récente (element_cards_ch1.json, sinon element_cards.json). Avec --dry : les prompts et un message de chaque sorte, sans
appel ; avec --only clé1,clé2 : seulement ces fiches, ajoutées au fichier.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.build_chapters2_4_concept_cards [--dry] [--only …]
"""

import asyncio
import json
import sys

from openai import AsyncOpenAI

from app.config import DATA_DIR, OPENAI_API_KEY
from scripts.build_chapter1_cards import (PARALLEL, PRICE_IN, PRICE_OUT, PROMPT_CONCEPT, PROMPT_ENRICH, ConceptCard,
                                          Enrichment, ask, check_concept, check_enrichment, source)

# Une fiche enrichie reçoit aussi un titre et un résumé qui couvrent les points ajoutés (demande du user, 2026-11-21).
PROMPT_ENRICH_TITLED = PROMPT_ENRICH.replace(
    "Tu ne répètes pas un point déjà présent et tu ne modifies rien de la fiche.",
    "Tu ne répètes pas un point déjà présent et tu ne modifies aucun point de la fiche. Tu réécris seulement son titre "
    "(short, 8 mots au plus) et son résumé (details, 2 à 4 phrases) pour qu'ils couvrent les anciens points et les "
    "nouveaux.")


class TitledEnrichment(Enrichment):
    short: str
    details: str


def check_titled(existing: dict, answer: TitledEnrichment) -> tuple[dict | None, list[str]]:
    added, problems = check_enrichment(existing, answer)
    problems += [] if answer.short.strip() and answer.details.strip() else ["titre ou résumé vide"]
    return {**added, "short": answer.short.strip(), "details": answer.details.strip()}, problems

SOURCES = DATA_DIR / "item_concept.json"
CARDS = [DATA_DIR / "element_cards.json", DATA_DIR / "element_cards_ch1.json"]  # le second l'emporte
OUTPUT = DATA_DIR / "element_cards_ch2_4.json"
MARK = "chapitres2_4"

# Concept → (leçons, partie à traiter). Une partie vide : toute la leçon.
CONCEPTS = {
    "2.05a": (["2.05"], "seulement l'impératif négatif avec אל suivi du futur ; pas le mot חסר"),
    "2.05b": (["2.05"], "seulement l'emploi et l'accord de חסר (manquer) ; pas l'impératif négatif"),
    "2.06a": (["2.06"], "seulement la conjugaison du verbe להיות au futur, présentée comme une conjugaison "
                        "particulière (une forme par personne) ; pas les autres verbes en ה"),
    # 2.11, 2.29b, 3.06b : des concepts classiques, décision du user (2026-11-21), plutôt que des fiches de déclinaison.
    "2.11": (["2.11"], "seulement les nombres déclinés avec un suffixe de personne (שנינו nous deux, שלושתכם vous "
                       "trois, שתיהן…), leurs formes au masculin et au féminin ; pas le reste de la leçon"),
    "2.12": (["2.12"], ""),
    "2.29b": (["2.29"], "seulement בזכות décliné (grâce à moi, grâce à elle : בזכותי, בזכותה…) ; ni le binyan "
                        "התפעל ni בעצם"),
    "3.06b": (["3.06"], "seulement le nom רוב décliné (רובנו la plupart d'entre nous, רובם…) et son accord ; pas "
                        "la conjugaison des verbes הפעיל"),
    "2.13b": (["2.13"], "seulement la différence entre להגיד et לומר ; ni le futur des verbes, ni בזמן et במשך"),
    "2.17a": (["2.17"], "seulement la différence entre בסוף et סוף סוף"),
    "2.17b": (["2.17"], "seulement la différence entre מדינה et ארץ"),
    "2.17c": (["2.17"], "seulement l'expression תעשה לי טובה"),
    "2.19": (["2.19"], ""),
    "2.21a": (["2.21"], "seulement l'obligation avec חייב (accord, et au passé ou au futur avec להיות) ; pas אף אחד"),
    "2.21b": (["2.21"], "seulement אף אחד לא (personne ne) ; pas חייב"),
    "2.22": (["2.22"], ""),
    "2.25a": (["2.25"], "seulement les trois modaux עשוי, אמור et עלול suivis de l'infinitif, et ce qui les "
                        "distingue ; ni כאב ni la réciprocité"),
    "2.25c": (["2.25"], "seulement la réciprocité (l'un l'autre) avec אחד + préposition + השני et ses accords ; ni "
                        "les modaux ni כאב"),
    "2.26": (["2.26", "3.01"], "les relatives avec ש et une préposition déclinée qui rappelle l'antécédent (dont, "
                               "dans lequel, vers lequel…), en réunissant les deux leçons"),
    "2.32": (["2.32", "2.29"], "le mot עצם décliné (moi-même, toi-même…) : le pronom réfléchi avec ses prépositions, "
                               "y compris בעצמי (par soi-même) ; de la leçon 2.29, seulement בעצם décliné, ni le "
                               "binyan התפעל ni בזכות"),
    "2.33": (["2.33"], ""),
    "2.34": (["2.34"], "seulement נוח ל (confort, convenance) ; pas les révisions de conjugaison"),
    "2.37": (["2.37"], ""),
    "2.41": (["2.41"], ""),
    "2.42": (["2.42"], ""),
    "2.43": (["2.43"], ""),
    "2.44": (["2.44", "2.46"], "les connecteurs logiques, en réunissant les deux leçons ; un point par fonction "
                               "(introduire, situer dans le temps, opposer, expliquer, conclure…)"),
    "2.45": (["2.45"], ""),
    "2.47a": (["2.47"], "seulement l'expression ללכת לאיבוד (se perdre)"),
    "2.47b": (["2.47"], "seulement l'expression לנשום לרווחה (se sentir soulagé)"),
    "3.03a": (["3.03", "3.04"], "partager : la différence entre לחלק et לחלוק (leçon 3.03) et entre לשתף et לחלוק "
                                "(leçon 3.04) ; pas le sens de לחלוק על (désaccord), traité comme vocabulaire"),
    "3.07": (["3.07"], ""),
    "4.02": (["4.02"], ""),
    "4.03a": (["4.03"], "seulement les expressions idiomatiques courantes (בול, כולה, קטע) ; pas prêter et emprunter"),
    "4.03b": (["4.03"], "seulement prêter et emprunter : ללוות et להלוות pour l'argent, לשאול et להשאיל pour les "
                        "objets ; pas les expressions idiomatiques"),
    "4.04": (["4.04"], ""),
    "4.05": (["4.05"], ""),
    "4.08": (["4.08"], ""),
    "4.09": (["4.09"], ""),
}
# Fiche existante → (leçons, partie qui l'enrichit).
ENRICH = {
    "concept:1.23": (["2.01"], "יכול au passé : ce que la leçon ajoute (emplois, négation, formes à retenir)"),
    "concept:1.11b": (["2.13"], "seulement בזמן ש (pendant que, devant une action simultanée) et sa différence avec "
                                "במשך (devant une durée)"),
    "concept:1.08": (["2.07"], "la possession au futur : להיות au futur (יהיה, תהיה, יהיו) avec ל, accordé avec la "
                               "chose possédée"),
    "concept:1.20": (["2.25"], "seulement l'accord de כאב avec la partie du corps, en particulier au passé (כאב, "
                               "כאבה, כאבו)"),
    "concept:0.19": (["2.48"], "l'état construit des nombres cardinaux (שלושת הילדים, שני הספרים…)"),
    "concept:1.19": (["2.35"], "le binyan פועל, passif du פיעל : sans infinitif, surtout à la troisième personne, et "
                               "très souvent employé comme adjectif au présent"),
}


def tasks(data: dict, cards: dict) -> dict[str, dict]:
    """{clé: {prompt, message, model, check, finish}} : une tâche par fiche."""
    result = {}
    for code, (lessons, part) in CONCEPTS.items():
        title = " / ".join(data[x]["concept"] for x in lessons)
        message = f"Le concept : {title}\nPartie à traiter : {part or 'toute la leçon'}\n\n{source(lessons, data)}"

        def finish(card, code=code, lessons=lessons):
            return {"type": "concept", "concept": code, **card, MARK: {"statut": "nouvelle", "lecons": lessons}}
        result[f"concept:{code}"] = {"prompt": PROMPT_CONCEPT, "message": message, "model": ConceptCard,
                                     "check": check_concept, "finish": finish}
    for key, (lessons, part) in ENRICH.items():
        existing = cards[key]
        shown = {"short": existing.get("short", ""), "details": existing.get("details", ""),
                 "course": existing["course"]}
        message = (f"La fiche existante :\n{json.dumps(shown, ensure_ascii=False, indent=1)}\n\n"
                   f"Partie qui l'enrichit : {part}\n\n{source(lessons, data)}")

        def finish(added, existing=existing, lessons=lessons):
            card = json.loads(json.dumps(existing))
            card["course"]["points"] += [{**p, "ajout": lessons[0]} for p in added["points"]]
            if added["note_ajout"]:
                card["course"]["note"] = " ".join(x for x in (card["course"].get("note", ""), added["note_ajout"]) if x)
                card["note_ajout_" + lessons[0]] = added["note_ajout"]
            card[MARK] = {"statut": "enrichie", "lecons": lessons, "short_avant": card.get("short", ""),
                          "details_avant": card.get("details", "")}
            card["short"], card["details"] = added["short"], added["details"]
            return card
        result[key] = {"prompt": PROMPT_ENRICH_TITLED, "message": message, "model": TitledEnrichment,
                       "check": lambda a, existing=existing: check_titled(existing, a), "finish": finish}
    return result


async def run(client, limit, usage, key: str, task: dict, results: dict, refused: list) -> None:
    card, problems = await ask(client, limit, usage, task, task["message"])
    if problems:
        retry = task["message"] + "\n\nTa réponse précédente a été refusée : " + " ; ".join(problems) + \
            ". Donne de nouveau la fiche complète."
        card, problems = await ask(client, limit, usage, task, retry)
    if problems:
        refused.append(f"{key} : {' ; '.join(problems)}")
    else:
        results[key] = task["finish"](card)
    print(f"{key} : {'refusée' if problems else 'ok'}", flush=True)


async def main(args: list[str]) -> None:
    data = json.loads(SOURCES.read_text(encoding="utf-8"))
    cards = {}
    for path in CARDS:
        cards.update(json.loads(path.read_text(encoding="utf-8")))
    todo = tasks(data, cards)
    only = args[args.index("--only") + 1].split(",") if "--only" in args else []
    if only:
        todo = {k: t for k, t in todo.items() if k in only}
    print(f"{len(todo)} fiches : {sum(k not in ENRICH for k in todo)} nouvelles, "
          f"{sum(k in ENRICH for k in todo)} enrichissements", flush=True)
    if "--dry" in args:
        for key in ("concept:2.26", "concept:1.11b"):
            print(f"\n===== {key} : prompt =====\n{todo[key]['prompt']}\n\n----- message -----\n{todo[key]['message']}")
        return
    client, limit, usage, refused, results = AsyncOpenAI(api_key=OPENAI_API_KEY), asyncio.Semaphore(PARALLEL), \
        [0, 0], [], {}
    await asyncio.gather(*(run(client, limit, usage, k, t, results, refused) for k, t in todo.items()))
    previous = json.loads(OUTPUT.read_text(encoding="utf-8")) if OUTPUT.exists() else {}
    merged = {**previous, **results}
    order = list(tasks(data, cards))
    OUTPUT.write_text(json.dumps({k: merged[k] for k in order if k in merged}, ensure_ascii=False, indent=1),
                      encoding="utf-8")
    print(f"refus : {refused or 'aucun'} → {OUTPUT.name}")
    print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(sys.argv[1:]))
