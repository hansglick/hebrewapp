"""L'assemblage du nouveau modèle de données (cf. demande explicite du user, 2026-11-17) : les éléments à réviser, de
7 types, chacun avec sa fiche élément (data/elements.json) et ses données dans chaque phrase (data/sentence_data.json).
Aucun appel à Sol : tout vient des fichiers déjà construits.
- conjugaison : un modèle binyan × famille × temps (pas un verbe) ; dans la phrase : sujet, genre, nombre, pronom,
  forme, infinitif et sa traduction (phrase_elements.json, sentence_details.json, item_verbe.json) ;
- preposition (préposition déclinée) et pronom_objet : une préposition de base ; dans la phrase : pronom, genre,
  nombre, forme, et le mot associé, ou le verbe complété, l'infinitif + pronom et sa traduction ;
- concept : 23 concepts (0.36, 0.40a et 0.43 retirés : ce sont des déclinaisons) ; dans la phrase : ses mots ; pour
  les nombres cardinaux (0.19) et ordinaux (0.31), les mots relevés sont séparés en « mots » (le nombre, d'après les
  tables de scripts.build_reference_cards) et « nom » (le nom compté ou qualifié) ; pour la direction (0.07), le
  verbe de mouvement et le complément de lieu sont ajoutés (« verbe_mouvement », « complement ») ; pour la
  succession (0.11), les mots sont ramenés à la tournure (אחרי, אחרי ש, אחר כך) : le ש collé est noté « ש » avec son
  mot porteur à part (« porteur »), le nom qui suit אחרי va dans « suite » ;
- les mots clés de chaque occurrence sont rangés en rôles (scripts.element_positions : les rôles de chaque élément
  vont dans sa fiche, « roles ») et désignés par leur numéro dans les mots de la phrase (« tokens ») : verbe et sujet,
  forme et mot associé, préposition et verbe d'un couple ; pour les concepts 0.07, 0.11, 0.19, 0.23, 0.28, 0.30, 0.31,
  0.39 et 0.40b, par le code (listes fermées, couples et pronoms relevés) ; les rôles des concepts de SOL_CONCEPTS et
  les mots ambigus (« a_placer ») sont placés par Sol (data/sentence_roles.json, scripts.build_sentence_roles) ;
- verbe (vocabulaire verbe + préposition) et mot (vocabulaire mot) ; dans la phrase : leur forme ;
- interrogatif : un mot interrogatif avec sa préposition (formes accordées réunies) ; dans la phrase-réponse : la
  question, sa cible, l'indice et la forme exacte (revision_questions.json ≤ 0.30, interrogative_questions.json
  au-delà). Level : la première question du cours qui l'emploie, à défaut la première phrase-réponse.
Une phrase du cours qui en réunit plusieurs (ponctuation finale, répliques) est découpée en phrases simples
(cf. demande explicite du user) : identifiant « <phrase>-1 », « <phrase>-2 »…, traduction découpée de même, et chaque
occurrence rattachée à la phrase simple qui contient ses mots (une question : à la phrase qu'elle interroge).
Le level d'un élément est la leçon de sa première apparition (un concept : sa leçon). Fiches descriptives :
element_cards.json, et expression_topic_texts.json pour les concepts ≤ 0.30 ; toutes les prépositions déclinées et
tous les pronoms objets d'une même base partagent « declinaison:<base> », tous les mots interrogatifs
« interrogatifs ».

Résultat : data/elements.json, {identifiant: {"type", "level", …, "fiche"}} et data/sentence_data.json,
{identifiant de phrase: {"lesson", "he", "fr", "occurrences": [{"element", …}]}} ; aucun autre fichier n'est modifié.

Usage (depuis backend/) : .venv/Scripts/python.exe -m scripts.build_element_data
"""

import json
import re
import sys
from collections import Counter

from app.config import DATA_DIR
from app.data_loader import get_dataset
from scripts.build_completion_items import CONCEPT_LABELS
from scripts.build_interrogative_questions import interrogative_element
from scripts.build_reference_cards import CARDINALS, ORDINALS, TENS
from scripts.build_revision_phrase_analysis import SPEAKER, split_utterances
from scripts.build_sentence_details import PERSON_OF
from scripts.build_sentence_roles import MARKERS
from scripts.build_sentence_roles import bare as unprefixed
from scripts.element_positions import SOL_CONCEPTS, UNMARKED, candidates, index_of, place, role_list, tokens
from scripts.revision_scope import base_lesson, phrase_key, position

