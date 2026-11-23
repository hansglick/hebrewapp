"""Les 20 fiches de déclinaison des chapitres 0 à 4, harmonisées et enrichies (demande du user, 2026-11-21 : « que les
21 fiches finissent par avoir la même forme »). Les fiches de départ : celles du chapitre 0 (element_cards.json) et du
chapitre 1 (element_cards_ch1.json ; pour אל et ב, la version enrichie au chapitre 1 remplace celle du chapitre 0) ;
la fiche nouvelle de על יד (NEW_CARDS) part d'une table seule.

Décisions du user (2026-11-21) :
1. chaque fiche dit quels éléments elle couvre (« elements » : preposition:<base>, pronom_objet:<base>) : le code
   les tire des relevés (chapitres 1 à 4 : ch1_declensions.json, ch2_4_declensions.json) et des fiches de départ ;
2. les points sont rangés en catégories : préposition déclinée, pronom objet, et « à retenir » pour les remarques
   sur la déclinaison elle-même ;
3. la table porte le nikkoud et la phonétique de chaque forme (le « toi » masculin et féminin n'est plus ambigu) ;
4. une petite introduction (details) qui cite la déclinaison.

Sol reçoit la fiche de départ, sa table, et des phrases du cours où la préposition est déclinée (au plus SAMPLE par
emploi, les plus courtes, des formes variées), avec les verbes qu'elle complète le plus souvent ; il réécrit la fiche
en gardant chaque point existant (même term) et peut en ajouter tirés des phrases du cours. Le code contrôle : tous
les points existants gardés, chaque catégorie des éléments couverte, chaque exemple contient une forme de la table,
l'introduction cite au moins trois formes. Puis nikkoud et phonétique (scripts.build_card_phonetics) : la table
(chaque forme précédée de son pronom, retiré ensuite), les points écrits en hébreu et tous les exemples.

Écrit dans data/declension_cards.json : {"declinaison:<base>": fiche, avec « harmonisation » : {statut, depart
(chapitre de la fiche de départ), avant (la fiche de départ)}}. Avec --dry : le prompt et un message ; --only a,b.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.build_declension_cards [--dry] [--only ל,על]
"""

import asyncio
import json
import re
import sys
from collections import Counter, defaultdict
from typing import Literal

from openai import AsyncOpenAI
from pydantic import BaseModel

from app.config import DATA_DIR, OPENAI_API_KEY
from app.revision_agent.config import EVALUATOR
from scripts import build_card_phonetics
from scripts.build_ch1_declensions import PREFIXES, normal, words_of

CARDS = [("0", DATA_DIR / "element_cards.json"), ("1", DATA_DIR / "element_cards_ch1.json")]
RELEVES = [DATA_DIR / "ch1_declensions.json", DATA_DIR / "ch2_4_declensions.json"]
OUTPUT = DATA_DIR / "declension_cards.json"
PARALLEL = 8
PRICE_IN, PRICE_OUT = 2 / 1e6, 10 / 1e6  # $ par jeton (gpt-6.1-sol)
SAMPLE = 6
LATIN = re.compile(r"[A-Za-zÀ-ÿ]")
PRONOUNS = {"moi": "אני", "toi (masc.)": "אתה", "toi (fém.)": "את", "lui": "הוא", "elle": "היא", "nous": "אנחנו",
            "vous (masc.)": "אתם", "vous (fém.)": "אתן", "eux": "הם", "elles": "הן"}
CATEGORIES = {"preposition": "Préposition déclinée", "pronom_objet": "Pronom objet", "declinaison": "À retenir"}
# Les fiches nouvelles, sans fiche de départ (cf. demande explicite du user, 2026-11-21 : une fiche pour על יד, 9
# formes aux chapitres 1 et 2, relevées « hors_cours ») : la table est écrite ici, à la main ; Sol écrit le reste.
NEW_CARDS = {
    "על יד": {"type": "declinaison", "base": "על יד", "short": "", "details": "",
              "course": {"intro": "", "points": [], "note": "Dans la langue parlée, on dit aussi ליד : לידי, לידך…",
                         "tables": [{"title": "La déclinaison", "columns": ["", "forme"], "rows": [
                             [label, "על " + form] for label, form in zip(PRONOUNS, (
                                 "ידי", "ידך", "ידך", "ידו", "ידה", "ידינו", "ידכם", "ידכן", "ידם", "ידן"))]}]}},
}

