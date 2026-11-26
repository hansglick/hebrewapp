"""Étape 2 de l'exploitation d'une vidéo de cours (cf. demande explicite du user, 2026-11-24) : pour chaque fiche à
laquelle des passages du dialogue sont rattachés (sortie de scripts.video_lesson_map), une fiche synthétique écrite
d'après le verbatim, avec un prompt général, le même pour toutes les notions (user : ni guidage par fiche ni
indication des cas à distinguer). Structure voulue par le user : la règle générale de base telle que le professeur
la formule (avec, seulement s'il les distingue, 0 à 4 cas) ; des exemples ; des remarques secondaires avec exemples
(dont ce que la règle générale aurait manqué) ; des exceptions avec exemples. Pas d'introduction ni de tableau : la
fiche existante est complémentaire. Chaque partie et chaque exemple renvoient aux répliques d'où ils viennent, pour
que la fiche puisse être évaluée contre la vidéo.

Sol ne reçoit que le nom de la notion et les répliques des passages de la fiche ; le code vérifie les nombres
d'exemples, de remarques et d'exceptions, que les répliques citées sont celles des passages, que l'hébreu est en
caractères hébreux et, pour les conjugaisons et déclinaisons seulement, que chaque exemple a sa prononciation.
Écrit <audio>.fiches.json.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.video_lesson_fiche <passages.json> [--dry]
"""

import json
import re
import sys
from pathlib import Path
from typing import Literal

from openai import OpenAI
from pydantic import BaseModel

from app.config import OPENAI_API_KEY
from app.revision_agent.config import EVALUATOR
from scripts.build_declension_simplified import PRICE_IN, PRICE_OUT
from scripts.transcribe_lesson import TIMEOUT
from scripts.video_lesson_map import FICHES, title

HEBREW = re.compile(r"[א-ת]")
CITED = re.compile(r"\s*\(répliques? [^)]*\)")  # renvois écrits dans le texte : ils sont déjà dans « repliques »
PHONETIC = {"conjugaison", "declinaison"}

PROMPT = """Tu es professeur d'hébreu pour des francophones débutants. On te donne le nom d'une notion de grammaire \
et le verbatim (transcription automatique) des passages d'une vidéo de cours qui l'expliquent. Les répliques sont \
numérotées, les locuteurs ont été attribués automatiquement et peuvent être faux, l'hébreu est souvent translittéré \
en lettres latines, parfois mal entendu.

Écris une fiche de révision d'après le verbatim et seulement lui, avec exactement ces parties :
- titre : le nom de la notion, court ;
- regle : la règle générale de base, telle que le professeur la formule : explication (2 à 5 phrases qui disent \
quoi employer et quand), repliques et 1 ou 2 exemples ; puis, seulement si le professeur distingue plusieurs \
situations dans cette règle, cas : 0 à 4 cas, l'un après l'autre (libelle de quelques mots, explication en 1 à 3 \
phrases, repliques, 1 exemple) ;
- exemples : 3 à 5 exemples variés de la règle (personnes, verbes ou situations différentes) ;
- remarques : 0 à 4 remarques secondaires dites dans la vidéo : tout ce qui aide à bien employer la notion sans \
être la règle générale (une nuance de sens ou de traduction, une astuce pour retenir ou pour reconnaître une forme, \
une particularité de formation, d'orthographe ou de prononciation, une construction voisine, un point de la règle \
que tu n'as pas mis dans la règle générale) ; chacune : intitule, explication en 1 ou 2 phrases, repliques, \
1 exemple ;
- exceptions : 0 à 4 exceptions ou pièges dits dans la vidéo, là où la règle ne s'applique pas ou s'applique de \
façon inattendue ; chacune : intitule, explication en 1 ou 2 phrases, repliques, 1 exemple.

Reste bref : si la vidéo dit plus de choses que ces limites n'en permettent, garde les plus utiles à l'élève ; \
chaque information n'apparaît qu'une fois. Les repliques sont les numéros des répliques d'où vient chaque partie ; \
ne les recopie pas dans le texte. Chaque exemple : he (une phrase courte en écriture hébraïque, sans nikkoud ; \
rétablis l'orthographe des mots translittérés ou mal entendus), __PHONETIC__fr (traduction naturelle qui laisse \
voir la construction hébraïque), source (« vidéo » si l'exemple est dit dans la vidéo, avec ses repliques ; \
« ajouté » sinon, une phrase simple de la vie quotidienne, repliques vide). Préfère les exemples de la vidéo.

Pas de renvoi au support du cours (couleurs, pages, exercices), pas de nom de locuteur, pas de ponctuation finale \
dans les intitulés (libelle, intitule). Écris en français, en tutoyant l'élève ; tout mot hébreu s'écrit en \
écriture hébraïque."""

WITH_PHONETIC = "prononciation (la prononciation moderne en lettres latines, une seule), "
NO_PHONETIC = "prononciation (laisse vide), "


class Example(BaseModel):
    he: str
    prononciation: str
    fr: str
    source: Literal["vidéo", "ajouté"]
    repliques: list[int]


class Case(BaseModel):
    libelle: str
    explication: str
    repliques: list[int]
    exemple: Example


class Rule(BaseModel):
    explication: str
    repliques: list[int]
    exemples: list[Example]
    cas: list[Case]


class Note(BaseModel):
    intitule: str
    explication: str
    repliques: list[int]
    exemple: Example


class Fiche(BaseModel):
    titre: str
    regle: Rule
    exemples: list[Example]
    remarques: list[Note]
    exceptions: list[Note]


