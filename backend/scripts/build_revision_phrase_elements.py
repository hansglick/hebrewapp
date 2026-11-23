"""Étape 3 de la restructuration des éléments d'une phrase (cf. demande explicite du user, mémoire
concept-restructuring) : rassemble, pour chaque phrase des leçons 0.01 → COURSE_LAST, ses éléments et le level de
chacun, sans fenêtre (l'app ne garde d'une phrase que les éléments de level L-ELEMENT_WINDOW → L+ELEMENT_WINDOW).

Éléments et levels :
- mot : un mot de item_word.json repéré dans la phrase (data/revision_phrase_tokens.json) ; level : celui de
  item_word.json. Les mots trop fréquents (dans plus de FREQUENT des phrases par leçon du périmètre) sont exclus ;
- verbe_prep : un couple verbe + préposition de data/item_verbe_prepositions.json employé dans la phrase (même non
  déclinée) ; level : la première leçon qui l'emploie ;
- concept : un concept de item_concept.json que le cours rattache à la phrase (revision_course.json), hors
  conjugaisons et prépositions ; level : son identifiant ;
- conjugaison : un verbe de item_verbe.json × un temps (présent, passé, futur, impératif ; l'infinitif n'est pas un
  temps), avec en informations son binyan, sa racine et sa famille (les particularités de la racine qui changent les
  formes de ce binyan à ce temps) ; level : la première leçon qui l'emploie ;
- preposition : une préposition (ou את, pronom objet) employée déclinée dans la phrase (revision_course.json) ;
  level : la première leçon qui l'emploie déclinée.

Le code vérifie aussi le temps donné par Sol avec les tables de conjugaison de item_verbe.json ; une forme déclinée
connue (DECLINED_FORMS, formes sans ambiguïté) présente dans une phrase mais absente du cours est ajoutée et signalée
(cf. demande explicite du user : être exhaustif).

Résultat : data/revision_phrase_elements.json, {"elements": {identifiant: {"type", "level", …}}, "phrases":
[{"id", "lesson", "he", "elements"}]} ; aucun autre fichier n'est modifié.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.build_revision_phrase_elements
"""

import json
import sys
from collections import Counter, defaultdict

from app.config import DATA_DIR
from app.data_loader import get_dataset
from app.revision_agent.checks import concept_label
from app.revision_agent.evaluation import letters
from app.revision_agent.utterances import utterances
from scripts.build_revision_vocab_occurrences import bare_forms
from scripts.revision_scope import COURSE_LAST, base_lesson, phrase_key, position, value_lesson

TOKENS = DATA_DIR / "revision_phrase_tokens.json"
CONSTRUCTIONS = DATA_DIR / "item_verbe_prepositions.json"
OUTPUT = DATA_DIR / "revision_phrase_elements.json"
FREQUENT = 0.25  # m = phrases contenant le mot / leçons du périmètre ; exclu au-delà (cf. demande explicite du user)
# Concepts du cours qui ne sont pas des concepts (cf. demande explicite du user) : 0.08 (יש לי) et 0.18 (קר לי)
# sont la préposition ל, 0.26 (appartenance) la préposition של. Les modaux (0.17) restent un concept.
NOT_CONCEPTS = {"0.08", "0.18", "0.26"}
TENSES = ("present", "passe", "futur", "imperatif")
TABLES = {"present": "present", "passe": "past", "futur": "futur"}  # tables de item_verbe.json
BINYANS = {"פעל": "paal", "פיעל": "piel", "הפעיל": "hifil", "התפעל": "hitpael", "נפעל": "nifal", "פועל": "pual",
           "הופעל": "hufal"}

# Particularités de racine (גזרה) et binyans × temps où elles changent les formes (cf. demande explicite du user :
# seules comptent les familles qui changent les formes du temps). Une racine peut en cumuler plusieurs.
ROOT_FEATURES = ("ayin-vav", "ayin-ayin", "pe-nun", "pe-yod", "pe-alef", "lamed-he", "lamed-alef", "sifflante",
                 "gutturale-1", "gutturale-2", "gutturale-3", "quadrilitere")
