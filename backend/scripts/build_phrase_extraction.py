"""Relevé par Sol des éléments de chaque phrase des leçons (cf. demande explicite du user, mémoire
concept-restructuring) ; le code en tirera ensuite les éléments et leurs levels (scripts.build_revision_phrase_elements).

Deux appels par leçon (Sol, EVALUATOR), sans liste de candidats :
- relevé : les noms communs et les adjectifs (forme brute, forme de base), chaque forme verbale (infinitif, temps,
  préposition régie et traduction du couple), les prépositions déclinées et les pronoms objets déclinés (forme brute,
  préposition de base) ; seule une liste d'expressions de plusieurs mots de item_word.json est donnée ;
- concepts : parmi les concepts de la liste filtrée (scripts.build_revision_concept_pool, sans 0.08, 0.18, 0.26)
  dont la leçon est entre L-window et L (--window, WINDOW par défaut), ceux que chaque phrase emploie, avec leurs mots.
Le code vérifie que chaque forme brute est recopiée de la phrase et que chaque concept est un candidat ; une erreur
est signalée, l'élément écarté.

Résultat : data/phrase_extraction.json, {"window", "phrases": {identifiant de phrase: {"he", "mots", "verbes",
"prepositions_declinees", "pronoms_objets", "concepts"}}} ; les leçons données remplacent les leurs. Aucun autre
fichier n'est modifié.

Avec --old-concepts (plus de fenêtre, cf. demande explicite du user, 2026-11-17) : seulement l'appel concepts, pour
les concepts que la fenêtre écartait (leçon + window < L) ; ceux trouvés s'ajoutent aux concepts déjà relevés, le
reste de l'extraction est inchangé. Avec --dry en plus : les chiffres, sans appel.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.build_phrase_extraction 0.01-0.48 [--window 25]
                          .venv/Scripts/python.exe -m scripts.build_phrase_extraction 0.01-0.48 --old-concepts [--dry]
"""

import asyncio
import json
import re
import sys
from typing import Literal

from openai import AsyncOpenAI
from pydantic import BaseModel, Field

from app.config import DATA_DIR, OPENAI_API_KEY
from app.data_loader import get_dataset
from app.revision_agent.config import EVALUATOR
from scripts.build_revision_concept_pool import concept_catalog
from scripts.revision_scope import base_lesson, order, phrase_key, position

OUTPUT = DATA_DIR / "phrase_extraction.json"
WINDOW = 25  # un concept est cherché de sa leçon à sa leçon + WINDOW (cf. demande explicite du user)
NOT_CONCEPTS = {"0.08", "0.18", "0.26"}  # devenus des prépositions (cf. demande explicite du user)
PARALLEL = 10
RETRIES = 3
NIQQUD = re.compile(r"[֑-ׇ]")
PRICE_IN, PRICE_OUT = 2 / 1e6, 10 / 1e6  # $ par jeton (gpt-6.1-sol)

