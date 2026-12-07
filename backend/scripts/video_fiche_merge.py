"""Fusion des fiches vidéo d'un même élément de révision (cf. demandes explicites du user, 2026-11-26).

Un élément traité dans plusieurs leçons a une fiche vidéo par leçon (<leçon>.fiches.json, avec sa table de
référence dans <leçon>.tables.json). Sol en rédige une seule, recentrée sur le point lui-même :
- conjugaison : seulement la formation et la reconnaissance des formes ; règle générale avec la table du moule de
  référence, puis une carte par moule particulier enseigné dans les vidéos (introduction : quels verbes ; ce qui
  change ; sa table). Les moules et leurs formes sont ceux de l'application (fiches_ch0_4.json, déjà vérifiés) ;
- déclinaison : quand l'employer (avec quels verbes, dans quels cas, plutôt qu'une autre) et ses formes ;
- concept : seulement ce qui concerne directement le point.
Ce qui est utile mais hors du point (emplois d'un temps, vocabulaire, autre point de grammaire…) va dans des post-it ;
les conseils d'apprentissage évidents sont écartés. Sol cite les éléments d'origine qu'il reprend et choisit les
exemples par leur numéro (4 au plus dans la rubrique Exemples, 1 au plus par moule, cas, remarque, exception ou
post-it) ; le code recopie exemples et formes tels quels : aucune phrase hébraïque n'est réécrite. Les formes des
tables sont découpées par Sol (préfixe / base / terminaison) et vérifiées par le code. Les fiches d'origine ne
changent pas ; le résultat va dans data/fiches_fusionnees.json, écrit élément par élément (un élément déjà fait est
sauté).

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.video_fiche_merge [--dry] [--seulement id1,id2]
"""

import json
import sys
from collections import defaultdict
from pathlib import Path

from openai import OpenAI
from pydantic import BaseModel

from app.config import OPENAI_API_KEY
from app.revision_agent.config import EVALUATOR
from scripts.build_declension_simplified import PRICE_IN, PRICE_OUT
from scripts.transcribe_lesson import TIMEOUT
from scripts.video_fiche_tables import FICHES, HEBREW_WORD, PLACES, Split, forms, moulds, nfc, reference, tokens

DATA = Path(r"C:\projets\livecoach\data")
OUT = DATA / "fiches_fusionnees.json"
MAX_EXAMPLES = 4

