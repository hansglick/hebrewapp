"""Relevé des verbes conjugués des phrases des chapitres 2 à 4 (leçons 2.01 → 4.09, demande du user, 2026-11-21), sur
le modèle du chapitre 1 (scripts/build_ch1_conjugations.py : mêmes champs, mêmes contrôles), avant d'écrire les fiches
binyan × temps (le relevé d'abord, les fiches ensuite, cf. demande du user).

Ce qui change par rapport au chapitre 1 : les binyanim passifs פועל (pual) et הופעל (houfal), absents de la base
(item_verbe.json n'a que cinq binyanim). Sol les signale par « passif » (pual ou houfal) et donne comme infinitif celui
du binyan actif correspondant (פיעל, הפעיל), pour garder la racine ; au présent, une forme passive n'est relevée que si
elle exprime une action subie, pas un état (מסודר « ordonné » reste un adjectif : fiche concept 1.19, enrichie en
2.35). Le contrôle de ces formes est « passif » (pas de table : à vérifier à la main).

Écrit dans data/ch2_4_conjugations.json, même format que data/ch1_conjugations.json, plus « passif » (vide, pual ou
houfal) ; les leçons données remplacent les leurs. Avec --dry : le prompt et un message ; --ids : seulement ces phrases.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.build_ch2_4_conjugations [2.36,3.05 | tout] [--dry]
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
from scripts.build_ch1_conjugations import (BATCH, IMPERATIVE, MODALS, NIQQUD, PARALLEL, PHRASES, PRICE_IN,
                                            PRICE_OUT, PROMPT, QUOTES, VERBS, WORD, bare, expected, loose, phrases)
from scripts.build_ch1_conjugations import in_sentence as in_words

OUTPUT = DATA_DIR / "ch2_4_conjugations.json"
CHAPTERS = ("2.", "3.", "4.")
CONTROLS = ("ok", "table", "hors_base", "modal", "participe", "passif")

PROMPT_PASSIVE = PROMPT.replace("- sujet :", """- passif : « pual » pour un verbe du binyan פועל (passif du \
פיעל : סודר, יסודר, מבושל), « houfal » pour un verbe du binyan הופעל (passif du הפעיל : הוזמן, יוזמן, \
מוזמן), vide sinon ; pour ces deux binyanim, qui n'ont pas d'infinitif, l'infinitif est celui du binyan actif \
correspondant (לסדר, להזמין) ;
- sujet :""") + """

