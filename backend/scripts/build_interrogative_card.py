"""La fiche commune des mots interrogatifs, enrichie des interrogatifs nouveaux des chapitres 1 à 4 (cf. demande
explicite du user, 2026-11-21 : un élément pour chacun des 7 nouveaux, même rares ; les quatre « préposition + כמה »
regroupés dans la fiche sous une seule règle ; fiche écrite à la main, sans Sol).

Part de la fiche du chapitre 0 (scripts.build_reference_cards.question_card, inchangée) et ajoute : les nouveaux
éléments, deux puces (préposition + כמה, מהו / מהי / מהם / מהן) et leurs lignes de tableau ; chaque ajout porte
« ajout » : « ch1-4 ». Les exemples sont des questions du cours (relevé data/ch1_4_interrogatives.json, d'où viennent
aussi le niveau des nouveaux éléments : la leçon de leur première question).

Ajout (cf. demande explicite du user, 2026-11-22) : les 10 interrogatifs que Sol a employés en générant les questions
des chapitres 1 à 4 sans qu'ils soient des éléments (ממתי, עד מתי, על מי…) ; leur niveau et leur exemple viennent des
questions générées (data/ch1_4_questions.json), deux puces de plus (préposition + מתי, préposition + כמה hors durée).

Écrit data/interrogative_card.json : {"interrogatifs": fiche (format de element_cards.json), "elements":
{identifiant: élément au format de data/elements.json}} ; aucun autre fichier n'est modifié. Aucun appel.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.build_interrogative_card
"""

import json
import sys

from app.config import DATA_DIR
from scripts.build_reference_cards import details, ex, point, question_card

RELEVE = DATA_DIR / "ch1_4_interrogatives.json"
QUESTIONS = DATA_DIR / "ch1_4_questions.json"
OUTPUT = DATA_DIR / "interrogative_card.json"
ADDED = {"ajout": "ch1-4"}
# Les nouveaux éléments : forme de l'élément → (traduction, formes d'accord, phrase d'exemple du cours).
NEW = {
    "על שם מי": ("au nom de qui ?", ["על שם מי"], "1.01:19"),
    "אצל מי": ("chez qui ?", ["אצל מי"], "1.12:13"),
    "לפני כמה": ("il y a combien (de temps) ?", ["לפני כמה"], "1.17:8"),
    "אחרי כמה": ("au bout de combien (de temps) ?", ["אחרי כמה"], "1.25:15"),
    "בעוד כמה": ("dans combien de temps ?", ["בעוד כמה"], "2.09:15"),
    "בתוך כמה": ("en combien de temps ? (délai)", ["בתוך כמה"], "4.08:1"),
    "מהו": ("quel est ? quels sont ?", ["מהו", "מהי", "מהם", "מהן"], "4.06:18"),
}
# Les interrogatifs des questions générées : forme → (traduction, formes d'accord, phrase dont la question sert
# d'exemple).
FROM_QUESTIONS = {
    "על מי": ("sur qui ? de qui ?", ["על מי"], "1.30:0"),
    "במי": ("de qui ? contre qui ? en qui ?", ["במי"], "1.19:1"),
    "ממתי": ("depuis quand ?", ["ממתי"], "1.20:10"),
    "עד מתי": ("jusqu'à quand ?", ["עד מתי"], "2.30:1"),
    "למתי": ("pour quand ? à quand ?", ["למתי"], "2.23:14"),
    "בכמה": ("pour combien ? (prix) de combien ?", ["בכמה"], "1.15:11"),
    "לכמה": ("pour combien (de personnes, de temps) ?", ["לכמה"], "2.30:0"),
    "עד כמה": ("à quel point ?", ["עד כמה"], "2.46:2"),
    "עד איפה": ("jusqu'où ?", ["עד איפה"], "1.41:8"),
    "אחרי איזה": ("après quel(le)(s) ?", ["אחרי איזה", "אחרי איזו", "אחרי אילו"], "2.18:4"),
}
DURATION = ("לפני כמה", "אחרי כמה", "בעוד כמה", "בתוך כמה")


def lesson_key(pid: str) -> tuple[int, int, int]:
    code, rank = pid.split(":")
    chapter, lesson = code.split(".")
    return int(chapter), int(lesson), int(rank)


def course_example(releve: dict, pid: str) -> dict:
    p = releve[pid]
    return ex(p["he"].replace(" ?", "?"), p["fr"])