ELEMENTS = DATA_DIR / "phrase_elements.json"
EXTRACTION = DATA_DIR / "phrase_extraction.json"
DETAILS = DATA_DIR / "sentence_details.json"
QUESTION_FILES = (DATA_DIR / "revision_questions.json", DATA_DIR / "interrogative_questions.json")
CARDS = DATA_DIR / "element_cards.json"
TOPIC_TEXTS = DATA_DIR / "expression_topic_texts.json"
OUT_ELEMENTS = DATA_DIR / "elements.json"
OUT_SENTENCES = DATA_DIR / "sentence_data.json"
SOL_ROLES = DATA_DIR / "sentence_roles.json"
NIQQUD = re.compile(r"[֑-ׇ]")
HEBREW_WORD = re.compile(r"[א-ת]+")
WORD = re.compile(r"[\wא-ת\"']+")
FRENCH_END = re.compile(r"(?<=[.?!])\s+(?=[A-ZÀ-Ü«\"—–-])")
FRENCH_END_LOOSE = re.compile(r"(?<=[.?!;])\s+")
FRENCH_SPEAKER = re.compile(r"^\s*[-–—]?\s*(?:[A-ZÀ-Ü][\w'’À-ü]+(?: et [A-ZÀ-Ü][\w'’À-ü]+)?\s?:\s*)?")
LINKED = {"preposition": "mot_associe", "pronom_objet": "verbe", "conjugaison": "sujet"}  # le mot lié, qui situe
LINKED_ROLE = {"preposition": "mot_associe", "pronom_objet": "verbe", "conjugaison": "sujet"}  # son rôle
REMOVED_CONCEPTS = {"0.36", "0.40a", "0.43"}  # des déclinaisons (cf. demande explicite du user)
# 0.38 sans le superlatif, qui relève de 0.16 (cf. demande explicite du user) : un relevé de 0.38 avec הכי va à 0.16.
LABELS = {"0.38": "une comparaison ou un excès (plus, moins, trop)"}
# 0.38 scindé en deux (cf. demande explicite du user) : la comparaison (0.38a) et l'excès avec מדי (0.38b). Le relevé et
# ses rôles sont faits sous 0.38, puis répartis : un relevé dont le degré contient מדי va à 0.38b.
SPLIT_038 = {"0.38a": "une comparaison (plus, moins)", "0.38b": "un excès (trop, avec מדי)"}
EXCESS_ROLES = {"comparatif": "exces", "objet1": "sujet"}  # rôles de 0.38 → rôles de 0.38b (objet2 sans objet)
# Relevés erronés écartés après vérification (cf. demande explicite du user) : phrase → éléments.
WRONG = {"0.37:8-2": {"concept:0.14"}}  # « למה את לא לובשת אותה ? » : את y est le pronom « tu », pas la marque du COD
# Un relevé de ces concepts doit contenir ce mot (cf. demande explicite du user) : 0.41 est la demande polie avec
# לקבל, pas le verbe להחליט (מחליט) que la leçon présente aussi.
REQUIRED_WORD = {"0.41": "קבל"}
TYPES = ("conjugaison", "preposition", "pronom_objet", "concept", "verbe", "mot", "interrogatif")
# Les mots-nombres (cf. demande explicite du user) : cardinaux (avec les formes courtes devant un nom) et ordinaux.
NUMBERS = ({w for _, fem, masc in CARDINALS for w in f"{fem} {masc}".split()} | {w for _, w in TENS} |
           {"שני", "שתי", "שתים", "שנים", "אפס", "מאתיים", "מאות", "אלף", "אלפים"})
ORDINAL_WORDS = {w for row in ORDINALS for w in row[1:]} | {"אחרון", "אחרונה", "אחרונים", "אחרונות"}
NUMBER_WORDS = {"0.19": NUMBERS, "0.31": ORDINAL_WORDS}
# La direction (0.07, cf. demande explicite du user) : les verbes de mouvement, et les mots en ל qui ne sont pas un
# lieu.
MOTION_VERBS = {"ללכת", "לנסוע", "להגיע", "לבוא", "להיכנס", "לעלות", "לטוס", "לחזור", "למהר", "לעבור", "לרדת",
                "לצאת", "לרוץ", "לטייל"}
NOT_PLACE = {"לא", "לבד", "לי", "לך", "לו", "לה", "לנו", "לכם", "לכן", "להם", "להן", "לפני", "לכל", "לפעמים"}
PREPOSITIONS = {"ל": "à, pour", "של": "de (appartenance)", "מ": "de, depuis, que", "עם": "avec",
                "את": "marque du complément direct", "ב": "dans, en, à", "אל": "vers, à"}
INTERROGATIVES = {
    "מה": "quoi ? que ?", "מי": "qui ?", "איפה": "où ?", "לאן": "où ? (destination)", "מאיפה": "d'où ?",
    "מתי": "quand ?", "למה": "pourquoi ?", "איך": "comment ?", "כמה": "combien ?", "איזה": "quel, quelle, quels ?",
    "למי": "à qui ?", "את מי": "qui ? (complément direct)", "עם מי": "avec qui ?", "ממי": "à qui ? de qui ? que qui ?",
    "אל מי": "à qui ? vers qui ?", "על יד מי": "à côté de qui ?", "על מה": "de quoi ? à quoi ?",
    "במה": "en quoi ? avec quoi ?", "עם מה": "avec quoi ?", "ממה": "de quoi ?", "באיזה": "dans quel(le) ? à quel(le) ?",
    "לאיזה": "à quel(le) ? dans quel(le) ?", "מאיזה": "de quel(le)(s) ?", "עם איזה": "avec quel(le)(s) ?",
    "על איזה": "de quel(le) ? sur quel(le) ?", "על יד איזה": "près de quel ?", "בן כמה": "quel âge ?",
    "עד לאן": "jusqu'où ?"}


