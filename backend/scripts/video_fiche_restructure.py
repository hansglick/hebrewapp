"""Remise en forme des 129 fiches vidéo (data/fiches_fusionnees.json), demande explicite du user, 2026-11-26 :
- la règle n'a plus qu'un paragraphe (le complément de la mise à jour y est fondu) suivi de deux exemples ;
- ses cas vont dans les remarques ou les exceptions, selon leur nature ;
- chaque remarque et chaque exception a un exemple.
Sol choisit les exemples parmi ceux de la fiche, des fiches vidéo d'origine et de l'ancienne fiche de l'application
(numérotés E…, recopiés tels quels) ; s'il n'en trouve aucun qui convienne, il en écrit un (marqué « redige »).
Les exemples de la règle peuvent doubler ceux de la fiche ; ailleurs, un exemple ne sert qu'une fois. Une fiche déjà
traitée (« structure ») est sautée ; la version d'avant est sauvegardée une fois dans
fiches_fusionnees_avant_structure.json.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.video_fiche_restructure [--dry] [--seulement id1,id2]
"""

import json
import re
import shutil
import sys

from openai import OpenAI
from pydantic import BaseModel

from app.config import OPENAI_API_KEY
from app.revision_agent.config import EVALUATOR
from scripts.build_declension_simplified import PRICE_IN, PRICE_OUT
from scripts.transcribe_lesson import TIMEOUT
from scripts.video_fiche_enrich import app_examples, parts_of
from scripts.video_fiche_merge import OUT, load_versions, pool
from scripts.video_fiche_tables import FICHES, tokens

BACKUP = OUT.with_name("fiches_fusionnees_avant_structure.json")
HEBREW = re.compile(r"[א-ת]")

PROMPT = """Tu es professeur d'hébreu pour des francophones débutants. On te donne une fiche de révision : son \
introduction (la règle générale), les cas de la règle (C1, C2…), ses remarques (R1…) et ses exceptions (X1…), puis \
une liste numérotée d'exemples disponibles (E1, E2…), tirés de la fiche et des cours.

Fais trois choses :
1. regle_exemples : exactement deux exemples qui illustrent le mieux la règle générale de l'introduction, \
différents l'un de l'autre et simples. Ils peuvent déjà servir ailleurs dans la fiche.
2. cas : pour chaque cas C…, dis s'il devient une remarque (une précision, un emploi, une application de la règle) \
ou une exception (ce qui s'écarte de la règle générale, un piège). Donne-lui un exemple : s'il en a déjà un, garde \
ce numéro.
3. sans_exemple : pour chaque remarque R… et chaque exception X… marquée « sans exemple », donne un exemple.

Pour chaque exemple, choisis d'abord un numéro E… qui illustre vraiment le point. Seulement si aucun exemple de la \
liste ne convient, réponds 0 et écris-en un : une phrase courte et naturelle, en hébreu sans nikkoud (he), sa \
traduction française (fr) et sa prononciation en lettres latines (prononciation), dans le style des autres \
exemples. Sinon, laisse he, fr et prononciation vides. Hors des deux exemples de la règle, un exemple ne sert \
qu'une fois dans la fiche (ceux déjà pris par une remarque ou une exception sont indiqués)."""


class Pick(BaseModel):
    exemple: int
    he: str
    fr: str
    prononciation: str


class CaseMove(BaseModel):
    cas: int
    rubrique: str
    exemple: Pick


class Fill(BaseModel):
    element: str
    exemple: Pick


class Answer(BaseModel):
    regle_exemples: list[Pick]
    cas: list[CaseMove]
    sans_exemple: list[Fill]


