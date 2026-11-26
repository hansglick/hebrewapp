"""Table de référence des fiches vidéo de conjugaison et de déclinaison (cf. demande explicite du user, 2026-11-25).

Pour chaque fiche vidéo de conjugaison, de déclinaison (préposition / pronom objet) ou de concept portant sur un mot
décliné (type « declinaison_autre »), le bloc règle reçoit une table de référence : un verbe (ou mot) de référence,
deux colonnes masculin / féminin (passé / futur pour la fiche « du passé au futur »), chaque forme avec nikkoud et
prononciation, le moule (préfixes et terminaisons) en couleur, le reste en gris. L'introduction de la règle est
réécrite sans énumérer les terminaisons (une ou deux au plus, pour un point particulier) ; les cas qui ne font
qu'énumérer les formes sont retirés ; exemples, remarques et exceptions restent tels quels.

Les formes viennent des tables de l'application (fiches_ch0_4.json, déjà vérifiées) ; le verbe de référence est le
représentatif d'un moule de la fiche de l'application, de préférence un verbe présent dans la fiche vidéo. Sol
réécrit l'introduction, dit quels cas retirer et découpe chaque forme en préfixe / partie fixe / terminaison ; le code
vérifie que le découpage redonne exactement la forme. Les fiches vidéo d'origine ne sont pas modifiées : le résultat
va dans <leçon>.tables.json, à côté.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.video_fiche_tables <dossier des sorties>... [--dry]
[--seulement 1.06,0.08]
"""

import json
import re
import sys
import unicodedata
from pathlib import Path

from openai import OpenAI
from pydantic import BaseModel

from app.config import OPENAI_API_KEY
from app.revision_agent.config import EVALUATOR
from scripts.build_declension_simplified import PRICE_IN, PRICE_OUT
from scripts.transcribe_lesson import TIMEOUT
from scripts.video_lesson_map import FICHES, title

HEBREW_WORD = re.compile(r"[א-ת][֑-ׇא-ת]*")

PROMPT = """Tu es professeur d'hébreu pour des francophones débutants. On te donne une fiche de révision sur une \
notion de conjugaison ou de déclinaison, écrite d'après une vidéo de cours, le verbatim des passages de la vidéo \
(transcription automatique, hébreu souvent translittéré) et la table de référence des formes d'un verbe ou d'un mot \
de référence, avec nikkoud. La table sera affichée sous la règle.

Fais trois choses :
1. explication : réécris l'introduction de la règle (2 à 5 phrases) telle que le professeur la présente : à quoi \
sert la forme, comment elle se construit (où se placent les préfixes, les terminaisons, ce qui reste fixe), ce qu'il \
faut repérer. N'énumère pas les terminaisons ou les préfixes personne par personne : la table le fait. Tu peux en \
citer une ou deux au plus, seulement pour un point important ou particulier. Écris en français, en tutoyant \
l'élève ; tout mot hébreu en écriture hébraïque, sans nikkoud ; pas de renvoi au support du cours ni de nom de \
locuteur.
2. cas_retires : les numéros des cas de la règle qui ne font qu'énumérer des formes (par personne, genre ou nombre) \
et que la table rend inutiles. Garde les cas qui apportent autre chose (un emploi, une nuance, une construction).
3. formes : pour chaque forme de la table, dans l'ordre, découpe-la en trois parties recopiées exactement, nikkoud \
compris : prefixe (les lettres ajoutées devant par la conjugaison ou la déclinaison, vide s'il n'y en a pas), base \
(ce qui ne vient pas du moule : la racine ou le mot de base, avec ses voyelles), terminaison (les lettres ajoutées \
à la fin, vide s'il n'y en a pas). prefixe + base + terminaison doit redonner exactement la forme."""


CHOOSE = """On te donne une fiche de révision de conjugaison écrite d'après une vidéo de cours et la liste numérotée \
des moules de ce binyan et de ce temps, chacun avec son verbe représentatif. Choisis le moule dont le verbe servira \
de verbe de référence dans la table de la fiche : celui qui illustre le mieux la règle principale de la fiche. Par \
défaut, le moule régulier ; un autre moule seulement si la règle de la fiche porte avant tout sur lui."""


class Choice(BaseModel):
    moule: int


class Split(BaseModel):
    prefixe: str
    base: str
    terminaison: str


class Answer(BaseModel):
    explication: str
    cas_retires: list[int]
    formes: list[Split]