EXTRACT_PROMPT = """Tu es un linguiste spécialiste de la morphologie et de la syntaxe de l'hébreu israélien moderne.
On te donne les phrases d'une leçon d'hébreu, chacune avec un identifiant, et une liste d'expressions de
vocabulaire de plusieurs mots (noms composés, état construit : בית ספר, חנות בגדים…).

Pour chaque phrase, relève :

1. mots : les noms communs et les adjectifs, et eux seuls (pas d'adverbe, de verbe, de nom propre, de pronom, de
   nombre, de préposition ni de mot interrogatif). Pour chacun :
   - surface : le mot exactement tel qu'il est écrit dans la phrase, avec ses préfixes ;
   - base : sa forme la plus simple, sans nikkoud, sans article ni préfixe (ה, ו, ב, כ, ל, מ, ש), au singulier, au
     masculin pour un adjectif, à l'état absolu, sans suffixe possessif (ביתי → בית) ;
   - nature : "nom" ou "adjectif".
   Si plusieurs mots de la phrase forment une expression de la liste, relève l'expression entière (surface : les
   mots tels qu'écrits ; base : l'expression de la liste). Un participe employé comme nom ou comme adjectif (מוכר
   « vendeur », מורה « professeur ») est un mot, pas un verbe : tiens compte du sens.

2. verbes : chaque forme verbale (conjuguée ou infinitif). Pour chacune :
   - surface : le mot exactement tel qu'il est écrit, avec ses préfixes ;
   - infinitif : l'infinitif du verbe, écrit sans nikkoud, en écriture pleine (להיכנס, להימצא) ;
   - temps : "present", "passe", "futur", "imperatif" ou "infinitif" ; un impératif négatif (אל + futur) est
     "futur" ;
   - preposition : la préposition que ce verbe régit dans cette phrase, sous sa forme de base (ל, ב, מ, על, עם,
     אל…), qu'elle soit un mot séparé, un préfixe (לאמא, בבית) ou déclinée (לי, איתו, עליו) ; "" s'il n'en régit
     aucune. Une préposition qui introduit un simple complément de lieu ou de temps, sans lien avec le sens du
     verbe, n'est pas régie. את, la marque du complément d'objet direct défini, ne compte jamais ;
   - preposition_surface : le mot où elle apparaît, tel qu'écrit dans la phrase, sinon "" ;
   - traduction : si preposition n'est pas vide, le sens du couple infinitif + préposition en français, avec la
     préposition française correspondante (לחכות ל → « attendre quelqu'un / quelque chose » ; לדבר עם → « parler
     avec »), sinon "".

3. prepositions_declinees : les prépositions déclinées (préposition + suffixe de personne : לי, לנו, שלו, אצלה…)
   qui n'introduisent PAS le complément d'un verbe (יש לי, קר לנו, הספר שלי). Pour chacune : surface (tel
   qu'écrit) et base (la préposition non déclinée : ל, של, אצל…).

4. pronoms_objets : les prépositions déclinées qui introduisent le complément d'un verbe (אותו, נותן לו, מדבר
   איתו, חושב עליה). Pour chacun : surface et base (את, ל, עם, על…).

Une préposition non déclinée (לתל אביב, בבית) n'est ni une préposition déclinée ni un pronom objet."""

CONCEPT_PROMPT = """Tu es un professeur d'hébreu. On te donne les phrases d'une leçon, chacune avec un identifiant, et
une liste de concepts de grammaire (identifiant, intitulé, explication). Pour chaque phrase, donne les concepts
qu'elle emploie réellement, tels que décrits (une phrase peut n'en employer aucun). Pour chacun : l'identifiant du
concept et les mots de la phrase qui le portent, recopiés exactement. Ne rattache un concept que si la phrase en est
un exemple clair ; n'utilise que les identifiants de la liste."""


class Word(BaseModel):
    surface: str = Field(description="Le mot (ou l'expression) tel qu'écrit dans la phrase")
    base: str = Field(description="Sa forme la plus simple, sans nikkoud")
    nature: Literal["nom", "adjectif"]


class Verb(BaseModel):
    surface: str = Field(description="La forme verbale telle qu'écrite dans la phrase")
    infinitif: str = Field(description="L'infinitif, sans nikkoud, en écriture pleine")
    temps: Literal["present", "passe", "futur", "imperatif", "infinitif"]
    preposition: str = Field(description="La préposition régie, forme de base, ou chaîne vide")
    preposition_surface: str = Field(description="Le mot où elle apparaît, ou chaîne vide")
    traduction: str = Field(description="Le sens du couple infinitif + préposition en français, ou chaîne vide")


class Declined(BaseModel):
    surface: str = Field(description="La forme déclinée telle qu'écrite dans la phrase")
    base: str = Field(description="La préposition non déclinée")


class PhraseExtract(BaseModel):
    id: str
    mots: list[Word]
    verbes: list[Verb]
    prepositions_declinees: list[Declined]
    pronoms_objets: list[Declined]


class LessonExtract(BaseModel):
    phrases: list[PhraseExtract]


class ConceptUse(BaseModel):
    concept: str
    mots: list[str] = Field(description="Les mots de la phrase qui portent le concept, tels qu'écrits")


class PhraseConcepts(BaseModel):
    id: str
    concepts: list[ConceptUse]


