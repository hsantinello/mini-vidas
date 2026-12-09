"""Registro de eventos da simulação."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Event:
    day: int
    kind: str              # morte, nascimento, roubo, assalto, casamento, migração, doença, grupo, saque, ajuda, cenário...
    text: str
    importance: int = 3    # 1..10
    people: list[int] = field(default_factory=list)
    data: dict = field(default_factory=dict)


class EventLog:
    def __init__(self) -> None:
        self.events: list[Event] = []
        self._new: list[Event] = []

    def add(self, day: int, kind: str, text: str, importance: int = 3, people: list[int] | None = None,
            **data) -> Event:
        e = Event(day, kind, text, importance, people or [], data)
        self.events.append(e)
        self._new.append(e)
        return e

    def flush_new(self) -> list[Event]:
        new, self._new = self._new, []
        return new

    def between(self, d0: int, d1: int) -> list[Event]:
        return [e for e in self.events if d0 <= e.day < d1]

    def count(self, kind: str, d0: int, d1: int) -> int:
        return sum(1 for e in self.events if e.kind == kind and d0 <= e.day < d1)
