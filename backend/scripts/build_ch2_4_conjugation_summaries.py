"""Fiches de conjugaison binyan × temps des chapitres 2 à 4 (demande du user, 2026-11-21), avec nikkoud et phonétique,
sur le modèle des fiches récapitulatives des chapitres 0 et 1 (scripts/build_conjugation_summaries.py : même forme
« intro, moules, irreguliers », chaque moule avec son verbe représentatif conjugué).

1. Nouvelles fiches :
   - futur × paal, piel, hifil, hitpael, nifal : les moules sont imposés, ceux du rangement validé par le user
     (data/ch2_4_conjugation_moulds.json, tirés de ses concepts de conjugaison) ; Sol rédige l'intro, le nom parlant,
     le repérage et la règle de chaque moule et choisit son représentatif ; les trois futurs du chapitre 1 sont
     ajoutés. Au paal, les exceptions de אפעל (ללמוד, לרכוב, לישון) entrent dans ce moule, signalées dans la règle ;
     les verbes à gutturale des moules réguliers sont signalés à Sol pour une remarque de prononciation ;
   - impératif (une seule fiche, décision du user), pual et houfal au présent, au passé et au futur : Sol déduit les
     moules des concepts et des verbes du cours, comme aux chapitres 0 et 1 ; chaque verbe est classé une fois ;
   - « du passé au futur » (3.08, 3.09 ; décision du user : un temps spécial) : une section par binyan, comment
     reconnaître le binyan au passé et former le futur, avec un verbe représentatif conjugué aux deux temps.
2. Enrichissement des dix fiches présent et passé : les verbes des chapitres 2 à 4 absents de la fiche sont placés
   dans un moule existant, dans un nouveau moule (que Sol rédige) ou dans les irréguliers ; rien n'est retiré.

Les tables viennent de la base (item_verbe.json ; impératif : verb_imperative.json, déjà pointé). Le pual et le
houfal n'y sont pas : Sol donne la conjugaison du représentatif, que le code contrôle (un mot par forme, lettres fortes
de la racine, formes vues dans les phrases). Nikkoud et phonétique : prompt et contrôle de scripts.build_card_phonetics.

Écrit dans data/conjugation_summaries_ch2_4.json (conjugation_summaries.json n'est pas touché) : {"recap:<binyan>:
<temps>" | "recap:imperatif" | "recap:passe_futur": fiche, avec « statut » nouvelle | enrichie et, dans une fiche
enrichie, « ajout » sur les verbes, moules et irréguliers ajoutés}. Avec --dry : les prompts et un message de chaque
sorte ; --only clé1,clé2.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.build_ch2_4_conjugation_summaries [--dry] [--only …]
"""

import asyncio
import json
import re
import sys
from collections import defaultdict

from openai import AsyncOpenAI
from pydantic import BaseModel

from app.config import DATA_DIR, OPENAI_API_KEY
from app.revision_agent.config import EVALUATOR
from scripts import build_card_phonetics
from scripts.build_ch2_4_conjugation_moulds import AMBIGUOUS, future_mould
from scripts.build_revision_phrase_elements import BINYANS
from scripts.build_verb_imperative import strong_letters_kept

CONCEPTS = DATA_DIR / "item_concept.json"
VERBS = DATA_DIR / "item_verbe.json"
IMPERATIVE = DATA_DIR / "verb_imperative.json"
RELEVE = DATA_DIR / "ch2_4_conjugations.json"
RELEVE_CH1 = DATA_DIR / "ch1_conjugations.json"
MOULDS = DATA_DIR / "ch2_4_conjugation_moulds.json"
SUMMARIES = DATA_DIR / "conjugation_summaries.json"
OUTPUT = DATA_DIR / "conjugation_summaries_ch2_4.json"
PARALLEL = 8
PRICE_IN, PRICE_OUT = 2 / 1e6, 10 / 1e6  # $ par jeton (gpt-6.1-sol)
NIQQUD = re.compile(r"[֑-ׇ]")
HEBREW_BINYANS = {v: k for k, v in BINYANS.items()} | {"houfal": "הופעל"}
TENSE_NAMES = {"present": "présent", "passe": "passé", "futur": "futur"}
TABLES = {"present": "present", "passe": "past", "futur": "futur"}
PERSONS = [(0, "אני"), (1, "אתה"), (2, "את"), (3, "הוא"), (4, "היא"), (5, "אנחנו"), (6, "אתם"), (7, "אתן"),
           (8, "הם/הן")]