def examples_pool(fid: str, f: dict, versions: list, app: dict) -> list[dict]:
    """Exemples disponibles : ceux de la fiche (toutes parties), des fiches vidéo d'origine, de l'ancienne fiche."""
    out, seen = [], set()

    def add(x, where):
        if x and x.get("he") and x["he"] not in seen:
            seen.add(x["he"])
            out.append({**{k: v for k, v in x.items() if k != "maj"}, "ou": where})

    for p in parts_of(f):
        r = p["regle"]
        for x in p.get("exemples", []) + r.get("exemples", []):
            add(x, "fiche")
        for it in r.get("cas", []) + p.get("remarques", []) + p.get("exceptions", []) + p.get("moules", []) \
                + p.get("postits", []):
            add(it.get("exemple"), "fiche")
    for x in pool(versions)[0]:
        add(x, f"leçon {x.get('lecon', '')}")
    for x in app_examples(app[fid], set()):
        add(x, "ancienne fiche")
    return out


def message(p: dict, examples: list[dict]) -> str:
    num = {x["he"]: i for i, x in enumerate(examples, 1)}
    taken = {(it.get("exemple") or {}).get("he") for it in p.get("remarques", []) + p.get("exceptions", [])}

    def ex(it):
        e = it.get("exemple")
        return f" [exemple : E{num[e['he']]}]" if e and e.get("he") in num else " [sans exemple]"

    r = p["regle"]
    lines = [f"Fiche : {p['titre']}", f"Introduction : {r['explication']}"]
    lines += [f"C{i} {c['libelle']} : {c['explication']}{ex(c)}" for i, c in enumerate(r.get("cas", []), 1)]
    lines += [f"R{i} {x['intitule']} : {x['explication']}{ex(x)}" for i, x in enumerate(p.get("remarques", []), 1)]
    lines += [f"X{i} {x['intitule']} : {x['explication']}{ex(x)}" for i, x in enumerate(p.get("exceptions", []), 1)]
    lines.append("\nExemples disponibles :")
    lines += [f"E{i} ({x['ou']}{', déjà pris' if x['he'] in taken else ''}) : {x['he']} — {x.get('fr', '')}"
              for i, x in enumerate(examples, 1)]
    return "\n".join(lines)


def missing(p: dict) -> list[str]:
    return [f"{k}{i}" for k, key in (("R", "remarques"), ("X", "exceptions"))
            for i, x in enumerate(p.get(key, []), 1) if not x.get("exemple")]


def check(a: Answer, p: dict, examples: list[dict]) -> list[str]:
    issues, n = [], len(examples)
    if len(a.regle_exemples) != 2:
        issues.append(f"{len(a.regle_exemples)} exemples pour la règle au lieu de 2")
    n_cases = len(p["regle"].get("cas", []))
    got = sorted(c.cas for c in a.cas)
    if got != list(range(1, n_cases + 1)):
        issues.append(f"les cas traités {got} ne sont pas exactement C1 à C{n_cases}")
    issues += [f"rubrique « {c.rubrique} » invalide pour C{c.cas} (remarque ou exception)" for c in a.cas
               if c.rubrique not in ("remarque", "exception")]
    need = missing(p)
    if sorted(x.element for x in a.sans_exemple) != sorted(need):
        issues.append(f"sans_exemple doit couvrir exactement {need or 'aucun élément'}")
    picks = [x for x in a.regle_exemples] + [c.exemple for c in a.cas] + [x.exemple for x in a.sans_exemple]
    for k in picks:
        if k.exemple and not 1 <= k.exemple <= n:
            issues.append(f"l'exemple E{k.exemple} n'existe pas")
        if not k.exemple and not (HEBREW.search(k.he) and k.fr.strip() and k.prononciation.strip()):
            issues.append("un exemple écrit doit avoir he (en hébreu), fr et prononciation")
    taken = [(it.get("exemple") or {}).get("he") for it in p.get("remarques", []) + p.get("exceptions", [])
             if it.get("exemple")]
    chosen = [examples[k.exemple - 1]["he"] for k in [c.exemple for c in a.cas] + [x.exemple for x in a.sans_exemple]
              if 1 <= k.exemple <= n]
    all_he = taken + chosen
    issues += [f"l'exemple « {h} » sert plusieurs fois hors de la règle" for h in sorted(set(all_he))
               if all_he.count(h) > 1 and h in chosen]  # un doublon déjà présent n'est pas imputé à Sol
    return issues


