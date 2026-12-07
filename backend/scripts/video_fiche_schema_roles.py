"""Révision des rôles des schémas (data/fiches_fusionnees.json), demande explicite du user, 2026-12-01 : seuls le ou
les mots clés et les segments que le mot clé relie ou gouverne ont un rôle ; le reste de la phrase n'en a pas.
Les mots clés comprennent aussi les prépositions exigées par la construction (le מ de la comparaison…) : ils sont
toujours en couleur. Les phrases ne changent pas. Concepts et déclinaisons seulement (les conjugaisons n'ont pas de
rôles). Une fiche déjà revue (« roles_revus ») est sautée.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.video_fiche_schema_roles [--dry] [--seulement id1,id2]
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
from scripts.video_fiche_schema import NIQQUD, family
from scripts.video_fiche_tables import tokens

PROMPT = """Tu es professeur d'hébreu pour des francophones débutants. On te donne une fiche de révision (son titre \
et sa règle) et ses schémas : chacun est une phrase courte découpée en segments numérotés (S1, S2…), qui montre \
d'un coup d'œil comment fonctionne le mot clé de la fiche. Tu revois les mots clés et les rôles, sans toucher à la \
phrase.

Mots clés : le mot clé de la fiche, et aussi toute préposition ou tout mot que la construction exige avec lui (par \
exemple le מ qui introduit le second terme d'une comparaison avec יותר). Ils sont affichés en couleur. \
{decl}Pour chaque mot clé, donne he : le segment recopié avec son nikkoud complet.

Rôles : seuls les mots clés et les segments que le mot clé relie ou gouverne ont un rôle ; tout le reste de la \
phrase n'en a pas (affiché en gris). Un même mot peut donc avoir un rôle dans une fiche et pas dans une autre : le \
sujet a un rôle avec le superlatif (c'est de lui qu'on dit qu'il est le plus grand), pas avec le ל de destination. \
Le rôle du mot clé dit sa fonction ; celui d'un segment lié dit sa relation au mot clé. Deux à cinq mots, une \
fonction générale, jamais la traduction ou le sens particulier du mot.

Exemples :
- superlatif : היא (rôle : sujet) | הכי (clé ; rôle : le superlatif) | גדולה (rôle : adjectif lié au superlatif) | \
בכיתה (sans rôle)
- ל de destination : אני (sans rôle) | הולך (rôle : verbe de déplacement) | לַ (clé ; rôle : préposition de \
destination) | קולנוע (rôle : destination)
- comparaison : דוד (rôle : premier terme) | יותר (clé ; rôle : marqueur de comparaison) | גדול (rôle : qualité \
comparée) | מ (clé ; rôle : préposition du second terme) | אלי (rôle : second terme)
- ל décliné : קשה (rôle : état du sujet) | לִי (clé ; rôle : sujet expérient) | לדבר עברית (rôle : action évaluée)

Réponds, pour chaque schéma dans l'ordre, la liste des segments qui ont un rôle (les autres n'en auront pas)."""

DECL = ("Dans cette fiche de déclinaison, le seul mot clé est la forme déclinée, déjà marquée clé : ne marque aucun "
        "autre segment comme clé. ")


class Role(BaseModel):
    segment: int
    role: str
    cle: bool
    he: str


class SchemaRoles(BaseModel):
    roles: list[Role]


class Answer(BaseModel):
    schemas: list[SchemaRoles]


def message(p: dict) -> str:
    lines = [f"Fiche : {p['titre']}", f"Règle générale : {p['regle']['explication']}"]
    lines += [f"- {x['intitule']} : {x['explication']}" for x in p["regle"].get("puces", [])]
    for i, s in enumerate(p["schemas"], 1):
        lines.append(f"\nSchéma {i} ({s['traduction']}) :")
        lines += [f"S{j} {g['he']}" + (" (clé actuel)" if g.get("cle") else "") for j, g in enumerate(s["segments"], 1)]
    return "\n".join(lines)


def check(a: Answer, p: dict, kind: str) -> list[str]:
    issues = []
    if len(a.schemas) != len(p["schemas"]):
        return [f"{len(a.schemas)} schémas au lieu de {len(p['schemas'])}"]
    for i, (x, s) in enumerate(zip(a.schemas, p["schemas"]), 1):
        tag, n = f"schéma {i} : ", len(s["segments"])
        nums = [r.segment for r in x.roles]
        if any(not 1 <= k <= n for k in nums) or len(set(nums)) != len(nums):
            issues.append(tag + f"numéros de segments invalides ou répétés (S1 à S{n})")
            continue
        keys = [r for r in x.roles if r.cle]
        if not keys:
            issues.append(tag + "aucun mot clé")
        if any(not r.role.strip() for r in x.roles):
            issues.append(tag + "chaque segment listé a un rôle")
        old = [j for j, g in enumerate(s["segments"], 1) if g.get("cle")]
        if kind == "declinaison" and [r.segment for r in keys] != old:
            issues.append(tag + f"le seul mot clé est la forme déclinée S{old[0]}")
        for r in keys:
            g = s["segments"][r.segment - 1]["he"]
            if NIQQUD.sub("", r.he).strip() != NIQQUD.sub("", g).strip():
                issues.append(tag + f"he de S{r.segment} doit recopier le segment {g}")
    return issues


def apply(a: Answer, p: dict) -> None:
    for x, s in zip(a.schemas, p["schemas"]):
        by = {r.segment: r for r in x.roles}
        for j, g in enumerate(s["segments"], 1):
            r = by.get(j)
            g["role"] = r.role.strip() if r else ""
            if r and r.cle:
                if not g.get("cle"):  # nouveau mot clé : on prend sa forme pointée
                    g["he"] = r.he.strip()
                g["cle"] = True
            else:
                g.pop("cle", None)
                g.pop("decoupage", None)
                g["he"] = NIQQUD.sub("", g["he"])  # le nikkoud est réservé aux mots clés


def main(args: list[str]) -> None:
    dry = "--dry" in args
    only = args[args.index("--seulement") + 1].split(",") if "--seulement" in args else None
    done = json.loads(OUT.read_text(encoding="utf-8"))
    client = None if dry else OpenAI(api_key=OPENAI_API_KEY, timeout=TIMEOUT, max_retries=1)
    usage, est_in, n = [0, 0], 0, 0
    for fid, f in done.items():
        kind = family(fid)
        if kind == "conjugaison" or f.get("roles_revus") or (only and fid not in only):
            continue
        system = PROMPT.format(decl=DECL if kind == "declinaison" else "")
        report = []
        for p in parts_of(f):
            if not p.get("schemas"):
                continue
            n += 1
            msg = message(p)
            if dry:
                est_in += tokens(system + msg)
                continue
            note = ""
            for _ in range(2):
                for attempt in range(4):  # coupures réseau : on attend et on réessaie
                    try:
                        response = client.responses.parse(
                            model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
                            input=[{"role": "system", "content": system}, {"role": "user", "content": msg + note}],
                            text_format=Answer)
                        break
                    except (APIConnectionError, APITimeoutError):
                        if attempt == 3:
                            raise
                        time.sleep(60)
                usage[0] += response.usage.input_tokens
                usage[1] += response.usage.output_tokens
                issues = check(response.output_parsed, p, kind)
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
            f["roles_revus"] = True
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