ORDER = {"present": [(0, "masculin singulier"), (2, "féminin singulier"), (1, "masculin pluriel"),
                     (3, "féminin pluriel")], "passe": PERSONS, "futur": PERSONS}
RELEVE_PERSON = {("je", ""): 0, ("tu", "masculin"): 1, ("tu", "féminin"): 2, ("il", ""): 3, ("elle", ""): 4,
                 ("nous", ""): 5, ("vous", "masculin"): 6, ("vous", "féminin"): 7, ("ils", ""): 8, ("elles", ""): 8}
PRESENT_PERSON = {("masculin", "singulier"): 0, ("masculin", "pluriel"): 1, ("féminin", "singulier"): 2,
                  ("féminin", "pluriel"): 3}

# Les concepts d'origine de chaque fiche : ceux que le user a rangés en conjugaison (2026-11-21), relus à la main.
SOURCES = {
    "paal:futur": ["2.02", "2.03", "2.04", "2.06", "2.08", "2.13", "2.49"],
    "piel:futur": ["2.14", "2.15", "2.16", "2.20", "2.49"],
    "nifal:futur": ["2.24", "2.27", "2.49", "3.02"],
    "hitpael:futur": ["2.27", "2.28", "2.29", "2.31"],
    "hifil:futur": ["2.30", "2.31"],
    "imperatif": ["2.05", "2.18", "2.49", "4.01"],
    "pual:present": ["2.35", "2.36"], "pual:passe": ["2.35", "2.36", "3.07"], "pual:futur": ["2.35", "2.36"],
    "houfal:present": ["2.39", "3.05"], "houfal:passe": ["2.39", "3.05"], "houfal:futur": ["2.39", "3.05"],
    "passe_futur": ["2.15", "3.08", "3.09"],
}
# Concepts des chapitres 2 à 4 ajoutés aux sources d'une fiche enrichie.
ENRICH_SOURCES = {"hifil:present": ["3.06"], "nifal:present": ["3.02"], "nifal:passe": ["3.02"],
                  "pual:passe": ["3.07"]}
PASSIVES = ("pual", "houfal")

RULES = """Écris en français, en tutoyant l'élève ; tout mot hébreu s'écrit en écriture hébraïque, sans nikkoud. \
N'invente aucune forme : appuie-toi sur les formes données."""

PROMPT_IMPOSED = f"""Tu rédiges, pour un élève francophone débutant en hébreu, la fiche récapitulative d'un binyan à \
un temps de conjugaison. On te donne les explications des leçons du cours qui en parlent, puis les moules de ce \
binyan à ce temps, déjà établis d'après ces leçons : chaque moule a une clé et la liste de ses verbes (avec leurs \
formes, tirées du dictionnaire), et parfois des remarques. Rédige :
- intro : en 2 ou 3 phrases, comment se forme ce binyan à ce temps (préfixe, voyelles, terminaisons, ce qui varie \
selon la personne, le genre ou le nombre) ;
- moules, dans l'ordre donné, chacun avec :
  - cle : la clé donnée, recopiée exactement ;
  - nom : un nom court et parlant (« le moule régulier », « les verbes dont la 1re lettre tombe ») ;
  - reperage : en une phrase, comment l'élève reconnaît qu'un verbe appartient à ce moule, à partir de ce qu'il voit \
(l'infinitif, la racine, une lettre) ;
  - regle : en 1 à 3 phrases, ce qui caractérise ses formes, et pour un moule particulier ce qui change par rapport \
au moule régulier ; si des verbes sont signalés comme exceptions ou avec une remarque, dis-le en une phrase ;
  - representatif : l'infinitif d'un verbe du moule qui l'illustre bien ;
- irreguliers : pour chaque verbe de la liste des irréguliers (s'il y en a), une explication d'une phrase de ce qui \
le rend irrégulier.

{RULES}"""