def card_of(key: str, cards: dict, topics: dict) -> str:
    """L'identifiant de la fiche descriptive (préfixé « expression: » si elle vient de expression_topic_texts.json)."""
    if key in cards:
        return key
    return f"expression:{key}" if f"expression:{key}" in topics else ""


def is_number(word: str, numbers: set[str]) -> bool:
    """Le mot est un nombre de la liste, éventuellement précédé de préfixes collés (ו ה ל ב מ ש כ), ou des chiffres."""
    bare = re.sub(r"[()\[\],.;:!?]", "", word)
    if bare.isdigit():
        return True
    return any(bare[k:] in numbers for k in range(0, 3) if all(c in "והלבמשכ" for c in bare[:k]))


def split_numbers(code: str, mots: list[str]) -> dict:
    """Les mots d'un concept de nombres séparés en nombre (« mots ») et nom compté ou qualifié (« nom »)."""
    words = [w for m in mots for w in m.split()]
    return {"mots": [w for w in words if is_number(w, NUMBER_WORDS[code])],
            "nom": [w for w in words if not is_number(w, NUMBER_WORDS[code])]}


def direction(text: str, occurrences: list[dict], verbs: dict) -> dict:
    """Le verbe de mouvement et le complément de lieu d'une direction (0.07) : les couples verbe de mouvement + ל de
    la phrase, à défaut le verbe de mouvement de la phrase (conjugué ou à l'infinitif) et le premier mot en ל qui le
    suit."""
    couples = []
    for o in occurrences:
        verb = o["element"].removeprefix("verbe:")
        if o["element"].startswith("verbe:") and verb.endswith(" ל") and verb.split()[0] in MOTION_VERBS:
            couples.append(o["forme"].split(" … ") if " … " in o["forme"] else o["forme"].split(" ", 1))
    if couples:
        return {"verbe_mouvement": [c[0] for c in couples], "complement": [c[-1] for c in couples]}
    words = HEBREW_WORD.findall(text)
    conjugated = [o for o in occurrences if o["element"].startswith("conjugaison:")]
    motion = {o["forme"] for o in conjugated if o["infinitif"] in MOTION_VERBS} | MOTION_VERBS
    verb = (next((w for w in words if w in motion or w[1:] in motion), None) or
            next((w for w in words if w in {o["forme"] for o in conjugated}), None))

    def place(w: str) -> bool:
        return w.startswith("ל") and len(w) > 2 and w not in NOT_PLACE and w not in verbs and w != verb

    after = words[words.index(verb) + 1:] if verb else words
    complement = next((w for w in after if place(w)), None) or next((w for w in words if place(w)), None)
    return {"verbe_mouvement": [verb] if verb else [], "complement": [complement] if complement else []}


def contains(sentence: str, form: str) -> bool:
    """La phrase contient la forme : mot entier, préfixes collés (ו ה ב ל מ ש כ) admis ; une lettre seule : un mot qui
    commence par elle ; plusieurs mots : la suite exacte."""
    if " " in form.strip():
        return form.strip() in sentence
    words = WORD.findall(sentence)
    if len(form) == 1:
        return any(w.startswith(form) and len(w) > 1 for w in words)
    return any(w == form or (w.endswith(form) and len(w) - len(form) <= 3 and
                             all(c in "והבלמשכ" for c in w[:-len(form)])) for w in words)


def anchors(o: dict, kind: str) -> list[str]:
    """Les mots qui situent une occurrence dans la phrase."""
    if kind == "verbe":
        return o["forme"].split(" … ")
    if kind == "concept":
        return o.get("complement") or (o.get("mots") or []) + (o.get("nom") or [])
    if kind == "interrogatif":
        return o["cible"]
    return [o["forme"]]


