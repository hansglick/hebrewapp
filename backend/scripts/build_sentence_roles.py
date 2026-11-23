"""Le passage « rôles » du nouveau modèle de données (cf. demande explicite du user, 2026-11-18) : Sol désigne, par
leur numéro dans la phrase, les mots de chaque rôle là où le code ne peut pas le faire avec certitude
(scripts.element_positions) :
- les concepts dont les rôles demandent de comprendre la phrase (SOL_CONCEPTS : 0.14, 0.16, 0.17, 0.29, 0.38, 0.42b,
  0.44) ;
- les occurrences dont un mot reste ambigu (« a_placer » dans data/sentence_data.json) ;
- en vérification, les occurrences que le code a placées parmi des mots répétés (ordre ou proximité) : Sol les place
  sans voir le choix du code ; en cas de désaccord, la réponse de Sol remplace celle du code (l'essai lui a donné
  raison), et le désaccord est noté dans la revue.

Le code vérifie chaque réponse : tous les éléments demandés, des rôles connus, des numéros de mots existants, les
rôles obligatoires remplis, le mot clé du concept (את, הכי, צריך / יכול, כדאי…) au bon rôle, et pour un mot déjà relevé,
une copie de ce mot. Une phrase refusée est redemandée seule avec la raison du refus, puis notée « refus ».

Résultat : data/sentence_roles.json, {phrase: {"<élément>#<rang>": {rôle: [numéros]}}}, repris par
scripts.build_element_data ; data/sentence_roles_review.json : les désaccords avec le code et les refus. Avec
--sample : un essai sur 30 phrases (dont les exemples du user), dans data/sentence_roles_sample.json. Avec --dry : le
prompt, un message et les chiffres, sans appel à Sol.

Avec --ids a,b,c : seulement ces phrases, ajoutées aux résultats déjà obtenus.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.build_sentence_roles [--sample] [--dry] [--ids …]
"""

import asyncio
import json
import random
import sys
from collections import Counter

from openai import AsyncOpenAI
from pydantic import BaseModel

from app.config import DATA_DIR, OPENAI_API_KEY
from app.revision_agent.config import EVALUATOR
from scripts.element_positions import SOL_CONCEPTS, candidates, index_of, role_list

SENTENCES = DATA_DIR / "sentence_data.json"
ELEMENTS = DATA_DIR / "elements.json"
OUTPUT = DATA_DIR / "sentence_roles.json"
REVIEW = DATA_DIR / "sentence_roles_review.json"
SAMPLE_OUTPUT = DATA_DIR / "sentence_roles_sample.json"
BATCH = 8  # phrases par appel
PARALLEL = 8
PRICE_IN, PRICE_OUT = 2 / 1e6, 10 / 1e6  # $ par jeton (gpt-6.1-sol)
EXAMPLES = ["0.44:22", "0.38:13", "0.20:15-2", "0.34:13", "0.44:20", "0.09:16", "0.42:28", "0.39:11", "0.38:14",
            "0.16:34-1"]
# Rôles qui peuvent rester vides (le reste est obligatoire).
OPTIONAL = {"sujet", "mot_associe", "objet1", "objet2", "destinataire", "suite", "nom"}
REQUIRED = {("0.44", "sujet")}  # sauf ici
OPTIONAL_IN = {("0.17", "infinitif")}  # et en plus : « אני לא יכולה עכשיו » (infinitif sous-entendu)
MARKERS = {  # concept → (rôle du mot clé, formes admises sans le ו de liaison)
    "0.14": ("marqueur", {"את"}),
    "0.16": ("marqueur", {"הכי"}),
    "0.17": ("modal", {"צריך", "צריכה", "צריכים", "צריכות", "יכול", "יכולה", "יכולים", "יכולות", "יכולתי",
                       "יכולת", "יכל", "יכלה", "יכולנו", "יכולתם", "יכולתן", "יכלו"}),
    "0.38": ("comparatif", {"יותר", "פחות", "מדי", "הרבה", "מאוד"}),
    "0.42b": ("marqueur", {"כדאי", "שכדאי", "לא"}),
}

