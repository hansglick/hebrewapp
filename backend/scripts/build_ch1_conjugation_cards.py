"""Les fiches de conjugaison du chapitre 1 (cf. demande explicite du user, 2026-11-19), d'après le rattachement des
verbes × temps du cours (data/ch1_conjugation_links.json, scripts.build_ch1_conjugation_links) :

- fiche existante (chapitre 0) : enrichie par le code, sans Sol. Les nouveaux verbes sont ajoutés à « verbes » et à la
  note « Même modèle pour … » ; « chapitre1 » = {"statut": "enrichie", "lecons", "verbes_ajoutes"} ;
- fiche nouvelle : rédigée par Sol comme au chapitre 0 (scripts.build_element_cards : rédaction short/details à
  partir de la table du verbe modèle, puis mise en forme en points de cours), « chapitre1 » = {"statut": "nouvelle",
  "lecons"}. Les nikkoud et la phonétique s'ajoutent ensuite avec --phonetique (scripts.build_card_phonetics).

La fiche « paal irrégulier au passé » du chapitre 0 est en fait celle de לתת : elle devient
conjugaison:paal:irregulier-latet:passe (une fiche par verbe irrégulier, cf. demande explicite du user) ; le renommage
dans element_cards.json se fera à la fusion.

Écrit dans data/element_cards_ch1.json, à côté des fiches du chapitre 1 déjà générées ; une fiche déjà rédigée n'est
pas refaite. Avec --dry : le prompt et un message ; avec --only k1,k2 : seulement ces fiches nouvelles.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.build_ch1_conjugation_cards [--dry] [--only …]
                          [--phonetique]
"""

import asyncio
import json
import sys

from openai import AsyncOpenAI

from app.config import DATA_DIR, OPENAI_API_KEY
from scripts import build_card_phonetics
from scripts.build_element_cards import (CONJUGATION_PROMPT, FAMILY_NAMES, FORMAT_ANY_TENSE, PRICE_IN, PRICE_OUT,
                                         TABLES, TENSE_NAMES, Card, call)
from scripts.format_topic_texts import Course

LINKS = DATA_DIR / "ch1_conjugation_links.json"
VERBS = DATA_DIR / "item_verbe.json"
CARDS = DATA_DIR / "element_cards.json"
OUTPUT = DATA_DIR / "element_cards_ch1.json"
PARALLEL = 8
EXTRA_NAMES = {"redouble": "dernière lettre redoublée (התכונן, התעורר : racine ע״ו, forme התפולל)",
               "etat": "verbe d'état (ישן : au présent, la forme du passé, sans préfixe ni voyelle o)"}
# Les puces des fiches du chapitre 0 : au présent, la forme et son genre-nombre ; au passé, le pronom et la forme,
# avec la traduction française. Le code vérifie que les puces sont exactement les formes de la table, dans l'ordre.
FORMAT_RULES = {
    "present": "Une puce par forme de la table et rien d'autre, dans l'ordre de l'explication : term = la forme seule "
               "(ex. « מבקש »), meaning = son genre et son nombre (« masculin singulier »). Laisse note vide.",
    "passe": "Une puce par forme de la table et rien d'autre, dans l'ordre de l'explication : term = le pronom "
             "suivi de la forme, séparés par une espace (ex. « אני ביקשתי », « הם/הן ביקשו »), meaning = sa "
             "traduction française (« j'ai demandé », « tu as demandé (masculin) »). "
             "Une particularité de forme va dans rule de sa puce. "
             "Laisse note vide."}
GENERAL = (" Ce qui caractérise tout le modèle va dans intro, pas dans la rule d'une puce ; « Même modèle pour » "
           "n'apparaît nulle part.")
PERSONS = {"present": ["masculin singulier", "masculin pluriel", "féminin singulier", "féminin pluriel"],
           "passe": ["אני", "אתה", "את", "הוא", "היא", "אנחנו", "אתם", "אתן", "הם/הן"]}


def family_name(famille: str) -> str:
    if famille.startswith("irregulier-"):
        return "verbe irrégulier"
    return " ; ".join(EXTRA_NAMES.get(f) or FAMILY_NAMES.get(f, f) for f in famille.split("+"))


def lessons(entry: dict, verbs: list[dict]) -> list[str]:
    return sorted({c for v in verbs for c in v["lecons"]}, key=lambda c: int(c.split(".")[1]))


def message(entry: dict, verbs_db: dict) -> str:
    model, tense = entry["modele"], entry["temps"]
    table = verbs_db[model]["conjugaisons"][TABLES[tense]]
    forms = "\n".join(f"- {PERSONS[tense][int(k)]} : {table[k]['conjugaison']}" for k in sorted(table, key=int))
    names = [v["infinitif"] for v in entry["verbes"]]
    sense = verbs_db[model].get("traduction", "")
    return (f"Binyan : {entry['binyan']}\nFamille : {family_name(entry['famille'])}\nTemps : {TENSE_NAMES[tense]}\n"
            f"Verbes du cours : {', '.join(names)}\nSens de {model} : {sense}\n"
            f"Table de {model} au {TENSE_NAMES[tense]} :\n{forms}")


