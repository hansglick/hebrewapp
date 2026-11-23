"""Les fiches exhaustives (cf. demande explicite du user) : une par préposition de base déclinée (la table complète de
la déclinaison, les dix personnes, le genre quand il compte), partagée par la préposition déclinée et le pronom objet
de même base (deux éléments distincts, une seule fiche, chaque emploi dans sa partie), celles des nombres
(cardinaux 0.19, âge 0.23, ordinaux 0.31), et la fiche commune des mots interrogatifs (cf. demande explicite du user,
2026-11-17 : une seule fiche pour tous les éléments « mot interrogatif », avec leur préposition).
Les tables sont écrites ici, à la main, d'après les formes standard de
l'hébreu moderne, pour qu'aucune forme ne soit fausse ; les exemples viennent des phrases du cours. Aucun appel à Sol.

Format : celui de element_cards.json (cf. scripts.build_element_cards), plus les tableaux et, pour une fiche de
déclinaison, les éléments qu'elle sert :
    {"type", "short", "details", "elements": [identifiant d'élément],
     "course": {"intro", "points": [{"term", "meaning", "rule", "examples": [{"he", "fr"}], "element"}],
                "tables": [{"title", "columns": [str], "rows": [[str]]}], "note"}}
« element » d'une puce : l'élément dont elle décrit l'emploi (à mettre en évidence quand c'est lui qui est travaillé),
absent sinon ; details : le texte suivi du cours (repli de l'affichage).

Les prépositions des anciens concepts 0.36 (את), 0.40a (מ) et 0.43 (עם), retirés des concepts, reprennent le texte de
la fiche du concept (intitulé, introduction, puces, remarque ; element_cards.json), complété de la table de
déclinaison (cf. demande explicite du user, 2026-11-17).

Résultat : data/reference_cards_preview.json, à relire ; avec --save, les fiches sont écrites dans
data/element_cards.json, identifiants « declinaison:ל », « concept:0.19 », « interrogatifs »… (celle de
« concept:0.31 » remplacée).
Aucun autre fichier n'est modifié.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.build_reference_cards [--save]
"""

import json
import sys

from app.config import DATA_DIR
from scripts.build_interrogative_questions import interrogative_element

PREVIEW = DATA_DIR / "reference_cards_preview.json"
CARDS = DATA_DIR / "element_cards.json"

PERSONS = ("moi", "toi (masc.)", "toi (fém.)", "lui", "elle", "nous", "vous (masc.)", "vous (fém.)", "eux", "elles")
# Sans nikkoud, « toi » s'écrit pareil au masculin et au féminin : ces deux formes-là portent le nikkoud.
DECLENSIONS = {
    "ל": ("לי", "לְךָ", "לָךְ", "לו", "לה", "לנו", "לכם", "לכן", "להם", "להן"),
    "של": ("שלי", "שֶׁלְּךָ", "שֶׁלָּךְ", "שלו", "שלה", "שלנו", "שלכם", "שלכן", "שלהם", "שלהן"),
    "מ": ("ממני", "מִמְּךָ", "מִמֵּךְ", "ממנו", "ממנה", "מאיתנו", "מכם", "מכן", "מהם", "מהן"),
    "עם": ("איתי", "אִיתְּךָ", "אִיתָּךְ", "איתו", "איתה", "איתנו", "איתכם", "איתכן", "איתם", "איתן"),
    "את": ("אותי", "אוֹתְךָ", "אוֹתָךְ", "אותו", "אותה", "אותנו", "אתכם", "אתכן", "אותם", "אותן"),
    "ב": ("בי", "בְּךָ", "בָּךְ", "בו", "בה", "בנו", "בכם", "בכן", "בהם", "בהן"),
    "אל": ("אליי", "אליך", "אלייך", "אליו", "אליה", "אלינו", "אליכם", "אליכן", "אליהם", "אליהן"),
}
TOI = "Sans nikkoud, « toi » s'écrit pareil au masculin et au féminin ; il se prononce différemment."
NOT_US = "ממנו veut dire « de lui » ; « de nous » se dit מאיתנו."
# Préposition de base → ancien concept dont la fiche est reprise.
FROM_CONCEPT = {"את": "0.36", "מ": "0.40a", "עם": "0.43"}


def ex(he: str, fr: str) -> dict:
    return {"he": he, "fr": fr}


