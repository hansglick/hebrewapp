"""Enregistre l'accueil du prof de chaque tâche, dans les deux modes de langue (page « mode texte », cf. demande
explicite du user) : au lancement d'une séance, il est joué tout de suite, sans attendre le prof ni sa voix (cf.
intros.py).

Pour chaque tâche et chaque mode : le prof texte écrit son accueil avec les vraies instructions de la tâche, comme en
séance, mais avec le modèle le plus fort (WELCOME_MODEL : il est enregistré une fois pour toutes ; Flash-Lite y faisait
des fautes d'hébreu, vérifié), et sans rien citer de propre à une séance (nombre d'exercices, leçon, contenu) ; sa traduction est faite comme en séance (translate.py) ; sa voix est enregistrée avec INTRO_TTS_MODEL et la
voix fixe de la page. On vérifie qu'il n'appelle aucune fonction et que sa réplique finit par une ponctuation (elle
forme alors un seul segment, cf. session.translate_segment).

Écrit dans data/revision_intros/ : intros.json ({tâche: {mode: {"text", "french", "hebrew", "spoken", "audio"}}}) et
un fichier WAV par accueil (PCM16 mono 24 kHz).

L'au revoir fixe, commun à toutes les tâches (intros.FAREWELL_TEXTS, écrit à la main), y est enregistré aussi, sous
la clé intros.FAREWELL ; de même les félicitations de la déclinaison (intros.CONGRATULATIONS_TEXTS, écrites à la main,
avec leur traduction), sous la clé intros.CONGRATULATIONS (« felicitations »), une liste ; de même les transitions de la
tâche « Question » (intros.QUESTION_SUCCESS_TEXTS, QUESTION_SKIP_TEXTS), sous leur clé.

Les tâches « Question » et « Expression libre » (cf. demande explicite du user) : leurs accueils sont écrits à la main
(intros.WRITTEN_INTROS, plusieurs versions, en hébreu seulement) ; ils sont seulement enregistrés, sous
{tâche: {"he": [accueil, …]}} ; de même leurs transitions (intros.RECORDED_LINES).

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.build_revision_intros [tâche…]
Seulement les tâches données (toutes par défaut, au revoir et répliques en liste compris ; « au_revoir »,
« felicitations », « question_reussie » ou « question_passee » pour eux seuls) : les autres sont gardées.
"""

import asyncio
import json
import sys
import wave

from google.genai import types

from app.revision_agent import prompts
from app.revision_agent.completion import CompletionSession, session_concepts
from app.revision_agent.completion import draw_items as completion_items
from app.revision_agent.comprehension import ComprehensionSession
from app.revision_agent.config import DEFAULT_LANGUAGES, SAMPLE_RATE
from app.revision_agent.declension import DeclensionSession
from app.revision_agent.declension import draw_items as declension_items
from app.revision_agent.expression import ExpressionSession
from app.revision_agent.intros import (FAREWELL, FAREWELL_TEXTS, INTRO_TTS_MODEL, INTRO_VOICE, INTROS_DIR, INTROS_FILE,
                                       RECORDED_LINES, WRITTEN_INTROS)
from app.revision_agent.question import QuestionSession
from app.revision_agent.question import draw_items as question_items
from app.revision_agent.reading import ReadingSession
from app.revision_agent.session import HEBREW_LETTER, LATIN_LETTER
from app.revision_agent.text_teacher import TextTeacher
from app.revision_agent.translate import french_speech, translate_to_french
from app.revision_agent.tts import speak

WELCOME_MODEL = "gemini-3.8-flash"
LESSON = "0.11"  # une leçon qui a un texte et des exercices pour toutes les tâches ; l'accueil n'en cite rien
GENERIC = ("(Message de l'application) Cet accueil est enregistré une fois pour toutes les séances : n'y cite ni "
           "nombre d'exercices ou de questions, ni leçon, ni contenu particulier.")