PROMPT_DEDUCED = f"""Tu rédiges, pour un élève francophone débutant en hébreu, la fiche récapitulative d'un binyan à \
un temps de conjugaison (ou de l'impératif). On te donne les explications des leçons du cours qui en parlent, puis \
la liste des verbes du cours à ce binyan et à ce temps, chacun avec les formes qu'on en connaît.

Déduis de ces leçons et de ces formes les moules principaux : un moule est un ensemble de verbes qui se conjuguent de \
la même façon. Peu de moules : seulement ceux qui aident l'élève ; un verbe qui n'entre dans aucun va dans les verbes \
irréguliers (aucun si tous entrent dans un moule). Rédige :
- intro : en 2 ou 3 phrases, comment se forme ce binyan à ce temps ;
- moules, du plus courant au plus particulier, chacun avec nom (court et parlant), reperage (une phrase : comment \
l'élève reconnaît qu'un verbe appartient à ce moule), regle (1 à 3 phrases : ce qui caractérise ses formes), \
representatif (l'infinitif d'un verbe de la liste qui illustre bien le moule), verbes (les infinitifs de tous les \
verbes de la liste qui suivent ce moule, représentatif compris), et cle vide ;
- irreguliers : chaque verbe de la liste qui n'entre dans aucun moule, avec une explication d'une phrase ;
- note : une remarque utile (par exemple, pour l'impératif, la forme négative avec אל + futur, et « allons-y » avec \
בואו + futur), ou vide.
Chaque verbe de la liste est classé une fois et une seule, écrit exactement comme dans la liste.

{RULES}"""

PROMPT_PASSE_FUTUR = f"""Tu rédiges, pour un élève francophone débutant en hébreu, une fiche qui explique comment \
passer un verbe du passé au futur. On te donne les explications des leçons du cours, puis, pour chaque binyan, les \
verbes du cours conjugués au passé et au futur (formes « il » des deux temps, tirées du dictionnaire). Rédige :
- intro : en 2 ou 3 phrases, la méthode générale (le passé se forme par des suffixes, le futur surtout par des \
préfixes ; il faut d'abord reconnaître le binyan) ;
- moules : une section par binyan donné, dans l'ordre donné, chacune avec cle (le binyan, recopié exactement), nom \
(court : « au פעל », « au התפעל »…), reperage (une phrase : comment reconnaître ce binyan au passé), regle (1 à 3 \
phrases : comment former le futur à partir du passé), representatif (l'infinitif d'un verbe de ce binyan dans la \
liste, qui illustre bien le passage), verbes vide ;
- irreguliers : vide ;
- note : une remarque utile (par exemple : un verbe se conjugue au futur dans le même binyan qu'au passé), ou vide.

{RULES}"""

PROMPT_ENRICH = f"""Tu enrichis, pour un élève francophone débutant en hébreu, une fiche récapitulative existante d'un \
binyan à un temps de conjugaison. On te donne la fiche (ses moules, leurs règles et leurs verbes, ses irréguliers), \
les explications de nouvelles leçons s'il y en a, et des verbes du cours qui ne sont pas encore dans la fiche, avec \
leurs formes tirées du dictionnaire. Place chaque nouveau verbe :
- dans un moule existant (moule = son nom exact) s'il s'y conjugue de la même façon ;
- sinon dans un nouveau moule, seulement si plusieurs verbes le partagent ou si une leçon en parle (moule = le nom du \
nouveau moule, que tu décris dans nouveaux_moules : nom, reperage, regle, representatif parmi ses verbes) ;
- sinon dans les irréguliers (moule = « irrégulier », avec une explication d'une phrase dans irreguliers).
Tu ne modifies rien de la fiche existante. intro_ajout : une phrase à ajouter à l'introduction si une nouvelle leçon \
apporte quelque chose de général, sinon vide. Chaque nouveau verbe est placé une fois et une seule, écrit exactement \
comme dans la liste.

{RULES}"""


class Mould(BaseModel):
    cle: str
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
    note: str


class Placement(BaseModel):
    verbe: str
    moule: str


class NewMould(BaseModel):
    nom: str
    reperage: str
    regle: str
    representatif: str


class Enrichment(BaseModel):
    placements: list[Placement]
    nouveaux_moules: list[NewMould]
    irreguliers: list[Irregular]
    intro_ajout: str


class Forms(BaseModel):
    formes: list[str]


def lessons(codes: list[str], concepts: dict) -> str:
    return "\n\n".join(f"Leçon {c} : {concepts[c]['concept']}\n{concepts[c]['explication']}\nExemples : "
                       + " | ".join(concepts[c]["exemples"]) for c in codes if concepts[c]["presence"])


def base_forms(verb: dict, tense: str) -> list[tuple[str, str]]:
    table = verb["conjugaisons"][TABLES[tense]]
    return [(person, table[str(i)]["conjugaison"]) for i, person in ORDER[tense] if str(i) in table]