def point(term: str, meaning: str = "", rule: str = "", examples: tuple = (), element: str = "") -> dict:
    return {"term": term, "meaning": meaning, "rule": rule, "examples": list(examples),
            **({"element": element} if element else {})}


def table(title: str, columns: list[str], rows: list) -> dict:
    return {"title": title, "columns": columns, "rows": [list(map(str, row)) for row in rows]}


# Préposition de base : (intitulé court, introduction, puces d'emploi, remarque). Chaque puce porte l'élément dont
# elle décrit l'emploi : préposition déclinée (sans verbe) ou pronom objet (complément du verbe).
DECLINED = {
    "ל": ("ל décliné : לי, לך, לו…",
          "ל décliné dit « à qui » : sans verbe, pour la possession et les sensations ; après un verbe construit avec "
          "ל, pour son complément.",
          [point("sans verbe : יש / אין + ל décliné", "avoir, ne pas avoir", "",
                 (ex("יש לי ספר", "J'ai un livre"), ex("אין לי ספר", "Je n'ai pas de livre")), "preposition:ל"),
           point("sans verbe : sensation + ל décliné", "", "La personne qui ressent s'exprime par ל décliné.",
                 (ex("קר לך?", "Tu as froid ?"), ex("כן, חם לנו.", "Oui, nous avons chaud.")), "preposition:ל"),
           point("complément du verbe : verbe + ל décliné", "me, te, lui…",
                 "Après un verbe construit avec ל (לחכות ל, לעזור ל, לענות ל…).",
                 (ex("אתה יכול לחכות לי?", "Peux-tu m'attendre ?"), ex("אני יכולה לעזור לך.", "Je peux t'aider."),
                  ex("איך קוראים לך?", "Comment t'appelles-tu ?")), "pronom_objet:ל")],
          "Devant un nom, ל s'accole au nom : יש לדוד ספר. Le français dit souvent « me, te, lui » sans préposition : "
          "l'hébreu garde ל. " + TOI),
    "של": ("של décliné : mon, ton, son…",
           "של décliné exprime la possession : il se place après le nom, qui prend en général l'article ה.",
           [point("nom + של décliné", "mon, ton, son…", "",
                  (ex("הספר שלהם בבית.", "Leur livre est à la maison."),
                   ex("הארוחה שלי חמה מדי!", "Mon repas est trop chaud !")), "preposition:של"),
            point("état construit + של décliné", "", "Après un état construit, l'article va sur le second nom.",
                  (ex("עוגת השוקולד שלהם", "Leur gâteau au chocolat"),), "preposition:של")],
           TOI),
    "מ": ("מ décliné : de moi, que lui…",
          "מ décliné dit « de » ou « que » : sans verbe, pour comparer ou situer ; après un verbe construit avec מ, "
          "pour son complément.",
          [point("sans verbe : comparaison", "que…", "Après יותר ou פחות + adjectif.",
                 (ex("דוד יותר גדול ממנו.", "David est plus grand que lui."),), "preposition:מ"),
           point("sans verbe : distance", "loin de…", "",
                 (ex("אתה יושב רחוק ממני", "Tu es assis loin de moi."),), "preposition:מ"),
           point("complément du verbe : verbe + מ décliné", "à moi, de moi…",
                 "Après un verbe construit avec מ (לבקש מ, לרצות מ…).",
                 (ex("את מבקשת ממנו מים.", "Tu lui demandes de l'eau."),
                  ex("מה אתה רוצה ממני?!", "Que veux-tu de moi ?!")), "pronom_objet:מ")],
          NOT_US + " " + TOI),
    "עם": ("עם décliné : avec moi, avec toi…",
           "עם décliné veut dire « avec » suivi d'une personne : seul, ou après un verbe construit avec עם.",
           [point("sans verbe : מה איתך?", "et toi ?", "Mot à mot : quoi avec toi ?",
                  (ex("טוב, מה איתך?", "Bien, et toi ?"),), "preposition:עם"),
            point("complément du verbe : verbe + עם décliné", "avec moi, avec lui…",
                  "Après un verbe construit avec עם (להיפגש עם, להסכים עם, לגור עם…).",
                  (ex("סבתא לא מסכימה איתו.", "Grand-mère n'est pas d'accord avec lui."),
                   ex("אנחנו נפגשים איתם.", "Nous nous retrouvons avec eux.")), "pronom_objet:עם")],
           "Devant un nom, עם reste entier : עם דוד. " + TOI),
    "את": ("את décliné : me, te, le, la…",
           "Le complément d'objet direct, quand c'est un pronom, s'exprime par את décliné, après le verbe.",
           [point("verbe + את décliné", "me, te, le, la…", "",
                  (ex("היא פוגשת אותו.", "Elle le rencontre."), ex("אני בוחרת אותה.", "Je la choisis."),
                   ex("אני שמחתי לראות אתכם.", "J'ai été heureuse de vous voir.")), "pronom_objet:את")],
           "Devant un nom défini, את reste entier : אני רואה את דוד. אתכם et אתכן s'entendent aussi אותכם et "
           "אותכן. " + TOI),
    "ב": ("ב décliné, complément du verbe",
          "Après un verbe construit avec ב (לבחור ב…), le complément s'exprime par ב décliné.",
          [point("verbe + ב décliné", "", "",
                 (ex("הוא בוחר בנעליים השחורות. הוא בוחר בהן.", "Il choisit les chaussures noires. Il les choisit."),),
                 "pronom_objet:ב")],
          TOI),
    "אל": ("אל décliné : à moi, vers moi…",
           "Après un verbe construit avec אל (להתקשר אל, לבוא אל…), la personne s'exprime par אל décliné.",
           [point("verbe + אל décliné", "à moi, vers moi…", "",
                  (ex("אני קורא ספר ואחר כך אני מתקשר אליו.", "Je lis un livre et après je l'appelle."),),
                  "pronom_objet:אל")],
           "« toi » : אליך pour un homme, אלייך pour une femme."),
}