PROMPT = """Tu analyses des phrases d'hébreu moderne d'un cours pour francophones débutants. Les mots de chaque phrase \
sont numérotés (à partir de 0). Pour chaque élément demandé, tu indiques par leurs numéros les mots qui jouent chacun \
de ses rôles. Un mot porte souvent un préfixe collé (ו ה ב ל מ ש כ) : tu donnes alors le numéro de ce mot entier.

Règles générales :
- un rôle contient seulement les mots qui le jouent dans cette phrase, à l'endroit précis où l'élément est employé ; \
quand un mot apparaît plusieurs fois, choisis la copie qui correspond vraiment à l'élément ;
- quand des « mots relevés » sont donnés, ils indiquent quels mots chercher (ils peuvent manquer de précision : \
un mot de trop ou en moins) ; quand un rôle est suivi de mots entre guillemets, tu désignes une copie de ces mots ;
- un rôle facultatif sans mot dans la phrase reste vide ; un rôle obligatoire est toujours rempli ;
- un élément peut apparaître deux fois (deux את, deux groupes en état construit…) : chaque rôle contient alors les \
mots des deux emplois.

Les rôles des concepts :
- 0.14 (complément d'objet direct défini) : marqueur = la préposition את qui introduit le COD (jamais le pronom את \
« tu ») ; verbe = le verbe dont dépend ce COD ; cod = le complément lui-même, sans את (le nom, avec son article, ses \
adjectifs et son possessif).
- 0.16 (superlatif) : marqueur = הכי ; qualite = l'adjectif ou le verbe que הכי porte au plus haut degré.
- 0.17 (obligation ou capacité + infinitif) : modal = la forme de צריך ou de יכול ; infinitif = le ou les \
infinitifs qui en dépendent.
- 0.29 (état construit) : premier = le premier nom du groupe (à l'état construit) ; second = le ou les noms qui le \
complètent ; s'il y a plusieurs groupes, chaque rôle réunit les mots de tous les groupes.
- 0.38 (comparaison ou excès ; le superlatif avec הכי relève de 0.16) : comparatif = le ou les mots du degré \
(יותר, פחות, מדי, et הרבה ou מאוד qui les renforcent) ; qualite = la caractéristique comparée (adjectif, adverbe, \
nom ou verbe) ; objet1 = ce qui est comparé (souvent le sujet ; vide s'il n'est pas exprimé) ; objet2 = ce à quoi \
on le compare (le mot introduit par מ ou מאשר, ou une préposition déclinée comme ממני ; vide s'il n'y en a pas) ; \
objet1 et objet2 restent vides si la phrase ne compare pas vraiment deux choses (« היום יש לי יותר זמן »).
- 0.42b (conseil + infinitif) : marqueur = כדאי, avec לא s'il est nié ; destinataire = la personne à qui le conseil \
s'adresse (ל + nom, ou une forme déclinée comme לך ; vide si elle n'est pas exprimée) ; conseil = l'infinitif (ou les \
infinitifs) du conseil.
- 0.44 (verbe de perception + autre verbe) : perception = le verbe de perception conjugué (entendre, voir) ; sujet = \
celui qui fait l'action perçue (souvent un pronom objet comme אותם ou אותה, ou un nom) ; action = le verbe conjugué \
de l'action perçue.

Pour les autres éléments, les rôles sont décrits avec l'élément (verbe conjugué et son sujet, forme déclinée et le mot \
associé, verbe complété par un pronom objet, préposition et verbe d'un couple de vocabulaire, cible d'une question…). \
Le sujet d'un verbe conjugué est le mot de la phrase qui fait l'action de ce verbe-là."""


class Role(BaseModel):
    role: str
    mots: list[int]


class Placement(BaseModel):
    ref: str
    roles: list[Role]


class Sentence(BaseModel):
    numero: int
    elements: list[Placement]


class Answer(BaseModel):
    phrases: list[Sentence]


def repeated(words: list[str], refs: list) -> bool:
    return any(words.count(words[index_of(r)]) > 1 for r in refs)


def tasks() -> list[dict]:
    """Les phrases à traiter, avec leurs éléments : à placer (concept de SOL_CONCEPTS, mot ambigu) ou à vérifier."""
    sentences = json.loads(SENTENCES.read_text(encoding="utf-8"))
    elements = json.loads(ELEMENTS.read_text(encoding="utf-8"))
    result = []
    for pid, s in sentences.items():
        rank: Counter = Counter()
        items = []
        for o in s["occurrences"]:
            key = f"{o['element']}#{rank[o['element']]}"
            rank[o["element"]] += 1
            kind = elements[o["element"]]["type"]
            code = o["element"].removeprefix("concept:")
            sol = kind == "concept" and code in SOL_CONCEPTS
            check = any(repeated(s["tokens"], refs) for refs in o["roles"].values())
            if not (sol or o.get("a_placer") or check):
                continue
            hints = {role: text_of(s, refs) for role, refs in o["roles"].items()} if not sol else {}
            for role, words in (o.get("a_placer") or {}).items():
                hints[role] = " ".join(words)
            items.append({"key": key, "element": o["element"], "kind": kind, "code": code if sol else "",
                          "label": label(elements[o["element"]]),
                          "mots": o.get("mots", []), "roles": role_list(o["element"], kind), "hints": hints,
                          "mode": "placer" if sol or o.get("a_placer") else "vérifier",
                          "code_roles": o["roles"]})
        if items:
            result.append({"id": pid, "he": s["he"], "fr": s["fr"], "tokens": s["tokens"], "items": items})
    return result