def shown(verb: dict, tense: str) -> str:
    return ", ".join(f"{p} {f}" if tense != "present" else f for p, f in base_forms(verb, tense))


def course() -> dict:
    """Le relevé : {(clé de fiche, infinitif): [formes vues]}, relevés « ok » et « passif » des chapitres 2 à 4 et
    futurs du chapitre 1 ; לפנות au futur et à l'impératif est écarté (décision du user)."""
    seen = defaultdict(list)
    rows = [v for p in json.loads(RELEVE.read_text(encoding="utf-8")).values() for v in p["verbes"]]
    rows += [{**v, "passif": ""} for p in json.loads(RELEVE_CH1.read_text(encoding="utf-8")).values()
             for v in p["verbes"] if v["temps"] == "futur" and v["controle"] == "ok"]
    for v in rows:
        if v["infinitif"] in AMBIGUOUS.get(v["temps"], set()):
            continue
        if v["controle"] == "passif":
            seen[(f"{v['passif']}:{v['temps']}", v["infinitif"])].append(v)
        elif v["controle"] == "ok":
            seen[(v["temps"], v["infinitif"])].append(v)
    return seen


async def phonetics(client, limit, usage, rows: list[dict], refused: list, label: str) -> None:
    """Ajoute pointed et phonetic à chaque ligne {personne, forme} (redemandés une fois pour les formes refusées)."""
    texts = [f"{r['personne']} {r['forme']}" if r["personne"][0] in "אהנ" else r["forme"] for r in rows]
    accepted = await build_card_phonetics.ask(client, limit, usage, texts)
    missing = [i for i in range(len(texts)) if i not in accepted]
    if missing:
        retry = await build_card_phonetics.ask(client, limit, usage, [texts[i] for i in missing])
        accepted.update({missing[j]: value for j, value in retry.items()})
    for i, r in enumerate(rows):
        if i in accepted:
            r["pointed"], r["phonetic"] = (build_card_phonetics.restore(texts[i], v) for v in accepted[i])
        else:
            refused.append(f"{label} : {texts[i]}")


async def parse(client, limit, usage, prompt: str, text: str, model):
    async with limit:
        response = await client.responses.parse(
            model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
            input=[{"role": "system", "content": prompt}, {"role": "user", "content": text}], text_format=model)
    usage[0] += response.usage.input_tokens
    usage[1] += response.usage.output_tokens
    return response.output_parsed


async def ask_checked(client, limit, usage, prompt, text, model, check, refused, label):
    note = ""
    for attempt in range(2):
        answer = await parse(client, limit, usage, prompt, text + note, model)
        issues = check(answer)
        if not issues:
            return answer
        note = "\n\nTa réponse précédente a été refusée : " + " ; ".join(issues) + ". Donne de nouveau la réponse."
    refused.append(f"{label} : {' ; '.join(issues)}")
    return answer


async def passive_table(client, limit, usage, verb: str, key: str, seen: dict, db: dict, refused: list) -> list[dict]:
    """La conjugaison d'un verbe pual ou houfal (absente de la base), donnée par Sol et contrôlée."""
    binyan, tense = key.split(":")
    labels = ORDER[tense]
    root = db[verb]["racine"] if verb in db else ""
    observed = {}
    for v in seen.get((key, verb), []):
        index = PRESENT_PERSON.get((v["genre"], v["nombre"])) if tense == "present" else \
            RELEVE_PERSON.get((v["personne"], v["genre"] if v["personne"] in ("tu", "vous") else ""))
        if index is not None:
            observed[index] = v["forme"]
    prompt = (f"Donne la conjugaison du verbe {verb} au binyan {HEBREW_BINYANS[binyan]} (passif), au "
              f"{TENSE_NAMES[tense]}, en hébreu moderne israélien, sans nikkoud, en orthographe courante (ktiv male), "
              f"un mot par forme, dans l'ordre : {', '.join(p for _, p in labels)}"
              + (" (au futur, vous et ils/elles : la forme de l'hébreu parlé, sans נה)" if tense == "futur" else "")
              + ". Formes vues dans les phrases du cours : " + ", ".join(observed.values()) + ".")

    def check(answer: Forms) -> list[str]:
        forms = [f.strip() for f in answer.formes]
        if len(forms) != len(labels):
            return [f"{len(forms)} formes au lieu de {len(labels)}"]
        issues = [f"{f} : un mot sans nikkoud" for f in forms if not f or " " in f or NIQQUD.search(f)]
        issues += [f"{f} ne garde pas les lettres de la racine {root}" for f in forms
                   if root and not strong_letters_kept(root, f)]
        position = {i: k for k, (i, _) in enumerate(labels)}
        issues += [f"{labels[position[i]][1]} : la forme vue dans le cours est {f}" for i, f in observed.items()
                   if i in position and forms[position[i]] != f]
        return issues
    answer = await ask_checked(client, limit, usage, "Tu es professeur d'hébreu.", prompt, Forms, check, refused,
                               f"{key} {verb}")
    rows = [{"personne": p, "forme": f.strip()} for (_, p), f in zip(labels, answer.formes)]
    await phonetics(client, limit, usage, rows, refused, f"{key} {verb}")
    return rows


