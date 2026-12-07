"""Éléments reliés aux fiches vidéo (cf. demande explicite du user, 2026-12-03) : la fiche d'un élément est la fiche
vidéo de même identifiant (livecoach data/fiches_fusionnees.json), écrite dans data/fiches_video_ch0_4.json ; les
anciennes fiches de l'application (data/fiches_ch0_4.json) restent écrites pour mémoire.

Fiches vidéo découpées par le user : concept:1.21 → 1.21a (לבדוק / להיבדק, aucune phrase) et 1.21b (לסבול, toutes les
occurrences) ; concept:1.27 → 1.27a (להצליח) et 1.27b (le délai avec תוך)."""

import json
from pathlib import Path

from app.config import DATA_DIR

VIDEO = Path(r"C:\projets\livecoach\data\fiches_fusionnees.json")
OUT_VIDEO = DATA_DIR / "fiches_video_ch0_4.json"


def split_key(element: str, s: dict, o: dict) -> str:
    """Le nouvel élément d'une occurrence d'un concept découpé (sinon l'élément inchangé)."""
    if element == "concept:1.21":
        return "concept:1.21b"
    if element == "concept:1.27":
        words = [s["tokens"][i if isinstance(i, int) else i[0]] for i in o["roles"].get("marqueur", [])]
        return "concept:1.27b" if any("תוך" in w for w in words) else "concept:1.27a"
    return element


def link(elements: dict, sentences: dict) -> dict:
    """Remplace les concepts découpés (même niveau : la leçon du concept), vérifie que chaque élément a sa fiche vidéo ;
    renvoie les fiches vidéo."""
    video = json.loads(VIDEO.read_text(encoding="utf-8"))
    used = set()
    for s in sentences.values():
        for o in s["occurrences"]:
            o["element"] = split_key(o["element"], s, o)
            used.add(o["element"])
    for old in ("concept:1.21", "concept:1.27"):
        e = elements.pop(old)
        for key in sorted(k for k in used if k.startswith(old)):
            elements[key] = {**e, "concept": key.split(":")[1], "fiche": key, "libelle": video[key]["titre"]}
    missing = sorted({e["fiche"] for e in elements.values() if e["fiche"] and e["fiche"] not in video})
    assert not missing, missing
    return video
