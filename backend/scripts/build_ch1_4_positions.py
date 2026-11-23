"""Les éléments des chapitres 1 à 4 rattachés à leur phrase simple, avec la position des mots de chaque rôle (cf.
demande explicite du user, 2026-11-22 : étape 1 de l'alignement sur le chapitre 0), par le code, sans appel.

Les relevés, faits sur les phrases du cours, sont rattachés aux phrases simples de data/ch1_4_sentences.json (la phrase
simple qui contient les mots de l'occurrence ; une question : celle qu'elle interroge) :
- conjugaison (data/ch1_conjugations.json, data/ch2_4_conjugations.json ; les modaux, verbes hors base et participes
  sont laissés : ils ne sont pas des éléments de conjugaison) : verbe conjugué + sujet ;
- préposition déclinée et pronom objet (data/ch1_declensions.json, data/ch2_4_declensions.json ; seulement les bases
  qui ont une fiche de déclinaison, data/declension_cards.json) : forme + mot associé, ou forme + verbe complété ;
- vocabulaire mot et verbe + préposition (data/ch1_4_vocab_elements.json) : le mot ; le verbe + la préposition ;
- interrogatif (data/ch1_4_questions.json) : les mots cibles de la question ;
- concept (data/ch1_4_concepts.json) : repris tels quels, Sol a déjà donné les positions.
Les positions sont placées par scripts.element_positions.place, comme au chapitre 0 ; la préposition ou la conjonction
collée est séparée du reste du mot (cf. demande explicite du user) : un mot de vocabulaire est cherché sans ses
lettres collées (לקבלה → קבלה). Un mot répété que le code ne sait pas placer reste « a_placer », pour Sol.
Conjugaison (étape 2, cf. demande explicite du user, 2026-11-23) : l'élément est la fiche binyan × temps
(conjugaison:<binyan>:<temps>, fiche recap:<binyan>:<temps> ; conjugaison:imperatif pour tous les binyans) ; un
passif (pual, houfal) prend le binyan passif ; la traduction de l'infinitif vient de
item_verbe.json (OUTSIDE pour les trois verbes actifs hors base dont le cours emploie le passif).

Écrit data/ch1_4_positions.json : {identifiant de phrase simple: {"lesson", "he", "fr", "tokens", "occurrences":
[{"element", …, "roles": {rôle: [référence]}, ["a_placer": {rôle: [mots]}]}]}} ; aucun autre fichier n'est
modifié.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.build_ch1_4_positions
"""

import json
import re
import sys
from collections import Counter

from app.config import DATA_DIR
from scripts.build_element_data import expand, preposition_part
from scripts.build_revision_phrase_elements import BINYANS
from scripts.element_positions import candidates, place, tokens

SENTENCES = DATA_DIR / "ch1_4_sentences.json"
CONJUGATIONS = [DATA_DIR / "ch1_conjugations.json", DATA_DIR / "ch2_4_conjugations.json"]
DECLENSIONS = [DATA_DIR / "ch1_declensions.json", DATA_DIR / "ch2_4_declensions.json"]
DECLENSION_CARDS = DATA_DIR / "declension_cards.json"
VOCABULARY = DATA_DIR / "ch1_4_vocab_elements.json"
QUESTIONS = DATA_DIR / "ch1_4_questions.json"
CONCEPTS = DATA_DIR / "ch1_4_concepts.json"
OUTPUT = DATA_DIR / "ch1_4_positions.json"
KEPT_CONJUGATIONS = ("ok", "passif", "table")
VERBS = DATA_DIR / "item_verbe.json"
# Les verbes actifs hors base dont le cours emploie le passif (gardés, cf. demande explicite du user) : racine, binyan
# actif, traduction.
OUTSIDE = {"להפתיע": ("פ-ת-ע", "הפעיל", "surprendre"), "להקיף": ("נ-ק-ף", "הפעיל", "entourer"),
           "להכריז": ("כ-ר-ז", "הפעיל", "déclarer")}