PROMPT = """Tu harmonises, pour un élève francophone débutant en hébreu, la fiche d'une préposition qui se décline \
(לי, לך, לו…). On te donne la fiche actuelle, sa table de déclinaison, les emplois à couvrir, et des phrases du cours \
où cette préposition est déclinée, avec les verbes qu'elle complète le plus souvent. Les deux emplois possibles :
- preposition (préposition déclinée) : la forme se rattache à un nom, un adjectif, יש / אין ou un verbe de lieu, \
sans en être le complément (יש לי, קר לנו, הספר שלי, הם גרים אצלי) ;
- pronom_objet : la forme est le complément d'un verbe construit avec cette préposition (אני אוהב אותה, תן לי, \
חשבתי עליך) ; les tournures impersonnelles où la forme désigne celui qui ressent (בא לי, נמאס לי, קר לי) sont \
des prépositions déclinées.
Rédige la fiche :
- short : un titre court (« ל décliné : à moi, à toi… ») ;
- details : une petite introduction de 2 ou 3 phrases : ce que veut dire la préposition, à quoi sert sa déclinaison, \
en citant quelques formes de la table ;
- intro : une phrase d'accroche ;
- points : chaque point de la fiche actuelle, gardé avec son term exact (tu peux améliorer sa règle et ses \
exemples), et au besoin quelques points nouveaux tirés des phrases du cours (un verbe fréquent, une tournure). \
Chaque point a une categorie : preposition, pronom_objet (seulement parmi les emplois à couvrir), ou declinaison pour \
une remarque sur les formes elles-mêmes ; chaque emploi à couvrir a au moins un point. Un point : term (le mot ou la \
tournure, en hébreu si possible), meaning (sa traduction), rule (une ou deux phrases d'explication, sans recopier \
les exemples), examples (1 ou 2 phrases, de \
préférence celles du cours, chacune avec au moins une forme déclinée de la table, et leur traduction) ;
- note : une remarque utile, ou vide.
Écris en français, en tutoyant l'élève ; l'hébreu sans nikkoud."""


class Example(BaseModel):
    he: str
    fr: str


class Point(BaseModel):
    categorie: Literal["preposition", "pronom_objet", "declinaison"]
    term: str
    meaning: str
    rule: str
    examples: list[Example]


class Card(BaseModel):
    short: str
    details: str
    intro: str
    points: list[Point]
    note: str


def start_cards() -> dict[str, tuple[str, dict]]:
    found = {}
    for chapter, path in CARDS:
        for key, card in json.loads(path.read_text(encoding="utf-8")).items():
            if key.startswith("declinaison:"):
                found[key] = (chapter, card)
    found.update({f"declinaison:{base}": ("1-4 (nouvelle)", card) for base, card in NEW_CARDS.items()})
    return found


def releve() -> dict[str, list[tuple[dict, dict]]]:
    """{base: [(relevé, phrase)]} : formes contrôlées des chapitres 1 à 4."""
    by_base = defaultdict(list)
    for path in RELEVES:
        for p in json.loads(path.read_text(encoding="utf-8")).values():
            for f in p["formes"]:
                if f["controle"] == "ok" or f["base"] in NEW_CARDS:
                    by_base[f["base"]].append((f, p))
    return by_base


def table_rows(card: dict) -> list[list[str]]:
    return next(t["rows"] for t in card["course"]["tables"] if t["title"] == "La déclinaison")


def samples(found: list[tuple[dict, dict]], emploi: str) -> list[tuple[str, str, str]]:
    chosen, forms = [], Counter()
    for f, p in sorted((x for x in found if x[0]["emploi"] == emploi), key=lambda x: len(x[1]["he"])):
        if forms[f["forme"]] < 2 and all(p["he"] != c[1] for c in chosen):
            chosen.append((f["forme"], p["he"], p["fr"]))
            forms[f["forme"]] += 1
        if len(chosen) == SAMPLE:
            break
    return chosen


def elements(base: str, card: dict, found) -> list[str]:
    emplois = {e.split(":")[0] for e in card.get("elements") or []} | {f["emploi"] for f, _ in found}
    return [f"{e}:{base}" for e in ("preposition", "pronom_objet") if e in emplois]


