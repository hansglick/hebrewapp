"""Page « Nouveautés par leçon » (user, 2026-12-12) : pour chacune des 159 leçons, les éléments grammaticaux des fiches
vidéos (concept, moule de conjugaison, déclinaison, interrogatif ; pas le vocabulaire) qui apparaissent pour la première
fois dans une phrase. Usage : nouveautes_page.py <data.json de couverture_data.py> <template.html> <sortie.html>."""
import json
import sys

D = json.load(open(sys.argv[1], encoding="utf-8"))
L, EL = D["lessons"], D["elements"]
first = {}
for s in D["sentences"]:
    for e in s[5]:
        first[e] = min(first.get(e, 10 ** 6), s[1])
# Les mots interrogatifs comptent par famille (9 parties de la fiche, user 2026-12-12) : une nouveauté à la première
# apparition d'un mot de la famille.
DATA = "C:/projets/hebrew-app/backend/data/"
E = json.load(open(DATA + "elements_ch0_4.json", encoding="utf-8"))
parts = json.load(open(DATA + "fiches_video_ch0_4.json", encoding="utf-8"))["interrogatif"]["parties"]
fam_of = {e["he"]: e["partie"] for e in E.values() if e.get("type") == "interrogatif"}
items = [[] for _ in L]
fam = {}
for e in sorted(first, key=lambda e: (first[e], EL[e][1], e)):
    if EL[e][1] == 3:
        fam.setdefault(fam_of[EL[e][3].split(" (")[0]], []).append(e)
    else:
        items[first[e]].append([EL[e][1], EL[e][3]])
for p, es in sorted(fam.items()):
    name = parts[p - 1]["titre"].split(" : ", 1)[1]
    items[min(first[e] for e in es)].append([3, f"{name} (famille de {len(es)} mot{'s' if len(es) > 1 else ''})"])
data = json.dumps({"lessons": L, "items": items}, ensure_ascii=False, separators=(",", ":"))
html = open(sys.argv[2], encoding="utf-8").read().replace("__DATA__", data.replace("</", "<\\/"))
open(sys.argv[3], "w", encoding="utf-8").write(html)
print(f"{sum(map(len, items))} nouveautés sur {len(L)} leçons, {sum(1 for i in items if not i)} leçons sans nouveauté")
