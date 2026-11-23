"""Les fiches descriptives du chapitre 1 (leçons 1.01 → 1.45), hors conjugaisons (cf. demande explicite du user,
2026-11-19), sur le modèle de data/element_cards.json :
- concepts : une fiche nouvelle par concept retenu, avec les extractions partielles et les scissions demandées
  (CONCEPTS) ;
- prépositions déclinées (leçons 1.03, 1.12, 1.14, 1.28, 1.29) : une fiche par préposition, avec sa forme de
  déclinaison (1, 2 ou hybride) et son tableau (PREPOSITIONS) ; aucune ne relève des pronoms objets (formes de את) ;
- fiches existantes enrichies, par ajouts seulement (ENRICH) : 0.19 et 0.31 (1.16), 0.38a et 0.16 (1.35), 0.44 (1.25),
  les déclinaisons de אל (1.03, 1.29) et de ב (1.28).
Sol écrit chaque fiche à partir de l'explication de la leçon et de ses exemples (data/item_concept.json) ; un appel par
fiche. Les exemples sont des phrases courtes, sans nikkoud, avec des mots simples de la vie quotidienne. Pas de
surlignage à ce stade (les rôles des nouveaux concepts viendront ensuite).

Le code vérifie chaque fiche : titre, points, au moins un exemple par point (hébreu sans nikkoud, 12 mots au plus,
traduction) ; pour une préposition, les dix formes du tableau ; pour un enrichissement, au moins un point nouveau dont
le terme n'est pas déjà dans la fiche. Une fiche refusée est redemandée une fois avec la raison du refus.

Écrit dans data/element_cards_ch1.json (fichier nouveau, element_cards.json n'est pas touché) : {clé: fiche}, chaque
fiche avec « chapitre1 » : {"statut": "nouvelle" | "enrichie", "lecons": [...]} ; dans une fiche enrichie, les points
ajoutés portent « ajout »: la leçon. Avec --dry : les prompts et un message de chaque sorte, sans appel ; avec
--only clé1,clé2 : seulement ces fiches, ajoutées au fichier.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.build_chapter1_cards [--dry] [--only …]
"""

import asyncio
import json
import re
import sys

from openai import AsyncOpenAI
from pydantic import BaseModel

from app.config import DATA_DIR, OPENAI_API_KEY
from app.revision_agent.config import EVALUATOR
from scripts.element_positions import tokens

SOURCES = DATA_DIR / "item_concept.json"
CARDS = DATA_DIR / "element_cards.json"
OUTPUT = DATA_DIR / "element_cards_ch1.json"
PARALLEL = 8
PRICE_IN, PRICE_OUT = 2 / 1e6, 10 / 1e6  # $ par jeton (gpt-6.1-sol)
NIQQUD = re.compile(r"[֑-ׇ]")
HEBREW = re.compile(r"[א-ת]")
MAX_WORDS = 12
PERSONS = ["moi", "toi (masc.)", "toi (fém.)", "lui", "elle", "nous", "vous (masc.)", "vous (fém.)", "eux", "elles"]

