"""Données de la carte de couverture (user, 2026-12-09) : chaque phrase du cours (ordre chronologique) reliée aux
éléments grammaticaux des fiches vidéos qu'elle fait réviser (concept, conjugaison, déclinaison, interrogatif).
Usage : couverture_data.py <sortie.json>. Index : chapitre.leçon.rang (ex. 0.5.11 = 11e phrase de la leçon 0.05)."""
import json
import re
import sys

DATA = "C:/projets/hebrew-app/backend/data/"
S = json.load(open(DATA + "sentence_data_ch0_4.json", encoding="utf-8"))
E = json.load(open(DATA + "elements_ch0_4.json", encoding="utf-8"))
CREA = {p["id"] for ps in json.load(open(DATA + "creation_phrases_ch0_4.json", encoding="utf-8")).values() for p in ps}
TYPES = ["concept", "conjugaison", "declinaison", "interrogatif"]
BINYAN = {"paal": "pa'al", "piel": "pi'el", "pual": "pu'al", "hifil": "hif'il", "houfal": "huf'al",
          "hitpael": "hitpa'el", "nifal": "nif'al"}
TEMPS = {"present": "présent", "passe": "passé", "futur": "futur", "imperatif": "impératif", "infinitif": "infinitif"}


def lkey(l):
    c, n = l.split(".")
    return int(c), int(n)


def skey(sid):
    l, r = sid.split(":")
    return (lkey(l), *[int(x) for x in re.findall(r"\d+", r)])


def label(l, k):
    c, n = lkey(l)
    return f"{c}.{n}.{k}"


def name(e):
    t = e["type"]
    if t == "concept":
        return e.get("libelle", "")
    if t == "conjugaison":
        b = BINYAN.get(e.get("binyan"), e.get("binyan") or "")
        return " · ".join(x for x in [b, TEMPS.get(e.get("temps"), e.get("temps", "")), e.get("moule", "")] if x)
    if t == "declinaison":
        return f"{e['base']} ({e.get('fr', '')})"
    return f"{e.get('he', '')} ({e.get('fr', '')})"


els = sorted(((k, e) for k, e in E.items() if e.get("fiche") and e["type"] in TYPES),
             key=lambda x: (lkey(x[1]["level"]), TYPES.index(x[1]["type"]), x[0]))
lessons = sorted({s["lesson"] for s in S.values()} | {e["level"] for _, e in els}, key=lkey)
li = {l: i for i, l in enumerate(lessons)}
eidx, rank, EL = {}, {}, []
for k, e in els:
    rank[e["level"]] = rank.get(e["level"], 0) + 1
    eidx[k] = len(EL)
    EL.append([label(e["level"], rank[e["level"]]), TYPES.index(e["type"]), li[e["level"]], name(e), e["fiche"]])
rank, SL = {}, []
for sid in sorted(S, key=skey):
    s = S[sid]
    rank[s["lesson"]] = rank.get(s["lesson"], 0) + 1
    ids = sorted({eidx[o["element"]] for o in s["occurrences"] if o["element"] in eidx})
    SL.append([label(s["lesson"], rank[s["lesson"]]), li[s["lesson"]], int(sid in CREA), s["he"], s["fr"], ids])
out = {"lessons": lessons, "types": TYPES, "elements": EL, "sentences": SL}
json.dump(out, open(sys.argv[1], "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
print(f"{len(SL)} phrases, {len(EL)} éléments, {sum(len(s[5]) for s in SL)} liens, {len(lessons)} leçons")