class LessonConcepts(BaseModel):
    phrases: list[PhraseConcepts]


def expressions() -> list[str]:
    """Les expressions de plusieurs mots de item_word.json, sans nikkoud."""
    found = []
    for w in get_dataset("word").values():
        bare = " ".join(NIQQUD.sub("", w["original"]).split())
        if " " in bare and bare not in found:
            found.append(bare)
    return found


async def call(client, limit, usage, prompt: str, text: str, schema):
    for attempt in range(RETRIES):
        try:
            async with limit:
                response = await client.responses.parse(
                    model=EVALUATOR["model"],
                    reasoning={"effort": EVALUATOR["effort"]},
                    input=[{"role": "system", "content": prompt}, {"role": "user", "content": text}],
                    text_format=schema,
                )
            usage[0] += response.usage.input_tokens
            usage[1] += response.usage.output_tokens
            return response.output_parsed
        except Exception as error:  # noqa: BLE001 — relance, puis abandon signalé
            print(f"   ! appel échoué ({attempt + 1}/{RETRIES}) : {error}", flush=True)
    raise SystemExit("appel abandonné")


def inside(surface: str, hebrew: str) -> bool:
    return bool(surface) and surface in hebrew


async def lesson(client, limit, usage, code: str, size: int, catalog: dict, multiword: list[str]) -> dict:
    ids = {f"{code}:{i}": p["hebrew"] for i, p in enumerate(get_dataset("phrase")[code])}
    phrases = "Phrases :\n" + "\n".join(f"{i} : {h}" for i, h in ids.items())
    candidates = {k: v for k, v in catalog.items()
                  if position(base_lesson(k)) <= position(code) <= position(base_lesson(k)) + size}
    extract_task = call(client, limit, usage, EXTRACT_PROMPT,
                        phrases + "\n\nExpressions de plusieurs mots :\n" + "\n".join(multiword), LessonExtract)
    if candidates:
        concept_text = phrases + "\n\nConcepts :\n" + "\n".join(f"- {k} | {title} | {explanation}"
                                                                  for k, (title, explanation) in candidates.items())
        extract, concepts = await asyncio.gather(extract_task, call(client, limit, usage, CONCEPT_PROMPT,
                                                                    concept_text, LessonConcepts))
    else:
        extract, concepts = await extract_task, LessonConcepts(phrases=[])
    problems = [f"phrase non relevée : {i}" for i in ids if i not in {p.id for p in extract.phrases}]
    found = {i: {"he": h, "mots": [], "verbes": [], "prepositions_declinees": [], "pronoms_objets": [],
                 "concepts": []} for i, h in ids.items()}
    for p in extract.phrases:
        if p.id not in ids:
            problems.append(f"phrase inconnue : {p.id}")
            continue
        hebrew, entry = ids[p.id], found[p.id]
        for field in ("mots", "verbes", "prepositions_declinees", "pronoms_objets"):
            for item in getattr(p, field):
                if inside(item.surface, hebrew):
                    entry[field].append(item.model_dump())
                else:
                    problems.append(f"{p.id} : {field} « {item.surface} » n'est pas dans la phrase")
        for v in entry["verbes"]:
            if v["preposition_surface"] and not inside(v["preposition_surface"], hebrew):
                problems.append(f"{p.id} : préposition « {v['preposition_surface']} » n'est pas dans la phrase")
    for p in concepts.phrases:
        if p.id not in ids:
            continue
        for c in p.concepts:
            if c.concept not in candidates:
                problems.append(f"{p.id} : concept hors liste « {c.concept} »")
            elif not c.mots or not all(inside(w, ids[p.id]) for w in c.mots):
                problems.append(f"{p.id} : mots du concept {c.concept} absents de la phrase : {c.mots}")
            else:
                found[p.id]["concepts"].append({"id": c.concept, "mots": c.mots})
    count = {f: sum(len(e[f]) for e in found.values()) for f in ("mots", "verbes", "prepositions_declinees",
                                                                  "pronoms_objets", "concepts")}
    print(f"{code} : {len(ids)} phrases, {len(candidates)} concepts candidats ; " +
          ", ".join(f"{n} {f}" for f, n in count.items()) + f" ; {len(problems)} anomalie(s)", flush=True)
    for problem in problems:
        print("   -", problem)
    return found


