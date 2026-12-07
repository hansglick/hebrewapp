"""Raison des schémas de concept (data/fiches_fusionnees.json), demande explicite du user, 2026-12-02 : après la
traduction de chaque phrase, entre parenthèses, la raison très courte pour laquelle le(s) mot(s) clé(s) y est
employé ; pour une phrase de contraste, ce qui la distingue. Déclinaisons et conjugaisons exclues. Une fiche déjà
traitée (« raisons_faites ») est sautée.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.video_fiche_schema_raison [--dry] [--seulement id1,id2]
"""

import json
import sys
import time

from openai import APIConnectionError, APITimeoutError, OpenAI
from pydantic import BaseModel

from app.config import OPENAI_API_KEY
from app.revision_agent.config import EVALUATOR
from scripts.build_declension_simplified import PRICE_IN, PRICE_OUT
from scripts.transcribe_lesson import TIMEOUT
from scripts.video_fiche_enrich import parts_of
from scripts.video_fiche_merge import OUT
from scripts.video_fiche_tables import tokens

PROMPT = """Tu es professeur d'hébreu pour des francophones débutants. On te donne une fiche de révision de concept \
et ses schémas : des phrases très courtes, leur mot clé (affiché en rouge) et leur traduction. Pour chaque schéma, \
donne la raison pour laquelle le mot clé est employé dans cette phrase : elle s'affichera entre parenthèses après la \
traduction. 1 à 3 mots (4 au plus), en minuscules, sans parenthèses ni point final. Elle nomme la valeur ou l'emploi \
qui justifie ce mot clé ici, pas sa traduction.

Quand la fiche oppose plusieurs schémas (plusieurs mots clés, ou une phrase de contraste), les raisons doivent faire \
ressortir la différence entre eux, en termes parallèles. Une phrase de contraste (marquée « contraste ») est la \
phrase sans le concept ou une variante : sa raison dit ce qui la distingue (par exemple pourquoi le mot clé n'y est \
pas, ou sa forme).

Exemples :
- Fiche il y a / depuis : « J'habitais en France il y a deux ans. » → révolu ; « Je travaille ici depuis deux \
ans. » (כבר) → continuité de l'action ; « Je travaille ici depuis le mariage. » (מאז) → marqueur événement ; \
« Il habite en Israël depuis l'an 2000. » (מ) → marqueur date.
- Fiche את : contraste « Je lis un livre. » → objet indéfini ; « Je lis le livre. » (את) → objet défini.
- Fiche הכי : contraste « C'est lui le plus grand de la classe. » → masculin ; « C'est elle la plus grande de la \
classe. » → féminin."""


class SchemaRaison(BaseModel):
    raison: str


class Answer(BaseModel):
    schemas: list[SchemaRaison]


def is_concept(fid: str) -> bool:
    return not fid.startswith(("conjugaison:", "declinaison:"))


def message(p: dict) -> str:
    r = p["regle"]
    lines = [f"Fiche : {p['titre']}", f"Règle générale : {r['explication']}"]
    lines += [f"- {x['intitule']} : {x['explication']}" for x in r.get("puces", [])]
    lines.append("\nSchémas :")
    for i, s in enumerate(p["schemas"], 1):
        keys = ", ".join(g["he"] for g in s["segments"] if g.get("cle")) or "aucun"
        lines.append(f"Schéma {i}{' (contraste)' if s.get('contraste') else ''} : "
                     + " ".join(g["he"] for g in s["segments"]) + f" — « {s['traduction']} » ; mot clé : {keys}")
    return "\n".join(lines)


def check(a: Answer, p: dict) -> list[str]:
    if len(a.schemas) != len(p["schemas"]):
        return [f"{len(a.schemas)} raisons au lieu de {len(p['schemas'])}"]
    issues = []
    for i, x in enumerate(a.schemas, 1):
        r = x.raison.strip()
        if not 0 < len(r.split()) <= 4 or r.endswith(".") or "(" in r or ")" in r:
            issues.append(f"schéma {i} : « {r} » doit faire 1 à 4 mots, sans parenthèses ni point final")
    return issues


def main(args: list[str]) -> None:
    dry = "--dry" in args
    only = args[args.index("--seulement") + 1].split(",") if "--seulement" in args else None
    done = json.loads(OUT.read_text(encoding="utf-8"))
    client = None if dry else OpenAI(api_key=OPENAI_API_KEY, timeout=TIMEOUT, max_retries=1)
    usage, est_in, n = [0, 0], 0, 0
    for fid, f in done.items():
        if f.get("raisons_faites") or not is_concept(fid) or (only and fid not in only):
            continue
        report = []
        for p in parts_of(f):
            if not p.get("schemas"):
                continue
            n += 1
            msg = message(p)
            if dry:
                est_in += tokens(PROMPT + msg)
                continue
            note = ""
            for _ in range(2):
                for attempt in range(4):  # coupures réseau : on attend et on réessaie
                    try:
                        response = client.responses.parse(
                            model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
                            input=[{"role": "system", "content": PROMPT}, {"role": "user", "content": msg + note}],
                            text_format=Answer)
                        break
                    except (APIConnectionError, APITimeoutError):
                        if attempt == 3:
                            raise
                        time.sleep(60)
                usage[0] += response.usage.input_tokens
                usage[1] += response.usage.output_tokens
                issues = check(response.output_parsed, p)
                if not issues:
                    break
                note = ("\n\nTa réponse précédente a été refusée : " + " ; ".join(issues)
                        + ". Donne de nouveau la réponse.")
            if not issues:
                for x, s in zip(response.output_parsed.schemas, p["schemas"]):
                    s["raison"] = x.raison.strip()
            report.append({"refus": issues})
        if dry or not report:
            continue
        if not any(x["refus"] for x in report):
            f["raisons_faites"] = True
            OUT.write_text(json.dumps(done, ensure_ascii=False, indent=1), encoding="utf-8")  # fiche par fiche
        print(f"{fid} : refus : {[x['refus'] for x in report if x['refus']] or 'aucun'}"
              f" (cumul {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $)", flush=True)
    if dry:
        est_out = 1500 * n
        print(f"{n} parties ; estimation : {est_in} jetons en entrée, {est_out} en sortie, "
              f"{est_in * PRICE_IN + est_out * PRICE_OUT:.2f} $")
    else:
        print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1:])
