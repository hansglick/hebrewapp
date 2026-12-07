"""Annotations des schémas (data/fiches_fusionnees.json), demande explicite du user, 2026-12-01 : un mot souligné
avec une courte mention dessous (« note ») quand elle éclaire la règle, et une phrase de contraste quand elle la fait
comprendre. Déclinaison : toujours une phrase avec la préposition NON déclinée devant un nom, placée avant la forme
déclinée. Concept : une phrase de contraste au plus, placée avant. Conjugaisons exclues. Une fiche déjà traitée
(« notes_faites ») est sautée.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.video_fiche_schema_notes [--dry] [--seulement id1,id2]
"""

import json
import re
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

NIQQUD = re.compile(r"[֑-ׇ]")
DONE_BY_HAND = ("concept:0.14", "concept:1.43", "concept:1.17", "declinaison:ל")  # test validé par le user

PROMPT = """Tu es professeur d'hébreu pour des francophones débutants. On te donne une fiche de révision et ses \
schémas : des phrases très courtes où le mot clé est en rouge, les mots liés à sa construction en bleu (ils ont un \
rôle), le reste en gris. Les rôles ne sont pas affichés. Tu ajoutes deux choses, seulement si elles font comprendre \
la règle d'un coup d'œil :

1. Des annotations (notes) : un segment coloré (mot clé ou segment à rôle) est souligné et une mention très courte \
(2 à 5 mots, sans point final) s'affiche dessous. Elle nomme la notion grammaticale que la règle met en jeu, pas la \
traduction du mot. Au plus 2 par schéma ; aucune si elle n'apporte rien.

2. Une phrase de contraste : une phrase de même structure qui ne diffère que sur le point de la règle, pour que \
l'étudiant voie la différence. Ses segments suivent le même format : he (sans nikoud, sauf le mot clé qui en porte), \
role (vide pour les mots sans lien avec la construction), cle, colle (le segment est attaché au suivant, comme une \
préposition à son nom : jamais de préposition isolée), fr (le passage exact de la traduction qui lui correspond, ou \
vide), note (sur 1 ou 2 segments au plus, au même niveau que les notes du schéma qu'il contraste). Phrase de 8 mots \
au plus, vocabulaire très simple, sujet sans rôle sauf s'il fait partie de la construction.
{kind_rules}

Exemples :
- Concept את : אני | קורא | אֶת | הספר — « Je lis le livre. » → note sur הספר : « complément d'objet défini ». \
Contraste : אני | קורא | ספר — « Je lis un livre. », note sur ספר : « complément d'objet indéfini ».
- Concept dehors/dedans (4 schémas) : note sur le mot clé בַּחוּץ et בִּפְנִים : « lieu, sans mouvement » ; sur \
הַחוּצָה et פְּנִימָה : « direction, avec mouvement ». Pas de contraste : les schémas se contrastent déjà entre eux.
- Concept il y a / depuis : sur לפני, note sur גרתי « action terminée » et sur שנתיים « durée » ; sur כבר, note sur \
עובד « action toujours en cours » et sur שנתיים « durée » ; sur מאז, note sur החתונה « événement » ; sur מ, note sur \
שנת אלפיים « date ».
- Déclinaison ל : קשה | לוֹ | להפסיק — « Il a du mal à arrêter. » → note sur לוֹ : « pronom : ל décliné ». \
Contraste : קשה | לְ (cle, colle) | דוד | להפסיק — « David a du mal à arrêter. », note sur דוד : « nom : ל non \
décliné »."""

KIND_RULES = {
    "declinaison": """
Fiche de déclinaison : la phrase de contraste est OBLIGATOIRE. Elle reprend la phrase du schéma en remplaçant la \
forme déclinée par la préposition {prep} NON déclinée (mot clé, avec nikoud ; colle seulement si elle tient en \nune lettre, comme ב, ל, מ, sinon c'est un mot séparé) suivie d'un nom ou d'un prénom \
(segment avec le même rôle, note « nom : {prep} non décliné »). Elle sera affichée AVANT le schéma. Le mot clé \
décliné du schéma reçoit la note « pronom : {prep} décliné ».""",
    "concept": """
Fiche de concept : une phrase de contraste au plus, seulement si aucun schéma ne montre déjà le contraste ; elle \
sera affichée AVANT les schémas. Si la fiche oppose déjà plusieurs mots clés, n'en mets pas.""",
}


