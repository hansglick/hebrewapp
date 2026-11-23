"""Le relevé des concepts dans les phrases simples des chapitres 1 à 4, avec leurs rôles (cf. demande explicite du
user, 2026-11-22). Sans fenêtre : les concepts du chapitre 0 et ceux des chapitres 1 à 4 sont cherchés dans toutes les
phrases, mais un concept n'est jamais cherché avant sa leçon.

Sol (un appel par lot de BATCH phrases d'une même leçon) reçoit le catalogue des concepts déjà vus à cette leçon (titre
de la fiche, un exemple, rôles : scripts.element_positions.ROLES pour le chapitre 0, scripts.concept_roles_ch1_4 pour
les chapitres 1 à 4) et les phrases aux mots numérotés (scripts.element_positions.tokens) ; il rend, pour chaque phrase,
les concepts employés et, pour chacun, les mots de chaque rôle par leur numéro (avec « lettres » quand le rôle n'est
qu'une partie du mot : une préposition collée…).

Le code vérifie : concept du catalogue de la leçon, rôles connus, premier rôle non vide, numéros de mots valides,
« lettres » au début ou à la fin du mot ; une phrase en défaut est redemandée une fois avec les raisons, puis ses
concepts fautifs sont écartés (« refus »).

Écrit data/ch1_4_concepts.json : {"phrases": {identifiant: {"lesson", "he", "tokens", "concepts": [{"element",
"roles": {rôle: [référence]}}]}}, "refus": {identifiant: [raison]}} (les leçons traitées remplacent les leurs) ;
une référence est un numéro de mot ou [numéro, début, fin], comme au chapitre 0 (data/sentence_data.json). Aucun autre
fichier n'est modifié.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.build_ch1_4_concepts
                          [--dry] [--trial N | tout | 1.01,2.05]
"""

import asyncio
import json
import re
import sys
from collections import defaultdict

from openai import AsyncOpenAI
from pydantic import BaseModel

from app.config import DATA_DIR, OPENAI_API_KEY
from app.revision_agent.config import EVALUATOR
from scripts.build_ch1_declensions import PARALLEL, PRICE_IN, PRICE_OUT
from scripts.concept_roles_ch1_4 import ROLES
from scripts.element_positions import tokens
from scripts.revision_scope import base_lesson, position

SENTENCES = DATA_DIR / "ch1_4_sentences.json"
ELEMENTS = DATA_DIR / "elements.json"
CARDS = [DATA_DIR / "element_cards.json", DATA_DIR / "element_cards_ch1.json", DATA_DIR / "element_cards_ch2_4.json"]
OUTPUT = DATA_DIR / "ch1_4_concepts.json"
BATCH = 20
HEBREW = re.compile(r"[א-ת]")
HEBREW_WORDS = re.compile(r"[א-ת][א-ת ]*[א-ת]")
# Les formes cherchées quand la fiche en donne trop (cf. demande explicite du user, 2026-11-22 : pour les connecteurs,
# seulement les moins fréquents ; גם, אבל, כי, לפני, אחרי, אחר כך ne sont pas relevés).
FORMS = {"2.44": ["קודם כול", "למרות", "בגלל", "בנוסף לכך", "בקיצור", "לסיכום"]}
NOTES = {"2.44": "seulement ces connecteurs ; pas גם, אבל, כי, לפני, אחרי, אחר כך"}

PROMPT = """Tu es professeur d'hébreu moderne et linguiste. On te donne le catalogue des concepts de grammaire déjà \
étudiés dans un cours pour francophones (identifiant, titre de la fiche, un exemple, rôles), puis des phrases du cours \
dont les mots sont numérotés.

Pour chaque phrase, relève les concepts du catalogue qu'elle emploie vraiment, tels que la fiche les décrit : la \
construction ou le mot du concept, avec son sens (כבר « déjà » n'est pas « depuis » ; un ש relatif sans pronom de \
rappel n'est pas une relative avec rappel ; ב devant un simple moment, בערב, בשבוע שעבר, n'est pas « pendant » : \
seulement devant un événement qui dure, בחופשה, במסיבה). Les « formes » d'un concept sont celles de sa fiche. Ne \
relève rien d'autre (ni conjugaison, ni vocabulaire hors concept), ni un nom propre (תל אביב, אייל כהן n'est pas un \
état construit), ni une expression figée qui n'emploie pas le concept (בדרך כלל, על שם). Un concept employé deux fois \
dans la phrase donne deux relevés.

Pour chaque concept relevé, donne les mots de la phrase qui jouent chacun de ses rôles, par leur numéro :
- le premier rôle (le marqueur du concept) est toujours rempli ; un autre rôle reste vide s'il n'est pas dans la \
phrase ;
- un rôle de plusieurs mots donne plusieurs numéros ;
- quand le rôle n'est qu'une partie d'un mot, donne le numéro du mot et dans « lettres » les lettres exactes de cette \
partie ; sinon « lettres » est vide. Sépare toujours une préposition ou une conjonction collée (ו, ש, ב, ל, מ, כ) du \
reste du mot : si elle ne fait pas partie du rôle, le rôle ne prend que le reste du mot (dans לקבלה, le lieu est \
« קבלה » ; dans ושאסיים, le verbe est « אסיים » ; dans מבית הספר, le premier nom est « בית ») ; si elle est elle-même \
un rôle (le ל de direction, le ש d'une relative, le ה de direction), elle va dans ce rôle avec ses seules lettres, et \
le reste du mot dans le rôle qui lui revient. L'article ה reste avec son nom ; une préposition déclinée (לי, בו, \
עליו) reste un mot entier.

Réponds pour chaque phrase, avec une liste vide si elle n'emploie aucun concept du catalogue."""


