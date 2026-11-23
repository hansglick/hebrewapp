"""Le passage « phrase » du nouveau modèle de données (cf. demande explicite du user, 2026-11-17) : pour chaque phrase
qui contient un verbe conjugué, une préposition déclinée ou un pronom objet décliné (data/phrase_elements.json), Sol
décrit chacune de ces formes dans la phrase :
- verbe conjugué : sujet (recopié de la phrase, « implicite » ou « impersonnel »), pronom, genre, nombre ;
- préposition déclinée : pronom, genre, nombre, mot associé (קר dans קר לי, הספר dans הספר שלי, יש dans יש לי) ;
- pronom objet : pronom, genre, nombre, verbe complété, infinitif + forme déclinée (לאהוב אותה), sa traduction.
Genre : masculin, féminin ou non marqué.

Le code vérifie chaque réponse : toutes les formes données et elles seules, sujet / mot associé / verbe présents dans
la phrase, pronom cohérent avec le genre et le nombre, et pour une forme déclinée la personne lue dans la table de
déclinaison (DECLENSIONS). Les phrases refusées sont redemandées une à une avec la raison du refus, puis notées
« refus ».

Résultat : data/sentence_details.json, {identifiant de phrase: {"verbes", "prepositions", "pronoms"}} ; relancer
remplace les phrases traitées, les autres restent. Avec --sample N : N phrases tirées au sort (un tiers au moins
avec une forme déclinée), dans data/sentence_details_sample.json. Avec --dry : le prompt, un message et les chiffres,
sans appel à Sol.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.build_sentence_details [--sample 30] [--dry]
"""

import asyncio
import json
import random
import re
import sys
from typing import Literal

from openai import AsyncOpenAI
from pydantic import BaseModel

from app.config import DATA_DIR, OPENAI_API_KEY
from app.data_loader import get_dataset
from app.revision_agent.config import EVALUATOR

ELEMENTS = DATA_DIR / "phrase_elements.json"
OUTPUT = DATA_DIR / "sentence_details.json"
SAMPLE_OUTPUT = DATA_DIR / "sentence_details_sample.json"
BATCH = 12  # phrases par appel
PARALLEL = 8
PRICE_IN, PRICE_OUT = 2 / 1e6, 10 / 1e6  # $ par jeton (gpt-6.1-sol)
NIQQUD = re.compile(r"[֑-ׇ]")
TENSES = {"present": "présent", "passe": "passé"}

# Personnes d'une forme déclinée, dans l'ordre de DECLENSIONS : (pronom, nombre, genre ; None = lu dans la phrase).
PERSONS = [("je", "singulier", None), ("tu", "singulier", None), ("il", "singulier", "masculin"),
           ("elle", "singulier", "féminin"), ("nous", "pluriel", None), ("vous", "pluriel", "masculin"),
           ("vous", "pluriel", "féminin"), ("ils", "pluriel", "masculin"), ("elles", "pluriel", "féminin")]
DECLENSIONS = {
    "ל": "לי לך לו לה לנו לכם לכן להם להן",
    "של": "שלי שלך שלו שלה שלנו שלכם שלכן שלהם שלהן",
    "ב": "בי בך בו בה בנו בכם בכן בהם בהן",
    "את": "אותי אותך אותו אותה אותנו אתכם|אותכם אתכן|אותכן אותם אותן",
    "עם": "איתי איתך איתו איתה איתנו איתכם איתכן איתם איתן",
    "מ": "ממני ממך ממנו ממנה מאיתנו|מאתנו מכם מכן מהם מהן",
    "אל": "אליי|אלי אליך אליו אליה אלינו אליכם אליכן אליהם אליהן",
}
PERSON_OF = {form: person for forms in DECLENSIONS.values()
             for person, group in zip(PERSONS, forms.split()) for form in group.split("|")}
