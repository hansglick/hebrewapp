"""Les prépositions que régit chaque verbe de item_verbe.json, avec le sens du verbe dans cette construction (cf.
demande explicite du user : les couples verbe + préposition sont du vocabulaire, agrégés aux verbes de item_verbe).

Sol (EVALUATOR), par paquets de BATCH verbes : pour chaque verbe, les prépositions qu'il régit couramment (pas את, la
marque du complément d'objet direct défini), le sens en français et un exemple court. Le code vérifie que chaque verbe
du paquet a sa réponse et que chaque préposition est écrite en lettres hébraïques.

Résultat : data/item_verbe_prepositions.json, {infinitif: [{"preposition", "sens", "exemple"}]} ; les verbes déjà
présents sont gardés (relancer avec --all pour tout refaire).

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.build_verb_prepositions [--all]
"""

import asyncio
import json
import re
import sys

from openai import AsyncOpenAI
from pydantic import BaseModel, Field

from app.config import DATA_DIR, OPENAI_API_KEY
from app.data_loader import get_dataset
from app.revision_agent.config import EVALUATOR

OUTPUT = DATA_DIR / "item_verbe_prepositions.json"
BATCH = 20  # verbes par appel
PARALLEL = 8  # appels simultanés
MAX_PER_VERB = 5
HEBREW = re.compile(r"^[א-ת]+$")
PRICE_IN, PRICE_OUT = 2 / 1e6, 10 / 1e6  # $ par jeton (gpt-6.1-sol)

PROMPT = f"""Tu es un linguiste spécialiste de la syntaxe de l'hébreu israélien moderne.
On te donne une liste de verbes (identifiant = infinitif, infinitif avec nikkoud, binyan, racine, sens en français).

Pour chaque verbe, donne les prépositions que ce verbe régit couramment en hébreu israélien moderne, c'est-à-dire
celles qui introduisent son complément (pas un simple complément de lieu ou de temps libre). Pour chacune :
- preposition : la préposition sous sa forme de base, sans nikkoud (ל, ב, מ, על, עם, אל, אחרי, בשביל…) ;
- sens : le sens du verbe dans cette construction, en français, avec la préposition française qui correspond
  (ex. לחכות ל → « attendre quelqu'un / quelque chose » ; לדבר עם → « parler avec » ; לדבר על → « parler de ») ;
- exemple : un exemple court en hébreu, sans nikkoud.
N'inclus pas את, la marque du complément d'objet direct défini. Si le verbe ne régit aucune préposition, laisse la
liste vide. Ne donne que des constructions courantes, au plus {MAX_PER_VERB} par verbe, une seule entrée par
préposition (regroupe les sens proches dans « sens »). Réponds pour chaque verbe de la liste, avec son identifiant."""


class Construction(BaseModel):
    preposition: str = Field(description="La préposition sous sa forme de base, sans nikkoud")
    sens: str = Field(description="Le sens du verbe dans cette construction, en français")
    exemple: str = Field(description="Un exemple court en hébreu, sans nikkoud")


class VerbConstructions(BaseModel):
    id: str
    constructions: list[Construction]


class BatchAnswer(BaseModel):
    verbs: list[VerbConstructions]


async def batch(client: AsyncOpenAI, limit: asyncio.Semaphore, verbs: dict[str, dict], usage: list[int]) -> dict:
    text = "Verbes :\n" + "\n".join(f"- {k} | {v['original']} | {v['binyan']} | {v['racine']} | {v['traduction']}"
                                    for k, v in verbs.items())
    async with limit:
        response = await client.responses.parse(
            model=EVALUATOR["model"],
            reasoning={"effort": EVALUATOR["effort"]},
            input=[{"role": "system", "content": PROMPT}, {"role": "user", "content": text}],
            text_format=BatchAnswer,
        )
    usage[0] += response.usage.input_tokens
    usage[1] += response.usage.output_tokens
    found, problems = {}, []
    for answer in response.output_parsed.verbs:
        if answer.id not in verbs:
            problems.append(f"verbe inconnu « {answer.id} »")
            continue
        kept = []
        for c in answer.constructions[:MAX_PER_VERB]:
            preposition = c.preposition.strip()
            if not HEBREW.match(preposition) or preposition == "את":
                problems.append(f"{answer.id} : préposition écartée « {preposition} »")
            elif preposition not in {k["preposition"] for k in kept}:
                kept.append({"preposition": preposition, "sens": c.sens.strip(), "exemple": c.exemple.strip()})
        found[answer.id] = kept
    problems += [f"verbe sans réponse : {k}" for k in verbs if k not in found]
    for problem in problems:
        print("   -", problem, flush=True)
    return found


async def main(args: list[str]) -> None:
    previous = {} if "--all" in args or not OUTPUT.exists() else json.loads(OUTPUT.read_text(encoding="utf-8"))
    todo = {k: v for k, v in get_dataset("verbe").items() if k not in previous}
    keys = list(todo)
    batches = [{k: todo[k] for k in keys[i:i + BATCH]} for i in range(0, len(keys), BATCH)]
    print(f"{len(todo)} verbes, {len(batches)} appels", flush=True)
    client, limit, usage = AsyncOpenAI(api_key=OPENAI_API_KEY), asyncio.Semaphore(PARALLEL), [0, 0]
    results = await asyncio.gather(*(batch(client, limit, b, usage) for b in batches))
    merged = dict(previous)
    for found in results:
        merged.update(found)
    order = list(get_dataset("verbe"))
    merged = {k: merged[k] for k in sorted(merged, key=lambda k: order.index(k) if k in order else len(order))}
    OUTPUT.write_text(json.dumps(merged, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{sum(map(len, merged.values()))} constructions pour {len(merged)} verbes ; "
          f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(sys.argv[1:]))