# Concept → (leçon, partie à traiter). Une partie vide : toute la leçon.
CONCEPTS = {
    "1.01": ("1.01", ""), "1.02": ("1.02", ""),
    "1.04": ("1.04", "seulement le modal עלול (risquer de) ; ni la conjugaison de לתת et לדעת, ni אמור (traité "
                     "dans une autre fiche)"),
    "1.07": ("1.07", ""),
    "1.08": ("1.08", "la possession au passé, présentée comme une tournure (c'est une conjugaison particulière)"),
    "1.09": ("1.09", ""),
    "1.11b": ("1.11", "seulement במשך (pendant + durée précise) et sa différence avec ב devant un événement ; pas la "
                      "conjugaison des verbes en ות ni les sens de לעלות"),
    "1.17": ("1.17", ""), "1.19": ("1.19", ""), "1.20": ("1.20", ""), "1.21": ("1.21", ""), "1.22": ("1.22", ""),
    "1.23": ("1.23", "יכול au passé, présenté comme une tournure (c'est une conjugaison particulière)"),
    "1.24": ("1.24", "seulement l'expression de la lassitude avec להימאס ; pas un cours sur les prépositions ל et מ "
                     "(seulement leur place dans la tournure)"),
    "1.27": ("1.27", ""), "1.30": ("1.30", "אמור au sens de « être censé »"),
    "1.31": ("1.31", "le conditionnel, présenté comme une tournure (c'est une conjugaison particulière)"),
    "1.32": ("1.32", "seulement l'accord des adjectifs de couleur ; pas la conjugaison du piel"),
    "1.34a": ("1.34", "seulement תלוי pour exprimer la dépendance"),
    "1.34b": ("1.34", "seulement ל devant une durée pour exprimer la fréquence"),
    "1.35": ("1.35", "seulement l'identité (le même : אותו, אותה, אותם, אותן) ; pas la comparaison ni le superlatif"),
    "1.36a": ("1.36", "seulement l'expression תתחדש"),
    "1.36b": ("1.36", "seulement l'accord de מתאים pour les vêtements"),
    "1.40": ("1.40", ""), "1.41": ("1.41", ""), "1.43": ("1.43", ""),
}
# Préposition → (leçons, forme attendue).
PREPOSITIONS = {
    "אצל": (["1.12"], "1"), "על": (["1.14"], "2"),
    "מול": (["1.28"], "1"), "בגלל": (["1.28"], "1"), "נגד": (["1.28"], "1"), "בשביל": (["1.28"], "1"),
    "כמו": (["1.28", "1.35"], "1"),
    "אחרי": (["1.29"], "2"), "לפני": (["1.29"], "2"), "בלי": (["1.29"], "2"), "מאחורי": (["1.29"], "2"),
    "בין": (["1.29"], "hybride"),
}
# Fiche existante → (leçons, partie qui l'enrichit).
ENRICH = {
    "concept:0.19": (["1.16"], "les nombres cardinaux : אחד / אחת après le nom, les centaines (מאות, chiffre au "
                               "féminin), les milliers (אלפים, chiffre au masculin), 200 et 2000 au duel"),
    "concept:0.31": (["1.16"], "les nombres ordinaux : accord, article ה si le nom est défini, à partir du onzième "
                               "le cardinal avec ה"),
    "concept:0.38a": (["1.35"], "la comparaison : l'égalité avec כמו (et כמו décliné : כמוני, כמוהו), יותר מ, פחות מ"),
    "concept:0.16": (["1.35"], "le superlatif avec הכי"),
    "concept:0.44": (["1.25"], "la syntaxe des verbes de perception (le verbe qui suit se conjugue au présent)"),
    "declinaison:אל": (["1.03", "1.29"], "ל devient אל quand il se décline (après un verbe de mouvement, un verbe "
                                         "de réciprocité, certains adjectifs de direction ou de proximité) ; אל "
                                         "suit la forme 2"),
    "declinaison:ב": (["1.28"], "ב suit la forme 1, mais sa troisième personne du pluriel se calque sur להם / להן"),
}

RULES = """Règles d'écriture :
- en français simple, pour des débutants ; l'hébreu sans nikkoud ;
- chaque point : term = le mot ou la tournure hébraïque (ou un intitulé français court s'il s'agit d'une règle) ; \
meaning = son sens en français (vide pour une règle) ; rule = la règle en une phrase, sans exemple (les exemples \
vont dans examples) ; examples = au moins un exemple ;
- chaque exemple : une seule phrase d'hébreu moderne, courte (12 mots au plus), avec des mots simples de la vie \
quotidienne (la maison, la famille, les repas, les courses, l'école, le travail, les loisirs), sans nom de locuteur ; \
avec sa traduction française naturelle ; tu peux reprendre les exemples de la leçon s'ils conviennent ;
- tu ne traites que la partie demandée ; tu n'ajoutes pas de règle que l'explication ne contient pas, sauf ce qui est \
indispensable et standard pour la comprendre."""

PROMPT_CONCEPT = f"""Tu es professeur d'hébreu pour des francophones débutants. Tu écris la fiche descriptive d'un \
point de grammaire, à partir de l'explication d'une leçon et de ses exemples. La fiche contient : short (un titre \
court, 8 mots au plus) ; details (un paragraphe de 2 à 4 phrases qui résume le point) ; intro (une phrase) ; points \
(de 2 à 6 points) ; note (une remarque utile, ou vide).

{RULES}"""

PROMPT_PREPOSITION = f"""Tu es professeur d'hébreu pour des francophones débutants. Tu écris la fiche descriptive \
d'une préposition déclinée, à partir de l'explication des leçons qui la présentent. La fiche contient : short (un \
titre court : la préposition et son sens, ex. « אצל décliné : chez moi, chez toi… ») ; details (un paragraphe de 2 à \
4 phrases : le sens, l'emploi, la forme de déclinaison) ; forme (« 1 », « 2 » ou « hybride ») ; declinaison (les dix \
formes déclinées, dans l'ordre : moi, toi masc., toi fém., lui, elle, nous, vous masc., vous fém., eux, elles) ; \
intro (une phrase) ; points (de 1 à 4 points sur l'emploi : sens, verbes qui la demandent, règle particulière) ; note \
(par exemple la différence entre les deux « toi », ou vide).

La forme 1 a des suffixes simples (בשבילי, בשבילך, בשבילו) ; la forme 2 des suffixes avec yod, comme les noms au \
pluriel (לפניי, לפניך, לפניו) ; בין est hybride.

{RULES}"""

