"""Relevé des verbes conjugués des phrases du chapitre 1 (leçons 1.01 → 1.45, cf. demande explicite du user,
2026-11-19), pour rattacher chaque verbe × temps à une fiche de conjugaison binyan × famille × temps :

1. Sol (un appel par lot de BATCH phrases) relève dans chaque phrase les verbes conjugués : la forme écrite, son
   infinitif, son temps (présent, passé, futur, impératif), sa personne, son genre et son nombre, et son sujet (le ou
   les mots de la phrase, vide s'il est sous-entendu). Rien d'autre (cf. demande explicite du user : une tâche simple
   et bien définie, sans les participes ; le sujet va avec le verbe).
2. Le code ne garde que les verbes de la base (item_verbe.json, tout le cours) et contrôle chaque relevé avec la table
   du verbe (présent, passé, futur de item_verbe.json, impératif de verb_imperative.json) : « ok » si la forme est
   celle de l'infinitif à ce temps et à cette personne, « table » sinon (à revoir), « hors_base » pour un infinitif
   absent de la base. Une forme absente de la phrase fait redemander le lot une fois, pour ses phrases en faute.

Les phrases viennent de item_phrase.json (identifiant « leçon:rang », comme au chapitre 0). Écrit dans
data/ch1_conjugations.json : {phrase: {"he", "fr", "verbes": [{"forme", "infinitif", "temps", "personne", "genre",
"nombre", "sujet", "controle"}]}} ; les leçons données remplacent les leurs. Avec --dry : le prompt et un message.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.build_ch1_conjugations [1.18,1.26 | tout] [--dry]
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

PHRASES = DATA_DIR / "item_phrase.json"
VERBS = DATA_DIR / "item_verbe.json"
IMPERATIVE = DATA_DIR / "verb_imperative.json"
OUTPUT = DATA_DIR / "ch1_conjugations.json"
BATCH = 10
PARALLEL = 8
PRICE_IN, PRICE_OUT = 2 / 1e6, 10 / 1e6  # $ par jeton (gpt-6.1-sol)
NIQQUD = re.compile(r"[֑-ׇ]")
WORD = re.compile(r"[א-ת\"'׳״]+")
PREFIXES = ("וכש", "כש", "וש", "ש", "ו", "ה")
QUOTES = "\"'׳״"
# Les modaux צריך et יכול, à toutes leurs formes : ils auront leurs propres fiches (concepts), pas une fiche de
# conjugaison (cf. demande explicite du user).
MODALS = {"צריך", "צריכה", "צריכים", "צריכות", "יכול", "יכולה", "יכולים", "יכולות", "יכולתי", "יכולת", "יכל",
          "יכלה", "יכולנו", "יכולתם", "יכולתן", "יכלו", "אוכל", "תוכל", "תוכלי", "יוכל", "נוכל", "תוכלו", "יוכלו"}
PAST_INDEX = {("je", None): 0, ("tu", "masculin"): 1, ("tu", "féminin"): 2, ("il", None): 3, ("elle", None): 4,
              ("nous", None): 5, ("vous", "masculin"): 6, ("vous", "féminin"): 7, ("ils", None): 8, ("elles", None): 8}
PRESENT_INDEX = {("masculin", "singulier"): 0, ("masculin", "pluriel"): 1, ("féminin", "singulier"): 2,
                 ("féminin", "pluriel"): 3}
IMPERATIVE_INDEX = {("tu", "masculin"): 0, ("tu", "féminin"): 1, ("vous", "masculin"): 2, ("vous", "féminin"): 3}

PROMPT = """Tu analyses des phrases d'hébreu moderne d'un cours pour francophones. Pour chaque phrase numérotée, \
relève tous les verbes conjugués, c'est-à-dire au présent, au passé, au futur ou à l'impératif. Pour chacun :
- forme : le verbe tel qu'il est écrit dans la phrase, sans nikkoud, sans les lettres collées devant lui (ו, ש, כש, \
ה) ;
- infinitif : l'infinitif du verbe, sans nikkoud (ex. ללמוד, לדבר, להתקלח) ;
- temps : present, passe, futur ou imperatif ;
- personne : je, tu, il, elle, nous, vous, ils ou elles (celle du sujet du verbe ; pour un sujet nom, il, elle, ils \
ou elles) ;
- genre : masculin, féminin, ou non marqué si la phrase ne permet pas de le savoir ;
- nombre : singulier ou pluriel ;
- sujet : le ou les mots du sujet tels qu'ils sont écrits dans la phrase (un pronom, un nom avec son article, un \
prénom, deux noms reliés par ו), sans les lettres collées devant ; vide si le sujet est sous-entendu (הלכתי) ou si \
le verbe est impersonnel (קוראים לי).

