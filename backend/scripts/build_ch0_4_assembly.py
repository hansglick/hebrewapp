"""Assemblage des chapitres 0 à 4 dans le modèle du chapitre 0 (cf. demande explicite du user, 2026-11-22/23) : les
éléments avec leur fiche et leurs rôles, les phrases simples avec leurs tokens et leurs occurrences.

Conjugaison (user, 2026-11-23) : une seule fiche par binyan × temps, avec à l'intérieur ses moules les plus fréquents
(data/conjugation_summaries_ch2_4.json, qui contient aussi les fiches des chapitres 0 et 1 enrichies) ; l'élément est
la fiche : conjugaison:<binyan>:<temps> → recap:<binyan>:<temps>, conjugaison:imperatif pour tous les binyans. Les
éléments binyan × famille × temps du chapitre 0 et leurs fiches (element_cards.json, element_cards_ch1.json) sont
ramenés à ce modèle.

Sources : data/elements.json + data/sentence_data.json (chapitre 0, inchangés), data/ch1_4_positions.json (chapitres 1
à 4), data/ch1_4_vocab_elements.json (mots, verbes + préposition), data/interrogative_card.json (interrogatifs),
scripts.concept_roles_ch1_4 (rôles des concepts), les fiches concept (element_cards*.json : la version la plus récente
d'une fiche l'emporte), declension_cards.json, conjugation_summaries_ch2_4.json.

Écrit data/elements_ch0_4.json, data/sentence_data_ch0_4.json et data/fiches_ch0_4.json ({fiche: contenu}) ; aucun
autre fichier n'est modifié. Usage : python -m scripts.build_ch0_4_assembly
"""

import json
from collections import Counter

from app.config import DATA_DIR
from scripts.build_ch1_4_concepts import catalog
from scripts.build_element_data import PREPOSITIONS
from scripts.element_positions import role_list
from scripts.revision_scope import base_lesson, position

POSITIONS = DATA_DIR / "ch1_4_positions.json"
VOCABULARY = DATA_DIR / "ch1_4_vocab_elements.json"
INTERROGATIVES = DATA_DIR / "interrogative_card.json"
CARDS = ("element_cards.json", "element_cards_ch1.json", "element_cards_ch2_4.json")
DECLENSIONS = DATA_DIR / "declension_cards.json"
SUMMARIES = DATA_DIR / "conjugation_summaries_ch2_4.json"
VERBS = DATA_DIR / "item_verbe.json"
OUT_ELEMENTS = DATA_DIR / "elements_ch0_4.json"
OUT_SENTENCES = DATA_DIR / "sentence_data_ch0_4.json"
OUT_FICHES = DATA_DIR / "fiches_ch0_4.json"
FRENCH = {**PREPOSITIONS, "על": "sur, au sujet de", "אצל": "chez", "על יד": "à côté de", "כמו": "comme",
          "בלי": "sans", "בין": "entre", "לפני": "avant, devant", "בגלל": "à cause de", "בשביל": "pour",
          "מאחורי": "derrière", "מול": "en face de", "אחרי": "après", "נגד": "contre"}
# 2.36:24 « ידעתי ש"יחטפו" אותה מהר » : le guillemet a empêché le code de placer יחטפו (token 9, après ש").
HAND_CONJUGATION = {"2.36:24": {"forme": "יחטפו", "infinitif": "לחטוף", "temps": "futur", "binyan": "paal",
                                "sujet": "", "pronom": "ils", "genre": "masculin", "nombre": "pluriel",
                                "roles": {"verbe": [[9, 2, 7]]}}}
HAND_VERB = {"2.36:24": [[9, 2, 7]]}  # le verbe complété par אותה


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def earlier(a: str, b: str) -> str:
    return a if not b or (a and position(a) <= position(b)) else b


def conjugation_id(binyan: str, tense: str) -> str:
    return "conjugaison:imperatif" if tense == "imperatif" else f"conjugaison:{binyan}:{tense}"


def roles_of(key: str, kind: str) -> list[dict]:
    return [{"id": role, "libelle": label} for role, label in role_list(key, kind)]


def hand_fixes(sentences: dict, verbs: dict) -> None:
    for sid, o in HAND_CONJUGATION.items():
        s = sentences[sid]
        o = {"element": conjugation_id(o["binyan"], o["temps"]), **o, "traduction": verbs[o["infinitif"]]["traduction"]}
        s["occurrences"].insert(2, o)
    for sid, refs in HAND_VERB.items():
        for o in sentences[sid]["occurrences"]:
            if o.pop("a_placer", None) is not None:
                o["roles"]["verbe"] = refs


