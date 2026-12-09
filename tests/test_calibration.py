from mini_vidas.sim import batch, calibration


def test_calibration_runs_and_reports():
    base = batch.run_batch("baseline", 40, 1, 3, seed0=1, workers=1, progress=lambda s: None)
    crisis = batch.run_batch("no_electricity", 40, 1, 3, seed0=1, workers=1, progress=lambda s: None)
    res = calibration.evaluate(base, crisis, boot=20)
    assert len(res) == len(calibration.TARGETS)
    for r in res:
        assert r["status"] in ("ok", "baixo", "alto")
        lo, hi = r["ci"]
        assert lo <= hi
    md = calibration.report_markdown(res, {"title": "teste", "runs": 3, "population": 40, "years": 1, "seed0": 1})
    assert "Fontes" in md and "IBGE" in md


def test_ask_help_gets_food_from_family():
    from mini_vidas.config import SimConfig
    from mini_vidas.scenarios.base import load_scenario
    from mini_vidas.sim.actions import apply_action
    from mini_vidas.sim.engine import World
    w = World(SimConfig(population=60, years=1, seed=5, use_llm=False), load_scenario("baseline"))
    adults = [x for x in w.active_people() if x.age >= 18]
    p = adults[0]
    sib = next(x for x in adults if x.household_id != p.household_id)
    p.rel(sib.id).kind = "irmão"
    sib.rel(p.id).kind = "irmão"
    sib.personality.empathy = 1.0
    hh = w.city.households[p.household_id]
    hh.food = 0
    w.city.households[sib.household_id].food = 200
    for _ in range(5):
        apply_action(w, p, "pedir_ajuda")
    assert hh.food > 0
