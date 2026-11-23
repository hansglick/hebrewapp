"""Les éléments de chaque phrase et leur level (cf. demande explicite du user, mémoire concept-restructuring), tirés
du relevé de Sol (data/phrase_extraction.json, cf. scripts.build_phrase_extraction), sans nouvel appel.

Le level d'un élément est la leçon où il apparaît pour la première fois (un concept : sa leçon, son identifiant).
Un élément est suivi dans toutes les phrases où l'extraction l'a relevé (plus de fenêtre, cf. demande explicite du
user, 2026-11-17) ; avec --window N, seulement dans les leçons level → level + N, sauf une conjugaison. Une forme
répétée dans une phrase y compte à chaque fois.
- mot : un nom commun ou un adjectif de item_word.json (comparé sur sa forme de base, écriture pleine ou défective) ;
- verbe_prep : un verbe + la préposition qu'il régit, sous la forme infinitif + préposition, même absent de
  item_verbe.json, avec la traduction de sa première apparition ;
- conjugaison : un verbe de item_verbe.json × un temps (présent, passé, futur, impératif ; l'infinitif n'est pas un
  temps ; les modaux, concept 0.17, en sont exclus), avec son binyan, sa racine et sa famille ;
- concept : un concept de la liste filtrée, que Sol a repéré dans la phrase ;
- preposition : une préposition déclinée qui n'introduit pas le complément d'un verbe (יש לי, קר לנו, שלי) ;
- pronom_objet : une préposition déclinée qui introduit le complément d'un verbe (אותו, נותן לו).

Résultat : data/phrase_elements.json, {"window", "elements": {identifiant: {"type", "level", …, "formes"}},
"phrases": [{"id", "lesson", "he", "elements": [{"id", "surface"}]}]} ; aucun autre fichier n'est modifié.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.build_phrase_elements [--window N]
"""

import json
import re
import sys
from collections import Counter

from app.config import DATA_DIR
from app.data_loader import get_dataset
from app.revision_agent.checks import concept_label
from scripts.revision_scope import base_lesson, phrase_key, position, value_lesson

EXTRACTION = DATA_DIR / "phrase_extraction.json"
OUTPUT = DATA_DIR / "phrase_elements.json"
NIQQUD = re.compile(r"[֑-ׇ]")
# Les modaux sont le concept 0.17 (cf. demande explicite du user) : ni mot ni conjugaison.
MODALS = {"יכול", "צריך", "חייב", "מוכרח", "אסור", "מותר", "אפשר", "צריכה", "יכולה"}
TENSES = ("present", "passe", "futur", "imperatif")
BINYANS = {"פעל": "paal", "פיעל": "piel", "הפעיל": "hifil", "התפעל": "hitpael", "נפעל": "nifal", "פועל": "pual",
           "הופעל": "hufal"}
TYPES = ("mot", "verbe_prep", "concept", "conjugaison", "preposition", "pronom_objet")

# Particularités de racine (גזרה) et binyans × temps où elles changent les formes (cf. demande explicite du user :
# seules comptent les familles qui changent les formes du temps). Une racine peut en cumuler plusieurs.
ROOT_FEATURES = ("ayin-vav", "ayin-ayin", "pe-nun", "pe-yod", "pe-alef", "lamed-he", "lamed-alef", "sifflante",
                 "gutturale-1", "gutturale-2", "gutturale-3", "quadrilitere")
_ALL = set(ROOT_FEATURES) - {"sifflante", "quadrilitere"}
_HIFIL = {"ayin-vav", "ayin-ayin", "pe-nun", "pe-yod", "lamed-he", "lamed-alef", "gutturale-1", "gutturale-3"}
_NIFAL = _HIFIL
# Au פעל, une racine géminée (ח-ג-ג) se conjugue comme une racine régulière en hébreu moderne : pas d'ayin-ayin.
RELEVANT = {
    "paal": {"present": {"ayin-vav", "lamed-he", "lamed-alef", "gutturale-3"},
             "passe": {"ayin-vav", "lamed-he", "lamed-alef", "gutturale-1", "gutturale-3"},
             "futur": _ALL - {"ayin-ayin"}, "imperatif": _ALL - {"ayin-ayin"}},
    "piel": {t: {"lamed-he", "lamed-alef", "gutturale-2", "gutturale-3", "quadrilitere"} for t in TENSES},
    "pual": {t: {"lamed-he", "lamed-alef", "gutturale-2", "quadrilitere"} for t in TENSES},
    "hitpael": {t: {"lamed-he", "lamed-alef", "gutturale-2", "gutturale-3", "sifflante", "quadrilitere"}
                for t in TENSES},
    "hifil": {t: _HIFIL for t in TENSES},
    "hufal": {t: _HIFIL - {"gutturale-3"} for t in TENSES},
    "nifal": {"present": _NIFAL, "passe": _NIFAL, "futur": _ALL - {"pe-alef"}, "imperatif": _ALL - {"pe-alef"}},
}
# Verbes irréguliers : étiquette particulière aux temps où ils sortent des règles (cf. demande explicite du user).
IRREGULAR = {"ללכת": {"futur", "imperatif"}, "לתת": {"passe", "futur", "imperatif"}, "לקחת": {"futur", "imperatif"},
             "להיות": set(TENSES)}


