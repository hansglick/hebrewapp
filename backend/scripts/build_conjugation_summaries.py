"""Fiches récapitulatives binyan × temps (cf. demande explicite du user, 2026-11-19) : pour chaque binyan × temps dont
parlent les concepts d'origine des chapitres 0 et 1 (item_concept.json), une introduction générale et les moules
principaux de ce binyan à ce temps, chacun avec un moyen de repérer ses verbes et un verbe représentatif conjugué à
toutes les personnes (nikkoud et phonétique) ; les verbes qui n'entrent dans aucun moule vont dans une section
« verbes irréguliers ».

Sol déduit les moules des seuls textes des concepts et des formes des verbes du cours (cf. demande explicite du user :
comme s'il ne connaissait pas les fiches binyan × famille × temps, qui ne lui sont pas données). Les verbes du cours
sont ceux de la base conjugués à ce temps dans les phrases : chapitre 0, data/sentence_data.json ; chapitre 1,
data/ch1_conjugation_links.json (sans modaux, participes ni verbes hors base). Le code vérifie que chaque verbe est
classé une fois et une seule, qu'aucun verbe n'est inventé et que le verbe représentatif est dans son moule ; sinon
la fiche est redemandée une fois. Les conjugaisons viennent de la base (item_verbe.json) ; Sol y ajoute les nikkoud et
la phonétique (prompt et contrôle de scripts.build_card_phonetics).

Écrit dans data/conjugation_summaries.json : {"recap:<binyan>:<temps>": {"binyan", "temps", "concepts", "intro",
"moules": [{"nom", "reperage", "regle", "representatif", "verbes", "conjugaison": [{"personne", "forme", "pointed",
"phonetic"}]}], "irreguliers": [{"verbe", "explication", "conjugaison"}]}} ; « sans_fiche » liste les verbes conjugués
à un binyan × temps dont aucun concept ne parle. Avec --dry : le prompt et le message d'une fiche ; --only paal:passe.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.build_conjugation_summaries [--dry] [--only b:t,…]
"""

import asyncio
import json
import sys
from collections import defaultdict

from openai import AsyncOpenAI
from pydantic import BaseModel

from app.config import DATA_DIR, OPENAI_API_KEY
from app.revision_agent.config import EVALUATOR
from scripts import build_card_phonetics
from scripts.build_revision_phrase_elements import BINYANS

CONCEPTS = DATA_DIR / "item_concept.json"
SENTENCES = DATA_DIR / "sentence_data.json"
LINKS = DATA_DIR / "ch1_conjugation_links.json"
VERBS = DATA_DIR / "item_verbe.json"
OUTPUT = DATA_DIR / "conjugation_summaries.json"
PARALLEL = 8
PRICE_IN, PRICE_OUT = 2 / 1e6, 10 / 1e6  # $ par jeton (gpt-6.1-sol)
TENSE_NAMES = {"present": "présent", "passe": "passé"}
TABLES = {"present": "present", "passe": "past"}
HEBREW_BINYANS = {v: k for k, v in BINYANS.items()}
# Les concepts d'origine qui parlent de chaque binyan × temps (relus à la main : un concept peut en couvrir plusieurs,
# comme 1.45). Le hitpael au présent n'est expliqué par aucun : sa fiche s'appuie sur 1.15 (להתעניין) et sur les
# particularités du binyan décrites en 1.44 (cf. demande explicite du user : tous les verbes du cours ont un
# récapitulatif).
SOURCES = {
    "paal:present": ["0.01", "0.09", "0.12", "0.20", "0.24", "0.35", "0.37"],
    "piel:present": ["0.09", "0.12", "0.24", "0.35", "1.32"],
    "hifil:present": ["0.35", "1.37", "1.39"],
    "nifal:present": ["1.33", "1.37"],
    "paal:passe": ["0.45", "0.46", "0.48", "1.04", "1.06", "1.11", "1.13", "1.37", "1.39"],
    "piel:passe": ["1.18", "1.25", "1.32"],
    "hifil:passe": ["1.37", "1.38", "1.39", "1.45"],
    "nifal:passe": ["1.26", "1.33", "1.37", "1.45"],
    "hitpael:passe": ["1.44", "1.45"],
    "hitpael:present": ["1.15", "1.44"],
}
# Verbes écartés : לגשת est au paal dans item_verbe.json, au nifal selon la leçon 1.33 (cf. demande explicite du user).
EXCLUDED = {"לגשת"}
# L'ordre des formes affichées : au présent, m. sg., f. sg., m. pl., f. pl. (indices de la table de item_verbe.json).
ORDER = {"present": [(0, "masculin singulier"), (2, "féminin singulier"), (1, "masculin pluriel"),
                     (3, "féminin pluriel")],
         "passe": [(0, "אני"), (1, "אתה"), (2, "את"), (3, "הוא"), (4, "היא"), (5, "אנחנו"), (6, "אתם"), (7, "אתן"),
                   (8, "הם/הן")]}

