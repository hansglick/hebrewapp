"""Les exercices de la tâche « Complétion » (cf. demande explicite du user, décisions du 2026-11-10), tirés des
éléments des phrases (data/phrase_elements.json et data/phrase_extraction.json, cf. scripts.build_phrase_elements).
Trois types d'exercice, un par énoncé × élément visé :
- concept : début coupé juste avant le premier mot du concept (pour un concept d'une lettre, ל de 0.07, le mot qui la
  porte est la préposition d'un verbe relevée à l'extraction, sinon pas d'exercice) ;
- verbe + pronom objet décliné (verbe suivi d'une préposition déclinée, מחכה לו) : coupé juste avant le verbe ; révise
  la conjugaison, le verbe + préposition et la préposition déclinée ;
- verbe sans préposition déclinée (sans préposition, ou préposition + nom) : coupé juste avant le verbe ; révise la
  conjugaison seulement.
L'indication dépend du type et de la longueur du début (mots hébreux) :
- début de 0 ou 1 mot, et tout verbe + pronom décliné : une traduction guidée, début de la traduction française du
  cours jusqu'aux mots visés (et à ce qu'ils gouvernent pour un concept), terminé par « … » ;
- sinon : le libellé français du concept (CONCEPT_LABELS, sans hébreu) ou « continue avec un verbe <binyan> au
  <temps> », écrit par le code (sans la famille).
L'indice de situation (action) n'existe que hors traduction : celui de revision_course.json (≤ 0.30) est repris, Sol
écrit les autres.

Sol (EVALUATOR) extrait la traduction guidée de la traduction du cours (il ne traduit rien) ; le code la vérifie
(passage mot pour mot au début d'une phrase française, pas la phrase entière, au plus MAX_AFTER mots après la cible,
au moins un pour un concept, pronom présent pour un verbe + pronom) ; un nouvel essai, puis l'exercice est écarté.

Résultat : data/completion_items.json, {"window", "items": [{"id", "phrase", "lesson", "text", "french", "type",
"target", "elements", "words", "prefix", "kind", "indication", "action"}]} ; aucun autre fichier n'est modifié. Avec
--sample N : N exercices par type (moitié de débuts courts), dans data/completion_items_sample.json. Avec --dry :
les chiffres et l'échantillon, sans appel à Sol.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.build_completion_items [--sample 10] [--dry]
"""

import asyncio
import json
import random
import re
import sys
from collections import Counter

from openai import AsyncOpenAI
from pydantic import BaseModel

from app.config import DATA_DIR, OPENAI_API_KEY
from app.data_loader import get_dataset
from app.revision_agent.config import EVALUATOR
from app.revision_agent.utterances import utterances
from scripts.build_revision_phrase_analysis import split_utterances

ELEMENTS = DATA_DIR / "phrase_elements.json"
EXTRACTION = DATA_DIR / "phrase_extraction.json"
OUTPUT = DATA_DIR / "completion_items.json"
SAMPLE_OUTPUT = DATA_DIR / "completion_items_sample.json"
TYPES = ("concept", "verbe_pronom", "verbe")
SHORT = 2  # un début de moins de SHORT mots hébreux est court : indication par traduction guidée
MAX_AFTER = 3  # mots de la traduction guidée après la cible, au plus
PARALLEL = 10
PRICE_IN, PRICE_OUT = 2 / 1e6, 10 / 1e6  # $ par jeton (gpt-6.1-sol)
NIQQUD = re.compile(r"[֑-ׇ]")
HEBREW_WORD = re.compile(r"[א-ת]+")
FRENCH_WORD = re.compile(r"[A-Za-zÀ-ÿ'’-]+")
FRENCH_PRONOUNS = {"me", "m", "te", "t", "lui", "leur", "nous", "vous", "le", "la", "les", "l", "moi", "toi", "elle",
                   "elles", "eux", "y", "en"}
BINYAN_NAMES = {"paal": "פעל", "piel": "פיעל", "hifil": "הפעיל", "hitpael": "התפעל", "nifal": "נפעל", "pual": "פועל",
                "hufal": "הופעל"}
TENSE_NAMES = {"present": "présent", "passe": "passé", "futur": "futur", "imperatif": "impératif"}