def split_sentence(pid: str, s: dict, elements: dict) -> dict:
    """La phrase découpée en phrases simples, chaque occurrence rattachée à celle qui contient ses mots."""
    parts = split_utterances(s["he"])
    if len(parts) < 2:
        for o in s["occurrences"]:
            o.pop("_texte", None)
        return {pid: s}
    french = [f for f in FRENCH_END.split(s["fr"]) if f.strip()]
    if len(french) != len(parts):
        french = [f for f in FRENCH_END_LOOSE.split(s["fr"]) if f.strip()]
    if len(french) != len(parts):
        print(f"traduction non découpée : {pid}")
        french = [s["fr"]] * len(parts)
    french = [FRENCH_SPEAKER.sub("", f).strip().rstrip(";").strip() for f in french]
    result = [{"lesson": s["lesson"], "he": part, "fr": french[i], "origine": pid, "occurrences": []}
              for i, part in enumerate(parts)]
    clean = [" ".join(part.split()) for part in parts]
    seen: Counter = Counter()
    for o in s["occurrences"]:
        kind = elements[o["element"]]["type"]
        text = " ".join(NIQQUD.sub("", o.pop("_texte", "")).split())
        if kind == "interrogatif" and text:
            home = [i for i, c in enumerate(clean) if c in text or text in c]
            if home:
                result[home[0]]["occurrences"].append(o)
                continue
        if kind == "concept" and not o.get("complement"):
            # Un concept peut réunir des mots de plusieurs phrases : chaque phrase reçoit les siens.
            for field in ("mots", "nom"):
                words = o.get(field) or []
                for rank, w in enumerate(words):
                    home = [i for i, part in enumerate(parts) if contains(part, w)]
                    repeat = words[:rank].count(w)
                    if len(home) == words.count(w):
                        home = [home[repeat]]
                    for i in home or [0]:
                        piece = next((x for x in result[i]["occurrences"] if x.get("_de") is o), None)
                        if piece is None:
                            piece = {**o, "mots": [], **({"nom": []} if "nom" in o else {}), "_de": o}
                            result[i]["occurrences"].append(piece)
                        piece[field].append(w)
                    if not home:
                        print(f"mot de concept introuvable : {pid} {o['element']} {w}")
            continue
        found = anchors(o, kind)
        home = [i for i, part in enumerate(parts) if all(contains(part, a) for a in found)]
        exact = [i for i in home if all(a in WORD.findall(parts[i]) or " " in a for a in found)]
        home = exact or home
        linked = o.get(LINKED.get(kind, ""), "")
        if len(home) > 1 and linked and linked not in ("implicite", "impersonnel"):
            home = [i for i in home if contains(parts[i], linked)] or home
        same = sum(1 for x in s["occurrences"] if x["element"] == o["element"] and
                   anchors(x, elements[x["element"]]["type"]) == found)
        key = (o["element"], tuple(found))
        if not home:
            best = max(range(len(parts)), key=lambda i: sum(contains(parts[i], a) for a in found))
            print(f"occurrence mal située : {pid} {o['element']} {found} → phrase {best + 1}")
            home = [best]
        elif len(home) == same:
            home = [home[seen[key]]]
        elif same > 1 or kind != "mot":
            home = [home[min(seen[key], len(home) - 1)]]
        seen[key] += 1
        for i in home:  # un mot de vocabulaire présent dans plusieurs phrases simples compte dans chacune
            result[i]["occurrences"].append(dict(o))
    for r in result:
        for o in r["occurrences"]:
            o.pop("_de", None)
    return {f"{pid}-{i + 1}": r for i, r in enumerate(result)}


def succession(mots: list[str]) -> dict:
    """La tournure de la succession (0.11, cf. demande explicite du user) : אחר כך, אחרי ש (le ש est collé au mot
    porteur, gardé à part) ou אחרי (le nom qui suit, gardé à part)."""
    words = [w for m in mots for w in m.split()]
    if "כך" in words:
        return {"mots": ["אחר כך"]}
    if "אחרי" not in words:
        return {"mots": words}
    rest = words[words.index("אחרי") + 1:]
    if rest and rest[0].startswith("ש"):
        return {"mots": ["אחרי", "ש"], "porteur": rest[0]}
    return {"mots": ["אחרי"], **({"suite": rest} if rest else {})}


AGE_WORDS = {"בן", "בת", "בני", "בנות"}
NEAR_FAR = {f"{base}{end}" for base in ("קרוב", "רחוק") for end in ("", "ה", "ים", "ות")}
ASK_VERBS = ("לבקש", "לשאול")


def bare(word: str) -> str:
    """Le mot sans le ו de liaison."""
    return word[1:] if word.startswith("ו") and len(word) > 2 else word


def following(text: str, word: str) -> str:
    """Le mot qui suit « word » dans la phrase."""
    words = WORD.findall(text)
    return next((words[i + 1] for i, w in enumerate(words[:-1]) if w == word), "")


def preposition_part(preposition: str, word: str) -> str:
    """La préposition dans le mot qui la porte : « p|mot » pour une préposition collée, le mot entier sinon."""
    if len(preposition) == 1 and word not in PERSON_OF and bare(word).startswith(preposition) and \
            " " not in word:
        return f"{word[:len(word) - len(bare(word)) + 1]}|{word}"
    return word