# Données fixes du concept « nombres cardinaux » (cf. demandes du user, 2026-11-26) : tables de référence et
# rubrique « construire les nombres au-delà de 29 ». Une ligne de table : (libellé, forme par colonne…), une seule
# forme quand toutes les colonnes l'ont en commun, None pour une case vide.
UNITS = [
    ('0', ('אֶפֶס', 'efes')),
    ('1', ('אֶחָד', 'ekhad'), ('אַחַת', 'akhat')),
    ('2', ('שְׁנַיִם', 'shnayim'), ('שְׁתַּיִם', 'shtayim')),
    ('3', ('שְׁלוֹשָׁה', 'shlosha'), ('שָׁלוֹשׁ', 'shalosh')),
    ('4', ('אַרְבָּעָה', "arba'a"), ('אַרְבַּע', 'arba')),
    ('5', ('חֲמִשָּׁה', 'khamisha'), ('חָמֵשׁ', 'khamesh')),
    ('6', ('שִׁשָּׁה', 'shisha'), ('שֵׁשׁ', 'shesh')),
    ('7', ('שִׁבְעָה', "shiv'a"), ('שֶׁבַע', 'sheva')),
    ('8', ('שְׁמוֹנָה', 'shmona'), ('שְׁמוֹנֶה', 'shmone')),
    ('9', ('תִּשְׁעָה', "tish'a"), ('תֵּשַׁע', 'tesha')),
    ('10', ('עֲשָׂרָה', 'asara'), ('עֶשֶׂר', 'eser')),
]
TEENS = [
    ('11', ('אַחַד עָשָׂר', 'akhad asar'), ('אַחַת עֶשְׂרֵה', 'akhat esre')),
    ('12', ('שְׁנֵים עָשָׂר', 'shneim asar'), ('שְׁתֵּים עֶשְׂרֵה', 'shteim esre')),
    ('13', ('שְׁלוֹשָׁה עָשָׂר', 'shlosha asar'), ('שְׁלוֹשׁ עֶשְׂרֵה', 'shlosh esre')),
    ('14', ('אַרְבָּעָה עָשָׂר', "arba'a asar"), ('אַרְבַּע עֶשְׂרֵה', 'arba esre')),
    ('15', ('חֲמִשָּׁה עָשָׂר', 'khamisha asar'), ('חֲמֵשׁ עֶשְׂרֵה', 'khamesh esre')),
    ('16', ('שִׁשָּׁה עָשָׂר', 'shisha asar'), ('שֵׁשׁ עֶשְׂרֵה', 'shesh esre')),
    ('17', ('שִׁבְעָה עָשָׂר', "shiv'a asar"), ('שְׁבַע עֶשְׂרֵה', 'shva esre')),
    ('18', ('שְׁמוֹנָה עָשָׂר', 'shmona asar'), ('שְׁמוֹנֶה עֶשְׂרֵה', 'shmone esre')),
    ('19', ('תִּשְׁעָה עָשָׂר', "tish'a asar"), ('תְּשַׁע עֶשְׂרֵה', 'tsha esre')),
    ('20', ('עֶשְׂרִים', 'esrim')),
    ('21', ('עֶשְׂרִים וְאֶחָד', "esrim ve'ekhad"), ('עֶשְׂרִים וְאַחַת', "esrim ve'akhat")),
    ('22', ('עֶשְׂרִים וּשְׁנַיִם', 'esrim ushnayim'), ('עֶשְׂרִים וּשְׁתַּיִם', 'esrim ushtayim')),
    ('23', ('עֶשְׂרִים וּשְׁלוֹשָׁה', 'esrim ushlosha'), ('עֶשְׂרִים וְשָׁלוֹשׁ', 'esrim veshalosh')),
    ('24', ('עֶשְׂרִים וְאַרְבָּעָה', "esrim ve'arba'a"), ('עֶשְׂרִים וְאַרְבַּע', "esrim ve'arba")),
    ('25', ('עֶשְׂרִים וַחֲמִשָּׁה', 'esrim vakhamisha'), ('עֶשְׂרִים וְחָמֵשׁ', 'esrim vekhamesh')),
    ('26', ('עֶשְׂרִים וְשִׁשָּׁה', 'esrim veshisha'), ('עֶשְׂרִים וְשֵׁשׁ', 'esrim veshesh')),
    ('27', ('עֶשְׂרִים וְשִׁבְעָה', "esrim veshiv'a"), ('עֶשְׂרִים וְשֶׁבַע', 'esrim vesheva')),
    ('28', ('עֶשְׂרִים וּשְׁמוֹנָה', 'esrim ushmona'), ('עֶשְׂרִים וּשְׁמוֹנֶה', 'esrim ushmone')),
    ('29', ('עֶשְׂרִים וְתִשְׁעָה', "esrim vetish'a"), ('עֶשְׂרִים וְתֵשַׁע', 'esrim vetesha')),
]
TENS_HUNDREDS = [
    ('100', None, ('מֵאָה', 'mea')),
    ('200', None, ('מָאתַיִם', 'matayim')),
    ('30 · 300', ('שְׁלוֹשִׁים', 'shloshim'), ('שְׁלוֹשׁ מֵאוֹת', 'shlosh meot')),
    ('40 · 400', ('אַרְבָּעִים', "arba'im"), ('אַרְבַּע מֵאוֹת', 'arba meot')),
    ('50 · 500', ('חֲמִשִּׁים', 'khamishim'), ('חֲמֵשׁ מֵאוֹת', 'khamesh meot')),
    ('60 · 600', ('שִׁשִּׁים', 'shishim'), ('שֵׁשׁ מֵאוֹת', 'shesh meot')),
    ('70 · 700', ('שִׁבְעִים', "shiv'im"), ('שְׁבַע מֵאוֹת', 'shva meot')),
    ('80 · 800', ('שְׁמוֹנִים', 'shmonim'), ('שְׁמוֹנֶה מֵאוֹת', 'shmone meot')),
    ('90 · 900', ('תִּשְׁעִים', "tish'im"), ('תְּשַׁע מֵאוֹת', 'tsha meot')),
]
THOUSANDS = [
    ('1 000', ('אֶלֶף', 'elef')),
    ('2 000', ('אַלְפַּיִם', 'alpayim')),
    ('3 000', ('שְׁלוֹשֶׁת אֲלָפִים', 'shloshet alafim')),
    ('4 000', ('אַרְבַּעַת אֲלָפִים', "arba'at alafim")),
    ('5 000', ('חֲמֵשֶׁת אֲלָפִים', 'khameshet alafim')),
    ('6 000', ('שֵׁשֶׁת אֲלָפִים', 'sheshet alafim')),
    ('7 000', ('שִׁבְעַת אֲלָפִים', "shiv'at alafim")),
    ('8 000', ('שְׁמוֹנַת אֲלָפִים', 'shmonat alafim')),
    ('9 000', ('תִּשְׁעַת אֲלָפִים', "tish'at alafim")),
    ('10 000', ('עֲשֶׂרֶת אֲלָפִים', 'aseret alafim')),
    ('11 000', ('אַחַד עָשָׂר אֶלֶף', 'akhad asar elef')),
    ('20 000', ('עֶשְׂרִים אֶלֶף', 'esrim elef')),
    ('100 000', ('מֵאָה אֶלֶף', 'mea elef')),
]
BUILD_NUMBERS = [
    ('Du plus grand au plus petit',
     'Tu énonces les milliers, puis les centaines, puis les dizaines, puis les unités, dans le même '
     "ordre qu'en français.",
     None),
    ('ו devant le dernier élément',
     "Le ו (« et ») ne se place qu'une fois, devant le dernier élément du nombre.",
     ('מאה עשרים ושלוש', 'cent vingt-trois (féminin)', 'mea esrim veshalosh')),
    ("Seule l'unité s'accorde",
     "Les dizaines, les centaines et les milliers ne changent pas selon le genre. Seule l'unité "
     "finale (ou le nombre de 11 à 19) s'accorde avec le nom compté.",
     ('עשרים וחמישה מטוסים', 'vingt-cinq avions', 'esrim vakhamisha matosim')),
    ('Les centaines',
     'מאה (cent) est féminin : de 300 à 900, tu mets le chiffre au féminin devant מאות. 100 et 200 '
     'ont leur propre forme : מאה et מאתיים.',
     ('חמש מאות שקלים', 'cinq cents shekels', 'khamesh meot shkalim')),
    ('Les milliers',
     'אלף (mille) est masculin : de 3 000 à 10 000, tu mets le chiffre au masculin, sous sa forme de '
     'liaison (שלושת, ארבעת…), devant אלפים. 1 000 et 2 000 ont leur propre forme : אלף et אלפיים. À '
     'partir de 11 000, tu dis le nombre suivi de אלף au singulier.',
     ('שלושת אלפים שקלים', 'trois mille shekels', 'shloshet alafim shkalim')),
    ('Un exemple complet',
     'Un grand nombre se construit en mettant ces éléments bout à bout.',
     ('אלף שלוש מאות שלושים ושלוש', 'mille trois cent trente-trois (féminin)', 'elef shlosh meot shloshim veshalosh')),
]