async def table(client, limit, usage, verb: str, key: str, seen, db, imperative, refused) -> list[dict]:
    binyan, _, tense = key.rpartition(":")
    if key == "imperatif":
        return [dict(f) for f in imperative[verb]["formes"][:3]]  # vous (fém.) = vous (masc.) dans l'hébreu parlé
    if binyan in PASSIVES:
        return await passive_table(client, limit, usage, verb, key, seen, db, refused)
    rows = [{"personne": p, "forme": f} for p, f in base_forms(db[verb], tense)]
    await phonetics(client, limit, usage, rows, refused, f"{key} {verb}")
    return rows


def imposed(key: str, moulds: dict, extra: dict, db: dict) -> tuple[list[dict], list[str]]:
    """Les moules imposés d'une fiche futur : [{cle, verbes, remarques}], et les irréguliers."""
    groups, irregular = [], []
    entries = {name: dict(m["verbes"]) for name, m in moulds[key].items()}
    for verb, name in extra.items():
        entries.setdefault(name, {})[verb] = 1
    for name, verbs in sorted(entries.items(), key=lambda kv: -sum(kv[1].values())):
        if name == "irréguliers":
            irregular = list(verbs)
            continue
        remarks = moulds[key].get(name, {}).get("remarques", {})
        if name == "אפעל : exceptions sans gutturale":
            continue
        group = {"cle": name, "verbes": list(verbs), "remarques": remarks}
        if name.startswith("אפעל ("):
            group["exceptions"] = list(entries.get("אפעל : exceptions sans gutturale", {}))
            group["verbes"] += group["exceptions"]
        groups.append(group)
    return groups, irregular


def message_imposed(key, groups, irregular, concepts, db) -> str:
    binyan, tense = key.split(":")
    parts = []
    for g in groups:
        lines = "\n".join(f"  - {v} ({db[v]['traduction']}) : {shown(db[v], tense)}" for v in g["verbes"])
        notes = ""
        if g.get("exceptions"):
            notes += f"\n  Exceptions (sans gutturale, mais dans ce moule) : {', '.join(g['exceptions'])}"
        if g["remarques"]:
            notes += "\n  Remarques (particularités de la racine qui touchent la prononciation) : " + ", ".join(
                f"{v} ({'/'.join(r)})" for v, r in g["remarques"].items())
        parts.append(f"Moule « {g['cle']} » ({len(g['verbes'])} verbes) :\n{lines}{notes}")
    if irregular:
        parts.append("Verbes irréguliers :\n" + "\n".join(f"  - {v} ({db[v]['traduction']}) : {shown(db[v], tense)}"
                                                         for v in irregular))
    return (f"Binyan : {HEBREW_BINYANS[binyan]} ({binyan})\nTemps : {TENSE_NAMES[tense]}\n\nExplications des leçons :"
            f"\n\n{lessons(SOURCES[key], concepts)}\n\n" + "\n\n".join(parts))


def check_imposed(groups, irregular):
    def check(s: Summary) -> list[str]:
        keys = [m.cle for m in s.moules]
        issues = [f"le moule « {g['cle']} » manque" for g in groups if g["cle"] not in keys]
        issues += [f"clé inconnue « {k} »" for k in keys if k not in {g["cle"] for g in groups}]
        for m in s.moules:
            group = next((g for g in groups if g["cle"] == m.cle), None)
            if group and m.representatif not in group["verbes"]:
                issues.append(f"le représentatif {m.representatif} n'est pas dans le moule « {m.cle} »")
        issues += [f"irrégulier {v} sans explication" for v in irregular if v not in {i.verbe for i in s.irreguliers}]
        return issues
    return check


