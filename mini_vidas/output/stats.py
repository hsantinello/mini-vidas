"""Métricas diárias da cidade."""
from __future__ import annotations

from typing import TYPE_CHECKING

from ..agents import behavior

if TYPE_CHECKING:
    from ..sim.engine import World


def gini(values: list[float]) -> float:
    v = sorted(max(0.0, x) for x in values)
    n = len(v)
    if n == 0 or sum(v) == 0:
        return 0.0
    cum = sum((i + 1) * x for i, x in enumerate(v))
    return (2 * cum) / (n * sum(v)) - (n + 1) / n


def snapshot(world: "World") -> dict:
    act = world.active_people()
    n = max(1, len(act))
    d = world.day
    adults = [p for p in act if 18 <= p.age < 65]
    today = []
    for e in reversed(world.log.events):
        if e.day != d:
            break
        today.append(e)
    crimes = sum(1 for e in today if e.kind in ("roubo", "assalto"))
    murders = sum(1 for e in today if e.kind == "morte" and e.data.get("cause") == "assassinato")
    actions: dict[str, int] = {}
    for p in act:
        actions[p.last_action] = actions.get(p.last_action, 0) + 1
    active_hh = [h for h in world.city.households.values() if any(world.people[i].active for i in h.members)]
    return {
        "day": d,
        "population": len(act),
        "births": world.births_today,
        "deaths": world.deaths_today,
        "migrated": sum(1 for p in world.people.values() if p.left_city),
        "dead_total": sum(1 for p in world.people.values() if not p.alive),
        "hunger": round(sum(p.body.hunger for p in act) / n, 4),
        "thirst": round(sum(p.body.thirst for p in act) / n, 4),
        "health": round(sum(p.body.health for p in act) / n, 4),
        "sick": sum(1 for p in act if p.body.illness),
        "mood": round(sum(p.mind.mood for p in act) / n, 4),
        "stress": round(sum(p.mind.stress for p in act) / n, 4),
        "hope": round(sum(p.mind.hope for p in act) / n, 4),
        "morality": round(sum(p.mind.morality for p in act) / n, 4),
        "wellbeing": round(sum(p.wellbeing for p in act) / n, 4),
        "safety_need": round(sum(p.needs.safety for p in act) / n, 4),
        "crimes": crimes,
        "murders": murders,
        "unemployment": round(sum(1 for p in adults if not behavior.workplace_open(p, world)) / max(1, len(adults)), 4),
        "groups": sum(1 for g in world.groups.values() if g.kind != "extinto"),
        "in_groups": sum(1 for p in act if p.group_id),
        "market_food": round(world.city.stock.market_food, 1),
        "food_price": round(world.city.stock.market_price, 2),
        "home_food_per_capita": round(sum(h.food for h in active_hh) / n, 2),
        "gini_money": round(gini([h.money for h in active_hh]), 4),
        "cook_gas": round(sum(1 for h in active_hh if h.cooking == "gás") / max(1, len(active_hh)), 4),
        "cook_wood": round(sum(1 for h in active_hh if h.cooking == "lenha") / max(1, len(active_hh)), 4),
        "cook_raw": round(sum(1 for h in active_hh if h.cooking == "cru") / max(1, len(active_hh)), 4),
        "wood_left": round(world.city.wood / max(1.0, world.city.wood_capacity), 4),
        "gas_price": round(world.city.stock.gas_price, 2),
        "infections": world.infections_today,
        "projects_done": sum(1 for st in world.projects.values() if st["done"] is not None),
        "council": 1 if world.council else 0,
        "unrest": round(world.unrest, 4),
        "crisis": round(world.crisis_level(), 4),
        "actions": actions,
        "llm_decisions": world.llm_today,
        "daily_model_decisions": world.daily_today,
    }