class Ref(BaseModel):
    numero: int
    lettres: str


class Role(BaseModel):
    role: str
    mots: list[Ref]


class Found(BaseModel):
    concept: str
    roles: list[Role]


class Sentence(BaseModel):
    numero: int
    concepts: list[Found]


class Answer(BaseModel):
    phrases: list[Sentence]


def catalog() -> dict[str, dict]:
    """{code: {"titre", "exemple", "roles": [(id, libellé)]}} : le chapitre 0 (data/elements.json), puis 1 à 4."""
    cards = {}
    for path in CARDS:
        cards.update(json.loads(path.read_text(encoding="utf-8")))
    result = {}
    for e in json.loads(ELEMENTS.read_text(encoding="utf-8")).values():
        if e["type"] == "concept":
            result[e["concept"]] = {"roles": [(r["id"], r["libelle"]) for r in e["roles"]], "libelle": e["libelle"]}
    for code, roles in ROLES.items():
        result[code] = {"roles": roles, "libelle": ""}
    for code, c in result.items():
        card = cards.get(f"concept:{code}", {})
        c["titre"] = card.get("short") or c["libelle"]
        points = card.get("course", {}).get("points", [])
        c["formes"] = FORMS.get(code) or [p["term"] for p in points if HEBREW.search(p["term"])] or [
            h for p in points for h in HEBREW_WORDS.findall(p["rule"])][:12]
        c["note"] = NOTES.get(code, "")
        c["exemple"] = next((e["he"] for p in card.get("course", {}).get("points", []) for e in p.get("examples", [])),
                            "")
    return dict(sorted(result.items(), key=lambda kv: (position(base_lesson(kv[0])), kv[0])))


def known(concepts: dict, lesson: str) -> dict:
    return {code: c for code, c in concepts.items() if position(base_lesson(code)) <= position(lesson)}


def catalog_text(concepts: dict) -> str:
    lines = []
    for code, c in concepts.items():
        roles = " ; ".join(f"{i} = {label}" for i, label in c["roles"])
        example = f" — ex. : {c['exemple']}" if c["exemple"] else ""
        forms = f"\n   formes : {', '.join(c['formes'])}" if c.get("formes") else ""
        forms += f" ({c['note']})" if c.get("note") else ""
        lines.append(f"{code} : {c['titre']}{example}{forms}\n   rôles : {roles}")
    return "\n".join(lines)


def message(concepts: dict, items: list[tuple[str, dict]], problems: dict | None = None) -> str:
    text = "Catalogue :\n" + catalog_text(concepts) + "\n\nPhrases :\n"
    for n, (_, s) in enumerate(items, 1):
        numbered = " ".join(f"{i}:{w}" for i, w in enumerate(tokens(s["he"])))
        text += f"{n}. {s['he']}\n   {numbered}\n   ({s['fr']})\n"
    if problems:
        text += "\nTa réponse précédente avait ces erreurs, corrige-les :\n" + "\n".join(
            f"phrase {n} : {p}" for n, ps in problems.items() for p in ps)
    return text


def check(found: Found, words: list[str], concepts: dict) -> tuple[dict | None, str]:
    """({rôle: [référence]}, "") ou (None, raison)."""
    if found.concept not in concepts:
        return None, f"concept {found.concept} absent du catalogue de la leçon"
    ids = [i for i, _ in concepts[found.concept]["roles"]]
    roles = {}
    for r in found.roles:
        if r.role not in ids:
            return None, f"{found.concept} : rôle inconnu « {r.role} » (rôles : {', '.join(ids)})"
        for ref in r.mots:
            if not 0 <= ref.numero < len(words):
                return None, f"{found.concept} : numéro de mot {ref.numero} hors de la phrase"
            word, letters = words[ref.numero], ref.lettres.strip()
            if not letters or letters == word:
                roles.setdefault(r.role, []).append(ref.numero)
            elif word.startswith(letters):
                roles.setdefault(r.role, []).append([ref.numero, 0, len(letters)])
            elif word.endswith(letters):
                roles.setdefault(r.role, []).append([ref.numero, len(word) - len(letters), len(word)])
            else:
                return None, f"{found.concept} : « {letters} » n'est ni le début ni la fin de « {word} »"
    if not roles.get(ids[0]):
        return None, f"{found.concept} : le premier rôle « {ids[0]} » est vide"
    return {i: roles[i] for i in ids if i in roles}, ""