# Les libellés des concepts (cf. demande explicite du user : en français, sans aucun mot hébreu), à lire après
# « Continue la phrase en employant… ».
CONCEPT_LABELS = {
    "0.07": "une destination après un verbe de mouvement",
    "0.11": "une succession dans le temps (après, ensuite)",
    "0.14": "un complément d'objet direct défini",
    "0.16": "un superlatif (le plus…)",
    "0.17": "une obligation ou une capacité suivie d'un infinitif",
    "0.19": "un nombre accordé au nom",
    "0.23": "l'âge de quelqu'un",
    "0.28": "« tous » ou « chaque »",
    "0.29": "deux noms liés en état construit",
    "0.30": "un but suivi d'un infinitif",
    "0.31": "un nombre ordinal accordé (premier, deuxième…)",
    "0.32": "un nom au duel (une paire)",
    "0.33a": "quelque chose ou quelqu'un d'indéterminé",
    "0.33b": "une possibilité ou une impossibilité suivie d'un infinitif",
    "0.36": "un pronom complément d'objet direct (le, la, les)",
    "0.37": "une demande de nouvelles de quelqu'un",
    "0.38": "une comparaison, un superlatif ou un excès (plus, moins, le plus, trop)",
    "0.39": "la proximité ou l'éloignement (près de, loin de)",
    "0.40a": "la préposition « de » déclinée avec un pronom",
    "0.40b": "le bon verbe pour « demander »",
    "0.41": "une demande polie pour obtenir quelque chose",
    "0.42a": "la durée ou la répétition (encore, toujours)",
    "0.42b": "un conseil suivi d'un infinitif",
    "0.43": "« avec » décliné avec un pronom",
    "0.44": "un verbe de perception suivi d'un autre verbe",
    "0.48": "une double négation (jamais, rien)",
}

TRANSLATION_PROMPT = """Tu prépares l'indication d'un exercice de complétion d'hébreu pour un élève francophone
débutant. L'élève voit le début d'une phrase hébraïque (parfois vide) et doit la continuer ; l'indication est le
début de la traduction française de la phrase, qui lui dit quoi dire, et il termine ensuite la phrase librement.

On te donne la réplique hébraïque de l'exercice, la traduction française du cours (elle peut contenir plusieurs
phrases ou répliques : ne prends que la phrase qui correspond à la réplique), le type de l'exercice et les mots
hébreux visés.

Renvoie :
- passage : un passage copié MOT POUR MOT dans la traduction du cours (mêmes mots, même orthographe), qui commence au
  début de la phrase française correspondant à la réplique et s'arrête :
  - verbe : juste après la traduction du verbe visé (avec son pronom complément s'il en a un) et, s'il y en a un, le
    petit mot qui annonce la suite (que, quand, de, à, pour, avec…) ;
  - concept : juste après la traduction des mots du concept ET de ce qu'ils gouvernent (l'infinitif après « doit »,
    « peut », « pour » ; l'adjectif après « le plus » ; le nom après un nombre…), jamais sur le concept lui-même ;
  il ne va jamais jusqu'à la fin de la phrase : il reste toujours quelque chose à compléter. N'ajoute pas « … ».
- cible : les mots du passage qui traduisent les mots hébreux visés (pour un verbe suivi d'un pronom : le verbe ET le
  pronom, ex. « lui demande »), copiés tels quels.
Si aucun passage ne convient (les mots visés terminent la phrase, ou la traduction s'en éloigne trop), renvoie deux
chaînes vides."""

ACTION_PROMPT = """Tu es un professeur d'hébreu. On te donne des énoncés d'hébreu pour débutants, chacun avec un
numéro. Pour chacun, donne action_fr, action_he : l'action principale, c'est-à-dire le verbe principal à l'infinitif
et ses compléments, généralisés : quelqu'un / מישהו, quelque chose / משהו, quelque part / למקום כלשהו ou במקום
כלשהו. Ex. : « דוד מספר לתלמידים מאיפה הוא בא » → « raconter quelque chose à quelqu'un » / « לספר משהו למישהו ».
Avec un verbe modal (צריך, יכול, רוצה) suivi d'un infinitif, l'action comprend le modal : « pouvoir donner quelque
chose à quelqu'un » / « יכול לתת משהו למישהו ». Si l'énoncé n'a pas de verbe (phrase nominale, יש, אין, קר לי…),
laisse les deux champs vides. Écris le français sans hébreu, et l'hébreu sans nikkoud ni lettre latine."""

