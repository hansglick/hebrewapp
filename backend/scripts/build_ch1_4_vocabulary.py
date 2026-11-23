"""Relevé du vocabulaire des phrases des chapitres 1 à 4 (cf. demande explicite du user, 2026-11-21) : dans chaque
phrase, les noms communs et les adjectifs sous leur forme la plus neutre, et chaque verbe à l'infinitif avec la
préposition qu'il régit et la traduction française du couple. La comparaison avec les listes du cours
(data/vocab_lists.json) est faite ensuite par le code (cf. scripts.build_ch1_4_vocab_matching).

Sol (un appel par lot de BATCH phrases, avec leur traduction) reçoit, pour chaque phrase, les formes verbales déjà
relevées (relevés de conjugaison ch1_conjugations.json, ch2_4_conjugations.json : forme et infinitif), et une fois
pour toutes la liste des smikhout et groupes du vocabulaire, à garder en un seul mot. Mêmes règles de forme de base
que pour le nettoyage des listes (scripts.build_vocab_lists) : masculin singulier, état absolu, sans article ni
préfixe ni suffixe, écriture pleine. Comme au chapitre 0 (scripts.build_phrase_extraction), את ne compte pas comme
préposition, sauf pour לחלוק את (« partager », à distinguer de לחלוק על, cf. demande du user, leçon 3.03B).

Le code contrôle : chaque mot et chaque verbe est recopié de la phrase ; la préposition est dans la phrase (mot
séparé, lettre collée, ou forme déclinée du relevé des déclinaisons) ; un verbe déjà relevé garde son infinitif ; aucune
forme verbale déjà relevée n'est oubliée. Une phrase en faute est redemandée une fois avec la raison du refus ; les
relevés encore en faute sont écartés et notés dans les refus.

Écrit data/ch1_4_vocabulary.json : {phrase: {"he", "fr", "mots": [{"surface", "base", "nature", "fr"}], "verbes":
[{"surface", "infinitif", "preposition", "preposition_surface", "traduction"}]}} ; les leçons données remplacent les
leurs. Avec --dry : le prompt, un message et les chiffres, sans appel ; avec --ids a,b : seulement ces phrases,
qui remplacent les leurs.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.build_ch1_4_vocabulary [1.21,3.03 | tout] [--dry]
                          [--ids 1.19:7,3.02:0]
"""

import asyncio
import json
import re
import sys
from typing import Literal

from openai import AsyncOpenAI
from pydantic import BaseModel

from app.config import DATA_DIR, OPENAI_API_KEY
from app.revision_agent.config import EVALUATOR
from scripts.build_ch1_declensions import BATCH, NIQQUD, PARALLEL, PHRASES, PREFIXES, PRICE_IN, PRICE_OUT, QUOTES, \
    group_in, in_sentence, words_of

VOCAB = DATA_DIR / "vocab_lists.json"
CONJUGATIONS = [DATA_DIR / "ch1_conjugations.json", DATA_DIR / "ch2_4_conjugations.json"]
DECLENSIONS = [DATA_DIR / "ch1_declensions.json", DATA_DIR / "ch2_4_declensions.json"]
OUTPUT = DATA_DIR / "ch1_4_vocabulary.json"
CHAPTERS = ("1", "2", "3", "4")
HEBREW = re.compile(r'[א-ת]+(?:"[א-ת]+)?(?: [א-ת]+(?:"[א-ת]+)?)*')
LETTERS = ("ב", "ל", "מ", "כ")  # prépositions qui se collent au mot suivant
SKIPPED = {"modal"}  # formes des relevés de conjugaison que Sol ne relève pas comme verbes

