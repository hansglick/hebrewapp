"""La comparaison du relevé de vocabulaire des chapitres 1 à 4 (data/ch1_4_vocabulary.json) avec les listes du cours
nettoyées (data/vocab_lists.json), par le code, sans appel (cf. demande explicite du user, 2026-11-21).

- Un mot relevé est référencé si sa base est une entrée de la liste ; sinon, si une entrée a le même squelette (sans
  ו ni י intérieurs : écriture pleine ou défective, מסובך = מסבך) et une traduction qui partage un mot avec la sienne
  (pour ne pas confondre ספק et סיפוק). Une base référencée dont la traduction ne partage aucun mot avec celle de la
  liste (homographes : חברה amie / société) est jugée par Sol (scripts.build_ch1_4_vocab_senses →
  data/ch1_4_vocab_senses.json) : un autre mot que celui de la liste n'est pas référencé ; un cas non jugé est
  gardé et noté dans « a_verifier ».
- Les couples de EXCLUDED (possession להיות ל, מצא חן בעיני) ne sont pas du vocabulaire.
- Un couple verbe + préposition est référencé si son infinitif est un verbe de la liste (cf. demande du user) ; un
  verbe sans préposition n'est pas un élément de vocabulaire (la conjugaison le couvre).
- Le level d'un élément : la leçon de sa première phrase ; un élément qui existe déjà au chapitre 0
  (data/elements.json) garde le sien.

Écrit data/ch1_4_vocab_elements.json : {"elements": {identifiant: {"type", "level", "he", "fr", …, "occurrences"}},
"phrases": {phrase: [{"element", "surface"} ; pour un verbe, aussi « preposition_surface »]}, "non_references":
{"mots": {base: {"fr", "occurrences", "premiere"}}, "verbes": {infinitif: …}}, "a_verifier": [...]} ; aucun autre
fichier n'est modifié.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.build_ch1_4_vocab_matching
"""

import json
import re
import sys
from collections import Counter

from app.config import DATA_DIR

RELEVE = DATA_DIR / "ch1_4_vocabulary.json"
VOCAB = DATA_DIR / "vocab_lists.json"
ELEMENTS = DATA_DIR / "elements.json"
OUTPUT = DATA_DIR / "ch1_4_vocab_elements.json"
SENSES = DATA_DIR / "ch1_4_vocab_senses.json"
# Les couples qui ne sont pas du vocabulaire (cf. demande explicite du user, 2026-11-21) : la possession (יש לי,
# היה לי : un concept) et מצא חן בעיני (concept 2.22, déclinaison autre).
EXCLUDED = {"להיות ל": "possession (concept)", "למצוא בעיני": "מצא חן בעיני (concept 2.22)"}
STOP = {"le", "la", "les", "un", "une", "de", "des", "du", "et", "ou", "à", "en", "quelqu'un", "quelque", "chose"}


def skeleton(he: str) -> str:
    return re.sub("(?<!^)[וי]", "", he)


def meaning(fr: str) -> set[str]:
    words = re.findall(r"[a-zà-ÿœ']+", fr.lower())
    return {w[:5] for w in words if w not in STOP and len(w) > 2}


def order(pid: str) -> tuple[int, int, int]:
    code, rank = pid.split(":")
    chapter, lesson = code.split(".")
    return int(chapter), int(lesson), int(rank)