TYPE_NAMES = {"concept": "concept", "verbe_pronom": "verbe suivi d'un pronom (préposition déclinée)",
              "verbe": "verbe"}


class Translation(BaseModel):
    passage: str
    cible: str


class Action(BaseModel):
    number: int
    action_fr: str
    action_he: str


class Actions(BaseModel):
    actions: list[Action]


def find(text: str, word: str) -> int:
    """Position de word dans text, comme mot entier ; -1 s'il n'y est pas."""
    match = re.search(rf"(?<![א-ת]){re.escape(word)}(?![א-ת])", text)
    return match.start() if match else -1


def concept_words(concept: str, words: list[str], raw: dict) -> list[str]:
    """Les mots du concept à chercher : une lettre seule (ל de 0.07) se cherche dans la préposition d'un verbe relevée
    à l'extraction qui commence par elle ; sans un tel mot, rien (pas de coupe au hasard)."""
    found = []
    for w in words:
        if len(w) > 1:
            found.append(w)
        else:
            found += [v["preposition_surface"] for v in raw["verbes"]
                      if (v.get("preposition_surface") or "").startswith(w) and len(v["preposition_surface"]) > 1]
    return found


def french_of(phrase_id: str, phrases: dict) -> str:
    lesson, index = phrase_id.split(":")
    return phrases[lesson][int(index)]["french"]


def exercises() -> list[dict]:
    """Tous les exercices possibles, sans traduction guidée ni indice : un par énoncé × élément visé."""
    data = json.loads(ELEMENTS.read_text(encoding="utf-8"))
    extraction = json.loads(EXTRACTION.read_text(encoding="utf-8"))["phrases"]
    elements, course, items = data["elements"], get_dataset("phrase"), []
    for phrase in data["phrases"]:
        raw = extraction[phrase["id"]]
        parts = split_utterances(NIQQUD.sub("", phrase["he"]))
        declined = {e["surface"]: e["id"] for e in phrase["elements"]
                    if elements[e["id"]]["type"] in ("pronom_objet", "preposition")}
        verb_preps = {e["surface"].split(" … ")[0]: e for e in phrase["elements"]
                      if elements[e["id"]]["type"] == "verbe_prep"}
        targets = []
        for e in phrase["elements"]:
            element = elements[e["id"]]
            if element["type"] == "concept":
                code = e["id"].split(":")[1]
                words = next((c["mots"] for c in raw["concepts"] if c["id"] == code), [])
                targets.append(("concept", [e["id"]], concept_words(code, words, raw), e["surface"]))
            elif element["type"] == "conjugaison":
                verb, prep = e["surface"], verb_preps.get(e["surface"])
                pronoun = prep and prep["surface"].split(" … ")[1]
                if prep and pronoun in declined:
                    targets.append(("verbe_pronom", [e["id"], prep["id"], declined[pronoun]], [verb],
                                    f"{verb} … {pronoun}"))
                else:
                    targets.append(("verbe", [e["id"]] + ([prep["id"]] if prep else []), [verb], verb))
        conjugated = {e["surface"] for e in phrase["elements"] if elements[e["id"]]["type"] == "conjugaison"}
        for verb, prep in verb_preps.items():
            pronoun = prep["surface"].split(" … ")[1]
            if verb not in conjugated and pronoun in declined:  # infinitif + pronom (רוצה לספר לך) : pas de conjugaison
                targets.append(("verbe_pronom", [prep["id"], declined[pronoun]], [verb], f"{verb} … {pronoun}"))
        for kind, ids, words, target in targets:
            for n, text in enumerate(parts):
                hits = [at for w in words if (at := find(text, w)) >= 0]
                if not hits:
                    continue
                if kind == "verbe_pronom" and find(text[min(hits):], target.split(" … ")[1]) < 0:
                    continue  # le verbe sans son pronom (autre réplique de la phrase) : l'exercice est ailleurs
                prefix = text[:min(hits)].strip()
                main = elements[ids[0]]
                items.append({"id": f"{phrase['id']}/{n}#{ids[0]}", "phrase": phrase["id"],
                              "lesson": phrase["lesson"], "text": text, "utterance": n, "utterances": len(parts),
                              "french": french_of(phrase["id"], course),
                              "type": kind, "target": target, "elements": ids, "words": words, "prefix": prefix,
                              "short": len(HEBREW_WORD.findall(prefix)) < SHORT,
                              "binyan": main.get("binyan"), "temps": main.get("temps"), "verbe": main.get("verbe")})
                break  # le premier énoncé de la phrase qui porte l'élément
    return items