class Note(BaseModel):
    segment: int
    note: str


class Seg(BaseModel):
    he: str
    role: str
    cle: bool
    colle: bool
    fr: str
    note: str


class Contrast(BaseModel):
    segments: list[Seg]
    traduction: str


class SchemaNotes(BaseModel):
    notes: list[Note]


class Answer(BaseModel):
    schemas: list[SchemaNotes]
    contraste: list[Contrast]


def family(fid: str) -> str:
    return fid.split(":")[0] if fid.split(":")[0] in ("conjugaison", "declinaison") else "concept"


def prep_of(fid: str) -> str:
    return fid.split(":")[1]


def colored(s: dict) -> list[int]:
    return [j for j, g in enumerate(s["segments"], 1) if g.get("cle") or g.get("role")]


def prompt(fid: str) -> str:
    kind = family(fid)
    rules = KIND_RULES[kind].format(prep=prep_of(fid)) if kind == "declinaison" else KIND_RULES[kind]
    return PROMPT.format(kind_rules=rules)


def message(p: dict) -> str:
    r = p["regle"]
    lines = [f"Fiche : {p['titre']}", f"Règle générale : {r['explication']}"]
    lines += [f"- {x['intitule']} : {x['explication']}" for x in r.get("puces", [])]
    lines.append("\nSchémas :")
    for i, s in enumerate(p["schemas"], 1):
        lines.append(f"Schéma {i} : « {s['traduction']} »")
        lines += [f"  S{j} {g['he']}" + (" [mot clé]" if g.get("cle") else "") + (f" (rôle : {g['role']})"
                  if g.get("role") else "") + (" [gris, non annotable]" if j not in colored(s) else "")
                  for j, g in enumerate(s["segments"], 1)]
    return "\n".join(lines)


def check(a: Answer, p: dict, fid: str) -> list[str]:
    kind, issues = family(fid), []
    if len(a.schemas) != len(p["schemas"]):
        return [f"{len(a.schemas)} schémas au lieu de {len(p['schemas'])}"]
    for i, (x, s) in enumerate(zip(a.schemas, p["schemas"]), 1):
        if len(x.notes) > 2:
            issues.append(f"schéma {i} : 2 notes au plus")
        for n in x.notes:
            if n.segment not in colored(s):
                issues.append(f"schéma {i} : S{n.segment} n'est pas un segment coloré")
            if not 0 < len(n.note.split()) <= 6 or n.note.strip().endswith("."):
                issues.append(f"schéma {i} : la note « {n.note} » doit faire 2 à 5 mots, sans point final")
    if kind == "declinaison" and len(a.contraste) != 1:
        issues.append("une phrase de contraste exactement")
    if kind == "concept" and len(a.contraste) > 1:
        issues.append("une phrase de contraste au plus")
    for c in a.contraste:
        words = " ".join(g.he for g in c.segments).split()
        if len(words) > 8:
            issues.append("contraste : 8 mots au plus")
        if not any(g.cle for g in c.segments) and kind == "declinaison":
            issues.append("contraste : la préposition non déclinée est le mot clé")
        if not 0 < sum(bool(g.note.strip()) for g in c.segments) <= 2:
            issues.append("contraste : 1 ou 2 notes")
        spans = []
        for g in c.segments:
            f = g.fr.strip()
            if g.note.strip() and not (g.cle or g.role.strip()):
                issues.append(f"contraste : « {g.he} » annoté doit être le mot clé ou avoir un rôle")
            if not f:
                continue
            k = c.traduction.find(f)
            while k >= 0 and any(k < e and k + len(f) > b for b, e in spans):
                k = c.traduction.find(f, k + 1)
            if k < 0:
                issues.append(f"contraste : « {f} » n'est pas un passage libre de la traduction")
            else:
                spans.append((k, k + len(f)))
        if kind == "declinaison":
            keys = [g for g in c.segments if g.cle]
            glued = len(prep_of(fid)) == 1  # ב, ל, מ se collent au nom ; את, של, עם… sont des mots séparés
            if len(keys) != 1 or NIQQUD.sub("", keys[0].he) != prep_of(fid) or keys[0].colle != glued:
                issues.append(f"contraste : un seul mot clé, la préposition {prep_of(fid)} seule"
                              + (", collée au nom" if glued else ", non collée (mot séparé)"))
    return issues


