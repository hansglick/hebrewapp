"""L'impératif des verbes du cours (cf. demande explicite du user, 2026-11-19) : item_verbe.json n'a que le présent, le
passé et le futur. Sol (un appel par lot de BATCH verbes) donne pour chaque verbe trois formes de l'impératif
(tu masc., tu fém., vous masc.), chacune sans nikkoud, avec ses nikkoud et sa prononciation (convention de
phonetics.PHONETIC_CONVENTION), ou « aucun » pour un verbe sans impératif d'usage. Il reçoit l'infinitif, le binyan,
la racine, le sens et les formes du futur aux mêmes personnes, dont l'impératif se déduit. « vous (féminin) » prend
la forme de l'hébreu parlé, celle de « vous (masculin) », comme la table du futur (cf. demande explicite du user : la
forme en ־נה n'est presque plus employée) ; le code la recopie.

L'impératif négatif n'est pas demandé : il se forme avec אל + le futur (אל תלך), que le code tire de la table du futur.

Le code vérifie chaque verbe : les quatre formes d'un mot ; sans ses nikkoud, la forme pointée est la forme donnée ;
la prononciation est un seul mot latin ; la forme garde les lettres fortes de la racine dans l'ordre (les lettres
faibles א ה ו י נ peuvent tomber, comme dans שב). Un lot refusé est redemandé une fois, seulement pour ses verbes
refusés.

Écrit dans data/verb_imperative.json (fichier nouveau, item_verbe.json n'est pas touché) : {infinitif: {"aucun": bool,
"formes": [{"personne", "forme", "pointed", "phonetic"}]}} ; les verbes déjà présents sont sautés. Avec --dry : le
prompt et un message ; avec --limit N : seulement les N premiers verbes à faire.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.build_verb_imperative [--dry] [--limit N]
"""

import asyncio
import json
import re
import sys

from openai import AsyncOpenAI
from pydantic import BaseModel

from app.config import DATA_DIR, OPENAI_API_KEY
from app.data_loader import get_dataset
from app.revision_agent.config import EVALUATOR
from app.revision_agent.phonetics import PHONETIC_CONVENTION

OUTPUT = DATA_DIR / "verb_imperative.json"
BATCH = 10
PARALLEL = 8
PRICE_IN, PRICE_OUT = 2 / 1e6, 10 / 1e6  # $ par jeton (gpt-6.1-sol)
NIQQUD = re.compile(r"[֑-ׇ]")
PERSONS = ["tu (masculin)", "tu (féminin)", "vous (masculin)", "vous (féminin)"]
ASKED = PERSONS[:3]  # « vous (féminin) » = « vous (masculin) »
FUTURE_INDEX = [1, 2, 6]  # les mêmes personnes dans la table du futur de item_verbe.json
FINALS = str.maketrans("ךםןףץ", "כמנפצ")
WEAK = set("אהוינ")

PROMPT = f"""Tu es professeur d'hébreu. Pour chaque verbe numéroté (infinitif, binyan, racine, sens, et ses formes \
du futur aux mêmes personnes), donne son impératif en hébreu moderne israélien, aux trois personnes dans l'ordre : \
tu (masculin), tu (féminin), vous (pluriel). Pour chaque forme :
- forme : la forme écrite sans nikkoud, en orthographe courante (ktiv male), en un seul mot ;
- pointed : la même forme avec tous ses nikkoud ;
- phonetic : sa prononciation, selon la convention ci-dessous, en un seul mot.
Donne la forme standard de l'impératif (celle des grammaires), pas le futur employé comme impératif dans la langue \
parlée. Si un verbe n'a pas d'impératif en usage (un modal comme יכול, un verbe d'état qui ne se commande pas), mets \
aucun à vrai et ne donne pas de forme.

{PHONETIC_CONVENTION}

Exemple : ללמוד → למד (לְמַד, lemad), למדי (לִמְדִי, limdi), למדו (לִמְדוּ, limdu)."""


class Form(BaseModel):
    forme: str
    pointed: str
    phonetic: str


class Verb(BaseModel):
    numero: int
    aucun: bool
    formes: list[Form]


class Answer(BaseModel):
    verbes: list[Verb]


def describe(verbs: list[dict]) -> str:
    lines = []
    for n, v in enumerate(verbs, 1):
        future = v["conjugaisons"]["futur"]
        forms = ", ".join(f"{PERSONS[k]} {future[str(i)]['conjugaison']}" for k, i in enumerate(FUTURE_INDEX))
        lines.append(f"{n}. {v['pure']} — {v['binyan']}, racine {v['racine']}, « {v['traduction']} » — futur : {forms}")
    return "\n".join(lines)