def label(e: dict) -> str:
    """Le nom de l'élément dans le message."""
    if e["type"] == "conjugaison":
        return f"{e['binyan']} {e['famille']} {e['temps']}"
    if e["type"] in ("preposition", "pronom_objet"):
        return e["base"]
    return e.get("libelle") or e.get("he", "")


def optional(item: dict, role: str) -> bool:
    return (role in OPTIONAL and (item["code"], role) not in REQUIRED) or (item["code"], role) in OPTIONAL_IN


def text_of(s: dict, refs: list) -> str:
    """Le texte des mots désignés (mot entier pour une partie de mot)."""
    return " ".join(s["tokens"][index_of(r)] for r in refs)


def describe(number: int, p: dict) -> str:
    lines = [f"Phrase {number} : {p['he']}", f"Traduction : {p['fr']}",
             "Mots : " + " | ".join(f"{i} {w}" for i, w in enumerate(p["tokens"])), "Éléments :"]
    for n, item in enumerate(p["items"], 1):
        head = (f"concept {item['code']} ({item['label']})" if item["code"] else
                f"{item['kind']} « {item['label']} »")
        noted = f" ; mots relevés : {' '.join(item['mots'])}" if item["code"] and item["mots"] else ""
        roles = " ; ".join(f"{role} = {label}" + (f" (« {item['hints'][role]} »)" if item["hints"].get(role) else "")
                           + (", facultatif" if optional(item, role) else "") for role, label in item["roles"])
        lines.append(f"- e{n} · {head}{noted} ; rôles : {roles}")
    return "\n".join(lines)


def bare(word: str) -> str:
    """Le mot sans ses particules collées de liaison ou de subordination (ו, ש, כש)."""
    for prefix in ("וכש", "כש", "וש", "ש", "ו"):
        if word.startswith(prefix) and len(word) > len(prefix) + 1:
            return word[len(prefix):]
    return word


def check(p: dict, s: Sentence) -> str:
    """La raison du refus de la réponse, ou "" si elle est acceptée."""
    given = {e.ref: e for e in s.elements}
    for n, item in enumerate(p["items"], 1):
        e = given.get(f"e{n}")
        if e is None:
            return f"l'élément e{n} manque"
        allowed = {role for role, _ in item["roles"]}
        roles = {r.role: r.mots for r in e.roles}
        if unknown := set(roles) - allowed:
            return f"e{n} : rôle inconnu {sorted(unknown)}"
        for role, numbers in roles.items():
            if any(not 0 <= i < len(p["tokens"]) for i in numbers):
                return f"e{n} : numéro de mot inexistant dans le rôle {role}"
        for role, _ in item["roles"]:
            if not optional(item, role) and not roles.get(role):
                return f"e{n} : le rôle obligatoire {role} est vide"
            hint = item["hints"].get(role)
            if hint and roles.get(role):
                expected = {index_of(c[0]) for spec in [hint] for c in candidates(p["tokens"], spec)}
                expected |= {index_of(c[0]) for w in hint.split() for c in candidates(p["tokens"], w)}
                if not set(roles[role]) <= expected:
                    return f"e{n} : le rôle {role} doit désigner une copie de « {hint} »"
        if item["code"] in MARKERS:
            role, forms = MARKERS[item["code"]]
            if not all(bare(p["tokens"][i]) in forms for i in roles.get(role, [])):
                return f"e{n} : le rôle {role} ne contient que {' / '.join(sorted(forms))}"
    return ""


async def ask(client, limit, usage, batch: list[dict], extra: str = "") -> Answer:
    message = "\n\n".join(describe(n, p) for n, p in enumerate(batch, 1)) + extra
    async with limit:
        response = await client.responses.parse(
            model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
            input=[{"role": "system", "content": PROMPT}, {"role": "user", "content": message}], text_format=Answer)
    usage[0] += response.usage.input_tokens
    usage[1] += response.usage.output_tokens
    return response.output_parsed


def store(p: dict, s: Sentence) -> dict:
    return {item["key"]: {r.role: r.mots for r in e.roles if r.mots}
            for item, e in zip(p["items"], sorted(s.elements, key=lambda e: int(e.ref[1:])))}


