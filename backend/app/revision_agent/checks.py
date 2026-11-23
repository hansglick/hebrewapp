"""La fenêtre « Vérification » des tâches complétion, expression libre, mot et question (page texte, cf. demande
explicite du user) : pour la phrase attendue de l'exercice (la phrase du cours dont il est tiré), la leçon qui la
contient, et chacun des concepts que le cours lui rattache, avec la leçon où il est introduit (grisé s'il vient après
la leçon choisie). Une simple aide à la vérification : rien n'en dépend.
"""

import json
from functools import cache

from app.config import DATA_DIR
from app.data_loader import get_dataset
from app.revision_agent.evaluation import letters
from app.revision_agent.passages import lesson_number
from app.revision_agent.utterances import utterances

# Un intitulé de concept sans libellé court est coupé à cette longueur.
LABEL_CHARS = 60


@cache
def sentence_index() -> dict[str, tuple[str, list[str]]]:
    """Phrase du cours, en lettres seules → (sa leçon, les concepts que le cours lui rattache)."""
    index: dict[str, tuple[str, list[str]]] = {}
    for lesson, u in utterances():
        index.setdefault(letters(u["he"]), (lesson, [c["id"] for c in u.get("concepts") or []]))
    return index


@cache
def concept_label(concept_id: str) -> str:
    """Le libellé court d'un concept (celui de son cours, cf. expression_topic_texts.json), sinon son intitulé."""
    with open(DATA_DIR / "expression_topic_texts.json", encoding="utf-8") as f:
        short = json.load(f).get(f"expression:concept:{concept_id}", {}).get("short")
    if short:
        return short
    title = ((get_dataset("concept").get(concept_id) or {}).get("concept") or "").strip().rstrip(".")
    return title if len(title) <= LABEL_CHARS else title[:LABEL_CHARS].rsplit(" ", 1)[0] + "…"


def sentence_check(sentence: str, lesson: str, current: str) -> dict:
    """{"current", "lesson", "concepts": [{"id", "label", "seen"}]} de la phrase attendue ; lesson : sa leçon, si la
    phrase n'est pas retrouvée dans le cours ; current : la leçon choisie (seen : concept déjà vu à ce niveau)."""
    level = lesson_number(current)
    found_lesson, concepts = sentence_index().get(letters(sentence), (lesson, []))
    return {"current": current, "lesson": found_lesson or lesson,
            "concepts": [{"id": c, "label": concept_label(c),
                          "seen": level is not None and (lesson_number(c) or 0) <= level}
                         for c in sorted(dict.fromkeys(concepts), key=lambda c: lesson_number(c) or 0)]}