ATTACHED = "ובלמכש"
VAV_WORDS = ("וילון", "ורוד", "ורד", "ויכוח", "ותיק", "ועד")  # des mots du cours qui commencent par ו
QUOTE = re.compile(r"(?<![א-ת])[\"״“”]|[\"״“”](?![א-ת])")


def load(paths) -> dict:
    result = {}
    for path in paths:
        result.update(json.loads(path.read_text(encoding="utf-8")))
    return result


def bare_word(surface: str, base: str) -> str:
    """Le mot sans ses lettres collées (ו, ב, ל, מ, כ, ש), d'après sa forme de base : לקבלה → קבלה, ובבית → בית ;
    l'article ה reste."""
    start = base[:2]
    word = surface
    while len(word) > 2 and word[0] in ATTACHED and not word.startswith((start, "ה" + start)):
        rest = word[1:]
        if not any(rest[k:].startswith((start, "ה" + start)) for k in range(0, 3)):
            break
        word = rest
    return word


def clean(specs: list[str]) -> list[str]:
    """Les mots cherchés sans guillemets de citation, barres obliques ni traits d'union (״מת״ → מת, לך/לך → לך לך) ;
    le guillemet d'un sigle (מנכ"ל) reste."""
    return [" ".join(QUOTE.sub(" ", re.sub(r"[/\-–]", " ", s)).split()) for s in specs if s]


def contains(sentence: str, form: str) -> bool:
    """La phrase contient la forme (mots de scripts.element_positions.tokens, sans les guillemets d'une citation ;
    lettres collées admises, comme candidates())."""
    words = tokens(sentence)
    return any(candidates(words, spec) for spec in expand(words, clean([form]))) if form.strip() else True


def conjugation(v: dict, verbs: dict) -> dict:
    """L'élément de conjugaison du verbe conjugué, son binyan et la traduction de son infinitif. User (2026-11-23) :
    un élément par fiche binyan × temps (data/conjugation_summaries_ch2_4.json), une seule pour l'impératif."""
    infinitive, tense = v["infinitif"], v["temps"]
    entry = verbs.get(infinitive) or dict(zip(("racine", "binyan", "traduction"), OUTSIDE[infinitive]))
    binyan, translation = entry["binyan"], entry["traduction"]
    binyan = v.get("passif") or BINYANS[binyan]
    element = "conjugaison:imperatif" if tense == "imperatif" else f"conjugaison:{binyan}:{tense}"
    return {"element": element, "fiche": element.replace("conjugaison:", "recap:"), "binyan": binyan,
            "traduction": translation}