# Cardinaux : (nombre, féminin, masculin) ; le féminin sert aussi à compter (un, deux, trois…).
CARDINALS = [(1, "אחת", "אחד"), (2, "שתיים", "שניים"), (3, "שלוש", "שלושה"), (4, "ארבע", "ארבעה"),
             (5, "חמש", "חמישה"), (6, "שש", "שישה"), (7, "שבע", "שבעה"), (8, "שמונה", "שמונה"),
             (9, "תשע", "תשעה"), (10, "עשר", "עשרה"), (11, "אחת עשרה", "אחד עשר"), (12, "שתים עשרה", "שנים עשר"),
             (13, "שלוש עשרה", "שלושה עשר"), (14, "ארבע עשרה", "ארבעה עשר"), (15, "חמש עשרה", "חמישה עשר"),
             (16, "שש עשרה", "שישה עשר"), (17, "שבע עשרה", "שבעה עשר"), (18, "שמונה עשרה", "שמונה עשר"),
             (19, "תשע עשרה", "תשעה עשר")]
TENS = [(20, "עשרים"), (30, "שלושים"), (40, "ארבעים"), (50, "חמישים"), (60, "שישים"), (70, "שבעים"), (80, "שמונים"),
        (90, "תשעים"), (100, "מאה")]
# Ordinaux : (rang, masc. sing., fém. sing., masc. plur., fém. plur.).
ORDINALS = [("1er", "ראשון", "ראשונה", "ראשונים", "ראשונות"), ("2e", "שני", "שנייה", "שניים", "שניות"),
            ("3e", "שלישי", "שלישית", "שלישיים", "שלישיות"), ("4e", "רביעי", "רביעית", "רביעיים", "רביעיות"),
            ("5e", "חמישי", "חמישית", "חמישיים", "חמישיות"), ("6e", "שישי", "שישית", "שישיים", "שישיות"),
            ("7e", "שביעי", "שביעית", "שביעיים", "שביעיות"), ("8e", "שמיני", "שמינית", "שמיניים", "שמיניות"),
            ("9e", "תשיעי", "תשיעית", "תשיעיים", "תשיעיות"), ("10e", "עשירי", "עשירית", "עשיריים", "עשיריות")]
DAYS = [("dimanche", "יום ראשון"), ("lundi", "יום שני"), ("mardi", "יום שלישי"), ("mercredi", "יום רביעי"),
        ("jeudi", "יום חמישי"), ("vendredi", "יום שישי"), ("samedi", "שבת")]
# Âge : le nombre au féminin (on compte des années) ; un an, deux ans : שנה, שנתיים.
AGES = [(1, "שנה"), (2, "שנתיים"), (3, "שלוש"), (4, "ארבע"), (5, "חמש"), (6, "שש"), (7, "שבע"), (8, "שמונה"),
        (9, "תשע"), (10, "עשר"), (11, "אחת עשרה"), (12, "שתים עשרה"), (15, "חמש עשרה"), (20, "עשרים"),
        (21, "עשרים ואחת"), (30, "שלושים")]


