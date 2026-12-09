"""Memória episódica no estilo "Generative Agents": recência × importância × relevância."""
from __future__ import annotations

import math

from .person import Memory, Person

MAX_MEMORIES = 120  # memórias guardadas por pessoa (as triviais antigas são esquecidas)


def remember(p: Person, day: int, text: str, importance: int, tags: list[str] | None = None,
             people: list[int] | None = None) -> None:
    p.memories.append(Memory(day, text, max(1, min(10, importance)), tags or [], people or []))
    if len(p.memories) > MAX_MEMORIES:
        # esquece a memória menos relevante (baixa importância e antiga)
        worst = min(range(len(p.memories) - 10),
                    key=lambda i: p.memories[i].importance * 3 + p.memories[i].day / 30)
        p.memories.pop(worst)
    # memórias fortes mexem com a mente na hora
    if importance >= 8:
        p.mind.trauma = min(1.0, p.mind.trauma + (importance - 7) * 0.05 * (1.2 - p.personality.resilience))


def retrieve(p: Person, day: int, k: int = 8, tags: set[str] | None = None,
             people: set[int] | None = None) -> list[Memory]:
    """Retorna as k memórias mais relevantes agora."""
    if not p.memories:
        return []

    def score(m: Memory) -> float:
        recency = math.exp(-(day - m.day) / 45.0)
        importance = m.importance / 10
        rel = 0.0
        if tags and set(m.tags) & tags:
            rel += 0.6
        if people and set(m.people) & people:
            rel += 0.6
        return recency * 1.0 + importance * 1.2 + rel

    return sorted(p.memories, key=score, reverse=True)[:k]


def recent(p: Person, day: int, days: int = 30, min_importance: int = 1) -> list[Memory]:
    return [m for m in p.memories if day - m.day <= days and m.importance >= min_importance]
