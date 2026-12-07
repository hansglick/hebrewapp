"""Rubrique « Schéma » en tête des fiches vidéo (data/fiches_fusionnees.json), demande explicite du user, 2026-11-30 :
un résumé hyper synthétique de la règle, sur une phrase courte découpée en segments, sans phonétique, le nikkoud
seulement sur le mot clé.
- conjugaison : un seul schéma ; l'infinitif de la table de référence, sa traduction et sa racine, puis une phrase
  avec la forme de la 3e personne du masculin singulier de cette table (nikkoud en couleur, découpage préfixe / base /
  terminaison de la table), pas de rôles ;
- déclinaison : un seul schéma ; la forme déclinée avec son verbe ou adjectif typique, base en gras et terminaison en
  couleur, un rôle (fonction générale, souligné) sous les segments de la construction ;
- concept : aucun schéma pour une simple table à apprendre (nombres…), un par mot clé quand le concept oppose
  plusieurs mots clés, sinon un seul ; un rôle sous les segments de la construction, pas sous un sujet quelconque.
Une fiche déjà traitée (« schema_fait ») est sautée.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.video_fiche_schema [--dry] [--seulement id1,id2]
"""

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
from scripts.video_fiche_restructure import HEBREW, examples_pool
from scripts.video_fiche_tables import FICHES, tokens

NIQQUD = re.compile(r"[֑-ׇ]")
# Ligne de la table de référence prise pour le schéma de conjugaison : 3e personne du masculin singulier, ou « tu »
# masculin pour l'impératif, qui n'a pas de 3e personne.
HE_ROWS = ("הוא", "masculin singulier", "tu (masculin)")

PROMPT = """Tu es professeur d'hébreu pour des francophones débutants. On te donne une fiche de révision de {kind} : \
sa règle générale, ses tables, ses remarques et exceptions, puis des exemples du cours.

Rédige la rubrique « Schéma », placée en tête de la fiche : un résumé hyper synthétique qui fait saisir d'un coup \
d'œil {what}, sur une phrase courte (trois à six mots). Aucune explication : un titre, la phrase découpée en \
segments, sa traduction.

{rules}

Pour chaque schéma :
- titre : court, il nomme ce que montre le schéma.
- segments : la phrase en hébreu découpée en groupes de mots, dans l'ordre de lecture. Marque cle le segment qui \
porte le mot clé de la fiche ; lui seul porte le nikkoud, le reste de la phrase est écrit sans nikkoud. Mets colle \
à vrai sur un segment qui s'écrit attaché au segment suivant, sans espace.
- role : deux à quatre mots qui disent la fonction générale du segment dans la construction (par exemple « état du \
sujet », « sujet expérient », « destination »), jamais la traduction ou le sens particulier du mot.
- traduction : la phrase en français, naturelle, fidèle à la phrase hébraïque (n'ajoute rien).
Reprends si possible une phrase courte des exemples du cours ; sinon écris-en une, simple, idiomatique, avec un \
vocabulaire courant. N'invente aucune règle : tout doit venir de la fiche.

Exemple de schéma attendu :
{example}"""

KIND = {"conjugaison": "conjugaison", "declinaison": "déclinaison (préposition ou pronom objet)", "concept": "concept"}
WHAT = {"conjugaison": "comment on conjugue un verbe à ce temps",
        "declinaison": "comment on emploie cette forme déclinée",
        "concept": "comment on construit une phrase avec le ou les mots clés de la fiche"}
