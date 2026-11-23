"""Rattache chaque verbe × temps du relevé du chapitre 1 (data/ch1_conjugations.json) à une fiche de conjugaison
binyan × famille × temps (cf. demande explicite du user, 2026-11-19). Sans appel à Sol.

1. On ne garde que les relevés « ok » (verbe de la base, forme de sa table) ; les modaux, les participes et les verbes
   hors base sont ignorés (cf. demande explicite du user). לפנות n'est dans la base qu'au piel (« débarrasser »,
   leçon 1.25) : ailleurs c'est le paal « s'adresser à », un autre verbe, ignoré lui aussi.
2. Le binyan et la racine viennent de item_verbe.json ; la famille se calcule avec family() (lettres de la racine,
   seulement les particularités qui changent les formes de ce binyan à ce temps).
3. Vérification par les tables : on prend le verbe modèle de la fiche (le premier verbe d'une fiche existante, sinon
   le verbe le plus employé), on remplace dans chacune de ses formes à ce temps les lettres de sa racine par celles du
   verbe, et on compare à la vraie table du verbe, à l'orthographe près (lettres de lecture ו et י, finales). Toutes
   les formes égales : « conforme » ; sinon « à revoir », avec les formes qui diffèrent.

Écrit dans data/ch1_conjugation_links.json : {fiche: {"existe", "binyan", "famille", "temps", "modele", "verbes":
[{"infinitif", "occurrences", "verification", "ecarts", "lecons"}]}}. Aucune fiche n'est créée ni modifiée.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.build_ch1_conjugation_links
"""

import json
import re
import sys
from collections import Counter
from itertools import combinations

from app.config import DATA_DIR
from scripts.build_revision_phrase_elements import BINYANS, family

RELEVE = DATA_DIR / "ch1_conjugations.json"
VERBS = DATA_DIR / "item_verbe.json"
CARDS = DATA_DIR / "element_cards.json"
OUTPUT = DATA_DIR / "ch1_conjugation_links.json"
ONLY_IN = {"לפנות": {"1.25"}}  # verbe de la base seulement dans ces leçons (homographe ailleurs)
TABLE = {"present": "present", "passe": "past"}  # le futur n'est pas enseigné au chapitre 1 (cf. demande du user)
# Familles corrigées à la main (cf. demande explicite du user, 2026-11-19) : la racine ne les fait pas voir.
FAMILY_OVERRIDE = {("להתכונן", "passe"): "redouble", ("להתכונן", "present"): "redouble",
                   ("להתעורר", "passe"): "redouble", ("להתעורר", "present"): "redouble",
                   ("לישון", "present"): "etat", ("לחיות", "passe"): "irregulier",
                   ("לחיות", "present"): "irregulier"}
# Une fiche par verbe irrégulier (cf. demande explicite du user : leurs formes n'ont rien en commun).
IRREGULAR_NAMES = {"להיות": "lihyot", "לחיות": "lichyot", "לתת": "latet",
                   "ללכת": "lalekhet", "לקחת": "lakakhat", "לבוא": "lavo"}
FINALS = str.maketrans("ךםןףץ", "כמנפצ")
WEAK = set("אהוינ")


def letters(root: str) -> list[str]:
    return [c for c in root.translate(FINALS) if "א" <= c <= "ת"]


def loose(form: str) -> str:
    """À l'orthographe près : sans les lettres de lecture ו et י, finales normalisées, le ת ou ט intercalé du hitpael
    sifflant (מסתכל, מצטלם, מזדקן) ramené à ת, et נ + נו ramené à נו (ישנו, הזמנו : la racine finit par נ)."""
    form = re.sub("[וי]", "", form.translate(FINALS))
    form = re.sub("^(ה|מ|[אתינ])([סשצז])[תטד]", r"\1\2ת", form)
    return re.sub("ננ$", "נ", form)


