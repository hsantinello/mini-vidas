"""Persistência em SQLite: um arquivo por execução em runs/<id>/sim.db."""
from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from .stats import snapshot

if TYPE_CHECKING:
    from ..sim.engine import World

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS daily (day INTEGER PRIMARY KEY, data TEXT);
CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY AUTOINCREMENT, day INTEGER, kind TEXT, text TEXT,
    importance INTEGER, people TEXT, data TEXT);
CREATE INDEX IF NOT EXISTS ev_day ON events(day);
CREATE TABLE IF NOT EXISTS persons (id INTEGER PRIMARY KEY, data TEXT);
CREATE TABLE IF NOT EXISTS diary (id INTEGER PRIMARY KEY AUTOINCREMENT, person_id INTEGER, day INTEGER,
    kind TEXT, text TEXT, source TEXT);
CREATE INDEX IF NOT EXISTS diary_p ON diary(person_id);
CREATE TABLE IF NOT EXISTS reports (id INTEGER PRIMARY KEY AUTOINCREMENT, period TEXT, d0 INTEGER, d1 INTEGER,
    text TEXT, source TEXT);
"""


def person_dict(p, world: "World | None" = None) -> dict:
    d = asdict(p)
    d["memories"] = d["memories"][-60:]
    d["relations"] = {str(k): asdict(v) for k, v in sorted(p.relations.items(), key=lambda x: -abs(x[1].affinity))[:40]}
    if world:
        for k in d["relations"]:
            o = world.people.get(int(k))
            if o:
                d["relations"][k]["name"] = o.name
                d["relations"][k]["alive"] = o.alive and not o.left_city
        d["personality_text"] = p.personality.describe()
        d["wellbeing"] = p.wellbeing
        g = world.groups.get(p.group_id) if p.group_id else None
        d["group"] = {"name": g.name, "kind": g.kind} if g else None
    return d


class Store:
    def __init__(self, run_dir: Path) -> None:
        run_dir.mkdir(parents=True, exist_ok=True)
        self.dir = run_dir
        self.db = sqlite3.connect(run_dir / "sim.db", check_same_thread=False)
        self.db.executescript(SCHEMA)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=OFF")
        self._ev_saved = 0

    @staticmethod
    def new_run_dir(base: Path, scenario: str) -> Path:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        return base / f"{stamp}_{scenario}"

    def set_meta(self, **kv) -> None:
        for k, v in kv.items():
            self.db.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", (k, json.dumps(v, ensure_ascii=False, default=str)))
        self.db.commit()

    def save_day(self, world: "World") -> None:
        snap = snapshot(world)
        self.db.execute("INSERT OR REPLACE INTO daily VALUES (?,?)", (world.day, json.dumps(snap)))
        new = world.log.events[self._ev_saved:]
        self.db.executemany(
            "INSERT INTO events(day,kind,text,importance,people,data) VALUES (?,?,?,?,?,?)",
            [(e.day, e.kind, e.text, e.importance, json.dumps(e.people), json.dumps(e.data, default=str)) for e in new])
        self._ev_saved = len(world.log.events)
        if world.day % 30 == 29:
            self.save_people(world)
            self.db.commit()

    def save_people(self, world: "World") -> None:
        self.db.executemany("INSERT OR REPLACE INTO persons VALUES (?,?)",
                            [(p.id, json.dumps(person_dict(p, world), ensure_ascii=False, default=str))
                             for p in world.people.values()])

    def add_diary(self, person_id: int, day: int, kind: str, text: str, source: str) -> None:
        self.db.execute("INSERT INTO diary(person_id,day,kind,text,source) VALUES (?,?,?,?,?)",
                        (person_id, day, kind, text, source))

    def add_report(self, period: str, d0: int, d1: int, text: str, source: str) -> None:
        self.db.execute("INSERT INTO reports(period,d0,d1,text,source) VALUES (?,?,?,?,?)", (period, d0, d1, text, source))
        self.db.commit()

    def finish(self, world: "World") -> None:
        self.save_people(world)
        self.set_meta(finished=datetime.now().isoformat(), final_day=world.day,
                      llm_spent_usd=round(world.brain.spent, 4) if world.brain else 0,
                      llm_calls=world.brain.calls if world.brain else 0,
                      jev_spent_usd=round(world.daily.spent, 4) if world.daily else 0,
                      jev_calls=world.daily.calls if world.daily else 0,
                      jev_decisions=world.daily.decisions if world.daily else 0,
                      groups=[{"id": g.id, "name": g.name, "kind": g.kind, "leader": g.leader,
                               "members": len(g.members), "founded_day": g.founded_day}
                              for g in world.groups.values()],
                      projects={k: {"started": st["started"], "done": st["done"]} for k, st in world.projects.items()},
                      council=({"kind": world.council.get("kind", "conselho"), "leader": world.council["leader"],
                                "founded": world.council["founded"]} if world.council else None))
        self.db.commit()