def message(base: str, card: dict, found, covered: list[str]) -> str:
    shown = {k: card.get(k) for k in ("short", "details")} | {"course": {k: card["course"].get(k) for k in
                                                                         ("intro", "points", "note")}}
    rows = " ; ".join(f"{label} {form}" for label, form in table_rows(card))
    parts = [f"Préposition : {base}", f"Emplois à couvrir : {', '.join(e.split(':')[0] for e in covered)}",
             f"La fiche actuelle :\n{json.dumps(shown, ensure_ascii=False, indent=1)}", f"La table : {rows}"]
    for e in ("preposition", "pronom_objet"):
        lines = samples(found, e)
        if lines:
            parts.append(f"Phrases du cours, emploi {e} ({sum(f['emploi'] == e for f, _ in found)} formes "
                         "relevées) :\n" + "\n".join(f"- [{form}] {he} ({fr})" for form, he, fr in lines))
    verbs = Counter(f["infinitif_pronom"].split()[0] for f, _ in found
                    if f["emploi"] == "pronom_objet" and f["infinitif_pronom"].strip())
    if verbs:
        parts.append("Verbes les plus souvent complétés : " + ", ".join(f"{v} ({n})" for v, n in verbs.most_common(8)))
    return "\n\n".join(parts)


def check(card: dict, covered: list[str]):
    forms = {normal(form.split()[-1]) for _, form in table_rows(card)}  # על ידי : le mot décliné
    terms = [p["term"] for p in card["course"]["points"]]

    def found(text: str) -> set[str]:
        """Les formes de la table présentes dans le texte, mot à mot (lettres collées et écriture défective
        comprises : אותו = אתו)."""
        words = [normal(w) for w in words_of(text)]
        return {f for f in forms if any(w == f or any(w == normal(x + f) or w == x + f for x in PREFIXES)
                                        for w in words)}

    def has_form(text: str) -> bool:
        return bool(found(text))

    def run(answer: Card) -> list[str]:
        new_terms = [p.term for p in answer.points]
        issues = [f"le point « {t} » de la fiche actuelle manque" for t in terms if t not in new_terms]
        issues += [f"aucun point pour l'emploi {e.split(':')[0]}" for e in covered
                   if e.split(":")[0] not in {p.categorie for p in answer.points}]
        issues += [f"catégorie {p.categorie} hors des emplois à couvrir (« {p.term} »)" for p in answer.points
                   if p.categorie != "declinaison" and f"{p.categorie}:{card['base']}" not in covered]
        issues += [f"l'exemple « {x.he} » n'a pas de forme de la table" for p in answer.points for x in p.examples
                   if p.categorie != "declinaison" and not has_form(x.he)]
        issues += [f"la règle de « {p.term} » recopie l'exemple « {x.he} » : la règle explique, les exemples sont "
                   "dans examples" for p in answer.points for x in p.examples
                   if x.he.strip(" .!?").split(".")[0].strip() in p.rule]
        issues += [f"le point « {p.term} » n'a aucun exemple dans examples" for p in answer.points
                   if p.categorie != "declinaison" and not p.examples]
        issues += [f"la règle de « {p.term} » contient un exemple : mets-le dans examples" for p in answer.points
                   if re.search(r"exemples?\s*:", p.rule.lower())]
        if len(found(answer.details)) < 3:
            issues.append("l'introduction (details) doit citer au moins trois formes de la table")
        return issues
    return run


async def parse(client, limit, usage, text: str) -> Card:
    async with limit:
        response = await client.responses.parse(
            model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
            input=[{"role": "system", "content": PROMPT}, {"role": "user", "content": text}], text_format=Card)
    usage[0] += response.usage.input_tokens
    usage[1] += response.usage.output_tokens
    return response.output_parsed


async def phonetics(client, limit, usage, texts: list[str]) -> dict[int, tuple[str, str]]:
    accepted = await build_card_phonetics.ask(client, limit, usage, texts) if texts else {}
    missing = [i for i in range(len(texts)) if i not in accepted]
    if missing:
        retry = await build_card_phonetics.ask(client, limit, usage, [texts[i] for i in missing])
        accepted.update({missing[j]: v for j, v in retry.items()})
    return accepted