def uncite(x):
    if isinstance(x, dict):
        return {k: uncite(v) for k, v in x.items()}
    if isinstance(x, list):
        return [uncite(v) for v in x]
    return CITED.sub("", x) if isinstance(x, str) else x


def prompt(fiche: dict) -> str:
    return PROMPT.replace("__PHONETIC__", WITH_PHONETIC if fiche["famille"] in PHONETIC else NO_PHONETIC)


def numbers(passages: list[dict], fiche_id: str) -> list[int]:
    return [i for p in passages if fiche_id in p["fiches"] for i in range(p["debut"], p["fin"] + 1)]


def message(fiche: dict, turns: list[dict], nums: list[int]) -> str:
    verbatim = "\n".join(f"{i} {turns[i - 1]['locuteur']} : {' '.join(turns[i - 1]['texte'].split())}" for i in nums)
    return f"Notion : {title(fiche)}\n\nVerbatim ({len(nums)} répliques) :\n{verbatim}"


def check(f: Fiche, nums: set[int], phonetic: bool) -> list[str]:
    examples = [("règle", x) for x in f.regle.exemples] + [(f"cas « {c.libelle} »", c.exemple) for c in f.regle.cas] \
        + [("exemples", x) for x in f.exemples] + [(f"remarque « {n.intitule} »", n.exemple) for n in f.remarques] \
        + [(f"exception « {n.intitule} »", n.exemple) for n in f.exceptions]
    issues = [f"la règle a {len(f.regle.exemples)} exemples au lieu de 1 ou 2" for _ in [0]
              if not 1 <= len(f.regle.exemples) <= 2]
    issues += [f"la règle a {len(f.regle.cas)} cas au lieu de 4 au plus" for _ in [0] if len(f.regle.cas) > 4]
    issues += [f"{len(f.exemples)} exemples au lieu de 3 à 5" for _ in [0] if not 3 <= len(f.exemples) <= 5]
    issues += [f"{len(f.remarques)} remarques au lieu de 4 au plus" for _ in [0] if len(f.remarques) > 4]
    issues += [f"{len(f.exceptions)} exceptions au lieu de 4 au plus" for _ in [0] if len(f.exceptions) > 4]
    labels = [c.libelle for c in f.regle.cas] + [n.intitule for n in f.remarques + f.exceptions]
    issues += [f"l'intitulé « {s} » finit par une ponctuation" for s in labels if s.rstrip()[-1:] in ":;.,"]
    cited = f.regle.repliques + [n for c in f.regle.cas for n in c.repliques] \
        + [n for x in f.remarques + f.exceptions for n in x.repliques] \
        + [n for _, x in examples for n in x.repliques]
    issues += [f"la réplique {n} n'est pas dans le verbatim" for n in sorted(set(cited) - nums)]
    for name, x in examples:
        issues += [f"{name} : « {x.he} » n'est pas en écriture hébraïque" for _ in [0] if not HEBREW.search(x.he)]
        issues += [f"{name} : « {x.he} » vient de la vidéo sans réplique" for _ in [0]
                   if x.source == "vidéo" and not x.repliques]
        issues += [f"{name} : « {x.he} » n'a pas de prononciation" for _ in [0] if phonetic and not x.prononciation]
    return issues


def main(args: list[str]) -> None:
    source = Path(args[0])
    mapping = json.loads(source.read_text(encoding="utf-8"))
    turns = json.loads(source.with_name(source.name.replace(".passages.json", ".dialogue.json"))
                       .read_text(encoding="utf-8"))
    fiches = json.loads(FICHES.read_text(encoding="utf-8"))
    todo = {k: numbers(mapping["passages"], k) for k in mapping["fiches"]}
    todo = {k: v for k, v in todo.items() if v}
    print(f"{len(todo)} fiches : " + ", ".join(f"{k} ({len(v)} répliques)" for k, v in todo.items()))
    if "--dry" in args:
        for k, nums in todo.items():
            print(f"\n===== prompt =====\n{prompt(fiches[k])}\n\n----- message ({k}) -----\n"
                  f"{message(fiches[k], turns, nums)[:1500]}\n…")
        return
    client, usage, results = OpenAI(api_key=OPENAI_API_KEY, timeout=TIMEOUT, max_retries=1), [0, 0], {}
    for k, nums in todo.items():
        note, phonetic = "", fiches[k]["famille"] in PHONETIC
        for _ in range(2):
            response = client.responses.parse(
                model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
                input=[{"role": "system", "content": prompt(fiches[k])},
                       {"role": "user", "content": message(fiches[k], turns, nums) + note}], text_format=Fiche)
            usage[0] += response.usage.input_tokens
            usage[1] += response.usage.output_tokens
            issues = check(response.output_parsed, set(nums), phonetic)
            if not issues:
                break
            note = "\n\nTa réponse précédente a été refusée : " + " ; ".join(issues) + ". Donne de nouveau la réponse."
        results[k] = {**uncite(response.output_parsed.model_dump()), "repliques": nums, "refus": issues}
        print(f"{k} : {len(results[k]['regle']['cas'])} cas, {len(results[k]['remarques'])} remarques, "
              f"{len(results[k]['exceptions'])} exceptions, refus : {issues or 'aucun'}")
    out = source.with_name(source.name.replace(".passages.json", ".fiches.json"))
    out.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{out}\n{usage[0]} jetons en entrée, {usage[1]} en sortie, "
          f"{usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1:])
