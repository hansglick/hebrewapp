"""Règle courte des fiches de conjugaison et de déclinaison (data/fiches_fusionnees.json), demande explicite du user,
2026-11-26 : pas de puces, la table de référence tient lieu de règle détaillée. La règle n'est qu'un paragraphe d'au
plus trois phrases, sans exemples (la table en sert) ; tout autre commentaire part dans les remarques ou les
exceptions, avec son exemple. On repart de la version d'avant les puces (fiches_fusionnees_avant_puces.json), ce qui retire les puces
que Sol avait mises sur certaines de ces fiches et rend les remarques et exceptions qu'elles avaient absorbées.
Les exemples sont choisis parmi ceux de la fiche, des fiches vidéo d'origine et de l'ancienne fiche (numéros E…),
sinon écrits par Sol (« redige »). Une fiche déjà traitée (« regle_courte ») est sautée.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.video_fiche_rule_short [--dry] [--seulement id1,id2]
"""

import copy
import json
import re
import sys

from openai import OpenAI
from pydantic import BaseModel

from app.config import OPENAI_API_KEY
from app.revision_agent.config import EVALUATOR
from scripts.build_declension_simplified import PRICE_IN, PRICE_OUT
from scripts.transcribe_lesson import TIMEOUT
from scripts.video_fiche_enrich import parts_of
from scripts.video_fiche_merge import OUT, load_versions
from scripts.video_fiche_restructure import HEBREW, Pick, examples_pool, resolve
from scripts.video_fiche_rule_bullets import BACKUP as BEFORE_BULLETS
from scripts.video_fiche_tables import FICHES, tokens

FAMILIES = ("conjugaison:", "declinaison:")

PROMPT = """Tu es professeur d'hébreu pour des francophones débutants. On te donne une fiche de révision de \
{kind} : le paragraphe de la règle générale, ses tables de référence, ses remarques (R1…) et ses exceptions (X1…), \
puis une liste numérotée d'exemples disponibles (E1, E2…).

La table de référence tient lieu de règle détaillée. Réécris la règle générale en un seul paragraphe d'au plus trois \
phrases, en français simple, en tutoyant l'élève, tout mot hébreu en écriture hébraïque. {focus} Ne détaille pas ce \
que la table montre déjà.

Tout ce que l'ancien paragraphe disait d'autre et qui n'est ni dans ton paragraphe ni déjà dans une remarque ou une \
exception devient un nouvel élément : une remarque (une précision, un emploi, un repère) ou une exception (ce qui \
s'écarte de la règle, un piège). Chaque nouvel élément a un intitulé court, une explication d'une ou deux phrases et \
un exemple. Ne perds aucune information, n'en invente aucune, et ne crée pas d'élément qui redit une remarque ou une \
exception existante. S'il n'y a rien à déplacer, laisse la liste vide.

Pour chaque exemple, choisis d'abord un numéro E… qui illustre vraiment l'élément et qui n'est pas « déjà pris ». \
Seulement si aucun ne convient, réponds 0 et écris-en un (he en hébreu sans nikkoud, fr, prononciation en lettres \
latines) ; sinon laisse ces champs vides. Chaque nouvel élément a un exemple différent."""

FOCUS = {"conjugaison:": "Dis à quoi sert ce temps ou cette forme et comment elle se construit dans les grandes "
                         "lignes.",
         "declinaison:": "Dis quand employer cette forme déclinée (avec quels verbes ou dans quels cas, et plutôt que "
                         "quelle autre) et comment se forment ses terminaisons dans les grandes lignes."}
KIND = {"conjugaison:": "conjugaison", "declinaison:": "déclinaison (préposition ou pronom objet)"}


class NewItem(BaseModel):
    rubrique: str
    intitule: str
    explication: str
    exemple: Pick


class Answer(BaseModel):
    paragraphe: str
    nouveaux: list[NewItem]


def sentences(text: str) -> int:
    return len(re.findall(r"[.!?](\s|$)", text.strip()))  # « moi, toi… » ne termine pas une phrase


def taken(p: dict) -> set[str]:
    return {x["exemple"]["he"] for x in p.get("remarques", []) + p.get("exceptions", []) if x.get("exemple")}


def message(p: dict, examples: list[dict]) -> str:
    r, used = p["regle"], taken(p)
    lines = [f"Fiche : {p['titre']}", f"Règle générale : {r['explication']}"]
    lines += [f"Table : {t['titre']}" for t in r.get("tables", [])]
    lines += [f"Moule particulier (rubrique à part) : {m['nom']}" for m in p.get("moules", [])]
    lines += [f"R{i} {x['intitule']} : {x['explication']}" for i, x in enumerate(p.get("remarques", []), 1)]
    lines += [f"X{i} {x['intitule']} : {x['explication']}" for i, x in enumerate(p.get("exceptions", []), 1)]
    lines.append("\nExemples disponibles :")
    lines += [f"E{i} ({x['ou']}{', déjà pris' if x['he'] in used else ''}) : {x['he']} — {x.get('fr', '')}"
              for i, x in enumerate(examples, 1)]
    return "\n".join(lines)