PROMPT_ENRICH = f"""Tu es professeur d'hébreu pour des francophones débutants. On te donne une fiche descriptive \
existante et l'explication d'une leçon plus avancée sur le même sujet. Tu ajoutes seulement ce que la leçon apporte \
de nouveau sur la partie indiquée : de nouveaux points (même format, chacun avec au moins un exemple), et si utile \
une phrase à ajouter à la note (sinon vide). Tu ne répètes pas un point déjà présent et tu ne modifies rien de la \
fiche.

{RULES}"""


class Example(BaseModel):
    he: str
    fr: str


class Point(BaseModel):
    term: str
    meaning: str
    rule: str
    examples: list[Example]


class ConceptCard(BaseModel):
    short: str
    details: str
    intro: str
    points: list[Point]
    note: str


class PrepositionCard(BaseModel):
    short: str
    details: str
    forme: str
    declinaison: list[str]
    intro: str
    points: list[Point]
    note: str


class Enrichment(BaseModel):
    points: list[Point]
    note_ajout: str


def source(lessons: list[str], data: dict) -> str:
    return "\n\n".join(f"Leçon {code} : {data[code]['concept']}\nExplication : {data[code]['explication']}\n"
                       f"Exemples de la leçon :\n" + "\n".join(f"- {x}" for x in data[code].get("exemples", []))
                       for code in lessons)


def check_points(points: list[Point], minimum: int) -> list[str]:
    problems = [] if len(points) >= minimum else [f"{minimum} point(s) au moins"]
    for n, p in enumerate(points, 1):
        if not p.term.strip() or not p.examples:
            problems.append(f"point {n} : un terme et au moins un exemple")
        for x in p.examples:
            if NIQQUD.search(x.he) or not HEBREW.search(x.he) or not x.fr.strip():
                problems.append(f"point {n} : exemple en hébreu sans nikkoud avec traduction ({x.he})")
            elif len(tokens(x.he)) > MAX_WORDS:
                problems.append(f"point {n} : exemple de {len(tokens(x.he))} mots, {MAX_WORDS} au plus ({x.he})")
    return problems


def course(card) -> dict:
    return {"intro": card.intro.strip(), "points": [p.model_dump() for p in card.points], "note": card.note.strip()}


def check_concept(answer: ConceptCard) -> tuple[dict | None, list[str]]:
    problems = check_points(answer.points, 2) + ([] if answer.short.strip() else ["titre vide"])
    return {"short": answer.short.strip(), "details": answer.details.strip(), "course": course(answer)}, problems


def check_preposition(base: str, expected: str, answer: PrepositionCard) -> tuple[dict | None, list[str]]:
    forms = [f.strip() for f in answer.declinaison]
    problems = check_points(answer.points, 1)
    if len(forms) != len(PERSONS) or any(NIQQUD.search(f) or not HEBREW.search(f) or " " in f for f in forms):
        problems.append(f"declinaison : dix formes d'un mot, sans nikkoud ({forms})")
    if answer.forme.strip() != expected:
        problems.append(f"forme : « {expected} » attendue pour {base}")
    card = {"base": base, "forme": answer.forme.strip(), "short": answer.short.strip(),
            "details": answer.details.strip(), "course": course(answer)}
    card["course"]["tables"] = [{"title": "La déclinaison", "columns": ["", "forme"],
                                 "rows": [[p, f] for p, f in zip(PERSONS, forms)]}]
    return card, problems


def check_enrichment(existing: dict, answer: Enrichment) -> tuple[dict | None, list[str]]:
    known = {p["term"].strip() for p in existing["course"]["points"]}
    problems = check_points(answer.points, 1)
    problems += [f"le point « {p.term} » existe déjà" for p in answer.points if p.term.strip() in known]
    return {"points": [p.model_dump() for p in answer.points], "note_ajout": answer.note_ajout.strip()}, problems


