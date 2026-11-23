"""Prépare la prononciation attendue des phrases du cours que la complétion peut tirer (cf. demande explicite du user) :
même convention et même modèle que scripts/build_reading_phonetics.py (Sol, raisonnement medium, un appel par leçon,
autant de mots latins que de mots hébreux). Le juge de la prononciation y prendra la prononciation du début affiché
(cf. phonetics.prefix_phonetic : les N premiers mots de la phrase).

Écrit dans data/revision_course_phonetics.json : {leçon: {phrase: {"phonetic", "pointed"}}}. Fichier nouveau : il ne
touche à aucune donnée existante, d'où le droit de traiter aussi les leçons 0.01 → 0.20.

Usage (depuis backend/) :
  .venv/Scripts/python.exe -m scripts.build_course_phonetics 0.01-0.30 --essai   compte phrases et appels, sans API
  .venv/Scripts/python.exe -m scripts.build_course_phonetics 0.21                une leçon (échantillon)
Les phrases déjà préparées sont sautées ; les autres leçons du fichier sont gardées.
"""

import asyncio
import json
import sys

from openai import AsyncOpenAI

from app.config import OPENAI_API_KEY
from app.revision_agent.completion import HEBREW_LETTER
from app.revision_agent.phonetics import COURSE_PHONETICS
from app.revision_agent.utterances import utterances
from scripts.build_reading_phonetics import lesson_phonetics
from scripts.revision_scope import order, position

PARALLEL = 5  # appels Sol simultanés


def lessons_of(args: list[str]) -> list[str]:
    """Les leçons demandées (« 0.01-0.30 » ou des codes), figées comprises (cf. docstring)."""
    codes: list[str] = []
    for arg in args:
        first, _, last = arg.partition("-")
        codes += order()[position(first):position(last or first) + 1]
    if not codes:
        raise SystemExit("Leçons à donner (ex. « 0.01-0.30 » ou « 0.21 »)")
    return sorted(set(codes), key=position)


def completion_sentences(codes: list[str]) -> dict[str, list[str]]:
    """{leçon: phrases} : les phrases ayant au moins un concept avec contrainte et début à afficher (cf.
    completion.items_for, sans le filtre de niveau : toute leçon peut un jour les tirer)."""
    sentences: dict[str, list[str]] = {}
    for code, u in utterances():
        if code in codes and any(c.get("constraint") and HEBREW_LETTER.search(c.get("truncated_one") or "")
                                 for c in u["concepts"]):
            if u["text"] not in sentences.setdefault(code, []):
                sentences[code].append(u["text"])
    return sentences


async def main(args: list[str]) -> None:
    trial = "--essai" in args
    codes = lessons_of([a for a in args if a != "--essai"])
    data = json.loads(COURSE_PHONETICS.read_text(encoding="utf-8")) if COURSE_PHONETICS.exists() else {}
    todo = {code: [s for s in phrases if s not in data.get(code, {})]
            for code, phrases in completion_sentences(codes).items()}
    todo = {code: phrases for code, phrases in todo.items() if phrases}
    print(f"{sum(map(len, todo.values()))} phrases à préparer, {len(todo)} appels Sol "
          f"({', '.join(f'{c}: {len(p)}' for c, p in todo.items())})")
    if trial or not todo:
        return
    client = AsyncOpenAI(api_key=OPENAI_API_KEY)
    limit = asyncio.Semaphore(PARALLEL)

    async def one(code: str, phrases: list[str]) -> list[dict] | None:
        async with limit:
            return await lesson_phonetics(client, code, phrases)

    results = await asyncio.gather(*(one(code, phrases) for code, phrases in todo.items()))
    for (code, phrases), result in zip(todo.items(), results):
        if result:
            data.setdefault(code, {}).update(zip(phrases, result))
    data = {code: data[code] for code in sorted(data, key=position)}
    COURSE_PHONETICS.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"écrit : {COURSE_PHONETICS}")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:]))
