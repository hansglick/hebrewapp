"""Enrichit les 129 fiches vidéo (data/fiches_fusionnees.json) avec ce que les fiches de l'application
(fiches_ch0_4.json, celles de l'explorateur des phrases) contiennent de pertinent et qui y manque encore (demande
explicite du user, 2026-11-26).

Sol ne réécrit pas la fiche : il propose seulement des ajouts (un complément d'introduction, des cas, remarques,
exceptions, post-it, des moules particuliers, des verbes irréguliers, des tables, des exemples), avec les mêmes règles
que la fusion (conjugaison : les formes ; déclinaison : quand l'employer et ses formes ; le reste en post-it). Les
exemples existants ne bougent pas ; on n'en ajoute que si la rubrique Exemples en a moins de 4. Moules, verbes
irréguliers, tables et exemples sont choisis par leur numéro et recopiés de l'application ; les formes des moules
ajoutés sont découpées par Sol et vérifiées par le code. Chaque ajout porte « maj » = "app" pour que l'app de lecture
le signale. La version d'avant est sauvegardée une fois dans fiches_fusionnees_avant_maj_app.json ; une fiche déjà
enrichie (« maj_app ») est sautée.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.video_fiche_enrich [--dry] [--seulement id1,id2]
"""

import json
import shutil
import sys

from openai import OpenAI
from pydantic import BaseModel

from app.config import OPENAI_API_KEY
from app.revision_agent.config import EVALUATOR
from scripts.build_declension_simplified import PRICE_IN, PRICE_OUT
from scripts.transcribe_lesson import TIMEOUT
from scripts.video_fiche_merge import MAX_EXAMPLES, OUT, SCOPE, family, mould_mode, split
from scripts.video_fiche_tables import FICHES, HEBREW_WORD, PLACES, conj_rows, moulds, nfc, reference, tokens

BACKUP = OUT.with_name("fiches_fusionnees_avant_maj_app.json")
TAG = {"maj": "app"}

PROMPT = """Tu es professeur d'hébreu pour des francophones débutants. On te donne la fiche de révision actuelle \
d'un point de grammaire, rédigée d'après les leçons vidéo, puis l'ancienne fiche de ce même point, celle de \
l'application. Ton travail : repérer ce que l'ancienne fiche apporte de pertinent et qui manque encore dans la fiche \
actuelle, et le proposer comme ajouts. Ne réécris rien de la fiche actuelle.

{scope}
Ce qui est hors du point, mais utile, va dans les post-it. N'ajoute pas de conseils d'apprentissage évidents.

Règles :
- N'ajoute une information que si elle est vraiment nouvelle : si la fiche actuelle la dit déjà, même autrement, ou \
si elle est redondante ou sans intérêt pour réviser, laisse-la de côté. Ne rien ajouter est une bonne réponse.
- introduction : une ou deux phrases à ajouter à l'introduction seulement si une idée générale importante y manque ; \
sinon une chaîne vide. Ne cite pas plus de deux terminaisons ou préfixes.
- cas, remarques, exceptions, post-it : un élément par idée nouvelle, rédigé en français simple, en tutoyant \
l'élève, tout mot hébreu en écriture hébraïque. Pour chacun, au plus 1 exemple (numéro A…) s'il l'illustre vraiment, \
sinon 0.
{moulds}
- tables : les numéros T… des tables de l'ancienne fiche à ajouter sous l'introduction, seulement si elles montrent \
des formes que la fiche actuelle n'affiche pas.
- exemples : la rubrique Exemples en a déjà {n_examples} ; tu peux en ajouter au plus {free} (numéros A…), \
seulement s'ils sont nouveaux et apportent de la variété.
- Un exemple ne sert qu'une fois. N'invente rien : tout ajout doit venir de l'ancienne fiche.{series}"""

MOULDS_RULE = """- moules : les numéros M… des moules de l'ancienne fiche qui ne sont pas encore dans la fiche \
actuelle et qui méritent une carte « moule particulier » : pour chacun, une introduction d'une ou deux phrases (quels \
verbes sont concernés, comment les reconnaître) et une explication de ce qui change par rapport au moule de \
référence, sans énumérer les formes (sa table les montre).
- irreguliers : les numéros I… des verbes irréguliers de l'ancienne fiche à ajouter aux exceptions (leur table sera \
affichée), avec une explication courte ; seulement s'ils relèvent de ce point et ne sont pas déjà traités."""

SERIES_RULE = """
- La fiche actuelle est une série de {n} fiches (P1, P2…). Pour chaque ajout, indique la fiche (partie) où il va ; \
la limite de 4 exemples vaut pour chaque fiche de la série. Hors série, réponds 0 pour partie."""


class AddItem(BaseModel):
    titre: str
    explication: str
    exemple: int
    partie: int