def expected_terms(entry: dict, verbs_db: dict) -> list[str]:
    table = verbs_db[entry["modele"]]["conjugaisons"][TABLES[entry["temps"]]]
    forms = [table[k]["conjugaison"] for k in sorted(table, key=int)]
    if entry["temps"] == "present":  # ordre des fiches du chapitre 0 : m. sg., f. sg., m. pl., f. pl.
        return [forms[i] for i in (0, 2, 1, 3)]
    return [f"{p} {f}" for p, f in zip(PERSONS["passe"], forms)]


def same(term: str, wanted: str) -> bool:
    return " ".join(term.replace(" / ", "/").replace(":", " ").split()) == wanted


async def course_of(client, limit, usage, key: str, entry: dict, verbs_db: dict, card: dict, refused: list) -> dict:
    """La mise en forme, vérifiée : les puces sont les formes de la table, dans l'ordre ; redemandée une fois. La note
    « Même modèle pour … » est écrite par le code."""
    wanted, note = expected_terms(entry, verbs_db), ""
    for attempt in range(2):
        text = (f"Titre : {card['short']}\nExplication : {card['details']}\n\nConsigne pour cette fiche : "
                f"{FORMAT_RULES[entry['temps']]}{GENERAL}{note}")
        course = await call(client, limit, usage, FORMAT_ANY_TENSE, text, Course)
        terms = [p["term"] for p in course["points"]]
        if len(terms) == len(wanted) and all(same(t, w) for t, w in zip(terms, wanted)):
            break
        note = (f"\nTa réponse précédente a été refusée : les puces doivent être exactement, dans l'ordre : "
                f"{' ; '.join(wanted)} (tu as donné : {' ; '.join(terms)}).")
    else:
        refused.append(f"{key} : puces {terms}")
    for p, w in zip(course["points"], wanted):
        p["term"] = w if same(p["term"], w) else p["term"]
        if p["rule"].startswith("Même modèle"):
            p["rule"] = ""
    others = [v["infinitif"] for v in entry["verbes"] if v["infinitif"] != entry["modele"]]
    course["note"] = f"Même modèle pour {', '.join(others)}." if others else ""
    return course


def enrich(card: dict, entry: dict) -> dict:
    added = [v["infinitif"] for v in entry["verbes"] if v["infinitif"] not in card["verbes"]]
    card = json.loads(json.dumps(card))
    card["verbes"] += added
    if added:
        note = card["course"].get("note", "").rstrip(".")
        card["course"]["note"] = (f"{note}, {', '.join(added)}." if note.startswith("Même modèle")
                                  else f"Même modèle pour {', '.join(card['verbes'][1:])}.")
    card["chapitre1"] = {"statut": "enrichie", "lecons": lessons(entry, entry["verbes"]), "verbes_ajoutes": added}
    return card


async def main(args: list[str]) -> None:
    links = json.loads(LINKS.read_text(encoding="utf-8"))
    verbs_db = json.loads(VERBS.read_text(encoding="utf-8"))
    cards = json.loads(CARDS.read_text(encoding="utf-8"))
    out = json.loads(OUTPUT.read_text(encoding="utf-8")) if OUTPUT.exists() else {}
    if "--phonetique" in args:
        build_card_phonetics.CARDS = OUTPUT
        await build_card_phonetics.main([a for a in args if a == "--dry"])
        return
    for key, entry in links.items():
        if entry["existe"]:
            old = cards.get(key) or cards[key.replace("irregulier-latet", "irregulier")]
            if key.endswith("irregulier-latet:passe"):
                old = {**old, "famille": "irregulier-latet", "verbes": ["לתת"],
                       "course": {**old["course"], "note": ""}}
            out[key] = enrich(old, entry)
    todo = [k for k, e in links.items() if not e["existe"] and ("--redo" in args or not out.get(k, {}).get("course"))]
    if "--only" in args:
        todo = [k for k in todo if k in args[args.index("--only") + 1].split(",")]
    print(f"{sum(e['existe'] for e in links.values())} fiches enrichies, {len(todo)} à rédiger", flush=True)
    if "--dry" in args:
        if todo:
            print(f"\n===== prompt =====\n{CONJUGATION_PROMPT}\n\n----- message ({todo[0]}) -----\n"
                  f"{message(links[todo[0]], verbs_db)}")
        return
    client, limit, usage, refused = AsyncOpenAI(api_key=OPENAI_API_KEY), asyncio.Semaphore(PARALLEL), [0, 0], []
    written = await asyncio.gather(*(call(client, limit, usage, CONJUGATION_PROMPT, message(links[k], verbs_db), Card)
                                     for k in todo))
    courses = await asyncio.gather(*(course_of(client, limit, usage, k, links[k], verbs_db, w, refused)
                                     for k, w in zip(todo, written)))
    for key, w, course in zip(todo, written, courses):
        e = links[key]
        if e["famille"].startswith("irregulier-"):  # le nom du verbe, pas seulement « irrégulier »
            w["short"] = f"{e['modele']} au {TENSE_NAMES[e['temps']]}"
        out[key] = {"type": "conjugaison", "binyan": e["binyan"], "famille": e["famille"], "temps": e["temps"],
                    "verbes": [v["infinitif"] for v in e["verbes"]], **w, "course": course,
                    "chapitre1": {"statut": "nouvelle", "lecons": lessons(e, e["verbes"])}}
    OUTPUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(todo)} fiches rédigées, refus : {refused or 'aucun'} → {OUTPUT.name}")
    print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(sys.argv[1:]))
