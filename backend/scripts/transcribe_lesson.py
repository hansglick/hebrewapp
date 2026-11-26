"""Verbatim d'une vidéo de cours (dialogue entre Itsik, le professeur, et Elie, le faux naïf), cf. demande explicite du
user, 2026-11-24 : les conseils pratiques (comme le repère « o–é » du présent paal) sont souvent donnés à l'oral.

1. gpt-transcribe transcrit l'audio (mp3 mono compressé, < 25 Mo), langues fr + he, avec un prompt de contexte ; il
   n'étiquette pas les voix. Résultat intermédiaire : <audio>.brut.txt (pas refait s'il existe déjà).
2. Sol découpe ce texte en répliques et attribue chacune à Itsik ou à Elie d'après le contenu ; le code vérifie que les
   répliques recopient le texte brut. Résultat : <audio>.dialogue.txt et <audio>.dialogue.json.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.transcribe_lesson <audio.mp3> [--brut-seul]
"""

import difflib
import json
import re
import sys
from pathlib import Path
from typing import Literal

from openai import OpenAI
from pydantic import BaseModel

from app.config import OPENAI_API_KEY
from app.revision_agent.config import EVALUATOR
from scripts.build_declension_simplified import PRICE_IN, PRICE_OUT

TRANSCRIBER = "gpt-transcribe"
MAX_BYTES = 25 * 1024 * 1024
MIN_SIMILARITY = 0.98
LOOP_WORDS, LOOP_MIN = 12, 20  # boucle : un groupe de 1 à 12 mots répété au moins 20 fois d'affilée
TIMEOUT = 600  # s par appel à OpenAI ; le SDK refait une tentative (max_retries=1) puis échoue

TRANSCRIBE_PROMPT = """Cours d'hébreu pour francophones, sous forme de dialogue entre deux intervenants : Itsik, le \
professeur, et Elie, qui joue l'élève faussement naïf. Ils parlent surtout français et passent souvent à l'hébreu pour \
citer des mots, des verbes conjugués et des phrases d'exemple. Les mots hébreux sont écrits en caractères hébreux, les \
mots français en caractères latins."""

ROLES_PROMPT = """On te donne la transcription brute, sans indication de locuteur, d'une vidéo de cours d'hébreu pour \
francophones : un dialogue entre Itsik, le professeur, qui explique la leçon, et Elie, qui joue l'élève faussement \
naïf (il pose des questions, reformule, se trompe exprès, demande des exemples). Découpe le texte en répliques \
successives et attribue chacune à Itsik ou à Elie, d'après le contenu et l'enchaînement. Recopie le texte exactement, \
mot pour mot, dans l'ordre, sans rien ajouter, retirer ni corriger : mises bout à bout, tes répliques redonnent \
tout le texte brut. Une réplique change dès que l'autre intervenant prend la parole, même pour un mot (« d'accord », \
« oui »)."""


class Turn(BaseModel):
    locuteur: Literal["Itsik", "Elie"]
    texte: str


class Dialogue(BaseModel):
    repliques: list[Turn]