def roles(o: dict, text: str, occurrences: list[dict]) -> dict:
    """Les rôles des mots clés de l'occurrence (cf. demande explicite du user), {} si le code ne sait pas."""
    element = o["element"]
    if element.startswith("verbe:"):
        parts = o["forme"].split(" … ")
        preposition = element.split()[-1]
        if len(parts) == 1:
            return {}
        return {"préposition": [preposition_part(preposition, parts[-1])], "verbe": [parts[0]]}
    code = element.removeprefix("concept:")
    words = [w for m in o.get("mots", []) for w in m.split()]
    if code == "0.23":
        return {"âge": [w for w in words if w not in AGE_WORDS], "בן / בת": [w for w in words if w in AGE_WORDS]}
    if code == "0.28":
        kol = [w for w in words if w.endswith("כל")]
        rest = [w for w in words if not w.endswith("כל")] or [following(text, k) for k in kol[:1] if following(text, k)]
        return {"כל": kol, "mot défini": [w for w in rest if bare(w).startswith("ה")],
                "mot indéfini": [w for w in rest if not bare(w).startswith("ה")]}
    if code == "0.33b":  # le mot qui suit אפשר : l'infinitif de la demande (cf. demande explicite du user)
        marker = [w for w in words if bare(w) in ("אפשר", "אי")]
        last = next((w for w in reversed(marker) if bare(w) == "אפשר"), "")
        return {"marqueur": marker, "demande": [following(text, last)] if last and following(text, last) else []}
    if code == "0.30":
        kedei = [w for w in words if bare(w) == "כדי"]
        rest = [w for w in words if bare(w) != "כדי"] or [following(text, k) for k in kedei[:1] if following(text, k)]
        return {"כדי": kedei, "infinitif": rest}
    if code == "0.39":
        return {"קרוב / רחוק": [w for w in words if bare(w) in NEAR_FAR],
                "lieu": [w for w in words if bare(w) not in NEAR_FAR]}
    if code == "0.40b":
        complements = []
        for x in occurrences:
            parts = x.get("forme", "").split(" … ")
            if x["element"].startswith(tuple(f"verbe:{v} " for v in ASK_VERBS)) and parts[0] in words:
                complements.append(parts[-1])
            elif x["element"].startswith("pronom_objet:") and x.get("verbe") in words:
                complements.append(x["forme"])
        if not complements:  # pas de couple relevé : « את X » ou une forme déclinée juste après le verbe
            for w in words:
                after = following(text, w)
                if after == "את" and following(text, after):
                    complements.append(f"את {following(text, after)}")
                elif after in PERSON_OF:
                    complements.append(after)
        return {"verbe": words, "complément": list(dict.fromkeys(complements))}
    return {}


def expand(words: list[str], specs: list[str]) -> list[str]:
    """Les mots cherchés, sans ponctuation : un groupe de mots absent tel quel de la phrase est cherché mot par mot ;
    un symbole sans lettre (₪) est ignoré."""
    result = []
    for spec in specs:
        spec = " ".join(re.sub(r"[(),.;:!?]", " ", spec).split())
        if not re.search(r"\w", spec):
            continue
        parts = spec.split()
        if len(parts) > 1 and not any(words[i:i + len(parts)] == parts for i in range(len(words))):
            result += parts
        elif spec:
            result.append(spec)
    return result


def wanted_roles(o: dict, kind: str, text: str, occurrences: list[dict]) -> dict[str, list[str]]:
    """Les mots de chaque rôle de l'occurrence, d'après les données relevées ; {} pour un concept placé par Sol."""
    code = o["element"].removeprefix("concept:")
    if kind == "conjugaison":
        return {"verbe": [o["forme"]], "sujet": [o["sujet"]] if o["sujet"] not in UNMARKED else []}
    if kind == "preposition":
        return {"forme": [o["forme"]], "mot_associe": [o["mot_associe"]] if o.get("mot_associe") else []}
    if kind == "pronom_objet":
        return {"forme": [o["forme"]], "verbe": [o["verbe"]] if o.get("verbe") else []}
    if kind == "verbe":
        found = roles(o, text, occurrences)
        return ({"preposition": found["préposition"], "verbe": found["verbe"]} if found else
                {"preposition": [], "verbe": o["forme"].split(" … ")})
    if kind == "mot":
        return {"forme": [o["forme"]]}
    if kind == "interrogatif":
        return {"cible": o["cible"]}
    if code in SOL_CONCEPTS:
        return {}
    if code == "0.07":
        return {"preposition": [preposition_part("ל", w) for w in o["complement"]],
                "verbe_mouvement": o["verbe_mouvement"], "lieu": o["complement"]}
    if code == "0.11":
        return {"marqueur": [m for m in o["mots"] if m != "ש"] + ([f"ש|{o['porteur']}"] if "porteur" in o else []),
                "suite": o.get("suite", [])}
    if code in ("0.19", "0.31"):
        return {"nombre" if code == "0.19" else "ordinal": o["mots"], "nom": o.get("nom", [])}
    found = roles(o, text, occurrences)
    if found:
        return dict(zip([r for r, _ in role_list(o["element"], kind)], found.values()))
    return {"mots": o["mots"]}


def following_after(words: list[str], marker: list) -> list:
    """Le mot qui suit אחרי (0.11, cf. demande explicite du user), qui donne la structure de la phrase : le nom
    (אחרי השיעור), ou le reste du mot porteur du ש (אחרי שאני → אני) ; rien après אחר כך."""
    after = [r for r in marker if isinstance(r, int) and unprefixed(words[r]) == "אחרי"]
    if not after:
        return []
    carrier = next((r for r in marker if isinstance(r, list)), None)
    if carrier:
        return [[carrier[0], carrier[2], len(words[carrier[0]])]]
    return [after[0] + 1] if after[0] + 1 < len(words) else []


def pair(forms: list[str], described: list[dict]) -> list[dict]:
    """La description de chaque forme relevée, dans l'ordre (une forme répétée prend la description suivante)."""
    left = list(described)
    result = []
    for form in forms:
        found = next((d for d in left if d["forme"] == form), None)
        if found is None:
            raise SystemExit(f"forme sans description : {form}")
        left.remove(found)
        result.append(found)
    return result


