"""Règle détaillée en puces dans les 129 fiches vidéo (data/fiches_fusionnees.json), demande explicite du user,
2026-11-26 :
- quand la règle a une mécanique à expliquer, elle devient une courte introduction suivie de puces (3 à 6), chacune
  avec son intitulé, une phrase et son propre exemple ; les deux exemples de la règle disparaissent alors ;
- pas de puces quand l'essentiel tient dans des tables à apprendre (la règle et ses deux exemples restent tels quels) ;
- une remarque ou une exception entièrement reprise par une puce est retirée de sa rubrique (la règle a priorité).
Exemples choisis parmi ceux de la fiche, des fiches vidéo d'origine et de l'ancienne fiche (numéros E…), sinon
écrits par Sol (« redige »). Une fiche déjà traitée (« puces_faites ») est sautée ; la version d'avant est
sauvegardée une fois dans fiches_fusionnees_avant_puces.json.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.video_fiche_rule_bullets [--dry] [--seulement id1,id2]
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
from scripts.video_fiche_enrich import parts_of
from scripts.video_fiche_merge import OUT, load_versions
from scripts.video_fiche_restructure import HEBREW, Pick, examples_pool, resolve
from scripts.video_fiche_tables import FICHES, tokens

BACKUP = OUT.with_name("fiches_fusionnees_avant_puces.json")

# Puces demandées explicitement par le user pour une fiche.
IMPOSED = {"concept:1.22": ["avant la demie", "après la demie", "les mots clés חצי (demie) et רבע (quart)",
                            "l'heure au féminin", "les minutes au masculin, sauf quand דקות suit (féminin)"]}

PROMPT = """Tu es professeur d'hébreu pour des francophones débutants. On te donne une fiche de révision : la règle \
générale (son paragraphe, ses tables), ses remarques (R1…), ses exceptions (X1…), puis une liste numérotée \
d'exemples disponibles (E1, E2…).

Décide d'abord si la règle gagne à être détaillée en puces.
- Oui quand elle décrit une mécanique en plusieurs étapes ou aspects (comment former, placer, accorder, choisir).
- Non quand l'essentiel tient dans des tables à apprendre par cœur (souvent une conjugaison ou une déclinaison) : \
détailler la mécanique en puces n'aurait pas de sens. Réponds alors introduction vide et aucune puce.

Si oui :
- introduction : un texte court, une ou deux phrases, qui dit à quoi sert ce point.
- puces : de 3 à 6, dans un ordre logique. Chacune : un intitulé court (quelques mots), une explication d'une phrase \
en français simple, en tutoyant l'élève, tout mot hébreu en écriture hébraïque, et un exemple qui l'illustre.
- Les puces reprennent ce que dit la règle et, si c'est un point central de la règle, ce que disent déjà certaines \
remarques ou exceptions. Pour chaque puce, indique dans reprend les numéros R… ou X… qu'elle reprend entièrement : \
ils seront retirés de leur rubrique, la règle ayant priorité. Si un élément redit une puce mais ajoute un détail \
utile (une liste de mots, une précision), intègre ce détail dans la puce, puis mets l'élément dans reprend ; sinon, \
n'y mets pas un élément qui dit davantage que la puce.
- Exemples : choisis d'abord un numéro E… qui illustre vraiment la puce, de préférence l'exemple d'un élément repris. \
Seulement si aucun ne convient, réponds 0 et écris-en un (he en hébreu sans nikkoud, fr, prononciation en lettres \
latines) ; sinon laisse ces champs vides. Chaque puce a un exemple différent.
- N'invente aucune règle : tout doit venir de la fiche.{imposed}"""


class Bullet(BaseModel):
    intitule: str
    explication: str
    exemple: Pick
    reprend: list[str]


class Answer(BaseModel):
    introduction: str
    puces: list[Bullet]


def message(p: dict, examples: list[dict]) -> str:
    num = {x["he"]: i for i, x in enumerate(examples, 1)}

    def ex(it):
        e = it.get("exemple")
        return f" [exemple : E{num[e['he']]}]" if e and e.get("he") in num else ""

    r = p["regle"]
    lines = [f"Fiche : {p['titre']}", f"Règle : {r['explication']}"]
    lines += [f"Exemple de la règle : {x['he']} — {x.get('fr', '')}" for x in r.get("exemples", [])]
    lines += [f"Table : {t['titre']} ({len(t['personnes'])} formes)" for t in r.get("tables", [])]
    lines += [f"Moule particulier : {m['nom']}" for m in p.get("moules", [])]
    lines += [f"R{i} {x['intitule']} : {x['explication']}{ex(x)}" for i, x in enumerate(p.get("remarques", []), 1)]
    lines += [f"X{i} {x['intitule']} : {x['explication']}{ex(x)}" for i, x in enumerate(p.get("exceptions", []), 1)]
    lines.append("\nExemples disponibles :")
    lines += [f"E{i} ({x['ou']}) : {x['he']} — {x.get('fr', '')}" for i, x in enumerate(examples, 1)]
    return "\n".join(lines)


