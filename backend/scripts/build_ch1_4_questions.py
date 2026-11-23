"""Les questions des chapitres 1 à 4 (cf. demande explicite du user, 2026-11-21) : pour chaque affirmation du cours,
les mots cibles et la question qui permet de les trouver, puis une vérification que la question sonne naturellement.
Les affirmations de plus de MAX_WORDS mots sont écartées (demande du user : « écarte les phrases trop longues »).

1. Génération : mêmes règles et mêmes contrôles que pour 0.31 → 0.48 (prompt et contrôles de
   scripts.build_interrogative_questions : question naturelle, cible recopiée de la phrase, pas de cible qui ne soit
   qu'un pronom, personne miroir, au plus une question d'accord), avec en plus les interrogatifs nouveaux des
   chapitres 1 à 4 (data/interrogative_card.json : אצל מי, על שם מי, לפני / אחרי / בעוד / בתוך כמה, מהו) ; un appel
   par lot de BATCH affirmations ; une affirmation dont une question est refusée est redemandée une fois.
2. Vérification : Sol relit chaque question avec sa phrase-réponse, sa cible et son indice (un appel par lot de
   JUDGE_BATCH questions) et juge si un natif la poserait ainsi et si la phrase y répond naturellement et
   complètement ; une question jugée artificielle est écartée, avec la raison.

Les heures écrites entre parenthèses (בשמונה ורבע (20:15)) sont retirées des affirmations avant tout.

Écrit data/ch1_4_questions.json : {phrase: [{"text", "questions": [{"hint" (le mot interrogatif en français),
"question", "traduction" (la question en français), "interrogatif", "element" (interrogatif:…), "cible",
"cible_fr"}], "ecartees": [{"question", "cible", "raison"}]}]} ; les leçons données remplacent les leurs.
interrogative_questions.json et revision_questions.json ne sont pas modifiés. Avec --dry : les prompts, un message et les chiffres, sans appel.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.build_ch1_4_questions [1.23,3.03 | tout] [--dry]
"""

import asyncio
import json
import re
import sys

from openai import AsyncOpenAI
from pydantic import BaseModel

from app.config import DATA_DIR, OPENAI_API_KEY
from app.revision_agent.config import EVALUATOR
from scripts import build_interrogative_questions as base
from scripts.build_interrogative_questions import NIQQUD, PRICE_IN, PRICE_OUT, affirmations, interrogative_element
from scripts.build_revision_question_targets import in_sentence, mirror_problem, words
from scripts.build_revision_questions import INTERROGATIVES, PRONOUNS
from scripts.build_sentence_details import PERSON_OF
from scripts.revision_scope import order, position

OUTPUT = DATA_DIR / "ch1_4_questions.json"
CHAPTERS = ("1", "2", "3", "4")
MAX_WORDS = 10
BATCH = 20
JUDGE_BATCH = 30
PARALLEL = 8
NEW = [("אצל מי", "chez qui ?"), ("על שם מי", "au nom de qui ?"), ("לפני כמה", "il y a combien (de temps) ?"),
       ("אחרי כמה", "au bout de combien (de temps) ?"), ("בעוד כמה", "dans combien de temps ?"),
       ("בתוך כמה", "en combien de temps ?"), ("מהו / מהי / מהם / מהן", "quel est ? quels sont ?")]
BASES = base.BASES | {"מהו", "מהי", "מהם", "מהן"}
INTERROGATIVE = re.compile(r"^(?:(?:עם|על|את|של|אל|אצל|בשביל|על יד|ליד|בן|בת|בני|בנות|לפני|אחרי|בגלל|עד|בעוד|בתוך|"
                           r"על שם) )*[ובלמ]{0,2}(?:" + "|".join(sorted(BASES, key=len, reverse=True)) + ")$")

TRANSLATIONS = """

Pour chaque question, donne aussi :
- traduction : la traduction française naturelle de la question (« Qui Noa veut-elle inviter ? ») ;
- cible_fr : la traduction française de la cible, telle qu'elle répond à la question (« Tali et Shira »)."""
PARENTHESES = re.compile(r"\s*\([^)]*\)")  # les heures écrites en chiffres : בשמונה ורבע (20:15)

