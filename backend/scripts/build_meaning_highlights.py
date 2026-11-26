"""Mots de la traduction à mettre en gras dans l'explication (cf. demande explicite du user, 2026-11-23) : là où la
traduction d'un point a été retirée parce que redondante (scripts.build_ch0_4_assembly : fiche 1.01 et
data/redundant_meanings.json, cas limites exclus), Sol relève dans l'explication le ou les passages qui donnent cette
traduction en français. Le code vérifie que chaque passage est recopié exactement de l'explication et ne contient pas
d'hébreu ; une réponse refusée est redemandée une fois.

Écrit data/meaning_highlights.json : {fiche: {terme: [passages]}}, que scripts.build_ch0_4_assembly met dans le point
(« gras »). Avec --dry : le prompt et un message. Usage (depuis backend/) : .venv/Scripts/python.exe -m
scripts.build_meaning_highlights [--dry]
"""

import asyncio
import json
import re
import sys

from openai import AsyncOpenAI
from pydantic import BaseModel

from app.config import DATA_DIR, OPENAI_API_KEY
from app.revision_agent.config import EVALUATOR
from scripts.build_ch0_4_assembly import BORDERLINE, NO_MEANING, REDUNDANT, load
from scripts.build_ch0_4_assembly import CARDS as CARD_FILES

OUTPUT = DATA_DIR / "meaning_highlights.json"
PARALLEL = 8
PRICE_IN, PRICE_OUT = 2 / 1e6, 10 / 1e6  # $ par jeton (gpt-6.1-sol)
HEBREW = re.compile(r"[א-ת]")

PROMPT = """Tu relis une fiche de grammaire hébraïque pour des francophones débutants. Pour chaque point, on te donne \
un terme hébreu, sa traduction française (qui ne sera plus affichée) et l'explication du point, qui redonne ce sens. \
Relève dans l'explication le ou les passages, en français, qui expriment cette traduction, pour les mettre en gras : \
le plus court passage qui porte le sens (« occupée par une tâche », « à l'intérieur », « penser à »), pas une phrase \
entière. Recopie chaque passage exactement comme il est écrit dans l'explication (mêmes lettres, accents, \
apostrophes) ; jamais de mot hébreu dans un passage. Si l'explication donne plusieurs sens de la traduction, relève un \
passage pour chacun.

Pour chaque point, recopie le terme exactement et donne la liste de ses passages."""


class Passages(BaseModel):
    terme: str
    passages: list[str]


class Answer(BaseModel):
    points: list[Passages]


def cards() -> dict:
    """Les fiches d'origine (concepts, déclinaisons, interrogatifs) : {fiche: [points]}."""
    out = {}
    for name in CARD_FILES:
        out |= {k: v["course"]["points"] for k, v in load(DATA_DIR / name).items() if (v.get("course") or {})
                .get("points")}
    out |= {k: v["course"]["points"] for k, v in load(DATA_DIR / "declension_cards.json").items()}
    out["interrogatifs"] = load(DATA_DIR / "interrogative_card.json")["interrogatifs"]["course"]["points"]
    return out


def targets() -> dict[str, list[dict]]:
    """Les points dont la traduction est retirée : {fiche: [point]}."""
    redundant = {(f, t) for f, terms in load(REDUNDANT).items() for t, v in terms.items() if v["redondante"]}
    redundant -= BORDERLINE
    out = {}
    for fiche, points in cards().items():
        chosen = [p for p in points if p.get("meaning") and (fiche in NO_MEANING or (fiche, p["term"]) in redundant)]
        if chosen:
            out[fiche] = chosen
    return out


def message(points: list[dict]) -> str:
    return "Points :\n" + "\n".join(f"- terme : {p['term']}\n  traduction : {p['meaning']}\n  explication : "
                                    f"{p.get('rule', '')}" for p in points)


async def find(client, limit, usage, fiche, points, results, refused) -> None:
    rules = {p["term"]: p.get("rule", "") for p in points}
    note = ""
    for _ in range(2):
        async with limit:
            response = await client.responses.parse(
                model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
                input=[{"role": "system", "content": PROMPT}, {"role": "user", "content": message(points) + note}],
                text_format=Answer)
        usage[0] += response.usage.input_tokens
        usage[1] += response.usage.output_tokens
        answer = response.output_parsed
        got = {a.terme: a.passages for a in answer.points}
        issues = [f"{t} manque" for t in rules if t not in got]
        issues += [f"{t} : « {s} » n'est pas recopié exactement de l'explication" for t, ps in got.items()
                   if t in rules for s in ps if s not in rules[t]]
        issues += [f"{t} : « {s} » contient de l'hébreu" for t, ps in got.items() for s in ps if HEBREW.search(s)]
        issues += [f"{t} : aucun passage" for t, ps in got.items() if t in rules and not ps]
        if not issues:
            results[fiche] = {t: got[t] for t in rules}
            return
        note = "\n\nTa réponse précédente a été refusée : " + " ; ".join(issues) + ". Donne de nouveau la réponse."
    refused.append(f"{fiche} : {' ; '.join(issues)}")
    results[fiche] = {t: [s for s in ps if s in rules.get(t, "") and not HEBREW.search(s)] for t, ps in got.items()
                      if t in rules}


async def main(args: list[str]) -> None:
    todo = targets()
    print(f"{len(todo)} fiches, {sum(len(v) for v in todo.values())} points")
    if "--dry" in args:
        fiche = next(iter(todo))
        print(f"\n===== prompt =====\n{PROMPT}\n\n----- message ({fiche}) -----\n{message(todo[fiche])}")
        return
    client, limit, usage, results, refused = AsyncOpenAI(api_key=OPENAI_API_KEY), asyncio.Semaphore(PARALLEL), \
        [0, 0], {}, []
    await asyncio.gather(*(find(client, limit, usage, f, p, results, refused) for f, p in todo.items()))
    OUTPUT.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(results)} fiches, refus : {refused or 'aucun'}")
    print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(sys.argv[1:]))
