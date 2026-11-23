"""Le tirage des exercices, commun à toutes les tâches qui tirent des phrases (cf. demande explicite du user) : toute
la matière de la leçon choisie et des leçons antérieures, sans cases à cocher ; chaque exercice tiré au hasard,
pondéré par la récence de sa leçon (cf. recency), parmi ceux qui apportent le plus de nouveauté selon le critère de la
tâche (cf. draw : un sujet, un concept, une famille de mot interrogatif…).
"""

import random
from collections.abc import Callable, Hashable, Iterable
from typing import TypeVar

from app.revision_agent.passages import lesson_number

# Le poids d'un exercice est divisé par deux tous les RECENCY_HALF_LIFE leçons d'écart avec la leçon choisie (cf.
# demande explicite du user) : à la leçon 0.20, 1 pour un exercice de 0.20, 0,5 de 0.15, 0,25 de 0.10.
RECENCY_HALF_LIFE = 5

T = TypeVar("T")


def recency(lesson: str, level: int) -> float:
    """Le poids d'un exercice de la leçon lesson (un code « 0.07 », ou un concept « 0.33a ») au niveau level."""
    n = lesson_number(lesson)
    return 0.5 ** ((level - n) / RECENCY_HALF_LIFE) if n is not None and n <= level else 0.0


def draw(items: Iterable[T], level: int, count: int, lesson_of: Callable[[T], str],
         novelty: Callable[[T, list[T]], int] = lambda item, picked: 0,
         allowed: Callable[[T, list[T]], bool] = lambda item, picked: True,
         key: Callable[[T], Hashable] | None = None) -> list[T]:
    """count exercices (moins s'il n'y en a pas assez), dans l'ordre du tirage : chacun tiré au hasard, pondéré par la
    récence de sa leçon (lesson_of, cf. recency), parmi ceux de nouveauté maximale (novelty, au vu des exercices déjà
    pris) ; allowed écarte ceux qui ne peuvent plus être pris ; key, ce qui ne doit jamais revenir deux fois (une même
    phrase, cf. utterances.sentence_key)."""
    pool = [item for item in items if recency(lesson_of(item), level) > 0]
    picked: list[T] = []
    used: set = set()
    while len(picked) < count:
        pool = [item for item in pool if (key is None or key(item) not in used) and allowed(item, picked)]
        if not pool:
            break
        scores = [novelty(item, picked) for item in pool]
        best = max(scores)
        candidates = [item for item, score in zip(pool, scores) if score == best]
        item = random.choices(candidates, weights=[recency(lesson_of(c), level) for c in candidates])[0]
        picked.append(item)
        pool.remove(item)
        if key is not None:
            used.add(key(item))
    return picked
