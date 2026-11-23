"""Nikkoud et phonétique des fiches de conjugaison (cf. demande explicite du user, 2026-11-19) : chaque forme
hébraïque d'une fiche (les points et leurs exemples) reçoit « pointed » (tous ses nikkoud) et « phonetic » (la
prononciation, convention de phonetics.PHONETIC_CONVENTION), avec le prompt et le modèle de
scripts/build_reading_phonetics.py (Sol, un appel par fiche).

Le code vérifie chaque forme : sans ses nikkoud, la forme pointée est la forme d'origine ; la phonétique a autant de
mots que la forme. Les formes refusées sont redemandées une fois, puis laissées sans nikkoud ni phonétique.
« הם/הן למדו » est envoyé sans la barre (« הם הן למדו ») et la barre est remise dans le résultat.

Modifie data/element_cards.json : ajoute seulement les deux champs, rien n'est effacé ; les fiches déjà traitées
sont sautées. Avec --dry : les formes et le nombre d'appels, sans appel à Sol.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.build_card_phonetics [--dry]
"""

import asyncio
import json
import re
import sys

from openai import AsyncOpenAI

from app.config import DATA_DIR, OPENAI_API_KEY
from app.revision_agent.config import EVALUATOR
from scripts.build_reading_phonetics import PROMPT, Phrases, hebrew_words

CARDS = DATA_DIR / "element_cards.json"
PARALLEL = 8
PRICE_IN, PRICE_OUT = 2 / 1e6, 10 / 1e6  # $ par jeton (gpt-6.1-sol)
NIQQUD = re.compile(r"[֑-ׇ]")
HEBREW = re.compile(r"[א-ת]")


def plain(text: str) -> str:
    """La forme sans nikkoud ni ponctuation, pour comparer."""
    return " ".join(re.sub(r"[^א-ת\s\"'׳״]", " ", NIQQUD.sub("", text)).split())


def slots(card: dict) -> list[dict]:
    """Les objets de la fiche qui portent une forme hébraïque (clé « term » ou « he »)."""
    found = []
    for point in card["course"]["points"]:
        if HEBREW.search(point["term"]):
            found.append(point)
        found += point.get("examples", [])
    return found


def text_of(slot: dict) -> str:
    return slot.get("term") or slot["he"]


def sent(text: str) -> str:
    return text.replace("/", " ")


def restore(original: str, value: str) -> str:
    """Remet la barre « הם/הן » dans la forme pointée et dans la phonétique (les deux premiers mots)."""
    if "/" not in original:
        return value
    words = value.split()
    return " ".join([f"{words[0]}/{words[1]}"] + words[2:]) if len(words) > 1 else value


async def ask(client, limit, usage, texts: list[str]) -> dict[int, tuple[str, str]]:
    async with limit:
        response = await client.responses.parse(
            model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
            input=[{"role": "system", "content": PROMPT},
                   {"role": "user", "content": "\n".join(f"{n}. {sent(t)}" for n, t in enumerate(texts, 1))}],
            text_format=Phrases)
    usage[0] += response.usage.input_tokens
    usage[1] += response.usage.output_tokens
    accepted = {}
    for p in response.output_parsed.phrases:
        if not 1 <= p.number <= len(texts):
            continue
        original = texts[p.number - 1]
        # La forme pointée peut s'écrire sans les lettres de lecture de l'orthographe courante (בִּקַּשְׁתִּי pour
        # ביקשתי) : on compare sans ו ni י.
        same = plain(p.pointed) == plain(sent(original)) or \
            re.sub("[וי]", "", plain(p.pointed)) == re.sub("[וי]", "", plain(sent(original)))
        if same and len(p.phonetic.split()) == hebrew_words(sent(original)):
            accepted[p.number - 1] = (p.pointed.strip(), p.phonetic.strip().lower())
    return accepted


async def card_phonetics(client, limit, usage, key: str, card: dict, refused: list) -> None:
    targets = slots(card)
    texts = [text_of(s) for s in targets]
    accepted = await ask(client, limit, usage, texts)
    missing = [i for i in range(len(texts)) if i not in accepted]
    if missing:
        retry = await ask(client, limit, usage, [texts[i] for i in missing])
        accepted.update({missing[j]: value for j, value in retry.items()})
    for i, slot in enumerate(targets):
        if i in accepted:
            pointed, phonetic = accepted[i]
            slot["pointed"], slot["phonetic"] = restore(texts[i], pointed), restore(texts[i], phonetic)
        else:
            refused.append(f"{key} : {texts[i]}")


async def main(args: list[str]) -> None:
    cards = json.loads(CARDS.read_text(encoding="utf-8"))
    todo = {k: c for k, c in cards.items() if k.startswith("conjugaison:")
            and any("phonetic" not in s for s in slots(c))}
    print(f"{len(todo)} fiches, {sum(len(slots(c)) for c in todo.values())} formes", flush=True)
    if "--dry" in args:
        key = next(iter(todo), None)
        if key:
            print(PROMPT, "\n\n----- message -----\n")
            print("\n".join(f"{n}. {sent(text_of(s))}" for n, s in enumerate(slots(todo[key]), 1)))
        return
    client, limit, usage, refused = AsyncOpenAI(api_key=OPENAI_API_KEY), asyncio.Semaphore(PARALLEL), [0, 0], []
    await asyncio.gather(*(card_phonetics(client, limit, usage, k, c, refused) for k, c in todo.items()))
    CARDS.write_text(json.dumps(cards, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"refus : {refused or 'aucun'} → {CARDS.name}")
    print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(sys.argv[1:]))
