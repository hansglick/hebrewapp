"""Les rôles des mots clés de chaque élément et leur position dans la phrase (cf. demande explicite du user,
2026-11-18) : les mots de la phrase sont numérotés (TOKEN), et chaque rôle désigne des numéros de mots, ce qui évite de
surligner toutes les copies d'un mot répété.
- ROLES : les rôles de chaque type d'élément et de chaque concept, dans l'ordre des couleurs (jaune, bleu, vert, rose) ;
  ils vont dans la fiche élément (elements.json) ;
- place() : le code place un rôle quand son mot n'apparaît qu'une fois dans la phrase, quand les occurrences
  identiques sont aussi nombreuses que ses copies (dans l'ordre), ou, pour un rôle lié (sujet, mot associé…), à la
  copie la plus proche du premier rôle déjà placé ; sinon le rôle reste « a_placer », pour Sol
  (scripts.build_sentence_roles) ;
- SOL_CONCEPTS : les concepts dont les rôles demandent de comprendre la phrase, placés par Sol.
Une référence est un numéro de mot, ou [numéro, début, fin] pour une partie du mot (une préposition collée…).
"""

import re

TOKEN = re.compile(r"\w+(?:[\"'׳״]\w+)*")
PREFIXES = "והבלמשכ"
UNMARKED = ("implicite", "impersonnel", "")

ROLES = {
    "conjugaison": [("verbe", "verbe conjugué"), ("sujet", "sujet")],
    "preposition": [("forme", "forme déclinée"), ("mot_associe", "mot associé")],
    "pronom_objet": [("forme", "pronom objet"), ("verbe", "verbe complété")],
    "verbe": [("preposition", "préposition"), ("verbe", "verbe")],
    "mot": [("forme", "mot")],
    "interrogatif": [("cible", "cible de la question")],
    "concept": [("mots", "mots du concept")],
    "0.07": [("preposition", "préposition ל"), ("verbe_mouvement", "verbe de mouvement"), ("lieu", "lieu")],
    "0.11": [("marqueur", "אחרי, אחרי ש, אחר כך"), ("suite", "mot qui suit אחרי")],
    "0.33b": [("marqueur", "אפשר, אי אפשר"), ("demande", "l'infinitif qui suit אפשר")],
    "0.14": [("marqueur", "את"), ("verbe", "verbe"), ("cod", "complément d'objet direct")],
    "0.16": [("marqueur", "הכי"), ("qualite", "adjectif ou verbe")],
    "0.17": [("modal", "צריך, יכול"), ("infinitif", "infinitif")],
    "0.19": [("nombre", "nombre"), ("nom", "nom compté")],
    "0.23": [("age", "âge"), ("ben", "בן, בת, בני, בנות")],
    "0.28": [("kol", "כל"), ("defini", "mot défini"), ("indefini", "mot indéfini singulier")],
    "0.29": [("premier", "premier nom (état construit)"), ("second", "second nom")],
    "0.30": [("kedei", "כדי"), ("infinitif", "infinitif")],
    "0.31": [("ordinal", "ordinal"), ("nom", "nom qualifié")],
    "0.38": [("comparatif", "יותר, פחות, מדי"), ("qualite", "caractéristique comparée"),
             ("objet1", "objet de comparaison I"), ("objet2", "objet de comparaison II")],
    "0.38a": [("comparatif", "יותר, פחות"), ("qualite", "caractéristique comparée"),
              ("objet1", "objet de comparaison I"), ("objet2", "objet de comparaison II")],
    "0.38b": [("exces", "מדי, יותר מדי"), ("qualite", "ce qui est en excès"),
              ("sujet", "de qui ou de quoi l'on parle")],
    "0.39": [("karov", "קרוב, רחוק"), ("lieu", "lieu")],
    "0.40b": [("verbe", "לבקש, לשאול"), ("complement", "à qui l'on demande")],
    "0.42b": [("marqueur", "כדאי, לא כדאי"), ("destinataire", "à qui s'adresse le conseil"),
              ("conseil", "le conseil (infinitif)")],
    "0.44": [("perception", "verbe de perception"), ("sujet", "sujet de l'action"), ("action", "verbe d'action")],
}
SOL_CONCEPTS = {"0.14", "0.16", "0.17", "0.29", "0.38", "0.42b", "0.44"}


def role_list(element: str, kind: str) -> list[tuple[str, str]]:
    """Les rôles d'un élément : ceux de son concept s'il en a, sinon ceux de son type."""
    code = element.removeprefix("concept:")
    return ROLES.get(code, ROLES[kind]) if kind == "concept" else ROLES[kind]


def tokens(text: str) -> list[str]:
    return TOKEN.findall(text)


def candidates(words: list[str], spec: str) -> list[list]:
    """Les emplacements possibles d'un mot (« p|mot » : le préfixe p du mot ; plusieurs mots : la suite exacte)."""
    if "|" in spec:
        prefix, word = spec.split("|", 1)
        return [[[i, 0, len(prefix)]] for i, w in enumerate(words) if w == word]
    parts = spec.split()
    if len(parts) > 1:
        size = len(parts)
        return [list(range(i, i + size)) for i in range(len(words) - size + 1) if words[i:i + size] == parts]
    exact = [[i] for i, w in enumerate(words) if w == spec]
    if exact:
        return exact
    if len(spec) == 1:
        return [[[i, 0, 1]] for i, w in enumerate(words) if w.startswith(spec) and len(w) > 1]
    return [[[i, len(w) - len(spec), len(w)]] for i, w in enumerate(words)
            if w.endswith(spec) and 0 < len(w) - len(spec) <= 3 and all(c in PREFIXES for c in w[:-len(spec)])]


def index_of(ref) -> int:
    return ref if isinstance(ref, int) else ref[0]


def place(words: list[str], wanted: dict[str, list[str]], ranks: dict[tuple, tuple[int, int]]) -> tuple[dict, dict]:
    """Les rôles placés ({rôle: [références]}) et ceux qui restent à placer ({rôle: [mots]}).
    ranks : pour chaque (rôle, mot), (rang de cette occurrence, nombre d'occurrences identiques dans la phrase)."""
    chosen: dict[tuple[str, int], list] = {}
    later = []
    for role, specs in wanted.items():
        for k, spec in enumerate(specs):
            found = candidates(words, spec)
            rank, same = ranks.get((role, spec), (0, 1))
            rank += specs[:k].count(spec)
            same = max(same, specs.count(spec))
            if len(found) == 1:
                chosen[(role, k)] = found[0]
            elif found and len(found) == same:
                chosen[(role, k)] = found[rank]
            else:
                later.append((role, k, spec, found))
    # Un mot ambigu prend la copie la plus proche du premier mot placé sans ambiguïté.
    first = next((chosen[(role, k)] for role, specs in wanted.items() for k in range(len(specs))
                  if (role, k) in chosen), None)
    anchor = index_of(first[0]) if first else None
    pending: dict[str, list[str]] = {}
    for role, k, spec, found in later:
        if found and anchor is not None:
            chosen[(role, k)] = min(found, key=lambda c: (abs(index_of(c[0]) - anchor), index_of(c[0]) > anchor))
        else:
            pending.setdefault(role, []).append(spec)
    placed: dict[str, list] = {}
    for role, specs in wanted.items():
        for k in range(len(specs)):
            if (role, k) in chosen:
                placed.setdefault(role, []).extend(chosen[(role, k)])
    return placed, pending
