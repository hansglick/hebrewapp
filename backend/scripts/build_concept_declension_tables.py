"""Les tables de déclinaison des fiches concept qui portent sur un mot décliné (demande du user, 2026-11-21 : « que la
fiche concept contienne, dans ces cas particuliers qui sont des déclinaisons, une table des déclinaisons pour tous les
pronoms qui font sens »).

Les formes sont écrites ici, à la main (déclinaisons régulières, sans ambiguïté) ; Sol n'ajoute que le nikkoud et la
phonétique (prompt et contrôle de scripts.build_card_phonetics). Chaque forme est envoyée précédée de son pronom (« את
בזכותך ») pour que le nikkoud distingue toi masculin et toi féminin ; le pronom est retiré du résultat.

Chaque table est ajoutée à la fiche, dans course.tables (même forme que les tables des fiches de déclinaison, avec
deux colonnes de plus) : {"title", "columns": ["", "forme", "nikkoud", "prononciation"], "rows": [[pronom, forme,
pointée, phonétique]]}. Modifie data/element_cards_ch2_4.json : une table déjà présente (même titre) est remplacée.
Ces fiches prennent le type « declinaison_autre » au lieu de « concept » (cf. demande explicite du user, 2026-11-21 :
les fiches concept qui abordent une déclinaison appartiennent à un type « déclinaison autre ») ; leur identifiant
(concept:2.11…) ne change pas. À relancer après une nouvelle génération de ces fiches par
scripts.build_chapters2_4_concept_cards. Avec --dry : les tables, sans appel ; avec --mark : seulement le type, sans
appel.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.build_concept_declension_tables [--dry | --mark]
"""

import asyncio
import json
import sys

from openai import AsyncOpenAI

from app.config import DATA_DIR, OPENAI_API_KEY
from scripts import build_card_phonetics
from scripts.build_card_phonetics import PARALLEL, PRICE_IN, PRICE_OUT

CARDS = DATA_DIR / "element_cards_ch2_4.json"
TYPE = "declinaison_autre"
PERSONS = [("moi", "אני"), ("toi (masc.)", "אתה"), ("toi (fém.)", "את"), ("lui", "הוא"), ("elle", "היא"),
           ("nous", "אנחנו"), ("vous (masc.)", "אתם"), ("vous (fém.)", "אתן"), ("eux", "הם"), ("elles", "הן")]
PLURAL = PERSONS[5:]


def regular(stem: str, persons=PERSONS, plural_stem: str = "") -> list[tuple[str, str, str]]:
    """La déclinaison sur une base au singulier (בזכות → בזכותי, בזכותך…) ; plural_stem : base des noms au pluriel
    (בעיני → בעיניי, בעינייך…)."""
    if plural_stem:
        ends = ["י", "ך", "יך", "ו", "ה", "נו", "כם", "כן", "הם", "הן"]
        forms = [plural_stem + e for e in ends]
    else:
        forms = [stem + e for e in ["י", "ך", "ך", "ו", "ה", "נו", "כם", "כן", "ם", "ן"]]
    table = dict(zip([p for p, _ in PERSONS], forms))
    return [(label, he, table[label]) for label, he in persons]


TABLES = {
    "concept:2.11": [
        ("Deux", [("nous (masc.)", "אנחנו", "שנינו"), ("nous (fém.)", "אנחנו", "שתינו"),
                  ("vous (masc.)", "אתם", "שניכם"), ("vous (fém.)", "אתן", "שתיכן"),
                  ("eux", "הם", "שניהם"), ("elles", "הן", "שתיהן")]),
        ("Trois", [("nous", "אנחנו", "שלושתנו"), ("vous (masc.)", "אתם", "שלושתכם"),
                   ("vous (fém.)", "אתן", "שלושתכן"), ("eux", "הם", "שלושתם"), ("elles", "הן", "שלושתן")]),
        ("Quatre", [("nous", "אנחנו", "ארבעתנו"), ("vous (masc.)", "אתם", "ארבעתכם"),
                    ("vous (fém.)", "אתן", "ארבעתכן"), ("eux", "הם", "ארבעתם"), ("elles", "הן", "ארבעתן")]),
    ],
    "concept:2.12": [("Le nom בית (maison)", regular("בית")),
                     ("Le nom דעה (avis) : le ה final devient ת", regular("דעת"))],
    "concept:2.22": [("La déclinaison de בעיני", regular("", plural_stem="בעיני"))],
    "concept:2.29b": [("La déclinaison de בזכות", regular("בזכות"))],
    "concept:2.32": [("La déclinaison de עצם", regular("עצמ"))],
    "concept:2.43": [("La déclinaison de באשמת", regular("באשמת"))],
    "concept:3.06b": [("La déclinaison de רוב", regular("רוב", PLURAL))],
}
FINALS = str.maketrans("כמנפצ", "ךםןףץ")


def final(form: str) -> str:
    return form[:-1] + form[-1].translate(FINALS)


async def fill(client, limit, usage, title, rows, refused) -> dict:
    rows = [(label, he, final(form)) for label, he, form in rows]
    texts = [f"{he} {form}" for _, he, form in rows]
    accepted = await build_card_phonetics.ask(client, limit, usage, texts)
    missing = [i for i in range(len(texts)) if i not in accepted]
    if missing:
        retry = await build_card_phonetics.ask(client, limit, usage, [texts[i] for i in missing])
        accepted.update({missing[j]: v for j, v in retry.items()})
    out = []
    for i, (label, _, form) in enumerate(rows):
        if i in accepted:
            pointed, phonetic = (" ".join(v.split()[1:]) for v in accepted[i])
        else:
            pointed, phonetic = "", ""
            refused.append(f"{title} : {form}")
        out.append([label, form, pointed, phonetic])
    return {"title": title, "columns": ["", "forme", "nikkoud", "prononciation"], "rows": out}


async def main(args: list[str]) -> None:
    cards = json.loads(CARDS.read_text(encoding="utf-8"))
    if "--dry" in args:
        for key, tables in TABLES.items():
            print(f"\n== {key} ({cards[key]['short']})")
            for title, rows in tables:
                print(f"  {title} : " + " ; ".join(f"{label} {final(form)}" for label, _, form in rows))
        return
    for key in TABLES:
        cards[key]["type"] = TYPE
    if "--mark" in args:
        CARDS.write_text(json.dumps(cards, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{len(TABLES)} fiches de type {TYPE} : {' '.join(TABLES)} → {CARDS.name}")
        return
    client, limit, usage, refused = AsyncOpenAI(api_key=OPENAI_API_KEY), asyncio.Semaphore(PARALLEL), [0, 0], []
    jobs = [(key, title, rows) for key, tables in TABLES.items() for title, rows in tables]
    done = await asyncio.gather(*(fill(client, limit, usage, title, rows, refused) for _, title, rows in jobs))
    for (key, _, _), table in zip(jobs, done):
        course = cards[key]["course"]
        course["tables"] = [t for t in course.get("tables") or [] if t["title"] != table["title"]] + [table]
    CARDS.write_text(json.dumps(cards, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(done)} tables dans {len(TABLES)} fiches ; refus : {refused or 'aucun'} → {CARDS.name}")
    print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(sys.argv[1:]))
