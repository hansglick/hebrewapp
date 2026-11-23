"""Les questions des mots interrogatifs du nouveau modèle de données (cf. demande explicite du user, 2026-11-17),
pour les leçons qui n'en ont pas encore (0.31 → 0.48) : en un seul appel Sol par leçon, pour chaque affirmation du
cours, 0 à 3 questions qui l'ont pour réponse, chacune avec son indice français, son mot interrogatif (avec sa
préposition, sans le nom qui suit) et sa cible (le groupe de mots de l'affirmation qui répond). Ce passage réunit
les trois anciens (build_revision_questions, build_revision_agreement_questions, build_revision_question_targets),
avec les mêmes règles : question naturelle, au plus une question d'accord (איזה / איזו / אילו + nom), personne miroir.

Le code vérifie chaque question (terminée par « ? », mot interrogatif autorisé et présent dans la question, cible
recopiée de l'affirmation, pas de « qui ? » sur un pronom, personne miroir) ; les affirmations dont une question est
refusée sont redemandées une fois avec la raison, puis la question refusée est écartée et signalée.

Résultat : data/interrogative_questions.json, {identifiant de phrase: [{"text", "questions": [{"hint", "question",
"interrogatif", "cible"}]}]} ; les leçons données remplacent les leurs. revision_questions.json (leçons ≤ 0.30, tâche
Question actuelle) n'est pas modifié. Avec --dry : le prompt, un message et les chiffres, sans appel.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.build_interrogative_questions 0.31-0.48 [--dry]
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
from scripts.build_revision_phrase_analysis import split_utterances
from scripts.build_revision_question_targets import in_sentence, mirror_problem, words
from scripts.build_revision_questions import INTERROGATIVES, PRONOUNS
from scripts.build_sentence_details import PERSON_OF
from scripts.revision_scope import order, position

OUTPUT = DATA_DIR / "interrogative_questions.json"
PARALLEL = 8
PRICE_IN, PRICE_OUT = 2 / 1e6, 10 / 1e6  # $ par jeton (gpt-6.1-sol)
NIQQUD = re.compile(r"[֑-ׇ]")
BASES = {"מה", "מי", "איפה", "מאיפה", "לאן", "למה", "מתי", "כמה", "איך", "איזה", "איזו", "אילו"}
# Un groupe interrogatif : prépositions éventuelles (séparées ou collées : ב, ל, מ, ו) puis le mot interrogatif.
INTERROGATIVE = re.compile(r"^(?:(?:עם|על|את|של|אל|אצל|בשביל|על יד|ליד|בן|בת|בני|בנות|לפני|אחרי|בגלל|עד) )*"
                           r"[ובלמ]{0,2}(?:" + "|".join(sorted(BASES, key=len, reverse=True)) + ")$")

AGREEMENT = re.compile(r"(איזו|אילו)$")
AGE = re.compile(r"^(?:בת|בני|בנות) כמה$")


def interrogative_element(group: str) -> str:
    """L'élément « mot interrogatif » d'un groupe interrogatif (cf. demande explicite du user) : la préposition et le
    mot interrogatif, sans le nom qui suit (« באיזו עיר » → « באיזו »), les formes accordées réunies sous la forme
    masculine singulière (« באיזו » → « באיזה », « בני כמה » → « בן כמה »)."""
    kept = []
    for token in " ".join(NIQQUD.sub("", group).split()).split():
        kept.append(token)
        if token in BASES or re.sub(r"^[ובלמ]{1,2}", "", token) in BASES:
            break
    element = AGREEMENT.sub("איזה", " ".join(kept))
    return "בן כמה" if AGE.match(element) else element


PROMPT = """Tu es professeur d'hébreu pour des francophones débutants. Exercice : l'élève voit une phrase hébraïque
(la réponse) où un groupe de mots est surligné (la cible), avec un indice en français, et doit poser à voix haute la
question qui demande justement cette information, la phrase en étant la réponse naturelle.
Ex. « אני גרה בתל אביב. », cible « בתל אביב », indice « où ? » → « איפה את גרה? ».