def flat(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def find_loops(text: str) -> list[tuple[str, int, int]]:
    """Boucles de transcription (cf. leçon 1.30, « Ou quelqu'un. » répété 3 000 fois) : un groupe de 1 à LOOP_WORDS
    mots répété au moins LOOP_MIN fois d'affilée. Renvoie (groupe, répétitions, position du premier mot)."""
    words, loops, i = text.split(), [], 0
    while i < len(words):
        best = (0, 0)
        for k in range(1, LOOP_WORDS + 1):
            n = 1
            while words[i + n * k:i + (n + 1) * k] == words[i:i + k]:
                n += 1
            if n >= LOOP_MIN and n * k > best[0] * best[1]:
                best = (n, k)
        if best[0]:
            loops.append((" ".join(words[i:i + best[1]]), best[0], i))
            i += best[0] * best[1]
        else:
            i += 1
    return loops


def collapse_loops(text: str) -> str:
    """Le texte avec chaque boucle ramenée à une seule occurrence du groupe répété."""
    words, out, i = text.split(), [], 0
    starts = {start: (len(group.split()), n) for group, n, start in find_loops(text)}
    while i < len(words):
        if i in starts:
            k, n = starts[i]
            out += words[i:i + k]
            i += n * k
        else:
            out.append(words[i])
            i += 1
    return " ".join(out)


def call_transcriber(client: OpenAI, audio: Path) -> str:
    with audio.open("rb") as f:
        result = client.audio.transcriptions.create(model=TRANSCRIBER, file=f, languages=["fr", "he"],
                                                    prompt=TRANSCRIBE_PROMPT, response_format="json")
    print(f"transcription : {len(result.text.split())} mots ; usage : {getattr(result, 'usage', None)}")
    return result.text


def transcribe(client: OpenAI, audio: Path, raw: Path) -> str:
    """Garde-fous (demande du user, 2026-11-24) : une boucle déclenche une seconde transcription ; si elle boucle
    encore, la boucle est ramenée à une occurrence (original gardé dans <audio>.brut.boucle.txt). Les caractères
    illisibles (U+FFFD) sont retirés. Chaque garde-fou déclenché imprime une ligne « ALERTE : »."""
    if raw.exists():
        print(f"texte brut déjà présent : {raw}")
        text = raw.read_text(encoding="utf-8")
    else:
        if audio.stat().st_size > MAX_BYTES:
            sys.exit(f"{audio} dépasse 25 Mo : le recompresser")
        text = call_transcriber(client, audio)
        if find_loops(text):
            group, n, _ = find_loops(text)[0]
            print(f"ALERTE : transcription en boucle (« {group} » × {n}), seconde transcription")
            text = call_transcriber(client, audio)
    loops = find_loops(text)
    if loops:
        raw.with_suffix(".boucle.txt").write_text(text, encoding="utf-8")
        text = collapse_loops(text)
        print("ALERTE : boucle ramenée à une occurrence, un morceau du dialogue peut manquer : "
              + " ; ".join(f"« {g} » × {n}" for g, n, _ in loops))
    if "�" in text:
        print(f"ALERTE : {text.count(chr(0xfffd))} caractère(s) illisible(s) retiré(s) de la transcription")
        text = text.replace("�", "")
    raw.write_text(text, encoding="utf-8")
    print(f"texte brut : {raw} ({len(text.split())} mots)")
    return text


def assign_roles(client: OpenAI, text: str) -> tuple[list[Turn], float]:
    usage, note = [0, 0], ""
    for _ in range(2):
        response = client.responses.parse(
            model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
            input=[{"role": "system", "content": ROLES_PROMPT}, {"role": "user", "content": text + note}],
            text_format=Dialogue)
        usage[0] += response.usage.input_tokens
        usage[1] += response.usage.output_tokens
        turns = response.output_parsed.repliques
        ratio = difflib.SequenceMatcher(None, flat(text), flat(" ".join(t.texte for t in turns)),
                                        autojunk=False).ratio()
        print(f"Sol : {len(turns)} répliques, texte recopié à {ratio:.1%}")
        if ratio >= MIN_SIMILARITY:
            break
        note = (f"\n\n(Ta réponse précédente a été refusée : les répliques ne recopient le texte brut qu'à "
                f"{ratio:.0%}. Recopie tout le texte, mot pour mot.)")
    cost = usage[0] * PRICE_IN + usage[1] * PRICE_OUT
    print(f"Sol : {usage[0]} jetons en entrée, {usage[1]} en sortie, {cost:.2f} $")
    return turns, ratio


def main(args: list[str]) -> None:
    audio = Path(args[0])
    raw, out_json, out_txt = (audio.with_suffix(s) for s in (".brut.txt", ".dialogue.json", ".dialogue.txt"))
    client = OpenAI(api_key=OPENAI_API_KEY, timeout=TIMEOUT, max_retries=1)
    text = transcribe(client, audio, raw)
    if "--brut-seul" in args:
        return
    turns, ratio = assign_roles(client, text)
    if ratio < MIN_SIMILARITY:
        print("attention : texte recopié en dessous du seuil, à relire")
    out_json.write_text(json.dumps([t.model_dump() for t in turns], ensure_ascii=False, indent=1), encoding="utf-8")
    out_txt.write_text("\n\n".join(f"{t.locuteur} : {t.texte}" for t in turns), encoding="utf-8")
    print(f"dialogue : {out_txt}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1:])
