"""Les exemples des fiches de concept (cf. demande explicite du user, 2026-11-19), en deux passes Sol par fiche :

1. un point de la fiche sans exemple en reçoit un, écrit par Sol à partir du point seul (terme, sens, règle) : une
   phrase courte d'hébreu moderne, sans nikkoud, avec des mots simples de la vie quotidienne, et sa traduction ;
   aucune phrase du cours ne lui est montrée. Un point qui a déjà un exemple ou plus les garde tels quels.
2. chaque exemple de la fiche (ancien ou nouveau) reçoit les rôles du concept, comme les phrases du cours
   (scripts.element_positions.ROLES) : Sol désigne les mots par leur numéro, le code applique ensuite les mêmes règles
   que scripts.build_element_data (la préposition ל collée au lieu pour 0.07, le ש collé et le mot qui suit pour 0.11,
   le mot clé sans sa particule collée).

Le code vérifie chaque réponse : passe 1, un exemple par point demandé, en hébreu sans nikkoud, de 12 mots au plus,
avec le terme hébreu du point ; passe 2, tous les exemples, des rôles connus, des numéros existants, au moins un rôle
rempli, le mot clé à la bonne forme. Une fiche refusée est redemandée une fois avec la raison du refus.

Les fiches qui viennent de data/expression_topic_texts.json (leçons 0.01 → 0.20, fichier figé) sont recopiées dans
data/element_cards.json sous la clé du concept, comme celle de 0.16 ; le fichier d'origine n'est pas touché.
Écrit dans data/element_cards.json : les nouveaux exemples (« genere »: true), et pour chaque exemple « tokens » et
« roles ». Avec --dry : les prompts et un message, sans appel ; avec --only 0.14,0.38a : seulement ces concepts.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.build_card_examples [--dry] [--only …]
"""

import asyncio
import json
import re
import sys

from openai import AsyncOpenAI
from pydantic import BaseModel

from app.config import DATA_DIR, OPENAI_API_KEY
from app.revision_agent.config import EVALUATOR
from scripts.build_element_data import following_after
from scripts.build_sentence_roles import MARKERS
from scripts.build_sentence_roles import bare as unprefixed
from scripts.element_positions import role_list, tokens

CARDS = DATA_DIR / "element_cards.json"
TOPICS = DATA_DIR / "expression_topic_texts.json"
ELEMENTS = DATA_DIR / "elements.json"
PARALLEL = 8
PRICE_IN, PRICE_OUT = 2 / 1e6, 10 / 1e6  # $ par jeton (gpt-6.1-sol)
NIQQUD = re.compile(r"[֑-ׇ]")
HEBREW = re.compile(r"[א-ת]")
MAX_WORDS = 12
PREFIXES = "והבלמשכ"
# Le mot clé de ces concepts (premier rôle) et ses formes admises, comme pour les phrases du cours.
KEYWORDS = {**{code: forms for code, (_, forms) in MARKERS.items() if code != "0.38"},
            "0.38a": {"יותר", "פחות", "הרבה", "מאוד"}, "0.38b": {"מדי", "יותר"}}
# Précisions sur les rôles, reprises de scripts.build_sentence_roles (les autres rôles sont décrits par leur libellé).
DETAILS = {
    "0.07": "preposition = le mot qui porte la préposition ל (ou אל) du déplacement ; verbe_mouvement = le verbe de "
            "déplacement ; lieu = le mot du lieu où l'on va (souvent le même mot que la préposition, ל collé).",
    "0.11": "marqueur = אחרי, אחרי ש (le mot qui porte le ש collé), ou les deux mots de אחר כך ; suite = laisser vide.",
    "0.14": "marqueur = la préposition את qui introduit le COD (jamais le pronom את « tu ») ; verbe = le verbe dont "
            "dépend ce COD ; cod = le complément lui-même, sans את (le nom, avec son article, ses adjectifs et son "
            "possessif). Un COD indéfini (sans את) remplit seulement verbe et cod.",
    "0.16": "marqueur = הכי ; qualite = l'adjectif ou le verbe que הכי porte au plus haut degré.",
    "0.17": "modal = la forme de צריך ou de יכול ; infinitif = le ou les infinitifs qui en dépendent.",
    "0.29": "premier = le premier nom du groupe (à l'état construit) ; second = le ou les noms qui le complètent.",
    "0.38a": "comparatif = יותר ou פחות (et הרבה ou מאוד qui les renforcent) ; qualite = la caractéristique comparée "
             "(adjectif, adverbe, nom ou verbe) ; objet1 = ce qui est comparé (souvent le sujet) ; objet2 = ce à quoi "
             "on le compare (le mot introduit par מ ou une forme déclinée comme ממני). objet1 et objet2 ne sont "
             "remplis que si la phrase compare vraiment deux choses (cf. demande explicite du user : le sens prime) ; "
             "sinon ils restent vides : « היום יש לי יותר זמן » ou « בפריז פחות חם » n'ont pas d'objet comparé.",
    "0.38b": "exces = מדי, ou יותר מדי (les deux mots) ; qualite = ce qui est en excès (adjectif, verbe ou nom) ; "
             "sujet = de qui ou de quoi l'on parle (vide s'il n'est pas exprimé).",
    "0.42b": "marqueur = כדאי, avec לא s'il est nié ; destinataire = la personne à qui le conseil s'adresse (ל + nom, "
             "ou une forme déclinée comme לך ; vide si elle n'est pas exprimée) ; conseil = l'infinitif du conseil.",
    "0.44": "perception = le verbe de perception conjugué ; sujet = celui qui fait l'action perçue (souvent un pronom "
            "objet comme אותם, ou un nom) ; action = le verbe conjugué de l'action perçue.",
}

