"""Relevé des mots interrogatifs des questions des chapitres 1 à 4 (cf. demande explicite du user, 2026-11-21 : seules
les phrases qui se terminent par un point d'interrogation ; le repérage est confié à Sol, car un interrogatif peut
tenir en plusieurs mots — בשביל מה, באיזו שעה — et le code ne connaît que ceux du chapitre 0).

1. Sol (un appel par lot de BATCH phrases, avec leur traduction) relève, dans chaque question, l'expression
   interrogative complète, préposition comprise, et la rattache à l'un des 28 éléments « mot interrogatif » de
   data/elements.json, ou la note comme nouvelle (forme de base + traduction). Une question oui/non a une liste vide.
2. Le code contrôle : l'expression est dans la phrase (au ו collé près) ; pour un élément connu, l'expression est
   bien cet élément (aux accords près : איזו / אילו → איזה, בת / בני → בן) ; une liste vide ne cache pas un
   interrogatif simple (מה, מי, איפה…). Une phrase en faute est redemandée une fois avec la raison du refus ; un
   relevé encore en faute est écarté, une liste vide encore suspecte est gardée et notée « à vérifier ».

Écrit dans data/ch1_4_interrogatives.json : {phrase: {"he", "fr", "interrogatifs": [{"expression", "element",
"nouveau", "traduction"}], "controle"}} ; les leçons données remplacent les leurs. Avec --dry : le prompt, un message
et les chiffres, sans appel.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.build_ch1_4_interrogatives [1.21,2.05 | tout] [--dry]
"""

import asyncio
import json
import sys

from openai import AsyncOpenAI
from pydantic import BaseModel

from app.config import DATA_DIR, OPENAI_API_KEY
from app.revision_agent.config import EVALUATOR
from scripts.build_ch1_declensions import BATCH, NIQQUD, PARALLEL, PHRASES, PRICE_IN, PRICE_OUT, QUOTES, WORD

ELEMENTS = DATA_DIR / "elements.json"
OUTPUT = DATA_DIR / "ch1_4_interrogatives.json"
CHAPTERS = ("1", "2", "3", "4")
# Les formes d'accord ramenées à la forme de l'élément.
AGREEMENT = {"איזו": "איזה", "אילו": "איזה", "בת": "בן", "בני": "בן", "בנות": "בן"}
# Les interrogatifs simples qu'une question « sans interrogatif » ne devrait pas contenir.
SIMPLE = {"מה", "מי", "איפה", "לאן", "מאיפה", "איך", "למה", "מתי", "כמה", "איזה", "איזו", "אילו", "למי", "ממי",
          "ממה", "במה"}

PROMPT = """Tu analyses des questions d'hébreu moderne d'un cours pour francophones. Pour chaque phrase numérotée, on \
te donne l'hébreu et sa traduction française. Relève les mots interrogatifs des parties interrogatives de la phrase \
(une phrase peut commencer par une affirmation : מה השעה? יש לי פגישה… — seul מה est relevé). Pour chacun :
- expression : l'expression interrogative complète telle qu'elle est écrite dans la phrase, sans nikkoud, sans le ו \
collé devant, avec sa préposition (עם מי, בשביל מה, על מה, באיזו) ; un interrogatif suivi d'un nom qui forme avec lui \
une question figée (כמה זמן, באיזו שעה, מה קרה) : seulement l'interrogatif et sa préposition (כמה, באיזו), sauf si \
l'expression figée est déjà un élément de la liste (בן כמה) ;
- element : l'élément de la liste ci-dessous auquel l'expression correspond, recopié exactement (איזו et אילו → \
איזה ; באיזו → באיזה ; בת כמה → בן כמה) ; si aucun élément ne correspond, la forme de base de l'expression \
(masculin singulier, sans ו) ;
- nouveau : false si element est dans la liste, true sinon ;
- traduction : la traduction française de l'élément, comme dans la liste (« avec qui ? ») ; pour un nouveau, une \
traduction courte du même style.

Une question oui/non sans mot interrogatif (ראית את אחותי? אתה בא?) a une liste vide. Un mot interrogatif employé \
sans valeur de question (מה ש…, כמה = quelques, מה exclamatif dans une phrase qui n'est pas une question) n'est pas \
relevé. Un interrogatif qui apparaît deux fois est relevé deux fois. Écris l'hébreu sans nikkoud.

Les éléments connus (élément : traduction) :
"""


