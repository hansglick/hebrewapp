"""Sélection des phrases des exercices de création (user, 2026-12-06) : par chapitre, N affirmations (pas de « ? »,
sans doublon) qui couvrent le plus d'éléments grammaticaux (concept, conjugaison, déclinaison) de ce chapitre.
Glouton à rendement décroissant : une phrase rapporte, pour chaque élément du chapitre qu'elle contient, 1 / (1 + nombre
de phrases déjà retenues qui l'ont) ; d'abord tout couvrir, ensuite répartir les répétitions. À égalité : plus
d'éléments grammaticaux en tout (tous chapitres), puis phrase plus courte.
Seulement les phrases jugées naturelles par Sol (tri_naturel.json, sol_tri_naturel.py, user 2026-12-06).
Option --toutes (user, 2026-12-07) : les phrases déjà retenues restent, dans le même ordre, et toutes les autres
phrases naturelles du chapitre sont ajoutées à la suite (même ordre glouton).
Résultat : hebrew-app/backend/data/creation_phrases_ch0_4.json."""
import json
import sys
from collections import Counter

from nettoyage import NETTOYAGE

sys.stdout.reconfigure(encoding="utf-8")
DATA = "C:/projets/hebrew-app/backend/data/"
S = json.load(open(DATA + "sentence_data_ch0_4.json", encoding="utf-8"))
E = json.load(open(DATA + "elements_ch0_4.json", encoding="utf-8"))
T = json.load(open("tri_naturel.json", encoding="utf-8"))
G = ("concept", "conjugaison", "declinaison")
N = {"0": 200, "1": 300, "2": 300, "3": 100, "4": 100}
TOUTES = "--toutes" in sys.argv
OLD = json.load(open(DATA + "creation_phrases_ch0_4.json", encoding="utf-8")) if TOUTES else {}
out = {}
for ch, n in N.items():
    els = {k for k, v in E.items() if v["type"] in G and v["level"].split(".")[0] == ch}
    seen, cand = set(), {}
    for i, s in S.items():
        if s["lesson"].split(".")[0] != ch or "?" in s["he"] or s["he"] in seen \
                or not T.get(i, {}).get("naturelle"):
            continue
        seen.add(s["he"])
        allg = {o["element"] for o in s["occurrences"] if o["element"].split(":")[0] in G}
        cand[i] = (allg & els, len(allg))
    count = Counter()
    picked = [p["id"] for p in OLD.get(ch, []) if p["id"] in cand]
    for i in picked:
        count.update(cand[i][0])
        del cand[i]
    n = len(picked) + len(cand) if TOUTES else min(n, len(cand))
    while len(picked) < n:
        i = max(cand, key=lambda i: (sum(1 / (1 + count[e]) for e in cand[i][0]), cand[i][1], -len(S[i]["tokens"])))
        picked.append(i)
        count.update(cand[i][0])
        del cand[i]
    covered = [e for e in els if count[e]]
    print(f"chapitre {ch} : {len(picked)} phrases sur {len(picked) + len(cand)}, éléments couverts {len(covered)}/{len(els)}, "
          f"répétitions min {min(count[e] for e in els)} / médiane {sorted(count[e] for e in els)[len(els) // 2]}, "
          f"phrases sans élément du chapitre {sum(1 for i in picked if not (set(o['element'] for o in S[i]['occurrences']) & els))}")
    out[ch] = []
    old = {p["id"]: p for p in OLD.get(ch, [])}
    for i in picked:
        if i in old:
            out[ch].append(old[i])
            continue
        he, fr, masque = NETTOYAGE.get(i, (S[i]["he"], S[i]["fr"], []))
        out[ch].append({"id": i, "lesson": S[i]["lesson"], "he": he, "fr": fr, "masque": masque,
                        "elements": sorted({o["element"] for o in S[i]["occurrences"]} & els)})
json.dump(out, open(DATA + "creation_phrases_ch0_4.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