async def run(client, limit, usage, batch: list[dict], results: dict) -> None:
    answer = await ask(client, limit, usage, batch)
    by_number = {s.numero: s for s in answer.phrases}
    for n, p in enumerate(batch, 1):
        s = by_number.get(n)
        reason = check(p, s) if s else "phrase absente de la réponse"
        if not reason:
            results[p["id"]] = store(p, s)
            continue
        retry = await ask(client, limit, usage, [p], f"\n\nUne réponse précédente a été refusée : {reason}. Corrige.")
        s = next(iter(retry.phrases), None)
        second = check(p, s) if s else "phrase absente de la réponse"
        results[p["id"]] = store(p, s) if not second else {"refus": second, "premier_refus": reason}


def split(items: list[dict], results: dict) -> tuple[dict, dict]:
    """Les rôles retenus (à placer, et ceux de Sol en cas de désaccord) et la revue : désaccords et refus."""
    kept, review = {}, {}
    for p in items:
        answer = results.get(p["id"], {})
        if "refus" in answer:
            review[p["id"]] = {"he": p["he"], **answer}
            continue
        for item in p["items"]:
            got = answer.get(item["key"], {})
            if item["mode"] == "placer":
                kept.setdefault(p["id"], {})[item["key"]] = got
                continue
            mine = {role: [index_of(r) for r in refs] for role, refs in item["code_roles"].items()}
            if any(sorted(mine.get(role, [])) != sorted(got.get(role, [])) for role in set(mine) | set(got)):
                kept.setdefault(p["id"], {})[item["key"]] = got
                review.setdefault(p["id"], {"he": p["he"], "désaccords": []})["désaccords"].append(
                    {"element": item["key"], "code": {r: text_of(p, v) + f" {v}" for r, v in mine.items()},
                     "sol": {r: text_of(p, v) + f" {v}" for r, v in got.items()}})
    return kept, review


async def main(args: list[str]) -> None:
    items = tasks()
    modes = Counter(i["mode"] for p in items for i in p["items"])
    print(f"{len(items)} phrases : {modes['placer']} éléments à placer, {modes['vérifier']} à vérifier", flush=True)
    sample = "--sample" in args
    only = args[args.index("--ids") + 1].split(",") if "--ids" in args else []
    if only:  # seulement ces phrases, ajoutées aux résultats déjà obtenus
        items = [p for p in items if p["id"] in only]
    if sample:
        rng = random.Random(5)
        chosen = [p for p in items if p["id"] in EXAMPLES]
        by_code = {}
        for p in items:
            for i in p["items"]:
                by_code.setdefault(i["code"] or i["mode"], []).append(p)
        for code, group in sorted(by_code.items()):
            for p in rng.sample(group, min(3, len(group))):
                if p not in chosen and len(chosen) < 30:
                    chosen.append(p)
        items = chosen
        print(f"échantillon : {len(items)} phrases, {sum(len(p['items']) for p in items)} éléments", flush=True)
    if "--dry" in args:
        print(PROMPT, "\n\n----- message (2 phrases) -----\n")
        shown = [p for p in items if p["id"] in ("0.44:22", "0.34:13")] or items[:2]
        print("\n\n".join(describe(n, p) for n, p in enumerate(shown, 1)))
        return
    client, limit, usage, results = AsyncOpenAI(api_key=OPENAI_API_KEY), asyncio.Semaphore(PARALLEL), [0, 0], {}
    batches = [items[k:k + BATCH] for k in range(0, len(items), BATCH)]
    await asyncio.gather(*(run(client, limit, usage, b, results) for b in batches))
    kept, review = split(items, results)
    if sample:
        SAMPLE_OUTPUT.write_text(json.dumps({"roles": kept, "revue": review}, ensure_ascii=False, indent=1),
                                 encoding="utf-8")
    else:
        if only:
            previous = json.loads(OUTPUT.read_text(encoding="utf-8"))
            old_review = {k: v for k, v in json.loads(REVIEW.read_text(encoding="utf-8")).items() if k not in only}
            kept, review = {**previous, **kept}, {**old_review, **review}
        OUTPUT.write_text(json.dumps(dict(sorted(kept.items())), ensure_ascii=False, indent=1), encoding="utf-8")
        REVIEW.write_text(json.dumps(dict(sorted(review.items())), ensure_ascii=False, indent=1), encoding="utf-8")
    refused = [k for k, v in review.items() if "refus" in v]
    disagree = sum(len(v.get("désaccords", [])) for v in review.values())
    print(f"{len(items) - len(refused)}/{len(items)} phrases acceptées, refus : {refused or 'aucun'} ; "
          f"{disagree} désaccords avec le code → {(SAMPLE_OUTPUT if sample else OUTPUT).name}")
    print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(sys.argv[1:]))