async def ask(client, limit, usage, concepts, items, problems=None) -> Answer:
    async with limit:
        response = await client.responses.parse(
            model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
            input=[{"role": "system", "content": PROMPT},
                   {"role": "user", "content": message(concepts, items, problems)}],
            text_format=Answer)
    usage[0] += response.usage.input_tokens
    usage[1] += response.usage.output_tokens
    return response.output_parsed


def read(answer: Answer, items, concepts) -> tuple[dict, dict]:
    """({identifiant: [relevés valides]}, {numéro de phrase: [raisons]})."""
    by_number = {s.numero: s for s in answer.phrases}
    result, problems = {}, {}
    for n, (sid, s) in enumerate(items, 1):
        words = tokens(s["he"])
        result[sid] = []
        if n not in by_number:
            problems[n] = ["phrase sans réponse"]
            continue
        for found in by_number[n].concepts:
            roles, why = check(found, words, concepts)
            if roles is None:
                problems.setdefault(n, []).append(why)
            else:
                result[sid].append({"element": f"concept:{found.concept}", "roles": roles})
    return result, problems


async def lesson_batch(client, limit, usage, concepts, items) -> tuple[dict, dict]:
    answer = await ask(client, limit, usage, concepts, items)
    result, problems = read(answer, items, concepts)
    refus = {}
    if problems:
        retry = [items[n - 1] for n in sorted(problems)]
        again, still = read(await ask(client, limit, usage, concepts, retry, {
            k + 1: problems[n] for k, n in enumerate(sorted(problems))}), retry, concepts)
        result.update(again)
        refus = {retry[k - 1][0]: why for k, why in still.items()}
    return result, refus


async def main(args: list[str]) -> None:
    sentences = json.loads(SENTENCES.read_text(encoding="utf-8"))["phrases"]
    concepts = catalog()
    by_lesson = defaultdict(list)
    for sid, s in sentences.items():
        by_lesson[s["lesson"]].append((sid, s))
    lessons = sorted(by_lesson, key=position)
    if "--trial" in args:
        n = int(args[args.index("--trial") + 1])
        lessons = lessons[::max(1, len(lessons) // n)][:n]
    elif args and "," in args[-1] or args and args[-1][:1].isdigit() and "." in args[-1]:
        lessons = [code for code in args[-1].split(",") if code in by_lesson]
    elif "tout" not in args and "--dry" not in args:
        sys.exit("préciser --dry, --trial N, tout ou une liste de leçons")
    jobs = [(known(concepts, code), items[i:i + BATCH]) for code in lessons
            for items in [by_lesson[code]] for i in range(0, len(items), BATCH)]
    print(f"{len(lessons)} leçons, {sum(len(by_lesson[c]) for c in lessons)} phrases, {len(jobs)} appels ; "
          f"catalogue : {len(concepts)} concepts", flush=True)
    if "--dry" in args:
        last = max(jobs, key=lambda j: len(j[0]))
        print(f"\n===== prompt =====\n{PROMPT}\n\n----- message (le plus long) -----\n{message(*last)}")
        return
    client, limit, usage = AsyncOpenAI(api_key=OPENAI_API_KEY), asyncio.Semaphore(PARALLEL), [0, 0]
    results = await asyncio.gather(*(lesson_batch(client, limit, usage, c, items) for c, items in jobs))
    old = json.loads(OUTPUT.read_text(encoding="utf-8")) if OUTPUT.exists() else {"phrases": {}, "refus": {}}
    phrases = {sid: p for sid, p in old["phrases"].items() if p["lesson"] not in lessons}
    refus = {sid: r for sid, r in old["refus"].items() if sentences[sid]["lesson"] not in lessons}
    for result, rejected in results:
        for sid, found in result.items():
            s = sentences[sid]
            phrases[sid] = {"lesson": s["lesson"], "he": s["he"], "tokens": tokens(s["he"]), "concepts": found}
        refus.update(rejected)
    phrases = {sid: phrases[sid] for sid in sentences if sid in phrases}
    OUTPUT.write_text(json.dumps({"phrases": phrases, "refus": refus}, ensure_ascii=False, indent=1),
                      encoding="utf-8")
    done = [sid for sid in phrases if phrases[sid]["lesson"] in lessons]
    total = sum(len(phrases[sid]["concepts"]) for sid in done)
    print(f"{len(done)} phrases, {total} concepts relevés, {sum(bool(phrases[s]['concepts']) for s in done)} phrases "
          f"avec au moins un concept ; refus : {sum(len(r) for r in refus.values())} → {OUTPUT.name}")
    print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(sys.argv[1:]))