PROMPT_EXAMPLES = """Tu es professeur d'hébreu pour des francophones débutants. On te donne la fiche descriptive d'un \
point de grammaire : son titre et ses points (un terme, son sens, sa règle). Pour chaque point marqué « à illustrer », \
écris un exemple :
- une seule phrase d'hébreu moderne, courte (12 mots au plus) et simple, sans nikkoud ;
- avec des mots simples de la vie quotidienne (la maison, la famille, les repas, les courses, l'école, le travail, \
les loisirs), compréhensibles par un débutant ;
- qui illustre exactement ce point : elle emploie le terme hébreu du point s'il en a un, et respecte sa règle ;
- sans nom de locuteur ni guillemets ;
- avec sa traduction française naturelle.
Tu ne donnes d'exemple que pour les points marqués « à illustrer »."""

PROMPT_ROLES = """Tu analyses des phrases d'exemple d'hébreu moderne, tirées de la fiche d'un point de grammaire pour \
francophones débutants. Les mots de chaque phrase sont numérotés (à partir de 0). Pour chaque phrase, tu indiques par \
leurs numéros les mots qui jouent chacun des rôles du concept, là où le concept est employé. Un mot porte souvent un \
préfixe collé (ו ה ב ל מ ש כ) : tu donnes alors le numéro de ce mot entier.

Règles :
- un rôle contient seulement les mots qui le jouent dans cette phrase ; un rôle sans mot dans la phrase reste vide \
(un exemple peut justement montrer l'absence du mot clé) ;
- le concept peut apparaître deux fois dans la phrase : chaque rôle contient alors les mots des deux emplois ;
- le point de la fiche que la phrase illustre est donné avec elle, pour t'aider à voir ce qu'elle montre."""


class Example(BaseModel):
    numero: int
    he: str
    fr: str


class Examples(BaseModel):
    exemples: list[Example]


class Role(BaseModel):
    role: str
    mots: list[int]


class Placement(BaseModel):
    numero: int
    roles: list[Role]


class Placements(BaseModel):
    phrases: list[Placement]


def concept_cards(cards: dict, topics: dict, elements: dict, only: list[str]) -> dict[str, tuple[str, dict]]:
    """{élément: (clé de fiche, fiche)} des concepts ; une fiche de expression_topic_texts est recopiée dans cards."""
    found = {}
    for key, e in elements.items():
        if e["type"] != "concept" or (only and e["concept"] not in only) or not e.get("fiche"):
            continue
        card_key = e["fiche"].removeprefix("expression:")
        if card_key not in cards:
            cards[card_key] = {"type": "concept", "concept": e["concept"], **json.loads(json.dumps(topics[e["fiche"]]))}
        found[key] = (card_key, cards[card_key])
    return found


def describe_point(point: dict) -> str:
    return " — ".join(x for x in (point["term"], point.get("meaning", ""), point.get("rule", "")) if x)


def has_term(point: dict, words: list[str]) -> bool:
    """Le terme hébreu du point est dans la phrase (chaque mot de plus d'une lettre, préfixes collés admis) ; une
    terminaison (« יים », le résultat de « ים → י ») est cherchée en fin de mot."""
    needed = [w for w in tokens(point["term"].split("→")[-1]) if HEBREW.search(w) and len(w) > 1]
    return all(any(t == w or (t.endswith(w) and (len(w) <= 3 or all(c in PREFIXES for c in t[:-len(w)])))
                   for t in words) for w in needed)