def fixed_table(titre: str, colonnes: list[str], lines: list[tuple]) -> dict:
    people = []
    for label, *cells in lines:
        for col, cell in enumerate(cells):
            if cell:
                people.append({"personne": label, "forme": nfc(cell[0]), "prononciation": cell[1], "decoupage": None,
                               "ligne": label, "colonne": None if len(cells) == 1 else col})
    return {"titre": titre, "colonnes": colonnes, "personnes": people}


# Données fixes des ordinaux (0.31) et de l'heure (1.22), même format.
ORDINALS = [
    ('1ᵉʳ', ('רִאשׁוֹן', 'rishon'), ('רִאשׁוֹנָה', 'rishona')),
    ('2ᵉ', ('שֵׁנִי', 'sheni'), ('שְׁנִיָּה', 'shniya')),
    ('3ᵉ', ('שְׁלִישִׁי', 'shlishi'), ('שְׁלִישִׁית', 'shlishit')),
    ('4ᵉ', ('רְבִיעִי', "revi'i"), ('רְבִיעִית', "revi'it")),
    ('5ᵉ', ('חֲמִישִׁי', 'khamishi'), ('חֲמִישִׁית', 'khamishit')),
    ('6ᵉ', ('שִׁשִּׁי', 'shishi'), ('שִׁשִּׁית', 'shishit')),
    ('7ᵉ', ('שְׁבִיעִי', "shvi'i"), ('שְׁבִיעִית', "shvi'it")),
    ('8ᵉ', ('שְׁמִינִי', 'shmini'), ('שְׁמִינִית', 'shminit')),
    ('9ᵉ', ('תְּשִׁיעִי', "tshi'i"), ('תְּשִׁיעִית', "tshi'it")),
    ('10ᵉ', ('עֲשִׂירִי', 'asiri'), ('עֲשִׂירִית', 'asirit')),
    ('11ᵉ', ('אַחַד עָשָׂר', 'akhad asar'), ('אַחַת עֶשְׂרֵה', 'akhat esre')),
]
HOURS = [
    ('1 h', ('אַחַת', 'akhat')),
    ('2 h', ('שְׁתַּיִם', 'shtayim')),
    ('3 h', ('שָׁלוֹשׁ', 'shalosh')),
    ('4 h', ('אַרְבַּע', 'arba')),
    ('5 h', ('חָמֵשׁ', 'khamesh')),
    ('6 h', ('שֵׁשׁ', 'shesh')),
    ('7 h', ('שֶׁבַע', 'sheva')),
    ('8 h', ('שְׁמוֹנֶה', 'shmone')),
    ('9 h', ('תֵּשַׁע', 'tesha')),
    ('10 h', ('עֶשֶׂר', 'eser')),
    ('11 h', ('אַחַת עֶשְׂרֵה', 'akhat esre')),
    ('12 h', ('שְׁתֵּים עֶשְׂרֵה', 'shteim esre')),
]
MINUTES = [
    ('5 min (8 h 05 · 7 h 55)',
     ('שְׁמוֹנֶה וַחֲמִשָּׁה', 'shmone vakhamisha'),
     ('חֲמִשָּׁה לִשְׁמוֹנֶה', 'khamisha lishmone')),
    ('10 min (8 h 10 · 7 h 50)',
     ('שְׁמוֹנֶה וַעֲשָׂרָה', "shmone va'asara"),
     ('עֲשָׂרָה לִשְׁמוֹנֶה', 'asara lishmone')),
    ('15 min (8 h 15 · 7 h 45)',
     ('שְׁמוֹנֶה וָרֶבַע', 'shmone vareva'),
     ('רֶבַע לִשְׁמוֹנֶה', 'reva lishmone')),
    ('20 min (8 h 20 · 7 h 40)',
     ('שְׁמוֹנֶה וְעֶשְׂרִים', "shmone ve'esrim"),
     ('עֶשְׂרִים לִשְׁמוֹנֶה', 'esrim lishmone')),
    ('25 min (8 h 25 · 7 h 35)',
     ('שְׁמוֹנֶה עֶשְׂרִים וְחָמֵשׁ דַּקּוֹת', 'shmone esrim vekhamesh dakot'),
     ('עֶשְׂרִים וַחֲמִשָּׁה לִשְׁמוֹנֶה', 'esrim vakhamisha lishmone')),
    ('30 min (8 h 30)',
     ('שְׁמוֹנֶה וָחֵצִי', 'shmone vakhetsi'),
     None),
]