async def build(client, limit, usage, key, chapter, card, found, results, refused) -> None:
    base = card["base"]
    covered = elements(base, card, found)
    text, run, note = message(base, card, found, covered), check(card, covered), ""
    for attempt in range(2):
        answer = await parse(client, limit, usage, text + note)
        issues = run(answer)
        if not issues:
            break
        note = "\n\nTa réponse précédente a été refusée : " + " ; ".join(issues) + ". Donne de nouveau la fiche."
    if issues:
        refused.append(f"{key} : {' ; '.join(issues)}")
        return
    old_terms = {p["term"] for p in card["course"]["points"]}
    points = sorted((p.model_dump() for p in answer.points), key=lambda p: list(CATEGORIES).index(p["categorie"]))
    for p in points:
        if p["categorie"] != "declinaison":
            p["element"] = f"{p['categorie']}:{base}"
        if p["term"] not in old_terms:
            p["ajout"] = "harmonisation"
    rows = table_rows(card)
    table_texts = [f"{PRONOUNS[label]} {NIQQUD_FREE(form)}" for label, form in rows]
    slots = [s for p in points for s in ([p] if not LATIN.search(p["term"]) else []) + p["examples"]]
    slot_texts = [s.get("term") or s["he"] for s in slots]
    got_table, got_slots = await asyncio.gather(phonetics(client, limit, usage, table_texts),
                                                phonetics(client, limit, usage, slot_texts))
    table = []
    for i, (label, form) in enumerate(rows):
        pointed, phonetic = (" ".join(v.split()[1:]) for v in got_table[i]) if i in got_table else ("", "")
        if i not in got_table:
            refused.append(f"{key} table : {form}")
        table.append([label, NIQQUD_FREE(form), pointed, phonetic])
    for i, s in enumerate(slots):
        if i in got_slots:
            s["pointed"], s["phonetic"] = got_slots[i]
        else:
            refused.append(f"{key} : {slot_texts[i]}")
    results[key] = {
        "type": "declinaison", "base": base, "forme": card.get("forme") or ("2" if NIQQUD_FREE(rows[3][1]).endswith(
            "יו") else "1"), "elements": covered, "short": answer.short, "details": answer.details,
        "course": {"intro": answer.intro, "categories": CATEGORIES, "points": points,
                   "tables": [{"title": "La déclinaison", "columns": ["", "forme", "nikkoud", "prononciation"],
                               "rows": table}], "note": answer.note},
        "harmonisation": {"statut": "harmonisée", "depart": f"chapitre {chapter}", "avant": card}}


def NIQQUD_FREE(text: str) -> str:  # noqa: N802
    return build_card_phonetics.NIQQUD.sub("", text)


async def main(args: list[str]) -> None:
    cards, found = start_cards(), releve()
    keys = list(cards)
    if "--only" in args:
        keys = [k for k in keys if k.removeprefix("declinaison:") in args[args.index("--only") + 1].split(",")]
    print(f"{len(keys)} fiches : " + ", ".join(f"{k.split(':')[1]} (ch. {cards[k][0]}, {len(found[k.split(':')[1]])} "
                                               "formes relevées)" for k in keys), flush=True)
    if "--dry" in args:
        chapter, card = cards[keys[0]]
        print(f"\n===== prompt =====\n{PROMPT}\n\n----- message ({keys[0]}) -----\n"
              f"{message(card['base'], card, found[card['base']], elements(card['base'], card, found[card['base']]))}")
        return
    client, limit, usage, results, refused = AsyncOpenAI(api_key=OPENAI_API_KEY), asyncio.Semaphore(PARALLEL), \
        [0, 0], {}, []
    await asyncio.gather(*(build(client, limit, usage, k, cards[k][0], cards[k][1], found[cards[k][1]["base"]],
                                 results, refused) for k in keys))
    out = json.loads(OUTPUT.read_text(encoding="utf-8")) if OUTPUT.exists() else {}
    out.update(results)
    OUTPUT.write_text(json.dumps({k: out[k] for k in cards if k in out}, ensure_ascii=False, indent=1),
                      encoding="utf-8")
    print(f"{len(results)} fiches écrites ; refus : {refused or 'aucun'} → {OUTPUT.name}")
    print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(sys.argv[1:]))