class AddMould(BaseModel):
    moule: int
    introduction: str
    explication: str
    exemple: int


class AddIrregular(BaseModel):
    verbe: int
    explication: str


class AddExample(BaseModel):
    exemple: int
    partie: int


class Additions(BaseModel):
    introduction: str
    cas: list[AddItem]
    remarques: list[AddItem]
    exceptions: list[AddItem]
    postits: list[AddItem]
    moules: list[AddMould]
    irreguliers: list[AddIrregular]
    tables: list[int]
    exemples: list[AddExample]


def parts_of(f: dict) -> list[dict]:
    return f["parties"] if f.get("decoupee") else [f]


def app_examples(a: dict, known: set[str]) -> list[dict]:
    """Exemples de la fiche de l'application qui ne sont pas déjà dans la fiche vidéo, numérotés A1…"""
    out, course = [], a.get("course") or {}
    for ex in course.get("exemples", []) + [x for p in course.get("points", []) for x in p.get("examples", [])]:
        if ex.get("he") and ex["he"] not in known and ex["he"] not in {x["he"] for x in out}:
            out.append({"he": ex["he"], "fr": ex.get("fr", ""), "source": "ajouté"})
    return out


def app_tables(a: dict) -> list[dict]:
    """Tables du cours de l'application, au format des tables de référence (sans découpage)."""
    out = []
    for t in (a.get("course") or {}).get("tables", []):
        cols = t["columns"][1:]
        if cols == ["forme", "nikkoud", "prononciation"]:
            people = [{"personne": r[0], "forme": nfc(r[2]), "prononciation": r[3], "decoupage": None,
                       "ligne": PLACES.get(r[0], (r[0], None))[0], "colonne": PLACES.get(r[0], (r[0], None))[1]}
                      for r in t["rows"]]
            out.append({"titre": t["title"], "colonnes": ["masculin", "féminin"], "personnes": people})
        else:
            people = [{"personne": r[0], "forme": nfc(c), "prononciation": "", "decoupage": None, "ligne": r[0],
                       "colonne": i} for r in t["rows"] for i, c in enumerate(r[1:]) if c]
            out.append({"titre": t["title"], "colonnes": cols, "personnes": people})
    return out


def known_examples(f: dict) -> set[str]:
    out = set()
    for p in parts_of(f):
        r = p["regle"]
        for x in (p.get("exemples", []) + [y.get("exemple") for y in r.get("cas", []) + p.get("moules", [])
                  + p.get("remarques", []) + p.get("exceptions", []) + p.get("postits", [])]):
            if x:
                out.add(x["he"])
    return out


def present_moulds(f: dict, fid: str, app: dict) -> set[int]:
    names = {f["regle"].get("moule_reference")} | {m["nom"] for m in f.get("moules", [])}
    return {i for i, m in enumerate(moulds(fid, app), 1) if m["nom"] in names}


def describe(f: dict) -> str:
    """La fiche actuelle, en texte compact."""
    lines = []
    for n, p in enumerate(parts_of(f), 1):
        r = p["regle"]
        head = f"--- P{n} : {p['titre']}" if f.get("decoupee") else f"--- {p['titre']}"
        lines += [head, f"Introduction : {r['explication']}"]
        lines += [f"Table : {t['titre']} : " + ", ".join(f"{x['personne']} {x['forme']}" for x in t["personnes"])
                  for t in r.get("tables", [])]
        lines += [f"Moule : {m['nom']} — {m['introduction']} {m['explication']}" for m in p.get("moules", [])]
        for key, label in (("cas", "Cas"), ("remarques", "Remarque"), ("exceptions", "Exception"),
                           ("postits", "Post-it")):
            items = r["cas"] if key == "cas" else p.get(key, [])
            lines += [f"{label} : {x.get('libelle') or x.get('intitule')} — {x['explication']}" for x in items]
        if p.get("construction"):
            lines += [f"Construction : {x['intitule']} — {x['explication']}" for x in p["construction"]["points"]]
        lines += [f"Exemple : {x['he']} — {x['fr']}" for x in p.get("exemples", [])]
    return "\n".join(lines)


def old_fiche(a: dict) -> str:
    """L'ancienne fiche de l'application, sans les tables de formes ni les annotations des exemples."""
    def strip(x):
        if isinstance(x, dict):
            return {k: strip(v) for k, v in x.items() if k not in (
                "id", "famille", "lecons", "statut", "harmonisation", "tokens", "roles", "conjugaison", "tables",
                "examples", "exemples", "verbes", "ajout", "gras", "elements")}
        if isinstance(x, list):
            return [strip(v) for v in x]
        return x
    return json.dumps(strip(a), ensure_ascii=False)


