"""Modo lote: roda o mesmo cenário com várias sementes e mede a variação dos resultados.

Uma simulação isolada é uma anedota; o lote mostra a tendência (mediana) e a incerteza (faixa p10–p90).
"""
from __future__ import annotations

import json
import os
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np

# séries diárias guardadas para os gráficos com faixa
SERIES = ["population", "dead_total", "migrated", "hunger", "thirst", "health", "sick", "mood", "stress", "hope",
          "morality", "wellbeing", "unemployment", "groups", "in_groups", "food_price", "crisis", "gini_money",
          "cook_gas", "cook_wood", "cook_raw", "wood_left", "infections", "projects_done", "council"]
# séries diárias que viram contagens mensais
MONTHLY = ["crimes", "murders", "deaths", "births"]

OUTCOMES = {
    "pop_final": "População final",
    "pop_min": "Menor população",
    "deaths": "Mortes",
    "births": "Nascimentos",
    "migrated": "Foram embora",
    "thefts": "Roubos",
    "assaults": "Assaltos",
    "murders": "Assassinatos",
    "lootings": "Saques ao mercado",
    "help": "Atos de ajuda",
    "orphans_taken_in": "Crianças acolhidas",
    "aid_baskets": "Cestas básicas de emergência",
    "contagions": "Pessoas infectadas por contágio",
    "raw_days": "Dias-casa comendo cru",
    "wood_final": "Mata restante no fim (%)",
    "projects": "Obras comunitárias concluídas",
    "council_month": "Mês em que surgiu o conselho",
    "arrivals": "Pessoas que chegaram de fora",
    "groups": "Grupos criados",
    "gangs": "Gangues criadas",
    "worst_month_crimes": "Crimes no pior mês",
    "hunger_avg": "Fome média (%)",
    "mood_final": "Humor final (%)",
    "morality_min": "Menor moral média (%)",
}


@dataclass
class BatchJob:
    scenario: str
    population: int
    years: float
    seed: int
    city: str = "Vila Esperança"