_ALL = set(ROOT_FEATURES) - {"sifflante", "quadrilitere"}
RELEVANT = {
    "paal": {"present": {"ayin-vav", "ayin-ayin", "lamed-he", "lamed-alef", "gutturale-3"},
             "passe": {"ayin-vav", "ayin-ayin", "lamed-he", "lamed-alef", "gutturale-1", "gutturale-3"},
             "futur": _ALL, "imperatif": _ALL},
    "piel": {t: {"lamed-he", "lamed-alef", "gutturale-2", "gutturale-3", "quadrilitere"} for t in TENSES},
    "pual": {t: {"lamed-he", "lamed-alef", "gutturale-2", "quadrilitere"} for t in TENSES},
    "hitpael": {t: {"lamed-he", "lamed-alef", "gutturale-2", "gutturale-3", "sifflante", "quadrilitere"}
                for t in TENSES},
    "hifil": {t: {"ayin-vav", "ayin-ayin", "pe-nun", "pe-yod", "lamed-he", "lamed-alef", "gutturale-1",
                  "gutturale-3"} for t in TENSES},
    "hufal": {t: {"ayin-vav", "ayin-ayin", "pe-nun", "pe-yod", "lamed-he", "lamed-alef", "gutturale-1"}
              for t in TENSES},
    "nifal": {"present": {"ayin-vav", "ayin-ayin", "pe-nun", "pe-yod", "lamed-he", "lamed-alef", "gutturale-1",
                          "gutturale-3"},
              "passe": {"ayin-vav", "ayin-ayin", "pe-nun", "pe-yod", "lamed-he", "lamed-alef", "gutturale-1",
                        "gutturale-3"},
              "futur": _ALL - {"pe-alef"}, "imperatif": _ALL - {"pe-alef"}},
}
# Verbes irréguliers : étiquette particulière aux temps où ils sortent des règles (cf. demande explicite du user).
IRREGULAR = {"ללכת": {"futur", "imperatif"}, "לתת": {"passe", "futur", "imperatif"},
             "לקחת": {"futur", "imperatif"}, "לבוא": set(), "להיות": {"present", "passe", "futur", "imperatif"}}

# Formes déclinées des prépositions, pour signaler celles que le cours n'a pas relevées.
SUFFIXES = {
    "ל": "לי לך לו לה לנו לכם לכן להם להן",
    "של": "שלי שלך שלו שלה שלנו שלכם שלכן שלהם שלהן",
    "את": "אותי אותך אותו אותה אותנו אתכם אתכן אותם אותן",
    "עם": "איתי איתך איתו איתה איתנו איתכם איתכן איתם",  # pas איתן (prénom), אתה (« tu »), אתי, אתו
    "אל": "אליי אלייך אליך אליו אליה אלינו אליכם אליכן אליהם אליהן",
    "על": "עליי עלייך עליך עליו עליה עלינו עליכם עליכן עליהם עליהן",
    "מ": "ממני ממך ממנו ממנה מכם מכן מהם מהן",
    "אצל": "אצלי אצלך אצלו אצלה אצלנו אצלכם אצלכן אצלם אצלן",
    "בשביל": "בשבילי בשבילך בשבילו בשבילה בשבילנו בשבילכם בשבילכן בשבילם בשבילן",
}
DECLINED_FORMS = {form: base for base, forms in SUFFIXES.items() for form in forms.split()}


def root_features(root: str) -> list[str]:
    r = [c for c in root.split("-") if c]
    found = set()
    if len(r) >= 4:
        found.add("quadrilitere")
    if len(r) == 3:
        if r[1] in "וי":
            found.add("ayin-vav")
        if r[1] == r[2]:
            found.add("ayin-ayin")
    if r[0] == "נ":
        found.add("pe-nun")
    if r[0] == "י":
        found.add("pe-yod")
    if r[0] == "א":
        found.add("pe-alef")
    if r[0] in "אהחע":
        found.add("gutturale-1")
    if len(r) == 3 and r[1] in "אהחער":
        found.add("gutturale-2")
    if r[-1] == "ה":
        found.add("lamed-he")
    elif r[-1] == "א":
        found.add("lamed-alef")
    elif r[-1] in "חע":
        found.add("gutturale-3")
    if r[0] in "סשצזטד":
        found.add("sifflante")
    return [f for f in ROOT_FEATURES if f in found]


def family(infinitive: str, binyan: str, root: str, tense: str) -> str:
    if tense in IRREGULAR.get(infinitive, set()):
        return "irregulier"
    relevant = RELEVANT.get(binyan, {}).get(tense, set())
    return "+".join(f for f in root_features(root) if f in relevant) or "regulier"


