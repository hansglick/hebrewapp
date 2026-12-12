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
items = [[] for _ in L]
for e in sorted(first, key=lambda e: (first[e], EL[e][1], e)):
    items[first[e]].append([EL[e][1], EL[e][3]])
data = json.dumps({"lessons": L, "items": items}, ensure_ascii=False, separators=(",", ":"))
html = open(sys.argv[2], encoding="utf-8").read().replace("__DATA__", data.replace("</", "<\\/"))
open(sys.argv[3], "w", encoding="utf-8").write(html)
print(f"{len(first)} éléments sur {len(L)} leçons, {sum(1 for i in items if not i)} leçons sans nouveauté")
