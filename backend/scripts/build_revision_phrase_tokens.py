"""Étape 2 de la restructuration des éléments d'une phrase (cf. demande explicite du user, mémoire
concept-restructuring) : repère dans chaque phrase des leçons les mots de item_word.json et les verbes de
item_verbe.json, avec, pour chaque verbe, son temps et le couple verbe + préposition employé (choisi dans
data/item_verbe_prepositions.json, cf. scripts.build_verb_prepositions).

Sol (EVALUATOR, deux appels par leçon : les mots, puis les verbes). Candidats : le vocabulaire des leçons
L-window → L+window (--window, WINDOW par défaut : plus large que la fenêtre de l'app, ELEMENT_WINDOW, pour pouvoir
l'élargir sans relancer). Le code vérifie que chaque mot est recopié de la phrase, que chaque identifiant est un
candidat et que chaque couple est dans la liste du verbe ; une préposition régie absente de la liste est seulement
signalée (champ hors_liste).

Résultat : data/revision_phrase_tokens.json, {"window", "phrases": {identifiant de phrase: {"he", "mots": [{"key",
"surface"}], "verbes": [{"key", "surface", "tense", "preposition", "hors_liste"}]}}} ; les leçons données
remplacent les leurs. Aucun autre fichier n'est modifié (les données 0.01 → 0.20 de l'app restent intactes).

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.build_revision_phrase_tokens 0.01-0.30 [--window 15]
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
from scripts.build_revision_vocab_occurrences import WORD_PROMPT, LessonAnalysis, words
from scripts.revision_scope import order, phrase_key, position, value_lesson, window

OUTPUT = DATA_DIR / "revision_phrase_tokens.json"
CONSTRUCTIONS = DATA_DIR / "item_verbe_prepositions.json"
WINDOW = 15
PARALLEL = 10  # appels simultanés
WORD = re.compile(r"[א-ת֑-ׇ\"'׳״]+")
PRICE_IN, PRICE_OUT = 2 / 1e6, 10 / 1e6  # $ par jeton (gpt-6.1-sol)

VERB_PROMPT = """Tu es un linguiste spécialiste de la morphologie et de la syntaxe de l'hébreu israélien moderne.
On te donne les phrases d'une leçon d'hébreu pour débutants, chacune avec un identifiant, et une liste de verbes
(identifiant = infinitif, infinitif avec nikkoud, sens en français, binyan, racine, puis les prépositions que ce verbe
peut régir, chacune avec son sens).

Pour chaque phrase, découpe-la en mots, dans l'ordre et sans la ponctuation. Pour chaque mot, donne :
- surface : le mot exactement tel qu'il est écrit dans la phrase ;
- lemma : sa forme de base, c'est-à-dire l'infinitif pour un verbe ; pour les autres mots, sans article ni préfixe,
  au singulier, au masculin, à l'état absolu ;
- vocab : l'identifiant du verbe de la liste dont ce mot est une forme, ou "" s'il n'en est aucun.

