"""Attribution des contraintes aux phrases des exercices de création (user, 2026-12-07) : pour chaque concept d'une
phrase (creation_phrases_ch0_4.json), Sol choisit parmi les contraintes de sa fiche vidéo (livecoach
contraintes_fiches.json) celles que la phrase satisfait réellement. Conjugaison : la contrainte unique du temps, par
code ; déclinaison, interrogatif, nombres : pas de contrainte ; vocabulaire : par code (au moment de l'affichage).
Usage : sol_attribution.py [--dry] [--essai N] [--concept concept:X] (--concept : refait ce concept seulement). Résultat : attribution_contraintes.json (scratchpad) :
{id de phrase: {element: [indices des contraintes retenues]}}."""
import json
import random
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
C = json.load(open("C:/projets/livecoach/data/contraintes_fiches.json", encoding="utf-8"))
F = json.load(open(DATA + "fiches_video_ch0_4.json", encoding="utf-8"))
OUT = "attribution_contraintes.json"
LOT = 15

PROMPT = """Tu es professeur d'hébreu moderne pour des francophones. Exercice de création : l'élève reçoit des contraintes (« Utilise le superlatif », « Exprime l'âge d'un groupe masculin »…) et invente une phrase qui les respecte. Une phrase du cours sert de modèle de réponse : les contraintes données à l'élève doivent donc être des contraintes que cette phrase respecte.

Pour chaque phrase ci-dessous, on te donne les concepts de grammaire qu'elle emploie (titre de la fiche et mots de la phrase concernés) et, pour chaque concept, la liste numérotée des contraintes de sa fiche.

Pour chaque concept, donne les numéros des contraintes que la phrase respecte réellement, à l'endroit indiqué :
- une contrainte est retenue si la phrase en est un bon exemple : le savoir-faire visé y est employé, avec le sens visé (« encore » au sens d'un ajout n'est pas « encore » au sens d'une action toujours en cours) et la forme visée (genre, nombre, construction) quand la contrainte la précise ;
- si une contrainte a une variante hébraïque (« Utilise le mot X »), la phrase doit aussi employer ce mot X ou l'une de ses formes ; sinon, la contrainte n'est pas retenue ;
- plusieurs contraintes peuvent être retenues ; aucune si aucune ne convient (concept mal relevé, emploi trop éloigné de la fiche).

Réponds pour chaque phrase par son numéro et, pour chaque concept, sa clé et la liste des numéros retenus."""


class Choix(BaseModel):
    cle: str
    retenues: list[int]


class Phrase(BaseModel):
    numero: int
    concepts: list[Choix]


class R(BaseModel):
    phrases: list[Phrase]


def mots(s, o):
    out = []
    for refs in o["roles"].values():
        for r in refs if isinstance(refs, list) else [refs]:
            t = r if isinstance(r, int) else r[0]
            if 0 <= t < len(s["tokens"]):
                out.append(s["tokens"][t])
    return " ".join(dict.fromkeys(out))


def concepts(sid):
    s, out = S[sid], {}
    for o in s["occurrences"]:
        k = o["element"]
        if not k.startswith("concept:") or not C.get(E[k]["fiche"], {}).get("contraintes"):
            continue
        out.setdefault(k, []).append(mots(s, o))
    return out


def message(sids):
    lines = []
    for n, sid in enumerate(sids, 1):
        s = S[sid]
        lines.append(f"{n}. {s['he']} = {s['fr']}")
        for k, ws in concepts(sid).items():
            f = E[k]["fiche"]
            lines.append(f"   concept {k} : {F[f]['titre']} — mots : {' / '.join(ws)}")
            for i, c in enumerate(C[f]["contraintes"], 1):
                lines.append(f"      {i}. {c['consigne']}" + (f" (variante : {c['variante']})" if c["variante"] else ""))
    return "\n".join(lines)


def run(sids):
    from openai import OpenAI
    from app.config import OPENAI_API_KEY
    from app.revision_agent.config import EVALUATOR
    client = OpenAI(api_key=OPENAI_API_KEY, timeout=600)
    r = client.responses.parse(model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
                               input=[{"role": "system", "content": PROMPT}, {"role": "user", "content": message(sids)}],
                               text_format=R)
    out = {}
    for ph in r.output_parsed.phrases:
        if not 1 <= ph.numero <= len(sids):
            continue
        sid = sids[ph.numero - 1]
        valid = concepts(sid)
        for c in ph.concepts:
            if c.cle in valid:
                n = len(C[E[c.cle]["fiche"]]["contraintes"])
                out.setdefault(sid, {})[c.cle] = sorted({i - 1 for i in c.retenues if 1 <= i <= n})
    return out, r.usage.input_tokens * PRICE_IN + r.usage.output_tokens * PRICE_OUT


if __name__ == "__main__":
    sids = [p["id"] for ps in P.values() for p in ps if concepts(p["id"])]
    seul = sys.argv[sys.argv.index("--concept") + 1] if "--concept" in sys.argv else ""
    nouvelles = "--nouvelles" in sys.argv  # seulement les phrases absentes du résultat, fusionnées (user, 2026-12-07)
    if nouvelles:
        deja = json.load(open(OUT, encoding="utf-8"))
        sids = [sid for sid in sids if sid not in deja]
    if seul:  # seulement les phrases de ce concept ; les autres concepts de ces phrases gardent leur attribution
        sids = [sid for sid in sids if seul in concepts(sid)]
    if "--essai" in sys.argv:
        random.seed(5)
        sids = random.sample(sids, int(sys.argv[sys.argv.index("--essai") + 1]))
    lots = [sids[k:k + LOT] for k in range(0, len(sids), LOT)]
    if "--dry" in sys.argv:
        print(PROMPT + "\n\n--- premier lot ---\n" + message(lots[0]))
        n = sum(len(PROMPT) + len(message(x)) for x in lots) / 2.5
        print(f"\n{len(sids)} phrases, {len(lots)} appels, ~{n:.0f} jetons en entrée")
        sys.exit()
    with ThreadPoolExecutor(8) as ex:
        done = list(ex.map(run, lots))
    res = json.load(open(OUT, encoding="utf-8")) if seul or nouvelles else {}
    for out, _ in done:
        for sid, d in out.items():
            if seul:
                if seul in d:
                    res.setdefault(sid, {})[seul] = d[seul]
            else:
                res[sid] = d
    json.dump(res, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"{len(sids)} phrases traitées, {sum(c for _, c in done):.3f} $")
