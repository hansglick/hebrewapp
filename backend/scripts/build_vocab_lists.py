"""Les listes de vocabulaire du cours, nettoyées (cf. demande explicite du user, 2026-11-21) : chaque mot sous sa forme
la plus simple (masculin singulier, état absolu, sans article), espaces rétablis, orthographe corrigée (écriture
pleine) ; seuls restent les noms communs, les adjectifs et les smikhout ; les expressions, noms propres, pays,
adverbes, formes déclinées… sont supprimés. Les verbes : les infinitifs de item_verbe.json, sauf ceux qui n'en sont
pas (ÉCARTÉS).

Mots : les entrées de item_word.json rattachées à une leçon (chapitres 0 à 4). Sol (un appel par lot de BATCH
entrées, forme pointée + traduction) rend, pour chaque entrée, 0, 1 ou plusieurs mots (une paire קשה≠קל donne deux
mots ; une entrée supprimée, aucun, avec sa raison). Le code contrôle : lettres hébraïques seulement (et le guershayim
de מנכ"ל), une smikhout a au moins deux mots, un nom un seul ; une entrée en faute est redemandée une fois.
Un mot qui revient (deux entrées, ou une entrée et la moitié d'une paire) n'est gardé qu'une fois, à la leçon la plus
ancienne.

Écrit data/vocab_lists.json : {"mots": {forme: {"nature", "fr", "level", "sources": [entrées d'origine]}},
"supprimes": [{"source", "fr", "raison"}], "verbes": {infinitif: {"fr", "binyan", "level"}}, "verbes_ecartes":
[{"source", "raison"}]} ; aucun autre fichier n'est modifié. Avec --dry : le prompt et un message, sans appel ;
--trial N : environ N entrées, réparties sur les chapitres ; --fix : seulement les groupes et la fusion des
orthographes (fix), sur le fichier déjà écrit, sans appel.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.build_vocab_lists [--dry] [--trial 60] [--fix]
"""

import asyncio
import json
import re
import sys
from typing import Literal

from openai import AsyncOpenAI
from pydantic import BaseModel

from app.config import DATA_DIR, OPENAI_API_KEY
from app.revision_agent.config import EVALUATOR
from scripts.build_ch1_declensions import NIQQUD, PARALLEL, PRICE_IN, PRICE_OUT

WORDS = DATA_DIR / "item_word.json"
VERBS = DATA_DIR / "item_verbe.json"
OUTPUT = DATA_DIR / "vocab_lists.json"
BATCH = 30
HEBREW = re.compile(r'[א-ת]+(?:"[א-ת]+)?(?: [א-ת]+(?:"[א-ת]+)?)*')
# Les entrées de item_verbe.json qui ne sont pas un verbe à l'infinitif.
ECARTES = {"לשים לב": "expression (לשים לב ל־), pas un infinitif seul",
           "יכול": "modal (concept 0.17), pas un infinitif"}

# Les groupes nom + adjectif figés, gardés ensemble (cf. demande explicite du user, 2026-11-21 : Sol les avait
# coupés en deux mots) : entrée d'origine sans nikkoud → [(forme, traduction)], de nature « groupe ».
GROUPS = {
    "רכבת קלה": [("רכבת קלה", "Tramway")],
    "קפה הפוך": [("קפה הפוך", "Café au lait")],
    "שעון מעורר": [("שעון מעורר", "Réveil")],
    "כ ב יש מ היר": [("כביש מהיר", "Autoroute")],
    "כביש ראשי": [("כביש ראשי", "Route principale")],
    "מחלה מידבקת": [("מחלה מידבקת", "Maladie contagieuse")],
    "מחלה מדבקת": [("מחלה מידבקת", "Maladie contagieuse")],
    "בית ספר יסודי": [("בית ספר יסודי", "École primaire")],
    "בית הספר היסודי": [("בית ספר יסודי", "École primaire")],
    "חשבון עובר ושב - עו״ש": [("חשבון עובר ושב", "Compte courant"), ('עו"ש', "Compte courant (abréviation)")],
}

# Les entrées supprimées par Sol mais gardées (cf. demande explicite du user, 2026-11-21 : כולם / כולנו sont du
# vocabulaire) : entrée d'origine sans nikkoud → (forme, nature, traduction).
KEPT = {"כולם": ("כולם", "pronom", "Tous, tout le monde")}