def tasks(data: dict, cards: dict) -> dict[str, dict]:
    """{clé: {prompt, message, model, check, finish}} : une tâche par fiche."""
    result = {}
    for code, (lesson, part) in CONCEPTS.items():
        message = (f"Le concept : {data[lesson]['concept']}\nPartie à traiter : {part or 'toute la leçon'}\n\n"
                   f"{source([lesson], data)}")

        def finish(card, code=code, lesson=lesson):
            return {"type": "concept", "concept": code, **card,
                    "chapitre1": {"statut": "nouvelle", "lecons": [lesson]}}
        result[f"concept:{code}"] = {"prompt": PROMPT_CONCEPT, "message": message, "model": ConceptCard,
                                     "check": check_concept, "finish": finish}
    for base, (lessons, expected) in PREPOSITIONS.items():
        message = f"La préposition : {base} (forme {expected})\n\n{source(lessons, data)}"

        def finish(card, lessons=lessons):
            return {"type": "declinaison", **card, "chapitre1": {"statut": "nouvelle", "lecons": lessons}}
        result[f"declinaison:{base}"] = {
            "prompt": PROMPT_PREPOSITION, "message": message, "model": PrepositionCard,
            "check": lambda a, base=base, expected=expected: check_preposition(base, expected, a), "finish": finish}
    for key, (lessons, part) in ENRICH.items():
        existing = cards[key]
        shown = {"short": existing.get("short", ""), "course": existing["course"]}
        message = (f"La fiche existante :\n{json.dumps(shown, ensure_ascii=False, indent=1)}\n\n"
                   f"Partie qui l'enrichit : {part}\n\n{source(lessons, data)}")

        def finish(added, existing=existing, lessons=lessons):
            card = json.loads(json.dumps(existing))
            card["course"]["points"] += [{**p, "ajout": lessons[0]} for p in added["points"]]
            if added["note_ajout"]:
                card["course"]["note"] = " ".join(x for x in (card["course"].get("note", ""), added["note_ajout"]) if x)
                card["note_ajout"] = added["note_ajout"]
            card["chapitre1"] = {"statut": "enrichie", "lecons": lessons}
            return card
        result[key] = {"prompt": PROMPT_ENRICH, "message": message, "model": Enrichment,
                       "check": lambda a, existing=existing: check_enrichment(existing, a), "finish": finish}
    return result


async def ask(client, limit, usage, task: dict, message: str):
    async with limit:
        response = await client.responses.parse(
            model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
            input=[{"role": "system", "content": task["prompt"]}, {"role": "user", "content": message}],
            text_format=task["model"])
    usage[0] += response.usage.input_tokens
    usage[1] += response.usage.output_tokens
    return task["check"](response.output_parsed)


async def run(client, limit, usage, key: str, task: dict, results: dict, refused: list) -> None:
    card, problems = await ask(client, limit, usage, task, task["message"])
    if problems:
        retry = task["message"] + "\n\nTa réponse précédente a été refusée : " + " ; ".join(problems) + \
            ". Donne de nouveau la fiche complète."
        card, problems = await ask(client, limit, usage, task, retry)
    if problems:
        refused.append(f"{key} : {' ; '.join(problems)}")
    else:
        results[key] = task["finish"](card)
    print(f"{key} : {'refusée' if problems else 'ok'}", flush=True)


async def main(args: list[str]) -> None:
    data = json.loads(SOURCES.read_text(encoding="utf-8"))
    cards = json.loads(CARDS.read_text(encoding="utf-8"))
    todo = tasks(data, cards)
    only = args[args.index("--only") + 1].split(",") if "--only" in args else []
    if only:
        todo = {k: t for k, t in todo.items() if k in only}
    print(f"{len(todo)} fiches : {sum(k.startswith('concept:') and k[8] == '1' for k in todo)} concepts, "
          f"{sum(k.startswith('declinaison:') and k not in ENRICH for k in todo)} prépositions, "
          f"{sum(k in ENRICH for k in todo)} enrichissements", flush=True)
    if "--dry" in args:
        for key in ("concept:1.11b", "declinaison:אצל", "concept:0.19"):
            print(f"\n===== {key} : prompt =====\n{todo[key]['prompt']}\n\n----- message -----\n{todo[key]['message']}")
        return
    client, limit, usage, refused, results = AsyncOpenAI(api_key=OPENAI_API_KEY), asyncio.Semaphore(PARALLEL), \
        [0, 0], [], {}
    await asyncio.gather(*(run(client, limit, usage, k, t, results, refused) for k, t in todo.items()))
    previous = json.loads(OUTPUT.read_text(encoding="utf-8")) if OUTPUT.exists() else {}
    merged = {**previous, **results}
    order = list(tasks(data, cards))
    OUTPUT.write_text(json.dumps({k: merged[k] for k in order if k in merged}, ensure_ascii=False, indent=1),
                      encoding="utf-8")
    print(f"refus : {refused or 'aucun'} → {OUTPUT.name}")
    print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(sys.argv[1:]))