# Pronom → (nombre, genres permis).
PRONOUNS = {"je": ("singulier", None), "tu": ("singulier", None), "il": ("singulier", {"masculin"}),
            "elle": ("singulier", {"féminin"}), "nous": ("pluriel", None), "vous": ("pluriel", None),
            "ils": ("pluriel", {"masculin"}), "elles": ("pluriel", {"féminin"})}

PROMPT = """Tu es professeur d'hébreu pour des francophones débutants. Pour chaque phrase numérotée, on te donne
l'hébreu, sa traduction française du cours, et des formes relevées dans la phrase. Décris chacune de ces formes, sans
en ajouter ni en retirer, en recopiant exactement la forme donnée.

1. Verbes conjugués (au présent ou au passé) :
   - sujet : le mot ou le groupe de mots sujet du verbe, recopié tel quel de la phrase (« דוד », « אני »,
     « התלמידים ») ; « implicite » si le sujet n'est porté que par la forme du verbe (הלכתי) ; « impersonnel » pour
     un pluriel sans sujet qui veut dire « on » (קוראים לו, אומרים) ;
   - pronom : je, tu, il, elle, nous, vous, ils ou elles, le pronom personnel qui correspond au sujet (« דוד » → il ;
     un sujet impersonnel → ils) ;
   - genre : masculin ou féminin, d'après la forme du verbe, le sujet ou la phrase et sa traduction ; « non marqué »
     si rien ne permet de le savoir ;
   - nombre : singulier ou pluriel.
2. Prépositions déclinées (employées seules, pas comme complément d'un verbe) :
   - pronom, genre, nombre : la personne contenue dans la forme (לנו → nous, pluriel ; לך → tu, singulier, masculin
     ou féminin selon la phrase et sa traduction, « non marqué » si rien ne permet de le savoir) ;
   - mot_associe : le mot de la phrase auquel la forme déclinée se rattache, recopié tel quel : l'adjectif ou le
     prédicat (« קר » dans קר לי), le nom possédé (« הספר » dans הספר שלי), יש ou אין (יש לי).
3. Pronoms objets (forme déclinée qui complète un verbe) :
   - pronom, genre, nombre : comme pour les prépositions déclinées ;
   - verbe : le verbe de la phrase que cette forme complète, recopié tel quel (« אוהב » dans אני אוהב אותה ;
     « לראות » dans אני רוצה לראות אותו) ;
   - infinitif_pronom : l'infinitif de ce verbe suivi de la forme déclinée telle qu'elle est dans la phrase
     (« לאהוב אותה ») ;
   - traduction : sa traduction française, à l'infinitif, avec le pronom (« l'aimer », « l'attendre », « lui
     parler »).
Écris l'hébreu sans nikkoud. Garde le numéro de chaque phrase."""

Pronoun = Literal["je", "tu", "il", "elle", "nous", "vous", "ils", "elles"]
Gender = Literal["masculin", "féminin", "non marqué"]
Number = Literal["singulier", "pluriel"]


class Verb(BaseModel):
    forme: str
    sujet: str
    pronom: Pronoun
    genre: Gender
    nombre: Number


class Preposition(BaseModel):
    forme: str
    pronom: Pronoun
    genre: Gender
    nombre: Number
    mot_associe: str


class ObjectPronoun(BaseModel):
    forme: str
    pronom: Pronoun
    genre: Gender
    nombre: Number
    verbe: str
    infinitif_pronom: str
    traduction: str


class Sentence(BaseModel):
    numero: int
    verbes: list[Verb]
    prepositions: list[Preposition]
    pronoms: list[ObjectPronoun]


class Answer(BaseModel):
    phrases: list[Sentence]