def numbers() -> list[tuple[str, str, str, list[dict], list[dict], str]]:
    return [
        ("concept:0.19", "Les nombres cardinaux : accord et place",
         "Le nombre s'accorde avec le genre du nom compté. Attention : de 3 à 10, c'est la forme en ה qui va avec un "
         "nom masculin. Pour compter (un, deux, trois…), on emploie le féminin.",
         [point("accord en genre", "", "Le nombre prend la forme du genre du nom compté.",
                (ex("שלושה ילדים", "trois enfants"), ex("ארבע מיטות", "quatre lits"))),
          point("אחד / אחת", "un / une", "Un se place après le nom.",
                (ex("ספר אחד", "un livre"), ex("עוגה אחת", "un gâteau"))),
          point("שני / שתי", "deux, devant un nom",
                "Les autres nombres se placent avant le nom ; deux prend alors la forme courte.",
                (ex("שני ספרים", "deux livres"), ex("שתי עוגות", "deux gâteaux"))),
          point("dizaine + ו + unité", "", "On relie l'unité à la dizaine par ו, au genre du nom.",
                (ex("עשרים ואחת", "vingt et un (fém.)"), ex("עשרים ואחד", "vingt et un (masc.)")))],
         [table("De 1 à 19", ["", "féminin", "masculin"], CARDINALS),
          table("Dizaines et cent (même forme aux deux genres)", ["", "forme"], TENS)],
         ""),
        ("concept:0.31", "Les nombres ordinaux : place et accord",
         "L'ordinal se place après le nom et s'accorde avec lui en genre et en nombre, comme un adjectif ; si le nom "
         "porte l'article ה, l'ordinal le porte aussi.",
         [point("nom + ordinal", "", "Après le nom, avec l'article si le nom est défini.",
                (ex("החודש הרביעי", "le quatrième mois"), ex("המכונית השנייה", "la deuxième voiture"))),
          point("au-delà de 10", "", "On emploie le nombre cardinal, après le nom, avec l'article.",
                (ex("הקומה האחת עשרה", "le onzième étage"),))],
         [table("De 1er à 10e", ["", "masc. sing.", "fém. sing.", "masc. plur.", "fém. plur."], ORDINALS),
          table("Les jours de la semaine (avec les ordinaux)", ["", "en hébreu"], DAYS)],
         "Samedi ne se dit pas avec un ordinal : שבת."),
        ("concept:0.23", "L'âge : בן / בת + nombre",
         "Pour dire l'âge : בן (garçon, homme), בת (fille, femme), בני (groupe masculin ou mixte) ou בנות (groupe "
         "féminin), suivi du nombre au féminin, car on compte des années (שנה est féminin).",
         [point("בן / בת / בני / בנות + nombre", "", "Selon la personne dont on dit l'âge.",
                (ex("אני בן חמש עשרה", "J'ai quinze ans."), ex("היא בת עשרים ואחת", "Elle a vingt et un ans."))),
          point("בן כמה אתה? · בת כמה את?", "quel âge as-tu ?", "À un garçon, à une fille.")],
         [table("L'âge", ["", "garçon", "fille"],
                [(f"{n} an{'s' if n > 1 else ''}", f"בן {word}", f"בת {word}") for n, word in AGES])],
         "Un an et deux ans se disent avec שנה et שנתיים, pas avec un nombre."),
    ]