def message(fid: str, f: dict, app: dict, examples: list[dict], tables: list[dict]) -> str:
    a = app[fid]
    parts = [f"Élément : {fid}", "=== Fiche actuelle", describe(f), "=== Ancienne fiche (application)", old_fiche(a)]
    if mould_mode(fid, app):
        present = present_moulds(f, fid, app)
        parts.append("=== Moules de l'ancienne fiche\n" + "\n".join(
            f"M{i} : {m['nom']} ({m['representatif']})" + (" — déjà dans la fiche actuelle" if i in present else "")
            + f". {m.get('reperage', '')} {m.get('regle', '')}" for i, m in enumerate(moulds(fid, app), 1)))
    if a.get("irreguliers"):
        parts.append("=== Verbes irréguliers de l'ancienne fiche\n" + "\n".join(
            f"I{i} : {x['verbe']} — {x.get('explication', '')}" for i, x in enumerate(a["irreguliers"], 1)))
    if tables:
        parts.append("=== Tables de l'ancienne fiche\n" + "\n".join(
            f"T{i} : {t['titre']} : " + ", ".join(f"{x['personne']} {x['forme']}" for x in t["personnes"])
            for i, t in enumerate(tables, 1)))
    parts.append("=== Exemples de l'ancienne fiche absents de la fiche actuelle\n" + ("\n".join(
        f"A{i} : {x['he']} — {x['fr']}" for i, x in enumerate(examples, 1)) or "aucun"))
    return "\n\n".join(parts)


def prompt(fid: str, f: dict, app: dict) -> str:
    n = len(f.get("exemples", [])) if not f.get("decoupee") else 0
    rule = MOULDS_RULE if (mould_mode(fid, app) or app[fid].get("irreguliers")) else \
        "- moules, irreguliers : laisse ces listes vides."
    series = SERIES_RULE.format(n=len(f["parties"])) if f.get("decoupee") else ""
    return PROMPT.format(scope=SCOPE[family(fid)], moulds=rule, n_examples=n if not f.get("decoupee") else "(voir P…)",
                         free=max(MAX_EXAMPLES - n, 0) if not f.get("decoupee") else "4 par fiche moins ceux déjà là",
                         series=series)


def check(x: Additions, fid: str, f: dict, app: dict, n_examples: int, n_tables: int) -> list[str]:
    issues, ps = [], parts_of(f)
    items = x.cas + x.remarques + x.exceptions + x.postits
    n_parts = len(ps) if f.get("decoupee") else 0
    for it in items + x.exemples:
        if (n_parts and not 1 <= it.partie <= n_parts) or (not n_parts and it.partie):
            issues.append(f"partie {it.partie} invalide" + (f" (1 à {n_parts})" if n_parts else " (réponds 0)"))
    used = [it.exemple for it in items + x.moules if it.exemple] + [e.exemple for e in x.exemples]
    issues += [f"l'exemple A{n} n'existe pas" for n in used if not 1 <= n <= n_examples]
    issues += [f"l'exemple A{n} sert plusieurs fois" for n in sorted(set(used)) if used.count(n) > 1]
    for k, p in enumerate(ps, 1):
        added = [e for e in x.exemples if (e.partie or 1) == k]
        if len(p.get("exemples", [])) + len(added) > MAX_EXAMPLES:
            issues.append(f"trop d'exemples ajoutés{f' en P{k}' if n_parts else ''} : la rubrique en a déjà "
                          f"{len(p.get('exemples', []))}, {MAX_EXAMPLES} au plus")
    ms = moulds(fid, app) if mould_mode(fid, app) else []
    present = present_moulds(f, fid, app) if ms else set()
    for m in x.moules:
        if not 1 <= m.moule <= len(ms):
            issues.append(f"le moule M{m.moule} n'existe pas")
        elif m.moule in present:
            issues.append(f"le moule M{m.moule} est déjà dans la fiche actuelle")
    n_irr = len(app[fid].get("irreguliers", []))
    issues += [f"le verbe I{v.verbe} n'existe pas" for v in x.irreguliers if not 1 <= v.verbe <= n_irr]
    issues += [f"la table T{t} n'existe pas" for t in x.tables if not 1 <= t <= n_tables]
    if len(HEBREW_WORD.findall(x.introduction)) > 6:
        issues.append("le complément d'introduction cite trop de mots hébreux")
    return issues


