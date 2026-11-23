"""Les fiches descriptives des éléments (cf. demande explicite du user) : une par concept de la liste filtrée qui n'en a
pas encore (expression_topic_texts.json) et une par binyan × famille × temps de conjugaison employé dans le cours
(data/phrase_elements.json, cf. scripts.build_phrase_elements). Les mots interrogatifs ont une seule fiche commune,
écrite à la main (cf. scripts.build_reference_cards).

Deux appels Sol (EVALUATOR) par fiche :
- rédaction : un intitulé court (short) et une explication (details), à partir de la définition du concept et
  d'exemples du cours, ou, pour une conjugaison, de la table d'un verbe du modèle (item_verbe.json) ;
- mise en forme : le petit cours en puces (course), comme scripts.format_topic_texts.
Une fiche déjà rédigée n'est jamais réécrite, une fiche déjà mise en forme jamais refaite (pour en refaire une,
supprimer son champ et relancer).

Résultat : data/element_cards.json, {identifiant: {"type", "short", "details", "course", …}} ; identifiants
« concept:0.31 », « conjugaison:paal:ayin-vav:present ». Aucun autre fichier n'est modifié. Avec --dry : les chiffres et une entrée de chaque sorte, sans appel.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.build_element_cards [--dry]
"""

import asyncio
import json
import sys
from collections import Counter

from openai import AsyncOpenAI
from pydantic import BaseModel, Field

from app.config import DATA_DIR, OPENAI_API_KEY
from app.data_loader import get_dataset
from app.revision_agent.config import EVALUATOR
from scripts.build_phrase_extraction import NOT_CONCEPTS
from scripts.build_revision_concept_pool import concept_catalog
from scripts.format_topic_texts import PROMPT as FORMAT_PROMPT, Course

OUTPUT = DATA_DIR / "element_cards.json"
ELEMENTS = DATA_DIR / "phrase_elements.json"
TOPIC_TEXTS = DATA_DIR / "expression_topic_texts.json"
EXAMPLES = 6
PARALLEL = 10
PRICE_IN, PRICE_OUT = 2 / 1e6, 10 / 1e6  # $ par jeton (gpt-6.1-sol)
TENSE_NAMES = {"present": "présent", "passe": "passé", "futur": "futur", "imperatif": "impératif"}
TABLES = {"present": "present", "passe": "past", "futur": "futur"}
FAMILY_NAMES = {
    "regulier": "racine régulière", "ayin-vav": "racine ע״ו / ע״י (lettre du milieu ו ou י)",
    "ayin-ayin": "racine ע״ע (deux dernières lettres identiques)", "pe-nun": "racine פ״נ (première lettre נ)",
    "pe-yod": "racine פ״י (première lettre י)", "pe-alef": "racine פ״א (première lettre א)",
    "lamed-he": "racine ל״ה (dernière lettre ה)", "lamed-alef": "racine ל״א (dernière lettre א)",
    "sifflante": "première lettre sifflante (ס, ש, צ, ז : inversion avec le ת du התפעל)",
    "gutturale-1": "première lettre gutturale (א, ה, ח, ע)", "gutturale-2": "lettre du milieu gutturale ou ר",
    "gutturale-3": "dernière lettre ח ou ע", "quadrilitere": "racine de quatre lettres",
    "irregulier": "verbe irrégulier"}

CONCEPT_PROMPT = """Tu rédiges la fiche d'un point de grammaire hébraïque pour un élève francophone débutant.
On te donne l'identifiant du concept, sa définition et son explication, et des phrases du cours qui l'emploient (avec
les mots qui le portent). Rédige :
- short : un intitulé court, de 3 à 7 mots, qui nomme le point (ex. « Le superlatif avec הכי », « את devant l'objet
  défini », « כדי + infinitif : pour ») ;
- details : l'explication, en 3 à 6 phrases courtes : la règle, ses formes ou ses cas, et 2 ou 3 exemples courts tirés
  des phrases données (en hébreu, sans nikkoud, chacun suivi de sa traduction française entre parenthèses).
Reste fidèle à la définition, n'invente aucune règle ni exception. Écris en français ; tout mot hébreu s'écrit en
écriture hébraïque, jamais en lettres latines."""

CONJUGATION_PROMPT = """Tu rédiges la fiche d'un modèle de conjugaison hébraïque pour un élève francophone débutant.
On te donne un binyan, une famille de racine (la particularité de la racine qui change les formes), un temps, les
verbes du cours qui suivent ce modèle, et la table de conjugaison de l'un d'eux à ce temps. Rédige :
- short : un intitulé court, de 2 à 6 mots (ex. « פעל ל״ה au présent », « התפעל, racine sifflante, au présent ») ;
- details : l'explication, en 2 à 5 phrases courtes : ce qui caractérise les formes de ce modèle à ce temps (ce que
  la particularité de la racine change par rapport au modèle régulier ; pour une racine régulière, la structure des
  formes), puis toutes les formes de la table, dans l'ordre donné, chacune avec sa personne (en hébreu, sans
  nikkoud), et enfin « Même modèle pour … » avec les autres verbes donnés.
N'invente aucune forme : reprends celles de la table. Écris en français ; tout mot hébreu s'écrit en écriture
hébraïque, jamais en lettres latines."""