def indication_kind(item: dict) -> str:
    if item["type"] == "verbe_pronom" or item["short"]:
        return "traduction"
    return "libelle" if item["type"] == "concept" else "binyan"


def code_indication(item: dict) -> str:
    if item["kind"] == "libelle":
        return CONCEPT_LABELS[item["elements"][0].split(":")[1]]
    if item["kind"] == "binyan":
        return f"continue avec un verbe {BINYAN_NAMES.get(item['binyan'], item['binyan'])} au " \
               f"{TENSE_NAMES.get(item['temps'], item['temps'])}"
    return ""


def sample(items: list[dict], count: int) -> list[dict]:
    """count exercices par type, moitié de débuts courts quand le type en a, répartis sur les leçons et sur des
    éléments différents."""
    rng, kept = random.Random(7), []
    for kind in TYPES:
        pools = [[i for i in items if i["type"] == kind and i["short"] == s] for s in (True, False)]
        if kind == "verbe_pronom":
            pools = [[i for i in items if i["type"] == kind]]
        share = [count // len(pools)] * len(pools)
        share[-1] += count - sum(share)
        for pool, n in zip(pools, share):
            rng.shuffle(pool)
            pool.sort(key=lambda i: i["lesson"])
            seen, picked = set(), []
            step = max(len(pool) // max(n, 1), 1)
            for i in pool[::step] + pool:
                key = i["elements"][0] if kind == "concept" else i["verbe"]
                if key not in seen and i not in picked:
                    seen.add(key)
                    picked.append(i)
                if len(picked) == n:
                    break
            kept += picked
    return kept


def check(item: dict, passage: str, cible: str) -> str:
    """'' si la traduction guidée convient, sinon la raison du refus."""
    french = item["french"].replace("’", "'")
    passage, cible = passage.replace("’", "'").strip().rstrip("….").strip(), cible.replace("’", "'").strip()
    if not passage or not cible:
        return "pas de passage"
    at = french.find(passage)
    if at < 0:
        return "le passage n'est pas copié mot pour mot de la traduction"
    before = french[:at].rstrip()
    if before and before[-1] not in ".?!:…»\"-—":
        return "le passage ne commence pas au début d'une phrase"
    rest = re.split(r"[.?!]", french[at + len(passage):], maxsplit=1)[0]
    if not FRENCH_WORD.search(rest):
        return "le passage va jusqu'à la fin de la phrase"
    if (c := passage.find(cible)) < 0:
        return "la cible n'est pas dans le passage"
    after = FRENCH_WORD.findall(passage[c + len(cible):])
    if len(after) > MAX_AFTER:
        return f"plus de {MAX_AFTER} mots après la cible"
    if item["type"] == "concept" and not after:
        return "le passage s'arrête sur le concept"
    if item["type"] == "verbe_pronom" and not {w.lower().strip("'") for w in re.split(r"[\s']", cible)} \
            & FRENCH_PRONOUNS:
        return "le pronom manque"
    return ""


def full_translation(item: dict) -> str:
    """La traduction de l'énoncé entier (cf. demande explicite du user : un exercice sans traduction guidée valable
    propose la traduction de la phrase) : la phrase française de même rang que l'énoncé quand la traduction en a
    autant, sinon toute la traduction ; sans le nom de celui qui parle (« David : »)."""
    sentences = [s.strip() for s in re.findall(r"[^.?!]+[.?!]*", item["french"]) if FRENCH_WORD.search(s)]
    text = sentences[item["utterance"]] if len(sentences) == item["utterances"] > 1 else item["french"].strip()
    return re.sub(r"^[A-ZÀ-Ý][\w'-]*(?: [A-ZÀ-Ý][\w'-]*)? : ", "", text)


async def parse(client, limit, usage, prompt: str, message: str, schema):
    async with limit:
        response = await client.responses.parse(
            model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
            input=[{"role": "system", "content": prompt}, {"role": "user", "content": message}],
            text_format=schema)
    usage[0] += response.usage.input_tokens
    usage[1] += response.usage.output_tokens
    return response.output_parsed


def translation_message(item: dict) -> str:
    return (f"Réplique : {item['text']}\nTraduction du cours : {item['french']}\nType : {TYPE_NAMES[item['type']]}\n"
            f"Mots hébreux visés : {item['target']}")


async def translate(client, limit, usage, item: dict) -> None:
    """La traduction guidée de l'exercice ; un nouvel essai avec la raison du refus, puis l'exercice est écarté."""
    message = translation_message(item)
    for attempt in range(2):
        result = await parse(client, limit, usage, TRANSLATION_PROMPT, message, Translation)
        reason = check(item, result.passage, result.cible)
        item.setdefault("attempts", []).append({"passage": result.passage, "cible": result.cible, "refus": reason})
        if not reason:
            item["indication"] = result.passage.replace("’", "'").strip().rstrip("….").strip() + " …"
            item["cible"] = result.cible
            return
        message += f"\n\nTa réponse « {result.passage} » est refusée : {reason}. Corrige-la."
    item["kind"], item["indication"] = "traduction_complete", full_translation(item)


async def actions(client, limit, usage, texts: list[str]) -> dict[str, dict]:
    result = await parse(client, limit, usage, ACTION_PROMPT,
                         "\n".join(f"{n}. {t}" for n, t in enumerate(texts, 1)), Actions)
    return {texts[a.number - 1]: {"fr": a.action_fr, "he": a.action_he} for a in result.actions
            if 1 <= a.number <= len(texts)}


HINT_PROMPT = """Exercice de complétion d'hébreu pour débutants francophones : l'élève voit le début d'une phrase et
doit la continuer. Écris l'indice de situation de chaque exercice numéroté, en français, 1 à 8 mots, à partir de la
SUITE de la phrase uniquement (ce qui vient après la coupe) :
- si la suite contient un verbe : ce verbe à l'infinitif et ses compléments, généralisés (quelqu'un, quelque chose,
  quelque part) ;
- sinon : ce que la suite désigne, généralisé (quelque part, quelque chose, quelqu'un, un moment…).
Ne parle jamais de ce qui est dans le début de phrase. Pas d'hébreu."""
# La phrase est coupée au mot du concept : l'indice commence comme la suite (cf. demande explicite du user).
CONCEPT_HINT_PROMPT = HINT_PROMPT + """
Ici, chaque suite commence par le mot d'un point de grammaire : l'indice commence par le sens en français des premiers
mots de la suite (toujours, encore, ensuite, le plus, pour, chaque…), puis ce qui les suit immédiatement ; jamais un
élément plus lointain de la phrase."""
MAX_HINT_WORDS = 8


class Hint(BaseModel):
    number: int
    indice: str


class Hints(BaseModel):
    hints: list[Hint]


def hint_valid(text: str) -> bool:
    return bool(text) and not HEBREW_WORD.search(text) and len(text.split()) <= MAX_HINT_WORDS


async def hints(client, limit, usage, batch: list[dict]) -> None:
    """L'indice de situation des exercices hors traduction, tiré de la suite de la phrase seulement (cf. demande
    explicite du user : jamais de la partie déjà affichée) ; un nouvel essai pour les manquants ou refusés."""
    todo = list(range(1, len(batch) + 1))
    for _ in range(2):
        if not todo:
            break
        prompt = CONCEPT_HINT_PROMPT if batch[0]["kind"] == "libelle" else HINT_PROMPT
        result = await parse(client, limit, usage, prompt, "\n".join(
            f"{n}. Début : {batch[n - 1]['prefix'] or '(vide)'}\n   Suite : {batch[n - 1]['text'][len(batch[n - 1]['prefix']):].strip()}"
            f"\n   Traduction du cours : {batch[n - 1]['french']}" for n in todo), Hints)
        for h in result.hints:
            text = h.indice.strip().rstrip(".")
            if h.number in todo and hint_valid(text):
                batch[h.number - 1]["indice"] = text
        todo = [n for n in todo if not batch[n - 1].get("indice")]
    for n in todo:
        batch[n - 1]["indice"] = ""


async def rewrite_hints(count: int, kinds: tuple = ("libelle", "binyan")) -> None:
    """--hints [N] : récrit les indices de situation de data/completion_items.json (N exercices tirés au hasard pour un
    essai, tous sinon) ; l'ancien indice (action) est gardé à côté."""
    data = json.loads(OUTPUT.read_text(encoding="utf-8"))
    todo = [i for i in data["items"] if i["kind"] in kinds]
    if count:
        todo = random.Random(11).sample(todo, count)
    for i in todo:
        i.pop("indice", None)
    client, limit, usage = AsyncOpenAI(api_key=OPENAI_API_KEY), asyncio.Semaphore(PARALLEL), [0, 0]
    batches = [b[k:k + 40] for kind in kinds if (b := [i for i in todo if i["kind"] == kind])
               for k in range(0, len(b), 40)]  # un paquet ne mêle pas concepts et verbes (prompts différents)
    await asyncio.gather(*(hints(client, limit, usage, batch) for batch in batches))
    OUTPUT.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{sum(bool(i['indice']) for i in todo)}/{len(todo)} indices → {OUTPUT.name}")
    print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


async def main(args: list[str]) -> None:
    if "--hints" in args:
        at = args.index("--hints")
        number = args[at + 1] if len(args) > at + 1 and args[at + 1].isdigit() else "0"
        await rewrite_hints(int(number), ("libelle",) if "--concepts" in args else ("libelle", "binyan"))
        return
    count = int(args[args.index("--sample") + 1]) if "--sample" in args else 0
    items = exercises()
    for i in items:
        i["kind"] = indication_kind(i)
        i["indication"] = code_indication(i)
    stats = Counter((i["type"], i["kind"]) for i in items)
    print(f"{len(items)} exercices : " + ", ".join(f"{t}/{k} {n}" for (t, k), n in sorted(stats.items())), flush=True)
    if count:
        items = sample(items, count)
        print(f"échantillon : {len(items)} exercices", flush=True)
    known = {(u["id"], NIQQUD.sub("", u["text"]).strip()): u.get("action") for _, u in utterances()}
    for i in items:
        if i["kind"] != "traduction" and (action := known.get((i["phrase"], i["text"]))) is not None:
            i["action"] = action
    todo = [i for i in items if i["kind"] == "traduction"]
    missing = sorted({i["text"] for i in items if i["kind"] != "traduction" and "action" not in i})
    print(f"{len(todo)} traductions guidées, {len(missing)} indices de situation à écrire", flush=True)
    if "--dry" in args:
        print(json.dumps(items[:3], ensure_ascii=False, indent=1))
        return
    client, limit, usage = AsyncOpenAI(api_key=OPENAI_API_KEY), asyncio.Semaphore(PARALLEL), [0, 0]
    batches = [missing[k:k + 40] for k in range(0, len(missing), 40)]
    results = await asyncio.gather(*(translate(client, limit, usage, i) for i in todo),
                                   *(actions(client, limit, usage, b) for b in batches))
    written = {text: action for found in results[len(todo):] for text, action in found.items()}
    for i in items:
        if i["kind"] != "traduction":
            i.setdefault("action", written.get(i["text"], {"fr": "", "he": ""}))
    output = SAMPLE_OUTPUT if count else OUTPUT
    window = json.loads(ELEMENTS.read_text(encoding="utf-8"))["window"]
    output.write_text(json.dumps({"window": window, "items": items}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{sum(bool(i['indication']) for i in items)}/{len(items)} indications → {output.name}")
    print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(sys.argv[1:]))
