"""Étape 1 de l'exploitation d'une vidéo de cours (cf. demande explicite du user, 2026-11-24) : rattacher les blocs de
paroles du dialogue (sortie de scripts.transcribe_lesson) aux fiches de la leçon (data/fiches_ch0_4.json).

Les fiches proposées sont celles dont les leçons (« lecons » : celle qui introduit le sujet et celles qui le
complètent, d'après item_concept.json) contiennent la leçon de la vidéo. Sol découpe les répliques numérotées en
passages consécutifs et donne pour chacun le sujet traité et les fiches qui y sont réellement expliquées (aucune pour
l'accueil, le programme, les digressions) ; le code vérifie que les passages se suivent et couvrent tout le dialogue,
et que chaque fiche est proposée. Écrit <audio>.passages.json, repris par scripts.video_lesson_fiche.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.video_lesson_map <dialogue.json> <leçon> [--dry]
"""

import json
import sys
from pathlib import Path

from openai import OpenAI
from pydantic import BaseModel

from app.config import DATA_DIR, OPENAI_API_KEY
from app.revision_agent.config import EVALUATOR
from scripts.build_declension_simplified import PRICE_IN, PRICE_OUT
from scripts.transcribe_lesson import TIMEOUT

FICHES = DATA_DIR / "fiches_ch0_4.json"
ELEMENTS = DATA_DIR / "elements_ch0_4.json"
TEMPS = {"present": "présent", "passe": "passé", "futur": "futur"}

PROMPT = """On te donne le dialogue, découpé en répliques numérotées, d'une vidéo de cours d'hébreu pour \
francophones : Itsik, le professeur, et Elie, l'élève faussement naïf, parcourent une leçon (les rôles ont été \
attribués automatiquement et peuvent être faux). On te donne aussi les fiches de révision qui correspondent à cette \
leçon (identifiant et titre) et les éléments qui apparaissent pour la première fois dans cette leçon.

Découpe le dialogue en passages consécutifs, chacun sur un même sujet (un passage peut être court ou long). Pour \
chaque passage, indique :
- debut et fin : les numéros de la première et de la dernière réplique ; le premier passage commence à la réplique 1, \
chaque passage commence juste après la fin du précédent, le dernier finit à la dernière réplique ;
- sujet : en une phrase courte, ce qui est expliqué ou pratiqué ;
- fiches : les identifiants des fiches données dont la notion est réellement expliquée, illustrée ou pratiquée dans \
le passage (pas un mot cité au passage) ; aucune pour l'accueil, la présentation du programme, les digressions, le \
vocabulaire sans lien avec ces fiches ou la conclusion."""


class Passage(BaseModel):
    debut: int
    fin: int
    sujet: str
    fiches: list[str]


class Answer(BaseModel):
    passages: list[Passage]


def title(f: dict) -> str:
    if f["famille"] == "conjugaison" and f.get("binyan"):
        return f"conjugaison du binyan {f['binyan']} au {TEMPS.get(f['temps'], f['temps'])}"
    return f.get("short") or f["id"]


def lesson_fiches(lesson: str) -> dict[str, dict]:
    """Les fiches dont la leçon est l'introduction ou un complément."""
    return {k: f for k, f in json.loads(FICHES.read_text(encoding="utf-8")).items() if lesson in f.get("lecons", [])}


def message(turns: list[dict], lesson: str) -> str:
    elements = json.loads(ELEMENTS.read_text(encoding="utf-8"))
    new = [f"- {k}" + (f" ({e['fr']})" if e.get("fr") else "") for k, e in elements.items() if e.get("level") == lesson]
    catalog = "\n".join(f"- {k} : {title(f)}" for k, f in lesson_fiches(lesson).items())
    dialogue = "\n".join(f"{i} {t['locuteur']} : {' '.join(t['texte'].split())}" for i, t in enumerate(turns, 1))
    return (f"Fiches de la leçon {lesson} :\n{catalog}\n\nÉléments nouveaux de la leçon :\n" + "\n".join(new)
            + f"\n\nDialogue ({len(turns)} répliques) :\n{dialogue}")


def check(passages: list[Passage], n: int, ids: set[str]) -> list[str]:
    issues, expected = [], 1
    for p in passages:
        if p.debut != expected or p.fin < p.debut:
            issues.append(f"le passage {p.debut}-{p.fin} devrait commencer à {expected} et finir après son début")
        expected = p.fin + 1
        issues += [f"{f} n'est pas une des fiches données" for f in p.fiches if f not in ids]
    if expected != n + 1:
        issues.append(f"le dernier passage finit à {expected - 1} au lieu de {n}")
    return issues


def main(args: list[str]) -> None:
    source, lesson = Path(args[0]), args[1]
    turns = json.loads(source.read_text(encoding="utf-8"))
    ids, text = set(lesson_fiches(lesson)), message(turns, lesson)
    if not ids:
        sys.exit(f"aucune fiche pour la leçon {lesson}")
    if "--dry" in args:
        print(f"===== prompt =====\n{PROMPT}\n\n----- message ({len(text)} caractères) -----\n{text[:1500]}\n…")
        return
    client, usage, note = OpenAI(api_key=OPENAI_API_KEY, timeout=TIMEOUT, max_retries=1), [0, 0], ""
    for _ in range(2):
        response = client.responses.parse(
            model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
            input=[{"role": "system", "content": PROMPT}, {"role": "user", "content": text + note}], text_format=Answer)
        usage[0] += response.usage.input_tokens
        usage[1] += response.usage.output_tokens
        passages = response.output_parsed.passages
        issues = check(passages, len(turns), ids)
        if not issues:
            break
        note = "\n\nTa réponse précédente a été refusée : " + " ; ".join(issues) + ". Donne de nouveau la réponse."
    out = source.with_name(source.name.replace(".dialogue.json", ".passages.json"))
    out.write_text(json.dumps({"lecon": lesson, "fiches": sorted(ids), "passages": [p.model_dump() for p in passages]},
                              ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(passages)} passages, refus : {issues or 'aucun'} ; {out}")
    print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1:])