PROMPT = """Tu es un linguiste spécialiste de l'hébreu israélien moderne. Pour chaque phrase numérotée d'un cours \
pour francophones, on te donne l'hébreu, sa traduction française et les formes verbales déjà repérées (forme et \
infinitif). Relève :

1. mots : les noms communs et les adjectifs, et eux seuls (pas d'adverbe, de verbe, de nom propre, de pays, de \
pronom, de nombre, de préposition, de forme déclinée ni de mot interrogatif). Seule exception : כולם, כולנו, כולכם \
(« tous, tout le monde ») sont relevés avec la base כולם et la nature pronom. Pour chacun :
   - surface : le mot exactement tel qu'il est écrit dans la phrase, avec ses préfixes ;
   - base : sa forme la plus simple : masculin singulier pour un adjectif, singulier pour un nom (sauf un nom qui \
n'existe qu'au pluriel, comme מים), état absolu, sans article ni préfixe ni suffixe possessif (ביתי → בית) ; sans \
nikkoud, en écriture pleine moderne (מוצלח, חולצה, עניין) ;
   - nature : nom, adjectif, smikhout (nom composé à l'état construit : בית ספר, ארוחת ערב), groupe (nom + adjectif \
figé : שעון מעורר, רכבת קלה) ou pronom (seulement כולם) ;
   - fr : la traduction française de la base, au sens qu'elle a dans la phrase.
   Si plusieurs mots de la phrase forment une smikhout ou un groupe de la liste ci-dessous, relève-les en un seul \
mot (surface : les mots tels qu'écrits ; base : l'entrée de la liste) ; une autre smikhout figée (nom composé) se \
relève aussi en un seul mot. Un participe employé comme nom ou comme adjectif (מוכר « vendeur », עמוס « chargé ») \
est un mot, pas un verbe : tiens compte du sens.

2. verbes : chaque forme verbale de la phrase, conjuguée ou à l'infinitif (pas les modaux יכול, צריך, חייב, מוכרח, \
אסור, מותר, אפשר). Les formes déjà repérées doivent toutes y être, avec le même infinitif ; ajoute les infinitifs et \
les formes oubliées. Pour chacune :
   - surface : le mot exactement tel qu'il est écrit, avec ses préfixes ;
   - infinitif : l'infinitif du verbe, sans nikkoud, en écriture pleine (להיכנס, להימצא), un seul mot ; un \
participe après להיות (להיות מטופל) est un adjectif, relevé dans mots, et le verbe est להיות ;
   - preposition : la préposition que ce verbe régit dans cette phrase, sous sa forme de base (ל, ב, מ, על, עם, אל, \
אצל, בשביל…), qu'elle soit un mot séparé, une lettre collée (לאמא, בבית) ou déclinée (לי, איתו, עליו) ; "" s'il n'en \
régit aucune. Une préposition qui introduit un simple complément de lieu ou de temps, sans lien avec le sens du verbe, \
n'est pas régie (להיות בבית, לפרסם בעיתון, לאכול במסעדה : pas de préposition), sauf pour un verbe dont le sens \
appelle ce lieu (לגור ב, לנסוע ל, ללכת ל, להגיע ל). את, la marque du complément d'objet direct, ne compte pas, sauf pour לחלוק את (« partager », à \
distinguer de לחלוק על, « contester ») ;
   - preposition_surface : le mot où elle apparaît, tel qu'écrit dans la phrase (« לאמא », « איתו », « עם »), sinon \
"" ;
   - traduction : la traduction française de l'infinitif suivi de la préposition française correspondante, au sens \
qu'il a dans la phrase (לדבר עם → « parler avec » ; לחכות ל → « attendre quelqu'un / quelque chose » ; לגור ב → \
« habiter à / dans ») ; sans préposition, la traduction de l'infinitif seul (« manger »).

Une phrase sans mot ni verbe a des listes vides. Un mot ou un verbe qui apparaît deux fois est relevé deux fois. \
Écris l'hébreu sans nikkoud.

Les smikhout et groupes du vocabulaire du cours :
"""


class Word(BaseModel):
    surface: str
    base: str
    nature: Literal["nom", "adjectif", "smikhout", "groupe", "pronom"]
    fr: str


class Verb(BaseModel):
    surface: str
    infinitif: str
    preposition: str
    preposition_surface: str
    traduction: str


class Sentence(BaseModel):
    numero: int
    mots: list[Word]
    verbes: list[Verb]


class Answer(BaseModel):
    phrases: list[Sentence]


def lesson_key(code: str) -> tuple[int, int]:
    chapter, lesson = code.split(".")
    return int(chapter), int(lesson)


def plain(text: str) -> str:
    return NIQQUD.sub("", text).strip().strip(QUOTES)