Un mot de la phrase est une forme d'un verbe s'il en est une forme conjuguée (présent, passé, futur, impératif)
ou l'infinitif, précédée ou non de préfixes (ו, ש, כש, ה, ב, ל, מ… et leurs combinaisons).
Le binyan compte : ללמוד (étudier, pa'al) et ללמד (enseigner, pi'el) sont deux verbes distincts.
Un nom ou un adjectif de la même racine n'est pas une forme du verbe : ספר « livre » n'est pas une forme de לספר.
Tiens compte du sens : un mot employé comme nom n'est pas une forme du verbe, même s'il s'écrit comme une forme
conjuguée (אוכל « la nourriture » n'est pas une forme de לאכול, mais אוכל « je mange / il mange » en est une).
Un mot de la phrase correspond à au plus un verbe. N'utilise que les identifiants de la liste.

Pour chaque mot qui est une forme d'un verbe de la liste, donne aussi :
- tense : le temps de la forme : "present", "passe", "futur", "imperatif" ou "infinitif" ;
- preposition : si, dans cette phrase, ce verbe régit une des prépositions de sa liste (celle qui introduit son
  complément, qu'elle soit un mot séparé, un préfixe comme dans לאמא ou בבית, ou déclinée comme dans לי, איתו,
  עליו), cette préposition telle qu'elle est écrite dans la liste ; sinon "". Une préposition qui introduit un simple
  complément de lieu ou de temps libre, sans lien avec le sens du verbe, n'est pas régie : réponds "". את, la marque
  du complément d'objet direct défini, ne compte jamais ;
- hors_liste : si ce verbe régit dans cette phrase une préposition qui n'est pas dans sa liste (autre que את), cette
  préposition sous sa forme de base ; sinon "".
Pour un mot qui n'est pas une forme d'un verbe de la liste, réponds "" pour ces trois champs."""


class VerbToken(BaseModel):
    surface: str = Field(description="Le mot exactement tel qu'il est écrit dans la phrase")
    lemma: str = Field(description="Sa forme de base")
    vocab: str = Field(description="Identifiant du verbe dont il est une forme, ou chaîne vide")
    tense: Literal["present", "passe", "futur", "imperatif", "infinitif", ""]
    preposition: str = Field(description="La préposition de la liste du verbe qu'il régit ici, ou chaîne vide")
    hors_liste: str = Field(description="Une préposition régie absente de la liste, ou chaîne vide")


class VerbPhrase(BaseModel):
    id: str
    tokens: list[VerbToken]


class VerbLesson(BaseModel):
    phrases: list[VerbPhrase]


def verbs(constructions: dict[str, list[dict]]) -> dict[str, dict]:
    kept = {}
    for key, v in get_dataset("verbe").items():
        if lesson := value_lesson(v["value"]):
            couples = " ; ".join(f"{c['preposition']} = {c['sens']}" for c in constructions.get(key, []))
            kept[key] = {"lesson": lesson, "prepositions": {c["preposition"] for c in constructions.get(key, [])},
                         "line": f"- {key} | {v['original']} | {v['traduction']} | {v['binyan']} | {v['racine']}"
                                 f" | prépositions : {couples or 'aucune'}"}
    return kept


async def call(client: AsyncOpenAI, limit: asyncio.Semaphore, usage: list[int], prompt: str, text: str, schema):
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


async def lesson(client, limit, usage, code: str, size: int, vocab_words: dict, vocab_verbs: dict) -> dict:
    near = window(code, size, size)
    ids = {f"{code}:{i}": p["hebrew"] for i, p in enumerate(get_dataset("phrase")[code])}
    phrases = "Phrases :\n" + "\n".join(f"{i} : {h}" for i, h in ids.items())
    cand_words = {k: v for k, v in vocab_words.items() if v["lesson"] in near}
    cand_verbs = {k: v for k, v in vocab_verbs.items() if v["lesson"] in near}
    words_answer, verbs_answer = await asyncio.gather(
        call(client, limit, usage, WORD_PROMPT,
             phrases + "\n\nMots de vocabulaire :\n" + "\n".join(v["line"] for v in cand_words.values()),
             LessonAnalysis),
        call(client, limit, usage, VERB_PROMPT,
             phrases + "\n\nVerbes :\n" + "\n".join(v["line"] for v in cand_verbs.values()), VerbLesson))
    found = {i: {"he": h, "mots": [], "verbes": []} for i, h in ids.items()}
    problems = [f"phrase non analysée ({kind}) : {i}" for kind, answer in (("mots", words_answer),
                                                                           ("verbes", verbs_answer))
                for i in ids if i not in {p.id for p in answer.phrases}]
    for kind, answer, candidates in (("mots", words_answer, cand_words), ("verbes", verbs_answer, cand_verbs)):
        for p in answer.phrases:
            if p.id not in ids:
                problems.append(f"phrase inconnue : {p.id}")
                continue
            surfaces = set(WORD.findall(ids[p.id]))
            for t in p.tokens:
                if not t.vocab:
                    continue
                if t.vocab not in candidates:
                    problems.append(f"{p.id} : identifiant hors fenêtre ou inconnu « {t.vocab} » ({t.surface})")
                elif t.surface not in surfaces:
                    problems.append(f"{p.id} : « {t.surface} » n'est pas dans la phrase")
                elif kind == "mots":
                    found[p.id]["mots"].append({"key": t.vocab, "surface": t.surface})
                else:
                    preposition = t.preposition.strip()
                    if preposition and preposition not in candidates[t.vocab]["prepositions"]:
                        problems.append(f"{p.id} : couple hors liste {t.vocab} + {preposition} → hors_liste")
                        hors_liste, preposition = preposition, ""
                    else:
                        hors_liste = t.hors_liste.strip()
                    if not t.tense:
                        problems.append(f"{p.id} : {t.vocab} ({t.surface}) sans temps")
                    found[p.id]["verbes"].append({"key": t.vocab, "surface": t.surface, "tense": t.tense,
                                                  "preposition": preposition, "hors_liste": hors_liste})
    print(f"{code} : {len(ids)} phrases, {len(cand_words)} mots et {len(cand_verbs)} verbes candidats, "
          f"{sum(len(f['mots']) for f in found.values())} mots, {sum(len(f['verbes']) for f in found.values())} "
          f"verbes, {len(problems)} anomalie(s)", flush=True)
    for problem in problems:
        print("   -", problem)
    return found


async def main(args: list[str]) -> None:
    size = int(args[args.index("--window") + 1]) if "--window" in args else WINDOW
    codes = []
    for arg in (a for i, a in enumerate(args) if a != "--window" and (i == 0 or args[i - 1] != "--window")):
        first, _, last = arg.partition("-")
        codes += order()[position(first):position(last or first) + 1]
    codes = sorted(set(codes), key=position)
    constructions = json.loads(CONSTRUCTIONS.read_text(encoding="utf-8"))
    vocab_words, vocab_verbs = words(), verbs(constructions)
    client, limit, usage = AsyncOpenAI(api_key=OPENAI_API_KEY), asyncio.Semaphore(PARALLEL), [0, 0]
    print(f"{len(codes)} leçons, fenêtre ±{size}", flush=True)
    results = await asyncio.gather(*(lesson(client, limit, usage, c, size, vocab_words, vocab_verbs) for c in codes))
    data = json.loads(OUTPUT.read_text(encoding="utf-8")) if OUTPUT.exists() else {"window": size, "phrases": {}}
    phrases = {k: v for k, v in data["phrases"].items() if k.split(":")[0] not in codes}
    for found in results:
        phrases.update(found)
    data = {"window": size, "phrases": {k: phrases[k] for k in sorted(phrases, key=phrase_key)}}
    OUTPUT.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(sys.argv[1:]))