# 0.31 : la table ORDINALS a été retirée de la fiche (redondante avec celle de l'application, demande du user).
# 1.22 : la table HOURS a été retirée (redondante avec les nombres cardinaux au féminin, demande du user).
CONCEPT_EXTRA = {"concept:1.22": {"tables": [fixed_table("les minutes", ["après l'heure", "avant l'heure"], MINUTES)]},
                 "concept:0.19": {
    "tables": [fixed_table("les nombres de 0 à 10", ["masculin", "féminin"], UNITS),
               fixed_table("les nombres de 11 à 29", ["masculin", "féminin"], TEENS),
               fixed_table("les dizaines et les centaines", ["dizaines", "centaines"], TENS_HUNDREDS),
               fixed_table("les milliers", ["milliers"], THOUSANDS)],
    "construction": {"titre": "Construire les nombres au-delà de 29", "points": [
        {"intitule": t, "explication": e,
         **({"exemple": {"he": x[0], "fr": x[1], "prononciation": x[2], "source": "ajouté"}} if x else {})}
        for t, e, x in BUILD_NUMBERS]}}}

PROMPT = """Tu es professeur d'hébreu pour des francophones débutants. Un même point de grammaire a été traité dans \
plusieurs leçons vidéo. On te donne une fiche de révision par leçon (versions V1, V2…, dans l'ordre des leçons). \
Chaque élément porte un numéro : I = introduction de la règle, C = cas de la règle, R = remarque, X = exception \
(par exemple V2-I, V2-R1). Tous les exemples sont numérotés E1, E2… Les numéros d'origine que tu cites ont toujours \
cette forme (V2-I, V2-C1, V2-R1, V2-X1) : jamais un numéro de moule (M…), d'exemple (E…) ou de version seule (V2).

Rédige une seule fiche qui réunit ce que ces versions apprennent sur ce point.
{scope}
- Titre : un titre court pour ce point.
- Introduction : la règle générale. Pars de la version la plus claire et ajoute seulement ce qu'une autre apporte de \
vraiment nouveau. Elle reste brève. Si une table de référence est fournie, ne cite pas plus de deux terminaisons ou \
préfixes : la table les montre déjà.
{tables}
- Cas, remarques, exceptions : chaque idée n'apparaît qu'une fois. Si deux versions disent la même chose autrement, \
fusionne-les en une seule formulation, la plus claire. Indique pour chaque élément les numéros d'origine qu'il \
reprend (au moins un).
- Post-it : ce qui est utile à l'élève mais hors du point de cette fiche (voir plus haut) va dans les post-it, un \
par idée, avec ses numéros d'origine. N'y mets pas les conseils d'apprentissage évidents (apprendre, mémoriser, \
réviser, s'entraîner) : laisse-les de côté.
- Exemples : choisis au plus 4 numéros d'exemples pour la rubrique Exemples, les plus variés possible (verbes, \
personnes, situations différentes). Pour chaque {items}, choisis au plus 1 exemple, seulement s'il l'illustre \
vraiment ; sinon réponds 0. Un exemple ne sert qu'une fois dans toute la fiche.
- N'ajoute aucune règle ni aucun fait qui ne figure dans aucune version. Écris en français simple, en tutoyant \
l'élève ; tout mot hébreu en écriture hébraïque."""