Au présent, une forme pual ou houfal (מסודר, מבושל, מוזמן) n'est relevée que si elle exprime une action subie par le \
sujet (העבודה מבוצעת על ידי הצוות) ; si elle décrit un état ou une qualité, comme un adjectif (תלמיד מסודר, הבשר \
מבושל), elle n'est pas relevée."""


class Verb(BaseModel):
    forme: str
    infinitif: str
    temps: Literal["present", "passe", "futur", "imperatif"]
    personne: Literal["je", "tu", "il", "elle", "nous", "vous", "ils", "elles"]
    genre: Literal["masculin", "féminin", "non marqué"]
    nombre: Literal["singulier", "pluriel"]
    passif: Literal["", "pual", "houfal"]
    sujet: str


class Sentence(BaseModel):
    numero: int
    verbes: list[Verb]


class Answer(BaseModel):
    phrases: list[Sentence]


def control(v: Verb, verbs: dict, imperative: dict) -> str:
    """Comme au chapitre 1, plus « passif » (pual, houfal : pas de table dans la base, à vérifier à la main)."""
    if bare(v.forme) in MODALS or v.infinitif in ("יכול", "להצטרך"):
        return "modal"
    if v.infinitif.startswith("להיות "):
        return "participe"
    if v.passif:
        return "passif"
    verb = verbs.get(v.infinitif)
    if not verb:
        return "hors_base"
    forms = expected(verb, v, imperative)
    return "ok" if v.forme.strip(QUOTES) in forms or loose(v.forme) in map(loose, forms) else "table"


def in_sentence(form: str, text: str) -> bool:
    """Comme au chapitre 1, mais les guillemets à l'intérieur d'un mot ne comptent pas non plus (ש"יחטפו)."""
    return in_words(re.sub(f"[{QUOTES}]", "", form), re.sub(f"[{QUOTES}]", "", text))


def present(v: Verb, text: str) -> bool:
    return in_sentence(v.forme, text) and (not v.sujet or all(in_sentence(w, text) for w in WORD.findall(v.sujet)))


async def ask(client, limit, usage, items: list[tuple[str, dict]], note: str = "") -> Answer:
    message = "\n".join(f"{n}. {p['he']}" for n, (_, p) in enumerate(items, 1)) + note
    async with limit:
        response = await client.responses.parse(
            model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
            input=[{"role": "system", "content": PROMPT_PASSIVE}, {"role": "user", "content": message}],
            text_format=Answer)
    usage[0] += response.usage.input_tokens
    usage[1] += response.usage.output_tokens
    return response.output_parsed


async def batch(client, limit, usage, items, verbs, imperative, results, refused) -> None:
    todo, note = items, ""
    for attempt in range(2):
        answer = await ask(client, limit, usage, todo, note)
        found = {s.numero: s.verbes for s in answer.phrases}
        problems = {}
        for n, (pid, p) in enumerate(todo, 1):
            listed = [v.model_copy(update={k: NIQQUD.sub("", getattr(v, k)).strip()
                                           for k in ("forme", "infinitif", "sujet")}) for v in found.get(n, [])]
            missing = [v.forme for v in listed if not in_sentence(v.forme, p["he"])]
            missing += [f"sujet {v.sujet}" for v in listed if v.sujet and not all(
                in_sentence(w, p["he"]) for w in WORD.findall(v.sujet))]
            if n not in found:
                problems[pid] = "phrase manquante"
            elif missing:
                problems[pid] = f"formes absentes de la phrase : {', '.join(missing)}"
            if pid not in problems or attempt:
                results[pid] = {**p, "verbes": [{**v.model_dump(), "controle": control(v, verbs, imperative)}
                                               for v in listed if present(v, p["he"])]}
        todo = [(pid, p) for pid, p in todo if pid in problems]
        if not todo:
            return
        note = "\n\nTa réponse précédente a été refusée pour : " + " ; ".join(
            f"phrase {n} ({problems[pid]})" for n, (pid, _) in enumerate(todo, 1)) + \
            ". Les formes doivent être écrites comme dans la phrase, sans les lettres collées."
    refused += [f"{pid} : {problems[pid]}" for pid, _ in todo]


async def main(args: list[str]) -> None:
    data = json.loads(PHRASES.read_text(encoding="utf-8"))
    course = sorted((c for c in data if c.startswith(CHAPTERS)), key=lambda c: tuple(map(int, c.split("."))))
    chosen = [a for a in args if not a.startswith("--")]
    lessons = course if not chosen or chosen[0] == "tout" else chosen[0].split(",")
    items = list(phrases(lessons).items())
    verbs = json.loads(VERBS.read_text(encoding="utf-8"))
    imperative = json.loads(IMPERATIVE.read_text(encoding="utf-8"))
    if "--ids" in args:  # seulement ces phrases, ajoutées aux résultats déjà obtenus
        only = args[args.index("--ids") + 1].split(",")
        items = [(pid, p) for pid, p in items if pid in only]
    batches = [items[i:i + BATCH] for i in range(0, len(items), BATCH)]
    print(f"{len(lessons)} leçons, {len(items)} phrases, {len(batches)} appels", flush=True)
    if "--dry" in args:
        print(f"\n===== prompt =====\n{PROMPT_PASSIVE}\n\n----- message -----\n" +
              "\n".join(f"{n}. {p['he']}" for n, (_, p) in enumerate(batches[0], 1)))
        return
    client, limit, usage, results, refused = AsyncOpenAI(api_key=OPENAI_API_KEY), asyncio.Semaphore(PARALLEL), \
        [0, 0], {}, []
    await asyncio.gather(*(batch(client, limit, usage, b, verbs, imperative, results, refused) for b in batches))
    previous = json.loads(OUTPUT.read_text(encoding="utf-8")) if OUTPUT.exists() else {}
    done = {pid for pid, _ in items}
    kept = {k: v for k, v in previous.items() if k not in done and ("--ids" in args or k.split(":")[0] not in lessons)}
    merged = {**kept, **{pid: results[pid] for pid, _ in items if pid in results}}
    OUTPUT.write_text(json.dumps(merged, ensure_ascii=False, indent=1), encoding="utf-8")
    found = [v for pid, _ in items for v in results.get(pid, {}).get("verbes", [])]
    counts = {c: sum(v["controle"] == c for v in found) for c in CONTROLS}
    print(f"{len(found)} verbes relevés : {counts} ; refus : {refused or 'aucun'} → {OUTPUT.name}")
    print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(sys.argv[1:]))