def check_examples(card: dict, asked: list[int], answer: Examples) -> tuple[dict, list[str]]:
    points, found, problems = card["course"]["points"], {}, []
    for x in answer.exemples:
        if x.numero not in asked:
            continue
        words = tokens(x.he)
        if NIQQUD.search(x.he) or not HEBREW.search(x.he) or not x.fr.strip():
            problems.append(f"point {x.numero} : phrase hébraïque sans nikkoud et traduction attendues")
        elif len(words) > MAX_WORDS:
            problems.append(f"point {x.numero} : {len(words)} mots, {MAX_WORDS} au plus")
        elif not has_term(points[x.numero - 1], words):
            problems.append(f"point {x.numero} : le terme « {points[x.numero - 1]['term']} » manque")
        else:
            found[x.numero] = {"he": x.he.strip(), "fr": x.fr.strip(), "genere": True}
    problems += [f"point {n} : exemple manquant" for n in asked if n not in found and
                 not any(p.startswith(f"point {n} ") for p in problems)]
    return found, problems


def examples_of(card: dict) -> list[tuple[dict, dict]]:
    return [(point, x) for point in card["course"]["points"] for x in point.get("examples", [])]


def roles_message(element: str, card: dict, label: str) -> str:
    code = element.removeprefix("concept:")
    lines = [f"Le concept : {label} (fiche « {card.get('short') or code} »).", "Ses rôles :"]
    lines += [f"- {role} : {label}" for role, label in role_list(element, "concept")]
    if code in DETAILS:
        lines.append(f"Précisions : {DETAILS[code]}")
    lines.append("\nLes phrases :")
    for n, (point, x) in enumerate(examples_of(card), 1):
        numbered = " ".join(f"{i}:{w}" for i, w in enumerate(tokens(x["he"])))
        lines.append(f"{n}. {numbered}\n   (illustre le point : {describe_point(point)})")
    return "\n".join(lines)


def check_roles(element: str, card: dict, answer: Placements) -> tuple[dict, list[str]]:
    code = element.removeprefix("concept:")
    known = [role for role, _ in role_list(element, "concept")]
    found, problems = {}, []
    pairs = examples_of(card)
    for p in answer.phrases:
        if not 1 <= p.numero <= len(pairs):
            continue
        words = tokens(pairs[p.numero - 1][1]["he"])
        roles = {r.role: sorted(set(r.mots)) for r in p.roles if r.mots}
        wrong = [r for r in roles if r not in known]
        bad = [i for v in roles.values() for i in v if not 0 <= i < len(words)]
        first = known[0]
        forms = KEYWORDS.get(code)
        off = [words[i] for i in roles.get(first, []) if forms and 0 <= i < len(words) and
               unprefixed(words[i]) not in forms and words[i] not in forms]
        if wrong or bad or not roles or off:
            problems.append(f"phrase {p.numero} : " + "; ".join(
                ([f"rôles inconnus {wrong}"] if wrong else []) + ([f"numéros inexistants {bad}"] if bad else []) +
                (["aucun rôle rempli"] if not roles else []) + ([f"{first} doit être {sorted(forms)} : {off}"]
                                                                  if off else [])))
        else:
            found[p.numero] = roles
    problems += [f"phrase {n} : manquante" for n in range(1, len(pairs) + 1)
                 if n not in found and not any(p.startswith(f"phrase {n} ") for p in problems)]
    return found, problems


def same_rules(element: str, words: list[str], roles: dict) -> dict:
    """Les règles des phrases du cours (scripts.build_element_data) : parties de mot et mot qui suit אחרי."""
    code = element.removeprefix("concept:")
    if code == "0.07" and roles.get("preposition"):
        roles["preposition"] = [[r, words[r].index("ל"), words[r].index("ל") + 1]
                                if words[r] not in ("ל", "אל") and "ל" in words[r][:2] else r
                                for r in roles["preposition"]]
    if code == "0.11" and roles.get("marqueur"):
        marker = []
        for r in roles["marqueur"]:
            w = words[r]
            if unprefixed(w) in ("אחרי", "אחר", "כך"):
                marker.append(r if unprefixed(w) == w else [r, len(w) - len(unprefixed(w)), len(w)])
            elif "ש" in w[:3]:  # le mot qui porte le ש collé : seulement le ש
                marker.append([r, w.index("ש"), w.index("ש") + 1])
        roles["marqueur"] = marker
        roles["suite"] = following_after(words, marker)
    if code in KEYWORDS:
        first = role_list(element, "concept")[0][0]
        roles[first] = [r if isinstance(r, list) or unprefixed(words[r]) == words[r] else
                        [r, len(words[r]) - len(unprefixed(words[r])), len(words[r])] for r in roles.get(first, [])]
    order = [role for role, _ in role_list(element, "concept")]
    return {role: roles[role] for role in order if roles.get(role)}