class Interrogative(BaseModel):
    expression: str
    element: str
    nouveau: bool
    traduction: str


class Sentence(BaseModel):
    numero: int
    interrogatifs: list[Interrogative]


class Answer(BaseModel):
    phrases: list[Sentence]


def known() -> dict[str, str]:
    """Les éléments « mot interrogatif » : {forme de l'élément: traduction}."""
    data = json.loads(ELEMENTS.read_text(encoding="utf-8"))
    return {e["he"]: e["fr"] for e in data.values() if e.get("type") == "interrogatif"}


def lesson_key(code: str) -> tuple[int, int]:
    chapter, lesson = code.split(".")
    return int(chapter), int(lesson)


def questions(lessons: list[str]) -> dict[str, dict]:
    data = json.loads(PHRASES.read_text(encoding="utf-8"))
    return {f"{code}:{i}": {"he": p["hebrew"], "fr": p["french"]}
            for code in lessons for i, p in enumerate(data.get(code, []))
            if p["hebrew"].strip().rstrip(QUOTES + " ").endswith("?")}


def words(text: str) -> list[str]:
    return [w.strip(QUOTES) for w in WORD.findall(NIQQUD.sub("", text))]


def bare(word: str) -> str:
    return word[1:] if word.startswith("ו") and len(word) > 2 else word


def in_sentence(expression: str, text: str) -> bool:
    """Les mots de l'expression se suivent dans la phrase (le premier peut porter un ו collé)."""
    target, found = words(expression), words(text)
    return bool(target) and any(
        [bare(found[i])] + found[i + 1:i + len(target)] == [bare(target[0])] + target[1:]
        for i in range(len(found) - len(target) + 1))


def as_element(word: str) -> str:
    """איזו → איזה, באיזו → באיזה, לאילו → לאיזה : l'accord, préposition collée comprise."""
    for prefix in ("", "ב", "ל", "מ"):
        rest = word[len(prefix):]
        if word.startswith(prefix) and rest in AGREEMENT:
            return prefix + AGREEMENT[rest]
    return word


def problem(item: Interrogative, text: str, elements: dict) -> str:
    if not in_sentence(item.expression, text):
        return f"{item.expression} n'est pas dans la phrase"
    if item.nouveau:
        return ""
    if item.element not in elements:
        return f"{item.element} n'est pas dans la liste (mets nouveau à true)"
    found = words(item.expression)
    normalized = " ".join(as_element(w) for w in [bare(found[0])] + found[1:])
    if normalized != item.element:
        return f"{item.expression} n'est pas l'élément {item.element}"
    return ""


def suspicious(text: str) -> str:
    """Un interrogatif simple dans une question relevée sans interrogatif."""
    return next((w for w in map(bare, words(text)) if w in SIMPLE), "")


def clean(item: Interrogative, elements: dict) -> Interrogative:
    item = item.model_copy(update={k: NIQQUD.sub("", getattr(item, k)).strip() for k in ("expression", "element")})
    if item.nouveau and item.element in elements:
        item = item.model_copy(update={"nouveau": False, "traduction": elements[item.element]})
    return item


def prompt(elements: dict) -> str:
    return PROMPT + "\n".join(f"- {he} : {fr}" for he, fr in elements.items())


def message(items: list[tuple[str, dict]], note: str = "") -> str:
    return "\n".join(f"{n}. {p['he']}\n   ({p['fr']})" for n, (_, p) in enumerate(items, 1)) + note


async def ask(client, limit, usage, system: str, items, note: str = "") -> Answer:
    async with limit:
        response = await client.responses.parse(
            model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
            input=[{"role": "system", "content": system}, {"role": "user", "content": message(items, note)}],
            text_format=Answer)
    usage[0] += response.usage.input_tokens
    usage[1] += response.usage.output_tokens
    return response.output_parsed


