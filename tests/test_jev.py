"""Testes do conector Jev com a API simulada (sem rede)."""
import json

import httpx

from mini_vidas.ai.jev import API_URL, JevClient
from mini_vidas.config import SimConfig
from mini_vidas.scenarios.base import load_scenario
from mini_vidas.sim.engine import World


def fake_api(prefer="plantar", status=200, seen=None):
    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == API_URL
        assert request.headers["authorization"].startswith("Bearer ")
        body = json.loads(request.content)
        if seen is not None:
            seen.append(body)
        if status != 200:
            return httpx.Response(status, json={"detail": "erro"})
        q = body["questions"]["acao"]
        assert q["type"] == "choice" and isinstance(body["state"], str)
        labels = list(q["criteria"])
        pick = prefer if prefer in labels else labels[0]
        probs = {k: (0.9 if k == pick else 0.1 / (len(labels) - 1)) for k in labels}
        return httpx.Response(200, json={"model": "jev-1.14.0", "usage": {"input_tokens": 1000, "output_tokens": 5},
                                         "answers": {"acao": {"type": "choice", "choice": pick,
                                                              "confidence": 0.8, "probabilities": probs}}})
    return httpx.MockTransport(handler)


def world_with(jev, pop=40, scenario="no_electricity"):
    return World(SimConfig(population=pop, seed=3, use_llm=False), load_scenario(scenario), daily=jev)


def test_jev_decides_daily_routine_and_charges():
    seen = []
    jev = JevClient(budget_usd=10, transport=fake_api("plantar", seen=seen), workers=4)
    w = world_with(jev)
    for _ in range(5):
        w.step()
    assert jev.decisions > 0 and jev.calls == len(seen)
    assert abs(jev.spent - jev.calls * 1000 * 0.042 / 1e6) < 1e-9
    assert all("FICHA:" in b["state"] for b in seen)
    assert sum(1 for p in w.active_people() if p.last_action == "plantar") > len(w.active_people()) * 0.3
    assert w.daily_today > 0


def test_jev_401_disables_and_falls_back_to_rules():
    jev = JevClient(budget_usd=10, transport=fake_api(status=401), workers=2)
    w = world_with(jev)
    w.step()
    w.step()
    assert jev.disabled_reason and "401" in jev.disabled_reason
    assert jev.calls == 0 and w.daily_today == 0


def test_jev_budget_stops_calls():
    jev = JevClient(budget_usd=0.0001, transport=fake_api(), workers=2)
    w = world_with(jev)
    for _ in range(3):
        w.step()
    assert jev.spent >= 0.0001
    calls = jev.calls
    w.step()
    assert jev.calls == calls  # nada mais é chamado após o teto


def test_jev_share_limits_people():
    seen = []
    jev = JevClient(budget_usd=10, transport=fake_api(seen=seen), share=0.25, workers=2)
    w = world_with(jev, pop=80)
    w.step()
    adults = sum(1 for p in w.active_people() if not p.is_child)
    assert 0 < len(seen) < adults * 0.5