def relevés(paths) -> dict:
    found = {}
    for path in paths:
        found.update(json.loads(path.read_text(encoding="utf-8")))
    return found


def phrases(lessons: list[str], conjugations: dict, declensions: dict) -> dict[str, dict]:
    data = json.loads(PHRASES.read_text(encoding="utf-8"))
    out = {}
    for code in lessons:
        for i, p in enumerate(data.get(code, [])):
            pid = f"{code}:{i}"
            verbs = [(v["forme"], v["infinitif"], v.get("controle") == "passif")
                     for v in conjugations.get(pid, {}).get("verbes", []) if v.get("controle") not in SKIPPED]
            bases = {f["base"] for f in declensions.get(pid, {}).get("formes", [])}
            out[pid] = {"he": p["hebrew"], "fr": p["french"], "known": verbs, "declined": bases}
    return out


def compounds() -> list[str]:
    mots = json.loads(VOCAB.read_text(encoding="utf-8"))["mots"]
    return [he for he, m in mots.items() if " " in he]


def preposition_found(v: Verb, p: dict) -> bool:
    prep = plain(v.preposition)
    if not prep:
        return True
    if prep in p["declined"] or in_sentence(prep, p["he"]):
        return True
    if " " in prep:  # על ידי, על יד, בקשר ל : les mots de tête dans la phrase (le dernier peut être collé ou décliné)
        head = prep.rsplit(" ", 1)[0]
        return group_in(head, p["he"])
    words = words_of(p["he"])
    if prep in LETTERS:
        return any(re.match(f"^(ו|ש|וש)?{prep}", w) for w in words)
    return any(w.startswith(prep) or w.startswith("ו" + prep) for w in words)


def problems(s: Sentence, p: dict) -> list[str]:
    text, faults = p["he"], []
    for w in s.mots:
        if not group_in(plain(w.surface), text):
            faults.append(f"« {w.surface} » n'est pas dans la phrase")
        elif not HEBREW.fullmatch(plain(w.base)):
            faults.append(f"base « {w.base} » : lettres hébraïques sans nikkoud seulement")
        elif w.nature == "pronom" and plain(w.base) != "כולם":
            faults.append(f"« {w.base} » : seul כולם a la nature pronom")
    for v in s.verbes:
        if not group_in(plain(v.surface), text):
            faults.append(f"verbe « {v.surface} » absent de la phrase")
        elif not re.fullmatch("ל[א-ת]+", plain(v.infinitif)):
            faults.append(f"« {v.infinitif} » n'est pas un infinitif")
        elif not preposition_found(v, p):
            faults.append(f"préposition {v.preposition} de « {v.surface} » absente de la phrase")
    for form, infinitive, passive in p["known"]:
        given = [plain(v.infinitif) for v in s.verbes if same_word(plain(v.surface), plain(form))]
        if not given:
            faults.append(f"forme verbale « {form} » ({infinitive}) oubliée")
        elif infinitive not in given and not passive:  # un passif : l'infinitif actif dans le relevé
            faults.append(f"« {form} » a pour infinitif {infinitive}, pas {given[0]}")
    return faults


def same_word(surface: str, form: str) -> bool:
    """La forme du relevé de conjugaison, éventuellement précédée de lettres collées (שרצית = רצית)."""
    return surface == form or any(surface == p + form for p in PREFIXES)


def prompt() -> str:
    return PROMPT + " ; ".join(compounds())


def message(items, note: str = "") -> str:
    lines = []
    for n, (_, p) in enumerate(items, 1):
        known = ", ".join(f"{form} ({infinitive})" for form, infinitive, _ in p["known"]) or "aucune"
        lines.append(f"{n}. {p['he']}\n   ({p['fr']})\n   formes verbales déjà repérées : {known}")
    return "\n".join(lines) + note


async def ask(client, limit, usage, system, items, note: str = "") -> Answer:
    async with limit:
        response = await client.responses.parse(
            model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
            input=[{"role": "system", "content": system}, {"role": "user", "content": message(items, note)}],
            text_format=Answer)
    usage[0] += response.usage.input_tokens
    usage[1] += response.usage.output_tokens
    return response.output_parsed


