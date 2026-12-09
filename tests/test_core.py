import random

import pytest

from mini_vidas.agents import behavior
from mini_vidas.agents.generator import generate_population
from mini_vidas.ai.brain import Brain
from mini_vidas.ai.llm import LLMClient
from mini_vidas.ai.prompts import Decision
from mini_vidas.config import SimConfig
from mini_vidas.scenarios.base import load_scenario, parse_when
from mini_vidas.sim.actions import apply_action
from mini_vidas.sim.engine import World
from mini_vidas.world.city import City


def make_world(scenario="baseline", pop=60, seed=1):
    return World(SimConfig(population=pop, seed=seed, use_llm=False), load_scenario(scenario))


def test_population_has_families_and_ages():
    city = City("Teste")
    people = generate_population(city, 200, random.Random(3))
    assert len(people) == 200
    assert any(p.age < 14 for p in people.values()) and any(p.age > 65 for p in people.values())
    assert sum(1 for p in people.values() if p.family_ids()) > 100
    for hh in city.households.values():
        for pid in hh.members:
            assert people[pid].household_id == hh.id


def test_hunger_rises_without_food():
    w = make_world()
    for hh in w.city.households.values():
        hh.food = 0
    w.city.stock.market_food = 0
    w.city.rules.market_open = False
    w.city.wild_food = 0
    for _ in range(5):
        w._consume()
    assert sum(p.body.hunger for p in w.active_people()) / len(w.active_people()) > 0.8


def test_theft_moves_resources_and_hurts_relationship():
    w = make_world()
    thief = next(p for p in w.active_people() if p.age > 20)
    victim = next(p for p in w.active_people() if p.age > 20 and p.household_id != thief.household_id)
    vh = w.city.households[victim.household_id]
    vh.food, vh.security, vh.weapons = 50, 0.0, 0
    w.rng.seed(0)
    apply_action(w, thief, "roubar", victim.id)
    assert thief.crimes == 1
    assert victim.rel(thief.id).affinity < 0
    assert any("roubo" in e.kind for e in w.log.events)


def test_baseline_stays_stable_for_a_year():
    w = make_world(pop=80)
    for _ in range(360):
        w.step()
    assert len(w.active_people()) >= 70
    assert sum(p.body.hunger for p in w.active_people()) / len(w.active_people()) < 0.2


def test_no_electricity_diverges_from_baseline():
    base, crisis = make_world(pop=80, seed=5), make_world("no_electricity", pop=80, seed=5)
    for _ in range(300):
        base.step()
        crisis.step()
    assert crisis.crisis_level() > base.crisis_level() + 0.1
    assert sum(1 for e in crisis.log.events if e.kind in ("roubo", "assalto")) > \
        sum(1 for e in base.log.events if e.kind in ("roubo", "assalto"))


def test_llm_decision_outside_menu_is_rejected():
    w = make_world()
    brain = Brain(SimConfig(dry_run=True))
    p = next(x for x in w.active_people() if x.age > 20)
    bad = Decision(pensamento="x", acao="voar", humor_delta=0, estresse_delta=0)
    assert brain._apply(w, p, bad, ["trabalhar", "descansar"], []) is None
    good = Decision(pensamento="Vou trabalhar.", acao="trabalhar", humor_delta=0.5, estresse_delta=-0.1,
                    nova_crenca="Trabalho duro salva.")
    out = brain._apply(w, p, good, ["trabalhar", "descansar"], [])
    assert out.action == "trabalhar"
    assert "Trabalho duro salva." in p.mind.beliefs
    assert p.mind.mood <= 1.0  # delta limitado


def test_budget_stops_calls_but_dry_run_does_not():
    dry = LLMClient(budget_usd=0.0001, dry_run=True)
    for _ in range(50):
        dry.parse("claude-haiku-5-5", "s" * 2000, "u" * 4000, Decision)
    assert dry.calls == 50 and dry.spent > 0.0001
    live = LLMClient.__new__(LLMClient)
    live.budget, live.spent, live.dry_run, live.backend = 1.0, 1.0, False, "api"
    assert live.exhausted


def test_scenario_dates():
    assert parse_when(10) == 10
    assert parse_when("mes 3") == 60
    assert parse_when("ano 2") == 360
    assert parse_when("ano 2 mes 6") == 510


@pytest.mark.parametrize("name", ["isolated_city", "no_government"])
def test_yaml_scenarios_run(name):
    w = make_world(name, pop=40)
    for _ in range(90):
        w.step()
    assert w.log.events


def test_orphans_are_taken_in():
    from mini_vidas.config import SimConfig
    from mini_vidas.scenarios.base import load_scenario
    from mini_vidas.sim.engine import World
    w = World(SimConfig(population=60, years=1, seed=3, use_llm=False), load_scenario("baseline"))
    hh = next(h for h in w.city.households.values()
              if any(w.people[i].age < 18 for i in h.members) and any(w.people[i].age >= 18 for i in h.members))
    kids = [i for i in hh.members if w.people[i].age < 18]
    for i in list(hh.members):
        if w.people[i].age >= 18:
            w.kill(w.people[i], "acidente/causa súbita")
    w._care_for_orphans()
    for k in kids:
        new = w.city.households[w.people[k].household_id]
        assert new.id != hh.id
        assert any(w.people[i].active and w.people[i].age >= 18 for i in new.members)