def check_deduced(verbs):
    def check(s: Summary) -> list[str]:
        placed = [v for m in s.moules for v in m.verbes] + [i.verbe for i in s.irreguliers]
        issues = [f"{v} oublié" for v in verbs if v not in placed]
        issues += [f"{v} classé {placed.count(v)} fois" for v in sorted(set(placed)) if placed.count(v) > 1]
        issues += [f"{v} n'est pas dans la liste" for v in sorted(set(placed)) if v not in verbs]
        issues += [f"le représentatif {m.representatif} n'est pas dans le moule « {m.nom} »" for m in s.moules
                   if m.representatif not in m.verbes]
        return issues
    return check


async def new_card(client, limit, usage, key, ctx, results, refused) -> None:
    concepts, db, imperative, moulds, seen, extra = (ctx[k] for k in ("concepts", "db", "imperative", "moulds",
                                                                         "seen", "extra"))
    binyan, _, tense = key.rpartition(":")
    if key == "passe_futur":
        both = defaultdict(list)
        for (t, inf), _ in seen.items():
            if t in ("passe", "futur") and inf in db and db[inf].get("conjugaisons"):
                both[BINYANS[db[inf]["binyan"]]].append(inf)
        order = [b for b in ("paal", "piel", "hifil", "hitpael", "nifal") if both.get(b)]
        listing = "\n\n".join(f"{HEBREW_BINYANS[b]} ({b}) :\n" + "\n".join(
            f"  - {v} : passé {db[v]['conjugaisons']['past']['3']['conjugaison']}, futur "
            f"{db[v]['conjugaisons']['futur']['3']['conjugaison']}" for v in sorted(set(both[b]))) for b in order)
        text = f"Explications des leçons :\n\n{lessons(SOURCES[key], concepts)}\n\nVerbes du cours :\n\n{listing}"

        def check(s: Summary) -> list[str]:
            issues = [f"la section {b} manque" for b in order if b not in [m.cle for m in s.moules]]
            return issues + [f"{m.representatif} n'est pas un verbe {m.cle} de la liste" for m in s.moules
                             if m.representatif not in both.get(m.cle, [])]
        summary = await ask_checked(client, limit, usage, PROMPT_PASSE_FUTUR, text, Summary, check, refused, key)
        moulds_out = []
        for m in summary.moules:
            if m.representatif not in db:
                continue
            past = [{"personne": p, "forme": f} for p, f in base_forms(db[m.representatif], "passe")]
            future = [{"personne": p, "forme": f} for p, f in base_forms(db[m.representatif], "futur")]
            await asyncio.gather(phonetics(client, limit, usage, past, refused, f"{key} {m.representatif}"),
                                 phonetics(client, limit, usage, future, refused, f"{key} {m.representatif}"))
            rows = [{**p, "futur": {k: f.get(k) for k in ("forme", "pointed", "phonetic")}}
                    for p, f in zip(past, future)]
            moulds_out.append({**m.model_dump(), "verbes": sorted(set(both.get(m.cle, []))), "conjugaison": rows})
        results[f"recap:{key}"] = {"binyan": "", "temps": "passe_futur", "statut": "nouvelle",
                                   "concepts": SOURCES[key], "intro": summary.intro, "moules": moulds_out,
                                   "irreguliers": [], "note": summary.note}
        return
    if tense == "futur" and binyan not in PASSIVES:
        groups, irregular = imposed(key, moulds, extra.get(key, {}), db)
        text = message_imposed(key, groups, irregular, concepts, db)
        summary = await ask_checked(client, limit, usage, PROMPT_IMPOSED, text, Summary,
                                    check_imposed(groups, irregular), refused, key)
        by_key = {g["cle"]: g for g in groups}
        moulds_out = [{**m.model_dump(), "verbes": by_key[m.cle]["verbes"],
                       **({"exceptions": by_key[m.cle]["exceptions"]} if by_key[m.cle].get("exceptions") else {})}
                      for m in summary.moules if m.cle in by_key]
        irregular_out = [i.model_dump() for i in summary.irreguliers if i.verbe in irregular]
    else:  # impératif, pual, houfal : moules déduits
        if key == "imperatif":
            verbs = sorted({v for m in moulds["imperatif"].values() for v in m["verbes"]})
            listed = "\n".join(f"- {v} ({db[v]['binyan']}, {db[v]['traduction']}) : impératif "
                               + ", ".join(f"{f['personne']} {f['forme']}" for f in imperative[v]["formes"][:3])
                               + f" ; futur {shown(db[v], 'futur')}" for v in verbs)
        else:
            verbs = sorted(moulds[key]["passif"]["verbes"])
            listed = "\n".join(f"- {v} (actif : {db[v]['traduction'] if v in db else '?'}) : formes vues "
                               + ", ".join(sorted({x['forme'] for x in seen.get((key, v), [])})) for v in verbs)
        title = "Impératif" if key == "imperatif" else \
            f"Binyan : {HEBREW_BINYANS[binyan]} ({binyan}, passif)\nTemps : {TENSE_NAMES[tense]}"
        text = f"{title}\n\nExplications des leçons :\n\n{lessons(SOURCES[key], concepts)}\n\nVerbes du cours " \
               f"({len(verbs)}) :\n{listed}"
        summary = await ask_checked(client, limit, usage, PROMPT_DEDUCED, text, Summary, check_deduced(verbs),
                                    refused, key)
        moulds_out = [m.model_dump() for m in summary.moules]
        irregular_out = [i.model_dump() for i in summary.irreguliers if i.verbe in verbs]
    targets = [(m, m["representatif"]) for m in moulds_out] + [(i, i["verbe"]) for i in irregular_out]
    tables = await asyncio.gather(*(table(client, limit, usage, v, key, seen, db, imperative, refused)
                                    for _, v in targets))
    for (x, _), rows in zip(targets, tables):
        x["conjugaison"] = rows
    for m in moulds_out:
        m.pop("cle", None)
    results[f"recap:{key}"] = {"binyan": binyan if key != "imperatif" else "", "temps": tense or "imperatif",
                               "statut": "nouvelle", "concepts": SOURCES[key], "intro": summary.intro,
                               "moules": moulds_out, "irreguliers": irregular_out, "note": summary.note}