def session(task: str):
    if task == "lecture":
        return ReadingSession(None, INTRO_VOICE, [LESSON])
    if task == "comprehension":
        return ComprehensionSession(None, INTRO_VOICE, LESSON)
    if task == "expression":
        return ExpressionSession(None, INTRO_VOICE, LESSON)
    if task == "declinaison":
        return DeclensionSession(None, INTRO_VOICE, LESSON, declension_items(LESSON))
    if task == "completion":
        items = completion_items(LESSON)
        return CompletionSession(None, INTRO_VOICE, LESSON, items, session_concepts(items))
    if task == "question":
        return QuestionSession(None, INTRO_VOICE, LESSON, question_items(LESSON))
    raise ValueError(task)


async def welcome(task: str, language: str) -> str:
    teacher = TextTeacher.replacing(session(task).live, WELCOME_MODEL)
    await teacher.connect()
    # Le message de départ de la tâche, dans ce mode de langue.
    start = teacher.start_message.replace(prompts.language_mode(DEFAULT_LANGUAGES[task]),
                                          prompts.language_mode(language))
    response = await teacher.client.aio.models.generate_content(
        model=WELCOME_MODEL, contents=[types.Content(role="user", parts=[types.Part(text=f"{start}\n{GENERIC}")])],
        config=teacher.config)
    parts = response.candidates[0].content.parts
    assert not any(p.function_call for p in parts), f"{task}/{language} : appel de fonction dans l'accueil"
    text = " ".join(p.text.strip() for p in parts if p.text and not p.thought).strip()
    assert text and text[-1] in ".!?…", f"{task}/{language} : accueil vide ou sans ponctuation finale : {text}"
    return text


async def record(text: str, path) -> None:
    pcm = b"".join([chunk async for chunk in speak(text, INTRO_TTS_MODEL, INTRO_VOICE)])
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(SAMPLE_RATE)
        wav.writeframes(pcm)


async def main(tasks: list[str]) -> None:
    INTROS_DIR.mkdir(parents=True, exist_ok=True)
    intros = json.loads(INTROS_FILE.read_text(encoding="utf-8")) if INTROS_FILE.exists() else {}
    if FAREWELL in tasks:
        for language, entry in FAREWELL_TEXTS.items():
            audio = f"{FAREWELL}-{language}.wav"
            await record(entry["text"], INTROS_DIR / audio)
            intros.setdefault(FAREWELL, {})[language] = {**entry, "audio": audio}
            print(f"{FAREWELL} / {language} : {entry['text']}")
    for key in (key for key in RECORDED_LINES if key in tasks):
        intros[key] = []
        for number, entry in enumerate(RECORDED_LINES[key], 1):
            audio = f"{key}-{number}.wav"
            await record(entry["text"], INTROS_DIR / audio)
            intros[key].append({**entry, "audio": audio})
            print(f"{key} / {number} : {entry['text']} → {entry['french']}")
    for task in (task for task in WRITTEN_INTROS if task in tasks):
        intros[task] = {"he": []}
        for number, entry in enumerate(WRITTEN_INTROS[task], 1):
            audio = f"{task}-he-{number}.wav"
            await record(entry["text"], INTROS_DIR / audio)
            intros[task]["he"].append({**entry, "audio": audio})
            print(f"{task} / he / {number} : {entry['text']} → {entry['french']}")
    for task in (task for task in tasks if task not in (FAREWELL, *WRITTEN_INTROS, *RECORDED_LINES)):
        for language in ("he", "fr"):
            text = await welcome(task, language)
            # Comme en séance (cf. session.translate_segment) : en français, ses mots hébreux réécrits en hébreu et sa
            # traduction en hébreu ; en hébreu, sa traduction en français.
            if len(LATIN_LETTER.findall(text)) >= len(HEBREW_LETTER.findall(text)):
                french, hebrew = await french_speech(text)
                spoken = "fr"
            else:
                french, hebrew, spoken = await translate_to_french(text), text, "he"
            audio = f"{task}-{language}.wav"
            await record(text, INTROS_DIR / audio)
            intros.setdefault(task, {})[language] = {"text": text, "french": french, "hebrew": hebrew,
                                                     "spoken": spoken, "audio": audio}
            print(f"{task} / {language} ({spoken}) : {text}\n  → {french}")
    INTROS_FILE.write_text(json.dumps(intros, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:] or [*DEFAULT_LANGUAGES, FAREWELL, *RECORDED_LINES]))
