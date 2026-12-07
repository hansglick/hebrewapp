"""Conjugaison binyan × temps × moule (cf. demande explicite du user, 2026-12-03) : l'élément de conjugaison suit les
moules de la fiche vidéo binyan × temps (livecoach data/fiches_fusionnees.json) : moule de référence, moules
particuliers, et « hors moule » pour un verbe qu'aucun moule de la fiche ne décrit. Un verbe qui cumule deux moules
particuliers (להשתנות : inversion du ת et finale ה) est lié aux deux éléments.

data/conjugation_moules.json ({fiche: {"moules": [noms, le premier = moule de référence], "verbes": {infinitif:
{"moules": [...], "note": ...}}}}) vient de Sol (scratchpad sol_moules.py, 2026-12-03).
Identifiant d'élément : <fiche>:<n>, n = rang du moule dans la fiche (0 = référence), « hors » pour hors moule."""

import json
import re

from app.config import DATA_DIR

MOULES = DATA_DIR / "conjugation_moules.json"
HORS = "hors moule"


# Corrections d'étiquetage (user, 2026-12-03) : le binyan venait du dictionnaire des verbes (item_verbe.json), par
# infinitif ; il est faux pour les homographes (לפנות : פעל « s'adresser, tourner » / פיעל « débarrasser »), les verbes
# à présent et passé נפעל (לגשת : ניגש), צריך (adjectif modal, rattaché à tort à להצטרך) ; להיות a sa propre fiche
# (conjugaison:lihyot:<temps>), et ses formes en נהי־ (« devenir ») sont un passé נפעל.
LIHYOT = {"moules": ["להיות"], "verbes": {"להיות": {"moules": ["להיות"], "note": "fiche dédiée"}}}
MANUAL = {
    "conjugaison:lihyot:passe": LIHYOT, "conjugaison:lihyot:futur": LIHYOT,
    "conjugaison:nifal:passe": {"להיות": [HORS, "נהיה « devenir » : passé irrégulier"],
                                "לגשת": ["Le moule régulier", "ניגש, ניגשה"]},
    "conjugaison:nifal:present": {"לגשת": ["Le moule régulier", "ניגש, ניגשת"],
                                  "להיות": [HORS, "נהיית « tu deviens » : présent irrégulier"]},
    "conjugaison:paal:present": {"לפנות": ["Les racines terminées par ה", "פונה, פונים"]},
    "conjugaison:paal:passe": {"לפנות": ["Les verbes en ות à racine terminée par ה", "פנה, פנתה, פניתי"]},
    "conjugaison:paal:futur": {"לפנות": ["Les verbes à finale ה", "יפנה, אפנה"]},
}


def load() -> dict:
    data = json.loads(MOULES.read_text(encoding="utf-8"))
    for fiche, add in MANUAL.items():
        if "moules" in add:
            data[fiche] = add
        else:
            for inf, (moule, note) in add.items():
                data[fiche]["verbes"][inf] = {"moules": [moule], "note": note}
    return data


# Vérification par Sol de toutes les annotations (2026-12-03, deux avis concordants, relus un par un) :
# (phrase, forme) → correction. None : la forme n'est pas un verbe conjugué (emploi adjectival ou modal), l'occurrence
# de conjugaison est retirée ; sinon (binyan, temps).
VERIFIED = {
    ("2.19:35-2", "מספיק"): None, ("3.09:14", "מספיק"): None,  # « assez ! », « suffisant »
    ("2.39:3", "מומלץ"): None, ("2.39:13", "מומלץ"): None,  # « il est recommandé de » : modal
    ("2.43:5", "משעמם"): None, ("4.04:26", "מתאים"): None,  # adjectifs « ennuyeux », « approprié »
    ("1.13:8", "רץ"): ("paal", "passe"),  # récit : « a couru »
    ("2.32:5", "באה"): ("paal", "passe"),  # « elle n'est pas venue »
    ("2.42:11-2", "נהיית"): ("nifal", "present"),  # « tu deviens »
    ("2.16:4", "תפנו"): ("piel", "futur"),  # « débarrasserez-vous »
}
# Fautes du texte de la phrase (vérification du 2026-12-03) : phrase → (faux, juste), dans le texte, les tokens et
# les formes ; et une forme qui avait englobé le mot précédent (rôle verbe corrigé).
TEXT_FIXES = {"2.08:12": ("כשאקיה", "כשאהיה")}
FORM_FIXES = {("0.48:6", "שדנית חגגה"): ("חגגה", [3])}