Pour chaque phrase numérotée, propose de 0 à 3 questions. La qualité prime sur la quantité : ne propose une question
que si un locuteur natif pourrait vraiment la poser dans une conversation et que la phrase y répondrait naturellement
et complètement ; sinon, aucune question (liste vide), c'est un résultat normal.
- Chaque question porte sur une information différente de la phrase (lieu, personne, objet, provenance, destination,
  raison, moment, quantité, manière…).
- Elle commence par un mot interrogatif de la liste autorisée, éventuellement précédé d'une préposition (עם מי,
  למי, במה, על מה, מאיפה…) ; jamais de question fermée (oui / non).
- Elle reprend le verbe, le vocabulaire et les autres éléments de la phrase ; seule l'information demandée est
  remplacée par le mot interrogatif : « הוא קורא ספר בכיתה. » → « איפה הוא קורא ספר? » (et non « איפה הוא? »).
  Adapte la personne : la phrase dit « je » ou « nous », la question dit « tu » ou « vous ».
- Jamais « qui ? » (מי) sur un sujet qui n'est qu'un pronom personnel (הוא, היא, אני…) : seulement sur une personne
  nommée (« דוד שומע מוזיקה. » → « מי שומע מוזיקה? »).
- De même, pas de question dont la cible n'est qu'un pronom, personnel ou décliné (אותו, ממנה, לי, מהם…) : la
  réponse « lui » ou « elle » n'a pas de sens hors contexte (« היא בוחרת אותו. » → pas « מה היא בוחרת? »).
- Au plus une question avec accord : איזה (masculin singulier), איזו (féminin singulier) ou אילו (pluriel) suivi
  du nom interrogé, accordé avec lui, précédé si besoin de sa préposition (« באיזו עיר », « לאיזה בית »), et
  seulement si la phrase précise ce nom (« אני קורא את הספר החדש » → « איזה ספר אתה קורא? »).
- En hébreu correct, sans nikkoud, terminée par « ? ».
- Aucune question pour une phrase qui est déjà une question, une salutation, une exclamation, un titre, un simple
  groupe nominal sans verbe ni prédicat, ou dont toute question serait artificielle.
Pour chaque question, donne :
- interrogatif : le mot interrogatif avec sa préposition, tel qu'il est écrit dans la question, SANS le nom qui suit
  (« מאיפה », « עם מי », « באיזו » pour « באיזו עיר », « כמה » pour « כמה ילדים ») ;
- hint : le groupe interrogatif en français, court, en minuscules, terminé par « ? » (« où ? », « avec qui ? »,
  « dans quelle ville ? ») ; מה seul se traduit toujours « quoi ? » ;
- cible : le ou les mots de la phrase qui répondent à la question, recopiés EXACTEMENT (mêmes lettres, sans la
  ponctuation autour), d'un seul tenant, avec les préfixes collés et les prépositions qui font partie de
  l'information (« למי דוד כותב? » → « לחנה » ; « מאיפה אתה? » → « מתל אביב »), sans le verbe ni le sujet sauf
  s'ils sont eux-mêmes demandés ; deux morceaux seulement pour une question double (« איפה … ואיפה … »).

Mots interrogatifs autorisés :
{interrogatives}"""


class Question(BaseModel):
    question: str = Field(description="La question en hébreu, sans nikkoud, terminée par « ? »")
    interrogatif: str = Field(description="Le mot interrogatif avec sa préposition, sans le nom qui suit")
    hint: str
    cible: list[str] = Field(description="Les morceaux de la phrase qui répondent : un seul, deux pour une question "
                                         "double")


class Phrase(BaseModel):
    numero: int
    questions: list[Question]


class Lesson(BaseModel):
    phrases: list[Phrase]


def affirmations(code: str) -> list[dict]:
    """Les énoncés de la leçon qui ne sont pas des questions, avec l'identifiant de leur phrase."""
    found = []
    for i, p in enumerate(get_dataset("phrase")[code]):
        for text in split_utterances(NIQQUD.sub("", p["hebrew"])):
            if not text.rstrip().endswith("?"):
                found.append({"id": f"{code}:{i}", "text": text})
    return found


def problem(text: str, q: Question) -> str:
    """La raison du refus de la question q pour l'affirmation text, ou ""."""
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
    if mirror := mirror_problem(text, question):
        return mirror
    return ""


def message(items: list[dict]) -> str:
    return "\n".join(f"{n}. {u['text']}" for n, u in enumerate(items, 1))


