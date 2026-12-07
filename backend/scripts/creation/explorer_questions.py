"""Explorateur des questions de jeu de rôle (user, 2026-12-07) : l'explorateur des phrases (explorer_ch0_4_vf.html,
mêmes tuiles, mêmes fiches vidéo) avec, à la place des phrases du cours, les questions étiquetées par
tag_questions.py (questions_tags.json). La leçon d'une question est celle de sa phrase de référence ; la traduction
est suivie de la phrase de référence. Usage : explorer_questions.py <explorer_ch0_4_vf.html> <sortie.html>"""
import json
import sys

DATA = "C:/projets/hebrew-app/backend/data/"
E = json.load(open(DATA + "elements_ch0_4.json", encoding="utf-8"))
F = json.load(open(DATA + "fiches_video_ch0_4.json", encoding="utf-8"))
T = json.load(open("questions_tags.json", encoding="utf-8"))
elements = dict(E)
for s in T.values():
    for o in s["occurrences"]:
        k = o["element"]
        if k not in elements:  # moule jamais vu dans le cours, ou verbe sans moule relevé
            fiche = k.rsplit(":", 1)[0]
            ref = next(e for kk, e in E.items() if kk.startswith(fiche + ":"))
            elements[k] = {**ref, "level": o["niveau"], "moule": o.get("moule", ""), "reference": False,
                           "verbes": [o.get("infinitif", "")]}
sentences = [{"id": sid, "lesson": s["lesson"], "he": s["he"],
              "fr": f"{s['fr']}  —  réponse : {s['reponse']} ({s['reponse_fr']})", "tokens": s["tokens"],
              "occurrences": [{k: v for k, v in o.items() if k != "niveau"} for o in s["occurrences"]]}
             for sid, s in T.items()]
used = {o["element"] for s in sentences for o in s["occurrences"]}
data = {"elements": {k: e for k, e in elements.items() if k in used}, "sentences": sentences, "fiches": F}
payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", r"<\/")
lines = open(sys.argv[1], encoding="utf-8").read().split("\n")
i = next(k for k, l in enumerate(lines) if l.startswith('<script id="data"'))
lines[i] = f'<script id="data" type="application/json">{payload}</script>'
html = "\n".join(lines)
html = html.replace("<title>Explorateur des phrases</title>", "<title>Explorateur des questions</title>", 1)
html = html.replace("<h1>Explorateur des phrases des chapitres 0 à 4</h1>",
                    "<h1>Explorateur des questions de jeu de rôle</h1>", 1)
open(sys.argv[2], "w", encoding="utf-8").write(html)
print(len(sentences), "questions,", len(used), "éléments")
