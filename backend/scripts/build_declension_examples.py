"""Exemples du cours des fiches de déclinaison (cf. demande explicite du user, 2026-11-23 : des cas pratiques
palpables ; préposition déclinée et pronom objet fusionnés, la frontière n'étant pas tenable) : 3 ou 4 courts extraits
de phrases du cours qui montrent la forme déclinée en situation, en mêlant si possible un emploi avec un verbe
(לדבר איתה) et un emploi avec un nom ou un adjectif (החוזה איתם, חם לי), avec leur traduction.

Sol choisit les extraits parmi les phrases du cours qui contiennent une forme déclinée de la base
(data/sentence_data_ch0_4.json, éléments declinaison:<base>) ; le code vérifie que chaque extrait est recopié exactement
d'une de ces phrases et contient une forme déclinée relevée. HAND remplace un choix à la main.

Écrit « exemples » ([{"he", "fr"}]) dans data/declension_simplified.json, que scripts.build_ch0_4_assembly met dans la
fiche. Avec --dry : le prompt et le message de la première fiche. Usage (depuis backend/) :
.venv/Scripts/python.exe -m scripts.build_declension_examples [--dry]
"""

import asyncio
import json
import sys
from collections import defaultdict

from openai import AsyncOpenAI
from pydantic import BaseModel

from app.config import OPENAI_API_KEY
from app.revision_agent.config import EVALUATOR
from scripts.build_declension_simplified import OUTPUT, PRICE_IN, PRICE_OUT, SENTENCES

PARALLEL = 8
MAX_SENTENCES = 16
# נגד : une seule phrase du cours, sur Israël (traité au féminin) ; un seul extrait (user : garder le bloc).
HAND = {"declinaison:נגד": [{"he": "המלחמות נגדה", "fr": "les guerres contre elle (Israël)"}]}

PROMPT = """Tu complètes, pour un élève francophone débutant en hébreu, la fiche d'une préposition déclinée (avec \
un suffixe de personne : שלי, איתך, אותו…). On te donne l'introduction de la fiche et des phrases du cours où une \
forme déclinée apparaît, avec le mot auquel elle se rattache. Choisis 3 ou 4 courts extraits (de 2 à 6 mots) qui \
donnent une idée concrète de situations où l'on emploie cette forme : si les phrases le permettent, mêle des emplois \
avec un verbe (« parler avec elle ») et des emplois avec un nom ou un adjectif (« le contrat avec eux », « j'ai \
chaud »), avec des personnes et des situations différentes. Chaque extrait est recopié exactement, mot pour mot, \
d'une des phrases données (sans ponctuation de début ou de fin) et contient la forme déclinée ; donne sa traduction en \
français, naturelle et courte, où le sens de la préposition se reconnaît."""


class Example(BaseModel):
    he: str
    fr: str


class Answer(BaseModel):
    exemples: list[Example]


def course_sentences() -> dict[str, list[tuple[str, str, str, str]]]:
    """Par base, les phrases du cours avec une forme déclinée : [(forme, mot lié, phrase, traduction)], les plus
    courtes d'abord, une forme ou un mot lié nouveaux avant ceux déjà vus."""
    found = defaultdict(dict)
    for s in json.loads(SENTENCES.read_text(encoding="utf-8")).values():
        for o in s["occurrences"]:
            kind, _, base = o["element"].partition(":")
            if kind == "declinaison" and o.get("forme"):
                linked = o.get("verbe") or o.get("mot_associe") or ""
                found[base].setdefault(s["he"], (o["forme"], linked, s["he"], s["fr"], bool(o.get("verbe"))))
    out = {}
    for base, rows in found.items():
        # Les emplois avec un verbe et les autres en alternance, pour que les seconds, plus rares, soient proposés.
        lists = []
        for with_verb in (True, False):
            seen, first, rest = set(), [], []
            for r in sorted((r for r in rows.values() if r[4] == with_verb), key=lambda r: len(r[2])):
                (first if r[0] not in seen or (r[1] and r[1] not in seen) else rest).append(r[:4])
                seen |= {r[0], r[1]}
            lists.append(first + rest)
        mixed = [r for pair in zip(*lists) for r in pair] + [r for rs in lists for r in rs[min(map(len, lists)):]]
        out[base] = mixed[:MAX_SENTENCES]
    return out


def message(intro: str, rows) -> str:
    return f"Introduction : {intro}\n\nPhrases du cours :\n" + "\n".join(
        f"- {he} ({fr}) — forme : {f}" + (f", rattachée à : {linked}" if linked else "") for f, linked, he, fr in rows)


async def choose(client, limit, usage, key, intro, rows, results, refused) -> None:
    forms = {r[0] for r in rows}
    note = ""
    for _ in range(2):
        async with limit:
            response = await client.responses.parse(
                model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
                input=[{"role": "system", "content": PROMPT}, {"role": "user", "content": message(intro, rows) + note}],
                text_format=Answer)
        usage[0] += response.usage.input_tokens
        usage[1] += response.usage.output_tokens
        a = response.output_parsed
        issues = [f"« {x.he} » n'est recopié d'aucune phrase" for x in a.exemples
                  if not any(x.he in r[2] for r in rows)]
        issues += [f"« {x.he} » ne contient pas de forme déclinée" for x in a.exemples
                   if not any(f in x.he for f in forms)]
        issues += [f"{len(a.exemples)} extraits au lieu de 3 ou 4" for _ in [0]
                   if not min(3, len(rows)) <= len(a.exemples) <= 4]
        if not issues:
            results[key] = [x.model_dump() for x in a.exemples]
            return
        note = "\n\nTa réponse précédente a été refusée : " + " ; ".join(issues) + ". Donne de nouveau la réponse."
    refused.append(f"{key} : {' ; '.join(issues)}")


async def main(args: list[str]) -> None:
    light = json.loads(OUTPUT.read_text(encoding="utf-8"))
    sentences = course_sentences()
    todo = {k: v for k, v in light.items() if k.split(":", 1)[1] in sentences and k not in HAND}
    print(f"{len(todo)} fiches : {', '.join(k.split(':', 1)[1] for k in todo)}")
    if "--dry" in args:
        key = next(iter(todo))
        print(f"\n===== prompt =====\n{PROMPT}\n\n----- message ({key}) -----\n"
              f"{message(todo[key]['intro'], sentences[key.split(':', 1)[1]])}")
        return
    client, limit, usage, results, refused = AsyncOpenAI(api_key=OPENAI_API_KEY), asyncio.Semaphore(PARALLEL), \
        [0, 0], {}, []
    await asyncio.gather(*(choose(client, limit, usage, k, v["intro"], sentences[k.split(":", 1)[1]], results,
                                  refused) for k, v in todo.items()))
    for key, examples in (results | HAND).items():
        light[key]["exemples"] = examples
    OUTPUT.write_text(json.dumps(light, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(results)} fiches, refus : {refused or 'aucun'}")
    print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(sys.argv[1:]))
