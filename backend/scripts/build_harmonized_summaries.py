"""Harmonisation des fiches binyan × temps du פיעל et du התפעל (cf. demande explicite du user, 2026-11-23) : les
mêmes moules au présent, au passé et au futur, et plus d'irrégulier là où un moule existe (לעצבן, להזדרז, להשתנות,
להתעורר, להתכונן, להסתובב, להשתולל, להתראות).

Moules validés par le user :
- פיעל : régulier, racine à quatre lettres, racine terminée par ה ;
- התפעל : régulier, inversion du ת (1re lettre ס, ש, צ ou ז, ת devenu ט après צ et ד après ז), racine à quatre lettres,
  base en ו avec consonne finale répétée (להתעורר), racine terminée par ה.
Le code range chaque verbe de la fiche actuelle (moules et irréguliers) d'après sa racine (item_verbe.json) ; un verbe
qui a deux particularités va dans le moule le plus particulier (base en ו, puis racine en ה, puis inversion, puis
quatre lettres), l'autre est signalée en remarque, comme les gutturales (scripts.build_revision_phrase_elements.family).
Sol rédige l'intro, le repérage et la règle de chaque moule et choisit son représentatif (prompt des moules imposés de
scripts.build_ch2_4_conjugation_summaries) ; le nom du moule est fixé par le code, le même aux trois temps. Tables :
base, nikkoud et phonétique comme dans ce script.

Met à jour les six fiches de data/conjugation_summaries_ch2_4.json (statut « harmonisee »). Avec --dry : le prompt et
un message. Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.build_harmonized_summaries [--dry] [--only …]
"""

import asyncio
import json
import re
import sys

from openai import AsyncOpenAI

from app.config import DATA_DIR, OPENAI_API_KEY
from scripts.build_ch2_4_conjugation_summaries import (CONCEPTS, HEBREW_BINYANS, OUTPUT, PARALLEL, PRICE_IN,
                                                        PRICE_OUT, PROMPT_IMPOSED, TENSE_NAMES, Summary, ask_checked,
                                                        check_imposed, lessons, shown, table)
from scripts.build_revision_phrase_elements import family

VERBS = DATA_DIR / "item_verbe.json"
KEYS = [f"{b}:{t}" for b in ("piel", "hitpael") for t in ("present", "passe", "futur")]
NAMES = {"regulier": "Le moule régulier", "quatre": "Les racines à quatre lettres",
         "he": "Les racines terminées par ה", "inversion": "L'inversion du ת après ס, ש, צ ou ז",
         "repete": "La base en ו avec consonne finale répétée"}
DESCRIPTION = {"regulier": "racine de trois lettres sans particularité de conjugaison",
               "quatre": "racine de quatre lettres",
               "he": "racine terminée par ה (infinitif en ות)",
               "inversion": "1re lettre de la racine ס, ש, צ ou ז : le ת du préfixe passe après elle (devient ט après "
                            "צ, ד après ז)",
               "repete": "racine dont la 2e lettre est ו ou dont les deux dernières sont identiques : base en ו et "
                         "consonne finale répétée (עורר, כונן)"}
ORDER = {"piel": ["regulier", "quatre", "he"], "hitpael": ["regulier", "inversion", "quatre", "repete", "he"]}
FEATURES = {"inversion": "inversion du ת", "quatre": "racine à quatre lettres", "he": "racine terminée par ה",
            "gutturale-1": "1re lettre gutturale", "gutturale-2": "2e lettre gutturale",
            "gutturale-3": "3e lettre gutturale", "lamed-alef": "racine terminée par א"}
FINALS = str.maketrans("ךםןףץ", "כמנפצ")
REPEATED = re.compile(r"ו(.)\1$")


def features(verb: str, binyan: str, entry: dict) -> list[str]:
    """Les particularités du verbe, de la plus particulière à la moins particulière."""
    root = entry["racine"].split("-")
    found = []
    if binyan == "hitpael" and REPEATED.search(verb.translate(FINALS)):
        found.append("repete")
    if root[-1] == "ה":
        found.append("he")
    if binyan == "hitpael" and root[0] in "סשצז":
        found.append("inversion")
    if len(root) == 4:
        found.append("quatre")
    return found