# (ligne, colonne) de chaque personne : colonne 0 = masculin, 1 = féminin, None = les deux
PLACES = {"אני": ("je", None), "אתה": ("tu", 0), "את": ("tu", 1), "הוא": ("il / elle", 0),
          "היא": ("il / elle", 1), "אנחנו": ("nous", None), "אתם": ("vous", 0), "אתן": ("vous", 1),
          "הם/הן": ("ils / elles", None), "הם": ("ils / elles", 0), "הן": ("ils / elles", 1),
          "masculin singulier": ("singulier", 0), "féminin singulier": ("singulier", 1),
          "masculin pluriel": ("pluriel", 0), "féminin pluriel": ("pluriel", 1),
          "tu (masculin)": ("tu", 0), "tu (féminin)": ("tu", 1), "vous (masculin)": ("vous", None),
          "moi": ("je", None), "toi (masc.)": ("tu", 0), "toi (fém.)": ("tu", 1), "lui": ("il / elle", 0),
          "elle": ("il / elle", 1), "nous": ("nous", None), "nous (masc.)": ("nous", 0), "nous (fém.)": ("nous", 1),
          "vous (masc.)": ("vous", 0), "vous (fém.)": ("vous", 1), "eux": ("ils / elles", 0),
          "elles": ("ils / elles", 1)}


def nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s)


def conj_rows(moule: dict) -> list[dict]:
    """Formes du moule sans le pronom : « אֲנִי אֶקְנֶה » → אֶקְנֶה, « ani ekne » → ekne."""
    return [{"personne": r["personne"], "forme": nfc(r["pointed"].split()[-1]),
             "prononciation": r["phonetic"].split()[-1]} for r in moule["conjugaison"]]


def moulds(fid: str, app: dict) -> list[dict]:
    return [m for m in app[fid].get("moules", []) if m.get("conjugaison")]


def choose(client, fid: str, app: dict, video: dict, usage: list[int]) -> int:
    """Numéro (à partir de 0) du moule de référence ; Sol choisit quand la fiche en a plusieurs."""
    ms = moulds(fid, app)
    if len(ms) < 2 or client is None or fid == "conjugaison:passe_futur":
        return 0
    r = video["regle"]
    msg = (f"Fiche : {video['titre']}\nRègle : {r['explication']}\nCas : "
           f"{' ; '.join(c['libelle'] for c in r['cas']) or 'aucun'}\n\nMoules :\n"
           + "\n".join(f"{i} : {m['nom']} ({m['representatif']})" for i, m in enumerate(ms, 1)))
    response = client.responses.parse(model=EVALUATOR["model"], reasoning={"effort": "low"},
                                      input=[{"role": "system", "content": CHOOSE}, {"role": "user", "content": msg}],
                                      text_format=Choice)
    usage[0] += response.usage.input_tokens
    usage[1] += response.usage.output_tokens
    return min(max(response.output_parsed.moule, 1), len(ms)) - 1


def reference(fid: str, app: dict, mould: int = 0) -> list[dict]:
    """Les tables à afficher : [{titre, colonnes, personnes: [{personne, forme, prononciation}]}]."""
    f = app[fid]
    if fid.startswith("conjugaison:"):
        m = moulds(fid, app)[mould]
        if fid == "conjugaison:passe_futur":
            futur = next(x for x in app[f"conjugaison:{m['cle']}:futur"]["moules"]
                         if x.get("representatif") == m["representatif"])
            passe, fut = conj_rows(m), conj_rows(futur)
            return [{"titre": f"{m['representatif']}, du passé au futur", "colonnes": ["passé", "futur"],
                     "personnes": [{**p, "futur": q} for p, q in zip(passe, fut)]}]
        return [{"titre": m["representatif"], "colonnes": ["masculin", "féminin"], "personnes": conj_rows(m)}]
    return [{"titre": t["title"], "colonnes": ["masculin", "féminin"],
             "personnes": [{"personne": r[0], "forme": nfc(r[2]), "prononciation": r[3]} for r in t["rows"]]}
            for t in f["course"]["tables"]]


def forms(tables: list[dict]) -> list[str]:
    out = []
    for t in tables:
        for p in t["personnes"]:
            out.append(p["forme"])
            if "futur" in p:
                out.append(p["futur"]["forme"])
    return out


def message(fid: str, fiche: dict, video: dict, turns: list[dict], tables: list[dict]) -> str:
    nums = video.get("repliques", [])
    verbatim = "\n".join(f"{i} {turns[i - 1]['locuteur']} : {' '.join(turns[i - 1]['texte'].split())}"
                         for i in nums if 0 < i <= len(turns))
    shown = {k: video[k] for k in ("titre", "regle", "exemples", "remarques", "exceptions")}
    cases = "\n".join(f"{i} : {c['libelle']} — {c['explication']}" for i, c in enumerate(video["regle"]["cas"], 1))
    table = "\n".join(f"{i} {x}" for i, x in enumerate(forms(tables), 1))
    return (f"Notion : {title(fiche)}\n\nFiche actuelle :\n{json.dumps(shown, ensure_ascii=False)}\n\n"
            f"Cas de la règle (numéros) :\n{cases or 'aucun'}\n\n"
            f"Table de référence ({', '.join(t['titre'] for t in tables)}), formes à découper :\n{table}\n\n"
            f"Verbatim ({len(nums)} répliques) :\n{verbatim}")