SCOPE = {
    "conjugaison": "Cette fiche porte uniquement sur la conjugaison elle-même : l'élève connaît le verbe qu'il veut \
employer et son sens, il doit savoir en former et en reconnaître les formes. Garde seulement ce qui y aide : \
préfixes, terminaisons, voyelles, lettres qui tombent ou changent, formes identiques entre deux personnes. Est hors du \
point : les emplois du temps (après « si », « quand », pour donner une consigne, autres façons d'exprimer ce temps…), \
le sens ou le vocabulaire, la prononciation ou l'orthographe propre à un mot, deux verbes différents qui s'écrivent \
pareil, tout autre point de grammaire.",
    "declinaison": "Cette fiche porte sur une déclinaison. L'élève doit savoir deux choses : quand l'employer (avec \
quels verbes ou expressions, dans quels cas, et plutôt qu'une autre préposition ou un autre pronom), et ses formes \
(terminaisons, changements de la base). Garde ce qui sert l'un ou l'autre. Est hors du point : le vocabulaire sans \
lien avec cet emploi, tout autre point de grammaire.",
    "concept": "Garde seulement ce qui concerne directement le point de cette fiche. Est hors du point : le \
vocabulaire sans lien avec lui, tout autre point de grammaire.",
}

TABLE_VERSION = "- Table : si des tables sont fournies, choisis-en une seule (numéro de version), de préférence celle \
dont le verbe ou le mot de référence est le plus régulier et le plus courant. Sans table fournie, réponds 0. Réponds \
0 pour moule_reference et laisse moules vide."

TABLE_MOULDS = "- Moules : la liste M1, M2… donne les moules de ce binyan à ce temps, avec leur verbe représentatif. \
moule_reference : le moule régulier, le plus courant ; sa table suit l'introduction. moules : les autres moules que \
les versions enseignent vraiment, du plus courant au plus atypique, chacun avec au moins un numéro d'origine. Pour \
chacun : une introduction d'une ou deux phrases qui dit quels verbes sont concernés et comment les reconnaître, puis \
une explication de ce qui change par rapport au moule de référence, sans énumérer les formes (sa table les montre). \
Ce qui est dit d'un moule va dans sa carte, pas dans les cas. Un verbe irrégulier isolé (qui ne forme pas un moule) \
va dans les exceptions. Réponds 0 pour table."

SPLIT = """On te donne des formes hébraïques conjuguées ou déclinées, avec nikkoud, numérotées. Découpe chacune en \
trois parties recopiées exactement, nikkoud compris : prefixe (les lettres ajoutées devant par la conjugaison ou la \
déclinaison, vide s'il n'y en a pas), base (ce qui ne vient pas du moule : la racine ou le mot de base, avec ses \
voyelles), terminaison (les lettres ajoutées à la fin, vide s'il n'y en a pas). prefixe + base + terminaison doit \
redonner exactement la forme. Réponds dans l'ordre, une découpe par forme."""


class Case(BaseModel):
    libelle: str
    explication: str
    origine: list[str]
    exemple: int


class Note(BaseModel):
    intitule: str
    explication: str
    origine: list[str]
    exemple: int


class Mould(BaseModel):
    moule: int
    introduction: str
    explication: str
    origine: list[str]
    exemple: int


class Merged(BaseModel):
    titre: str
    explication: str
    table: int
    moule_reference: int
    moules: list[Mould]
    exemples: list[int]
    cas: list[Case]
    remarques: list[Note]
    exceptions: list[Note]
    postits: list[Note]