# Mots interrogatifs : (forme, sens, exemple du cours, sa traduction). Les exemples sont des questions des exercices
# (revision_questions.json, interrogative_questions.json).
QUESTION_WORDS = [
    ("מה", "quoi ? que ?", "מה אתה קורא?", "Que lis-tu ?"),
    ("מי", "qui ?", "מי חולה?", "Qui est malade ?"),
    ("איפה", "où ? (lieu où l'on est)", "איפה אתם?", "Où êtes-vous ?"),
    ("לאן", "où ? (destination)", "לאן שלמה טס?", "Où Shlomo part-il en avion ?"),
    ("מאיפה", "d'où ?", "מאיפה אתה?", "D'où es-tu ?"),
    ("מתי", "quand ?", "מתי אתה מגיע?", "Quand arrives-tu ?"),
    ("למה", "pourquoi ?", "למה דוד ממהר?", "Pourquoi David est-il pressé ?"),
    ("איך", "comment ?", "איך הם משלמים?", "Comment paient-ils ?"),
    ("כמה", "combien ?", "כמה עולה האבטיח?", "Combien coûte la pastèque ?"),
    ("איזה / איזו / אילו", "quel ? quelle ? quels ?", "איזה יום?", "Quel jour ?"),
]
WITH_PREPOSITION = [
    ("למי", "à qui ?", "למי יש ספר?", "Qui a un livre ? (mot à mot : à qui y a-t-il un livre ?)"),
    ("את מי", "qui ? (complément direct)", "את מי אתה אוהב?", "Qui aimes-tu ?"),
    ("עם מי", "avec qui ?", "עם מי הוא מדבר?", "Avec qui parle-t-il ?"),
    ("ממי", "à qui ? de qui ? que qui ?", "ממי הם מבקשים ספר?", "À qui demandent-ils un livre ?"),
    ("אל מי", "à qui ? vers qui ?", "אל מי אתה מתקשר אחרי שאתה קורא ספר?",
     "Qui appelles-tu après avoir lu un livre ?"),
    ("על יד מי", "à côté de qui ?", "על יד מי רון ישב בכיתה?", "À côté de qui Ron était-il assis en classe ?"),
    ("על מה", "de quoi ? à quoi ?", "על מה הם מדברים?", "De quoi parlent-ils ?"),
    ("במה", "en quoi ? avec quoi ?", "במה אתה נוסע לפריז?", "En quoi vas-tu à Paris ?"),
    ("עם מה", "avec quoi ?", "עם מה את אוכלת פרוסת לחם אחר כך?", "Avec quoi manges-tu ensuite une tranche de pain ?"),
    ("ממה", "de quoi ?", "ממה הדירה שלהם רחוקה?", "De quoi leur appartement est-il loin ?"),
    ("באיזה / באיזו / באילו", "dans quel(le) ? à quel(le) ?", "באיזו קומה דוד עובד?",
     "À quel étage David travaille-t-il ?"),
    ("לאיזה / לאיזו", "à quel(le) ? dans quel(le) ?", "לאיזו מסעדה רון מחליט להזמין את דנה?",
     "Dans quel restaurant Ron décide-t-il d'inviter Dana ?"),
    ("מאיזה / מאיזו / מאילו", "de quel(le)(s) ?", "מאילו מדינות יש תלמידים בכיתה שלהם?",
     "De quels pays viennent les élèves de leur classe ?"),
    ("עם איזה / עם אילו", "avec quel(le)(s) ?", "עם אילו חברים הם מבלים?", "Avec quels amis sortent-ils ?"),
    ("על איזה / על איזו", "de quel(le) ? sur quel(le) ?", "על איזו פגישה היא מספרת לחברים שלה בארוחת הצהריים?",
     "De quelle réunion parle-t-elle à ses amis au déjeuner ?"),
    ("על יד איזה", "près de quel ?", "על יד איזה שוק תומר ועדן גרים בירושלים?",
     "Près de quel marché Tomer et Eden habitent-ils à Jérusalem ?"),
    ("בן כמה / בת כמה / בני כמה", "quel âge ?", "בן כמה אתה?", "Quel âge as-tu ?"),
    ("עד לאן", "jusqu'où ?", "עד לאן את צריכה לנסוע באוטובוס כדי להגיע למשרד שלך?",
     "Jusqu'où dois-tu aller en bus pour arriver à ton bureau ?"),
]
QUESTION_FILES = ("revision_questions.json", "interrogative_questions.json")


def question_elements() -> list[str]:
    """Les éléments « mot interrogatif » des questions des exercices, qui partagent tous la fiche commune."""
    found = set()
    for name in QUESTION_FILES:
        for utterances in json.loads((DATA_DIR / name).read_text(encoding="utf-8")).values():
            for u in utterances:
                for q in u["questions"]:
                    found.add("interrogatif:" + interrogative_element(q.get("interrogatif") or q["interrogative"]))
    return sorted(found)


