"""Assemblage des chapitres 0 à 4 dans le modèle du chapitre 0 (cf. demande explicite du user, 2026-11-22/23) : les
éléments avec leur fiche et leurs rôles, les phrases simples avec leurs tokens et leurs occurrences.

Conjugaison (user, 2026-11-23) : une seule fiche par binyan × temps, avec à l'intérieur ses moules les plus fréquents
(data/conjugation_summaries_ch2_4.json, qui contient aussi les fiches des chapitres 0 et 1 enrichies) ; l'élément est
la fiche : conjugaison:<binyan>:<temps> (fiche de même identifiant), conjugaison:imperatif pour tous les binyans. Les
éléments binyan × famille × temps du chapitre 0 et leurs fiches (element_cards.json, element_cards_ch1.json) sont
ramenés à ce modèle. Depuis le 2026-12-03, l'élément est binyan × temps × moule (scripts/conjugation_moules.py).

Sources : data/elements.json + data/sentence_data.json (chapitre 0, inchangés), data/ch1_4_positions.json (chapitres 1
à 4), data/ch1_4_vocab_elements.json (mots, verbes + préposition), data/interrogative_card.json (interrogatifs),
scripts.concept_roles_ch1_4 (rôles des concepts), les fiches concept (element_cards*.json : la version la plus récente
d'une fiche l'emporte), declension_cards.json, conjugation_summaries_ch2_4.json.

Écrit data/elements_ch0_4.json, data/sentence_data_ch0_4.json et data/fiches_ch0_4.json ({fiche: contenu}) ; aucun
autre fichier n'est modifié. Usage : python -m scripts.build_ch0_4_assembly
"""

import json
import re
from collections import Counter

from app.config import DATA_DIR
from scripts.build_ch1_4_concepts import FORMS, catalog
from scripts.build_element_data import PREPOSITIONS
from scripts.conjugation_moules import describe, split_occurrences
from scripts.video_fiches_link import OUT_VIDEO, link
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


# Mots clés d'un concept (cf. demande explicite du user, 2026-11-23) : une information générale, qui va dans la fiche et
# non dans les rôles de la phrase. Un libellé de rôle qui n'est qu'une liste de mots hébreux devient un libellé
# générique et ses mots vont dans les mots clés de la fiche ; pour les concepts sans liste, les mots clés sont donnés
# ici.
KEYWORD_LIST = re.compile(r"(?:[א-ת'\"…]+(?: [א-ת'\"…]+)*|ou|\+)(?:(?:, | ou )(?:[א-ת'\"…]+(?: [א-ת'\"…]+)*))*")
GENERIC = {"modal": "verbe modal", "etre": "verbe להיות", "negation": "négation", "autre": "l'autre",
           "preposition": "préposition", "verbe": "verbe", "etat": "adjectif d'état", "adjectif": "adjectif",
           "expression": "expression", "formule": "formule", "kakha": "second mot clé"}
KEYWORDS = {"0.33a": ["משהו", "מישהו", "מישהי"], "0.37": ["מה שלומך?", "מה שלומו?", "מה שלומכם?"],
            "0.41": ["לקבל", "אפשר לקבל"], "0.42a": ["עוד", "עדיין", "תמיד"],
            "0.48": ["לא / אין + אף פעם", "לא / אין + כלום", "לא / אין + שום דבר"],
            "2.41": ["ב + nom d'action", "תוך כדי", "בזמן ש", "כש"], "2.44": FORMS["2.44"]}


# Traduction d'un point, entre parenthèses, retirée quand elle est redondante avec l'explication du point (cf. demande
# explicite du user, 2026-11-23) : toute la fiche 1.01, et les points jugés par Sol (data/redundant_meanings.json,
# scripts.build_redundant_meanings) ; les cas limites sont conservés (user : « lorsque les cas sont limites,
# conserve »).
NO_MEANING = {"concept:1.01"}
REDUNDANT = DATA_DIR / "redundant_meanings.json"
BORDERLINE = {("concept:2.17b", "מדינה"), ("concept:4.03a", "קטע"), ("concept:4.08", "לחייב")}
# Là où la traduction est retirée, les passages de l'explication qui la redonnent, en gras (user, 2026-11-23 ;
# scripts.build_meaning_highlights).
HIGHLIGHTS = DATA_DIR / "meaning_highlights.json"
SIMPLIFIED = DATA_DIR / "declension_simplified.json"
# Leçons d'item_concept.json qui introduisent puis complètent le sujet d'une fiche (cf. demande explicite du user,
# 2026-11-24 : liste chronologique, vide si rien, pour choisir les fiches d'une leçon). Elles viennent de la provenance
# de la fiche (concept, concepts des conjugaisons, chapitre1 / chapitres2_4, harmonisation) ; LESSONS_EXTRA ajoute les
# concepts d'item_concept.json sans fiche propre, rattachés d'après leur intitulé.
LESSONS_EXTRA = {"declinaison:ל": ["0.08", "0.18"], "declinaison:של": ["0.26"], "declinaison:מ": ["0.40"],
                 "declinaison:עם": ["0.43"], "declinaison:את": ["0.36"], "interrogatif": ["0.15"],
                 "concept:0.14": ["0.10"]}