RULES = {
    "conjugaison": """Un seul schéma. Le verbe est imposé : celui de la table de référence, à la forme indiquée \
(« Forme imposée »), que tu recopies telle quelle, avec son nikkoud, comme segment clé. derivation donne \
l'infinitif imposé (sans nikkoud), sa traduction française et sa racine (lettres séparées par des points) : l'élève \
doit voir qu'on part de la racine contenue dans l'infinitif et qu'on lui ajoute les voyelles et les lettres du \
temps. Construis la phrase autour de cette forme, avec un sujet à la 3e personne du masculin singulier (הוא ou un \
nom masculin singulier). Pas de rôles : laisse role vide partout.""",
    "declinaison": """Un seul schéma. La phrase emploie la forme déclinée avec le verbe ou l'adjectif qu'on utilise \
typiquement avec cette préposition (par exemple ל avec קשה ou לתת, את avec לראות, עם avec לדבר). Le segment clé est \
la forme déclinée seule, avec son nikkoud, découpée en base et terminaison comme dans la table (prefixe vide ; \
concaténés, ils redonnent exactement le segment). Le segment clé et les segments qui participent à la construction \
ont un rôle ; les autres n'en ont pas (role vide). Laisse derivation vide.""",
    "concept": """Si la fiche n'est qu'une table à apprendre par cœur (des nombres, une liste de formes) sans \
construction de phrase à montrer, ne donne aucun schéma. Si elle repose sur la distinction entre plusieurs mots clés \
employés dans des situations différentes, donne un schéma par mot clé (quatre au plus), chacun avec sa propre \
phrase. Sinon, un seul schéma. Le segment clé et les segments qui participent à la construction montrée ont un \
rôle ; les autres (par exemple un sujet quelconque) n'en ont pas (role vide). Si le mot clé est attaché à un autre mot (comme ל dans לקולנוע), mets-le dans un segment à part, avec colle à vrai. \
Laisse prefixe, base, terminaison et derivation vides.""",
}
EXAMPLE = {
    "conjugaison": """(fiche « Le passé du פעל », forme imposée אָמַר, infinitif imposé לומר)
titre : Le passé du פעל
derivation : infinitif לומר, traduction « dire », racine א.מ.ר
segments : אָמַר (clé) | לי | דברים
traduction : Il m'a dit des choses.""",
    "declinaison": """(fiche « ל décliné »)
titre : La préposition fléchie ל
segments : קשה (rôle : état du sujet) | לִי (clé ; base ל, terminaison ִי ; rôle : sujet expérient) | לדבר עברית (rôle : \
action évaluée)
traduction : J'ai du mal à parler hébreu.""",
    "concept": """(fiche « La préposition de direction ל »)
titre : ל : préposition indicatrice de destination
segments : אני (sans rôle) | הולך (rôle : verbe de déplacement) | לַ (clé, colle ; rôle : préposition de \
destination) | קולנוע (rôle : destination)
traduction : Je vais au cinéma.""",
}


class Segment(BaseModel):
    he: str
    role: str
    cle: bool
    colle: bool
    prefixe: str
    base: str
    terminaison: str


class Derivation(BaseModel):
    infinitif: str
    infinitif_fr: str
    racine: str


class Schema(BaseModel):
    titre: str
    segments: list[Segment]
    traduction: str
    derivation: Derivation


class Answer(BaseModel):
    schemas: list[Schema]


def family(fid: str) -> str:
    return fid.split(":")[0] if fid.startswith(("conjugaison:", "declinaison:")) else "concept"


def imposed_form(p: dict) -> tuple[str, dict, str]:
    """(forme, découpage, infinitif sans nikkoud) pris dans la table de référence d'une fiche de conjugaison."""
    for t in p["regle"].get("tables", []):
        for row in HE_ROWS:
            x = next((x for x in t.get("personnes", []) if x.get("personne") == row), None)
            if x:
                infinitive = NIQQUD.sub("", t["titre"].split(",")[0].split(" au ")[0]).strip()
                cut = {k: (x.get("decoupage") or {}).get(k) or "" for k in ("prefixe", "base", "terminaison")}
                cut["base"] = cut["base"] or x["forme"]
                return x["forme"], cut, infinitive
    raise KeyError(p["titre"])


def message(p: dict, examples: list[dict], kind: str) -> str:
    r = p["regle"]
    lines = [f"Fiche : {p['titre']}", f"Règle générale : {r['explication']}"]
    if kind == "conjugaison":
        form, _, inf = imposed_form(p)
        lines.append(f"Forme imposée : {form} ; infinitif imposé : {inf}")
    lines += [f"- {x['intitule']} : {x['explication']}" for x in r.get("puces", [])]
    for t in r.get("tables", []):
        lines.append(f"Table : {t['titre']}")
        for x in t.get("personnes", [])[:12]:
            d = x.get("decoupage") or {}
            cut = " / ".join(d.get(k) or "-" for k in ("prefixe", "base", "terminaison")) if d else ""
            lines.append(f"  {x.get('personne', '')} : {x.get('forme', '')}" + (f" ({cut})" if cut else ""))
    lines += [f"Moule particulier : {m.get('nom') or m.get('intitule')}" for m in p.get("moules", [])]
    lines += [f"Remarque : {x['intitule']} : {x['explication']}" for x in p.get("remarques", [])]
    lines += [f"Exception : {x['intitule']} : {x['explication']}" for x in p.get("exceptions", [])]
    lines.append("\nExemples du cours :")
    lines += [f"- {x['he']} — {x.get('fr', '')}" for x in examples]
    return "\n".join(lines)