async def ask(client, limit, usage, items: list[dict], extra: str = "") -> dict[int, list[Question]]:
    prompt = PROMPT.format(interrogatives="\n".join(f"- {he} : {fr}" for _, he, fr in INTERROGATIVES))
    async with limit:
        response = await client.responses.parse(
            model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
            input=[{"role": "system", "content": prompt}, {"role": "user", "content": message(items) + extra}],
            text_format=Lesson)
    usage[0] += response.usage.input_tokens
    usage[1] += response.usage.output_tokens
    return {p.numero: p.questions for p in response.output_parsed.phrases if 1 <= p.numero <= len(items)}


def store(q: Question) -> dict:
    hint = "quoi ?" if q.interrogatif.strip() == "מה" else q.hint.strip()
    return {"hint": hint, "question": NIQQUD.sub("", q.question).strip(),
            "interrogatif": " ".join(NIQQUD.sub("", q.interrogatif).split()),
            "cible": [" ".join(words(piece)) for piece in q.cible]}


async def lesson(client, limit, usage, code: str) -> dict[str, list[dict]]:
    items = affirmations(code)
    found = await ask(client, limit, usage, items)
    kept: dict[int, list[dict]] = {}
    retry: list[tuple[int, list[str]]] = []
    for n in range(1, len(items) + 1):
        good, reasons = [], []
        for q in found.get(n, []):
            (reasons.append(reason) if (reason := problem(items[n - 1]["text"], q)) else good.append(store(q)))
        kept[n] = good
        if reasons:
            retry.append((n, reasons))
    dropped = []
    if retry:
        sub = [items[n - 1] for n, _ in retry]
        extra = ("\n\nRéponses précédentes refusées :\n" +
                 "\n".join(f"{k}. {' ; '.join(r)}" for k, (_, r) in enumerate(retry, 1)) +
                 "\nRedonne toutes les questions de ces phrases.")
        again = await ask(client, limit, usage, sub, extra)
        for k, (n, reasons) in enumerate(retry, 1):
            good, still = [], []
            for q in again.get(k, []):
                (still.append(reason) if (reason := problem(items[n - 1]["text"], q)) else good.append(store(q)))
            kept[n] = good
            dropped += [f"{items[n - 1]['id']} : {r}" for r in still]
    result: dict[str, list[dict]] = {}
    for n, u in enumerate(items, 1):
        result.setdefault(u["id"], []).append({"text": u["text"], "questions": kept[n]})
    print(f"{code} : {len(items)} affirmations, {sum(len(v) for v in kept.values())} questions, "
          f"{len(retry)} redemandées, {len(dropped)} écartées", flush=True)
    for d in dropped:
        print("   -", d)
    return result


def lessons(args: list[str]) -> list[str]:
    codes = []
    for arg in args:
        if not arg.startswith("--"):
            first, _, last = arg.partition("-")
            codes += order()[position(first):position(last or first) + 1]
    return sorted(set(codes), key=position)


async def main(args: list[str]) -> None:
    codes = lessons(args)
    counts = {c: len(affirmations(c)) for c in codes}
    print(f"{len(codes)} leçons, {sum(counts.values())} affirmations", flush=True)
    if "--dry" in args:
        print(PROMPT.format(interrogatives="\n".join(f"- {he} : {fr}" for _, he, fr in INTERROGATIVES)))
        print("\n----- message (début de la leçon " + codes[0] + ") -----\n")
        print(message(affirmations(codes[0])[:6]))
        return
    client, limit, usage = AsyncOpenAI(api_key=OPENAI_API_KEY), asyncio.Semaphore(PARALLEL), [0, 0]
    results = await asyncio.gather(*(lesson(client, limit, usage, c) for c in codes))
    data = json.loads(OUTPUT.read_text(encoding="utf-8")) if OUTPUT.exists() else {}
    data = {k: v for k, v in data.items() if k.split(":")[0] not in codes}
    for found in results:
        data.update(found)
    data = dict(sorted(data.items(), key=lambda kv: (position(kv[0].split(":")[0]), int(kv[0].split(":")[1]))))
    OUTPUT.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{sum(len(u['questions']) for v in data.values() for u in v)} questions → {OUTPUT.name}")
    print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(sys.argv[1:]))