def check(a: Answer, n_forms: list[str], n_cases: int) -> list[str]:
    issues = [f"{len(a.formes)} découpages au lieu de {len(n_forms)}" for _ in [0] if len(a.formes) != len(n_forms)]
    for i, (s, form) in enumerate(zip(a.formes, n_forms), 1):
        if nfc(s.prefixe + s.base + s.terminaison) != form:
            issues.append(f"forme {i} : « {s.prefixe}|{s.base}|{s.terminaison} » ne redonne pas « {form} »")
    issues += [f"le cas {n} n'existe pas" for n in a.cas_retires if not 1 <= n <= n_cases]
    words = HEBREW_WORD.findall(a.explication)
    issues += [f"l'explication cite {len(words)} mots hébreux, trop pour ne pas énumérer les formes" for _ in [0]
               if len(words) > 6]
    return issues


def tokens(text: str) -> int:
    he = len(re.findall(r"[֐-׿]", text))
    return int(he / 1.3 + (len(text) - he) / 3.5)


def main(args: list[str]) -> None:
    dry = "--dry" in args
    app = json.loads(FICHES.read_text(encoding="utf-8"))
    todo = []
    only = args[args.index("--seulement") + 1].split(",") if "--seulement" in args else None
    folders = [Path(a) for i, a in enumerate(args) if not a.startswith("--") and args[i - 1] != "--seulement"]
    for folder in folders:
        for path in sorted(folder.glob("*.fiches.json")):
            lesson = path.name[:4]
            if only and lesson not in only:
                continue
            for fid, video in json.loads(path.read_text(encoding="utf-8")).items():
                if fid.startswith(("conjugaison:", "declinaison:")) or app[fid].get("type") == "declinaison_autre":
                    todo.append((path, lesson, fid, video))
    est_in = est_out = 0
    client = None if dry else OpenAI(api_key=OPENAI_API_KEY, timeout=TIMEOUT, max_retries=1)
    usage = [0, 0]
    for path, lesson, fid, video in todo:
        out = path.with_name(path.name.replace(".fiches.json", ".tables.json"))
        done = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}
        if fid in done:  # déjà faite : ni refaite ni repayée
            continue
        turns = json.loads(path.with_name(f"{lesson}.dialogue.json").read_text(encoding="utf-8"))
        if dry:
            tables = reference(fid, app)
            msg = message(fid, app[fid], video, turns, tables)
            est_in += tokens(PROMPT + msg) + (600 if len(moulds(fid, app)) > 1 else 0)
            est_out += 2500 + 30 * len(forms(tables)) + (300 if len(moulds(fid, app)) > 1 else 0)
            continue
        tables = reference(fid, app, choose(client, fid, app, video, usage))
        msg = message(fid, app[fid], video, turns, tables)
        n_forms, n_cases = forms(tables), len(video["regle"]["cas"])
        note = ""
        for _ in range(2):
            response = client.responses.parse(
                model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
                input=[{"role": "system", "content": PROMPT}, {"role": "user", "content": msg + note}],
                text_format=Answer)
            usage[0] += response.usage.input_tokens
            usage[1] += response.usage.output_tokens
            issues = check(response.output_parsed, n_forms, n_cases)
            if not issues:
                break
            note = "\n\nTa réponse précédente a été refusée : " + " ; ".join(issues) + ". Donne de nouveau la réponse."
        a = response.output_parsed
        splits = iter(s.model_dump() for s in a.formes)
        for t in tables:
            for p in t["personnes"]:
                p["decoupage"] = next(splits, None)
                if "futur" in p:
                    p["futur"]["decoupage"] = next(splits, None)
            for p in t["personnes"]:
                p["ligne"], p["colonne"] = PLACES.get(p["personne"], (p["personne"], None))
        done[fid] = {"explication": a.explication, "cas_retires": a.cas_retires, "tables": tables, "refus": issues}
        out.write_text(json.dumps(done, ensure_ascii=False, indent=1), encoding="utf-8")  # écrit fiche par fiche
        print(f"{lesson} {fid} : {len(n_forms)} formes, {len(a.cas_retires)} cas retirés, refus : {issues or 'aucun'} "
              f"(cumul {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $)", flush=True)
    print(f"{len(todo)} fiches ; estimation : {est_in} jetons en entrée, {est_out} en sortie, "
          f"{est_in * PRICE_IN + est_out * PRICE_OUT:.2f} $")
    if not dry:
        print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1:])
