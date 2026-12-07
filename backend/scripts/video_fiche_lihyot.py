"""Deux fiches dédiées au verbe להיות (être), au passé et au futur, demande explicite du user, 2026-11-28 : le verbe
est trop important pour n'apparaître qu'en exception du passé du פעל ou en remarque de son futur.
Composées à la main au format des fiches de conjugaison : règle d'un paragraphe (trois phrases au plus) sans exemples,
table de référence (formes de data/item_verbe.json, avec nikkoud et prononciation), remarques et exceptions reprises
des fiches qui en parlaient déjà, chacune avec un exemple du cours, recopié tel quel depuis fiches_fusionnees.json.
Relancer le script remplace les deux fiches.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.video_fiche_lihyot
"""

import json
import sys

from scripts.video_fiche_merge import OUT

LINES = [("אני", "je", None), ("אתה", "tu", 0), ("את", "tu", 1), ("הוא", "il / elle", 0), ("היא", "il / elle", 1),
         ("אנחנו", "nous", None), ("אתם", "vous", 0), ("אתן", "vous", 1), ("הם/הן", "ils / elles", None)]
# (préfixe, base, terminaison, prononciation), dans l'ordre de LINES
PAST = [("", "הָיִי", "תִי", "hayiti"), ("", "הָיִי", "תָ", "hayita"), ("", "הָיִי", "ת", "hayit"),
        ("", "הָיָה", "", "haya"), ("", "הָיְ", "תָה", "hayta"), ("", "הָיִי", "נוּ", "hayinu"),
        ("", "הֱיִי", "תֶם", "heyitem"), ("", "הֱיִי", "תֶן", "heyiten"), ("", "הָי", "וּ", "hayu")]
FUTURE = [("אֶ", "הְיֶה", "", "ehye"), ("תִּ", "הְיֶה", "", "tihye"), ("תִּ", "הְיִ", "י", "tihyi"),
          ("יִ", "הְיֶה", "", "yihye"), ("תִּ", "הְיֶה", "", "tihye"), ("נִ", "הְיֶה", "", "nihye"),
          ("תִּ", "הְי", "וּ", "tihyu"), ("תִּ", "הְי", "וּ", "tihyu"), ("יִ", "הְי", "וּ", "yihyu")]

PAST_FICHE = {
    "titre": "Être au passé : להיות",
    "lecons": ["1.06"],
    "regle": "Tu utilises להיות au passé pour dire ce que quelqu’un ou quelque chose était, ou où il se trouvait. "
             "Contrairement au présent, où l’hébreu se passe du verbe « être », le passé se conjugue à toutes les "
             "personnes. Tu ajoutes les terminaisons du passé à la base הָיִי, sauf avec הוא, היא et הם/הן, qui ont "
             "leur propre forme.",
    "exemples": ["הייתי רעב", "זאת הייתה דירה נחמדה", "אתמול הם היו אצלי", "אף פעם לא הייתי בישראל"],
    "remarques": [
        ("Il y avait : היה, הייתה, היו",
         "Pour dire « il y avait », tu emploies היה, הייתה ou היו, accordé avec ce qui existait : c’est le passé de "
         "יש.", "היו הרבה אנשים"),
        ("Avoir au passé",
         "Pour dire « j’avais », tu emploies היה suivi de ל et du possesseur : le verbe s’accorde avec la chose "
         "possédée, pas avec le possesseur.", "הייתה לנו מכונית יפה"),
        ("Devoir, pouvoir au passé",
         "Devant צריך, יכול, חייב ou אמור, tu mets להיות au passé pour placer l’obligation, la possibilité ou "
         "l’intention dans le passé.", "הייתי צריך לבשל"),
        ("Le conditionnel avec הייתי",
         "Suivi d’un verbe au présent, להיות au passé forme le conditionnel : « je voudrais », « j’aurais fait ».",
         "הייתי רוצה לגור במדינה אחרת"),
    ],
    "exceptions": [
        ("Distinguer היית et הייתה",
         "Distingue אתה היית et היא הייתה : la forme de « tu » comporte un son « i » qui n’est pas prononcé dans "
         "celle de « elle ».", "איפה היית?"),
        ("Pas de verbe au présent",
         "Au présent, tu n’emploies pas להיות : dis simplement « je suis fatigué » sans verbe. Le verbe n’apparaît "
         "qu’au passé et au futur.", "היא הייתה רווקה"),
    ],
}