def root_features(root: str) -> list[str]:
    r = [c for c in root.split("-") if c]
    found = set()
    if len(r) >= 4:
        found.add("quadrilitere")
    if len(r) == 3 and r[1] in "וי":
        found.add("ayin-vav")
    if len(r) == 3 and r[1] == r[2]:
        found.add("ayin-ayin")
    found |= {name for letter, name in (("נ", "pe-nun"), ("י", "pe-yod"), ("א", "pe-alef")) if r and r[0] == letter}
    if r and r[0] in "אהחע":
        found.add("gutturale-1")
    if len(r) == 3 and r[1] in "אהחער":
        found.add("gutturale-2")
    if r and r[-1] == "ה":
        found.add("lamed-he")
    elif r and r[-1] == "א":
        found.add("lamed-alef")
    elif r and r[-1] in "חע":
        found.add("gutturale-3")
    if r and r[0] in "סשצזטד":
        found.add("sifflante")
    return [f for f in ROOT_FEATURES if f in found]


def family(infinitive: str, binyan: str, root: str, tense: str) -> str:
    if tense in IRREGULAR.get(infinitive, set()):
        return "irregulier"
    relevant = RELEVANT.get(binyan, {}).get(tense, set())
    return "+".join(f for f in root_features(root) if f in relevant) or "regulier"


def plain(text: str) -> str:
    """Les lettres seules (sans nikkoud, espaces, ponctuation)."""
    return re.sub(r"[^א-ת]", "", NIQQUD.sub("", text))


def defective(text: str) -> str:
    """L'écriture défective : sans les ו et les י intérieurs (להימצא → להמצא, תלמידה → תלמדה)."""
    return text[:1] + re.sub(r"[וי]", "", text[1:-1]) + text[1:][-1:] if len(text) > 2 else text


def index(items: dict[str, dict], text_of) -> tuple[dict, dict]:
    """(écriture → identifiants, écriture défective → identifiants) d'une table de référence, par son identifiant et
    par sa forme écrite."""
    full: dict[str, list[str]] = {}
    short: dict[str, list[str]] = {}
    for key, item in items.items():
        for written in {plain(key), plain(text_of(key, item))}:
            if key not in full.setdefault(written, []):
                full[written].append(key)
            if key not in short.setdefault(defective(written), []):
                short[defective(written)].append(key)
    return full, short


def lookup(text: str, full: dict, short: dict, level_of) -> str | None:
    """L'identifiant d'un mot ou d'un verbe de référence (le plus tôt introduit, s'il y a des homographes)."""
    written = plain(text)
    keys = full.get(written) or short.get(defective(written)) or []
    if not keys and len(written) > 3 and written[-1] in "הת":  # un nom au féminin (תלמידה → תלמיד)
        keys = full.get(written[:-1]) or []
    return min(keys, key=level_of) if keys else None