def phrases() -> list[dict]:
    """Les phrases à décrire, avec leur traduction et les formes relevées (dans l'ordre de phrase_elements.json)."""
    data = json.loads(ELEMENTS.read_text(encoding="utf-8"))
    elements, course = data["elements"], get_dataset("phrase")
    result = []
    for p in data["phrases"]:
        forms = {"verbes": [], "prepositions": [], "pronoms": []}
        for e in p["elements"]:
            element = elements[e["id"]]
            if element["type"] == "conjugaison":
                forms["verbes"].append({"forme": e["surface"], "infinitif": element["verbe"],
                                        "temps": element["temps"]})
            elif element["type"] == "preposition":
                forms["prepositions"].append({"forme": e["surface"], "base": element["he"]})
            elif element["type"] == "pronom_objet":
                forms["pronoms"].append({"forme": e["surface"], "base": element["he"]})
        if any(forms.values()):
            lesson, index = p["id"].split(":")
            result.append({"id": p["id"], "he": NIQQUD.sub("", p["he"]),
                           "french": course[lesson][int(index)]["french"].strip(), **forms})
    return result


def describe(number: int, p: dict) -> str:
    lines = [f"{number}. Phrase : {p['he']}", f"   Traduction : {p['french']}"]
    if p["verbes"]:
        lines.append("   Verbes conjugués : " + " ; ".join(
            f"{v['forme']} ({v['infinitif']}, {TENSES[v['temps']]})" for v in p["verbes"]))
    if p["prepositions"]:
        lines.append("   Prépositions déclinées : " + " ; ".join(f["forme"] for f in p["prepositions"]))
    if p["pronoms"]:
        lines.append("   Pronoms objets : " + " ; ".join(f["forme"] for f in p["pronoms"]))
    return "\n".join(lines)


def in_sentence(words: str, text: str) -> bool:
    return bool(words.strip()) and NIQQUD.sub("", words).strip() in text


def person_problem(kind: str, form: dict, answer) -> str:
    number, genders = PRONOUNS[answer.pronom]
    if answer.nombre != number:
        return f"{kind} « {form['forme']} » : « {answer.pronom} » est au {number}, pas au {answer.nombre}"
    if genders and answer.genre not in genders:
        return f"{kind} « {form['forme']} » : « {answer.pronom} » ne peut pas être « {answer.genre} »"
    if "base" in form and (person := PERSON_OF.get(form["forme"])):
        pronoun, number, gender = person
        if answer.pronom != pronoun or (gender and answer.genre != gender):
            expected = pronoun + (f", {gender}" if gender else "")
            return f"{kind} « {form['forme']} » est à la personne « {expected} »"
    return ""


def pair(forms: list[dict], answers: list) -> list[tuple]:
    """Chaque forme relevée avec la réponse de même forme (déjà vérifiées en nombre, dans l'ordre de la phrase)."""
    left = list(answers)
    pairs = []
    for form in forms:
        a = next(a for a in left if NIQQUD.sub("", a.forme).strip() == form["forme"])
        left.remove(a)
        pairs.append((form, a))
    return pairs


