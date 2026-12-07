"""Éléments grammaticaux des questions de jeu de rôle (user, 2026-12-07) : le même relevé que pour les phrases du cours
(conjugaisons, prépositions déclinées, concepts ; scripts build_ch2_4_conjugations, build_ch2_4_declensions,
build_ch1_4_concepts, avec leurs prompts et leurs contrôles), mais avec TOUTES les fiches : aucun concept n'est écarté
pour son niveau. Puis les rôles sont placés comme pour les phrases (build_ch1_4_positions.positioned), les déclinaisons
fusionnées, les conjugaisons rattachées à leur moule (conjugation_moules) et aux fiches vidéo découpées.

Usage : tag_questions.py [--essai | --tout | --nouvelles]. --essai : 10 questions par chapitre (graine 7) ;
--nouvelles : seulement les questions absentes de questions_tags.json, fusionnées avec les autres.
Résultat : questions_tags.json (scratchpad) : {id de la phrase: {"lesson", "he", "fr", "tokens", "occurrences",
"reponse", "reponse_fr"}} ; « niveau » de chaque occurrence = niveau de l'élément (elements_ch0_4.json)."""
import asyncio
import json
import random
import sys

sys.path.insert(0, r"C:\projets\hebrew-app\backend")
sys.stdout.reconfigure(encoding="utf-8")
from openai import AsyncOpenAI

from app.config import OPENAI_API_KEY
from scripts import build_ch1_4_concepts as CO
from scripts import build_ch2_4_conjugations as CJ
from scripts.build_ch2_4_conjugations import IMPERATIVE
from scripts import build_ch2_4_declensions as DE
from scripts.build_ch0_4_assembly import merge_declensions
from scripts.build_ch1_4_positions import DECLENSION_CARDS, VERBS, occurrences_of, positioned
from scripts.build_declension_simplified import PRICE_IN, PRICE_OUT
from scripts.conjugation_moules import fix_labels, load as load_moules, moule_key
from scripts.revision_scope import base_lesson
from scripts.video_fiches_link import split_key

DATA = "C:/projets/hebrew-app/backend/data/"
Q = json.load(open(DATA + "creation_questions_ch0_4.json", encoding="utf-8"))
E = json.load(open(DATA + "elements_ch0_4.json", encoding="utf-8"))
OUT = "questions_tags.json"


def items(mode):
    random.seed(7)
    chosen = {ch: random.sample(ps, 10) for ch, ps in Q.items()} if mode == "--essai" else Q
    if mode == "--nouvelles":
        deja = json.load(open(OUT, encoding="utf-8"))
        chosen = {ch: [p for p in ps if p["id"] not in deja] for ch, ps in Q.items()}
    # identifiant « Q… » : les corrections du cours rangées par identifiant de phrase ne touchent pas les questions
    return [("Q" + p["id"], {"he": p["question"], "fr": p["traduction"], "lesson": p["lesson"], "reponse": p["he"],
                       "reponse_fr": p["fr"]}) for ps in chosen.values() for p in ps]


def level(key: str) -> str:
    if key in E:
        return E[key]["level"]
    if key.startswith("conjugaison:"):  # moule jamais vu ou non relevé : le plus ancien niveau de la fiche
        fiche = key.rsplit(":", 1)[0]
        return min((e["level"] for k, e in E.items() if k.startswith(fiche + ":")), default="", key=position_key)
    if key.startswith("concept:"):
        return base_lesson(key.split(":")[1])
    return ""


def position_key(lesson: str):
    return tuple(int(x) for x in lesson.split("."))


async def main(mode):
    its = items(mode)
    verbs = json.load(open(str(VERBS), encoding="utf-8"))
    imperative = json.load(open(str(IMPERATIVE), encoding="utf-8"))
    known, concepts = DE.tables(), CO.catalog()
    client, limit, usage = AsyncOpenAI(api_key=OPENAI_API_KEY), asyncio.Semaphore(8), [0, 0]
    conj, decl, refused = {}, {}, []
    b = lambda n: [its[i:i + n] for i in range(0, len(its), n)]
    jobs = [CJ.batch(client, limit, usage, x, verbs, imperative, conj, refused) for x in b(CJ.BATCH)]
    jobs += [DE.batch(client, limit, usage, x, known, decl, refused) for x in b(DE.BATCH)]
    jobs += [CO.lesson_batch(client, limit, usage, concepts, x) for x in b(CO.BATCH)]
    res = await asyncio.gather(*jobs)
    found_concepts, refus_concepts = {}, {}
    for r in res:
        if r:
            found_concepts.update(r[0])
            refus_concepts.update(r[1])
    data = {"conjugations": conj, "declensions": decl, "vocabulary": {}, "questions": {}, "verbs": verbs,
            "bases": {c["base"] for c in json.load(open(str(DECLENSION_CARDS), encoding="utf-8")).values()}}
    out = {}
    for pid, p in its:
        s = {**p, "occurrences": [o for o in occurrences_of(pid, data)]}
        for o in s["occurrences"]:
            o.pop("_ancre", None)
            o.pop("fiche", None)
        positioned(s)
        s["occurrences"] += found_concepts.get(pid, [])
        out[pid] = s
    merge_declensions(out)
    fix_labels(out)
    moules, inconnus = load_moules(), []
    for pid, s in out.items():
        occ = []
        for o in s["occurrences"]:
            if o["element"].startswith("conjugaison:"):
                d = moules.get(o["element"], {"moules": [], "verbes": {}})
                ms = d["verbes"].get(o["infinitif"], {}).get("moules")
                if not ms:
                    inconnus.append(f"{o['infinitif']} ({o['element']})")
                    occ.append({**o, "element": o["element"] + ":?", "moule": "moule non relevé"})
                    continue
                occ += [{**o, "element": moule_key(o["element"], d["moules"], m), "moule": m} for m in ms]
            else:
                o["element"] = split_key(o["element"], s, o)
                occ.append(o)
        for o in occ:
            o["niveau"] = level(o["element"])
        s["occurrences"] = occ
    out = {pid[1:]: s for pid, s in out.items()}
    if mode == "--nouvelles":
        out = {**json.load(open(OUT, encoding="utf-8")), **out}
    json.dump(out, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    n = sum(len(s["occurrences"]) for s in out.values())
    print(f"{len(out)} questions, {n} occurrences ; refus : {refused + [f'{k} : {v}' for k, v in refus_concepts.items()] or 'aucun'}")
    print("verbes sans moule relevé :", inconnus or "aucun")
    print(f"{usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.3f} $")


if __name__ == "__main__":
    asyncio.run(main(next((m for m in ("--tout", "--nouvelles") if m in sys.argv), "--essai")))