def candidates(form: str, model_root: list[str], root: list[str]) -> set[str]:
    """Les formes obtenues en remplaçant dans la forme du modèle les lettres de sa racine par celles du verbe : toutes
    les places possibles de ces lettres, dans l'ordre ; une lettre faible du modèle peut être absente (ניסיתי)."""
    form = form.translate(FINALS)
    out = set()
    for kept in range(len(model_root), -1, -1):
        for chosen in combinations(range(len(model_root)), kept):
            if any(model_root[k] not in WEAK for k in range(len(model_root)) if k not in chosen):
                continue
            stack = [(0, 0, [])]  # (rang dans chosen, position dans la forme, places)
            while stack:
                n, start, places = stack.pop()
                if n == len(chosen):
                    chars = list(form)
                    for k, pos in zip(chosen, places):
                        chars[pos] = root[k]
                    out.add(loose("".join(chars)))
                    continue
                for pos in range(start, len(form)):
                    if form[pos] == model_root[chosen[n]]:
                        stack.append((n + 1, pos + 1, places + [pos]))
        if out:
            return out
    return out


def forms(verb: dict, tense: str) -> list[str]:
    table = (verb.get("conjugaisons") or {}).get(TABLE[tense]) or {}
    return [table[k]["conjugaison"] for k in sorted(table, key=int)]


def verify(model: dict, verb: dict, tense: str) -> list[str]:
    """Les formes du verbe que le modèle ne donne pas (vide : conforme)."""
    model_root, root = letters(model["racine"]), letters(verb["racine"])
    if len(model_root) != len(root):
        return ["racines de longueurs différentes"]
    gaps = []
    for m, f in zip(forms(model, tense), forms(verb, tense)):
        if loose(f) not in {loose(c) for c in candidates(m, model_root, root)}:
            gaps.append(f"{f} (modèle {m})")
    return gaps


def main() -> None:
    releve = json.loads(RELEVE.read_text(encoding="utf-8"))
    verbs = json.loads(VERBS.read_text(encoding="utf-8"))
    cards = json.loads(CARDS.read_text(encoding="utf-8"))
    used, lessons = Counter(), {}
    for pid, p in releve.items():
        for v in p["verbes"]:
            lesson = pid.split(":")[0]
            if v["controle"] == "ok" and lesson in ONLY_IN.get(v["infinitif"], {lesson}) and v["temps"] in TABLE:
                used[(v["infinitif"], v["temps"])] += 1
                lessons.setdefault((v["infinitif"], v["temps"]), set()).add(lesson)
    groups: dict[str, list] = {}
    for (inf, tense), n in used.items():
        verb = verbs[inf]
        binyan = BINYANS.get(verb["binyan"], verb["binyan"])
        famille = FAMILY_OVERRIDE.get((inf, tense)) or family(inf, binyan, verb["racine"], tense)
        if famille == "irregulier":
            famille = f"irregulier-{IRREGULAR_NAMES[inf]}"
        key = f"conjugaison:{binyan}:{famille}:{tense}"
        groups.setdefault(key, []).append((inf, n))
    result = {}
    for key, members in sorted(groups.items()):
        _, binyan, famille, tense = key.split(":")
        members.sort(key=lambda m: -m[1])
        existing = cards.get(key) or (cards.get(key.replace("irregulier-latet", "irregulier"))
                                      if "irregulier-latet" in key else None)
        model = existing["verbes"][0] if existing else members[0][0]
        entries = []
        for inf, n in members:
            if inf == model:
                check, gaps = "modèle", []
            elif famille.startswith("irregulier"):
                check, gaps = "irrégulier", []
            else:
                gaps = verify(verbs[model], verbs[inf], tense)
                check = "à revoir" if gaps else "conforme"
            entries.append({"infinitif": inf, "occurrences": n, "verification": check, "ecarts": gaps,
                            "lecons": sorted(lessons[(inf, tense)], key=lambda c: int(c.split(".")[1]))})
        result[key] = {"existe": bool(existing), "binyan": binyan, "famille": famille, "temps": tense,
                       "modele": model, "verbes": entries}
    OUTPUT.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    flat = [e for r in result.values() for e in r["verbes"]]
    print(f"{len(used)} verbes × temps, {len(result)} fiches ({sum(r['existe'] for r in result.values())} existantes,"
          f" {sum(not r['existe'] for r in result.values())} nouvelles) ; vérification : "
          f"{dict(Counter(e['verification'] for e in flat))} → {OUTPUT.name}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
