"""Fiches de déclinaison allégées (cf. demande explicite du user, 2026-11-23) : plus un point par forme (le tableau les
donne déjà) ni de points développés ; la fiche devient une introduction courte avec quelques verbes du cours qui
s'emploient avec le pronom objet, le tableau (inchangé) et un « À retenir » d'une à trois phrases.

Sol réécrit l'introduction et le « À retenir » à partir de la fiche actuelle (data/declension_cards.json) et choisit
3 à 5 verbes parmi ceux relevés dans les phrases du cours (data/sentence_data_ch0_4.json : pronom objet, verbe à
l'infinitif + forme déclinée, avec sa traduction) ; le code vérifie que chaque verbe est recopié de la liste.

Écrit data/declension_simplified.json : {fiche: {"intro", "verbes": [{"he", "fr"}], "a_retenir": [phrases]}}, que
scripts.build_ch0_4_assembly applique. Avec --dry : le prompt et le message de la première fiche ; --only fiche1,fiche2.
Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.build_declension_simplified [--dry] [--only …]
"""

import asyncio
import json
import sys
from collections import Counter, defaultdict

from openai import AsyncOpenAI
from pydantic import BaseModel

from app.config import DATA_DIR, OPENAI_API_KEY
from app.revision_agent.config import EVALUATOR

CARDS = DATA_DIR / "declension_cards.json"
SENTENCES = DATA_DIR / "sentence_data_ch0_4.json"
OUTPUT = DATA_DIR / "declension_simplified.json"
PARALLEL = 8
PRICE_IN, PRICE_OUT = 2 / 1e6, 10 / 1e6  # $ par jeton (gpt-6.1-sol)
MAX_VERBS = 12

PROMPT = """Tu allèges, pour un élève francophone débutant en hébreu, la fiche d'une préposition déclinée (avec \
moi, avec toi…). La fiche gardera seulement : une introduction courte, quelques verbes du cours, le tableau des formes \
(déjà fait, que tu ne réécris pas) et un « À retenir » court. On te donne la fiche actuelle (avec ses points \
détaillés, qui disparaîtront), le tableau et les verbes du cours qui s'emploient avec la forme déclinée (pronom \
objet), du plus fréquent au moins fréquent. Rédige :
- intro : 2 ou 3 phrases : ce que signifie la préposition, et qu'elle se décline (se colle à un suffixe de personne) \
quand on la fait suivre d'un pronom, après un nom ou après un verbe ; pas de liste de formes (le tableau les donne) ;
- verbes : 3 à 5 verbes de la liste (moins s'il y en a moins), choisis parmi les plus fréquents et les plus utiles ; \
recopie exactement l'hébreu (he) et la traduction (fr) de la liste ; aucun si la liste est vide ;
- a_retenir : 1 à 3 phrases courtes, seulement ce que le tableau ne montre pas et qui évite une erreur (une confusion \
avec un mot proche, une distinction de genre qui ne se voit pas sans nikkoud, une base particulière) ; reprends \
l'essentiel de la note et des points « à retenir » de la fiche ; pas d'exemple de phrase.

Écris en français, en tutoyant l'élève ; tout mot hébreu s'écrit en écriture hébraïque, sans nikkoud."""


class Verb(BaseModel):
    he: str
    fr: str


class Answer(BaseModel):
    intro: str
    verbes: list[Verb]
    a_retenir: list[str]


def course_verbs() -> dict[str, list[dict]]:
    """Les verbes du cours avec un pronom objet, par base : [{he, fr, n}], du plus fréquent au moins fréquent ; pour
    un verbe, sa forme la plus fréquente (infinitif + forme déclinée) et sa traduction."""
    seen = defaultdict(Counter)
    for s in json.loads(SENTENCES.read_text(encoding="utf-8")).values():
        for o in s["occurrences"]:
            if o["element"].startswith("pronom_objet:") and o.get("infinitif_pronom"):
                base = o["element"].split(":", 1)[1]
                verb = o["infinitif_pronom"].rsplit(" ", 1)[0]
                seen[base][(verb, o["infinitif_pronom"], o.get("traduction", ""))] += 1
    out = {}
    for base, counter in seen.items():
        by_verb = defaultdict(list)
        for (verb, he, fr), n in counter.most_common():
            by_verb[verb].append((n, he, fr))
        rows = [{"he": v[0][1], "fr": v[0][2], "n": sum(n for n, _, _ in v)} for v in by_verb.values()]
        out[base] = sorted(rows, key=lambda r: -r["n"])[:MAX_VERBS]
    return out