PROMPT = """Tu nettoies la liste de vocabulaire d'un cours d'hébreu moderne pour francophones. Chaque entrée numérotée \
est donnée avec son nikkoud et sa traduction française. Pour chaque entrée, rends la liste des mots qu'elle contient, \
à garder dans le vocabulaire ; seuls sont gardés :
- nom : un nom commun (שעה, ספק, גיסה) ;
- adjectif : un adjectif, ou un participe employé comme adjectif (עמוס, מקולקל, תקוע) ; un adjectif de deux mots \
reste un seul adjectif (בלתי אפשרי) ;
- smikhout : un nom composé à l'état construit (בית ספר, ארוחת ערב, חנות בגדים) ;
- groupe : un nom suivi d'un adjectif qui forment ensemble un mot figé, gardés ensemble (שעון מעורר, רכבת קלה, קפה \
הפוך).
Pour chaque mot gardé :
- he : sa forme la plus simple : masculin singulier pour un adjectif, singulier pour un nom (sauf un nom qui n'existe \
qu'au pluriel, comme מים), état absolu, sans article ni préfixe ni suffixe ; sans nikkoud, en écriture pleine \
moderne (מוצלח, מסובך, מצטיין), les mots séparés par une espace ; un sigle garde son guershayim (מנכ"ל) ;
- nature : nom, adjectif ou smikhout ;
- fr : la traduction française de cette forme (« Hypocrite, coloré » ; « Belle-sœur »), sans les marques de \
pluriel ou de féminin ajoutées pour l'entrée d'origine.
Une entrée qui réunit deux mots (קשה≠קל, משהו≠מישהו) donne chacun des mots à garder. Une entrée qui n'est ni un \
nom commun, ni un adjectif, ni une smikhout (expression ou locution : אחת ולתמיד, בזמן האחרון ; adverbe : באמת, \
בצדק, מחרתיים ; nom propre, pays, ville, langue employée comme nom propre ; pronom ; forme déclinée : לעצמי ; \
interjection : סליחה ; mot grammatical : כאילו, משהו) donne une liste vide, avec sa raison en quelques mots dans \
raison ; sinon raison est vide."""


class Word(BaseModel):
    he: str
    nature: Literal["nom", "adjectif", "smikhout", "groupe"]
    fr: str


class Entry(BaseModel):
    numero: int
    mots: list[Word]
    raison: str


class Answer(BaseModel):
    entrees: list[Entry]


def lesson_key(level: str) -> tuple[int, int]:
    chapter, lesson = level.split(".")
    return int(chapter), int(lesson)


def course_words() -> list[tuple[str, dict]]:
    data = json.loads(WORDS.read_text(encoding="utf-8"))
    items = [(k, {"original": x["original"].strip(), "fr": x["french"].strip(),
                  "level": f"{x['chapter']}.{x['lesson'].zfill(2)}"}) for k, x in data.items() if x["chapter"] != ""]
    return sorted(items, key=lambda kv: lesson_key(kv[1]["level"]))


def verbs() -> tuple[dict, list]:
    data = json.loads(VERBS.read_text(encoding="utf-8"))
    kept = {k: {"fr": x["traduction"], "binyan": x["binyan"], "level": f"{x['chapter']}.{str(x['lesson']).zfill(2)}"}
            for k, x in data.items() if k not in ECARTES}
    return kept, [{"source": k, "raison": r} for k, r in ECARTES.items() if k in data]


def problem(entry: Entry) -> str:
    faults = []
    for w in entry.mots:
        if not HEBREW.fullmatch(w.he):
            faults.append(f"« {w.he} » : seulement des lettres hébraïques sans nikkoud, mots séparés par une espace")
        elif w.nature in ("smikhout", "groupe") and " " not in w.he:
            faults.append(f"« {w.he} » est un seul mot, pas une {w.nature}")
        elif w.nature == "nom" and " " in w.he:
            faults.append(f"« {w.he} » a plusieurs mots : smikhout, ou à supprimer")
        if not w.fr.strip():
            faults.append(f"« {w.he} » sans traduction")
    if not entry.mots and not entry.raison.strip():
        faults.append("entrée supprimée sans raison")
    return " ; ".join(faults)


def message(items, note: str = "") -> str:
    return "\n".join(f"{n}. {x['original']} ({x['fr']})" for n, (_, x) in enumerate(items, 1)) + note


async def ask(client, limit, usage, items, note: str = "") -> Answer:
    async with limit:
        response = await client.responses.parse(
            model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
            input=[{"role": "system", "content": PROMPT}, {"role": "user", "content": message(items, note)}],
            text_format=Answer)
    usage[0] += response.usage.input_tokens
    usage[1] += response.usage.output_tokens
    return response.output_parsed


async def batch(client, limit, usage, items, results, refused) -> None:
    todo, note = items, ""
    for attempt in range(2):
        answer = await ask(client, limit, usage, todo, note)
        found = {e.numero: e for e in answer.entrees}
        problems = {}
        for n, (key, x) in enumerate(todo, 1):
            entry = found.get(n)
            fault = problem(entry) if entry else "entrée manquante"
            if fault:
                problems[key] = fault
            if entry and (not fault or attempt):
                words = [w.model_copy(update={"he": NIQQUD.sub("", w.he).strip()}) for w in entry.mots]
                results[key] = (x, [w for w in words if HEBREW.fullmatch(w.he)], entry.raison.strip())
        todo = [(k, x) for k, x in todo if k in problems]
        if not todo:
            return
        note = "\n\nTa réponse précédente a été refusée pour : " + " ; ".join(
            f"entrée {n} ({problems[k]})" for n, (k, _) in enumerate(todo, 1)) + "."
    refused += [f"{k} : {problems[k]}" for k, _ in todo]