def fiche_lessons(fiche_id: str, card: dict) -> list[str]:
    found = set(LESSONS_EXTRA.get(fiche_id, [])) | set(card.get("concepts") or [])
    if card.get("concept"):
        found.add(card["concept"][:4])
    for part in (card.get("chapitre1"), card.get("chapitres2_4"), (card.get("harmonisation") or {}).get("avant", {})
                 .get("chapitre1")):
        found |= set((part or {}).get("lecons") or [])
    return sorted(found, key=lambda code: tuple(map(int, code.split("."))))


def keywords(code: str, roles: list[dict]) -> tuple[list[dict], list[str]]:
    """Les rôles aux libellés génériques et les mots clés du concept."""
    found, out = list(KEYWORDS.get(code, [])), []
    for k, r in enumerate(roles):
        label = r["libelle"]
        if code in KEYWORDS and code in ("2.41",) and k == 0 or KEYWORD_LIST.fullmatch(label):
            if code not in KEYWORDS:
                found += [w.strip(" …") for w in re.split(r", | ou ", label) if w.strip()]
            label = "mot clé" if k == 0 else GENERIC.get(r["id"], "mot clé")
        out.append({**r, "libelle": label})
    return out, list(dict.fromkeys(found))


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


def negation(tokens: list[str], i: int):
    """La référence de la négation du token i (לא, אין, ou ולא / שלא, la lettre collée à part), sinon None."""
    word = tokens[i]
    if word in ("לא", "אין"):
        return i
    if len(word) == 3 and word[0] in "וש" and word[1:] == "לא":
        return [i, 1, 3]
    return None


def double_negation(sentences: dict) -> None:
    """Concept 0.48 (double négation, cf. demande explicite du user, 2026-11-23) : la négation לא ou אין fait partie
    des mots du concept ; Sol l'a parfois laissée (אף פעם, כלום, שום דבר seuls). La plus proche avant le premier mot,
    sinon après, est ajoutée."""
    for s in sentences.values():
        for o in s["occurrences"]:
            refs = o["roles"].get("mots", []) if o["element"] == "concept:0.48" else []
            if not refs:
                continue
            index = lambda r: r if isinstance(r, int) else r[0]
            if any(negation(s["tokens"], index(r)) is not None for r in refs):
                continue
            first = min(index(r) for r in refs)
            order = list(range(first - 1, -1, -1)) + list(range(first + 1, len(s["tokens"])))
            found = next((negation(s["tokens"], i) for i in order if negation(s["tokens"], i) is not None), None)
            if found is not None:
                o["roles"]["mots"] = sorted(refs + [found], key=index)


