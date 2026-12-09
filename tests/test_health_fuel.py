from mini_vidas.config import SimConfig
from mini_vidas.scenarios.base import load_scenario
from mini_vidas.sim import health
from mini_vidas.sim.engine import World


def _world(seed=4):
    return World(SimConfig(population=60, years=1, seed=seed, use_llm=False), load_scenario("baseline"))


def _family(w):
    return next(h for h in w.city.households.values() if len(h.members) >= 3)


def test_flu_spreads_at_home_but_not_to_immune(monkeypatch):
    monkeypatch.setitem(health.BETA, "gripe", (5.0, 0.0, 0.0))  # garante transmissão em casa
    w = _world()
    hh = _family(w)
    a, b, c = (w.people[i] for i in hh.members[:3])
    for p in (a, b, c):
        p.body.illness, p.body.illness_severity = None, 0.0
    a.body.illness, a.body.illness_severity = "gripe", 0.3
    c.body.immune["gripe"] = w.day + 100
    w._reset_daily()
    health.spread(w)
    assert b.body.illness == "gripe"
    assert c.body.illness is None
    assert w.infections_today >= 1


def test_cooking_falls_back_from_gas_to_wood_to_raw():
    w = _world()
    hh = _family(w)
    hh.food = 50
    hh.gas, hh.firewood = 5.0, 0.0
    w._cook(hh, 3)
    assert hh.cooking == "gás"
    hh.gas, hh.firewood = 0.0, 20.0
    w._cook(hh, 3)
    assert hh.cooking == "lenha" and hh.firewood < 20
    hh.gas, hh.firewood = 0.0, 0.0
    w._cook(hh, 3)
    assert hh.cooking == "cru"


def test_without_gas_supply_town_turns_to_firewood():
    w = World(SimConfig(population=60, years=1, seed=2, use_llm=False), load_scenario("no_electricity"))
    for _ in range(240):
        w.step()
    hhs = [h for h in w.city.households.values() if any(w.people[i].active for i in h.members)]
    assert sum(h.cooking == "lenha" for h in hhs) > len(hhs) / 2
    assert w.city.wood < w.city.wood_capacity


def test_town_organizes_and_builds_after_government_falls():
    w = World(SimConfig(population=80, years=3, seed=1, use_llm=False), load_scenario("no_electricity"))
    for _ in range(3 * 360):
        w.step()
    assert w.council is not None
    done = [k for k, st in w.projects.items() if st["done"] is not None]
    assert len(done) >= 2
    assert any(e.kind == "obra concluída" for e in w.log.events)


def test_ai_prompt_mentions_council_and_projects():
    from mini_vidas.ai.prompts import city_situation
    w = World(SimConfig(population=80, years=2, seed=1, use_llm=False), load_scenario("no_electricity"))
    for _ in range(2 * 360):
        w.step()
    txt = city_situation(w)
    assert ("Conselho" in txt or "milícia" in txt) and "Obras" in txt