def assemble(items, results) -> tuple[dict, list]:
    mots, supprimes = {}, []
    for key, _ in items:
        if key not in results:
            continue
        x, words, raison = results[key]
        if not words:
            supprimes.append({"source": x["original"], "fr": x["fr"], "raison": raison})
        for w in words:
            if w.he in mots:
                mots[w.he]["sources"].append(x["original"])
            else:
                mots[w.he] = {"nature": w.nature, "fr": w.fr, "level": x["level"], "sources": [x["original"]]}
    return fix(mots, items), kept_out(supprimes)


def kept_out(supprimes: list) -> list:
    return [s for s in supprimes if NIQQUD.sub("", s["source"]) not in KEPT]


def skeleton(he: str) -> str:
    return re.sub("(?<!^)[וי]", "", he)


def fix(mots: dict, items) -> dict:
    """Les groupes figés (GROUPS) remplacent les mots tirés de leur entrée ; puis deux orthographes d'un même mot
    (même squelette sans ו ni י, même nature, même traduction : מידבק, מדבק) sont fusionnées sous la plus pleine."""
    levels = {NIQQUD.sub("", x["original"]): (x["original"], x["level"]) for _, x in items}
    sources = {levels[k][0] for k in GROUPS if k in levels}
    for he in list(mots):
        mots[he]["sources"] = [s for s in mots[he]["sources"] if s not in sources]
        if not mots[he]["sources"]:
            del mots[he]
    for key, words in GROUPS.items():
        if key not in levels:
            continue
        original, level = levels[key]
        for he, fr in words:
            nature = "groupe" if " " in he else "nom"
            if he in mots:
                mots[he]["sources"].append(original)
                mots[he]["level"] = min(mots[he]["level"], level, key=lesson_key)
            else:
                mots[he] = {"nature": nature, "fr": fr, "level": level, "sources": [original]}
    for key, (he, nature, fr) in KEPT.items():
        if key in levels and he not in mots:
            mots[he] = {"nature": nature, "fr": fr, "level": levels[key][1], "sources": [levels[key][0]]}
    by = {}
    for he, m in mots.items():
        by.setdefault((skeleton(he), m["nature"], m["fr"].lower()), []).append(he)
    for same in by.values():
        if len(same) > 1:
            keep = max(same, key=len)
            for he in same:
                if he != keep:
                    m = mots.pop(he)
                    mots[keep]["sources"] += m["sources"]
                    mots[keep]["level"] = min(mots[keep]["level"], m["level"], key=lesson_key)
    return dict(sorted(mots.items(), key=lambda kv: lesson_key(kv[1]["level"])))


async def main(args: list[str]) -> None:
    items = course_words()
    if "--fix" in args:
        data = json.loads(OUTPUT.read_text(encoding="utf-8"))
        before = len(data["mots"])
        data["mots"], data["supprimes"] = fix(data["mots"], items), kept_out(data["supprimes"])
        OUTPUT.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{before} → {len(data['mots'])} mots ; groupes : "
              f"{[he for he, m in data['mots'].items() if m['nature'] == 'groupe']} → {OUTPUT.name}")
        return
    if "--trial" in args:
        items = items[::max(1, len(items) // int(args[args.index("--trial") + 1]))]  # réparties sur les chapitres
    batches = [items[i:i + BATCH] for i in range(0, len(items), BATCH)]
    verbes, ecartes = verbs()
    print(f"{len(items)} entrées, {len(batches)} appels ; {len(verbes)} verbes, {len(ecartes)} écartés", flush=True)
    if "--dry" in args:
        print(f"\n===== prompt =====\n{PROMPT}\n\n----- message -----\n{message(batches[0])}")
        return
    client, limit, usage, results, refused = AsyncOpenAI(api_key=OPENAI_API_KEY), asyncio.Semaphore(PARALLEL), \
        [0, 0], {}, []
    await asyncio.gather(*(batch(client, limit, usage, b, results, refused) for b in batches))
    mots, supprimes = assemble(items, results)
    OUTPUT.write_text(json.dumps({"mots": mots, "supprimes": supprimes, "verbes": verbes, "verbes_ecartes": ecartes},
                                 ensure_ascii=False, indent=1), encoding="utf-8")
    natures = {n: sum(m["nature"] == n for m in mots.values()) for n in ("nom", "adjectif", "smikhout", "groupe")}
    changed = sum(NIQQUD.sub("", m["sources"][0]) != he for he, m in mots.items())
    print(f"{len(mots)} mots gardés {natures}, dont {changed} modifiés ; {len(supprimes)} entrées supprimées ; "
          f"refus : {refused or 'aucun'} → {OUTPUT.name}")
    print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(sys.argv[1:]))