async def ask(client, limit, usage, prompt: str, message: str, model):
    async with limit:
        response = await client.responses.parse(
            model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
            input=[{"role": "system", "content": prompt}, {"role": "user", "content": message}], text_format=model)
    usage[0] += response.usage.input_tokens
    usage[1] += response.usage.output_tokens
    return response.output_parsed


async def with_retry(client, limit, usage, prompt, message, model, check):
    found, problems = check(await ask(client, limit, usage, prompt, message, model))
    if problems:
        retry = message + "\n\nTa réponse précédente a été refusée : " + " ; ".join(problems) + \
            ". Donne de nouveau la réponse complète."
        found, problems = check(await ask(client, limit, usage, prompt, retry, model))
    return found, problems


def examples_message(card: dict, asked: list[int]) -> str:
    lines = [f"Fiche : {card.get('short', '')}", card["course"].get("intro", ""), ""]
    for n, point in enumerate(card["course"]["points"], 1):
        lines.append(f"{n}. {describe_point(point)}" + ("   → à illustrer" if n in asked else ""))
    return "\n".join(lines)


async def card_examples(client, limit, usage, element: str, label: str, card_key: str, card: dict,
                        refused: list) -> None:
    points = card["course"]["points"]
    asked = [n for n, p in enumerate(points, 1) if not p.get("examples")]
    if asked:
        found, problems = await with_retry(client, limit, usage, PROMPT_EXAMPLES, examples_message(card, asked),
                                           Examples, lambda a: check_examples(card, asked, a))
        for n, x in found.items():
            points[n - 1]["examples"] = [x]
        refused += [f"{card_key} {p}" for p in problems]
    if not examples_of(card):
        return
    found, problems = await with_retry(client, limit, usage, PROMPT_ROLES, roles_message(element, card, label),
                                       Placements, lambda a: check_roles(element, card, a))
    for n, (_, x) in enumerate(examples_of(card), 1):
        x["tokens"] = tokens(x["he"])
        if n in found:
            x["roles"] = same_rules(element, x["tokens"], found[n])
    refused += [f"{card_key} {p}" for p in problems]


async def main(args: list[str]) -> None:
    cards = json.loads(CARDS.read_text(encoding="utf-8"))
    topics = json.loads(TOPICS.read_text(encoding="utf-8"))
    elements = json.loads(ELEMENTS.read_text(encoding="utf-8"))
    only = args[args.index("--only") + 1].split(",") if "--only" in args else []
    todo = concept_cards(cards, topics, elements, only)
    missing = sum(1 for _, c in todo.values() for p in c["course"]["points"] if not p.get("examples"))
    print(f"{len(todo)} fiches, {missing} points sans exemple, "
          f"{sum(len(examples_of(c)) for _, c in todo.values())} exemples existants", flush=True)
    if "--dry" in args:
        element, (key, card) = next((e, kc) for e, kc in todo.items()
                                    if any(not p.get("examples") for p in kc[1]["course"]["points"]))
        asked = [n for n, p in enumerate(card["course"]["points"], 1) if not p.get("examples")]
        print(f"\n===== passe 1 : prompt =====\n{PROMPT_EXAMPLES}\n\n----- message ({key}) -----\n"
              f"{examples_message(card, asked)}")
        print(f"\n===== passe 2 : prompt =====\n{PROMPT_ROLES}\n\n----- message ({key}, exemples existants) -----\n"
              f"{roles_message(element, card, elements[element]['libelle'])}")
        return
    client, limit, usage, refused = AsyncOpenAI(api_key=OPENAI_API_KEY), asyncio.Semaphore(PARALLEL), [0, 0], []
    await asyncio.gather(*(card_examples(client, limit, usage, e, elements[e]["libelle"], k, c, refused)
                           for e, (k, c) in todo.items()))
    CARDS.write_text(json.dumps(cards, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"refus : {refused or 'aucun'} → {CARDS.name}")
    print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(sys.argv[1:]))
