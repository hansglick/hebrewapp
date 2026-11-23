"""Rattache chaque verbe × temps du relevé des chapitres 2 à 4 (data/ch2_4_conjugations.json) à un moule, d'après les
concepts de conjugaison d'origine que le user a désignés (demande du user, 2026-11-21 : s'appuyer sur ces concepts
plutôt que sur les familles calculées). Sans appel à Sol ; préparation des fiches binyan × temps, qui ne sont pas
écrites ici.

Moules tirés des concepts (leçon entre parenthèses) :
- futur paal : אפעול (2.02, 2.49), אפעל si la 2e ou la 3e lettre est gutturale (2.02), 1re lettre gutturale (2.08),
  ו ou י au milieu (2.04), finale ה (2.06), irréguliers ללכת, לתת, לקחת (2.13, 2.49) ;
- futur piel : régulier (2.14), finale ה (2.16), quadrilitère (2.20) ;
- futur nifal : régulier (2.24), 1re lettre י devenue ו (3.02) ;
- futur hitpael : régulier, 1re lettre sifflante ou ד (2.28, 2.29) ;
- futur hifil : régulier (2.30) ;
- pual, houfal (2.35, 2.36, 2.39, 3.05) et impératif (2.18, 2.49, 4.01) : une fiche chacun, verbes regroupés par
  binyan et par temps ;
- présent et passé : les moules des fiches récapitulatives existantes (data/conjugation_summaries.json).
Un verbe qu'aucun moule tiré des concepts ne décrit est mis « à trancher », avec la particularité de sa racine (celle
qui change les formes de ce binyan à ce temps, scripts.build_revision_phrase_elements.RELEVANT) ; au présent et au
passé, un verbe absent des fiches existantes est « nouveau ».

Seuls les relevés « ok » (forme de la table) et « passif » comptent. Écrit dans data/ch2_4_conjugation_moulds.json :
{"<binyan>:<temps>": {"<moule>": {"concepts": [...], "verbes": {infinitif: occurrences}}}}.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.build_ch2_4_conjugation_moulds
"""

import json
import sys
from collections import Counter, defaultdict

from app.config import DATA_DIR
from scripts.build_revision_phrase_elements import BINYANS, RELEVANT, root_features

RELEVE = DATA_DIR / "ch2_4_conjugations.json"
VERBS = DATA_DIR / "item_verbe.json"
SUMMARIES = DATA_DIR / "conjugation_summaries.json"
OUTPUT = DATA_DIR / "ch2_4_conjugation_moulds.json"
FINALS = str.maketrans("ךםןףץ", "כמנפצ")
GUTTURALS = "אהחע"
IRREGULAR = {"ללכת", "לתת", "לקחת"}
IMPERATIVE_401 = {"ללכת", "לרדת", "לצאת", "להיכנס"}
CONCEPTS = {  # « fiche:moule » → concepts d'origine qui le décrivent (vide : moule décidé par le user)
    "paal:futur:אפעול": ["2.02", "2.49"], "paal:futur:אפעל (gutturale en 2e ou 3e lettre)": ["2.02"],
    "paal:futur:1re lettre gutturale": ["2.08"], "paal:futur:ו ou י au milieu": ["2.04"],
    "paal:futur:finale ה": ["2.06"], "paal:futur:irréguliers": ["2.13", "2.49"],
    "paal:futur:אפעל : exceptions sans gutturale": ["2.49"], "piel:futur:régulier": ["2.14"],
    "piel:futur:finale ה": ["2.16"], "piel:futur:quadrilitère": ["2.20"], "nifal:futur:régulier": ["2.24"],
    "nifal:futur:1re lettre י devenue ו": ["3.02"], "hitpael:futur:régulier": ["2.28"],
    "hitpael:futur:1re lettre sifflante ou ד": ["2.28", "2.29"], "hifil:futur:régulier": ["2.30"],
    "hifil:futur:ו ou י au milieu": ["2.30"], "hifil:futur:1re lettre נ qui tombe": ["2.31"],
}
# לפנות n'est dans la base qu'au piel (« débarrasser ») ; au futur et à l'impératif, sa forme est aussi celle du paal
# « s'adresser à » (אפנה, פנה), qui n'est pas dans la base : ces relevés sont écartés (décision du user, 2026-11-21).
AMBIGUOUS = {"futur": {"לפנות"}, "imperatif": {"לפנות"}}


def letters(root: str) -> list[str]:
    return [c for c in root.translate(FINALS).split("-") if c]


def noted(binyan: str, root: str, covered: set[str]) -> list[str]:
    """Les particularités de la racine qui touchent la prononciation au futur sans changer le moule écrit (gutturales :
    décision du user, 2026-11-21, elles restent dans le moule régulier, avec une remarque)."""
    return [f for f in root_features(root) if f in RELEVANT[binyan]["futur"] and f not in covered]