PROMPT = """Tu rédiges, pour un élève francophone débutant en hébreu, la fiche récapitulative d'un binyan à un temps \
de conjugaison. On te donne les explications des leçons du cours qui en parlent, puis la liste des verbes du cours \
conjugués à ce binyan et à ce temps, chacun avec ses formes, tirées du dictionnaire.

Déduis de ces leçons et de ces formes les moules principaux de ce binyan à ce temps : un moule est un ensemble de \
verbes qui se conjuguent de la même façon. Ne retiens que les moules dont parlent les leçons ; un verbe qui n'entre \
dans aucun d'eux va dans les verbes irréguliers (aucun si tous les verbes entrent dans un moule). Rédige :
- intro : en 2 ou 3 phrases, comment se forme ce binyan à ce temps (préfixe, voyelles, terminaisons, ce qui varie \
selon la personne, le genre ou le nombre) ;
- moules, du plus courant au plus particulier, chacun avec :
  - nom : un nom court et parlant (« le moule régulier », « les verbes en ות à l'infinitif ») ;
  - reperage : en une phrase, comment l'élève reconnaît qu'un verbe appartient à ce moule, à partir de ce qu'il voit \
(l'infinitif, la racine, une lettre) ;
  - regle : en 1 à 3 phrases, ce qui caractérise ses formes, et pour un moule particulier ce qui change par rapport \
au moule régulier ;
  - representatif : l'infinitif d'un verbe de la liste qui illustre bien le moule ;
  - verbes : les infinitifs de tous les verbes de la liste qui suivent ce moule, représentatif compris ;
- irreguliers : chaque verbe de la liste qui n'entre dans aucun moule, avec une explication d'une phrase de ce qui \
le rend irrégulier.
Chaque verbe de la liste est classé une fois et une seule, écrit exactement comme dans la liste. N'invente aucune \
forme. Écris en français, en tutoyant l'élève ; tout mot hébreu s'écrit en écriture hébraïque, sans nikkoud."""


class Mould(BaseModel):
    nom: str
    reperage: str
    regle: str
    representatif: str
    verbes: list[str]


class Irregular(BaseModel):
    verbe: str
    explication: str


class Summary(BaseModel):
    intro: str
    moules: list[Mould]
    irreguliers: list[Irregular]


def course_verbs() -> dict[str, set[str]]:
    """Les verbes du cours par binyan × temps (« paal:passe »)."""
    found = defaultdict(set)
    for s in json.loads(SENTENCES.read_text(encoding="utf-8")).values():
        for o in s["occurrences"]:
            if o["element"].startswith("conjugaison:") and o.get("infinitif"):
                _, binyan, _, tense = o["element"].split(":")
                found[f"{binyan}:{tense}"].add(o["infinitif"])
    for entry in json.loads(LINKS.read_text(encoding="utf-8")).values():
        found[f"{entry['binyan']}:{entry['temps']}"].update(v["infinitif"] for v in entry["verbes"])
    return found


def forms(verb: dict, tense: str) -> list[tuple[str, str]]:
    """(personne, forme) dans l'ordre d'affichage."""
    table = verb["conjugaisons"][TABLES[tense]]
    return [(person, table[str(i)]["conjugaison"]) for i, person in ORDER[tense] if str(i) in table]


def message(key: str, verbs: list[str], concepts: dict, db: dict) -> str:
    binyan, tense = key.split(":")
    lessons = "\n\n".join(f"Leçon {c} : {concepts[c]['concept']}\n{concepts[c]['explication']}"
                          for c in SOURCES[key])
    listed = "\n".join(f"- {v} ({db[v].get('traduction', '')}) : " +
                       ", ".join(f"{p} {f}" if tense == "passe" else f for p, f in forms(db[v], tense))
                       for v in verbs)
    return (f"Binyan : {HEBREW_BINYANS.get(binyan, binyan)} ({binyan})\nTemps : {TENSE_NAMES[tense]}\n\n"
            f"Explications des leçons :\n\n{lessons}\n\nVerbes du cours ({len(verbs)}) :\n{listed}")


def problems(summary: Summary, verbs: list[str]) -> list[str]:
    placed = [v for m in summary.moules for v in m.verbes] + [i.verbe for i in summary.irreguliers]
    out = [f"{v} oublié" for v in verbs if v not in placed]
    out += [f"{v} classé {placed.count(v)} fois" for v in sorted(set(placed)) if placed.count(v) > 1]
    out += [f"{v} n'est pas dans la liste" for v in sorted(set(placed)) if v not in verbs]
    out += [f"le représentatif {m.representatif} n'est pas dans le moule « {m.nom} »" for m in summary.moules
            if m.representatif not in m.verbes]
    return out