async def enrich_card(client, limit, usage, key, ctx, results, refused) -> None:
    concepts, db, moulds, summaries = (ctx[k] for k in ("concepts", "db", "moulds", "summaries"))
    card = json.loads(json.dumps(summaries[f"recap:{key}"]))
    tense = key.split(":")[1]
    new = [v for v in moulds[key].get("nouveau (absent des fiches)", {}).get("verbes", {}) if v in db]
    existing = "\n".join(f"Moule « {m['nom']} » : {m['regle']}\n  Verbes : {', '.join(m['verbes'])}"
                         for m in card["moules"])
    existing += "\nIrréguliers : " + (", ".join(i["verbe"] for i in card["irreguliers"]) or "aucun")
    listed = "\n".join(f"- {v} ({db[v]['traduction']}) : {shown(db[v], tense)}" for v in new)
    extra = ENRICH_SOURCES.get(key, [])
    text = (f"Binyan : {HEBREW_BINYANS[card['binyan']]} ({card['binyan']})\nTemps : {TENSE_NAMES[tense]}\n\n"
            f"La fiche existante :\nIntroduction : {card['intro']}\n{existing}\n\n"
            + (f"Nouvelles leçons :\n\n{lessons(extra, concepts)}\n\n" if extra else "")
            + f"Nouveaux verbes ({len(new)}) :\n{listed}")
    names = {m["nom"] for m in card["moules"]}

    def check(e: Enrichment) -> list[str]:
        placed = [p.verbe for p in e.placements]
        fresh = {m.nom for m in e.nouveaux_moules}
        issues = [f"{v} oublié" for v in new if v not in placed]
        issues += [f"{v} placé {placed.count(v)} fois" for v in sorted(set(placed)) if placed.count(v) > 1]
        issues += [f"{v} n'est pas dans la liste" for v in sorted(set(placed)) if v not in new]
        issues += [f"moule inconnu « {p.moule} » pour {p.verbe}" for p in e.placements
                   if p.moule not in names | fresh | {"irrégulier"}]
        issues += [f"irrégulier {p.verbe} sans explication" for p in e.placements
                   if p.moule == "irrégulier" and p.verbe not in {i.verbe for i in e.irreguliers}]
        issues += [f"le représentatif {m.representatif} n'est pas placé dans « {m.nom} »" for m in e.nouveaux_moules
                   if (m.representatif, m.nom) not in {(p.verbe, p.moule) for p in e.placements}]
        return issues
    answer = await ask_checked(client, limit, usage, PROMPT_ENRICH, text, Enrichment, check, refused, key)
    for m in card["moules"]:
        added = [p.verbe for p in answer.placements if p.moule == m["nom"] and p.verbe not in m["verbes"]]
        m["verbes"] += added
        if added:
            m["ajout"] = added
    fresh = [{**m.model_dump(), "verbes": [p.verbe for p in answer.placements if p.moule == m.nom], "ajout": True}
             for m in answer.nouveaux_moules]
    irregular = [{**i.model_dump(), "ajout": True} for i in answer.irreguliers
                 if i.verbe in new and i.verbe not in {x["verbe"] for x in card["irreguliers"]}]
    targets = [(m, m["representatif"]) for m in fresh] + [(i, i["verbe"]) for i in irregular]
    tables = await asyncio.gather(*(table(client, limit, usage, v, key, {}, db, {}, refused) for _, v in targets))
    for (x, _), rows in zip(targets, tables):
        x["conjugaison"] = rows
    card["moules"] += fresh
    card["irreguliers"] += irregular
    if answer.intro_ajout.strip():
        card["intro"] = f"{card['intro']} {answer.intro_ajout.strip()}"
        card["intro_ajout"] = answer.intro_ajout.strip()
    card["concepts"] = card["concepts"] + [c for c in extra if c not in card["concepts"]]
    card["statut"] = "enrichie"
    results[f"recap:{key}"] = card