def run_one(job: BatchJob) -> dict:
    """Roda uma simulação só com regras, sem gravar em disco, e devolve séries e resultados."""
    from ..config import SimConfig
    from ..output.stats import snapshot
    from ..scenarios.base import load_scenario
    from .engine import World

    cfg = SimConfig(population=job.population, years=job.years, seed=job.seed, scenario=job.scenario,
                    use_llm=False, city_name=job.city)
    world = World(cfg, load_scenario(job.scenario))
    days: list[dict] = []
    world.observers.append(lambda w: days.append(snapshot(w)))
    for _ in range(cfg.days):
        if not world.active_people():
            break
        world.step()

    ev = Counter(e.kind for e in world.log.events)
    causes = Counter(e.data.get("cause", "?") for e in world.log.events if e.kind == "morte")
    monthly = {k: [0] * ((len(days) + 29) // 30) for k in MONTHLY}
    for d in days:
        for k in MONTHLY:
            monthly[k][d["day"] // 30] += d[k]
    n = max(1, len(days))
    outcomes = {
        "pop_final": len(world.active_people()),
        "pop_min": min((d["population"] for d in days), default=job.population),
        "deaths": sum(1 for p in world.people.values() if not p.alive),
        "births": sum(1 for p in world.people.values() if p.born_day is not None),
        "migrated": sum(1 for p in world.people.values() if p.left_city),
        "thefts": ev["roubo"],
        "assaults": ev["assalto"],
        "murders": causes.get("assassinato", 0),
        "lootings": ev["saque"],
        "help": ev["ajuda"],
        "orphans_taken_in": sum(len(e.people) - 1 for e in world.log.events if e.kind == "acolhimento"),
        "aid_baskets": getattr(world, "aid_baskets_total", 0),
        "contagions": getattr(world, "infections_total", 0),
        "raw_days": round(sum(d["cook_raw"] for d in days) * len(world.city.households)),
        "wood_final": round(100 * days[-1]["wood_left"], 1) if days else 100,
        "projects": sum(1 for st in world.projects.values() if st["done"] is not None),
        "council_month": (next((e.day for e in world.log.events if e.kind == "conselho"), None) or 0) // 30 + 1
                         if any(e.kind == "conselho" for e in world.log.events) else 0,
        "arrivals": getattr(world, "arrivals_total", 0),
        "militia": sum(1 for e in world.log.events if e.kind == "milícia"),
        "groups": len(world.groups),
        "gangs": sum(1 for g in world.groups.values() if g.kind == "gangue"),
        "worst_month_crimes": max(monthly["crimes"], default=0),
        "hunger_avg": round(100 * sum(d["hunger"] for d in days) / n, 1),
        "mood_final": round(100 * days[-1]["mood"], 1) if days else 0,
        "morality_min": round(100 * min((d["morality"] for d in days), default=0), 1),
    }
    first_murder = next((e.day for e in world.log.events if e.kind == "morte"
                         and e.data.get("cause") == "assassinato"), None)
    tracked = ("roubo", "assalto", "saque", "migração")
    return {
        "seed": job.seed,
        "deaths_list": [[e.day, e.data.get("cause", "?")] for e in world.log.events if e.kind == "morte"],
        "event_days": {k: [e.day for e in world.log.events if e.kind == k] for k in tracked},
        "migrants_list": [p.death_day for p in world.people.values() if p.left_city],
        "births_total": outcomes["births"],
        "series": {k: [d[k] for d in days] for k in SERIES},
        "monthly": monthly,
        "outcomes": outcomes,
        "causes": dict(causes),
        "first_murder_day": first_murder,
        "group_kinds": dict(Counter(g.kind for g in world.groups.values())),
    }


def _pct(arr: np.ndarray, axis=0) -> dict:
    return {"p10": np.percentile(arr, 10, axis=axis).round(4).tolist(),
            "p50": np.percentile(arr, 50, axis=axis).round(4).tolist(),
            "p90": np.percentile(arr, 90, axis=axis).round(4).tolist()}


def _pad(seqs: list[list[float]]) -> np.ndarray:
    """Alinha séries de tamanhos diferentes (cidade que se esvaziou antes) repetindo o último valor."""
    L = max(len(s) for s in seqs)
    return np.array([s + [s[-1] if s else 0] * (L - len(s)) for s in seqs], dtype=float)


def aggregate(results: list[dict]) -> dict:
    n = len(results)
    series = {k: _pct(_pad([r["series"][k] for r in results])) for k in SERIES}
    monthly = {k: _pct(_pad([r["monthly"][k] for r in results])) for k in MONTHLY}
    outcomes = {}
    for k in OUTCOMES:
        v = np.array([r["outcomes"][k] for r in results], dtype=float)
        outcomes[k] = {"p10": float(np.percentile(v, 10)), "p50": float(np.percentile(v, 50)),
                       "p90": float(np.percentile(v, 90)), "min": float(v.min()), "max": float(v.max()),
                       "mean": float(v.mean())}
    causes: Counter = Counter()
    for r in results:
        causes.update(r["causes"])
    start_pop = results[0]["series"]["population"][0] if results[0]["series"]["population"] else 0
    prob = {
        "Pelo menos um assassinato": sum(r["outcomes"]["murders"] > 0 for r in results) / n,
        "Saque ao mercado": sum(r["outcomes"]["lootings"] > 0 for r in results) / n,
        "Surgiu ao menos uma gangue": sum(r["outcomes"]["gangs"] > 0 for r in results) / n,
        "Alguém morreu de fome": sum(r["causes"].get("fome", 0) > 0 for r in results) / n,
        "Formou um conselho comunitário": sum(r["outcomes"]["council_month"] > 0 for r in results) / n,
        "Concluiu 5 obras ou mais": sum(r["outcomes"]["projects"] >= 5 for r in results) / n,
        "Uma milícia tomou o controle": sum(r["outcomes"]["militia"] > 0 for r in results) / n,
        "Cidade perdeu mais de 10% da população": sum(
            r["outcomes"]["pop_final"] < start_pop * 0.9 for r in results) / n,
        "Cidade perdeu mais de 25% da população": sum(
            r["outcomes"]["pop_final"] < start_pop * 0.75 for r in results) / n,
    }
    murders = [r["first_murder_day"] for r in results if r["first_murder_day"] is not None]
    return {
        "runs": n,
        "series": series,
        "monthly": monthly,
        "outcomes": outcomes,
        "causes_avg": {k: round(v / n, 2) for k, v in causes.most_common()},
        "probabilities": prob,
        "first_murder_day_median": float(np.median(murders)) if murders else None,
        "seeds": [r["seed"] for r in results],
        "per_seed": [{"seed": r["seed"], **r["outcomes"]} for r in results],
    }


def representative_seed(results: list[dict]) -> int:
    """Semente cujo resultado está mais perto da mediana (mortes, crimes, população final)."""
    keys = ["deaths", "thefts", "pop_final", "help"]
    arr = np.array([[r["outcomes"][k] for k in keys] for r in results], dtype=float)
    med = np.median(arr, axis=0)
    scale = arr.std(axis=0) + 1e-9
    dist = (((arr - med) / scale) ** 2).sum(axis=1)
    return results[int(dist.argmin())]["seed"]


def run_batch(scenario: str, population: int, years: float, runs: int, seed0: int = 1,
              workers: int | None = None, city: str = "Vila Esperança", progress=print) -> list[dict]:
    jobs = [BatchJob(scenario, population, years, seed0 + i, city) for i in range(runs)]
    workers = workers or max(1, min(runs, (os.cpu_count() or 2) - 1))
    results = []
    if workers == 1:
        for j in jobs:
            results.append(run_one(j))
            progress(f"  [{scenario}] rodada {len(results)}/{runs} (semente {j.seed})")
    else:
        with ProcessPoolExecutor(max_workers=workers) as ex:
            for r in ex.map(run_one, jobs):
                results.append(r)
                progress(f"  [{scenario}] rodada {len(results)}/{runs} (semente {r['seed']})")
    return results


def fmt_range(o: dict, pct: bool = False) -> str:
    f = (lambda x: f"{x:.0f}%") if pct else (lambda x: f"{x:.0f}")
    return f"{f(o['p50'])} ({f(o['p10'])}–{f(o['p90'])})"


def summary_markdown(meta: dict, groups: dict[str, dict]) -> str:
    names = list(groups)
    titles = meta["titles"]
    L = [f"# Lote de simulações — {titles[names[0]]}", "",
         f"**{meta['runs']} rodadas** por cenário, {meta['population']} habitantes, {meta['years']} ano(s). "
         f"Valores: **mediana (faixa p10–p90)**, isto é, 8 em cada 10 rodadas ficaram dentro da faixa.", ""]
    L += ["| Indicador | " + " | ".join(titles[n] for n in names) + " |", "|---|" + "---|" * len(names)]
    for k, label in OUTCOMES.items():
        pct = "(%)" in label
        L.append(f"| {label} | " + " | ".join(fmt_range(groups[n]["outcomes"][k], pct) for n in names) + " |")
    L += ["", "## Com que frequência aconteceu", ""]
    L += ["| Evento | " + " | ".join(titles[n] for n in names) + " |", "|---|" + "---|" * len(names)]
    for ev in groups[names[0]]["probabilities"]:
        L.append(f"| {ev} | " + " | ".join(f"{groups[n]['probabilities'][ev]:.0%}" for n in names) + " |")
    for n in names:
        c = groups[n]["causes_avg"]
        L += ["", f"**Causas de morte por rodada (média) — {titles[n]}:** "
              + (", ".join(f"{k} {v}" for k, v in c.items()) or "nenhuma")]
        if groups[n]["first_murder_day_median"] is not None:
            d = groups[n]["first_murder_day_median"]
            L.append(f"Primeiro assassinato (mediana): dia {d:.0f} (mês {d // 30 + 1:.0f}).")
    if meta.get("representative"):
        L += ["", f"Rodada representativa (mais próxima da mediana), salva completa com diários e relatórios: "
              f"`{meta['representative']}`."]
    L += ["", f"_Gerado em {meta['created']}. Sementes {meta['seed0']}–{meta['seed0'] + meta['runs'] - 1}. "
          "Sem IA: rotina e momentos-chave decididos pelas regras._"]
    return "\n".join(L)


def save_batch(out_dir: Path, meta: dict, groups: dict[str, dict]) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "lote.json").write_text(json.dumps({"meta": meta, "groups": groups}, ensure_ascii=False),
                                      encoding="utf-8")
    (out_dir / "resumo.md").write_text(summary_markdown(meta, groups), encoding="utf-8")
    return out_dir


def new_batch_dir(base: Path, scenario: str) -> Path:
    return base / f"{datetime.now():%Y%m%d_%H%M%S}_{scenario}_lote"