def main() -> None:
    elements0, sentences0 = load(DATA_DIR / "elements.json"), load(DATA_DIR / "sentence_data.json")
    later, verbs = load(POSITIONS), load(VERBS)
    vocabulary, questions = load(VOCABULARY)["elements"], load(INTERROGATIVES)
    cards = {}
    for name in CARDS:
        cards |= load(DATA_DIR / name)
    declensions, summaries = load(DECLENSIONS), load(SUMMARIES)
    concepts = catalog()

    # Phrases : le chapitre 0 ramené aux fiches binyan × temps, puis les chapitres 1 à 4.
    sentences = {}
    for sid, s in sentences0.items():
        s = {**s, "occurrences": [dict(o) for o in s["occurrences"]]}
        for o in s["occurrences"]:
            if o["element"].startswith("conjugaison:"):
                binyan, _, tense = o["element"].split(":")[1:]
                o["element"], o["binyan"], o["temps"] = conjugation_id(binyan, tense), binyan, tense
        sentences[sid] = s
    for sid, s in later.items():
        s = {k: v for k, v in s.items() if k != "lesson"} | {"lesson": s["lesson"]}
        s["occurrences"] = [{k: v for k, v in o.items() if k != "fiche"} for o in s["occurrences"]]
        sentences[sid] = s
    hand_fixes(sentences, verbs)

    # Éléments : première apparition et verbes de chaque élément de conjugaison.
    first, seen_verbs = {}, {}
    for sid, s in sentences.items():
        for o in s["occurrences"]:
            first[o["element"]] = earlier(first.get(o["element"], ""), s["lesson"])
            if o["element"].startswith("conjugaison:"):
                seen_verbs.setdefault(o["element"], {})[o["infinitif"]] = None
    elements, missing = {}, Counter()
    for key in sorted(first, key=lambda k: (position(first[k]), k)):
        kind, name = key.split(":", 1)
        if kind == "conjugaison":
            binyan, tense = ("", "imperatif") if name == "imperatif" else name.split(":")
            e = {"type": kind, "level": first[key], "binyan": binyan, "temps": tense,
                 "verbes": list(seen_verbs[key]), "fiche": key.replace("conjugaison:", "recap:")}
        elif key in elements0:
            e = dict(elements0[key])
        elif kind in ("mot", "verbe"):
            v = vocabulary[key]
            e = {"type": kind, "level": v["level"], "he": v["he"], "fr": v["fr"]}
            e |= {"nature": v["nature"]} if kind == "mot" else {}
            e["fiche"] = ""
        elif kind == "interrogatif":
            e = {k: v for k, v in questions["elements"][key].items() if k != "roles"}
        elif kind in ("preposition", "pronom_objet"):
            e = {"type": kind, "level": first[key], "base": name, "fr": FRENCH[name], "fiche": f"declinaison:{name}"}
        else:
            e = {"type": kind, "level": base_lesson(name), "concept": name, "libelle": concepts[name]["titre"],
                 "fiche": key}
        if kind == "concept" and "roles" not in e:
            e["roles"] = [{"id": role, "libelle": label} for role, label in concepts[name]["roles"]]
        e.setdefault("roles", roles_of(key, kind))
        elements[key] = e
        if e["fiche"] and e["fiche"] not in cards | declensions | summaries and e["fiche"] != "interrogatifs":
            missing[e["fiche"]] += 1

    # Fiches : concept (dernière version), déclinaison (une par base), interrogatifs, conjugaison binyan × temps.
    used = {e["fiche"] for e in elements.values()}
    fiches = {k: v for k, v in cards.items() if k in used and v["type"] in ("concept", "declinaison_autre")}
    fiches |= {k: v for k, v in declensions.items() if k in used}
    fiches |= {"interrogatifs": questions["interrogatifs"]} | summaries

    OUT_ELEMENTS.write_text(json.dumps(elements, ensure_ascii=False, indent=1), encoding="utf-8")
    OUT_SENTENCES.write_text(json.dumps(sentences, ensure_ascii=False, indent=1), encoding="utf-8")
    OUT_FICHES.write_text(json.dumps(fiches, ensure_ascii=False, indent=1), encoding="utf-8")
    occurrences = Counter(o["element"].split(":")[0] for s in sentences.values() for o in s["occurrences"])
    print(f"{len(elements)} éléments :", dict(Counter(e["type"] for e in elements.values())))
    print(f"{len(sentences)} phrases simples, occurrences :", dict(occurrences))
    print(f"{len(fiches)} fiches :", dict(Counter(k.split(":")[0] for k in fiches)))
    print("fiche manquante :", dict(missing) or "aucune")
    print("à placer :", sum("a_placer" in o for s in sentences.values() for o in s["occurrences"]))
    print("sans phrase :", [k for k in fiches if k not in used])


if __name__ == "__main__":
    main()