def merge_declensions(sentences: dict) -> None:
    """Préposition déclinée et pronom objet fusionnés (cf. demande explicite du user, 2026-11-23 : la frontière, fixée
    par le mot d'à côté, verbe ou non, n'est pas tenable) : un seul élément declinaison:<base>, rôles « forme déclinée »
    et « mot lié » (le verbe complété ou le mot associé)."""
    for s in sentences.values():
        for o in s["occurrences"]:
            kind, _, base = o["element"].partition(":")
            if kind in ("preposition", "pronom_objet"):
                linked = o["roles"].get("mot_associe", []) + o["roles"].get("verbe", [])
                o["element"], o["roles"] = f"declinaison:{base}", {"forme": o["roles"].get("forme", []),
                                                                   "mot_lie": linked}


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
    double_negation(sentences)
    merge_declensions(sentences)
    split_occurrences(sentences)  # conjugaison binyan × temps × moule (user, 2026-12-03)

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
            d = describe(key)
            e = {"type": kind, "level": first[key], "binyan": d["binyan"], "temps": d["temps"], "moule": d["moule"],
                 "reference": d["reference"], "verbes": list(seen_verbs[key]),
                 "fiche": d["fiche"].replace("conjugaison:", "recap:")}
        elif key in elements0:
            e = dict(elements0[key])
        elif kind in ("mot", "verbe"):
            v = vocabulary[key]
            e = {"type": kind, "level": v["level"], "he": v["he"], "fr": v["fr"]}
            e |= {"nature": v["nature"]} if kind == "mot" else {}
            e["fiche"] = ""
        elif kind == "interrogatif":
            e = {k: v for k, v in questions["elements"][key].items() if k != "roles"}
        elif kind == "declinaison":
            e = {"type": kind, "level": first[key], "base": name, "fr": FRENCH[name], "fiche": key,
                 "roles": [{"id": "forme", "libelle": "forme déclinée"}, {"id": "mot_lie", "libelle": "mot lié"}]}
        else:
            e = {"type": kind, "level": base_lesson(name), "concept": name, "libelle": concepts[name]["titre"],
                 "fiche": key}
        if kind == "concept" and "roles" not in e:
            e["roles"] = [{"id": role, "libelle": label} for role, label in concepts[name]["roles"]]
        if "roles" not in e:
            e["roles"] = roles_of(key, kind)
        elements[key] = e
        if e["fiche"] and e["fiche"] not in cards | declensions | summaries and e["fiche"] != "interrogatifs":
            missing[e["fiche"]] += 1

    concept_keywords = {}
    for key, e in elements.items():
        if e["type"] == "concept":
            e["roles"], words = keywords(e["concept"], e["roles"])
            if words:
                concept_keywords[e["fiche"]] = words

    # Fiches : concept (dernière version), déclinaison (une par base), interrogatifs, conjugaison binyan × temps.
    used = {e["fiche"] for e in elements.values()}
    fiches = {k: v for k, v in cards.items() if k in used and v["type"] in ("concept", "declinaison_autre")}
    fiches |= {k: v for k, v in declensions.items() if k in used}
    fiches |= {"interrogatifs": questions["interrogatifs"]} | summaries
    for fiche, words in concept_keywords.items():
        fiches[fiche] = {**fiches[fiche], "mots_cles": words}
    # Un même terme peut revenir dans deux points d'une fiche (כל en 0.28) : seul le point jugé, celui dont la
    # traduction est celle jugée, est touché.
    judged = {(fiche, term): v["traduction"] for fiche, terms in load(REDUNDANT).items() for term, v in terms.items()
              if v["redondante"] and (fiche, term) not in BORDERLINE}
    highlights = load(HIGHLIGHTS)

    def removed(fiche: str, p: dict) -> bool:
        return fiche in NO_MEANING or judged.get((fiche, p["term"])) == p.get("meaning")
    for fiche, card in list(fiches.items()):
        points = (card.get("course") or {}).get("points")
        if points and any(p.get("meaning") and removed(fiche, p) for p in points):
            bold = highlights.get(fiche, {})
            points = [{**p, "meaning": "", "gras": bold.get(p["term"], [])} if p.get("meaning") and removed(fiche, p)
                      else p for p in points]
            fiches[fiche] = {**card, "course": {**card["course"], "points": points}}
    # Fiches de déclinaison allégées (cf. demande explicite du user, 2026-11-23 ; scripts.build_declension_simplified) :
    # introduction, quelques verbes avec le pronom objet, tableau, « À retenir » ; plus de points.
    for fiche, light in load(SIMPLIFIED).items():
        tables = fiches[fiche]["course"].get("tables", [])
        course = {"intro": light["intro"], "exemples": light.get("exemples", []), "points": [], "tables": tables,
                  "a_retenir": light["a_retenir"]}
        fiches[fiche] = {**fiches[fiche], "course": course}
    # Un exemple écrit avec nikkoud n'a pas besoin de sa phonétique, redondante (cf. demande explicite du user,
    # 2026-11-23).
    for fiche, card in list(fiches.items()):
        points = (card.get("course") or {}).get("points")
        if points and any(x.get("pointed") and x.get("phonetic") for p in points for x in p.get("examples", [])):
            points = [{**p, "examples": [{k: v for k, v in x.items() if not (x.get("pointed") and k == "phonetic")}
                                         for x in p.get("examples", [])]} for p in points]
            fiches[fiche] = {**card, "course": {**card["course"], "points": points}}
    unused = [k for k in fiches if k not in used]

    # Identifiant de fiche (cf. demande explicite du user, 2026-11-23) : il commence par la famille d'éléments
    # (concept, declinaison, conjugaison, interrogatif), reprise dans « famille ».
    def fiche_id(key: str) -> str:
        return "interrogatif" if key == "interrogatifs" else re.sub(r"^recap:", "conjugaison:", key)
    fiches = {fiche_id(k): {"id": fiche_id(k), "famille": fiche_id(k).split(":")[0],
                            "lecons": fiche_lessons(fiche_id(k), v), **v} for k, v in fiches.items()}
    for e in elements.values():
        e["fiche"] = fiche_id(e["fiche"]) if e["fiche"] else ""

    video = link(elements, sentences)  # fiches vidéo (user, 2026-12-03)
    OUT_VIDEO.write_text(json.dumps(video, ensure_ascii=False, indent=1), encoding="utf-8")
    OUT_ELEMENTS.write_text(json.dumps(elements, ensure_ascii=False, indent=1), encoding="utf-8")
    OUT_SENTENCES.write_text(json.dumps(sentences, ensure_ascii=False, indent=1), encoding="utf-8")
    OUT_FICHES.write_text(json.dumps(fiches, ensure_ascii=False, indent=1), encoding="utf-8")
    occurrences = Counter(o["element"].split(":")[0] for s in sentences.values() for o in s["occurrences"])
    print(f"{len(elements)} éléments :", dict(Counter(e["type"] for e in elements.values())))
    print(f"{len(sentences)} phrases simples, occurrences :", dict(occurrences))
    print(f"{len(fiches)} fiches :", dict(Counter(k.split(":")[0] for k in fiches)))
    print("fiche manquante :", dict(missing) or "aucune")
    print("à placer :", sum("a_placer" in o for s in sentences.values() for o in s["occurrences"]))
    print("sans phrase :", unused)


if __name__ == "__main__":
    main()