def apply(a: Answer, p: dict, fid: str) -> None:
    for x, s in zip(a.schemas, p["schemas"]):
        for g in s["segments"]:
            g.pop("note", None)
        for n in x.notes:
            s["segments"][n.segment - 1]["note"] = n.note.strip()
    new = []
    for c in a.contraste:
        segs = []
        for g in c.segments:
            y = {"he": g.he if g.cle else NIQQUD.sub("", g.he), "role": g.role.strip()}
            y.update({k: True for k in ("cle", "colle") if getattr(g, k)})
            y.update({k: getattr(g, k).strip() for k in ("fr", "note") if getattr(g, k).strip()})
            segs.append(y)
        new.append({"titre": "", "contraste": True, "segments": segs, "traduction": c.traduction.strip()})
    p["schemas"] = new + p["schemas"]  # le user : d'abord la phrase sans le concept, puis celle avec


def main(args: list[str]) -> None:
    dry = "--dry" in args
    only = args[args.index("--seulement") + 1].split(",") if "--seulement" in args else None
    done = json.loads(OUT.read_text(encoding="utf-8"))
    client = None if dry else OpenAI(api_key=OPENAI_API_KEY, timeout=TIMEOUT, max_retries=1)
    usage, est_in, n = [0, 0], 0, 0
    for fid, f in done.items():
        if (f.get("notes_faites") or fid in DONE_BY_HAND or family(fid) == "conjugaison"
                or (only and fid not in only)):
            continue
        report = []
        for p in parts_of(f):
            if not p.get("schemas") or any(s.get("contraste") for s in p["schemas"]):
                continue
            n += 1
            sys_prompt, msg = prompt(fid), message(p)
            if dry:
                est_in += tokens(sys_prompt + msg)
                continue
            note = ""
            for _ in range(2):
                for attempt in range(4):  # coupures réseau : on attend et on réessaie
                    try:
                        response = client.responses.parse(
                            model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
                            input=[{"role": "system", "content": sys_prompt},
                                   {"role": "user", "content": msg + note}], text_format=Answer)
                        break
                    except (APIConnectionError, APITimeoutError):
                        if attempt == 3:
                            raise
                        time.sleep(60)
                usage[0] += response.usage.input_tokens
                usage[1] += response.usage.output_tokens
                issues = check(response.output_parsed, p, fid)
                if not issues:
                    break
                note = ("\n\nTa réponse précédente a été refusée : " + " ; ".join(issues)
                        + ". Donne de nouveau la réponse.")
            if not issues:
                apply(response.output_parsed, p, fid)
            report.append({"refus": issues})
        if dry or not report:
            continue
        if not any(x["refus"] for x in report):
            f["notes_faites"] = True
            OUT.write_text(json.dumps(done, ensure_ascii=False, indent=1), encoding="utf-8")  # fiche par fiche
        print(f"{fid} : refus : {[x['refus'] for x in report if x['refus']] or 'aucun'}"
              f" (cumul {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $)", flush=True)
    if dry:
        est_out = 2500 * n
        print(f"{n} parties ; estimation : {est_in} jetons en entrée, {est_out} en sortie, "
              f"{est_in * PRICE_IN + est_out * PRICE_OUT:.2f} $")
    else:
        print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1:])