def first_course_question(element: str, questions: list[tuple[str, list[str]]]) -> str:
    """La leçon de la première question du cours qui emploie le mot interrogatif (formes accordées comprises)."""
    for lesson, words in questions:
        for i in range(len(words)):
            size = len(element.split())
            group = " ".join(words[i:i + size])
            if interrogative_element(group) == element or interrogative_element(group.removeprefix("ו")) == element:
                return lesson
    return ""


def main() -> None:
    data = json.loads(ELEMENTS.read_text(encoding="utf-8"))
    old, phrases = data["elements"], data["phrases"]
    extraction = json.loads(EXTRACTION.read_text(encoding="utf-8"))["phrases"]
    details = json.loads(DETAILS.read_text(encoding="utf-8"))
    cards = json.loads(CARDS.read_text(encoding="utf-8"))
    topics = json.loads(TOPIC_TEXTS.read_text(encoding="utf-8"))
    course, verbs = get_dataset("phrase"), get_dataset("verbe")
    elements: dict[str, dict] = {}
    sentences: dict[str, dict] = {}

    def new_id(key: str) -> str:
        e = old[key]
        if e["type"] == "conjugaison":
            return f"conjugaison:{e['binyan']}:{e['famille']}:{e['temps']}"
        if e["type"] == "verbe_prep":
            return f"verbe:{e['verbe']} {e['preposition']}"
        return key

    def level(key: str, lesson: str) -> None:
        if position(lesson) < position(elements[key]["level"]):
            elements[key]["level"] = lesson

    for key, e in old.items():
        kind = e["type"]
        target = new_id(key)
        if kind == "concept" and key.split(":")[1] in REMOVED_CONCEPTS:
            continue
        if target in elements:
            level(target, e["level"])
            if kind == "conjugaison":
                elements[target]["verbes"].append(e["verbe"])
            continue
        if kind == "conjugaison":
            entry = {"binyan": e["binyan"], "famille": e["famille"], "temps": e["temps"], "verbes": [e["verbe"]]}
        elif kind in ("preposition", "pronom_objet"):
            entry = {"base": e["he"], "fr": PREPOSITIONS[e["he"]]}
        elif kind == "concept":
            code = key.split(":")[1]
            entry = {"concept": code, "libelle": LABELS.get(code, CONCEPT_LABELS[code])}
        elif kind == "verbe_prep":
            kind, entry = "verbe", {"he": f"{e['verbe']} {e['preposition']}", "fr": e["fr"]}
        else:
            entry = {"he": e["he"], "fr": e["fr"], "nature": e["nature"]}
        card = {"conjugaison": target, "preposition": f"declinaison:{e.get('he')}",
                "pronom_objet": f"declinaison:{e.get('he')}", "concept": key}.get(kind, "")
        elements[target] = {"type": kind, "level": e["level"], **entry,
                            "fiche": card_of(card, cards, topics) if card else ""}

    for p in phrases:
        lesson, index = p["id"].split(":")
        described = details.get(p["id"], {"verbes": [], "prepositions": [], "pronoms": []})
        forms = {t: [e["surface"] for e in p["elements"] if old[e["id"]]["type"] == t]
                 for t in ("conjugaison", "preposition", "pronom_objet")}
        paired = {"conjugaison": pair(forms["conjugaison"], described["verbes"]),
                  "preposition": pair(forms["preposition"], described["prepositions"]),
                  "pronom_objet": pair(forms["pronom_objet"], described["pronoms"])}
        concept_words = {c["id"]: c["mots"] for c in extraction[p["id"]]["concepts"]}
        occurrences = []
        for e in p["elements"]:
            source, target = old[e["id"]], new_id(e["id"])
            kind = source["type"]
            if target not in elements:  # concept retiré
                continue
            occurrence = {"element": target}
            if kind == "conjugaison":
                d = paired[kind].pop(0)
                occurrence.update(sujet=d["sujet"], pronom=d["pronom"], genre=d["genre"], nombre=d["nombre"],
                                  forme=e["surface"], infinitif=source["verbe"],
                                  traduction=verbs[source["verbe"]]["traduction"])
            elif kind == "preposition":
                d = paired[kind].pop(0)
                occurrence.update(pronom=d["pronom"], genre=d["genre"], nombre=d["nombre"],
                                  mot_associe=d["mot_associe"], forme=e["surface"])
            elif kind == "pronom_objet":
                d = paired[kind].pop(0)
                occurrence.update(pronom=d["pronom"], genre=d["genre"], nombre=d["nombre"], verbe=d["verbe"],
                                  infinitif_pronom=d["infinitif_pronom"], traduction=d["traduction"],
                                  forme=e["surface"])
            elif kind == "concept":
                code = e["id"].split(":", 1)[1]
                occurrence["mots"] = concept_words.get(code, e["surface"].split())
                if code in NUMBER_WORDS:
                    occurrence.update(split_numbers(code, occurrence["mots"]))
                    if not occurrence["mots"]:
                        print(f"aucun nombre reconnu : {p['id']} {code} {occurrence['nom']}")
            else:
                occurrence["forme"] = e["surface"]
            occurrences.append(occurrence)
            level(target, lesson)
        for occurrence in occurrences:
            if occurrence["element"] == "concept:0.07":
                occurrence.update(direction(NIQQUD.sub("", p["he"]), occurrences, verbs))
                if not any(o["element"].startswith("verbe:") and o["element"].endswith(" ל") and
                           o["element"].split(":")[1].split()[0] in MOTION_VERBS for o in occurrences):
                    print(f"direction sans couple : {p['id']} {occurrence['verbe_mouvement']} "
                          f"{occurrence['complement']}")
        sentences[p["id"]] = {"lesson": lesson, "he": NIQQUD.sub("", p["he"]),
                              "fr": course[lesson][int(index)]["french"].strip(), "occurrences": occurrences}

    # Mots interrogatifs : les questions des exercices, rattachées à leur phrase-réponse.
    course_questions = [(code, HEBREW_WORD.findall(NIQQUD.sub("", item["hebrew"])))
                        for code in sorted({s["lesson"] for s in sentences.values()}, key=position)
                        for item in course[code] if "?" in item["hebrew"]]  # le chapitre 0 seulement
    seen = set()
    for path in QUESTION_FILES:
        for phrase, utterances in sorted(json.loads(path.read_text(encoding="utf-8")).items(),
                                         key=lambda kv: phrase_key(kv[0])):
            for u in utterances:
                for q in u["questions"]:
                    if (phrase, q["question"]) in seen or phrase not in sentences:
                        continue
                    if not (q.get("target") or q.get("cible")):
                        print(f"question sans cible, écartée : {phrase} {q['question']}")
                        continue
                    seen.add((phrase, q["question"]))
                    group = " ".join((q.get("interrogatif") or q["interrogative"]).split())
                    element = interrogative_element(group)
                    target = f"interrogatif:{element}"
                    lesson = phrase.split(":")[0]
                    if target not in elements:
                        elements[target] = {"type": "interrogatif", "level": first_course_question(element,
                                                                                                   course_questions)
                                            or lesson, "he": element, "fr": INTERROGATIVES[element], "formes": [],
                                            "fiche": "interrogatifs"}
                    form = " ".join(group.split()[:len(element.split())])
                    if form not in elements[target]["formes"]:
                        elements[target]["formes"].append(form)
                    sentences[phrase]["occurrences"].append(
                        {"element": target, "question": q["question"], "cible": q.get("target") or q["cible"],
                         "indice": q["hint"], "forme": form, "_texte": u.get("text", "")})

    before = len(sentences)
    sentences = {k: v for pid, s in sentences.items() for k, v in split_sentence(pid, s, elements).items()}
    print(f"{before} phrases du cours → {len(sentences)} phrases simples")
    # Les rôles et leur position (après le découpage : la tournure seule ne situe pas la phrase simple).
    answers = json.loads(SOL_ROLES.read_text(encoding="utf-8")) if SOL_ROLES.exists() else {}
    status: Counter = Counter()
    for pid, s in sentences.items():
        words = tokens(s["he"])
        s["tokens"] = words
        wanted = []
        for o in s["occurrences"]:
            if o["element"] == "concept:0.11":
                o.update(succession(o["mots"]))
            if o["element"] == "concept:0.38" and any(w.removeprefix("ו") == "הכי"
                                                      for m in o["mots"] for w in m.split()):
                o["element"] = "concept:0.16"  # le superlatif ; supprimé plus bas s'il fait double emploi
            kind = elements[o["element"]]["type"]
            wanted.append({role: expand(words, specs)
                           for role, specs in wanted_roles(o, kind, s["he"], s["occurrences"]).items()})
        for k in reversed(range(len(s["occurrences"]))):
            o = s["occurrences"][k]
            code = o["element"].removeprefix("concept:")
            if o["element"] in WRONG.get(pid, set()) or (
                    code in REQUIRED_WORD and not any(REQUIRED_WORD[code] in m for m in o.get("mots", []))):
                del s["occurrences"][k], wanted[k]
        superlatives = [k for k, o in enumerate(s["occurrences"]) if o["element"] == "concept:0.16"]
        for k in reversed(superlatives[1:]):  # un relevé de 0.38 passé à 0.16 en double d'un relevé de 0.16
            del s["occurrences"][k], wanted[k]
        seen_rank: Counter = Counter()
        element_rank: Counter = Counter()
        for o, want in zip(s["occurrences"], wanted):
            kind = elements[o["element"]]["type"]
            ranks = {}
            for role, specs in want.items():
                for spec in set(specs):
                    key = (o["element"], role, spec)
                    same = sum(1 for x, w in zip(s["occurrences"], wanted)
                               if x["element"] == o["element"] and spec in w.get(role, []))
                    ranks[(role, spec)] = (seen_rank[key], same)
                    seen_rank[key] += 1
            placed, pending = place(words, want, ranks)
            code = o["element"].removeprefix("concept:")
            if kind == "concept" and code in SOL_CONCEPTS:
                pending = {role: [] for role, _ in role_list(o["element"], kind)}
            answer = answers.get(pid, {}).get(f"{o['element']}#{element_rank[o['element']]}")
            element_rank[o["element"]] += 1
            if answer is not None:  # Sol a répondu : un rôle qu'il laisse vide est un rôle facultatif absent
                placed.update(answer)
                pending = {}
                if code in MARKERS:  # le mot clé seul, sans la particule collée (שאת → את, שצריך → צריך)
                    role = MARKERS[code][0]
                    placed[role] = [r if unprefixed(words[r]) == words[r] else
                                    [r, len(words[r]) - len(unprefixed(words[r])), len(words[r])]
                                    for r in placed.get(role, [])]
            for field in ("verbe_mouvement", "complement", "nom", "porteur", "suite", "roles", "a_placer"):
                o.pop(field, None)
            order = [role for role, _ in role_list(o["element"], kind)]
            if o["element"] == "concept:0.11":
                placed["suite"] = following_after(words, placed.get("marqueur", []))
            o["roles"] = {role: placed[role] for role in order if placed.get(role)}
            if pending:
                o["a_placer"] = pending
            status[("sol" if kind == "concept" and code in SOL_CONCEPTS else kind,
                    "à placer" if pending else "placé")] += 1
        # Deux verbes (ou formes) qui se disputent des sujets (mots liés) identiques les reçoivent dans l'ordre.
        groups: dict[tuple, list] = {}
        for o, want in zip(s["occurrences"], wanted):
            role = LINKED_ROLE.get(elements[o["element"]]["type"])
            if role and len(want.get(role, [])) == 1 and o["roles"].get(role) and o["roles"]:
                groups.setdefault((role, want[role][0]), []).append(o)
        for (role, spec), group in groups.items():
            found = candidates(words, spec)
            if len(group) > 1 and len(found) == len(group):
                group.sort(key=lambda x: index_of(next(iter(x["roles"].values()))[0]))
                for o, choice in zip(group, found):
                    o["roles"][role] = choice
        for o in s["occurrences"]:
            if o["element"] == "concept:0.38":
                excess = any(unprefixed(words[index_of(r)]) == "מדי" for r in o["roles"].get("comparatif", []))
                o["element"] = "concept:0.38b" if excess else "concept:0.38a"
                if excess:
                    o["roles"] = {EXCESS_ROLES.get(role, role): v for role, v in o["roles"].items() if role != "objet2"}
    for code, label in SPLIT_038.items():
        elements[f"concept:{code}"] = {**elements["concept:0.38"], "concept": code, "libelle": label,
                                       "fiche": f"concept:{code}"}
    del elements["concept:0.38"]
    for kind in TYPES[:-1] + ("interrogatif", "sol"):
        print(f"positions {kind} : {status[(kind, 'placé')]} placées, {status[(kind, 'à placer')]} à placer")
    # Le nom du locuteur en tête de réplique (« איציק: », « Itzik : ») est retiré des phrases d'exercice (cf. demande
    # explicite du user) ; un début de phrase qui porte un élément (« המוכר עונה: ») est une vraie phrase, gardé.
    removed = 0
    for s in sentences.values():
        found = SPEAKER.match(s["he"])
        size = len(tokens(found.group())) if found else 0
        refs = [r for o in s["occurrences"] for v in o["roles"].values() for r in v]
        if not size or any(index_of(r) < size for r in refs):
            continue
        s["he"], s["tokens"] = s["he"][found.end():], s["tokens"][size:]
        s["fr"] = FRENCH_SPEAKER.sub("", s["fr"]).strip()
        for o in s["occurrences"]:
            o["roles"] = {role: [r - size if isinstance(r, int) else [r[0] - size, r[1], r[2]] for r in v]
                          for role, v in o["roles"].items()}
        removed += 1
    print(f"nom du locuteur retiré dans {removed} phrases")
    for key, e in elements.items():
        e["roles"] = [{"id": role, "libelle": label} for role, label in role_list(key, e["type"])]
    rank = {t: i for i, t in enumerate(TYPES)}
    elements = {k: elements[k] for k in sorted(elements, key=lambda k: (rank[elements[k]["type"]],
                                                                        position(base_lesson(elements[k]["level"])),
                                                                        k))}
    OUT_ELEMENTS.write_text(json.dumps(elements, ensure_ascii=False, indent=1), encoding="utf-8")
    OUT_SENTENCES.write_text(json.dumps(sentences, ensure_ascii=False, indent=1), encoding="utf-8")
    nouns = Counter(w for s in sentences.values() for o in s["occurrences"] for w in o.get("nom", []))
    print("noms comptés ou qualifiés :", " ; ".join(f"{w} ×{n}" for w, n in nouns.most_common()))
    occurrences = Counter(o["element"] for s in sentences.values() for o in s["occurrences"])
    for t in TYPES:
        keys = [k for k, e in elements.items() if e["type"] == t]
        print(f"{t} : {len(keys)} éléments, {sum(occurrences[k] for k in keys)} occurrences, "
              f"{sum(1 for k in keys if not elements[k]['fiche'] and t not in ('mot', 'verbe'))} sans fiche")
    print(f"{len(sentences)} phrases, {sum(1 for s in sentences.values() if not s['occurrences'])} sans occurrence "
          f"→ {OUT_ELEMENTS.name}, {OUT_SENTENCES.name}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
