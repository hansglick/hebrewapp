"""Les tables de conjugaison des verbes de la base qui n'en ont pas (demande du user, 2026-11-21, « option B ») : sept
verbes de item_verbe.json, apparus aux leçons 2.50, 3.02 et 3.09, n'ont ni présent, ni passé, ni futur. Sans table, le
relevé des chapitres 2 à 4 ne peut pas contrôler leurs formes.

Sol (un seul appel) donne pour chaque verbe ses quatre formes du présent, ses neuf formes du passé et ses neuf formes
du futur, sans nikkoud, dans l'ordre des tables de item_verbe.json. Le code vérifie : le nombre de formes, un mot sans
nikkoud par forme, les lettres fortes de la racine gardées dans l'ordre (comme pour l'impératif) ; un verbe refusé est
redemandé une fois. Les tables sont ajoutées à item_verbe.json (sauvegarde : item_verbe.before_tables.json) ; seules
les entrées sans table sont touchées. Avec --dry : le prompt et le message, sans appel.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.build_missing_verb_tables [--dry]
"""

import asyncio
import json
import shutil
import sys

from openai import AsyncOpenAI
from pydantic import BaseModel

from app.config import DATA_DIR, OPENAI_API_KEY
from app.revision_agent.config import EVALUATOR
from scripts.build_verb_imperative import NIQQUD, PRICE_IN, PRICE_OUT, strong_letters_kept

VERBS = DATA_DIR / "item_verbe.json"
BACKUP = DATA_DIR / "item_verbe.before_tables.json"
PRESENT = ["masculin singulier", "masculin pluriel", "féminin singulier", "féminin pluriel"]
PERSONS = ["je", "tu (masculin)", "tu (féminin)", "il", "elle", "nous", "vous (masculin)", "vous (féminin)",
           "ils/elles"]

PROMPT = """Tu es professeur d'hébreu. Pour chaque verbe numéroté (infinitif, binyan, racine, sens), donne sa \
conjugaison en hébreu moderne israélien, chaque forme sans nikkoud, en orthographe courante (ktiv male), en un seul \
mot :
- present : quatre formes, dans l'ordre : masculin singulier, masculin pluriel, féminin singulier, féminin pluriel ;
- passe : neuf formes, dans l'ordre : je, tu (masculin), tu (féminin), il, elle, nous, vous (masculin), vous \
(féminin), ils/elles ;
- futur : neuf formes, dans le même ordre ; pour vous (féminin) et ils/elles, la forme de l'hébreu parlé (celle du \
masculin, תכתבו, יכתבו), pas la forme en נה."""


class Tables(BaseModel):
    numero: int
    present: list[str]
    passe: list[str]
    futur: list[str]


class Answer(BaseModel):
    verbes: list[Tables]


def describe(verbs: list[dict]) -> str:
    return "\n".join(f"{n}. {v['pure']} — {v['binyan']}, racine {v['racine']}, « {v['traduction']} »"
                     for n, v in enumerate(verbs, 1))


def check(verb: dict, answer: Tables) -> tuple[dict | None, str]:
    tables = {}
    for name, key, labels, forms in (("present", "present", PRESENT, answer.present),
                                     ("passe", "past", PERSONS, answer.passe),
                                     ("futur", "futur", PERSONS, answer.futur)):
        forms = [f.strip() for f in forms]
        if len(forms) != len(labels):
            return None, f"{name} : {len(forms)} formes au lieu de {len(labels)}"
        for label, f in zip(labels, forms):
            if not f or " " in f or NIQQUD.search(f):
                return None, f"{name} {label} : un seul mot sans nikkoud ({f})"
            if not strong_letters_kept(verb["racine"], f):
                return None, f"{name} {label} : la forme ne garde pas les lettres de la racine {verb['racine']} ({f})"
        tables[key] = {str(i): {"conjugaison": f, "personne": label} for i, (label, f) in enumerate(zip(labels, forms))}
    return tables, ""


async def main(args: list[str]) -> None:
    base = json.loads(VERBS.read_text(encoding="utf-8"))
    todo = [v for v in base.values() if not v.get("conjugaisons")]
    print(f"{len(todo)} verbes sans table : {', '.join(v['pure'] for v in todo)}", flush=True)
    if "--dry" in args:
        print(f"\n===== prompt =====\n{PROMPT}\n\n----- message -----\n{describe(todo)}")
        return
    client, usage, results, note = AsyncOpenAI(api_key=OPENAI_API_KEY), [0, 0], {}, ""
    for attempt in range(2):
        response = await client.responses.parse(
            model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
            input=[{"role": "system", "content": PROMPT}, {"role": "user", "content": describe(todo) + note}],
            text_format=Answer)
        usage[0] += response.usage.input_tokens
        usage[1] += response.usage.output_tokens
        found = {a.numero: a for a in response.output_parsed.verbes}
        problems = {}
        for n, verb in enumerate(todo, 1):
            tables, problem = check(verb, found[n]) if n in found else (None, "verbe manquant")
            if tables:
                results[verb["pure"]] = tables
            else:
                problems[verb["pure"]] = problem
        todo = [v for v in todo if v["pure"] in problems]
        if not todo:
            break
        note = "\n\nTa réponse précédente a été refusée pour : " + " ; ".join(
            f"{k} ({p})" for k, p in problems.items()) + ". Donne de nouveau ces verbes."
    shutil.copyfile(VERBS, BACKUP)
    for key, tables in results.items():
        base[key]["conjugaisons"] = tables
    VERBS.write_text(json.dumps(base, ensure_ascii=False, indent=4), encoding="utf-8")
    print(f"{len(results)} verbes complétés ; refus : {[v['pure'] for v in todo] or 'aucun'} → {VERBS.name}")
    print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(sys.argv[1:]))
