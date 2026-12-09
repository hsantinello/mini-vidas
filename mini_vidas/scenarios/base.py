"""Interface de cenário + carregador de cenários em YAML."""
from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import yaml

from ..agents.memory import remember
from ..config import DAYS_PER_MONTH, DAYS_PER_YEAR

if TYPE_CHECKING:
    from ..sim.engine import World

SCENARIO_DIR = Path(__file__).resolve().parent


class Scenario:
    name = "baseline"
    title = "Cidade normal"
    description = "Uma cidade comum, sem nenhuma crise. Serve de controle para comparação."

    def on_start(self, world: "World") -> None:
        pass

    def on_day(self, world: "World") -> None:
        pass

    # utilidades para cenários
    def announce(self, world: "World", text: str, importance: int = 9, memory: str | None = None) -> None:
        """Evento que todo mundo fica sabendo."""
        world.log.add(world.day, "cenário", text, importance)
        for p in world.active_people():
            if p.age >= 6:
                remember(p, world.day, memory or text, importance, ["cenário"])


def parse_when(v) -> int:
    """Aceita 120, '120', 'mes 3', 'ano 2', 'ano 2 mes 6'."""
    if isinstance(v, int):
        return v
    s = str(v).lower().replace("ê", "e").split()
    day, i = 0, 0
    while i < len(s):
        if s[i] in ("ano", "year") and i + 1 < len(s):
            day += (int(s[i + 1]) - 1) * DAYS_PER_YEAR
            i += 2
        elif s[i] in ("mes", "month") and i + 1 < len(s):
            day += (int(s[i + 1]) - 1) * DAYS_PER_MONTH
            i += 2
        elif s[i] in ("dia", "day") and i + 1 < len(s):
            day += int(s[i + 1]) - 1
            i += 2
        else:
            day += int(s[i])
            i += 1
    return day


class YamlScenario(Scenario):
    """Cenário declarativo. Exemplo em scenarios/*.yaml."""

    def __init__(self, data: dict) -> None:
        self.name = data.get("name", "custom")
        self.title = data.get("title", self.name)
        self.description = data.get("description", "")
        self.start_rules = data.get("rules", {})
        self.timeline = sorted(
            [dict(t, day=parse_when(t.get("when", 0))) for t in data.get("timeline", [])], key=lambda t: t["day"])
        self.start_text = data.get("announcement")

    def _apply(self, world: "World", rules: dict) -> None:
        for k, v in rules.items():
            if hasattr(world.city.rules, k):
                setattr(world.city.rules, k, v)
            elif k == "market_food_multiplier":
                world.city.stock.market_food *= v
            elif k == "medicine_multiplier":
                world.city.stock.medicine *= v
            elif k == "generators_fail":
                for hh in world.city.households.values():
                    hh.has_generator = False
            else:
                world.city.rules.extra[k] = v

    def on_start(self, world: "World") -> None:
        self._apply(world, self.start_rules)
        if self.start_text:
            self.announce(world, self.start_text)

    def on_day(self, world: "World") -> None:
        for t in self.timeline:
            if t["day"] == world.day:
                self._apply(world, t.get("rules", {}))
                if t.get("event"):
                    self.announce(world, t["event"], t.get("importance", 8))


def load_scenario(name: str) -> Scenario:
    if name in ("baseline", "normal", ""):
        return Scenario()
    if name == "no_electricity":
        from .no_electricity import NoElectricity
        return NoElectricity()
    path = Path(name)
    if not path.exists():
        path = SCENARIO_DIR / f"{name}.yaml"
    if not path.exists():
        raise SystemExit(f"Cenário '{name}' não encontrado. Disponíveis: {', '.join(list_scenarios())}")
    return YamlScenario(yaml.safe_load(path.read_text(encoding="utf-8")))


def list_scenarios() -> list[str]:
    return ["baseline", "no_electricity"] + sorted(p.stem for p in SCENARIO_DIR.glob("*.yaml"))