def future_mould(binyan: str, infinitive: str, verb: dict) -> tuple[str, list[str]]:
    """(moule, remarques). Décisions du user (2026-11-21) : au paal, « la 1re lettre tombe » (racines en י et en נ) et
    « le א muet » deviennent des moules, ללמוד, לרכוב, לישון des exceptions du moule אפעל ; au piel, au hitpael et au
    nifal, les gutturales restent dans le régulier ; au hifil, les gutturales vont au régulier, les racines dont une
    lettre tombe ou change ont chacune leur section."""
    r, table = letters(verb["racine"]), verb["conjugaisons"]["futur"]
    il, je = table["3"]["conjugaison"].translate(FINALS), table["0"]["conjugaison"]
    if binyan == "paal":
        if infinitive in IRREGULAR:
            return "irréguliers", []
        if r[-1] == "ה":
            return "finale ה", []
        if len(r) == 3 and r[1] in "וי":
            return "ו ou י au milieu", []
        if r[0] == "א" and je.startswith("או"):
            return "le א muet (אוכל)", []
        if (r[0] == "נ" and il[1:2] != "נ") or (r[0] == "י" and il[1:2] != "י"):
            return "la 1re lettre tombe (racines en י et en נ)", []
        if r[0] in GUTTURALS:
            return "1re lettre gutturale", []
        if len(il) >= 2 and il[-2] == "ו":
            return "אפעול", []
        if any(c in GUTTURALS for c in r[1:]):
            return "אפעל (gutturale en 2e ou 3e lettre)", []
        return "אפעל : exceptions sans gutturale", []
    if binyan == "piel":
        if r[-1] == "ה":
            return "finale ה", []
        if len(r) >= 4:
            return "quadrilitère", []
        return "régulier", noted(binyan, verb["racine"], {"quadrilitere"})
    if binyan == "nifal":
        if r[0] == "י":
            return "1re lettre י devenue ו", []
        return "régulier", noted(binyan, verb["racine"], {"pe-yod"})
    if binyan == "hitpael":
        if r[0] in "שסצזדט":
            return "1re lettre sifflante ou ד", []
        return "régulier", noted(binyan, verb["racine"], {"sifflante", "quadrilitere"})
    features = root_features(verb["racine"])  # hifil
    for feature, mould in (("ayin-vav", "ו ou י au milieu"), ("pe-nun", "1re lettre נ qui tombe"),
                           ("pe-yod", "1re lettre י devenue ו"), ("lamed-he", "finale ה")):
        if feature in features:
            return mould, []
    return "régulier", noted(binyan, verb["racine"], set())


def main() -> None:
    releve = json.loads(RELEVE.read_text(encoding="utf-8"))
    verbs = json.loads(VERBS.read_text(encoding="utf-8"))
    summaries = json.loads(SUMMARIES.read_text(encoding="utf-8"))
    known = {}  # (binyan, temps, infinitif) → moule d'une fiche récapitulative existante
    for key, card in summaries.items():
        if key.startswith("recap:"):
            _, binyan, tense = key.split(":")
            for m in card["moules"]:
                known.update({(binyan, tense, v): m["nom"] for v in m["verbes"]})
            known.update({(binyan, tense, i["verbe"]): "irréguliers" for i in card["irreguliers"]})
    moulds: dict[str, dict[str, Counter]] = defaultdict(lambda: defaultdict(Counter))
    notes: dict[tuple, dict] = defaultdict(dict)  # (fiche, moule) → {infinitif: particularités de la racine}
    for p in releve.values():
        for v in p["verbes"]:
            inf, tense = v["infinitif"], v["temps"]
            if v["controle"] == "passif":
                moulds[f"{v['passif']}:{tense}"]["passif"][inf] += 1
                continue
            if v["controle"] != "ok":
                continue
            if inf in AMBIGUOUS.get(tense, set()):
                continue
            binyan = BINYANS[verbs[inf]["binyan"]]
            if tense == "imperatif":
                moulds["imperatif"][binyan + (" (verbes de 4.01)" if inf in IMPERATIVE_401 else "")][inf] += 1
            elif tense == "futur":
                mould, remarks = future_mould(binyan, inf, verbs[inf])
                moulds[f"{binyan}:futur"][mould][inf] += 1
                if remarks:
                    notes[(f"{binyan}:futur", mould)][inf] = remarks
            else:
                moulds[f"{binyan}:{tense}"][known.get((binyan, tense, inf), "nouveau (absent des fiches)")][inf] += 1
    result = {k: {m: {"concepts": CONCEPTS.get(f"{k}:{m}", []), "verbes": dict(c.most_common()),
                      **({"remarques": notes[(k, m)]} if notes.get((k, m)) else {})}
                  for m, c in sorted(ms.items())} for k, ms in sorted(moulds.items())}
    OUTPUT.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    for key, ms in result.items():
        total = sum(sum(m["verbes"].values()) for m in ms.values())
        print(f"\n== {key} : {total} occurrences, {sum(len(m['verbes']) for m in ms.values())} verbes")
        for name, m in ms.items():
            shown = ", ".join(f"{v} {n}" for v, n in list(m["verbes"].items())[:12])
            more = f" … (+{len(m['verbes']) - 12})" if len(m["verbes"]) > 12 else ""
            print(f"   {name} [{', '.join(m['concepts'])}] : {sum(m['verbes'].values())} occ., {len(m['verbes'])} "
                  f"verbes — {shown}{more}")
    print(f"\n→ {OUTPUT.name}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