def concept_text(ids: dict, candidates: dict) -> str:
    return ("Phrases :\n" + "\n".join(f"{i} : {h}" for i, h in ids.items()) + "\n\nConcepts :\n" +
            "\n".join(f"- {k} | {title} | {explanation}" for k, (title, explanation) in candidates.items()))


async def old_concepts(client, limit, usage, code: str, size: int, catalog: dict, dry: bool) -> dict:
    """Les concepts de la leçon code que la fenêtre écartait (leçon du concept + size < code), par phrase."""
    ids = {f"{code}:{i}": p["hebrew"] for i, p in enumerate(get_dataset("phrase")[code])}
    candidates = {k: v for k, v in catalog.items() if position(base_lesson(k)) + size < position(code)}
    if not candidates:
        return {}
    if dry:
        print(f"{code} : {len(ids)} phrases, {len(candidates)} concepts anciens ({', '.join(candidates)}), "
              f"{len(concept_text(ids, candidates))} caractères", flush=True)
        return {}
    concepts = await call(client, limit, usage, CONCEPT_PROMPT, concept_text(ids, candidates), LessonConcepts)
    found, problems = {}, []
    for p in concepts.phrases:
        if p.id not in ids:
            continue
        for c in p.concepts:
            if c.concept not in candidates:
                problems.append(f"{p.id} : concept hors liste « {c.concept} »")
            elif not c.mots or not all(inside(w, ids[p.id]) for w in c.mots):
                problems.append(f"{p.id} : mots du concept {c.concept} absents de la phrase : {c.mots}")
            else:
                found.setdefault(p.id, []).append({"id": c.concept, "mots": c.mots})
    print(f"{code} : {len(ids)} phrases, {len(candidates)} concepts anciens ; "
          f"{sum(len(v) for v in found.values())} trouvés ; {len(problems)} anomalie(s)", flush=True)
    for problem in problems:
        print("   -", problem)
    return found


async def main(args: list[str]) -> None:
    size = int(args[args.index("--window") + 1]) if "--window" in args else WINDOW
    codes = []
    for i, arg in enumerate(args):
        if arg.startswith("--") or (i and args[i - 1] == "--window"):
            continue
        first, _, last = arg.partition("-")
        codes += order()[position(first):position(last or first) + 1]
    codes = sorted(set(codes), key=position)
    catalog = {k: v for k, v in concept_catalog().items() if k not in NOT_CONCEPTS}
    multiword = expressions()
    client, limit, usage = AsyncOpenAI(api_key=OPENAI_API_KEY), asyncio.Semaphore(PARALLEL), [0, 0]
    if "--old-concepts" in args:
        dry = "--dry" in args
        results = await asyncio.gather(*(old_concepts(client, limit, usage, c, size, catalog, dry) for c in codes))
        if dry:
            return
        data = json.loads(OUTPUT.read_text(encoding="utf-8"))
        for found in results:
            for phrase, concepts in found.items():
                known = {c["id"] for c in data["phrases"][phrase]["concepts"]}
                data["phrases"][phrase]["concepts"] += [c for c in concepts if c["id"] not in known]
        data["window"] = None
        OUTPUT.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, "
              f"{usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")
        return
    print(f"{len(codes)} leçons, {len(catalog)} concepts, fenêtre +{size}, {len(multiword)} expressions", flush=True)
    results = await asyncio.gather(*(lesson(client, limit, usage, c, size, catalog, multiword) for c in codes))
    data = json.loads(OUTPUT.read_text(encoding="utf-8")) if OUTPUT.exists() else {"phrases": {}}
    phrases = {k: v for k, v in data["phrases"].items() if k.split(":")[0] not in codes}
    for found in results:
        phrases.update(found)
    data = {"window": size, "phrases": {k: phrases[k] for k in sorted(phrases, key=phrase_key)}}
    OUTPUT.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(sys.argv[1:]))