def check(p: dict, s: Sentence) -> str:
    """La raison du refus de la réponse de Sol pour la phrase p, ou "" si elle est acceptée."""
    text = p["he"]
    for key, kind in (("verbes", "verbe"), ("prepositions", "préposition déclinée"), ("pronoms", "pronom objet")):
        given = sorted(f["forme"] for f in p[key])
        answered = sorted(NIQQUD.sub("", a.forme).strip() for a in getattr(s, key))
        if given != answered:
            return f"les {kind}s attendus sont exactement : {' ; '.join(given) or 'aucun'}"
    for form, a in pair(p["verbes"], s.verbes):
        if a.sujet not in ("implicite", "impersonnel") and not in_sentence(a.sujet, text):
            return f"le sujet « {a.sujet} » du verbe « {form['forme']} » n'est pas recopié de la phrase"
        if a.sujet == "impersonnel" and a.pronom != "ils":
            return f"un sujet impersonnel (« {form['forme']} ») a le pronom « ils »"
        if reason := person_problem("le verbe", form, a):
            return reason
    for form, a in pair(p["prepositions"], s.prepositions):
        if not in_sentence(a.mot_associe, text):
            return f"le mot associé « {a.mot_associe} » de « {form['forme']} » n'est pas recopié de la phrase"
        if reason := person_problem("la préposition déclinée", form, a):
            return reason
    for form, a in pair(p["pronoms"], s.pronoms):
        if not in_sentence(a.verbe, text):
            return f"le verbe « {a.verbe} » complété par « {form['forme']} » n'est pas recopié de la phrase"
        words = NIQQUD.sub("", a.infinitif_pronom).split()
        if len(words) < 2 or not words[0].startswith("ל") or words[-1] != form["forme"]:
            return (f"infinitif_pronom « {a.infinitif_pronom} » doit être l'infinitif suivi de la forme "
                    f"« {form['forme']} »")
        if not a.traduction.strip():
            return f"la traduction de « {a.infinitif_pronom} » manque"
        if reason := person_problem("le pronom objet", form, a):
            return reason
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
    return {"verbes": [a.model_dump() for a in s.verbes], "prepositions": [a.model_dump() for a in s.prepositions],
            "pronoms": [a.model_dump() for a in s.pronoms]}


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
        results[p["id"]]["nouvel_essai"] = True


def sample(items: list[dict], count: int) -> list[dict]:
    rng = random.Random(17)
    declined = [p for p in items if p["prepositions"] or p["pronoms"]]
    chosen = rng.sample(declined, min(len(declined), max(count // 3, count - count // 2)))
    rest = [p for p in items if p not in chosen]
    return chosen + rng.sample(rest, count - len(chosen))


async def main(args: list[str]) -> None:
    items = phrases()
    counts = {k: sum(len(p[k]) for p in items) for k in ("verbes", "prepositions", "pronoms")}
    print(f"{len(items)} phrases : {counts['verbes']} verbes conjugués, {counts['prepositions']} prépositions "
          f"déclinées, {counts['pronoms']} pronoms objets", flush=True)
    count = int(args[args.index("--sample") + 1]) if "--sample" in args else 0
    if "--missing" in args:  # seulement les phrases dont les formes ne sont pas (toutes) décrites
        done = json.loads(OUTPUT.read_text(encoding="utf-8")) if OUTPUT.exists() else {}
        items = [p for p in items if p["id"] not in done or "refus" in done[p["id"]] or any(
            sorted(f["forme"] for f in p[k]) != sorted(a["forme"] for a in done[p["id"]][k])
            for k in ("verbes", "prepositions", "pronoms"))]
        print(f"à décrire : {len(items)} phrases", flush=True)
    if count:
        items = sample(items, count)
        print(f"échantillon : {len(items)} phrases", flush=True)
    if "--dry" in args:
        print(PROMPT, "\n\n----- message (3 premières phrases) -----\n")
        print("\n\n".join(describe(n, p) for n, p in enumerate(items[:3], 1)))
        return
    client, limit, usage, results = AsyncOpenAI(api_key=OPENAI_API_KEY), asyncio.Semaphore(PARALLEL), [0, 0], {}
    batches = [items[k:k + BATCH] for k in range(0, len(items), BATCH)]
    await asyncio.gather(*(run(client, limit, usage, b, results) for b in batches))
    output = SAMPLE_OUTPUT if count else OUTPUT
    previous = json.loads(output.read_text(encoding="utf-8")) if output.exists() and not count else {}
    previous.update(results)
    output.write_text(json.dumps(dict(sorted(previous.items())), ensure_ascii=False, indent=1), encoding="utf-8")
    refused = [k for k, v in results.items() if "refus" in v]
    retried = sum(1 for v in results.values() if v.get("nouvel_essai"))
    print(f"{len(results) - len(refused)}/{len(results)} phrases acceptées ({retried} après un nouvel essai), "
          f"refus : {refused or 'aucun'} → {output.name}")
    print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(sys.argv[1:]))
