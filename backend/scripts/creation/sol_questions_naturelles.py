"""Essai 2 (user, 2026-12-06) : 10 phrases par chapitre tirées de creation_phrases_ch0_4.json (phrases naturelles) ;
pour chacune, Sol écrit la question qu'un Israélien poserait vraiment et à laquelle la phrase répond. Priorité au
naturel ; les mots de la phrase peuvent être repris, la grammaire n'est pas une contrainte.
Usage : sol_questions_naturelles.py [--dry] [--tout]. Résultat : questions_ouvertes_essai.json (scratchpad, lu par
page_questions.py) ; avec --tout, toutes les phrases → hebrew-app/backend/data/creation_questions_ch0_4.json."""
import json
import random
import sys
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, r"C:\projets\hebrew-app\backend")
sys.stdout.reconfigure(encoding="utf-8")
from pydantic import BaseModel
from scripts.build_declension_simplified import PRICE_IN, PRICE_OUT

DATA = "C:/projets/hebrew-app/backend/data/"
P = json.load(open(DATA + "creation_phrases_ch0_4.json", encoding="utf-8"))

PROMPT = """Tu es un Israélien natif qui prépare des exercices de jeu de rôle pour des élèves francophones : on pose à l'élève une question en hébreu, il y répond librement. Une phrase du cours sert de modèle de réponse.

Pour chaque phrase ci-dessous, écris la question qu'un Israélien poserait vraiment, dans la vie de tous les jours (entre amis, en famille, au travail, dans un magasin…), et à laquelle cette phrase répond naturellement.

Le naturel passe avant tout :
- une question qu'on entend dans la vraie vie en Israël : courte, directe, en hébreu parlé courant, sans nikkoud, terminée par « ? » ;
- fais preuve d'imagination : imagine la situation où cette phrase serait dite, puis la question qui l'amène ; même une phrase complexe, de récit ou qui suppose un contexte a sa situation ;
- la question s'adresse à l'interlocuteur (tu, vous) ; une personne de la phrase peut y apparaître par son prénom, par un pronom (il, elle, ils…) ou par une désignation simple (ton amie, ta mère…) : choisis ce qui sonne le plus naturel dans la situation ;
- jamais de question générale sur « les gens » ou « quelqu'un », jamais de devinette ni de question de manuel ou d'examen ; à éviter par exemple : « Que font les gens quand quelqu'un est en retard ? », « Que disent les amis à quelqu'un qui veut faire partie du groupe ? », « Que peut-on dire à quelqu'un qui se trouve à l'autre bout de la pièce ? », « Que diras-tu à un ami qui a réussi avec l'aide d'une autre personne ? » ;
- la question peut reprendre des mots de la phrase ;
- question ouverte si possible (pas de oui / non), mais une question naturelle fermée vaut mieux qu'une question ouverte artificielle.

Si vraiment aucune question naturelle ne mène à cette phrase, mets question = « aucune ».
Signale aussi les phrases qui posent problème comme modèle de réponse : phrase coupée ou inachevée, phrase qui commente un document du cours (vidéo, publicité, extrait, texte), signes parasites (émoticône, guillemets ou ponctuation en trop), ou toute autre raison. Écris quand même la meilleure question possible.
Pour chaque phrase : son numéro, la question, sa traduction française, et probleme = une raison très courte en français (vide si la phrase convient)."""


class Q(BaseModel):
    numero: int
    question: str
    traduction: str
    probleme: str


class R(BaseModel):
    questions: list[Q]


def sample():
    random.seed(7)
    return {ch: random.sample(ps, min(10, len(ps))) for ch, ps in P.items()}


def message(ps):
    return "\n".join(f"{n}. {p['he']} = {p['fr']}" for n, p in enumerate(ps, 1))


def run(item):
    ch, ps = item
    from openai import OpenAI
    from app.config import OPENAI_API_KEY
    from app.revision_agent.config import EVALUATOR
    client = OpenAI(api_key=OPENAI_API_KEY, timeout=600)
    r = client.responses.parse(model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
                               input=[{"role": "system", "content": PROMPT}, {"role": "user", "content": message(ps)}],
                               text_format=R)
    return ch, ps, r.output_parsed.questions, r.usage.input_tokens * PRICE_IN + r.usage.output_tokens * PRICE_OUT


LOT = 20


def lots():
    return [(ch, ps[k:k + LOT]) for ch, ps in P.items() for k in range(0, len(ps), LOT)]


if __name__ == "__main__":
    tout = "--tout" in sys.argv
    deja = {}  # avec --tout, les questions déjà générées pour une phrase restent (seules les nouvelles vont à Sol)
    if tout:
        try:
            deja = {p["id"]: p for ps in json.load(open(DATA + "creation_questions_ch0_4.json", encoding="utf-8"))
                    .values() for p in ps}
        except FileNotFoundError:
            pass
        P = {ch: [p for p in ps if p["id"] not in deja] for ch, ps in P.items()}
    smp = dict(enumerate(lots())) if tout else sample()
    if "--dry" in sys.argv:
        first = next(iter(smp.values()))
        print(PROMPT + "\n\n--- premier lot ---\n" + message(first[1] if tout else first)
              + (f"\n\n{sum(len(ps) for _, ps in smp.values())} phrases, {len(smp)} appels" if tout else ""))
        sys.exit()
    items = list(smp.values()) if tout else list(smp.items())
    with ThreadPoolExecutor(8) as ex:
        done = list(ex.map(run, items))
    res = {}
    if tout:
        for ch, ps in json.load(open(DATA + "creation_phrases_ch0_4.json", encoding="utf-8")).items():
            res[ch] = [{**deja[p["id"]], **p} for p in ps if p["id"] in deja]
    for ch, ps, qs, _ in done:
        by = {q.numero: q for q in qs}
        res.setdefault(ch, []).extend({**p, **(by[n].model_dump() if n in by else {})} for n, p in enumerate(ps, 1))
    out = DATA + "creation_questions_ch0_4.json" if tout else "questions_ouvertes_essai.json"
    json.dump(res, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    v = [p for ps in res.values() for p in ps]
    print(f"{sum(1 for p in v if p.get('question'))}/{len(v)} questions, "
          f"{sum(1 for p in v if p.get('probleme'))} signalées, {sum(c for *_, c in done):.3f} $")
