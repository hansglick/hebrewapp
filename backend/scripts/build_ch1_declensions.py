"""Relevé des formes déclinées des phrases du chapitre 1 (leçons 1.01 → 1.45, cf. demande explicite du user,
2026-11-20) : prépositions déclinées et pronoms objets, en une seule passe (une seule tâche : décrire une forme
déclinée ; au chapitre 0, scripts.build_phrase_extraction puis scripts.build_sentence_details).

1. Sol (un appel par lot de BATCH phrases, avec leur traduction) relève chaque préposition suivie d'un suffixe de
   personne (לי, שלו, אצלה, עליו, אותו…) : la forme écrite, la préposition de base, son emploi (préposition déclinée,
   ou pronom objet si elle introduit le complément d'un verbe), le pronom, le genre, le nombre ; pour une préposition
   déclinée, le mot associé ; pour un pronom objet, le verbe complété, l'infinitif + la forme et sa traduction.
2. Le code contrôle chaque relevé : la forme et le mot associé ou le verbe sont dans la phrase ; une base du cours
   (les 19 tables de déclinaison des fiches, element_cards.json et element_cards_ch1.json) : la forme est dans sa
   table, à la personne donnée. Une base hors du cours est gardée, notée « hors_cours », sans contrôle de table (cf.
   demande explicite du user : on ignore ce qui n'est pas dans le cours). Une phrase en faute est redemandée une
   fois avec la raison du refus ; les relevés encore en faute sont écartés et notés dans les refus.
Aucune fenêtre (cf. demande explicite du user) : une base est relevée même avant la leçon qui l'introduit.

Écrit dans data/ch1_declensions.json : {phrase: {"he", "fr", "formes": [{"forme", "base", "emploi", "pronom", "genre",
"nombre", "mot_associe", "verbe", "infinitif_pronom", "traduction", "controle"}]}} ; les leçons données remplacent
les leurs. Avec --dry : le prompt, un message et les chiffres, sans appel ; avec --ids a,b : seulement ces phrases,
ajoutées aux résultats.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.build_ch1_declensions [1.18,1.26 | tout] [--dry]
                          [--ids …]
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
CARDS = [DATA_DIR / "element_cards.json", DATA_DIR / "element_cards_ch1.json"]
OUTPUT = DATA_DIR / "ch1_declensions.json"
BATCH = 10
PARALLEL = 8
PRICE_IN, PRICE_OUT = 2 / 1e6, 10 / 1e6  # $ par jeton (gpt-6.1-sol)
NIQQUD = re.compile(r"[֑-ׇ]")
WORD = re.compile(r"[א-ת\"'׳״]+")
PREFIXES = ("וכש", "כש", "וש", "ש", "ו", "ה", "ב", "ל", "מ")
QUOTES = "\"'׳״"
# La base que Sol donne parfois sous sa forme de déclinaison : בלעדיי est la forme déclinée de בלי.
ALIASES = {"בלעדי": "בלי"}
# Les lignes des tables de déclinaison des fiches : (pronom, nombre, genre ; None = les deux genres).
ROWS = {"moi": ("je", "singulier", None), "toi (masc.)": ("tu", "singulier", "masculin"),
        "toi (fém.)": ("tu", "singulier", "féminin"), "lui": ("il", "singulier", "masculin"),
        "elle": ("elle", "singulier", "féminin"), "nous": ("nous", "pluriel", None),
        "vous (masc.)": ("vous", "pluriel", "masculin"), "vous (fém.)": ("vous", "pluriel", "féminin"),
        "eux": ("ils", "pluriel", "masculin"), "elles": ("elles", "pluriel", "féminin")}

PROMPT = """Tu analyses des phrases d'hébreu moderne d'un cours pour francophones. Pour chaque phrase numérotée, on \
te donne l'hébreu et sa traduction française. Relève toutes les formes déclinées, c'est-à-dire une préposition \
suivie d'un suffixe de personne : לי, שלו, אצלה, עליו, איתנו, אותו, ממני, בשבילך, כמוהו… Pour chacune :
- forme : la forme telle qu'elle est écrite dans la phrase, sans nikkoud, sans les lettres collées devant elle (ו, \
ש, כש) ;
- base : la préposition sans suffixe (ל, של, ב, מ, עם, את, אל, אצל, על, בשביל, כמו…) ;
- emploi : pronom_objet si la forme introduit le complément d'un verbe (אני אוהב אותה, הוא מדבר איתו, חשבתי עליך, \
תן לי) ; sinon preposition (יש לי, קר לנו, הספר שלי, הם גרים אצלי, זה בשבילך) ;
- pronom : je, tu, il, elle, nous, vous, ils ou elles, la personne contenue dans la forme (לנו → nous) ;
- genre : masculin ou féminin, d'après la forme, la phrase et sa traduction ; non marqué si rien ne permet de le \
savoir ;
- nombre : singulier ou pluriel ;
- mot_associe (emploi preposition) : le mot de la phrase auquel la forme se rattache, recopié tel quel : l'adjectif \
ou le prédicat (« קר » dans קר לי), le nom possédé (« הספר » dans הספר שלי), יש ou אין (יש לי), le verbe (« גרים » \
dans הם גרים אצלי) ; vide pour un pronom objet ;
- verbe (emploi pronom_objet) : le verbe de la phrase que la forme complète, recopié tel quel (« אוהב » dans אני \
אוהב אותה ; « לראות » dans אני רוצה לראות אותו) ; vide pour une préposition déclinée ;
- infinitif_pronom (emploi pronom_objet) : l'infinitif de ce verbe suivi de la forme (« לאהוב אותה ») ; sinon vide ;
- traduction (emploi pronom_objet) : sa traduction française, à l'infinitif, avec le pronom (« l'aimer », « lui \
parler ») ; sinon vide.