def groups_of(key: str, card: dict, db: dict) -> list[dict]:
    """Les moules imposés de la fiche : [{cle, verbes, remarques}], dans l'ordre validé, les moules vides retirés."""
    binyan, tense = key.split(":")
    verbs = [v for m in card["moules"] for v in m["verbes"]] + [i["verbe"] for i in card["irreguliers"]]
    groups = {name: {"cle": NAMES[name], "verbes": [], "remarques": {}} for name in ORDER[binyan]}
    for verb in verbs:
        found = features(verb, binyan, db[verb])
        mould = found[0] if found else "regulier"
        remarks = [FEATURES[f] for f in found[1:]]
        remarks += [FEATURES[f] for f in family(verb, binyan, db[verb]["racine"], tense).split("+") if
                    f.startswith("gutturale") or f == "lamed-alef"]
        groups[mould]["verbes"].append(verb)
        if remarks:
            groups[mould]["remarques"][verb] = remarks
    return [groups[name] | {"description": DESCRIPTION[name]} for name in ORDER[binyan] if groups[name]["verbes"]]


def message(key: str, groups: list[dict], card: dict, concepts: dict, db: dict) -> str:
    binyan, tense = key.split(":")
    parts = []
    for g in groups:
        lines = "\n".join(f"  - {v} ({db[v]['traduction']}) : {shown(db[v], tense)}" for v in g["verbes"])
        notes = ("\n  Remarques (particularités de la racine à signaler) : " + ", ".join(
            f"{v} ({' / '.join(r)})" for v, r in g["remarques"].items())) if g["remarques"] else ""
        parts.append(f"Moule « {g['cle']} » ({g['description']} ; {len(g['verbes'])} verbes) :\n{lines}{notes}")
    return (f"Binyan : {HEBREW_BINYANS[binyan]} ({binyan})\nTemps : {TENSE_NAMES[tense]}\n\nExplications des leçons :"
            f"\n\n{lessons(card['concepts'], concepts)}\n\n" + "\n\n".join(parts))


async def harmonize(client, limit, usage, key, ctx, results, refused) -> None:
    db, concepts, card = ctx["db"], ctx["concepts"], ctx["cards"][f"recap:{key}"]
    groups = groups_of(key, card, db)
    summary = await ask_checked(client, limit, usage, PROMPT_IMPOSED, message(key, groups, card, concepts, db),
                                Summary, check_imposed(groups, []), refused, key)
    by_key = {g["cle"]: g for g in groups}
    moulds = [{**m.model_dump(), "nom": m.cle, "verbes": by_key[m.cle]["verbes"]} for m in summary.moules
              if m.cle in by_key]
    tables = await asyncio.gather(*(table(client, limit, usage, m["representatif"], key, {}, db, {}, refused)
                                    for m in moulds))
    for m, rows in zip(moulds, tables):
        m.pop("cle")
        m["conjugaison"] = rows
    binyan, tense = key.split(":")
    results[f"recap:{key}"] = {"binyan": binyan, "temps": tense, "statut": "harmonisee", "concepts": card["concepts"],
                               "intro": summary.intro, "moules": moulds, "irreguliers": [], "note": summary.note}


async def main(args: list[str]) -> None:
    ctx = {"db": json.loads(VERBS.read_text(encoding="utf-8")), "cards": json.loads(OUTPUT.read_text(encoding="utf-8")),
           "concepts": json.loads(CONCEPTS.read_text(encoding="utf-8"))}
    keys = [k for k in KEYS if "--only" not in args or k in args[args.index("--only") + 1].split(",")]
    for key in keys:
        groups = groups_of(key, ctx["cards"][f"recap:{key}"], ctx["db"])
        print(key, " | ".join(f"{g['cle']} ({len(g['verbes'])})" for g in groups))
    if "--dry" in args:
        key = keys[0]
        groups = groups_of(key, ctx["cards"][f"recap:{key}"], ctx["db"])
        print(f"\n===== prompt =====\n{PROMPT_IMPOSED}\n\n----- message ({key}) -----\n"
              f"{message(key, groups, ctx['cards'][f'recap:{key}'], ctx['concepts'], ctx['db'])}")
        return
    client, limit, usage, results, refused = AsyncOpenAI(api_key=OPENAI_API_KEY), asyncio.Semaphore(PARALLEL), \
        [0, 0], {}, []
    await asyncio.gather(*(harmonize(client, limit, usage, k, ctx, results, refused) for k in keys))
    out = json.loads(OUTPUT.read_text(encoding="utf-8"))
    out.update(results)
    OUTPUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(results)} fiches écrites, refus : {refused or 'aucun'} → {OUTPUT.name}")
    print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(sys.argv[1:]))