def main() -> None:
    tokens = json.loads(TOKENS.read_text(encoding="utf-8"))["phrases"]
    constructions = json.loads(CONSTRUCTIONS.read_text(encoding="utf-8"))
    word_data, verb_data = get_dataset("word"), get_dataset("verbe")
    course = defaultdict(list)  # identifiant de phrase → énoncés du cours
    for _, u in utterances():
        course[u["id"]].append(u)
    ids = sorted((i for i in tokens if position(i.split(":")[0]) <= position(COURSE_LAST)), key=phrase_key)
    lessons = sorted({i.split(":")[0] for i in ids}, key=position)
    problems: list[str] = []

    # Mots trop fréquents : m = nombre de phrases contenant le mot / nombre de leçons du périmètre.
    phrases_with = Counter(k for i in ids for k in {m["key"] for m in tokens[i]["mots"]})
    frequent = {k for k, n in phrases_with.items() if n / len(lessons) > FREQUENT}

    elements: dict[str, dict] = {}
    phrases = []
    for i in ids:
        lesson, he, found = i.split(":")[0], tokens[i]["he"], []

        def add(key: str, entry: dict) -> None:
            if key not in elements:
                elements[key] = entry
            elif position(lesson) < position(elements[key]["level"]) and entry["first"]:
                elements[key]["level"] = lesson
            if key not in found:
                found.append(key)

        for m in tokens[i]["mots"]:
            if m["key"] in frequent:
                continue
            w = word_data[m["key"]]
            add(f"mot:{m['key']}", {"type": "mot", "level": value_lesson(w["value"]), "he": w["original"].strip(),
                                    "fr": w["french"], "first": False})
        for v in tokens[i]["verbes"]:
            key, item = v["key"], verb_data[v["key"]]
            if v["preposition"]:
                sens = next((c["sens"] for c in constructions.get(key, []) if c["preposition"] == v["preposition"]),
                            "")
                add(f"verbe_prep:{key}+{v['preposition']}",
                    {"type": "verbe_prep", "level": lesson, "he": f"{key} + {v['preposition']}", "fr": sens,
                     "verbe": key, "preposition": v["preposition"], "first": True})
            tables = {t: {c["conjugaison"] for c in (item.get("conjugaisons") or {}).get(name, {}).values()}
                      for t, name in TABLES.items()}
            in_tables = [t for t, forms in tables.items() if bare_forms(letters(v["surface"])) & forms]
            if v["tense"] in TABLES and in_tables and v["tense"] not in in_tables:
                problems.append(f"{i} : {key} « {v['surface']} » donné au {v['tense']}, trouvé au "
                                f"{'/'.join(in_tables)} dans les tables")
            if v["tense"] in TENSES:
                binyan = BINYANS.get(item["binyan"], item["binyan"])
                add(f"conjugaison:{key}:{v['tense']}",
                    {"type": "conjugaison", "level": lesson, "verbe": key, "temps": v["tense"], "binyan": binyan,
                     "racine": item["racine"], "famille": family(key, binyan, item["racine"], v["tense"]),
                     "first": True})
        for u in course.get(i, []):
            for c in u.get("concepts") or []:
                if c["id"] not in NOT_CONCEPTS:
                    add(f"concept:{c['id']}", {"type": "concept", "level": base_lesson(c["id"]),
                                               "label": concept_label(c["id"]), "first": False})
            for p in u.get("declined_prepositions") or []:
                add(f"preposition:{p['base']}", {"type": "preposition", "level": lesson, "he": p["base"],
                                                 "first": True})
        declined = {p["he"] for u in course.get(i, []) for p in u.get("declined_prepositions") or []}
        for word in filter(None, (letters(w) for w in he.split())):
            bare = word[1:] if word.startswith("ו") and word[1:] in DECLINED_FORMS else word
            if bare in DECLINED_FORMS and bare not in declined and word not in declined:
                problems.append(f"{i} : « {word} » ({DECLINED_FORMS[bare]} déclinée) absent du cours, ajouté")
                add(f"preposition:{DECLINED_FORMS[bare]}", {"type": "preposition", "level": lesson,
                                                            "he": DECLINED_FORMS[bare], "first": True})
        phrases.append({"id": i, "lesson": lesson, "he": he, "elements": found})

    for entry in elements.values():
        del entry["first"]
    order = {"mot": 0, "verbe_prep": 1, "concept": 2, "conjugaison": 3, "preposition": 4}
    elements = {k: elements[k] for k in sorted(elements, key=lambda k: (order[elements[k]["type"]],
                                                                        position(elements[k]["level"]), k))}
    for p in phrases:
        p["elements"].sort(key=lambda k: (order[elements[k]["type"]], position(elements[k]["level"])))
    OUTPUT.write_text(json.dumps({"elements": elements, "phrases": phrases}, ensure_ascii=False, indent=1),
                      encoding="utf-8")

    print(f"{len(phrases)} phrases, {len(lessons)} leçons ; mots exclus (> {FREQUENT * len(lessons):g} phrases) : "
          f"{len(frequent)}")
    print("  ", " ".join(sorted(frequent, key=lambda k: -phrases_with[k])))
    for t in order:
        print(f"{t} : {sum(1 for e in elements.values() if e['type'] == t)} éléments, "
              f"{sum(1 for p in phrases for k in p['elements'] if elements[k]['type'] == t)} rattachements")
    print(f"phrases sans élément : {sum(1 for p in phrases if not p['elements'])}")
    print(f"{len(problems)} anomalie(s)")
    for problem in problems:
        print("   -", problem)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