async def batch(client, limit, usage, system, items, elements, results, refused) -> None:
    todo, note = items, ""
    for attempt in range(2):
        answer = await ask(client, limit, usage, system, todo, note)
        found = {s.numero: [clean(x, elements) for x in s.interrogatifs] for s in answer.phrases}
        problems = {}
        for n, (pid, p) in enumerate(todo, 1):
            listed = found.get(n, [])
            faults = [problem(x, p["he"], elements) for x in listed]
            empty = "" if listed else suspicious(p["he"])
            if n not in found:
                problems[pid] = "phrase manquante"
            elif any(faults):
                problems[pid] = " ; ".join(x for x in faults if x)
            elif empty:
                problems[pid] = f"aucun interrogatif relevé, alors que la phrase contient {empty}"
            if pid not in problems or attempt:
                status = "à vérifier" if empty and n in found else "ok"
                results[pid] = {**p, "interrogatifs": [x.model_dump() for x, f in zip(listed, faults) if not f],
                                "controle": status}
        todo = [(pid, p) for pid, p in todo if pid in problems]
        if not todo:
            return
        note = "\n\nTa réponse précédente a été refusée pour : " + " ; ".join(
            f"phrase {n} ({problems[pid]})" for n, (pid, _) in enumerate(todo, 1)) + \
            ". Recopie l'expression comme dans la phrase, sans le ו collé ; si le mot n'a pas valeur de question, " \
            "laisse la liste vide."
    refused += [f"{pid} : {problems[pid]}" for pid, _ in todo]


def summary(results: dict) -> None:
    first, counts = {}, {}
    for pid in sorted(results, key=lambda k: (lesson_key(k.split(":")[0]), int(k.split(":")[1]))):
        for x in results[pid]["interrogatifs"]:
            key = (x["element"], x["nouveau"], x["traduction"])
            counts[key] = counts.get(key, 0) + 1
            first.setdefault(key, pid)
    for (element, new, fr), count in sorted(counts.items(), key=lambda kv: (kv[0][1], -kv[1])):
        print(f"  {'NOUVEAU ' if new else ''}{element} ({fr}) : {count} fois, d'abord en {first[(element, new, fr)]}")


async def main(args: list[str]) -> None:
    data = json.loads(PHRASES.read_text(encoding="utf-8"))
    course = sorted((c for c in data if c.split(".")[0] in CHAPTERS), key=lesson_key)
    chosen = [a for a in args if not a.startswith("--")]
    lessons = course if not chosen or chosen[0] == "tout" else chosen[0].split(",")
    items, elements = list(questions(lessons).items()), known()
    system = prompt(elements)
    batches = [items[i:i + BATCH] for i in range(0, len(items), BATCH)]
    print(f"{len(lessons)} leçons, {len(items)} questions, {len(batches)} appels ; {len(elements)} éléments connus",
          flush=True)
    if "--dry" in args:
        print(f"\n===== prompt =====\n{system}\n\n----- message -----\n{message(batches[0])}")
        return
    client, limit, usage, results, refused = AsyncOpenAI(api_key=OPENAI_API_KEY), asyncio.Semaphore(PARALLEL), \
        [0, 0], {}, []
    await asyncio.gather(*(batch(client, limit, usage, system, b, elements, results, refused) for b in batches))
    previous = json.loads(OUTPUT.read_text(encoding="utf-8")) if OUTPUT.exists() else {}
    kept = {k: v for k, v in previous.items() if k.split(":")[0] not in lessons}
    merged = {**kept, **{pid: results[pid] for pid, _ in items if pid in results}}
    OUTPUT.write_text(json.dumps(merged, ensure_ascii=False, indent=1), encoding="utf-8")
    mine = {pid: results[pid] for pid, _ in items if pid in results}
    empty = sum(not r["interrogatifs"] for r in mine.values())
    check = [pid for pid, r in mine.items() if r["controle"] == "à vérifier"]
    print(f"{len(mine)} questions : {len(mine) - empty} avec interrogatif, {empty} sans ; à vérifier : "
          f"{check or 'aucune'} ; refus : {refused or 'aucun'} → {OUTPUT.name}")
    summary(mine)
    print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(sys.argv[1:]))