def occurrences_of(pid: str, data: dict) -> list[dict]:
    """Les occurrences relevées dans la phrase du cours, avec les mots de chaque rôle (« _veut ») et les mots qui la
    situent dans une phrase simple (« _ancre »)."""
    found = []
    for v in data["conjugations"].get(pid, {}).get("verbes", []):
        if v["controle"] not in KEPT_CONJUGATIONS:
            continue
        subject = v["sujet"] if v["sujet"] not in ("", "implicite", "impersonnel") else ""
        found.append({**conjugation(v, data["verbs"]), "forme": v["forme"], "infinitif": v["infinitif"],
                      "temps": v["temps"],
                      "sujet": v["sujet"], "pronom": v["personne"], "genre": v["genre"], "nombre": v["nombre"],
                      **({"passif": v["passif"]} if v.get("passif") else {}),
                      "_veut": {"verbe": [v["forme"]], "sujet": [subject] if subject else []}, "_ancre": [v["forme"]]})
    for f in data["declensions"].get(pid, {}).get("formes", []):
        if f["base"] not in data["bases"] or f["emploi"] not in ("preposition", "pronom_objet"):
            continue
        form = f"על {f['forme']}" if f["base"] == "על יד" else f["forme"]
        linked = f["mot_associe"] if f["emploi"] == "preposition" else f["verbe"]
        role = "mot_associe" if f["emploi"] == "preposition" else "verbe"
        extra = ({"mot_associe": f["mot_associe"]} if f["emploi"] == "preposition" else
                 {"verbe": f["verbe"], "infinitif_pronom": f["infinitif_pronom"], "traduction": f["traduction"]})
        found.append({"element": f"{f['emploi']}:{f['base']}", "pronom": f["pronom"], "genre": f["genre"],
                      "nombre": f["nombre"], **extra, "forme": form,
                      "_veut": {"forme": [form], role: [linked] if linked else []},
                      "_ancre": [form, linked] if linked else [form]})
    for o in data["vocabulary"].get(pid, []):
        element = o["element"]
        if element.startswith("mot:"):
            word = bare_word(o["surface"], element.removeprefix("mot:"))
            found.append({"element": element, "forme": word, "_veut": {"forme": [word]}, "_ancre": [word]})
        else:
            preposition = element.split()[-1]
            spec = preposition_part(preposition, o["preposition_surface"]) if o["preposition_surface"] else ""
            found.append({"element": element, "forme": f"{o['surface']} … {o['preposition_surface']}".strip(" …"),
                          "_veut": {"preposition": [spec] if spec else [], "verbe": [o["surface"]]},
                          "_ancre": [o["surface"]] + ([o["preposition_surface"]] if spec else [])})
    for u in data["questions"].get(pid, []):
        for q in u["questions"]:
            form = " ".join(q["interrogatif"].split())
            found.append({"element": q["element"], "question": q["question"], "traduction": q["traduction"],
                          "cible": q["cible"], "cible_fr": q["cible_fr"], "indice": q["hint"], "forme": form,
                          "_veut": {"cible": q["cible"]}, "_ancre": q["cible"], "_texte": u["text"]})
    return found


def home(parts: list[tuple[str, dict]], o: dict, seen: Counter) -> str:
    """La phrase simple de l'occurrence : celle qui contient tous ses mots ; une question, celle dont elle vient."""
    if "_texte" in o:
        text = " ".join(o["_texte"].split())
        match = [sid for sid, s in parts if " ".join(s["he"].split()) in text or text in " ".join(s["he"].split())]
        if match:
            return match[0]
    inside = [sid for sid, s in parts if all(contains(s["he"], a) for a in o["_ancre"])] or [
        sid for sid, s in parts if contains(s["he"], o["_ancre"][0])]  # le mot lié peut être dans la phrase d'avant
    key = (o["element"], tuple(o["_ancre"]))
    if not inside:
        return ""  # ses mots ne sont dans aucune phrase simple (le nom d'un locuteur retiré)
    choice = inside[min(seen[key], len(inside) - 1)]
    seen[key] += 1
    return choice


def loose(words: list[str], spec: str) -> list[list]:
    """Tous les emplacements d'un mot, avec ou sans lettres collées, dans l'ordre de la phrase."""
    found = candidates(words, spec) + [[[i, len(w) - len(spec), len(w)]] for i, w in enumerate(words)
                                       if w != spec and w.endswith(spec) and 0 < len(w) - len(spec) <= 3 and
                                       all(c in ATTACHED + "ה" for c in w[:-len(spec)])]
    unique = {json.dumps(c): c for c in found}
    return sorted(unique.values(), key=lambda c: c[0] if isinstance(c[0], int) else c[0][0])


