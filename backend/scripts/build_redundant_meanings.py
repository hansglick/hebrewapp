"""Traductions redondantes dans les fiches (cf. demande explicite du user, 2026-11-23) : la traduction d'un point,
entre parenthèses après le terme, est retirée seulement là où l'explication du point contient déjà cette traduction.
Sol juge chaque point (un appel par fiche) ; la décision du user sur la fiche 1.01 (עסוק, תפוס, פנוי : redondantes)
sert d'exemple.

Écrit data/redundant_meanings.json : {fiche: {terme: {"traduction", "redondante", "raison"}}}, que
scripts.build_ch0_4_assembly applique (traduction vidée si redondante). Avec --dry : le prompt et un message.
Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.build_redundant_meanings [--dry]
"""

import asyncio
import json
import sys

from openai import AsyncOpenAI
from pydantic import BaseModel

from app.config import DATA_DIR, OPENAI_API_KEY
from app.revision_agent.config import EVALUATOR

FICHES = DATA_DIR / "fiches_ch0_4.json"
OUTPUT = DATA_DIR / "redundant_meanings.json"
PARALLEL = 8
PRICE_IN, PRICE_OUT = 2 / 1e6, 10 / 1e6  # $ par jeton (gpt-6.1-sol)

PROMPT = """Tu relis une fiche de grammaire hébraïque pour des francophones débutants. Chaque point de la fiche a un \
terme hébreu, sa traduction (affichée entre parenthèses après le terme) et une explication. On veut retirer la \
traduction seulement quand elle est redondante, c'est-à-dire quand l'explication contient déjà cette traduction : le \
même sens y est donné, mot pour mot ou par un équivalent clair. Elle n'est pas redondante si l'explication ne donne \
pas ce sens, le donne seulement de façon vague, ou parle d'autre chose (l'usage, la forme, une règle).

Exemple jugé par l'auteur du cours : terme עסוק, traduction « occupé à faire quelque chose », explication « עסוק \
s'utilise pour une personne activement occupée par une tâche ou un travail. » → redondante (l'explication dit déjà \
« occupée par une tâche »). Terme משהו, traduction « quelque chose », explication « Désigne une chose \
indéterminée. » → non redondante (l'explication ne dit pas « quelque chose »).

Pour chaque point, recopie le terme exactement, dis si la traduction est redondante et donne la raison en une \
courte phrase."""


class Verdict(BaseModel):
    terme: str
    redondante: bool
    raison: str


class Answer(BaseModel):
    points: list[Verdict]


def points_of(card: dict) -> list[dict]:
    return [p for p in (card.get("course") or {}).get("points", []) if p.get("meaning")]


def message(key: str, card: dict) -> str:
    lines = [f"- terme : {p['term']}\n  traduction : {p['meaning']}\n  explication : {p.get('rule') or '(aucune)'}"
             for p in points_of(card)]
    return f"Fiche : {card.get('short', key)}\n\nPoints :\n" + "\n".join(lines)


async def judge(client, limit, usage, key, card, results, refused) -> None:
    terms = [p["term"] for p in points_of(card)]
    note = ""
    for _ in range(2):
        async with limit:
            response = await client.responses.parse(
                model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
                input=[{"role": "system", "content": PROMPT}, {"role": "user", "content": message(key, card) + note}],
                text_format=Answer)
        usage[0] += response.usage.input_tokens
        usage[1] += response.usage.output_tokens
        answer = response.output_parsed
        got = [v.terme for v in answer.points]
        issues = [f"{t} manque" for t in terms if t not in got] + [f"{t} inconnu" for t in got if t not in terms]
        if not issues:
            meaning = {p["term"]: p["meaning"] for p in points_of(card)}
            results[key] = {v.terme: {"traduction": meaning[v.terme], "redondante": v.redondante,
                                      "raison": v.raison} for v in answer.points}
            return
        note = "\n\nTa réponse précédente a été refusée : " + " ; ".join(issues) + ". Donne de nouveau la réponse."
    refused.append(f"{key} : {' ; '.join(issues)}")


async def main(args: list[str]) -> None:
    fiches = json.loads(FICHES.read_text(encoding="utf-8"))
    cards = {k: v for k, v in fiches.items() if points_of(v) and k != "concept:1.01"}
    print(f"{len(cards)} fiches, {sum(len(points_of(v)) for v in cards.values())} points (1.01 déjà décidée)")
    if "--dry" in args:
        key = next(iter(cards))
        print(f"\n===== prompt =====\n{PROMPT}\n\n----- message ({key}) -----\n{message(key, cards[key])}")
        return
    client, limit, usage, results, refused = AsyncOpenAI(api_key=OPENAI_API_KEY), asyncio.Semaphore(PARALLEL), \
        [0, 0], {}, []
    await asyncio.gather(*(judge(client, limit, usage, k, v, results, refused) for k, v in cards.items()))
    OUTPUT.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    flagged = sum(v["redondante"] for r in results.values() for v in r.values())
    print(f"{len(results)} fiches jugées, {flagged} traductions redondantes, refus : {refused or 'aucun'}")
    print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(sys.argv[1:]))