def main() -> None:
    releve = json.loads(RELEVE.read_text(encoding="utf-8"))
    vocab = json.loads(VOCAB.read_text(encoding="utf-8"))
    old = json.loads(ELEMENTS.read_text(encoding="utf-8"))
    # Les mots du chapitre 0 déjà éléments (relevés sans liste, cf. scripts.build_phrase_extraction) comptent comme
    # référencés : 56 d'entre eux (עברית, שנה…) ne sont dans aucune liste du cours.
    mots = {**{e["he"]: {"fr": e["fr"], "nature": e.get("nature", "nom")} for e in old.values() if e["type"] == "mot"},
            **vocab["mots"]}
    verbes = vocab["verbes"]
    by_skeleton = {}
    for he in mots:
        by_skeleton.setdefault(skeleton(he), []).append(he)
    elements, phrases, check = {}, {}, []
    out_words, out_verbs = {}, {}
    couples = {}  # identifiant → Counter des traductions
    excluded = Counter()
    senses = json.loads(SENSES.read_text(encoding="utf-8")) if SENSES.exists() else {}

    def add(key: str, pid: str, fields: dict) -> None:
        if key not in elements:
            level = old[key]["level"] if key in old else pid.split(":")[0]
            elements[key] = {**fields, "level": level, "deja_ch0": key in old, "occurrences": 0}
        elements[key]["occurrences"] += 1

    def missing(table: dict, key: str, fr: str, pid: str) -> None:
        entry = table.setdefault(key, {"fr": fr, "occurrences": 0, "premiere": pid})
        entry["occurrences"] += 1

    for pid in sorted(releve, key=order):
        r, found = releve[pid], []
        for w in r["mots"]:
            base = w["base"]
            match = base if base in mots else next(
                (he for he in by_skeleton.get(skeleton(base), []) if meaning(mots[he]["fr"]) & meaning(w["fr"])), "")
            if not match:
                missing(out_words, base, w["fr"], pid)
                continue
            if match == base and not meaning(mots[base]["fr"]) & meaning(w["fr"]):
                verdict = senses.get(sense_key(base, w["fr"], mots[base]["fr"]))
                if verdict is False:  # homographe : ce n'est pas le mot de la liste
                    missing(out_words, base, w["fr"], pid)
                    continue
                check.append({"phrase": pid, "base": base, "fr_releve": w["fr"], "fr_liste": mots[base]["fr"],
                              "verdict": verdict})
            m = mots[match]
            key = f"mot:{match}"
            add(key, pid, {"type": "mot", "he": match, "fr": m["fr"], "nature": m["nature"]})
            found.append({"element": key, "surface": w["surface"]})
        for v in r["verbes"]:
            if not v["preposition"]:
                continue
            if f"{v['infinitif']} {v['preposition']}" in EXCLUDED:
                excluded[f"{v['infinitif']} {v['preposition']}"] += 1
                continue
            if v["infinitif"] not in verbes:
                missing(out_verbs, f"{v['infinitif']} {v['preposition']}", v["traduction"], pid)
                continue
            key = f"verbe:{v['infinitif']} {v['preposition']}"
            add(key, pid, {"type": "verbe", "he": f"{v['infinitif']} {v['preposition']}"})
            couples.setdefault(key, Counter())[v["traduction"]] += 1
            found.append({"element": key, "surface": v["surface"], "preposition_surface": v["preposition_surface"]})
        phrases[pid] = found
    for key, translations in couples.items():
        elements[key]["fr"] = old[key]["fr"] if key in old else translations.most_common(1)[0][0]
        elements[key]["traductions"] = dict(translations)
    result = {"elements": elements, "phrases": phrases,
              "non_references": {"mots": dict(sorted(out_words.items(), key=lambda kv: -kv[1]["occurrences"])),
                                 "verbes": dict(sorted(out_verbs.items(), key=lambda kv: -kv[1]["occurrences"]))},
              "exclus": {k: {"raison": EXCLUDED[k], "occurrences": n} for k, n in excluded.items()},
              "a_verifier": check}
    OUTPUT.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    kinds = Counter(e["type"] for e in elements.values())
    new = Counter(e["type"] for e in elements.values() if not e["deja_ch0"])
    words = sum(len(r["mots"]) for r in releve.values())
    couples_total = sum(bool(v["preposition"]) for r in releve.values() for v in r["verbes"])
    print(f"{len(releve)} phrases ; éléments : {dict(kinds)}, dont nouveaux {dict(new)} → {OUTPUT.name}")
    print(f"mots relevés : {words}, référencés {sum(e['occurrences'] for e in elements.values() if e['type'] == 'mot')}"
          f" ; {len(out_words)} bases non référencées")
    print(f"couples verbe + préposition : {couples_total}, référencés "
          f"{sum(e['occurrences'] for e in elements.values() if e['type'] == 'verbe')} ; {len(out_verbs)} couples "
          f"non référencés ; exclus : {dict(excluded)}")
    print(f"sens différents de la liste : {len(check)} gardés (jugés même mot : "
          f"{sum(c['verdict'] is True for c in check)}, non jugés : {sum(c['verdict'] is None for c in check)})")


def sense_key(base: str, fr_releve: str, fr_liste: str) -> str:
    return f"{base}|{fr_releve.strip().lower()}|{fr_liste.strip().lower()}"


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