def positioned(s: dict) -> Counter:
    """Place les rôles des occurrences de la phrase simple (comme scripts.build_element_data au chapitre 0)."""
    words = tokens(s["he"])
    s["tokens"] = words
    wanted = [{role: expand(words, clean(specs)) for role, specs in o.pop("_veut").items()}
              for o in s["occurrences"]]
    # Un mot lié (mot associé, verbe complété, sujet) relevé avec sa lettre collée prend la forme sans elle quand un
    # autre relevé de la phrase la donne (לנינים → נינים, ולבשו → לבשו) : la préposition reste à part.
    forms = {w[0] for o, want in zip(s["occurrences"], wanted) for role, w in want.items()
             if role in ("forme", "verbe") and len(w) == 1 and " " not in w[0] and "|" not in w[0]}
    for want in wanted:
        for role in ("mot_associe", "verbe", "sujet"):
            if role in want:
                want[role] = [next((f for f in forms if spec != f and spec.endswith(f) and 0 < len(spec) - len(f) <= 2
                                    and all(c in ATTACHED for c in spec[:-len(f)])), spec) for spec in want[role]]
    status, seen_rank = Counter(), Counter()
    for o, want in zip(s["occurrences"], wanted):
        name = o["element"]
        ranks = {}
        for role, specs in want.items():
            for spec in set(specs):
                same = sum(1 for x, w in zip(s["occurrences"], wanted)
                           if x["element"] == name and spec in w.get(role, []))
                ranks[(role, spec)] = (seen_rank[(name, role, spec)], same)
                seen_rank[(name, role, spec)] += 1
        placed, pending = place(words, want, ranks)
        if name.startswith("mot:") and pending:  # un mot répété : les copies dans l'ordre des occurrences
            spec = pending["forme"][0]
            found = loose(words, spec)
            if found:
                rank, same = ranks[("forme", spec)]
                placed["forme"] = found[rank % len(found)]
                pending = {}
        # Le ו de liaison reste à part (טלי ושירה → שירה), sauf dans un mot qui commence par ו (וילונות).
        o["roles"] = {role: [[r, 1, len(words[r])] if isinstance(r, int) and words[r].startswith("ו") and
                             len(words[r]) > 3 and not words[r].startswith(VAV_WORDS) else r for r in placed[role]]
                      for role in want if placed.get(role)}
        if pending:
            o["a_placer"] = pending
        status[(name.split(":")[0], "à placer" if pending else "placé")] += 1
    return status


def main() -> None:
    sentences = json.loads(SENTENCES.read_text(encoding="utf-8"))["phrases"]
    concepts = json.loads(CONCEPTS.read_text(encoding="utf-8"))["phrases"]
    data = {"conjugations": load(CONJUGATIONS), "declensions": load(DECLENSIONS),
            "bases": {c["base"] for c in json.loads(DECLENSION_CARDS.read_text(encoding="utf-8")).values()},
            "vocabulary": json.loads(VOCABULARY.read_text(encoding="utf-8"))["phrases"],
            "questions": json.loads(QUESTIONS.read_text(encoding="utf-8")),
            "verbs": json.loads(VERBS.read_text(encoding="utf-8"))}
    by_origin: dict[str, list] = {}
    for sid, s in sentences.items():
        by_origin.setdefault(s.get("origine", sid), []).append(sid)
    result, status, dropped = {}, Counter(), Counter()
    for pid, sids in by_origin.items():
        parts = [(sid, {"lesson": sentences[sid]["lesson"], "he": sentences[sid]["he"], "fr": sentences[sid]["fr"],
                        **({"locuteur": sentences[sid]["locuteur"]} if "locuteur" in sentences[sid] else {}),
                        "occurrences": []}) for sid in sids]
        by_sid = dict(parts)
        seen: Counter = Counter()
        for o in occurrences_of(pid, data):
            target = home(parts, o, seen) if len(sids) > 1 or "_texte" not in o else sids[0]
            if not target:
                dropped[o["element"]] += 1
                continue
            o.pop("_ancre")
            o.pop("_texte", None)
            by_sid[target]["occurrences"].append(o)
        for sid, s in parts:
            status += positioned(s)
            s["occurrences"] += [dict(c) for c in concepts.get(sid, {}).get("concepts", [])]
            result[sid] = s
    OUTPUT.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    for kind in sorted({k for k, _ in status}):
        print(f"{kind} : {status[(kind, 'placé')]} placées, {status[(kind, 'à placer')]} à placer")
    print(f"hors phrase (nom de locuteur retiré) : {sum(dropped.values())} : " +
          ", ".join(f"{k} ×{n}" for k, n in dropped.most_common()))
    concept_total = sum(len(s["occurrences"]) for s in result.values()) - sum(status.values())
    print(f"concepts repris : {concept_total} ; {len(result)} phrases simples, "
          f"{sum(1 for s in result.values() if not s['occurrences'])} sans occurrence → {OUTPUT.name}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
