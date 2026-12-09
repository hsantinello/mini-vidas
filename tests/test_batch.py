import json

from mini_vidas.sim import batch


def test_batch_runs_aggregates_and_saves(tmp_path):
    res = batch.run_batch("no_electricity", population=40, years=0.25, runs=4, seed0=10, workers=1,
                          progress=lambda s: None)
    assert [r["seed"] for r in res] == [10, 11, 12, 13]
    agg = batch.aggregate(res)
    assert agg["runs"] == 4
    pop = agg["series"]["population"]
    assert len(pop["p50"]) == 90
    assert all(lo <= mid <= hi for lo, mid, hi in zip(pop["p10"], pop["p50"], pop["p90"]))
    o = agg["outcomes"]["deaths"]
    assert o["min"] <= o["p10"] <= o["p50"] <= o["p90"] <= o["max"]
    assert all(0 <= v <= 1 for v in agg["probabilities"].values())
    assert batch.representative_seed(res) in agg["seeds"]

    meta = {"scenario": "no_electricity", "vs": None, "titles": {"no_electricity": "Sem energia"}, "runs": 4,
            "population": 40, "years": 0.25, "seed0": 10, "created": "agora", "representative": None}
    out = batch.save_batch(tmp_path / "lote", meta, {"no_electricity": agg})
    data = json.loads((out / "lote.json").read_text(encoding="utf-8"))
    assert data["meta"]["runs"] == 4
    md = (out / "resumo.md").read_text(encoding="utf-8")
    assert "Mortes" in md and "p10" in md


def test_same_seed_is_reproducible():
    a = batch.run_one(batch.BatchJob("no_electricity", 40, 0.2, 5))
    b = batch.run_one(batch.BatchJob("no_electricity", 40, 0.2, 5))
    assert a["outcomes"] == b["outcomes"]