class Splits(BaseModel):
    formes: list[Split]


def lesson_key(lesson: str) -> list[int]:
    return [int(x) for x in lesson.split(".")]


def family(fid: str) -> str:
    return "concept" if fid.startswith(("concept", "interrogatif")) else fid.split(":")[0]


def mould_mode(fid: str, app: dict) -> bool:
    return fid.startswith("conjugaison:") and fid != "conjugaison:passe_futur" and len(moulds(fid, app)) > 1


def load_versions() -> dict[str, list[tuple[str, dict]]]:
    """Fiches vidéo par élément, dans l'ordre des leçons, table de référence superposée comme dans l'app."""
    versions = defaultdict(list)
    for path in sorted(DATA.glob("chapter_*_fiches/*.fiches.json"), key=lambda p: lesson_key(p.name[:4])):
        tables_path = path.with_name(path.name.replace(".fiches.json", ".tables.json"))
        tables = json.loads(tables_path.read_text(encoding="utf-8")) if tables_path.exists() else {}
        for fid, f in json.loads(path.read_text(encoding="utf-8")).items():
            if fid in tables:
                t = tables[fid]
                cases = [c for i, c in enumerate(f["regle"]["cas"], 1) if i not in t["cas_retires"]]
                f = {**f, "regle": {**f["regle"], "explication": t["explication"], "tables": t["tables"], "cas": cases}}
            versions[fid].append((path.name[:4], f))
    return versions


def pool(versions: list[tuple[str, dict]]) -> tuple[list[dict], dict[str, dict]]:
    """Exemples numérotés E1… (avec leur leçon) et éléments numérotés V1-C1, V1-R1, V1-X1…"""
    examples, items = [], {}

    def add(ex: dict | None, lesson: str) -> str:
        if not ex or not ex.get("he"):
            return ""
        examples.append({**ex, "lecon": lesson})
        return f" [E{len(examples)}]"

    for v, (lesson, f) in enumerate(versions, 1):
        for ex in f["regle"].get("exemples", []):
            add(ex, lesson)
        items[f"V{v}-I"] = {"libelle": "Introduction", "explication": f["regle"]["explication"], "lecon": lesson,
                            "repliques": f["regle"].get("repliques", []), "ref": ""}
        for key, letter in (("cas", "C"), ("remarques", "R"), ("exceptions", "X")):
            for i, it in enumerate(f["regle"]["cas"] if key == "cas" else f.get(key, []), 1):
                items[f"V{v}-{letter}{i}"] = {**it, "lecon": lesson, "ref": add(it.get("exemple"), lesson)}
        for ex in f.get("exemples", []):
            add(ex, lesson)
    return examples, items


def prompt(fid: str, app: dict) -> str:
    with_moulds = mould_mode(fid, app)
    return PROMPT.format(scope=SCOPE[family(fid)], tables=TABLE_MOULDS if with_moulds else TABLE_VERSION,
                         items="moule, cas, remarque, exception ou post-it" if with_moulds
                         else "cas, remarque, exception ou post-it")


def message(fid: str, versions: list[tuple[str, dict]], examples: list[dict], items: dict[str, dict],
            app: dict) -> str:
    parts = [f"Élément : {fid}"]
    if len(versions) == 1:
        parts.append("Ce point n'a été traité que dans une leçon : il n'y a qu'une version. Reprends-la en "
                     "appliquant les mêmes consignes (recentrage sur le point, post-it, plafonds d'exemples), sans "
                     "rien perdre d'utile.")
    if fid in CONCEPT_EXTRA:
        parts.append("Une table de référence sera affichée sous l'introduction : "
                     + " ; ".join(t["titre"] for t in CONCEPT_EXTRA[fid]["tables"]) + ".")
    if mould_mode(fid, app):
        parts.append("=== Moules\n" + "\n".join(f"M{i} : {m['nom']} (verbe représentatif {m['representatif']}). "
                                                 f"{m.get('reperage', '')} {m.get('regle', '')}"
                                                 for i, m in enumerate(moulds(fid, app), 1)))
    for v, (lesson, f) in enumerate(versions, 1):
        lines = [f"=== V{v} (leçon {lesson}) : {f['titre']}"]
        for t in f["regle"].get("tables", []):
            shown = ", ".join(f"{p['personne']} {p['forme']}" for p in t["personnes"])
            lines.append(f"Table de référence ({t['titre']}) : {shown}")
        for num, it in items.items():
            if num.startswith(f"V{v}-"):
                lines.append(f"{num} {it.get('libelle') or it.get('intitule')} : {it['explication']}{it['ref']}")
        parts.append("\n".join(lines))
    parts.append("=== Exemples\n" + "\n".join(
        f"E{i} (leçon {ex['lecon']}) : {ex['he']} — {ex['fr']}" for i, ex in enumerate(examples, 1)))
    return "\n\n".join(parts)