def kept(s: Sentence, p: dict) -> dict:
    """Les relevés sans faute, nettoyés du nikkoud."""
    text = p["he"]
    mots = [{"surface": plain(w.surface), "base": plain(w.base), "nature": w.nature, "fr": w.fr.strip()}
            for w in s.mots if group_in(plain(w.surface), text) and HEBREW.fullmatch(plain(w.base))]
    verbes = [{"surface": plain(v.surface), "infinitif": plain(v.infinitif), "preposition": plain(v.preposition),
               "preposition_surface": plain(v.preposition_surface), "traduction": v.traduction.strip()}
              for v in s.verbes if group_in(plain(v.surface), text) and re.fullmatch("ל[א-ת]+", plain(v.infinitif))
              and preposition_found(v, p)]
    return {"he": p["he"], "fr": p["fr"], "mots": mots, "verbes": verbes}


async def batch(client, limit, usage, system, items, results, refused) -> None:
    todo, note = items, ""
    for attempt in range(2):
        answer = await ask(client, limit, usage, system, todo, note)
        found = {s.numero: s for s in answer.phrases}
        faults = {}
        for n, (pid, p) in enumerate(todo, 1):
            s = found.get(n)
            issues = problems(s, p) if s else ["phrase manquante"]
            if issues:
                faults[pid] = " ; ".join(issues)
            if s and (not issues or attempt):
                results[pid] = kept(s, p)
        todo = [(pid, p) for pid, p in todo if pid in faults]
        if not todo:
            return
        note = "\n\nTa réponse précédente a été refusée pour : " + " ; ".join(
            f"phrase {n} ({faults[pid]})" for n, (pid, _) in enumerate(todo, 1)) + \
            ". Recopie les mots comme dans la phrase et donne toutes les formes verbales repérées."
    refused += [f"{pid} : {faults[pid]}" for pid, _ in todo]


async def main(args: list[str]) -> None:
    data = json.loads(PHRASES.read_text(encoding="utf-8"))
    course = sorted((c for c in data if c.split(".")[0] in CHAPTERS), key=lesson_key)
    only = args[args.index("--ids") + 1].split(",") if "--ids" in args else []
    chosen = [a for i, a in enumerate(args) if not a.startswith("--") and not (i and args[i - 1] == "--ids")]
    lessons = sorted({pid.split(":")[0] for pid in only}, key=lesson_key) if only else \
        course if not chosen or chosen[0] == "tout" else chosen[0].split(",")
    items = list(phrases(lessons, relevés(CONJUGATIONS), relevés(DECLENSIONS)).items())
    if only:
        items = [(pid, p) for pid, p in items if pid in only]
    system = prompt()
    batches = [items[i:i + BATCH] for i in range(0, len(items), BATCH)]
    print(f"{len(lessons)} leçons, {len(items)} phrases, {len(batches)} appels ; {len(compounds())} smikhout et "
          "groupes", flush=True)
    if "--dry" in args:
        print(f"\n===== prompt =====\n{system}\n\n----- message -----\n{message(batches[0])}")
        return
    client, limit, usage, results, refused = AsyncOpenAI(api_key=OPENAI_API_KEY), asyncio.Semaphore(PARALLEL), \
        [0, 0], {}, []
    await asyncio.gather(*(batch(client, limit, usage, system, b, results, refused) for b in batches))
    previous = json.loads(OUTPUT.read_text(encoding="utf-8")) if OUTPUT.exists() else {}
    redone = {pid for pid, _ in items}
    kept_before = {k: v for k, v in previous.items()
                   if (k not in redone if only else k.split(":")[0] not in lessons)}
    OUTPUT.write_text(json.dumps({**kept_before, **{pid: results[pid] for pid, _ in items if pid in results}},
                                 ensure_ascii=False, indent=1), encoding="utf-8")
    mine = [results[pid] for pid, _ in items if pid in results]
    words, verbs = [w for r in mine for w in r["mots"]], [v for r in mine for v in r["verbes"]]
    print(f"{len(mine)} phrases : {len(words)} mots, {len(verbs)} verbes dont "
          f"{sum(bool(v['preposition']) for v in verbs)} avec préposition ; refus : {refused or 'aucun'} → "
          f"{OUTPUT.name}")
    print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(sys.argv[1:]))
