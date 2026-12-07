"""Verbe français à l'infinitif avec ses compléments généraux, pour la contrainte de conjugaison des exercices de
création (user, 2026-12-07) : « Utilise le temps passé avec le verbe « s'adresser à quelqu'un » ». Un appel par lot de
couples phrase + verbe conjugué (sens de la phrase) ; la traduction du vocabulaire verbe + préposition de la phrase,
quand il y en a une, est donnée en aide. Usage : sol_verbes_fr.py [--dry]. Résultat : verbes_fr.json (scratchpad) :
{id de phrase: {infinitif: forme française}}."""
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
P = json.load(open(DATA + "creation_phrases_ch0_4.json", encoding="utf-8"))
OUT = "verbes_fr.json"
LOT = 40

PROMPT = """Tu es professeur d'hébreu moderne pour des francophones. Pour chaque verbe hébreu conjugué, donné avec sa phrase, écris en français son infinitif avec ses compléments sous une forme générale, au sens employé dans la phrase :
- « quelqu'un » pour une personne, « quelque chose » pour une chose, « quelque part » pour un lieu ; par exemple : « s'adresser à quelqu'un », « parler de quelque chose avec quelqu'un », « aller quelque part », « attendre quelqu'un », « manger quelque chose » ;
- ne garde que les compléments que la construction du verbe appelle et qui sont présents dans la phrase ; un verbe sans complément reste seul (« dormir ») ; pas de compléments facultatifs de temps, de manière ou de cause ;
- un complément qui est une proposition ou un infinitif devient « faire quelque chose » ou « que… » (« décider de faire quelque chose », « dire que… ») ;
- quand une traduction du vocabulaire du cours est donnée (verbe + préposition), reste cohérent avec elle.
Pour chaque numéro, donne la forme française."""


class V(BaseModel):
    numero: int
    francais: str


class R(BaseModel):
    verbes: list[V]


def pairs():
    out = []
    for ps in P.values():
        for p in ps:
            s = S[p["id"]]
            vocab = {E[o["element"]]["he"].split()[0]: f"{E[o['element']]['he']} = {E[o['element']]['fr']}"
                     for o in s["occurrences"] if o["element"].startswith("verbe:")}
            seen = set()
            for o in s["occurrences"]:
                inf = o.get("infinitif")
                if o["element"].startswith("conjugaison:") and inf and inf not in seen:
                    seen.add(inf)
                    out.append((p["id"], inf, o.get("forme", ""), o.get("traduction", ""), vocab.get(inf, "")))
    return out


def message(lot):
    return "\n".join(f"{n}. {S[sid]['he']} ({S[sid]['fr']})\n   verbe : {forme} ; infinitif : {inf} ({tr})"
                     + (f" ; vocabulaire du cours : {voc}" if voc else "")
                     for n, (sid, inf, forme, tr, voc) in enumerate(lot, 1))


def run(lot):
    from openai import OpenAI
    from app.config import OPENAI_API_KEY
    from app.revision_agent.config import EVALUATOR
    client = OpenAI(api_key=OPENAI_API_KEY, timeout=600)
    r = client.responses.parse(model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
                               input=[{"role": "system", "content": PROMPT}, {"role": "user", "content": message(lot)}],
                               text_format=R)
    by = {v.numero: v.francais.strip() for v in r.output_parsed.verbes}
    return [(sid, inf, by.get(n, "")) for n, (sid, inf, *_) in enumerate(lot, 1)], \
        r.usage.input_tokens * PRICE_IN + r.usage.output_tokens * PRICE_OUT


if __name__ == "__main__":
    items = pairs()
    nouvelles = "--nouvelles" in sys.argv  # seulement les phrases absentes du résultat, fusionnées (user, 2026-12-07)
    if nouvelles:
        deja = json.load(open(OUT, encoding="utf-8"))
        items = [x for x in items if x[0] not in deja]
    lots = [items[k:k + LOT] for k in range(0, len(items), LOT)]
    if "--dry" in sys.argv:
        print(PROMPT + "\n\n--- premier lot ---\n" + message(lots[0]) + f"\n\n{len(items)} verbes, {len(lots)} appels")
        sys.exit()
    with ThreadPoolExecutor(8) as ex:
        done = list(ex.map(run, lots))
    res = json.load(open(OUT, encoding="utf-8")) if nouvelles else {}
    for out, _ in done:
        for sid, inf, fr in out:
            if fr:
                res.setdefault(sid, {})[inf] = fr
    json.dump(res, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"{sum(len(v) for v in res.values())}/{len(items)} verbes, {sum(c for _, c in done):.3f} $")