# La mise en forme (scripts.format_topic_texts) prévoit une puce par forme du présent : pour un autre temps, une puce
# par forme de ce temps, dans l'ordre de l'explication.
FORMAT_ANY_TENSE = FORMAT_PROMPT.replace(
    "une\n  puce par forme du présent, dans l'ordre masculin singulier, féminin singulier, masculin pluriel, féminin "
    "pluriel.",
    "une\n  puce par forme du temps de la fiche, dans l'ordre de l'explication (au présent : masculin singulier, "
    "féminin singulier, masculin pluriel, féminin pluriel).")


class Card(BaseModel):
    short: str = Field(description="Intitulé court")
    details: str = Field(description="Explication rédigée")


async def call(client, limit, usage, prompt: str, text: str, schema):
    async with limit:
        response = await client.responses.parse(
            model=EVALUATOR["model"],
            reasoning={"effort": EVALUATOR["effort"]},
            input=[{"role": "system", "content": prompt}, {"role": "user", "content": text}],
            text_format=schema,
        )
    usage[0] += response.usage.input_tokens
    usage[1] += response.usage.output_tokens
    return response.output_parsed.model_dump()


def concept_cards(data: dict) -> dict[str, dict]:
    """Les fiches de concepts à rédiger : ceux de la liste filtrée sans fiche dans expression_topic_texts.json."""
    texts = json.loads(TOPIC_TEXTS.read_text(encoding="utf-8"))
    uses: dict[str, list[str]] = {}
    for p in data["phrases"]:
        for e in p["elements"]:
            if e["id"].startswith("concept:"):
                uses.setdefault(e["id"], []).append(f"{p['he']} (mots : {e['surface']})")
    cards = {}
    for code, (title, explanation) in concept_catalog().items():
        if code in NOT_CONCEPTS or f"expression:concept:{code}" in texts:
            continue
        explanation = explanation.split("concept_word")[0].strip()  # consigne de repérage, pas d'explication
        examples = "\n".join(f"- {u}" for u in uses.get(f"concept:{code}", [])[:EXAMPLES]) or "(aucune)"
        cards[f"concept:{code}"] = {"type": "concept", "concept": code,
                                    "input": f"Concept {code}\nDéfinition : {title}\nExplication : {explanation}\n"
                                             f"Phrases du cours :\n{examples}"}
    return cards


def conjugation_cards(data: dict) -> dict[str, dict]:
    """Les fiches de conjugaison : une par binyan × famille × temps employé dans le cours."""
    verbs, elements = get_dataset("verbe"), data["elements"]
    count = Counter(e["id"] for p in data["phrases"] for e in p["elements"])
    models: dict[tuple, list[str]] = {}
    for key, e in elements.items():
        if e["type"] == "conjugaison":
            models.setdefault((e["binyan"], e["famille"], e["temps"]), []).append(key)
    cards = {}
    for (binyan, famille, temps), keys in sorted(models.items()):
        keys.sort(key=lambda k: -count[k])
        names = [elements[k]["verbe"] for k in keys]
        table = next(((name, (verbs[name].get("conjugaisons") or {}).get(TABLES.get(temps, ""), {}))
                      for name in names if (verbs[name].get("conjugaisons") or {}).get(TABLES.get(temps, ""))),
                     (names[0], {}))
        forms = "\n".join(f"- {c['personne']} : {c['conjugaison']}" for c in table[1].values()) or "(pas de table)"
        cards[f"conjugaison:{binyan}:{famille}:{temps}"] = {
            "type": "conjugaison", "binyan": binyan, "famille": famille, "temps": temps, "verbes": names,
            "input": f"Binyan : {binyan}\nFamille : {FAMILY_NAMES.get(famille, famille)}\n"
                     f"Temps : {TENSE_NAMES[temps]}\nVerbes du cours : {', '.join(names)}\n"
                     f"Table de {table[0]} au {TENSE_NAMES[temps]} :\n{forms}"}
    return cards


PROMPTS = {"concept": CONCEPT_PROMPT, "conjugaison": CONJUGATION_PROMPT}


async def main(args: list[str]) -> None:
    data = json.loads(ELEMENTS.read_text(encoding="utf-8"))
    cards = json.loads(OUTPUT.read_text(encoding="utf-8")) if OUTPUT.exists() else {}
    for key, card in {**concept_cards(data), **conjugation_cards(data)}.items():
        cards.setdefault(key, {k: v for k, v in card.items() if k != "input"})
        cards[key]["_input"] = card["input"]
    client, limit, usage = AsyncOpenAI(api_key=OPENAI_API_KEY), asyncio.Semaphore(PARALLEL), [0, 0]
    todo = [k for k, c in cards.items() if not c.get("details") and c.get("_input")]
    print(f"{len(cards)} fiches, {len(todo)} à rédiger : {', '.join(todo)}", flush=True)
    if "--dry" in args:
        if todo:
            print(PROMPTS[cards[todo[0]]["type"]], "\n\n-----\n", cards[todo[0]]["_input"])
        return
    written = await asyncio.gather(*(call(client, limit, usage, PROMPTS[cards[k]["type"]], cards[k]["_input"], Card)
                                     for k in todo))
    for key, card in zip(todo, written):
        cards[key].update(card)
    todo = [k for k, c in cards.items() if c.get("details") and not c.get("course")]
    print(f"{len(todo)} à mettre en forme", flush=True)
    courses = await asyncio.gather(*(call(client, limit, usage, FORMAT_ANY_TENSE,
                                          f"Titre : {cards[k]['short']}\nExplication : {cards[k]['details']}", Course)
                                     for k in todo))
    for key, course in zip(todo, courses):
        cards[key]["course"] = course
    for card in cards.values():
        card.pop("_input", None)
    OUTPUT.write_text(json.dumps(cards, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(sys.argv[1:]))