def check(a: Answer, p: dict, n_examples: int, imposed: list[str] | None) -> list[str]:
    issues = []
    if not a.puces:
        if a.introduction.strip():
            issues.append("sans puces, laisse l'introduction vide")
        if imposed:
            issues.append(f"les puces demandées doivent apparaître : {' ; '.join(imposed)}")
        return issues
    if not 3 <= len(a.puces) <= 6 and not imposed:
        issues.append(f"{len(a.puces)} puces : il en faut de 3 à 6")
    if imposed and len(a.puces) < len(imposed):
        issues.append(f"il faut au moins les {len(imposed)} puces demandées : {' ; '.join(imposed)}")
    if not a.introduction.strip() or len(re.findall(r"[.!?](\s|$)", a.introduction.strip())) > 2:
        issues.append("l'introduction doit tenir en une ou deux phrases")
    valid = {f"R{i}" for i in range(1, len(p.get("remarques", [])) + 1)} | \
            {f"X{i}" for i in range(1, len(p.get("exceptions", [])) + 1)}
    taken = [x for b in a.puces for x in b.reprend]
    issues += [f"{x} n'existe pas" for x in taken if x not in valid]
    issues += [f"{x} est repris par plusieurs puces" for x in sorted(set(taken)) if taken.count(x) > 1]
    picks = [b.exemple for b in a.puces]
    for k in picks:
        if k.exemple and not 1 <= k.exemple <= n_examples:
            issues.append(f"l'exemple E{k.exemple} n'existe pas")
        if not k.exemple and not (HEBREW.search(k.he) and k.fr.strip() and k.prononciation.strip()):
            issues.append("un exemple écrit doit avoir he (en hébreu), fr et prononciation")
    nums = [k.exemple for k in picks if k.exemple]
    issues += [f"l'exemple E{n} sert pour plusieurs puces" for n in sorted(set(nums)) if nums.count(n) > 1]
    return issues


def apply(a: Answer, p: dict, examples: list[dict]) -> int:
    if not a.puces:
        return 0
    r = p["regle"]
    r["explication"] = a.introduction.strip()
    r.pop("explication_maj", None)
    r["puces"] = [{"intitule": b.intitule.strip(), "explication": b.explication.strip(),
                   "exemple": resolve(b.exemple, examples)} for b in a.puces]
    r.pop("exemples", None)
    gone = {x for b in a.puces for x in b.reprend}
    for key, letter in (("remarques", "R"), ("exceptions", "X")):
        p[key] = [x for i, x in enumerate(p.get(key, []), 1) if f"{letter}{i}" not in gone]
    return len(gone)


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
        if f.get("puces_faites") or (only and fid not in only):
            continue
        examples = examples_pool(fid, f, versions[fid], app)
        imposed = IMPOSED.get(fid)
        system = PROMPT.format(imposed=(
            "\n\nPour cette fiche, l'élève a demandé exactement ces puces, dans cet ordre : "
            + " ; ".join(imposed) + ".") if imposed else "")
        report = []
        for p in parts_of(f):
            n += 1
            msg = message(p, examples)
            if dry:
                est_in += tokens(system + msg)
                est_out += 1500
                continue
            note = ""
            for _ in range(2):
                response = client.responses.parse(
                    model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
                    input=[{"role": "system", "content": system}, {"role": "user", "content": msg + note}],
                    text_format=Answer)
                usage[0] += response.usage.input_tokens
                usage[1] += response.usage.output_tokens
                issues = check(response.output_parsed, p, len(examples), imposed)
                if not issues:
                    break
                note = ("\n\nTa réponse précédente a été refusée : " + " ; ".join(issues)
                        + ". Donne de nouveau la réponse.")
            a = response.output_parsed
            removed = apply(a, p, examples) if not issues else 0
            report.append({"puces": len(a.puces) if not issues else 0, "retires": removed,
                           "rediges": sum(1 for b in a.puces if not b.exemple.exemple) if not issues else 0,
                           "refus": issues})
        if dry:
            continue
        f["puces_faites"] = report
        OUT.write_text(json.dumps(done, ensure_ascii=False, indent=1), encoding="utf-8")  # écrit fiche par fiche
        print(f"{fid} : " + " | ".join(f"{x['puces']} puces, {x['retires']} doublons retirés, {x['rediges']} "
                                       f"rédigés ; refus : {x['refus'] or 'aucun'}" for x in report)
              + f" (cumul {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $)", flush=True)
    if dry:
        print(f"{n} fiches ; estimation : {est_in} jetons en entrée, {est_out} en sortie, "
              f"{est_in * PRICE_IN + est_out * PRICE_OUT:.2f} $")
    else:
        print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1:])