def check(m: Merged, with_tables: set[int], n_moulds: int, n_examples: int, items: dict[str, dict]) -> list[str]:
    issues = []
    if n_moulds:
        if not 1 <= m.moule_reference <= n_moulds:
            issues.append(f"moule_reference {m.moule_reference} : choisis l'un des moules M1 à M{n_moulds}")
        nums = [x.moule for x in m.moules]
        issues += [f"le moule M{n} n'existe pas" for n in nums if not 1 <= n <= n_moulds]
        issues += [f"le moule M{n} apparaît plusieurs fois" for n in sorted(set(nums + [m.moule_reference]))
                   if (nums + [m.moule_reference]).count(n) > 1]
    else:
        if m.moules:
            issues.append("aucune liste de moules n'est fournie : laisse moules vide")
        if with_tables and m.table not in with_tables:
            issues.append(f"table {m.table} : choisis l'une des versions {sorted(with_tables)}")
        if not with_tables and m.table:
            issues.append("aucune table n'est fournie : réponds 0")
    if len(m.exemples) > MAX_EXAMPLES:
        issues.append(f"{len(m.exemples)} exemples dans la rubrique Exemples, {MAX_EXAMPLES} au plus")
    elements = m.moules + m.cas + m.remarques + m.exceptions + m.postits
    used = m.exemples + [x.exemple for x in elements if x.exemple]
    issues += [f"l'exemple E{n} n'existe pas" for n in used if not 1 <= n <= n_examples]
    issues += [f"l'exemple E{n} sert plusieurs fois" for n in sorted(set(used)) if used.count(n) > 1]
    for x in elements:
        name = getattr(x, "libelle", None) or getattr(x, "intitule", None) or f"M{x.moule}"
        if not x.origine:
            issues.append(f"« {name} » n'indique aucun numéro d'origine")
        issues += [f"« {name} » cite {o}, qui n'existe pas" for o in x.origine if o not in items]
    words = HEBREW_WORD.findall(m.explication)
    if (with_tables or n_moulds) and len(words) > 6:
        issues.append(f"l'introduction cite {len(words)} mots hébreux, trop pour ne pas énumérer les formes")
    return issues


def split(client, tables: list[dict], usage: list[int]) -> list[str]:
    """Découpe préfixe / base / terminaison de chaque forme des tables, placées en lignes et colonnes."""
    n_forms = forms(tables)
    msg, note = "\n".join(f"{i} {x}" for i, x in enumerate(n_forms, 1)), ""
    for _ in range(2):
        response = client.responses.parse(
            model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
            input=[{"role": "system", "content": SPLIT}, {"role": "user", "content": msg + note}], text_format=Splits)
        usage[0] += response.usage.input_tokens
        usage[1] += response.usage.output_tokens
        got = response.output_parsed.formes
        issues = [f"{len(got)} découpages au lieu de {len(n_forms)}" for _ in [0] if len(got) != len(n_forms)]
        issues += [f"forme {i} : « {s.prefixe}|{s.base}|{s.terminaison} » ne redonne pas « {x} »"
                   for i, (s, x) in enumerate(zip(got, n_forms), 1) if nfc(s.prefixe + s.base + s.terminaison) != x]
        if not issues:
            break
        note = "\n\nTa réponse précédente a été refusée : " + " ; ".join(issues) + ". Donne de nouveau la réponse."
    splits = iter(s.model_dump() for s in got) if not issues else iter([])
    for t in tables:
        for p in t["personnes"]:
            p["decoupage"] = next(splits, None)
            if "futur" in p:
                p["futur"]["decoupage"] = next(splits, None)
            p["ligne"], p["colonne"] = PLACES.get(p["personne"], (p["personne"], None))
    return issues