FUTURE_FICHE = {
    "titre": "Être au futur : להיות",
    "lecons": ["2.06"],
    "regle": "Tu utilises להיות au futur pour dire ce que quelqu’un ou quelque chose sera. Il se conjugue comme les "
             "verbes du פעל dont la racine se termine par ה : un préfixe de personne devant la base הְיֶה. Devant les "
             "terminaisons י et ו, cette base perd son ה final.",
    "exemples": ["אם אתה לא תלבש בגדים חמים, אתה תהיה חולה", "החדר יהיה מסודר", "תהיה להם דירה",
                 "יהיו לה חיים יפים"],
    "remarques": [
        ("Avoir au futur",
         "Pour dire « j’aurai », tu emploies יהיה, תהיה ou יהיו suivi de ל et du possesseur : le verbe s’accorde avec "
         "la chose possédée, pas avec le possesseur.", "יהיה לי ספר"),
        ("Il y aura",
         "Pour dire « il y aura », tu emploies יהיה, תהיה ou יהיו, accordé avec ce qui existera.",
         "ככל שיהיו יותר אנשים, ככה יהיה יותר שמח"),
        ("Le futur après אם",
         "Pour une condition située dans l’avenir, tu emploies le futur après אם, même si le français utilise le "
         "présent après « si ».", "אם יהיה לי זמן, אני אראה אותך"),
        ("La négation avec לא",
         "Au futur, tu n’emploies plus אין : place simplement לא devant le verbe conjugué.", "לא יהיה לי ספר"),
        ("Avec un participe passif",
         "Suivi d’un participe passif, להיות au futur dit dans quel état sera le sujet.", "אתם תהיו מוזמנים"),
    ],
    "exceptions": [
        ("Une même forme pour אתה et היא",
         "תהיה sert à la fois pour « tu seras » (à un homme) et pour « elle sera » : seul le sujet permet de les "
         "distinguer.", "אתה תהיה מוכן"),
        ("נהיה : « nous serons » ou « devenir »",
         "Sans voyelles, נהיה peut être le futur « nous serons » ou le verbe « devenir » (נִהְיָה, « il est "
         "devenu ») : le contexte tranche.", "הוא נהיה שמן"),
    ],
}


def table(title: str, forms: list) -> dict:
    return {"titre": title, "colonnes": ["masculin", "féminin"],
            "personnes": [{"personne": who, "forme": p + b + t, "prononciation": ph,
                           "decoupage": {"prefixe": p, "base": b, "terminaison": t}, "ligne": line, "colonne": col}
                          for (who, line, col), (p, b, t, ph) in zip(LINES, forms)]}


def build(spec: dict, forms: list, title: str, examples: dict) -> dict:
    ex = lambda he: {k: v for k, v in examples[he].items() if k != "maj"}  # KeyError si l'exemple n'existe pas
    note = lambda x: {"intitule": x[0], "explication": x[1], "origines": [], "exemple": ex(x[2])}
    return {"titre": spec["titre"], "lecons": spec["lecons"],
            "regle": {"explication": spec["regle"], "cas": [], "tables": [table(title, forms)]},
            "moules": [], "exemples": [ex(he) for he in spec["exemples"]],
            "remarques": [note(x) for x in spec["remarques"]], "exceptions": [note(x) for x in spec["exceptions"]],
            "postits": [], "refus": [], "cree_main": True, "regle_courte": [{"main": True}]}


def main() -> None:
    done = json.loads(OUT.read_text(encoding="utf-8"))
    examples = {}

    def walk(x):
        if isinstance(x, dict):
            if isinstance(x.get("he"), str) and x.get("fr") and x["he"] not in examples:
                examples[x["he"]] = x
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    walk({k: v for k, v in done.items() if not k.startswith("conjugaison:lihyot:")})
    done["conjugaison:lihyot:passe"] = build(PAST_FICHE, PAST, "להיות au passé", examples)
    done["conjugaison:lihyot:futur"] = build(FUTURE_FICHE, FUTURE, "להיות au futur", examples)
    OUT.write_text(json.dumps(done, ensure_ascii=False, indent=1), encoding="utf-8")
    print(len(done), "fiches")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