def check(a: Answer, p: dict, examples: list[dict]) -> list[str]:
    issues, n = [], len(examples)
    if not a.paragraphe.strip() or "\n" in a.paragraphe.strip():
        issues.append("la règle doit être un seul paragraphe")
    if sentences(a.paragraphe) > 3:
        issues.append(f"la règle a {sentences(a.paragraphe)} phrases : trois au plus")
    used, picked = taken(p), []
    for x in a.nouveaux:
        if x.rubrique not in ("remarque", "exception"):
            issues.append(f"rubrique « {x.rubrique} » invalide (remarque ou exception)")
        if not x.intitule.strip() or not x.explication.strip():
            issues.append("chaque nouvel élément a un intitulé et une explication")
        k = x.exemple
        if k.exemple and not 1 <= k.exemple <= n:
            issues.append(f"l'exemple E{k.exemple} n'existe pas")
        elif k.exemple:
            he = examples[k.exemple - 1]["he"]
            if he in used or he in picked:
                issues.append(f"l'exemple E{k.exemple} est déjà pris")
            picked.append(he)
        elif not (HEBREW.search(k.he) and k.fr.strip() and k.prononciation.strip()):
            issues.append("un exemple écrit doit avoir he (en hébreu), fr et prononciation")
    return issues


def apply(a: Answer, p: dict, examples: list[dict]) -> None:
    r = p["regle"]
    r["explication"] = a.paragraphe.strip()
    r.pop("explication_maj", None)
    r.pop("exemples", None)  # la table sert de premiers exemples (demande du user)
    for key in ("remarque", "exception"):
        new = [{"intitule": x.intitule.strip(), "explication": x.explication.strip(), "origines": [],
                "exemple": resolve(x.exemple, examples), "regle_deplacee": True} for x in a.nouveaux
               if x.rubrique == key]
        p[key + "s"] = new + p.get(key + "s", [])


def main(args: list[str]) -> None:
    dry = "--dry" in args
    only = args[args.index("--seulement") + 1].split(",") if "--seulement" in args else None
    app = json.loads(FICHES.read_text(encoding="utf-8"))
    before = json.loads(BEFORE_BULLETS.read_text(encoding="utf-8"))
    done = json.loads(OUT.read_text(encoding="utf-8"))
    versions = load_versions()
    client = None if dry else OpenAI(api_key=OPENAI_API_KEY, timeout=TIMEOUT, max_retries=1)
    usage, est_in, n = [0, 0], 0, 0
    for fid in list(done):
        if not fid.startswith(FAMILIES) or done[fid].get("regle_courte") or (only and fid not in only):
            continue
        family = next(x for x in FAMILIES if fid.startswith(x))
        f = copy.deepcopy(before[fid])  # version d'avant les puces
        f.pop("puces_faites", None)
        examples = examples_pool(fid, f, versions[fid], app)
        system = PROMPT.format(kind=KIND[family], focus=FOCUS[family])
        report = []
        for p in parts_of(f):
            n += 1
            msg = message(p, examples)
            if dry:
                est_in += tokens(system + msg)
                continue
            note = ""
            for _ in range(2):
                response = client.responses.parse(
                    model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
                    input=[{"role": "system", "content": system}, {"role": "user", "content": msg + note}],
                    text_format=Answer)
                usage[0] += response.usage.input_tokens
                usage[1] += response.usage.output_tokens
                issues = check(response.output_parsed, p, examples)
                if not issues:
                    break
                note = ("\n\nTa réponse précédente a été refusée : " + " ; ".join(issues)
                        + ". Donne de nouveau la réponse.")
            a = response.output_parsed
            if not issues:
                apply(a, p, examples)
            report.append({"deplaces": len(a.nouveaux) if not issues else 0, "phrases": sentences(a.paragraphe),
                           "rediges": sum(1 for x in a.nouveaux if not x.exemple.exemple) if not issues else 0,
                           "refus": issues})
        if dry:
            continue
        if not any(x["refus"] for x in report):
            f["regle_courte"] = report
            done[fid] = f
            OUT.write_text(json.dumps(done, ensure_ascii=False, indent=1), encoding="utf-8")  # fiche par fiche
        print(f"{fid} : " + " | ".join(f"{x['phrases']} phrases, {x['deplaces']} éléments déplacés, {x['rediges']} "
                                       f"rédigés ; refus : {x['refus'] or 'aucun'}" for x in report)
              + f" (cumul {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $)", flush=True)
    if dry:
        est_out = 900 * n
        print(f"{n} fiches ; estimation : {est_in} jetons en entrée, {est_out} en sortie, "
              f"{est_in * PRICE_IN + est_out * PRICE_OUT:.2f} $")
    else:
        print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1:])