def check(a: Answer, kind: str, form: str | None) -> list[str]:
    issues = []
    if kind != "concept" and len(a.schemas) != 1:
        issues.append(f"{len(a.schemas)} schémas : il en faut exactement un")
    if len(a.schemas) > 4:
        issues.append("quatre schémas au plus")
    for i, s in enumerate(a.schemas, 1):
        tag = f"schéma {i} : "
        if not s.titre.strip() or not s.traduction.strip() or not s.segments:
            issues.append(tag + "il faut un titre, des segments et une traduction")
            continue
        words = sum(len(x.he.split()) for x in s.segments)
        if words > 8:
            issues.append(tag + f"phrase de {words} mots, elle doit être courte")
        keys = [x for x in s.segments if x.cle]
        if not keys or (kind != "concept" and len(keys) != 1):
            issues.append(tag + ("un seul segment clé" if keys else "aucun segment clé"))
        if any(not HEBREW.search(x.he) for x in s.segments):
            issues.append(tag + "chaque segment est en hébreu")
        if kind == "conjugaison" and any(x.role.strip() for x in s.segments):
            issues.append(tag + "pas de rôles en conjugaison")
        if kind != "conjugaison" and any(not x.role.strip() for x in keys):
            issues.append(tag + "le segment clé a un rôle")
        if kind == "conjugaison" and keys and NIQQUD.sub("", keys[0].he) != NIQQUD.sub("", form):
            issues.append(tag + f"le segment clé doit être la forme imposée {form}")
        if kind == "declinaison" and keys:
            k = keys[0]
            if not NIQQUD.search(k.he):
                issues.append(tag + "le segment clé porte le nikkoud")
            if k.prefixe + k.base + k.terminaison != k.he or not k.base:
                issues.append(tag + "prefixe + base + terminaison doivent redonner exactement le segment clé")
        if kind == "conjugaison":
            d = s.derivation
            if not (d.infinitif_fr.strip() and len(HEBREW.findall(d.racine)) >= 3):
                issues.append(tag + "derivation : traduction de l'infinitif et racine (3 lettres au moins)")
    return issues


def apply(a: Answer, p: dict, kind: str) -> None:
    out = []
    for s in a.schemas:
        segs = []
        for x in s.segments:
            seg = {"he": (x.he if x.cle else NIQQUD.sub("", x.he)).strip(), "role": x.role.strip()}
            if x.cle:
                seg["cle"] = True
                if kind == "conjugaison":  # la forme exacte de la table fait foi
                    seg["he"], seg["decoupage"], _ = imposed_form(p)
                elif kind == "declinaison":
                    seg["decoupage"] = {"prefixe": x.prefixe, "base": x.base, "terminaison": x.terminaison}
            if x.colle:
                seg["colle"] = True
            segs.append(seg)
        item = {"titre": s.titre.strip(), "segments": segs, "traduction": s.traduction.strip()}
        if kind == "conjugaison":
            item["derivation"] = {"infinitif": imposed_form(p)[2], "infinitif_fr": s.derivation.infinitif_fr.strip(),
                                  "racine": NIQQUD.sub("", s.derivation.racine).strip()}
        out.append(item)
    p["schemas"] = out


def main(args: list[str]) -> None:
    dry = "--dry" in args
    only = args[args.index("--seulement") + 1].split(",") if "--seulement" in args else None
    app = json.loads(FICHES.read_text(encoding="utf-8"))
    done = json.loads(OUT.read_text(encoding="utf-8"))
    versions = load_versions()
    client = None if dry else OpenAI(api_key=OPENAI_API_KEY, timeout=TIMEOUT, max_retries=1)
    usage, est_in, n = [0, 0], 0, 0
    for fid, f in done.items():
        if f.get("schema_fait") or (only and fid not in only):
            continue
        kind = family(fid)
        examples = examples_pool(fid, f, versions.get(fid, []), app) if fid in app else f.get("exemples", [])
        system = PROMPT.format(kind=KIND[kind], what=WHAT[kind], rules=RULES[kind], example=EXAMPLE[kind])
        report = []
        for p in parts_of(f):
            n += 1
            msg = message(p, examples, kind)
            if dry:
                est_in += tokens(system + msg)
                continue
            form = imposed_form(p)[0] if kind == "conjugaison" else None
            note = ""
            for _ in range(2):
                response = client.responses.parse(
                    model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
                    input=[{"role": "system", "content": system}, {"role": "user", "content": msg + note}],
                    text_format=Answer)
                usage[0] += response.usage.input_tokens
                usage[1] += response.usage.output_tokens
                issues = check(response.output_parsed, kind, form)
                if not issues:
                    break
                note = ("\n\nTa réponse précédente a été refusée : " + " ; ".join(issues)
                        + ". Donne de nouveau la réponse.")
            if not issues:
                apply(response.output_parsed, p, kind)
            report.append({"schemas": len(response.output_parsed.schemas) if not issues else 0, "refus": issues})
        if dry:
            continue
        if not any(x["refus"] for x in report):
            f["schema_fait"] = report
            OUT.write_text(json.dumps(done, ensure_ascii=False, indent=1), encoding="utf-8")  # fiche par fiche
        print(f"{fid} : " + " | ".join(f"{x['schemas']} schémas ; refus : {x['refus'] or 'aucun'}" for x in report)
              + f" (cumul {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $)", flush=True)
    if dry:
        est_out = 2000 * n
        print(f"{n} fiches ; estimation : {est_in} jetons en entrée, {est_out} en sortie, "
              f"{est_in * PRICE_IN + est_out * PRICE_OUT:.2f} $")
    else:
        print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1:])
