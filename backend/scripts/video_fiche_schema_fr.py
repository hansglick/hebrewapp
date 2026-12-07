"""Équivalents français des segments colorés des schémas (data/fiches_fusionnees.json), demande explicite du user,
2026-12-01 : le mot clé et chaque segment à rôle sont colorés en hébreu, et leur équivalent dans la traduction prend
la même couleur. Sol donne, pour chacun, le passage exact de la traduction qui lui correspond (vide s'il n'y en a
pas). Une fiche déjà traitée (« fr_faits ») est sautée.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.video_fiche_schema_fr [--dry] [--seulement id1,id2]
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

PROMPT = """Tu es professeur d'hébreu pour des francophones débutants. On te donne des phrases hébraïques courtes, \
leur traduction française, et certains de leurs segments numérotés (S1, S2…) : le mot clé et les segments qui ont \
un rôle. Chacun sera affiché dans une couleur, et son équivalent dans la traduction prendra la même couleur.

Pour chaque segment listé, donne fr : le passage de la traduction qui lui correspond, recopié exactement (mêmes \
lettres, même casse, même apostrophe), le plus court possible et sans ponctuation finale. Deux segments ne prennent \
jamais le même passage, et les passages ne se chevauchent pas. Si le segment n'a pas d'équivalent visible dans la \
traduction (par exemple une préposition que le français ne rend pas), laisse fr vide.

Exemple : היא (sujet) | הכי (le superlatif) | גדולה (adjectif lié au superlatif) — « C'est elle la plus grande de la \
classe. » → היא : elle ; הכי : la plus ; גדולה : grande."""


class Fr(BaseModel):
    segment: int
    fr: str


class SchemaFr(BaseModel):
    segments: list[Fr]


class Answer(BaseModel):
    schemas: list[SchemaFr]


def colored(s: dict) -> list[int]:
    return [j for j, g in enumerate(s["segments"], 1) if g.get("cle") or g.get("role")]


def message(p: dict) -> str:
    lines = []
    for i, s in enumerate(p["schemas"], 1):
        lines.append(f"Schéma {i} : « {s['traduction']} »")
        lines.append("  phrase : " + " | ".join(g["he"] for g in s["segments"]))
        lines += [f"  S{j} {s['segments'][j - 1]['he']} ({s['segments'][j - 1].get('role') or 'mot clé'})"
                  for j in colored(s)]
    return "\n".join(lines)


def check(a: Answer, p: dict) -> list[str]:
    if len(a.schemas) != len(p["schemas"]):
        return [f"{len(a.schemas)} schémas au lieu de {len(p['schemas'])}"]
    issues = []
    for i, (x, s) in enumerate(zip(a.schemas, p["schemas"]), 1):
        want, got = colored(s), [y.segment for y in x.segments]
        if sorted(got) != want:
            issues.append(f"schéma {i} : réponds pour exactement S{', S'.join(map(str, want))}")
            continue
        spans, text = [], s["traduction"]
        for y in x.segments:
            f = y.fr.strip()
            if not f:
                continue
            k = text.find(f)
            while k >= 0 and any(k < e and k + len(f) > b for b, e in spans):
                k = text.find(f, k + 1)
            if k < 0:
                issues.append(f"schéma {i} : « {f} » (S{y.segment}) n'est pas un passage libre de la traduction")
            else:
                spans.append((k, k + len(f)))
    return issues


def apply(a: Answer, p: dict) -> None:
    for x, s in zip(a.schemas, p["schemas"]):
        for y in x.segments:
            g = s["segments"][y.segment - 1]
            if y.fr.strip():
                g["fr"] = y.fr.strip()
            else:
                g.pop("fr", None)


def main(args: list[str]) -> None:
    dry = "--dry" in args
    only = args[args.index("--seulement") + 1].split(",") if "--seulement" in args else None
    done = json.loads(OUT.read_text(encoding="utf-8"))
    client = None if dry else OpenAI(api_key=OPENAI_API_KEY, timeout=TIMEOUT, max_retries=1)
    usage, est_in, n = [0, 0], 0, 0
    for fid, f in done.items():
        if f.get("fr_faits") or (only and fid not in only):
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
                apply(response.output_parsed, p)
            report.append({"refus": issues})
        if dry or not report:
            continue
        if not any(x["refus"] for x in report):
            f["fr_faits"] = True
            OUT.write_text(json.dumps(done, ensure_ascii=False, indent=1), encoding="utf-8")  # fiche par fiche
        print(f"{fid} : refus : {[x['refus'] for x in report if x['refus']] or 'aucun'}"
              f" (cumul {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $)", flush=True)
    if dry:
        est_out = 1200 * n
        print(f"{n} parties ; estimation : {est_in} jetons en entrée, {est_out} en sortie, "
              f"{est_in * PRICE_IN + est_out * PRICE_OUT:.2f} $")
    else:
        print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1:])