def resolve(k: Pick, examples: list[dict]) -> dict:
    if k.exemple:
        x = dict(examples[k.exemple - 1])
        x.pop("ou", None)
        return x
    return {"he": k.he.strip(), "fr": k.fr.strip(), "prononciation": k.prononciation.strip(), "source": "ajouté",
            "redige": True}


def apply(a: Answer, p: dict, examples: list[dict]) -> None:
    r = p["regle"]
    if r.get("explication_ajout"):  # un seul paragraphe
        r["explication"] = r["explication"].rstrip() + " " + r.pop("explication_ajout").strip()
        if not r["explication"].endswith((".", "!", "?", "»")):
            r["explication"] += "."
        r["explication_maj"] = True
    r["exemples"] = [resolve(k, examples) for k in a.regle_exemples]
    moved = {"remarque": [], "exception": []}
    for c in sorted(a.cas, key=lambda c: c.cas):
        old = r["cas"][c.cas - 1]
        item = {"intitule": old["libelle"], "explication": old["explication"], "origines": old.get("origines", []),
                "exemple": old.get("exemple") or resolve(c.exemple, examples),
                **({"maj": old["maj"]} if old.get("maj") else {})}
        moved[c.rubrique].append(item)
    for x in a.sans_exemple:
        key = "remarques" if x.element.startswith("R") else "exceptions"
        p[key][int(x.element[1:]) - 1]["exemple"] = resolve(x.exemple, examples)
    p["remarques"] = moved["remarque"] + p.get("remarques", [])
    p["exceptions"] = moved["exception"] + p.get("exceptions", [])
    r["cas"] = []


def main(args: list[str]) -> None:
    dry = "--dry" in args
    only = args[args.index("--seulement") + 1].split(",") if "--seulement" in args else None
    app = json.loads(FICHES.read_text(encoding="utf-8"))
    if not BACKUP.exists():
        shutil.copyfile(OUT, BACKUP)
    done = json.loads(OUT.read_text(encoding="utf-8"))
    versions = load_versions()
    client = None if dry else OpenAI(api_key=OPENAI_API_KEY, timeout=TIMEOUT, max_retries=1)
    usage, est_in, est_out, n = [0, 0], 0, 0, 0
    for fid, f in done.items():
        if f.get("structure") or (only and fid not in only):
            continue
        examples = examples_pool(fid, f, versions[fid], app)
        report = []
        for p in parts_of(f):
            n += 1
            msg = message(p, examples)
            if dry:
                est_in += tokens(PROMPT + msg)
                est_out += 1200 + 150 * (len(p["regle"].get("cas", [])) + len(missing(p)))
                continue
            note = ""
            for _ in range(2):
                response = client.responses.parse(
                    model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
                    input=[{"role": "system", "content": PROMPT}, {"role": "user", "content": msg + note}],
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
            written = sum(1 for k in a.regle_exemples + [c.exemple for c in a.cas] + [x.exemple for x in a.sans_exemple]
                          if not k.exemple)
            report.append({"cas": len(a.cas), "exemples_ajoutes": len(a.sans_exemple), "rediges": written,
                           "refus": issues})
        if dry:
            continue
        f["structure"] = report
        OUT.write_text(json.dumps(done, ensure_ascii=False, indent=1), encoding="utf-8")  # écrit fiche par fiche
        print(f"{fid} : " + " | ".join(f"{x['cas']} cas déplacés, {x['exemples_ajoutes']} exemples donnés, "
                                       f"{x['rediges']} rédigés ; refus : {x['refus'] or 'aucun'}" for x in report)
              + f" (cumul {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $)", flush=True)
    if dry:
        print(f"{n} fiches ; estimation : {est_in} jetons en entrée, {est_out} en sortie, "
              f"{est_in * PRICE_IN + est_out * PRICE_OUT:.2f} $")
    else:
        print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1:])
