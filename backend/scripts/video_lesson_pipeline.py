"""Pipeline d'exploitation d'une vidéo de cours (cf. demande explicite du user, 2026-11-24) : d'une vidéo mp4 et de
sa leçon aux fiches détaillées des points de grammaire qu'elle introduit ou complète.

1. fiches : les fiches (concept, conjugaison, déclinaison, interrogatif) dont les leçons d'introduction ou de
   complément (« lecons », d'après item_concept.json) contiennent la leçon ; sans fiche, rien n'est lancé ;
2. audio : la piste audio, en mp3 mono 16 kHz à 48 kb/s (ffmpeg), sous les 25 Mo acceptés par gpt-transcribe ;
3. verbatim : gpt-transcribe puis Sol pour les rôles (scripts.transcribe_lesson) ;
4. rattachement : les passages du dialogue vers les fiches de l'étape 1 (scripts.video_lesson_map) ;
5. fiches détaillées : une fiche par fiche rattachée, d'après le verbatim (scripts.video_lesson_fiche).

Les fichiers sont écrits à côté de la vidéo (<vidéo>.mp3, .brut.txt, .dialogue.json/.txt, .passages.json,
.fiches.json) ; une étape dont le fichier existe déjà n'est pas refaite (--refaire <étape> la refait, avec les
suivantes). --dry : les fiches de la leçon, la durée et le coût estimé, sans appel payant.

Usage (depuis backend/) :
.venv/Scripts/python.exe -m scripts.video_lesson_pipeline <vidéo.mp4> <leçon> [--dry] [--refaire audio|verbatim|…]
    [--sortie <dossier>]
"""

import glob
import os
import shutil
import subprocess
import sys
from pathlib import Path

from scripts import transcribe_lesson, video_lesson_fiche, video_lesson_map

STEPS = ["audio", "verbatim", "rattachement", "fiches"]
PER_MINUTE = 0.0045  # $ par minute de gpt-transcribe (tarif relevé sur un site tiers, non vérifié chez OpenAI)
SOL_ROLES, SOL_MAP, SOL_FICHE = 0.10, 0.03, 0.05  # $ estimés par vidéo de 20 à 25 min, et par fiche


def tool(name: str) -> str:
    """ffmpeg ou ffprobe : dans le PATH, sinon dans le dossier où winget l'installe."""
    found = shutil.which(name) or next(iter(glob.glob(os.path.expandvars(
        rf"%LOCALAPPDATA%\Microsoft\WinGet\Packages\Gyan.FFmpeg*\*\bin\{name}.exe"))), None)
    if not found:
        sys.exit(f"{name} introuvable : l'installer (winget install Gyan.FFmpeg)")
    return found


def minutes(media: Path) -> float:
    out = subprocess.run([tool("ffprobe"), "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                          str(media)], capture_output=True, text=True, check=True).stdout
    return float(out.strip()) / 60


def main(args: list[str]) -> None:
    video, lesson = Path(args[0]), args[1]
    redo = STEPS.index(args[args.index("--refaire") + 1]) if "--refaire" in args else len(STEPS)
    # --sortie <dossier> : fichiers produits nommés <leçon>.* dans ce dossier (sinon à côté de la vidéo).
    out_dir = Path(args[args.index("--sortie") + 1]) if "--sortie" in args else None
    audio = out_dir / f"{lesson}.mp3" if out_dir else video.with_suffix(".mp3")
    if out_dir:
        out_dir.mkdir(parents=True, exist_ok=True)
    files = {"audio": audio, "verbatim": audio.with_suffix(".dialogue.json"),
             "rattachement": audio.with_suffix(".passages.json"), "fiches": audio.with_suffix(".fiches.json")}
    todo = [s for i, s in enumerate(STEPS) if i >= redo or not files[s].exists()]

    fiches = video_lesson_map.lesson_fiches(lesson)
    print(f"1. fiches de la leçon {lesson} : {', '.join(fiches) or 'aucune'}")
    if not fiches:
        sys.exit("aucun point de grammaire n'est introduit ni complété dans cette leçon : rien à faire")
    length = minutes(video)
    cost = (PER_MINUTE * length + SOL_ROLES) * ("verbatim" in todo) + SOL_MAP * ("rattachement" in todo) \
        + SOL_FICHE * len(fiches) * ("fiches" in todo)
    print(f"vidéo : {length:.1f} min ; étapes à faire : {', '.join(todo) or 'aucune'} ; coût estimé : {cost:.2f} $")
    if "--dry" in args:
        return

    if "audio" in todo:
        subprocess.run([tool("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y", "-i", str(video), "-vn",
                        "-ac", "1", "-ar", "16000", "-c:a", "libmp3lame", "-b:a", "48k", str(audio)], check=True)
        print(f"2. audio : {audio} ({audio.stat().st_size / 2 ** 20:.1f} Mo)")
    if "verbatim" in todo:
        if "audio" in todo or redo <= STEPS.index("verbatim"):
            audio.with_suffix(".brut.txt").unlink(missing_ok=True)
        print("3. verbatim :")
        transcribe_lesson.main([str(audio)])
    if "rattachement" in todo:
        print("4. rattachement :")
        video_lesson_map.main([str(files["verbatim"]), lesson])
    if "fiches" in todo:
        print("5. fiches détaillées :")
        video_lesson_fiche.main([str(files["rattachement"])])


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1:])
