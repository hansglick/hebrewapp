"""Le jugement des homographes du relevé de vocabulaire (cf. demande explicite du user, 2026-11-21) : un mot relevé
dont la traduction ne partage aucun mot avec celle de l'entrée de la liste (scripts.build_ch1_4_vocab_matching,
« a_verifier ») est-il bien ce mot de la liste (synonyme : professeur / enseignant), ou un autre mot qui s'écrit
pareil (חברה amie / société) ?

Sol (un appel par lot de BATCH cas distincts, avec une phrase du cours où le mot apparaît) répond pour chaque cas :
meme_mot vrai ou faux. Écrit data/ch1_4_vocab_senses.json : {"base|sens relevé|sens de la liste": booléen} (les cas
déjà jugés sont gardés) ; scripts.build_ch1_4_vocab_matching, relancé ensuite, retire les faux rattachements.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.build_ch1_4_vocab_senses [--dry]
"""

import asyncio
import json
import sys

from openai import AsyncOpenAI
from pydantic import BaseModel

from app.config import DATA_DIR, OPENAI_API_KEY
from app.revision_agent.config import EVALUATOR
from scripts.build_ch1_4_vocab_matching import OUTPUT as MATCHING, SENSES, sense_key
from scripts.build_ch1_declensions import PARALLEL, PRICE_IN, PRICE_OUT

RELEVE = DATA_DIR / "ch1_4_vocabulary.json"
BATCH = 25

PROMPT = """Tu vérifies le vocabulaire d'un cours d'hébreu moderne pour francophones. Pour chaque cas numéroté, on te \
donne un mot hébreu, le sens qu'il a dans une phrase du cours (avec la phrase), et le sens de l'entrée de la liste de \
vocabulaire qui s'écrit pareil. Réponds meme_mot = true si c'est le même mot (même sens, ou sens proche ou dérivé : \
« professeur » / « enseignant », « journée » / « jour », « fièvre » / « chaleur » pour חום) ; false si c'est un autre \
mot qui s'écrit pareil (חברה « amie » / חברה « société ») ou si l'entrée de la liste a un sens sans rapport avec celui \
de la phrase."""


class Verdict(BaseModel):
    numero: int
    meme_mot: bool


class Answer(BaseModel):
    cas: list[Verdict]


def cases() -> list[tuple[str, dict]]:
    releve = json.loads(RELEVE.read_text(encoding="utf-8"))
    found = {}
    for c in json.loads(MATCHING.read_text(encoding="utf-8"))["a_verifier"]:
        key = sense_key(c["base"], c["fr_releve"], c["fr_liste"])
        found.setdefault(key, {**c, "he": releve[c["phrase"]]["he"]})
    return list(found.items())


def message(items) -> str:
    return "\n".join(f"{n}. {c['base']} : dans la phrase, « {c['fr_releve']} » ; dans la liste, « {c['fr_liste']} »\n"
                     f"   phrase : {c['he']}" for n, (_, c) in enumerate(items, 1))


async def ask(client, limit, usage, items) -> dict[str, bool]:
    async with limit:
        response = await client.responses.parse(
            model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
            input=[{"role": "system", "content": PROMPT}, {"role": "user", "content": message(items)}],
            text_format=Answer)
    usage[0] += response.usage.input_tokens
    usage[1] += response.usage.output_tokens
    verdicts = {v.numero: v.meme_mot for v in response.output_parsed.cas}
    return {key: verdicts[n] for n, (key, _) in enumerate(items, 1) if n in verdicts}


async def main(args: list[str]) -> None:
    done = json.loads(SENSES.read_text(encoding="utf-8")) if SENSES.exists() else {}
    items = [(k, c) for k, c in cases() if k not in done]
    batches = [items[i:i + BATCH] for i in range(0, len(items), BATCH)]
    print(f"{len(items)} cas à juger, {len(batches)} appels", flush=True)
    if "--dry" in args:
        print(f"\n===== prompt =====\n{PROMPT}\n\n----- message -----\n{message(batches[0]) if batches else ''}")
        return
    client, limit, usage = AsyncOpenAI(api_key=OPENAI_API_KEY), asyncio.Semaphore(PARALLEL), [0, 0]
    for result in await asyncio.gather(*(ask(client, limit, usage, b) for b in batches)):
        done.update(result)
    SENSES.write_text(json.dumps(done, ensure_ascii=False, indent=1), encoding="utf-8")
    judged = [k for k, _ in items if k in done]
    print(f"{len(judged)} jugés : {sum(done[k] for k in judged)} même mot, "
          f"{sum(not done[k] for k in judged)} autre mot ; sans réponse : {len(items) - len(judged)} → {SENSES.name}")
    print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(sys.argv[1:]))
