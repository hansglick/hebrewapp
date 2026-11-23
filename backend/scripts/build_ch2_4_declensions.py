"""Relevé des formes déclinées des phrases des chapitres 2 à 4 (demande du user, 2026-11-21), sur le modèle du
chapitre 1 (scripts.build_ch1_declensions : même prompt, mêmes contrôles), avec un troisième emploi validé par le
user : le nombre décliné (שנינו, שלושתכם, concept 2.11), qui aura sa fiche. Les noms déclinés (בעצמי, לדעתי, באשמתי,
רובנו…) ne sont pas relevés ici (décision du user : ils relèvent des concepts), sauf בזכות, qui aura une fiche de
déclinaison.

Le code contrôle comme au chapitre 1 ; une base sans table dans les fiches est gardée, notée « hors_cours » : c'est le
bilan de ces bases qui dira quelles fiches créer. Un nombre décliné est noté « nombre » (pas encore de table).

Écrit dans data/ch2_4_declensions.json (même forme que ch1_declensions.json) ; les leçons données remplacent les
leurs. Avec --dry : le prompt et un message ; avec --ids a,b : seulement ces phrases.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.build_ch2_4_declensions [2.11,2.29 | tout] [--dry]
                          [--ids …]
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
from scripts.build_ch1_declensions import BATCH, PARALLEL, PHRASES, PRICE_IN, PRICE_OUT, PROMPT as PROMPT_CH1, QUOTES, \
    clean, group_in, message, phrases, problem as problem_ch1, tables

OUTPUT = DATA_DIR / "ch2_4_declensions.json"
CHAPTERS = ("2.", "3.", "4.")

PROMPT = PROMPT_CH1.replace("""- emploi : pronom_objet""", """- emploi : nombre_decline pour un nombre suivi d'un \
suffixe de personne (שנינו « nous deux », שתיהן, שלושתכם « vous trois », ארבעתם) ; pronom_objet""").replace(
    """- mot_associe (emploi preposition) :""", """- base d'un nombre décliné : le nombre (שניים, שתיים, שלושה, \
ארבעה…) ;
- mot_associe (emploi preposition ou nombre_decline) : pour un nombre décliné, le verbe ou le nom dont il est le \
sujet ou qu'il précise ;""") + """

Ne relève pas les noms suivis d'un suffixe (בעצמי, לדעתי, באשמתי, רובנו, כולנו, ביחד…), sauf בזכות (בזכותי, \
בזכותך…), relevé avec base בזכות et emploi preposition."""


class Form(BaseModel):
    forme: str
    base: str
    emploi: Literal["preposition", "pronom_objet", "nombre_decline"]
    pronom: Literal["je", "tu", "il", "elle", "nous", "vous", "ils", "elles"]
    genre: Literal["masculin", "féminin", "non marqué"]
    nombre: Literal["singulier", "pluriel"]
    mot_associe: str
    verbe: str
    infinitif_pronom: str
    traduction: str


class Sentence(BaseModel):
    numero: int
    formes: list[Form]


class Answer(BaseModel):
    phrases: list[Sentence]


def problem(f: Form, text: str, known: dict) -> str:
    text = re.sub(f"[{QUOTES}]", "", text)  # ש"יחטפו : les guillemets collés dans un mot
    if f.emploi == "nombre_decline":
        if problem_ch1(f.model_copy(update={"base": "", "mot_associe": ""}), text, {}):
            return f"{f.forme} n'est pas dans la phrase"
        return f"mot associé {f.mot_associe} absent de la phrase" if f.mot_associe and not group_in(
            f.mot_associe, text) else ""
    return problem_ch1(f, text, known)


def status(f: Form, known: dict) -> str:
    return "nombre" if f.emploi == "nombre_decline" else "ok" if f.base in known else "hors_cours"


async def ask(client, limit, usage, items, note=""):
    async with limit:
        response = await client.responses.parse(
            model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
            input=[{"role": "system", "content": PROMPT}, {"role": "user", "content": message(items, note)}],
            text_format=Answer)
    usage[0] += response.usage.input_tokens
    usage[1] += response.usage.output_tokens
    return response.output_parsed


async def batch(client, limit, usage, items, known, results, refused) -> None:
    todo, note = items, ""
    for attempt in range(2):
        answer = await ask(client, limit, usage, todo, note)
        found = {s.numero: [clean(f) for f in s.formes] for s in answer.phrases}
        problems = {}
        for n, (pid, p) in enumerate(todo, 1):
            listed = found.get(n, [])
            faults = [problem(f, p["he"], known) for f in listed]
            if n not in found:
                problems[pid] = "phrase manquante"
            elif any(faults):
                problems[pid] = " ; ".join(x for x in faults if x)
            if pid not in problems or attempt:
                results[pid] = {**p, "formes": [{**f.model_dump(), "controle": status(f, known)}
                                                for f, x in zip(listed, faults) if not x]}
        todo = [(pid, p) for pid, p in todo if pid in problems]
        if not todo:
            return
        note = "\n\nTa réponse précédente a été refusée pour : " + " ; ".join(
            f"phrase {n} ({problems[pid]})" for n, (pid, _) in enumerate(todo, 1)) + \
            ". Recopie les formes et les mots comme dans la phrase, sans les lettres collées."
    refused += [f"{pid} : {problems[pid]}" for pid, _ in todo]


async def main(args: list[str]) -> None:
    data = json.loads(PHRASES.read_text(encoding="utf-8"))
    chapter = sorted((c for c in data if c.startswith(CHAPTERS)), key=lambda c: tuple(int(x) for x in c.split(".")))
    chosen = [a for i, a in enumerate(args) if not a.startswith("--") and not (i and args[i - 1] == "--ids")]
    lessons = chapter if not chosen or chosen[0] == "tout" else chosen[0].split(",")
    items = list(phrases(lessons).items())
    if "--ids" in args:
        only = args[args.index("--ids") + 1].split(",")
        items = [(pid, p) for pid, p in items if pid in only]
    known = tables()
    batches = [items[i:i + BATCH] for i in range(0, len(items), BATCH)]
    print(f"{len(lessons)} leçons, {len(items)} phrases, {len(batches)} appels ; {len(known)} tables", flush=True)
    if "--dry" in args:
        print(f"\n===== prompt =====\n{PROMPT}\n\n----- message -----\n{message(batches[0])}")
        return
    client, limit, usage, results, refused = AsyncOpenAI(api_key=OPENAI_API_KEY), asyncio.Semaphore(PARALLEL), \
        [0, 0], {}, []
    await asyncio.gather(*(batch(client, limit, usage, b, known, results, refused) for b in batches))
    previous = json.loads(OUTPUT.read_text(encoding="utf-8")) if OUTPUT.exists() else {}
    done = {pid for pid, _ in items}
    kept = {k: v for k, v in previous.items() if k not in done and ("--ids" in args or k.split(":")[0] not in lessons)}
    merged = {**kept, **{pid: results[pid] for pid, _ in items if pid in results}}
    OUTPUT.write_text(json.dumps(merged, ensure_ascii=False, indent=1), encoding="utf-8")
    found = [f for pid, _ in items for f in results.get(pid, {}).get("formes", [])]
    counts = {}
    for f in found:
        counts[(f["emploi"], f["controle"])] = counts.get((f["emploi"], f["controle"]), 0) + 1
    print(f"{len(found)} formes relevées : {counts} ; refus : {refused or 'aucun'} → {OUTPUT.name}")
    print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(sys.argv[1:]))