def elements(releve: dict) -> dict:
    first = {}
    for pid in sorted(releve, key=lesson_key):
        for x in releve[pid]["interrogatifs"]:
            if x["nouveau"]:
                first.setdefault(x["element"], pid.split(":")[0])
    missing = [he for he in NEW if he not in first]
    if missing:
        sys.exit(f"absents du relevé : {missing}")
    questions = generated()
    for pid in sorted(questions, key=lesson_key):
        for a in questions[pid]:
            for q in a["questions"]:
                first.setdefault(q["element"].removeprefix("interrogatif:"), pid.split(":")[0])
    missing = [he for he in FROM_QUESTIONS if he not in first]
    if missing:
        sys.exit(f"absents des questions : {missing}")
    roles = [{"id": "cible", "libelle": "cible de la question"}]
    return {f"interrogatif:{he}": {"type": "interrogatif", "level": first[he], "he": he, "fr": fr, "formes": formes,
                                   "fiche": "interrogatifs", "roles": roles}
            for he, (fr, formes, _) in (NEW | FROM_QUESTIONS).items()}


def generated() -> dict:
    return json.loads(QUESTIONS.read_text(encoding="utf-8"))


def question_example(questions: dict, he: str, pid: str) -> dict:
    q = next(q for a in questions[pid] for q in a["questions"] if q["element"] == f"interrogatif:{he}")
    return ex(q["question"], q["traduction"])


def enriched(releve: dict, new: dict) -> dict:
    card = question_card()
    course = card["course"]
    example = {he: course_example(releve, pid) for he, (_, _, pid) in NEW.items()}
    questions = generated()
    example |= {he: question_example(questions, he, pid) for he, (_, _, pid) in FROM_QUESTIONS.items()}
    course["points"] += [
        {**point("préposition + כמה (+ זמן)", "il y a combien de temps, au bout de combien, dans combien, en combien",
                 "Pour une durée, la préposition de temps se place devant כמה, et le nom de durée suit (זמן, "
                 "חודשים, שנים) : לפני pour le passé, אחרי pour « au bout de », בעוד pour le futur, בתוך pour un "
                 "délai. La réponse reprend la même préposition.",
                 (example["לפני כמה"], example["בעוד כמה"])), **ADDED},
        {**point("מהו / מהי / מהם / מהן", "quel est ? quelle est ? quels sont ? quelles sont ?",
                 "מה soudé au pronom הוא, היא, הם ou הן, accordé avec le nom qui suit ; surtout à l'écrit, à la "
                 "place de מה devant un nom défini.", (example["מהו"],)), **ADDED},
        {**point("ממתי · עד מתי · למתי", "depuis quand, jusqu'à quand, pour quand",
                 "La préposition se colle à מתי ou se place devant : ממתי pour le point de départ, עד מתי pour la "
                 "limite, למתי pour une date visée (reporter, réserver à). La réponse reprend la préposition : "
                 "מאתמול, עד הערב, לשבוע הבא.", (example["ממתי"], example["למתי"])), **ADDED},
        {**point("בכמה · לכמה · עד כמה", "pour combien, pour combien de, à quel point",
                 "בכמה demande un prix (vendre, acheter בכמה) ou un écart (בכמה שנים) ; לכמה demande pour combien "
                 "de personnes ou de temps ; עד כמה demande un degré.", (example["בכמה"], example["עד כמה"])),
         **ADDED},
    ]
    words, with_preposition = course["tables"]
    words["rows"].append(["מהו / מהי / מהם / מהן", NEW["מהו"][0], example["מהו"]["he"], example["מהו"]["fr"]])
    with_preposition["rows"] += [[he, (NEW | FROM_QUESTIONS)[he][0], example[he]["he"], example[he]["fr"]]
                                 for he in ("אצל מי", "על שם מי") + DURATION + tuple(FROM_QUESTIONS)]
    card["elements"] = sorted(set(card["elements"]) | set(new))
    card["details"] = details(course)
    card["ajout"] = {"statut": "enrichie", "chapitres": "1-4", "nouveaux": list(new)}
    return card


def main() -> None:
    releve = json.loads(RELEVE.read_text(encoding="utf-8"))
    new = elements(releve)
    card = enriched(releve, new)
    OUTPUT.write_text(json.dumps({"interrogatifs": card, "elements": new}, ensure_ascii=False, indent=1),
                      encoding="utf-8")
    print(f"fiche : {len(card['course']['points'])} puces, {len(card['elements'])} éléments ; "
          f"{len(new)} nouveaux : " + " ; ".join(f"{e['he']} ({e['level']})" for e in new.values()) +
          f" → {OUTPUT.name}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