def relabel(o: dict, binyan: str, tense: str, element: str = "") -> None:
    o["binyan"], o["temps"] = binyan, tense
    o["element"] = element or f"conjugaison:{binyan}:{tense}"


def fix_labels(sentences: dict) -> None:
    for sid, s in sentences.items():
        if sid in TEXT_FIXES:
            bad, good = TEXT_FIXES[sid]
            s["he"] = s["he"].replace(bad, good)
            s["tokens"] = [t.replace(bad, good) for t in s["tokens"]]
            for o in s["occurrences"]:
                if o.get("forme"):
                    o["forme"] = o["forme"].replace(bad[2:], good[2:])
        out = []
        for o in s["occurrences"]:
            inf, form, tense = o.get("infinitif"), o.get("forme") or "", o.get("temps")
            if (sid, form) in FORM_FIXES:
                o["forme"], o["roles"]["verbe"] = FORM_FIXES[sid, form]
            if not o["element"].startswith("conjugaison:"):
                pass
            elif (sid, form) in VERIFIED:
                if VERIFIED[sid, form] is None:
                    continue
                relabel(o, *VERIFIED[sid, form])
            elif inf == "להצטרך" and form.startswith("צריכ") or form == "צריך":
                continue  # צריך : adjectif modal (concept:0.17), pas une forme de להצטרך
            elif inf == "להיות" and form.startswith("נהי") and tense in ("passe", "present"):
                relabel(o, "nifal", "passe")
            elif inf == "להיות" and tense in ("passe", "futur"):
                relabel(o, "paal", tense, f"conjugaison:lihyot:{tense}")
            elif inf == "לגשת" and form.startswith("ניגש") and tense in ("passe", "present"):
                relabel(o, "nifal", tense)
            elif inf == "לפנות" and o.get("binyan") == "piel" and not re.search(r"débarrass|rang", s["fr"], re.I):
                if tense == "imperatif":
                    o["binyan"] = "paal"  # l'élément impératif est commun à tous les binyans
                else:
                    relabel(o, "paal", tense)
            out.append(o)
        s["occurrences"] = out


def moule_key(fiche: str, names: list[str], moule: str) -> str:
    return f"{fiche}:hors" if moule == HORS else f"{fiche}:{names.index(moule)}"


def split_occurrences(sentences: dict) -> None:
    """Remplace chaque occurrence conjugaison:<binyan>:<temps> par une occurrence par moule du verbe."""
    fix_labels(sentences)
    data = load()
    for s in sentences.values():
        out = []
        for o in s["occurrences"]:
            fiche = o["element"]
            if not fiche.startswith("conjugaison:"):
                out.append(o)
                continue
            d = data[fiche]
            for m in d["verbes"][o["infinitif"]]["moules"]:
                out.append({**o, "element": moule_key(fiche, d["moules"], m), "moule": m})
        s["occurrences"] = out


def describe(key: str) -> dict:
    """Champs d'un élément <fiche>:<n|hors> : fiche, binyan, temps, moule, référence ou non."""
    fiche, n = key.rsplit(":", 1)
    names = load()[fiche]["moules"]
    parts = fiche.split(":")
    binyan, tense = ("", "imperatif") if parts[1] == "imperatif" else parts[1:]
    binyan = "paal" if binyan == "lihyot" else binyan
    return {"fiche": fiche, "binyan": binyan, "temps": tense, "moule": HORS if n == "hors" else names[int(n)],
            "reference": n == "0"}