Ne relève pas les infinitifs, les noms, les adjectifs, ni יש et אין. Un verbe qui apparaît deux fois est relevé deux \
fois. Une phrase sans verbe conjugué a une liste vide."""


class Verb(BaseModel):
    forme: str
    infinitif: str
    temps: Literal["present", "passe", "futur", "imperatif"]
    personne: Literal["je", "tu", "il", "elle", "nous", "vous", "ils", "elles"]
    genre: Literal["masculin", "féminin", "non marqué"]
    nombre: Literal["singulier", "pluriel"]
    sujet: str


class Sentence(BaseModel):
    numero: int
    verbes: list[Verb]


class Answer(BaseModel):
    phrases: list[Sentence]


def phrases(lessons: list[str]) -> dict[str, dict]:
    data = json.loads(PHRASES.read_text(encoding="utf-8"))
    return {f"{code}:{i}": {"he": p["hebrew"], "fr": p["french"]}
            for code in lessons for i, p in enumerate(data.get(code, []))}


def in_sentence(form: str, text: str) -> bool:
    """La forme est un mot de la phrase, éventuellement précédé de lettres collées ; les guillemets autour d'un mot
    (״מצטער, "ראיתי) ne comptent pas."""
    form = form.strip(QUOTES)
    words = [w.strip(QUOTES) for w in WORD.findall(NIQQUD.sub("", text))]
    return any(w == form or any(w == p + form for p in PREFIXES) for w in words)


def loose(form: str) -> str:
    """La forme sans les lettres de lecture ו et י ni les guillemets : היתה = הייתה, סדרו = סידרו (ktiv haser)."""
    return re.sub(f"[וי{QUOTES}]", "", form)


def expected(verb: dict, v: Verb, imperative: dict) -> list[str]:
    """Les formes de la table pour ce temps et cette personne (deux si le genre n'est pas marqué)."""
    tables = verb.get("conjugaisons") or {}
    genres = ["masculin", "féminin"] if v.genre == "non marqué" else [v.genre]
    if v.temps == "present":
        table = tables.get("present") or {}
        keys = [PRESENT_INDEX[(g, v.nombre)] for g in genres]
        return [table[str(k)]["conjugaison"] for k in keys if str(k) in table]
    if v.temps == "imperatif":
        forms = (imperative.get(v.infinitif) or {}).get("formes") or []
        keys = [IMPERATIVE_INDEX.get((v.personne, g)) for g in genres]
        return [forms[k]["forme"] for k in keys if k is not None and k < len(forms)]
    table = tables.get("past" if v.temps == "passe" else "futur") or {}
    keys = {PAST_INDEX.get((v.personne, g), PAST_INDEX.get((v.personne, None))) for g in genres}
    return [table[str(k)]["conjugaison"] for k in keys if k is not None and str(k) in table]


def control(v: Verb, verbs: dict, imperative: dict) -> str:
    """« modal » (צריך, יכול : concepts, cf. demande explicite du user), « participe » (להיות + participe : pas un
    verbe), « hors_base » (verbe absent de la base : ignoré), « ok » (la forme de la table, à l'orthographe près),
    « table » (à revoir)."""
    if bare(v.forme) in MODALS or v.infinitif in ("יכול", "להצטרך"):
        return "modal"
    if v.infinitif.startswith("להיות "):
        return "participe"
    verb = verbs.get(v.infinitif)
    if not verb:
        return "hors_base"
    forms = expected(verb, v, imperative)
    return "ok" if v.forme.strip(QUOTES) in forms or loose(v.forme) in map(loose, forms) else "table"


def bare(form: str) -> str:
    form = form.strip(QUOTES)
    return next((form[len(p):] for p in PREFIXES if form.startswith(p) and form[len(p):] in MODALS), form)


async def ask(client, limit, usage, items: list[tuple[str, dict]], note: str = "") -> Answer:
    message = "\n".join(f"{n}. {p['he']}" for n, (_, p) in enumerate(items, 1)) + note
    async with limit:
        response = await client.responses.parse(
            model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
            input=[{"role": "system", "content": PROMPT}, {"role": "user", "content": message}], text_format=Answer)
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
            listed = [v.model_copy(update={"forme": NIQQUD.sub("", v.forme).strip(),
                                           "infinitif": NIQQUD.sub("", v.infinitif).strip(),
                                           "sujet": NIQQUD.sub("", v.sujet).strip()})
                      for v in found.get(n, [])]
            missing = [v.forme for v in listed if not in_sentence(v.forme, p["he"])]
            missing += [f"sujet {v.sujet}" for v in listed if v.sujet and not all(
                in_sentence(w, p["he"]) for w in WORD.findall(v.sujet))]
            if n not in found:
                problems[pid] = "phrase manquante"
            elif missing:
                problems[pid] = f"formes absentes de la phrase : {', '.join(missing)}"
            if pid not in problems or attempt:
                results[pid] = {**p, "verbes": [{**v.model_dump(), "controle": control(v, verbs, imperative)}
                                               for v in listed if in_sentence(v.forme, p["he"]) and (
                                                   not v.sujet or all(in_sentence(w, p["he"])
                                                                      for w in WORD.findall(v.sujet)))]}
        todo = [(pid, p) for pid, p in todo if pid in problems]
        if not todo:
            return
        note = "\n\nTa réponse précédente a été refusée pour : " + " ; ".join(
            f"phrase {n} ({problems[pid]})" for n, (pid, _) in enumerate(todo, 1)) + \
            ". Les formes doivent être écrites comme dans la phrase, sans les lettres collées."
    refused += [f"{pid} : {problems[pid]}" for pid, _ in todo]


async def main(args: list[str]) -> None:
    data = json.loads(PHRASES.read_text(encoding="utf-8"))
    chapter = sorted((c for c in data if c.startswith("1.")), key=lambda c: int(c.split(".")[1]))
    chosen = [a for a in args if not a.startswith("--")]
    lessons = chapter if not chosen or chosen[0] == "tout" else chosen[0].split(",")
    items = list(phrases(lessons).items())
    verbs = json.loads(VERBS.read_text(encoding="utf-8"))
    imperative = json.loads(IMPERATIVE.read_text(encoding="utf-8"))
    if "--recheck" in args:  # refait seulement le contrôle des relevés déjà obtenus, sans appel à Sol
        previous = json.loads(OUTPUT.read_text(encoding="utf-8"))
        for p in previous.values():
            for v in p["verbes"]:
                v["controle"] = control(Verb(**{k: v[k] for k in Verb.model_fields}), verbs, imperative)
        OUTPUT.write_text(json.dumps(previous, ensure_ascii=False, indent=1), encoding="utf-8")
        found = [v for p in previous.values() for v in p["verbes"]]
        print({c: sum(v["controle"] == c for v in found) for c in ("ok", "table", "hors_base", "modal", "participe")})
        return
    if "--ids" in args:  # seulement ces phrases, ajoutées aux résultats déjà obtenus
        only = args[args.index("--ids") + 1].split(",")
        items = [(pid, p) for pid, p in items if pid in only]
    batches = [items[i:i + BATCH] for i in range(0, len(items), BATCH)]
    print(f"{len(lessons)} leçons, {len(items)} phrases, {len(batches)} appels", flush=True)
    if "--dry" in args:
        print(f"\n===== prompt =====\n{PROMPT}\n\n----- message -----\n" +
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
    counts = {c: sum(v["controle"] == c for v in found) for c in ("ok", "table", "hors_base")}
    print(f"{len(found)} verbes relevés : {counts} ; refus : {refused or 'aucun'} → {OUTPUT.name}")
    print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(sys.argv[1:]))