async def main(args: list[str]) -> None:
    db = json.loads(VERBS.read_text(encoding="utf-8"))
    moulds = json.loads(MOULDS.read_text(encoding="utf-8"))
    summaries = json.loads(SUMMARIES.read_text(encoding="utf-8"))
    seen = course()
    # Les futurs du chapitre 1 absents du rangement des chapitres 2 à 4 : leur moule est calculé de la même façon.
    extra = defaultdict(dict)
    for (tense, inf), _ in seen.items():
        if tense == "futur" and inf in db:
            binyan = BINYANS[db[inf]["binyan"]]
            if not any(inf in m["verbes"] for m in moulds.get(f"{binyan}:futur", {}).values()):
                extra[f"{binyan}:futur"][inf] = future_mould(binyan, inf, db[inf])[0]
    ctx = {"concepts": json.loads(CONCEPTS.read_text(encoding="utf-8")), "db": db, "moulds": moulds, "seen": seen,
           "imperative": json.loads(IMPERATIVE.read_text(encoding="utf-8")), "summaries": summaries, "extra": extra}
    enrich = [k.removeprefix("recap:") for k in summaries if k.startswith("recap:")]
    keys = list(SOURCES) + enrich
    if "--only" in args:
        keys = [k for k in keys if k in args[args.index("--only") + 1].split(",")]
    print(f"{len(keys)} fiches : {sum(k in SOURCES for k in keys)} nouvelles, {sum(k in enrich for k in keys)} "
          f"enrichies ; futurs du chapitre 1 ajoutés : {dict(extra)}", flush=True)
    if "--dry" in args:
        groups, irregular = imposed("paal:futur", moulds, extra.get("paal:futur", {}), db)
        print(f"\n===== prompt (moules imposés) =====\n{PROMPT_IMPOSED}\n\n----- message (paal:futur) -----\n"
              f"{message_imposed('paal:futur', groups, irregular, ctx['concepts'], db)[:3000]} …")
        print(f"\n===== prompt (moules déduits) =====\n{PROMPT_DEDUCED}")
        print(f"\n===== prompt (passé → futur) =====\n{PROMPT_PASSE_FUTUR}")
        print(f"\n===== prompt (enrichissement) =====\n{PROMPT_ENRICH}")
        return
    client, limit, usage, results, refused = AsyncOpenAI(api_key=OPENAI_API_KEY), asyncio.Semaphore(PARALLEL), \
        [0, 0], {}, []
    await asyncio.gather(*((new_card if k in SOURCES else enrich_card)(client, limit, usage, k, ctx, results, refused)
                           for k in keys))
    out = json.loads(OUTPUT.read_text(encoding="utf-8")) if OUTPUT.exists() else {}
    out.update(results)
    OUTPUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(results)} fiches écrites, refus : {refused or 'aucun'} → {OUTPUT.name}")
    print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(sys.argv[1:]))