def question_card() -> dict:
    course = {
        "intro": "Pour poser une question ouverte, on remplace l'information demandée par un mot interrogatif, placé "
                 "en tête, et on garde le reste de la phrase.",
        "points": [
            point("mot interrogatif + reste de la phrase", "", "La question reprend le verbe et les autres mots de la "
                  "phrase-réponse ; la personne change (je → tu).",
                  (ex("לאן שלמה טס? — שלמה טס לישראל.", "Où Shlomo part-il en avion ? — Shlomo part pour Israël."),
                   ex("מתי אתה מגיע? — אני מגיע אחרי העבודה.", "Quand arrives-tu ? — J'arrive après le travail."))),
            point("préposition + mot interrogatif", "",
                  "La préposition que demande le verbe se place devant le mot interrogatif, jamais en fin de "
                  "question ; ב, ל et מ s'y collent.",
                  (ex("עם מי הוא מדבר? — הוא מדבר עם המנהל שלו.", "Avec qui parle-t-il ? — Il parle avec son chef."),
                   ex("למי יש ספר? — לרוני יש ספר.", "Qui a un livre ? — Roni a un livre."))),
            point("איפה · לאן · מאיפה", "où, vers où, d'où",
                  "איפה pour le lieu où l'on est, לאן pour la destination (verbes de mouvement), מאיפה pour la "
                  "provenance."),
            point("את מי", "qui ? (complément direct)",
                  "Quand on demande le complément direct d'un verbe et que c'est une personne, את reste devant מי.",
                  (ex("את מי אתה אוהב? — אני אוהב את חנה.", "Qui aimes-tu ? — J'aime Hanna."),)),
            point("איזה / איזו / אילו + nom", "quel, quelle, quels",
                  "S'accorde avec le nom qui suit : איזה (masculin singulier), איזו (féminin singulier), אילו "
                  "(pluriel).",
                  (ex("באיזו קומה דוד עובד?", "À quel étage David travaille-t-il ?"),
                   ex("עם אילו חברים הם מבלים?", "Avec quels amis sortent-ils ?"))),
            point("בן כמה / בת כמה", "quel âge ?",
                  "On demande l'âge avec בן (à un garçon), בת (à une fille), בני ou בנות (à un groupe).",
                  (ex("בן כמה אתה? — אני בן עשרים.", "Quel âge as-tu ? — J'ai vingt ans."),)),
        ],
        "tables": [table("Les mots interrogatifs", ["", "sens", "exemple", "traduction"], QUESTION_WORDS),
                   table("Avec une préposition", ["", "sens", "exemple", "traduction"], WITH_PREPOSITION)],
        "note": "Une question ouverte n'est jamais une question en oui / non.",
    }
    return {"type": "interrogatifs", "short": "Les mots interrogatifs et leur préposition",
            "elements": question_elements(), "details": details(course), "course": course}


def details(course: dict) -> str:
    """Le texte suivi du cours (repli de l'affichage)."""
    lines = [course["intro"]] + [" : ".join(p for p in (point["term"], point["meaning"], point["rule"]) if p)
                                 for point in course["points"]]
    lines += [f"{t['title']} : " + " ; ".join(" ".join(c for c in row if c) for row in t["rows"])
              for t in course["tables"]] + [course["note"]]
    return " ".join(line.rstrip(".") + "." for line in lines if line)


def cards() -> dict[str, dict]:
    result = {}
    saved = json.loads(CARDS.read_text(encoding="utf-8"))
    for base, (short, intro, usage, note) in DECLINED.items():
        course = {"intro": intro, "points": usage,
                  "tables": [table("La déclinaison", ["", "forme"], zip(PERSONS, DECLENSIONS[base]))],
                  "note": note}
        if base in FROM_CONCEPT:
            concept = saved[f"concept:{FROM_CONCEPT[base]}"]
            short = concept["short"]
            course.update(intro=concept["course"]["intro"], points=concept["course"]["points"],
                          note=" ".join(n for n in (concept["course"]["note"], TOI) if n))
        result[f"declinaison:{base}"] = {"type": "declinaison", "base": base, "short": short,
                                         "elements": sorted({p["element"] for p in usage}),
                                         "details": details(course), "course": course}
    for key, short, intro, points, tables, note in numbers():
        course = {"intro": intro, "points": points, "tables": tables, "note": note}
        result[key] = {"type": "concept", "concept": key.split(":")[1], "short": short, "details": details(course),
                       "course": course}
    result["interrogatifs"] = question_card()
    return result


def main(args: list[str]) -> None:
    found = cards()
    PREVIEW.write_text(json.dumps(found, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(found)} fiches → {PREVIEW.name}")
    if "--save" in args:
        saved = json.loads(CARDS.read_text(encoding="utf-8"))
        saved.update(found)
        CARDS.write_text(json.dumps(saved, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"→ {CARDS.name} ({len(saved)} fiches)")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1:])