Une préposition sans suffixe (לתל אביב, בבית, אצל דני) n'est pas relevée. Une forme qui apparaît deux fois est \
relevée deux fois. Une phrase sans forme déclinée a une liste vide. Écris l'hébreu sans nikkoud."""


class Form(BaseModel):
    forme: str
    base: str
    emploi: Literal["preposition", "pronom_objet"]
    pronom: Literal["je", "tu", "il", "elle", "nous", "vous", "ils", "elles"]
    genre: Literal["masculin", "féminin", "non marqué"]
    nombre: Literal["singulier", "pluriel"]
    mot_associe: str
    verbe: str
    infinitif_pronom: str
    traduction: str


class Sentence(BaseModel):
    numero: int
    formes: list[Form]


class Answer(BaseModel):
    phrases: list[Sentence]


def normal(form: str) -> str:
    """La forme comparée aux tables : sans nikkoud ni guillemets, יי = י (אליי, אלי), écriture défective de את et עם
    (אתכם = אותכם, אתו = איתו), מאתנו = מאיתנו."""
    form = NIQQUD.sub("", form).strip(QUOTES).replace("יי", "י")
    return re.sub("^(מ?)א[וי]ת", r"\1את", form)


def tables() -> dict[str, list[tuple[str, tuple]]]:
    """Les tables de déclinaison des fiches : {base: [(forme normalisée, (pronom, nombre, genre))]}."""
    found = {}
    for path in CARDS:
        for key, card in json.loads(path.read_text(encoding="utf-8")).items():
            if key.startswith("declinaison:"):
                rows = next(t["rows"] for t in card["course"]["tables"] if t["title"] == "La déclinaison")
                found[key.removeprefix("declinaison:")] = [(normal(form), ROWS[label]) for label, form in rows]
    return found


def phrases(lessons: list[str]) -> dict[str, dict]:
    data = json.loads(PHRASES.read_text(encoding="utf-8"))
    return {f"{code}:{i}": {"he": p["hebrew"], "fr": p["french"]}
            for code in lessons for i, p in enumerate(data.get(code, []))}


def words_of(text: str) -> list[str]:
    return [w.strip(QUOTES) for w in WORD.findall(NIQQUD.sub("", text))]


def in_sentence(form: str, text: str) -> bool:
    """La forme est un mot de la phrase, éventuellement précédé de lettres collées."""
    form = form.strip(QUOTES)
    return any(w == form or any(w == p + form for p in PREFIXES) for w in words_of(text))


def group_in(group: str, text: str) -> bool:
    return bool(group) and all(in_sentence(w, text) for w in WORD.findall(group))


def problem(f: Form, text: str, known: dict) -> str:
    """La raison du refus d'un relevé, ou ""."""
    if not in_sentence(f.forme, text):
        return f"{f.forme} n'est pas dans la phrase"
    if f.emploi == "preposition" and f.mot_associe and not group_in(f.mot_associe, text):
        return f"mot associé {f.mot_associe} absent de la phrase"
    if f.emploi == "pronom_objet" and not group_in(f.verbe, text):
        return f"verbe {f.verbe or '(vide)'} absent de la phrase"
    if f.base not in known:
        return ""
    rows = [person for form, person in known[f.base] if form == normal(f.forme)]
    if not rows:
        return f"{f.forme} n'est pas une forme déclinée de {f.base}"
    genres = {g for p, n, g in rows if (p, n) == (f.pronom, f.nombre)}
    if not genres:
        return f"{f.forme} n'est pas à la personne {f.pronom} {f.nombre}"
    if None not in genres and f.genre != "non marqué" and f.genre not in genres:
        return f"{f.forme} n'est pas au {f.genre}"
    if f.genre == "non marqué" and len(genres) == 1 and None not in genres:
        return f"{f.forme} est au {genres.pop()}, pas non marqué"
    return ""