def message(card: dict, verbs: list[dict]) -> str:
    course = card["course"]
    points = "\n".join(f"- [{course.get('categories', {}).get(p.get('categorie'), p.get('categorie'))}] {p['term']}"
                       + (f" ({p['meaning']})" if p.get("meaning") else "") + f" : {p.get('rule', '')}"
                       for p in course.get("points", []))
    table = "\n".join(" | ".join(r[:2]) for t in course.get("tables", []) for r in t["rows"])
    listing = "\n".join(f"- {v['he']} : {v['fr']} ({v['n']} fois)" for v in verbs) or "(aucun)"
    return (f"Fiche : {card['short']}\nPrésentation : {card.get('details', '')}\nIntroduction actuelle : "
            f"{course.get('intro', '')}\n\nPoints actuels :\n{points}\n\nNote actuelle : {course.get('note', '')}\n\n"
            f"Tableau (personne | forme) :\n{table}\n\nVerbes du cours avec le pronom objet :\n{listing}")


async def simplify(client, limit, usage, key, card, verbs, results, refused) -> None:
    allowed = {(v["he"], v["fr"]) for v in verbs}
    note = ""
    for _ in range(2):
        async with limit:
            response = await client.responses.parse(
                model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
                input=[{"role": "system", "content": PROMPT}, {"role": "user", "content": message(card, verbs) + note}],
                text_format=Answer)
        usage[0] += response.usage.input_tokens
        usage[1] += response.usage.output_tokens
        a = response.output_parsed
        issues = [f"{v.he} : {v.fr} n'est pas recopié de la liste" for v in a.verbes if (v.he, v.fr) not in allowed]
        issues += [f"{len(a.verbes)} verbes au lieu de 3 à 5" for _ in [0] if verbs and not
                   min(3, len(verbs)) <= len(a.verbes) <= 5]
        issues += [f"{len(a.a_retenir)} phrases à retenir au lieu de 1 à 3" for _ in [0]
                   if not 1 <= len(a.a_retenir) <= 3]
        if not issues:
            results[key] = {"intro": a.intro, "verbes": [v.model_dump() for v in a.verbes], "a_retenir": a.a_retenir}
            return
        note = "\n\nTa réponse précédente a été refusée : " + " ; ".join(issues) + ". Donne de nouveau la réponse."
    refused.append(f"{key} : {' ; '.join(issues)}")


async def main(args: list[str]) -> None:
    cards = json.loads(CARDS.read_text(encoding="utf-8"))
    if "--only" in args:
        cards = {k: v for k, v in cards.items() if k in args[args.index("--only") + 1].split(",")}
    verbs = course_verbs()
    if "--dry" in args:
        key = next(iter(cards))
        print(f"===== prompt =====\n{PROMPT}\n\n----- message ({key}) -----\n"
              f"{message(cards[key], verbs.get(cards[key]['base'], []))}")
        return
    client, limit, usage, results, refused = AsyncOpenAI(api_key=OPENAI_API_KEY), asyncio.Semaphore(PARALLEL), \
        [0, 0], {}, []
    await asyncio.gather(*(simplify(client, limit, usage, k, c, verbs.get(c["base"], []), results, refused)
                           for k, c in cards.items()))
    out = json.loads(OUTPUT.read_text(encoding="utf-8")) if OUTPUT.exists() else {}
    out.update(results)
    OUTPUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(results)} fiches, refus : {refused or 'aucun'}")
    print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(sys.argv[1:]))