def apply(x: Additions, fid: str, f: dict, app: dict, examples: list[dict], tables: list[dict], client,
          usage: list[int]) -> tuple[int, list[str]]:
    ps, issues, count = parts_of(f), [], 0

    def part(n: int) -> dict:
        return ps[n - 1] if f.get("decoupee") and 1 <= n <= len(ps) else ps[0]

    def ex(n: int) -> dict:
        return {"exemple": {**examples[n - 1], **TAG}} if 1 <= n <= len(examples) else {}

    if x.introduction.strip():
        ps[0]["regle"]["explication_ajout"] = x.introduction.strip()
        count += 1
    for it in x.cas:
        part(it.partie)["regle"]["cas"].append({"libelle": it.titre, "explication": it.explication,
                                                "origines": [], **ex(it.exemple), **TAG})
    for key in ("remarques", "exceptions", "postits"):
        for it in getattr(x, key):
            part(it.partie).setdefault(key, []).append({"intitule": it.titre, "explication": it.explication,
                                                        "origines": [], **ex(it.exemple), **TAG})
    count += len(x.cas) + len(x.remarques) + len(x.exceptions) + len(x.postits)
    ms = moulds(fid, app) if mould_mode(fid, app) else []
    for m in x.moules:
        if 1 <= m.moule <= len(ms):
            t = reference(fid, app, m.moule - 1)
            issues += split(client, t, usage)
            ps[0].setdefault("moules", []).append({"nom": ms[m.moule - 1]["nom"], "introduction": m.introduction,
                                                   "explication": m.explication, "tables": t, "origines": [],
                                                   **ex(m.exemple), **TAG})
            count += 1
    irr = app[fid].get("irreguliers", [])
    for v in x.irreguliers:
        if 1 <= v.verbe <= len(irr):
            people = [{**p, "decoupage": None, "ligne": PLACES.get(p["personne"], (p["personne"], None))[0],
                       "colonne": PLACES.get(p["personne"], (p["personne"], None))[1]}
                      for p in conj_rows(irr[v.verbe - 1])]
            ps[0].setdefault("exceptions", []).append({
                "intitule": irr[v.verbe - 1]["verbe"], "explication": v.explication, "origines": [],
                "tables": [{"titre": irr[v.verbe - 1]["verbe"], "colonnes": ["masculin", "féminin"],
                            "personnes": people}], **TAG})
            count += 1
    for t in x.tables:
        if 1 <= t <= len(tables):
            ps[0]["regle"].setdefault("tables", []).append({**tables[t - 1], **TAG})
            count += 1
    for e in x.exemples:
        if 1 <= e.exemple <= len(examples):
            part(e.partie).setdefault("exemples", []).append({**examples[e.exemple - 1], **TAG})
            count += 1
    return count, issues


def main(args: list[str]) -> None:
    dry = "--dry" in args
    only = args[args.index("--seulement") + 1].split(",") if "--seulement" in args else None
    app = json.loads(FICHES.read_text(encoding="utf-8"))
    if not BACKUP.exists():
        shutil.copyfile(OUT, BACKUP)
    done = json.loads(OUT.read_text(encoding="utf-8"))
    client = None if dry else OpenAI(api_key=OPENAI_API_KEY, timeout=TIMEOUT, max_retries=1)
    usage, est_in, est_out, n = [0, 0], 0, 0, 0
    for fid, f in done.items():
        if f.get("maj_app") or (only and fid not in only):
            continue
        n += 1
        examples, tables = app_examples(app[fid], known_examples(f)), app_tables(app[fid])
        system, msg = prompt(fid, f, app), message(fid, f, app, examples, tables)
        if dry:
            est_in += tokens(system + msg)
            est_out += 2500
            continue
        note = ""
        for _ in range(2):
            response = client.responses.parse(
                model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
                input=[{"role": "system", "content": system}, {"role": "user", "content": msg + note}],
                text_format=Additions)
            usage[0] += response.usage.input_tokens
            usage[1] += response.usage.output_tokens
            issues = check(response.output_parsed, fid, f, app, len(examples), len(tables))
            if not issues:
                break
            note = "\n\nTa réponse précédente a été refusée : " + " ; ".join(issues) + ". Donne de nouveau la réponse."
        x = response.output_parsed
        count, split_issues = apply(x, fid, f, app, examples, tables, client, usage) if not issues else (0, [])
        f["maj_app"] = {"ajouts": count, "refus": issues + split_issues}
        OUT.write_text(json.dumps(done, ensure_ascii=False, indent=1), encoding="utf-8")  # écrit fiche par fiche
        print(f"{fid} : {count} ajouts (intro {'oui' if x.introduction.strip() else 'non'}, {len(x.cas)} cas, "
              f"{len(x.remarques)} remarques, {len(x.exceptions)} exceptions, {len(x.postits)} post-it, "
              f"{len(x.moules)} moules, {len(x.irreguliers)} irréguliers, {len(x.tables)} tables, "
              f"{len(x.exemples)} exemples) ; refus : {f['maj_app']['refus'] or 'aucun'} "
              f"(cumul {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $)", flush=True)
    if dry:
        print(f"{n} fiches ; estimation : {est_in} jetons en entrée, {est_out} en sortie, "
              f"{est_in * PRICE_IN + est_out * PRICE_OUT:.2f} $")
    else:
        print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1:])