def build(fid: str, m: Merged, versions: list[tuple[str, dict]], examples: list[dict], items: dict[str, dict],
          app: dict, client, usage: list[int], issues: list[str]) -> dict:
    def origins(x) -> list[dict]:
        return [{"element": o, "lecon": items[o]["lecon"], "repliques": items[o].get("repliques", [])}
                for o in x.origine if o in items]

    def ex(n: int) -> dict:
        return {"exemple": examples[n - 1]} if 1 <= n <= len(examples) else {}

    def note(x: Note) -> dict:
        return {"intitule": x.intitule, "explication": x.explication, "origines": origins(x), **ex(x.exemple)}

    regle = {"explication": m.explication,
             "cas": [{"libelle": c.libelle, "explication": c.explication, "origines": origins(c), **ex(c.exemple)}
                     for c in m.cas]}
    out_moulds = []
    if mould_mode(fid, app):
        ms = moulds(fid, app)
        ref = min(max(m.moule_reference, 1), len(ms)) - 1
        regle["tables"] = reference(fid, app, ref)
        regle["moule_reference"] = ms[ref]["nom"]
        issues = issues + split(client, regle["tables"], usage)
        for x in m.moules:
            if 1 <= x.moule <= len(ms):
                tables = reference(fid, app, x.moule - 1)
                issues += split(client, tables, usage)
                out_moulds.append({"nom": ms[x.moule - 1]["nom"], "introduction": x.introduction,
                                   "explication": x.explication, "tables": tables, "origines": origins(x),
                                   **ex(x.exemple)})
    elif fid in CONCEPT_EXTRA:
        regle["tables"] = CONCEPT_EXTRA[fid]["tables"]
    elif m.table:
        regle["tables"] = versions[m.table - 1][1]["regle"]["tables"]
        regle["table_lecon"] = versions[m.table - 1][0]
    return {"titre": m.titre, "lecons": [lesson for lesson, _ in versions], "regle": regle, "moules": out_moulds,
            "exemples": [examples[n - 1] for n in m.exemples if 1 <= n <= len(examples)],
            "remarques": [note(x) for x in m.remarques], "exceptions": [note(x) for x in m.exceptions],
            "postits": [note(x) for x in m.postits], "refus": issues,
            **{k: v for k, v in CONCEPT_EXTRA.get(fid, {}).items() if k == "construction"}}


def main(args: list[str]) -> None:
    dry = "--dry" in args
    only = args[args.index("--seulement") + 1].split(",") if "--seulement" in args else None
    app = json.loads(FICHES.read_text(encoding="utf-8"))
    done = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    todo = {fid: v for fid, v in load_versions().items() if not only or fid in only}  # une fiche : revue
    client = None if dry else OpenAI(api_key=OPENAI_API_KEY, timeout=TIMEOUT, max_retries=1)
    usage, est_in, est_out = [0, 0], 0, 0
    for fid, versions in todo.items():
        if fid in done:  # déjà fusionnée : ni refaite ni repayée
            continue
        examples, items = pool(versions)
        system, msg = prompt(fid, app), message(fid, versions, examples, items, app)
        n_moulds = len(moulds(fid, app)) if mould_mode(fid, app) else 0
        with_tables = {v for v, (_, f) in enumerate(versions, 1) if f["regle"].get("tables")}
        if dry:
            est_in += tokens(system + msg) + 400 * n_moulds
            est_out += 3000 + 60 * len(items) + 1200 * n_moulds
            continue
        note = ""
        for _ in range(2):
            response = client.responses.parse(
                model=EVALUATOR["model"], reasoning={"effort": EVALUATOR["effort"]},
                input=[{"role": "system", "content": system}, {"role": "user", "content": msg + note}],
                text_format=Merged)
            usage[0] += response.usage.input_tokens
            usage[1] += response.usage.output_tokens
            issues = check(response.output_parsed, with_tables, n_moulds, len(examples), items)
            if not issues:
                break
            note = "\n\nTa réponse précédente a été refusée : " + " ; ".join(issues) + ". Donne de nouveau la réponse."
        m = response.output_parsed
        done[fid] = build(fid, m, versions, examples, items, app, client, usage, issues)
        OUT.write_text(json.dumps(done, ensure_ascii=False, indent=1), encoding="utf-8")  # écrit élément par élément
        print(f"{fid} : {len(versions)} versions, {len(items)} éléments -> {len(done[fid]['moules'])} moules "
              f"particuliers, {len(m.cas)} cas, {len(m.remarques)} remarques, {len(m.exceptions)} exceptions, "
              f"{len(m.postits)} post-it, {len(m.exemples)} exemples ; refus : {done[fid]['refus'] or 'aucun'} "
              f"(cumul {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $)", flush=True)
    if dry:
        print(f"{len(todo)} éléments ; estimation : {est_in} jetons en entrée, {est_out} en sortie, "
              f"{est_in * PRICE_IN + est_out * PRICE_OUT:.2f} $")
    else:
        print(f"{usage[0]} jetons en entrée, {usage[1]} en sortie, {usage[0] * PRICE_IN + usage[1] * PRICE_OUT:.2f} $")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1:])