def main(args: list[str]) -> None:
    size = int(args[args.index("--window") + 1]) if "--window" in args else None
    phrases = json.loads(EXTRACTION.read_text(encoding="utf-8"))["phrases"]
    words, verbs = get_dataset("word"), get_dataset("verbe")
    word_level = {k: position(value_lesson(w["value"]) or "4.09") for k, w in words.items()}
    verb_level = {k: position(value_lesson(v["value"]) or "4.09") for k, v in verbs.items()}
    word_full, word_short = index(words, lambda k, w: w["original"])
    verb_full, verb_short = index(verbs, lambda k, v: k)
    ids = sorted(phrases, key=phrase_key)

    elements: dict[str, dict] = {}
    hits: list[tuple[str, str, str]] = []  # (phrase, élément, forme brute)
    unknown = Counter()  # mots et verbes absents des tables de référence

    def add(phrase: str, key: str, surface: str, entry: dict) -> None:
        lesson = phrase.split(":")[0]
        if key not in elements:
            elements[key] = {**entry, "level": entry.get("level") or lesson, "formes": []}
        if surface not in elements[key]["formes"]:
            elements[key]["formes"].append(surface)
        hits.append((phrase, key, surface))

    for phrase in ids:
        p = phrases[phrase]
        for m in p["mots"]:
            if plain(m["base"]) in MODALS:
                continue
            key = lookup(m["base"], word_full, word_short, word_level.get)
            if key is None:
                unknown[f"mot {m['base']}"] += 1
                continue
            w = words[key]
            add(phrase, f"mot:{key}", m["surface"], {"type": "mot", "he": " ".join(NIQQUD.sub("", w["original"])
                                                                                    .split()),
                                                     "fr": w["french"], "nature": m["nature"]})
        for v in p["verbes"]:
            infinitive = plain(v["infinitif"])
            if any(modal in infinitive for modal in MODALS):
                continue
            if v["preposition"]:
                preposition = plain(v["preposition"])
                add(phrase, f"verbe_prep:{infinitive}+{preposition}",
                    f"{v['surface']} … {v['preposition_surface']}",
                    {"type": "verbe_prep", "he": f"{infinitive} + {preposition}", "fr": v["traduction"],
                     "verbe": infinitive, "preposition": preposition})
            if v["temps"] not in TENSES:
                continue
            key = lookup(infinitive, verb_full, verb_short, verb_level.get)
            if key is None:
                unknown[f"verbe {infinitive}"] += 1
                continue
            item = verbs[key]
            binyan = BINYANS.get(item["binyan"], item["binyan"])
            add(phrase, f"conjugaison:{key}:{v['temps']}", v["surface"],
                {"type": "conjugaison", "verbe": key, "temps": v["temps"], "binyan": binyan,
                 "racine": item["racine"], "famille": family(key, binyan, item["racine"], v["temps"])})
        for c in p["concepts"]:
            add(phrase, f"concept:{c['id']}", " ".join(c["mots"]),
                {"type": "concept", "level": base_lesson(c["id"]), "label": concept_label(c["id"])})
        for field, kind in (("prepositions_declinees", "preposition"), ("pronoms_objets", "pronom_objet")):
            for d in p[field]:
                base = plain(d["base"])
                add(phrase, f"{kind}:{base}", d["surface"], {"type": kind, "he": base})

    # Suivi : partout, ou de level à level + size avec --window (toujours pour une conjugaison).
    attached: dict[str, list[dict]] = {phrase: [] for phrase in ids}
    dropped = Counter()
    for phrase, key, surface in hits:
        entry, lesson = elements[key], phrase.split(":")[0]
        if entry["type"] == "conjugaison" or size is None or position(entry["level"]) <= position(lesson) <= \
                position(base_lesson(entry["level"])) + size:
            attached[phrase].append({"id": key, "surface": surface})
        else:
            dropped[entry["type"]] += 1
    rank = {t: i for i, t in enumerate(TYPES)}
    elements = {k: elements[k] for k in sorted(elements, key=lambda k: (rank[elements[k]["type"]],
                                                                        position(base_lesson(elements[k]["level"])),
                                                                        k))}
    result = [{"id": phrase, "lesson": phrase.split(":")[0], "he": phrases[phrase]["he"],
               "elements": sorted(attached[phrase], key=lambda e: rank[elements[e["id"]]["type"]])}
              for phrase in ids]
    OUTPUT.write_text(json.dumps({"window": size, "elements": elements, "phrases": result}, ensure_ascii=False,
                                 indent=1), encoding="utf-8")

    print(f"{len(result)} phrases, " + (f"fenêtre +{size}" if size is not None else "sans fenêtre"))
    for t in TYPES:
        print(f"{t} : {sum(1 for e in elements.values() if e['type'] == t)} éléments, "
              f"{sum(1 for p in result for e in p['elements'] if elements[e['id']]['type'] == t)} rattachements, "
              f"{dropped[t]} hors fenêtre")
    print(f"phrases sans élément : {sum(1 for p in result if not p['elements'])}")
    print(f"absents des tables de référence ({sum(unknown.values())}) :",
          " ; ".join(f"{k} ×{n}" for k, n in unknown.most_common(60)))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1:])
