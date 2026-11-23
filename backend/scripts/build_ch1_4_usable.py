"""Les phrases simples des chapitres 1 à 4 qui ne servent pas à pratiquer l'hébreu (cf. demande explicite du user,
2026-11-22 : « écarter les phrases qui sont de toute évidence des exercices ou bien apparentés à des énoncés brefs,
tout ce qui sort de phrases sur lesquelles on pourrait s'appuyer pour pratiquer l'hébreu »).

- Par le code (EXERCISE) : les lignes d'exercice évidentes (racines « ת.פ.ס », « שורש: », lignes « עבר: …, הווה: … »).
- Par Sol (un appel par lot de BATCH phrases) : les formules et interjections, les fragments qui dépendent de la phrase
  d'avant, les titres et phrases d'introduction, les listes de mots ou groupes sans phrase, les slogans et noms de
  marque, les symboles ; une phrase courte mais complète (« הדירה מסודרת. ») est gardée.
Les phrases écartées ne servent ni en révision, ni au relevé des éléments.

Écrit data/ch1_4_usable.json : {identifiant de phrase simple: {"raison", "par": "code" | "sol"}} (les phrases
écartées seulement ; les phrases déjà jugées sont gardées) ; aucun autre fichier n'est modifié.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.build_ch1_4_usable [--dry | --trial N | tout]
"""

import asyncio
import json
import re
import sys

from openai import AsyncOpenAI
from pydantic import BaseModel

from app.config import DATA_DIR, OPENAI_API_KEY
from app.revision_agent.config import EVALUATOR
from scripts.build_ch1_declensions import PARALLEL, PRICE_IN, PRICE_OUT

SENTENCES = DATA_DIR / "ch1_4_sentences.json"
OUTPUT = DATA_DIR / "ch1_4_usable.json"
BATCH = 40
EXERCISE = re.compile(r"[א-ת]\.[א-ת]\.[א-ת]|שורש\s*:|^עבר\s*:|הווה\s*:.*עתיד\s*:")

PROMPT = """Tu es professeur d'hébreu moderne pour francophones débutants. On te donne des phrases numérotées d'un \
cours (hébreu, puis traduction). Elles serviront d'exemples pour pratiquer l'hébreu en révision : l'élève les lit, les \
traduit, répond à des questions dessus, retrouve un mot ou une conjugaison.

Écarte une phrase seulement si elle ne peut pas servir à cela :
- formule ou interjection figée, sans contenu à pratiquer : שלום!, תודה רבה, בסדר גמור, מזל טוב, אוי ואבוי, מה פתאום!, \
כן בבקשה, אין בעיה, איזה כיף! ;
- fragment qui ne se comprend pas sans la phrase d'avant (pas de verbe ni de sens complet : « comme les jeunes ! », \
« cette broderie. », « De la maison ? », « Et sinon... ») ;
- titre, ou phrase d'introduction qui annonce la suite (« Écoutez l'histoire suivante : ») ;
- liste de mots, groupe nominal seul, exemple de vocabulaire sans phrase (« Mille fois », « La sixième casserole ») ;
- slogan publicitaire ou nom de marque, phrase sur un symbole (« Un pourcentage c'est % »), ligne d'exercice.

Garde toute phrase complète qui a un sens à elle seule, même très courte : הדירה מסודרת., מה קרה?, התנצלתי., \
את נהדרת!, איפה אמיר?. Dans le doute, garde.

Réponds avec la liste des phrases à écarter seulement (numéro et raison courte en français) ; liste vide si tu les \
gardes toutes."""


class Rejected(BaseModel):
    numero: int
    raison: str


class Answer(BaseModel):
    ecartees: list[Rejected]


def message(items: list[tuple[str, dict]]) -> str:
    return "\n".join(f"{n}. {s['he']}\n   {s['fr']}" for n, (_, s) in enumerate(items, 1))


async def ask(client, limit, usage, items) -> tuple[dict, list[str]]:
    async with limit:
        response = await client.responses.parse(
            model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
            input=[{"role": "system", "content": PROMPT}, {"role": "user", "content": message(items)}],
            text_format=Answer)
    usage[0] += response.usage.input_tokens
    usage[1] += response.usage.output_tokens
    result = {items[r.numero - 1][0]: {"raison": r.raison.strip(), "par": "sol"}
              for r in response.output_parsed.ecartees if 1 <= r.numero <= len(items)}
    return result, [sid for sid, _ in items]


async def main(args: list[str]) -> None:
    sentences = json.loads(SENTENCES.read_text(encoding="utf-8"))["phrases"]
    done = json.loads(OUTPUT.read_text(encoding="utf-8")) if OUTPUT.exists() else {}
    code = {sid: {"raison": "ligne d'exercice", "par": "code"} for sid, s in sentences.items()
            if EXERCISE.search(s["he"])}
    judged = set(done.get("_jugees", []))
    items = [(sid, s) for sid, s in sentences.items() if sid not in code and sid not in judged]
    if "--trial" in args:
        n = int(args[args.index("--trial") + 1])
        items = items[::max(1, len(items) // n)][:n]
    batches = [items[i:i + BATCH] for i in range(0, len(items), BATCH)]
    print(f"{len(sentences)} phrases ; exercices (code) : {len(code)} ; à juger : {len(items)}, "
          f"{len(batches)} appels", flush=True)
    if "--dry" in args:
        print(f"\n===== prompt =====\n{PROMPT}\n\n----- message -----\n{message(batches[0]) if batches else ''}")
        return
    if not ("tout" in args or "--trial" in args):
        sys.exit("préciser --dry, --trial N ou tout")
    client, limit, usage = AsyncOpenAI(api_key=OPENAI_API_KEY), asyncio.Semaphore(PARALLEL), [0, 0]
    rejected = {k: v for k, v in done.items() if k != "_jugees"}
    for result, seen in await asyncio.gather(*(ask(client, limit, usage, b) for b in batches)):
        rejected.update(result)
        judged.update(seen)
    rejected.update(code)
    ordered = {sid: rejected[sid] for sid in sentences if sid in rejected}
    OUTPUT.write_text(json.dumps({**ordered, "_jugees": sorted(judged)}, ensure_ascii=False, indent=1),
                      encoding="utf-8")
    by_sol = [sid for sid, _ in items if sid in rejected]
    print(f"écartées : {len(code)} par le code, {len(by_sol)} par Sol sur {len(items)} jugées → {OUTPUT.name}")
    for sid in by_sol:
        print(f"  {sid} | {sentences[sid]['he']} | {sentences[sid]['fr']} | {rejected[sid]['raison']}")
    print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(sys.argv[1:]))