async def ask(client, limit, usage, text: str) -> Summary:
    async with limit:
        response = await client.responses.parse(
            model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
            input=[{"role": "system", "content": PROMPT}, {"role": "user", "content": text}], text_format=Summary)
    usage[0] += response.usage.input_tokens
    usage[1] += response.usage.output_tokens
    return response.output_parsed


async def conjugation(client, limit, usage, verb: dict, tense: str, refused: list) -> list[dict]:
    """La conjugaison de la base, avec nikkoud et phonétique (redemandés une fois pour les formes refusées)."""
    rows = [{"personne": p, "forme": f} for p, f in forms(verb, tense)]
    texts = [f"{r['personne']} {r['forme']}" if tense == "passe" else r["forme"] for r in rows]
    accepted = await build_card_phonetics.ask(client, limit, usage, texts)
    missing = [i for i in range(len(texts)) if i not in accepted]
    if missing:
        retry = await build_card_phonetics.ask(client, limit, usage, [texts[i] for i in missing])
        accepted.update({missing[j]: value for j, value in retry.items()})
    for i, r in enumerate(rows):
        if i in accepted:
            pointed, phonetic = (build_card_phonetics.restore(texts[i], v) for v in accepted[i])
            r["pointed"], r["phonetic"] = pointed, phonetic
        else:
            refused.append(f"{verb['pure']} : {texts[i]}")
    return rows


async def summary_card(client, limit, usage, key, verbs, concepts, db, results, refused) -> None:
    text, note = message(key, verbs, concepts, db), ""
    for attempt in range(2):
        summary = await ask(client, limit, usage, text + note)
        issues = problems(summary, verbs)
        if not issues:
            break
        note = "\n\nTa réponse précédente a été refusée : " + " ; ".join(issues) + \
            ". Classe chaque verbe de la liste une fois et une seule."
    else:
        refused.append(f"{key} : {' ; '.join(issues)}")
    tense = key.split(":")[1]
    moulds = [m.model_dump() for m in summary.moules]
    irregular = [i.model_dump() for i in summary.irreguliers if i.verbe in db]
    tables = await asyncio.gather(*(conjugation(client, limit, usage, db[x["representatif"]], tense, refused)
                                    for x in moulds if x["representatif"] in db),
                                  *(conjugation(client, limit, usage, db[x["verbe"]], tense, refused)
                                    for x in irregular))
    for x, table in zip([m for m in moulds if m["representatif"] in db] + irregular, tables):
        x["conjugaison"] = table
    binyan = key.split(":")[0]
    results[f"recap:{key}"] = {"binyan": binyan, "temps": tense, "concepts": SOURCES[key], "intro": summary.intro,
                               "moules": moulds, "irreguliers": irregular}


async def main(args: list[str]) -> None:
    concepts = json.loads(CONCEPTS.read_text(encoding="utf-8"))
    db = json.loads(VERBS.read_text(encoding="utf-8"))
    found = course_verbs()
    keys = list(SOURCES)
    if "--only" in args:
        keys = [k for k in keys if k in args[args.index("--only") + 1].split(",")]
    verbs = {k: sorted(v for v in found.get(k, ()) if v in db and db[v].get("conjugaisons") and v not in EXCLUDED)
             for k in keys}
    orphans = {k: sorted(v) for k, v in found.items() if k not in SOURCES}
    print(f"{len(keys)} fiches : " + ", ".join(f"{k} ({len(verbs[k])} verbes)" for k in keys), flush=True)
    print("sans fiche : " + ", ".join(f"{k} ({len(v)} verbes)" for k, v in orphans.items()), flush=True)
    if "--dry" in args:
        print(f"\n===== prompt =====\n{PROMPT}\n\n----- message ({keys[0]}) -----\n"
              f"{message(keys[0], verbs[keys[0]], concepts, db)}")
        return
    client, limit, usage, results, refused = AsyncOpenAI(api_key=OPENAI_API_KEY), asyncio.Semaphore(PARALLEL), \
        [0, 0], {}, []
    await asyncio.gather(*(summary_card(client, limit, usage, k, verbs[k], concepts, db, results, refused)
                           for k in keys))
    out = json.loads(OUTPUT.read_text(encoding="utf-8")) if OUTPUT.exists() else {}
    out.update(results)
    out["sans_fiche"] = orphans
    OUTPUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(results)} fiches écrites, refus : {refused or 'aucun'} → {OUTPUT.name}")
    print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(sys.argv[1:]))