def strong_letters_kept(root: str, form: str) -> bool:
    """Les lettres fortes de la racine, dans l'ordre ; une lettre redoublée (ק-ל-ל → הקל) compte une fois, et le ל
    de לקחת tombe (קח)."""
    letters = [c for c in root.translate(FINALS) if "א" <= c <= "ת" and c not in WEAK]
    letters = [c for k, c in enumerate(letters) if not k or c != letters[k - 1]]
    if root == "ל-ק-ח":
        letters = letters[1:]
    rest = iter(form.translate(FINALS))
    return all(c in rest for c in letters)


def check(verb: dict, answer: Verb) -> tuple[dict | None, str]:
    if answer.aucun:
        return {"aucun": True, "formes": []}, ""
    if len(answer.formes) != len(ASKED):
        return None, f"{len(answer.formes)} formes au lieu de {len(ASKED)}"
    forms = []
    for person, f in zip(ASKED, answer.formes):
        plain, pointed, phonetic = f.forme.strip(), f.pointed.strip(), f.phonetic.strip().lower()
        if " " in plain or NIQQUD.search(plain) or not plain:
            return None, f"{person} : un seul mot sans nikkoud ({plain})"
        if NIQQUD.sub("", pointed) != plain:
            return None, f"{person} : la forme pointée ne correspond pas à la forme ({pointed} / {plain})"
        if len(phonetic.split()) != 1:
            return None, f"{person} : prononciation en un seul mot ({phonetic})"
        if not strong_letters_kept(verb["racine"], plain):
            return None, f"{person} : la forme ne garde pas les lettres de la racine {verb['racine']} ({plain})"
        forms.append({"personne": person, "forme": plain, "pointed": pointed, "phonetic": phonetic})
    forms.append({**forms[2], "personne": PERSONS[3]})  # vous (féminin), forme de l'hébreu parlé
    return {"aucun": False, "formes": forms}, ""


async def ask(client, limit, usage, verbs: list[dict], note: str = "") -> Answer:
    async with limit:
        response = await client.responses.parse(
            model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
            input=[{"role": "system", "content": PROMPT}, {"role": "user", "content": describe(verbs) + note}],
            text_format=Answer)
    usage[0] += response.usage.input_tokens
    usage[1] += response.usage.output_tokens
    return response.output_parsed


async def batch(client, limit, usage, verbs: list[dict], results: dict, refused: list) -> None:
    todo, note = verbs, ""
    for attempt in range(2):
        answer = await ask(client, limit, usage, todo, note)
        found = {a.numero: a for a in answer.verbes}
        problems = {}
        for n, verb in enumerate(todo, 1):
            entry, problem = check(verb, found[n]) if n in found else (None, "verbe manquant")
            if entry:
                results[verb["pure"]] = entry
            else:
                problems[verb["pure"]] = problem
        todo = [v for v in todo if v["pure"] in problems]
        if not todo:
            return
        note = "\n\nTa réponse précédente a été refusée pour : " + " ; ".join(
            f"{k} ({p})" for k, p in problems.items()) + ". Donne de nouveau ces verbes."
    refused += [f"{k} : {p}" for k, p in problems.items()]


async def main(args: list[str]) -> None:
    done = json.loads(OUTPUT.read_text(encoding="utf-8")) if OUTPUT.exists() else {}
    verbs = [v for v in get_dataset("verbe").values()
             if v.get("conjugaisons", {}).get("futur") and v["pure"] not in done]
    if "--limit" in args:
        verbs = verbs[:int(args[args.index("--limit") + 1])]
    batches = [verbs[i:i + BATCH] for i in range(0, len(verbs), BATCH)]
    print(f"{len(verbs)} verbes, {len(batches)} appels", flush=True)
    if "--dry" in args:
        print(f"\n===== prompt =====\n{PROMPT}\n\n----- message -----\n{describe(batches[0]) if batches else ''}")
        return
    client, limit, usage, refused, results = AsyncOpenAI(api_key=OPENAI_API_KEY), asyncio.Semaphore(PARALLEL), \
        [0, 0], [], {}
    await asyncio.gather(*(batch(client, limit, usage, b, results, refused) for b in batches))
    OUTPUT.write_text(json.dumps({**done, **results}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(results)} verbes écrits, refus : {refused or 'aucun'} → {OUTPUT.name}")
    print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(sys.argv[1:]))
