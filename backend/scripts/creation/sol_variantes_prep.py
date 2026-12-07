"""Préposition dans les variantes hébraïques des contraintes concept (user, 2026-12-07) : « Utilise le mot חסר »
devient « Utilise le mot חסר + ל־ » quand le mot (verbe, adjectif…) se construit avec une préposition au sens de la
contrainte. Sol reçoit la fiche, la consigne, la variante et jusqu'à 3 phrases du cours où la contrainte est retenue.
Usage : sol_variantes_prep.py [--dry]. Résultat : variantes_prep.json (scratchpad) {fiche: {indice: nouvelle variante}},
seulement les variantes modifiées ; contraintes_fiches.json n'est pas modifié (validation du user d'abord)."""
import json
import sys
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, r"C:\projets\hebrew-app\backend")
sys.stdout.reconfigure(encoding="utf-8")
from pydantic import BaseModel
from scripts.build_declension_simplified import PRICE_IN, PRICE_OUT

DATA = "C:/projets/hebrew-app/backend/data/"
E = json.load(open(DATA + "elements_ch0_4.json", encoding="utf-8"))
S = json.load(open(DATA + "sentence_data_ch0_4.json", encoding="utf-8"))
F = json.load(open(DATA + "fiches_video_ch0_4.json", encoding="utf-8"))
C = json.load(open("C:/projets/livecoach/data/contraintes_fiches.json", encoding="utf-8"))
A = json.load(open("attribution_contraintes.json", encoding="utf-8"))
OUT = "variantes_prep.json"
LOT = 25

PROMPT = """Tu es professeur d'hébreu moderne pour des francophones. Des contraintes d'exercice ont une variante qui impose un mot hébreu (« Utilise le mot חסר »). Quand ce mot (verbe, adjectif, nom ou expression) se construit avec une préposition au sens visé par la contrainte, on veut l'indiquer à l'élève, sous la forme « mot + préposition », la préposition suivie d'un maqaf (־) quand elle s'attache au mot suivant : « Utilise le mot חסר + ל־ », « Utilise le mot מתאים + ל־ », « Utilise le mot גאה + ב־ », « Utilise le mot מפחד + מ־ », « Utilise le mot שמח + על ».

Pour chaque variante numérotée, on te donne la fiche, la consigne, la variante et des phrases du cours où la contrainte est employée. Règles :
- n'ajoute une préposition que si le mot la régit vraiment dans cet emploi (comme dans les phrases données) ; un mot sans préposition régie reste tel quel (adverbes, conjonctions, mots interrogatifs, prépositions elles-mêmes, etc.) ;
- garde le reste de la variante mot pour mot ; n'ajoute qu'une préposition par mot ;
- si la variante propose plusieurs mots, traite chacun.
Pour chaque numéro, renvoie la variante (modifiée ou identique) et modifiee = vrai si tu as ajouté une préposition."""


class V(BaseModel):
    numero: int
    variante: str
    modifiee: bool


class R(BaseModel):
    variantes: list[V]


def exemples():
    out = {}
    for sid, d in A.items():
        for k, idx in d.items():
            for i in idx:
                out.setdefault((E[k]["fiche"], i), []).append(sid)
    return out


def items():
    ex, out = exemples(), []
    for f, d in C.items():
        for i, c in enumerate(d.get("contraintes", [])):
            if c.get("variante"):
                sids = ex.get((f, i), [])[:3]
                out.append((f, i, c["consigne"], c["variante"], [f"{S[s]['he']} = {S[s]['fr']}" for s in sids]))
    return out


def message(lot):
    return "\n".join(f"{n}. fiche {f} : {F.get(f, {}).get('titre', '')}\n   consigne : {c}\n   variante : {v}"
                     + "".join(f"\n   phrase : {p}" for p in ps) for n, (f, i, c, v, ps) in enumerate(lot, 1))


def run(lot):
    from openai import OpenAI
    from app.config import OPENAI_API_KEY
    from app.revision_agent.config import EVALUATOR
    client = OpenAI(api_key=OPENAI_API_KEY, timeout=600)
    r = client.responses.parse(model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
                               input=[{"role": "system", "content": PROMPT}, {"role": "user", "content": message(lot)}],
                               text_format=R)
    by = {v.numero: v for v in r.output_parsed.variantes}
    out = [(f, i, v, by[n].variante.strip()) for n, (f, i, c, v, ps) in enumerate(lot, 1)
           if n in by and by[n].modifiee and by[n].variante.strip() != v]
    return out, r.usage.input_tokens * PRICE_IN + r.usage.output_tokens * PRICE_OUT


if __name__ == "__main__":
    its = items()
    lots = [its[k:k + LOT] for k in range(0, len(its), LOT)]
    if "--dry" in sys.argv:
        print(PROMPT + "\n\n--- premier lot (extrait) ---\n" + message(lots[0][:6]))
        print(f"\n{len(its)} variantes, {len(lots)} appels")
        sys.exit()
    with ThreadPoolExecutor(8) as ex:
        done = list(ex.map(run, lots))
    res = {}
    for out, _ in done:
        for f, i, old, new in out:
            res.setdefault(f, {})[str(i)] = {"avant": old, "apres": new}
    json.dump(res, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"{sum(len(v) for v in res.values())} variantes modifiées sur {len(its)}, {sum(c for _, c in done):.3f} $")
