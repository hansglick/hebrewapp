"""Fiche vidéo « interrogatif » : 3 parties → 9 familles (user, 2026-12-12) — qui, quoi, où, quel, comment, quand,
pourquoi, combien, combien de temps. Les lignes des tables, remarques, exceptions, post-it, exemples et schémas des
3 parties actuelles sont répartis par famille ; chaque élément interrogatif reçoit « partie » (rang de sa famille).
Usage : split_interrogatifs.py [--dry] ; écrit fiches_video_ch0_4.json et elements_ch0_4.json, et remplace les parties
dans les données embarquées de livecoach/artifacts/fiches_app.html."""
import json
import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
DATA = Path(__file__).resolve().parent.parent / "data"
APP = Path("C:/projets/livecoach/artifacts/fiches_app.html")

# (nom, lignes de la table « Les mots interrogatifs », lignes de la table « Avec une préposition »)
FAMILLES = [
    ("qui ?", ["מי"], ["למי", "את מי", "עם מי", "ממי", "אל מי", "על יד מי", "אצל מי", "על שם מי", "על מי", "במי"]),
    ("quoi ?", ["מה", "מהו / מהי / מהם / מהן"], ["על מה", "במה", "עם מה", "ממה"]),
    ("où ?", ["איפה", "לאן", "מאיפה"], ["עד לאן", "עד איפה"]),
    ("quel ?", ["איזה / איזו / אילו"], ["באיזה / באיזו / באילו", "לאיזה / לאיזו", "מאיזה / מאיזו / מאילו",
                                        "עם איזה / עם אילו", "על איזה / על איזו", "על יד איזה", "אחרי איזה"]),
    ("comment ?", ["איך"], []),
    ("quand ?", ["מתי"], ["ממתי", "עד מתי", "למתי"]),
    ("pourquoi ?", ["למה"], []),
    ("combien ?", ["כמה"], ["בן כמה / בת כמה / בני כמה", "בכמה", "לכמה", "עד כמה"]),
    ("combien de temps ?", [], ["לפני כמה", "אחרי כמה", "בעוד כמה", "בתוך כמה"]),
]
# Remarques, exceptions et post-it par intitulé ; une exception peut aller dans deux familles.
NOTES = {
    "Demander quand": ["quand ?"], "Pourquoi et parce que": ["pourquoi ?"],
    "Depuis quand, jusqu’à quand, pour quand": ["quand ?"], "Demander l’âge": ["combien ?"],
    "Demander une durée": ["combien de temps ?"], "Les formes écrites de « quel est ? »": ["quoi ?"],
    "Le secteur d’activité avec במה": ["quoi ?"], "Préciser « combien »": ["combien ?"],
    "Identifier une chose ou des personnes": ["qui ?", "quoi ?"], "Dire « quand, lorsque »": ["quand ?"],
}
PREMIER_MOT = {"מי": "qui ?", "מה": "quoi ?", "איפה": "où ?", "מאיפה": "où ?", "לאן": "où ?"}


def split(fiche: dict) -> list[dict]:
    old = fiche["parties"]
    assert len(old) == 3, "la fiche a déjà été redécoupée"
    rows = {}
    tables = {}
    for p in old:
        for t in p["regle"]["tables"]:
            tables.setdefault(t["titre"], {k: v for k, v in t.items() if k != "personnes"})
            for r in t["personnes"]:
                rows.setdefault((t["titre"], r["ligne"]), []).append(r)
    pick = {name: {k: [] for k in ("remarques", "exceptions", "postits", "exemples", "schemas")} for name, *_ in FAMILLES}
    for p in old:
        for k in ("remarques", "exceptions", "postits"):
            for x in p[k]:
                for name in NOTES[x["intitule"]]:
                    pick[name][k].append(x)
        for x in p["exemples"]:
            pick[PREMIER_MOT[x["he"].split()[0]]]["exemples"].append(x)
        for x in p["schemas"]:
            pick[PREMIER_MOT[x["titre"].split(" :")[0]]]["schemas"].append(x)
    used, parts = set(), []
    t_mots, t_prep = "Les mots interrogatifs", "Avec une préposition"
    for rang, (name, mots, preps) in enumerate(FAMILLES, 1):
        tabs = []
        for titre, lignes in ((t_mots, mots), (t_prep, preps)):
            if lignes:
                used.update((titre, l) for l in lignes)
                tabs.append({**tables[titre], "personnes": [r for l in lignes for r in rows[(titre, l)]]})
        heads = [l.split(" / ")[0] for l in (mots or preps)]
        parts.append({
            "titre": f"Les mots interrogatifs ({rang}/{len(FAMILLES)}) : {name} — {', '.join(heads)}",
            "lecons": old[0]["lecons"],
            "regle": {**old[0]["regle"], "tables": tabs},
            "moules": [], **pick[name], "refus": [],
            "serie": {"rang": rang, "total": len(FAMILLES)},
        })
    missing = set(rows) - used
    assert not missing, f"lignes non réparties : {missing}"
    return parts


def famille_of(he: str) -> int:
    for rang, (_, mots, preps) in enumerate(FAMILLES, 1):
        if any(he in l.split(" / ") for l in mots + preps):
            return rang
    raise KeyError(he)


if __name__ == "__main__":
    F = json.loads((DATA / "fiches_video_ch0_4.json").read_text(encoding="utf-8"))
    E = json.loads((DATA / "elements_ch0_4.json").read_text(encoding="utf-8"))
    parts = split(F["interrogatif"])
    fam = {k: famille_of(e["he"]) for k, e in E.items() if e.get("type") == "interrogatif"}
    for p in parts:
        n = sum(len(t["personnes"]) // 3 for t in p["regle"]["tables"])
        print(f"{p['titre']} : {n} lignes, {len(p['remarques'])} rem., {len(p['exceptions'])} exc., "
              f"{len(p['postits'])} post-it, {len(p['exemples'])} ex., {len(p['schemas'])} schémas, "
              f"{sum(1 for v in fam.values() if v == p['serie']['rang'])} éléments")
    if "--dry" in sys.argv:
        sys.exit()
    F["interrogatif"]["parties"] = parts
    for k, v in fam.items():
        E[k]["partie"] = v
    (DATA / "fiches_video_ch0_4.json").write_text(json.dumps(F, ensure_ascii=False, indent=1), encoding="utf-8")
    (DATA / "elements_ch0_4.json").write_text(json.dumps(E, ensure_ascii=False, indent=1), encoding="utf-8")
    html = APP.read_text(encoding="utf-8")
    m = re.search(r'(<script id="data" type="application/json">)(.*?)(</script>)', html, re.S)
    d = json.loads(m.group(2))
    olds = [i for i, v in enumerate(d["versions"]) if v["id"] == "interrogatif" and v.get("fusion")]
    tpl = d["versions"][olds[0]]
    news = [{**tpl, "fiche": p} for p in parts]
    d["versions"] = d["versions"][:olds[0]] + news + d["versions"][olds[-1] + 1:]
    blob = json.dumps(d, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    APP.write_text(html[:m.start(2)] + blob + html[m.end(2):], encoding="utf-8")
    print(f"fiches_app : {len(olds)} parties remplacées par {len(news)}")