JUDGE = """Tu es un locuteur natif d'hébreu israélien et professeur pour des francophones. Pour chaque cas numéroté, \
on te donne une phrase (la réponse), une question qui doit l'avoir pour réponse, la cible (les mots de la phrase qui \
répondent) et l'indice français donné à l'élève. Juge :
- naturelle : true si un Israélien poserait vraiment cette question ainsi dans une conversation (hébreu correct, \
ordre des mots et registre naturels, personne adaptée : la phrase dit « je », la question dit « tu ») ET si la phrase \
y répond naturellement et complètement, la cible étant bien l'information demandée ; false si la question est \
artificielle, maladroite, ambiguë, si elle demande autre chose que la cible, ou si la phrase n'y répond pas \
vraiment ; false aussi pour une question trop vague pour avoir un sens hors du dialogue, qui ne reprend presque rien \
de la phrase (מה יש? pour יש יתרונות וחסרונות ; מה קשה לו? pour קשה לו להפסיק) ;
- raison : pour false, la raison en quelques mots ; sinon vide."""


class Question(base.Question):
    traduction: str
    cible_fr: str


class Phrase(BaseModel):
    numero: int
    questions: list[Question]


class Lesson(BaseModel):
    phrases: list[Phrase]


def store(q: Question) -> dict:
    """La question gardée (format de interrogative_questions.json), avec ses traductions et son élément."""
    stored = base.store(q)
    element = re.sub(r"(^|\s)מה[יםן](\s|$)", r"\1מהו\2", interrogative_element(stored["interrogatif"]))  # accords
    return {**stored, "traduction": q.traduction.strip(), "cible_fr": q.cible_fr.strip(),
            "element": "interrogatif:" + element}


class Verdict(BaseModel):
    numero: int
    naturelle: bool
    raison: str


class Verdicts(BaseModel):
    cas: list[Verdict]


def problem(text: str, q: Question) -> str:
    """Les contrôles de scripts.build_interrogative_questions.problem, avec les interrogatifs nouveaux."""
    question = NIQQUD.sub("", q.question).strip()
    group = " ".join(NIQQUD.sub("", q.interrogatif).split())
    if not question.endswith("?"):
        return f"« {question} » doit se terminer par « ? »"
    if not INTERROGATIVE.match(group):
        return f"« {group} » n'est pas un mot interrogatif autorisé (avec sa préposition, sans le nom qui suit)"
    if group not in question:
        return f"le mot interrogatif « {group} » n'est pas écrit tel quel dans « {question} »"
    if not 1 <= len(q.cible) <= 2 or not all(in_sentence(piece, text) for piece in q.cible):
        return f"la cible {q.cible} de « {question} » n'est pas recopiée de la phrase d'un seul tenant"
    pieces = [words(piece) for piece in q.cible]
    if any(len(w) == 1 and (w[0] in PRONOUNS or w[0] in PERSON_OF) for w in pieces):
        return f"la cible {q.cible} de « {question} » n'est qu'un pronom"
    first = text.replace(",", " ").split()[:1]
    if group == "מי" and first and first[0] in PRONOUNS:
        return f"« {question} » : pas de « qui ? » sur un sujet qui n'est qu'un pronom"
    return mirror_problem(text, question) or ""


def generation_prompt() -> str:
    allowed = [(he, fr) for _, he, fr in INTERROGATIVES] + NEW
    return base.PROMPT.format(interrogatives="\n".join(f"- {he} : {fr}" for he, fr in allowed)) + TRANSLATIONS


async def generate(client, limit, usage, items: list[dict], extra: str = "") -> dict[int, list[Question]]:
    async with limit:
        response = await client.responses.parse(
            model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
            input=[{"role": "system", "content": generation_prompt()},
                   {"role": "user", "content": base.message(items) + extra}], text_format=Lesson)
    usage[0] += response.usage.input_tokens
    usage[1] += response.usage.output_tokens
    return {p.numero: p.questions for p in response.output_parsed.phrases if 1 <= p.numero <= len(items)}


async def chunk(client, limit, usage, items: list[dict], dropped: list) -> list[list[dict]]:
    found = await generate(client, limit, usage, items)
    kept, retry = {}, []
    for n in range(1, len(items) + 1):
        good, reasons = [], []
        for q in found.get(n, []):
            (reasons.append(reason) if (reason := problem(items[n - 1]["text"], q)) else good.append(store(q)))
        kept[n] = good
        if reasons:
            retry.append((n, reasons))
    if retry:
        extra = ("\n\nRéponses précédentes refusées :\n" +
                 "\n".join(f"{k}. {' ; '.join(r)}" for k, (_, r) in enumerate(retry, 1)) +
                 "\nRedonne toutes les questions de ces phrases.")
        again = await generate(client, limit, usage, [items[n - 1] for n, _ in retry], extra)
        for k, (n, _) in enumerate(retry, 1):
            good = []
            for q in again.get(k, []):
                if reason := problem(items[n - 1]["text"], q):
                    dropped.append(f"{items[n - 1]['id']} : {reason}")
                else:
                    good.append(store(q))
            kept[n] = good
    return [kept[n] for n in range(1, len(items) + 1)]