def clean(f: Form) -> Form:
    f = f.model_copy(update={k: NIQQUD.sub("", getattr(f, k)).strip()
                             for k in ("forme", "base", "mot_associe", "verbe", "infinitif_pronom")})
    return f.model_copy(update={"base": ALIASES.get(f.base, f.base)})


def message(items: list[tuple[str, dict]], note: str = "") -> str:
    return "\n".join(f"{n}. {p['he']}\n   ({p['fr']})" for n, (_, p) in enumerate(items, 1)) + note


async def ask(client, limit, usage, items: list[tuple[str, dict]], note: str = "") -> Answer:
    async with limit:
        response = await client.responses.parse(
            model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
            input=[{"role": "system", "content": PROMPT}, {"role": "user", "content": message(items, note)}],
            text_format=Answer)
    usage[0] += response.usage.input_tokens
    usage[1] += response.usage.output_tokens
    return response.output_parsed


async def batch(client, limit, usage, items, known, results, refused) -> None:
    todo, note = items, ""
    for attempt in range(2):
        answer = await ask(client, limit, usage, todo, note)
        found = {s.numero: [clean(f) for f in s.formes] for s in answer.phrases}
        problems = {}
        for n, (pid, p) in enumerate(todo, 1):
            listed = found.get(n, [])
            faults = [problem(f, p["he"], known) for f in listed]
            if n not in found:
                problems[pid] = "phrase manquante"
            elif any(faults):
                problems[pid] = " ; ".join(x for x in faults if x)
            if pid not in problems or attempt:
                results[pid] = {**p, "formes": [{**f.model_dump(), "controle": "ok" if f.base in known
                                                 else "hors_cours"} for f, x in zip(listed, faults) if not x]}
        todo = [(pid, p) for pid, p in todo if pid in problems]
        if not todo:
            return
        note = "\n\nTa réponse précédente a été refusée pour : " + " ; ".join(
            f"phrase {n} ({problems[pid]})" for n, (pid, _) in enumerate(todo, 1)) + \
            ". Recopie les formes et les mots comme dans la phrase, sans les lettres collées."
    refused += [f"{pid} : {problems[pid]}" for pid, _ in todo]


async def main(args: list[str]) -> None:
    data = json.loads(PHRASES.read_text(encoding="utf-8"))
    chapter = sorted((c for c in data if c.startswith("1.")), key=lambda c: int(c.split(".")[1]))
    chosen = [a for a in args if not a.startswith("--") and not (args.index(a) and args[args.index(a) - 1] == "--ids")]
    lessons = chapter if not chosen or chosen[0] == "tout" else chosen[0].split(",")
    items = list(phrases(lessons).items())
    if "--ids" in args:
        only = args[args.index("--ids") + 1].split(",")
        items = [(pid, p) for pid, p in items if pid in only]
    known = tables()
    batches = [items[i:i + BATCH] for i in range(0, len(items), BATCH)]
    print(f"{len(lessons)} leçons, {len(items)} phrases, {len(batches)} appels ; {len(known)} tables : "
          f"{' '.join(known)}", flush=True)
    if "--dry" in args:
        print(f"\n===== prompt =====\n{PROMPT}\n\n----- message -----\n{message(batches[0])}")
        return
    client, limit, usage, results, refused = AsyncOpenAI(api_key=OPENAI_API_KEY), asyncio.Semaphore(PARALLEL), \
        [0, 0], {}, []
    await asyncio.gather(*(batch(client, limit, usage, b, known, results, refused) for b in batches))
    previous = json.loads(OUTPUT.read_text(encoding="utf-8")) if OUTPUT.exists() else {}
    done = {pid for pid, _ in items}
    kept = {k: v for k, v in previous.items() if k not in done and ("--ids" in args or k.split(":")[0] not in lessons)}
    merged = {**kept, **{pid: results[pid] for pid, _ in items if pid in results}}
    OUTPUT.write_text(json.dumps(merged, ensure_ascii=False, indent=1), encoding="utf-8")
    found = [f for pid, _ in items for f in results.get(pid, {}).get("formes", [])]
    counts = {(e, c): sum(f["emploi"] == e and f["controle"] == c for f in found)
              for e in ("preposition", "pronom_objet") for c in ("ok", "hors_cours")}
    print(f"{len(found)} formes relevées : {counts} ; refus : {refused or 'aucun'} → {OUTPUT.name}")
    print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(sys.argv[1:]))
