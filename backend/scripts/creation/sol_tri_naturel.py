"""Tri des phrases (user, 2026-12-06) : Sol dit si chaque phrase du cours (ch. 0–4, pas une question, sans doublon)
pourrait être dite naturellement dans une conversation en Israël. Les phrases de récit, complexes, dépendant de
l'histoire ou parlant d'un tiers sont gardées (user). Usage : sol_tri_naturel.py [--dry] [--echantillon N].
Résultat fusionné dans tri_naturel.json (scratchpad) : {id: {he, fr, lesson, naturelle, raison}}."""
import json
import random
import sys
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, r"C:\projets\hebrew-app\backend")
sys.stdout.reconfigure(encoding="utf-8")
from pydantic import BaseModel
from scripts.build_declension_simplified import PRICE_IN, PRICE_OUT

DATA = "C:/projets/hebrew-app/backend/data/"
OUT = "tri_naturel.json"
S = json.load(open(DATA + "sentence_data_ch0_4.json", encoding="utf-8"))
LOT = 25

PROMPT = """Tu es un Israélien natif qui aide à préparer des exercices de jeu de rôle pour des élèves francophones : on posera à l'élève une question en hébreu, et une phrase du cours servira de modèle de réponse.

Pour chaque phrase ci-dessous, dis si quelqu'un pourrait la dire, spontanément, dans une conversation de la vie réelle en Israël, en réponse à une question (d'un ami, d'un proche, d'un collègue, d'un voisin…).

GARDE (naturelle = oui) :
- les affirmations ordinaires sur soi, sur les autres, sur la vie quotidienne, même très simples ;
- les phrases complexes, les phrases de récit, celles qui parlent d'une tierce personne ou d'un personnage, celles qui supposent un contexte (une histoire, une situation) : on imaginera la situation et la question qui va avec.

REJETTE (naturelle = non) :
- les consignes et les ordres adressés à l'interlocuteur (« Racontez-moi ce que vous avez fait aujourd'hui ») ;
- les proverbes, formules toutes faites, citations, slogans (« Aimez-vous les uns les autres ») ;
- les phrases d'exemple artificielles, que personne ne dirait dans la vraie vie (phrase de grammaire, tournure bizarre, contenu absurde) ;
- les salutations, remerciements ou formules de politesse seules ;
- les phrases qui parlent de la langue ou du texte étudié (définition, sens d'un mot, contraire, « le texte parle de… », « X n'est pas mentionné dans le texte ») ;
- les fragments sans verbe et les simples énumérations (« Deux cent cinquante et une employées », « Du béton… », « Feu feu feu ! »).

Juge le naturel de la phrase hébraïque (la traduction n'est là que pour t'aider). Pour chaque phrase : son numéro, naturelle (true / false) et, si false, une raison très courte en français (vide sinon)."""


class V(BaseModel):
    numero: int
    naturelle: bool
    raison: str


class R(BaseModel):
    verdicts: list[V]


def pool():
    seen, out = set(), []
    for i, s in S.items():
        if "?" in s["he"] or s["he"] in seen:
            continue
        seen.add(s["he"])
        out.append(i)
    return out


def message(ids):
    return "\n".join(f"{n}. {S[i]['he']} = {S[i]['fr']}" for n, i in enumerate(ids, 1))


def run(ids):
    from openai import OpenAI
    from app.config import OPENAI_API_KEY
    from app.revision_agent.config import EVALUATOR
    client = OpenAI(api_key=OPENAI_API_KEY, timeout=600)
    r = client.responses.parse(model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
                               input=[{"role": "system", "content": PROMPT}, {"role": "user", "content": message(ids)}],
                               text_format=R)
    by = {v.numero: v for v in r.output_parsed.verdicts}
    return {i: by[n] for n, i in enumerate(ids, 1) if n in by}, r.usage.input_tokens * PRICE_IN + \
        r.usage.output_tokens * PRICE_OUT


if __name__ == "__main__":
    ids = pool()
    if "--echantillon" in sys.argv:  # n phrases réparties également entre les chapitres
        n = int(sys.argv[sys.argv.index("--echantillon") + 1])
        random.seed(11)
        ids = [i for ch in "01234" for i in random.sample([i for i in ids if i.split(".")[0] == ch], n // 5)]
    try:
        res = json.load(open(OUT, encoding="utf-8"))
    except FileNotFoundError:
        res = {}
    ids = [i for i in ids if i not in res]
    lots = [ids[k:k + LOT] for k in range(0, len(ids), LOT)]
    if "--dry" in sys.argv:
        print(PROMPT + "\n\n--- premier lot ---\n" + message(lots[0]))
        print(f"\n{len(ids)} phrases, {len(lots)} appels")
        sys.exit()
    with ThreadPoolExecutor(8) as ex:
        done = list(ex.map(run, lots))
    for verdicts, _ in done:
        for i, v in verdicts.items():
            res[i] = {"he": S[i]["he"], "fr": S[i]["fr"], "lesson": S[i]["lesson"], "naturelle": v.naturelle,
                      "raison": v.raison}
    json.dump(res, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    nb = sum(len(v) for v, _ in done)
    print(f"{nb}/{len(ids)} jugées, {sum(1 for v, _ in done for x in v.values() if x.naturelle)} naturelles, "
          f"{sum(c for _, c in done):.3f} $")