def judge_message(cases: list[tuple[str, dict]]) -> str:
    return "\n".join(f"{n}. phrase : {text}\n   question : {q['question']}\n   cible : {' … '.join(q['cible'])}\n"
                     f"   indice : {q['hint']}" for n, (text, q) in enumerate(cases, 1))


async def judge(client, limit, usage, cases: list[tuple[str, dict]]) -> dict[int, Verdict]:
    async with limit:
        response = await client.responses.parse(
            model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
            input=[{"role": "system", "content": JUDGE}, {"role": "user", "content": judge_message(cases)}],
            text_format=Verdicts)
    usage[0] += response.usage.input_tokens
    usage[1] += response.usage.output_tokens
    return {v.numero: v for v in response.output_parsed.cas}


def kept_affirmations(codes: list[str]) -> tuple[list[dict], int]:
    found, too_long = [], 0
    for code in codes:
        for u in affirmations(code):
            u = {**u, "text": PARENTHESES.sub("", u["text"]).strip()}
            if len(u["text"].split()) > MAX_WORDS:
                too_long += 1
            else:
                found.append(u)
    return found, too_long


async def main(args: list[str]) -> None:
    course = [c for c in order() if c.split(".")[0] in CHAPTERS]
    chosen = [a for a in args if not a.startswith("--")]
    codes = course if not chosen or chosen[0] == "tout" else sorted(chosen[0].split(","), key=position)
    items, too_long = kept_affirmations(codes)
    chunks = [items[i:i + BATCH] for i in range(0, len(items), BATCH)]
    print(f"{len(codes)} leçons, {len(items)} affirmations gardées, {too_long} de plus de {MAX_WORDS} mots "
          f"écartées ; {len(chunks)} appels de génération", flush=True)
    if "--dry" in args:
        print(f"\n===== génération =====\n{generation_prompt()}\n\n===== vérification =====\n{JUDGE}\n\n"
              f"----- message -----\n{base.message(chunks[0][:6])}")
        return
    client, limit, usage, dropped = AsyncOpenAI(api_key=OPENAI_API_KEY), asyncio.Semaphore(PARALLEL), [0, 0], []
    generated = [qs for result in await asyncio.gather(*(chunk(client, limit, usage, c, dropped) for c in chunks))
                 for qs in result]
    cases = [(u["text"], q, i) for i, (u, qs) in enumerate(zip(items, generated)) for q in qs]
    batches = [cases[i:i + JUDGE_BATCH] for i in range(0, len(cases), JUDGE_BATCH)]
    verdicts = await asyncio.gather(*(judge(client, limit, usage, [(t, q) for t, q, _ in b]) for b in batches))
    kept = [[] for _ in items]
    rejected = [[] for _ in items]
    unjudged = 0
    for b, found in zip(batches, verdicts):
        for n, (_, q, i) in enumerate(b, 1):
            v = found.get(n)
            if v is None:
                unjudged += 1
                kept[i].append({**q, "verification": "non jugée"})
            elif v.naturelle:
                kept[i].append(q)
            else:
                rejected[i].append({"question": q["question"], "cible": q["cible"], "raison": v.raison.strip()})
    data = json.loads(OUTPUT.read_text(encoding="utf-8")) if OUTPUT.exists() else {}
    data = {k: v for k, v in data.items() if k.split(":")[0] not in codes}
    for u, qs, out in zip(items, kept, rejected):
        data.setdefault(u["id"], []).append({"text": u["text"], "questions": qs, "ecartees": out})
    data = dict(sorted(data.items(), key=lambda kv: (position(kv[0].split(":")[0]), int(kv[0].split(":")[1]))))
    OUTPUT.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(cases)} questions générées ({len(dropped)} refusées par les contrôles) ; vérification : "
          f"{sum(map(len, kept))} gardées, {sum(map(len, rejected))} jugées artificielles, {unjudged} non jugées ; "
          f"{sum(not qs for qs in kept)} affirmations sans question → {OUTPUT.name}")
    for d in dropped:
        print("   -", d)
    print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(sys.argv[1:]))
