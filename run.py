"""MINI VIDAS — linha de comando.

Exemplos:
  python run.py run --scenario baseline --pop 100 --years 1 --no-llm
  python run.py run --scenario no_electricity --pop 100 --years 2 --dry-run
  python run.py run --scenario no_electricity --pop 100 --years 1 --budget 1.00
  python run.py run --scenario no_electricity --pop 100 --years 1 --no-llm --daily-model jev
  python run.py compare --scenario no_electricity --pop 100 --years 1 --no-llm
  python run.py scenarios
  python run.py serve
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from datetime import datetime

from mini_vidas.config import RUNS_DIR, SimConfig


def build_cfg(a: argparse.Namespace) -> SimConfig:
    cfg = SimConfig(population=a.pop, years=a.years, seed=a.seed, scenario=a.scenario,
                    use_llm=not a.no_llm, dry_run=a.dry_run, budget_usd=a.budget,
                    max_llm_calls_per_day=a.calls_per_day, agent_quota_per_month=a.quota,
                    featured_characters=a.featured, city_name=a.city, llm_backend=a.ia)
    if a.model:
        cfg.model_agent = a.model
    if a.narrator:
        cfg.model_narrator = a.narrator
    return cfg


def run_sim(cfg: SimConfig, a: argparse.Namespace, daily_model: str, tag: str = ""):
    """Roda uma simulação e devolve (world, run_dir)."""
    from mini_vidas.output.store import Store
    from mini_vidas.scenarios.base import load_scenario
    from mini_vidas.sim.engine import World

    scenario = load_scenario(cfg.scenario)
    brain = None
    if cfg.use_llm:
        from mini_vidas.ai.brain import Brain
        brain = Brain(cfg)
    daily = None
    if daily_model == "jev":
        from mini_vidas.ai.jev import JevClient
        daily = JevClient(budget_usd=a.jev_budget, model=a.jev_model, dry_run=cfg.dry_run,
                          share=a.jev_share, seed=cfg.seed)

    suffix = ("_jev" if daily else "") + ("_dryrun" if cfg.dry_run else "") + tag
    run_dir = Store.new_run_dir(RUNS_DIR, scenario.name + suffix)
    store = Store(run_dir)
    mode = "sem IA (só regras)" if not cfg.use_llm else "estimativa de custo (dry-run)" if cfg.dry_run else \
        (f"híbrido com IA ({cfg.model_agent}, pelo Claude Code: usa a cota do seu plano)" if cfg.llm_backend == "claude-code"
         else f"híbrido com IA ({cfg.model_agent}, pela API, teto US${cfg.budget_usd:.2f})")
    if daily:
        mode += f" · rotina pelo Jev ({a.jev_model}, {a.jev_share:.0%} das pessoas)"
        if cfg.dry_run and "dry-run" not in mode:
            mode += " · estimativa de custo (dry-run)"
    print(f"MINI VIDAS | cenário: {scenario.title} | {cfg.population} habitantes | {cfg.years} ano(s) | {mode}")
    print(f"Saída: {run_dir}")
    t0 = time.time()
    world = World(cfg, scenario, brain=brain, store=store, progress=lambda s: print("  " + s), daily=daily)
    store.set_meta(scenario=scenario.name, scenario_title=scenario.title, scenario_description=scenario.description,
                   population=cfg.population, years=cfg.years, seed=cfg.seed, city=cfg.city_name, mode=mode,
                   model_agent=cfg.model_agent if cfg.use_llm else None, daily_model=daily_model,
                   featured=[p.id for p in world.people.values() if p.featured])
    world.run()

    alive = len(world.active_people())
    dead = sum(1 for p in world.people.values() if not p.alive)
    left = sum(1 for p in world.people.values() if p.left_city)
    born = sum(1 for p in world.people.values() if p.born_day is not None)
    print(f"\nFim em {time.time() - t0:.1f}s | vivos na cidade: {alive} | mortos: {dead} | foram embora: {left} | "
          f"nasceram: {born} | grupos: {sum(1 for g in world.groups.values() if g.kind != 'extinto')}")
    if brain:
        llm = brain.llm
        if cfg.dry_run:
            print(f"ESTIMATIVA Claude: {llm.calls} chamadas | ~{llm.est_input_tokens / 1e6:.2f}M tokens de entrada, "
                  f"~{llm.est_output_tokens / 1e6:.2f}M de saída | ~US${llm.spent:.2f} "
                  f"(sem desconto de cache; o raciocínio do modelo pode somar algo a mais)")
        else:
            cost = (f"pelo plano do Claude Code (pela API custaria ~US${brain.spent:.2f})" if llm.backend == "claude-code"
                    else f"US${brain.spent:.3f} gastos")
            print(f"Claude: {brain.calls} chamadas, {brain.decisions} decisões, {brain.diaries} diários, "
                  f"{cost}, {llm.failures} falhas")
    if daily:
        if cfg.dry_run:
            print(f"ESTIMATIVA Jev: {daily.calls} chamadas | ~{daily.input_tokens / 1e6:.2f}M tokens de entrada | "
                  f"~US${daily.spent:.2f} (saída grátis)")
        else:
            print(f"Jev: {daily.calls} chamadas, {daily.decisions} decisões, US${daily.spent:.3f} gastos, "
                  f"{daily.failures} falhas" + (f" | {daily.disabled_reason}" if daily.disabled_reason else ""))
        daily.close()
    print(f"Relatórios em: {run_dir / 'relatorios'}")
    return world, run_dir


def cmd_run(a: argparse.Namespace) -> None:
    run_sim(build_cfg(a), a, a.daily_model)
    print("Veja tudo no navegador com:  python run.py serve")


# ------------------------------------------------------------------ comparação
def summarize(world, run_dir) -> dict:
    rows = [json.loads(r[0]) for r in world.store.db.execute("SELECT data FROM daily ORDER BY day")]
    ev = Counter(e.kind for e in world.log.events)
    acts: Counter = Counter()
    for r in rows:
        acts.update(r["actions"])
    total_acts = max(1, sum(acts.values()))
    causes = Counter(e.data.get("cause", "?") for e in world.log.events if e.kind == "morte")
    n = max(1, len(rows))
    return {
        "dir": run_dir.name,
        "População final": len(world.active_people()),
        "Mortes": sum(1 for p in world.people.values() if not p.alive),
        "Nascimentos": sum(1 for p in world.people.values() if p.born_day is not None),
        "Foram embora": sum(1 for p in world.people.values() if p.left_city),
        "Roubos": ev["roubo"], "Assaltos": ev["assalto"], "Saques": ev["saque"], "Atos de ajuda": ev["ajuda"],
        "Casamentos": ev["casamento"],
        "Grupos criados": sum(1 for g in world.groups.values()),
        "Fome média": f"{sum(r['hunger'] for r in rows) / n:.0%}",
        "Humor médio": f"{sum(r['mood'] for r in rows) / n:.0%}",
        "Estresse médio": f"{sum(r['stress'] for r in rows) / n:.0%}",
        "Moral média": f"{sum(r['morality'] for r in rows) / n:.0%}",
        "_acts": {k: v / total_acts for k, v in acts.most_common()},
        "_causes": dict(causes.most_common()),
        "_cost": (world.daily.spent if world.daily else 0) + (world.brain.spent if world.brain else 0),
    }


def cmd_compare(a: argparse.Namespace) -> None:
    labels = {"rules": "Regras", "jev": "Jev"}
    results = {}
    for model in (a.a, a.b):
        print(f"\n===== {labels[model]} =====")
        world, run_dir = run_sim(build_cfg(a), a, model, tag=f"_cmp{model}")
        results[model] = summarize(world, run_dir)
    A, B = results[a.a], results[a.b]
    la, lb = labels[a.a], labels[a.b]
    lines = [f"# Comparação: {la} × {lb}", "",
             f"Cenário **{a.scenario}**, {a.pop} habitantes, {a.years} ano(s), semente {a.seed}. "
             f"Mesma população inicial nas duas execuções; o que muda é quem decide a rotina diária.", "",
             f"| Indicador | {la} | {lb} |", "|---|---|---|"]
    for k in A:
        if not k.startswith("_") and k != "dir":
            lines.append(f"| {k} | {A[k]} | {B[k]} |")
    lines.append(f"| Custo de IA (US$) | {A['_cost']:.3f} | {B['_cost']:.3f} |")
    lines += ["", "## Como as pessoas passaram o tempo (% de todas as ações)", "",
              f"| Ação | {la} | {lb} |", "|---|---|---|"]
    for act in sorted(set(A["_acts"]) | set(B["_acts"]), key=lambda x: -(A["_acts"].get(x, 0) + B["_acts"].get(x, 0))):
        lines.append(f"| {act} | {A['_acts'].get(act, 0):.1%} | {B['_acts'].get(act, 0):.1%} |")
    lines += ["", "## Causas de morte", "", f"- **{la}:** " + (", ".join(f"{k} ({v})" for k, v in A["_causes"].items()) or "nenhuma"),
              f"- **{lb}:** " + (", ".join(f"{k} ({v})" for k, v in B["_causes"].items()) or "nenhuma"),
              "", f"Execuções: `{A['dir']}` e `{B['dir']}` (abra no painel com `python run.py serve`)."]
    text = "\n".join(lines)
    out = RUNS_DIR / f"comparacao_{datetime.now():%Y%m%d_%H%M%S}_{a.scenario}.md"
    out.write_text(text, encoding="utf-8")
    print("\n" + text + f"\n\nSalvo em: {out}")


def cmd_serve(a: argparse.Namespace) -> None:
    import uvicorn
    from mini_vidas.web.server import app
    print(f"Abra http://127.0.0.1:{a.port} no navegador (Ctrl+C para parar)")
    uvicorn.run(app, host="127.0.0.1", port=a.port, log_level="warning")


def cmd_batch(a: argparse.Namespace) -> None:
    """Várias rodadas do mesmo cenário (só regras), com mediana e faixa de variação."""
    from mini_vidas.scenarios.base import load_scenario
    from mini_vidas.sim import batch

    scenarios = [a.scenario] + ([a.vs] if a.vs else [])
    titles = {s: load_scenario(s).title for s in scenarios}
    print(f"MINI VIDAS | lote: {a.runs} rodadas × {len(scenarios)} cenário(s) | {a.pop} habitantes | {a.years} ano(s)")
    t0 = time.time()
    raw, groups = {}, {}
    for s in scenarios:
        raw[s] = batch.run_batch(s, a.pop, a.years, a.runs, seed0=a.seed0, workers=a.workers, city=a.city)
        groups[s] = batch.aggregate(raw[s])
    print(f"Rodadas concluídas em {time.time() - t0:.0f}s")

    rep_dir = None
    if not a.no_representative:
        rep = batch.representative_seed(raw[a.scenario])
        print(f"\nSalvando a rodada representativa completa (semente {rep}) com diários e relatórios...")
        a.seed = rep
        cfg = build_cfg(a)
        cfg.use_llm = a.rep_llm
        _, rep_dir = run_sim(cfg, a, "rules", tag="_representativo")

    out = batch.new_batch_dir(RUNS_DIR, a.scenario)
    meta = {"scenario": a.scenario, "vs": a.vs, "titles": titles, "runs": a.runs, "population": a.pop,
            "years": a.years, "seed0": a.seed0, "created": datetime.now().strftime("%d/%m/%Y %H:%M"),
            "representative": rep_dir.name if rep_dir else None,
            "representative_seed": a.seed if rep_dir else None}
    batch.save_batch(out, meta, groups)
    print("\n" + (out / "resumo.md").read_text(encoding="utf-8"))
    print(f"\nSalvo em: {out}\nVeja os gráficos com faixa no painel:  python run.py serve")


def cmd_calibrate(a: argparse.Namespace) -> None:
    """Roda cidade normal e cenário de crise várias vezes e compara com números reais."""
    from mini_vidas.scenarios.base import load_scenario
    from mini_vidas.sim import batch, calibration

    title = load_scenario(a.scenario).title
    print(f"MINI VIDAS | calibragem: {a.runs} rodadas × 2 | {a.pop} habitantes | {a.years} anos")
    t0 = time.time()
    base = batch.run_batch("baseline", a.pop, a.years, a.runs, seed0=a.seed0, workers=a.workers, city=a.city,
                           progress=lambda s: None)
    crisis = batch.run_batch(a.scenario, a.pop, a.years, a.runs, seed0=a.seed0, workers=a.workers, city=a.city,
                             progress=lambda s: None)
    res = calibration.evaluate(base, crisis)
    meta = {"title": title, "runs": a.runs, "population": a.pop, "years": a.years, "seed0": a.seed0}
    md = calibration.report_markdown(res, meta)
    out = RUNS_DIR / f"calibragem_{datetime.now():%Y%m%d_%H%M%S}_{a.scenario}.md"
    RUNS_DIR.mkdir(exist_ok=True)
    out.write_text(md, encoding="utf-8")
    print(md)
    print(f"\n({time.time() - t0:.0f}s) Salvo em: {out}")


def cmd_scenarios(_a) -> None:
    from mini_vidas.scenarios.base import list_scenarios, load_scenario
    for n in list_scenarios():
        s = load_scenario(n)
        print(f"- {n}: {s.title} — {s.description.strip()}")


def add_sim_args(r: argparse.ArgumentParser) -> None:
    r.add_argument("--scenario", default="baseline", help="baseline, no_electricity, nome de um .yaml ou caminho")
    r.add_argument("--pop", type=int, default=100)
    r.add_argument("--years", type=float, default=1.0)
    r.add_argument("--seed", type=int, default=42)
    r.add_argument("--city", default="Vila Esperança")
    r.add_argument("--no-llm", action="store_true", help="sem Claude (momentos-chave e diários por regras)")
    r.add_argument("--ia", choices=["claude-code", "api"], default="claude-code",
                   help="como falar com o Claude: claude-code (seu login/plano do Claude Code, padrão) ou api (ANTHROPIC_API_KEY)")
    r.add_argument("--dry-run", action="store_true", help="estima chamadas e custo sem chamar nenhuma API")
    r.add_argument("--budget", type=float, default=2.0, help="teto de gasto com Claude em US$")
    r.add_argument("--calls-per-day", type=int, default=40, help="máx. decisões com Claude por dia simulado")
    r.add_argument("--quota", type=int, default=4, help="máx. decisões com Claude por pessoa por mês")
    r.add_argument("--featured", type=int, default=8, help="personagens com diário")
    r.add_argument("--model", default=None, help="modelo Claude dos habitantes (padrão claude-haiku-5-5)")
    r.add_argument("--narrator", default=None, help="modelo Claude do fechamento anual do narrador (padrão claude-sonnet-5-5; as crônicas mensais usam Haiku)")
    r.add_argument("--jev-budget", type=float, default=5.0, help="teto de gasto com o Jev em US$")
    r.add_argument("--jev-model", default="jev-latest")
    r.add_argument("--jev-share", type=float, default=1.0,
                   help="fração das pessoas decididas pelo Jev a cada dia (0-1); o resto usa regras")


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="MINI VIDAS — cidade simulada com habitantes de IA")
    sub = ap.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="rodar uma simulação")
    add_sim_args(r)
    r.add_argument("--daily-model", choices=["rules", "jev"], default="rules",
                   help="quem decide a rotina diária: regras (grátis) ou Jev (TypeSafe AI)")
    r.set_defaults(fn=cmd_run)

    c = sub.add_parser("compare", help="rodar o mesmo cenário com dois decisores da rotina e comparar")
    add_sim_args(c)
    c.add_argument("--a", choices=["rules", "jev"], default="rules")
    c.add_argument("--b", choices=["rules", "jev"], default="jev")
    c.set_defaults(fn=cmd_compare)

    b = sub.add_parser("batch", help="várias rodadas do mesmo cenário, com mediana e faixa de variação")
    add_sim_args(b)
    b.add_argument("--runs", type=int, default=30, help="quantas rodadas (sementes diferentes)")
    b.add_argument("--seed0", type=int, default=1, help="primeira semente")
    b.add_argument("--vs", default="baseline", help="cenário de controle para comparar ('' para nenhum)")
    b.add_argument("--workers", type=int, default=None, help="processos em paralelo (padrão: núcleos - 1)")
    b.add_argument("--no-representative", action="store_true", help="não salvar a rodada representativa")
    b.add_argument("--rep-llm", action="store_true",
                   help="rodar a rodada representativa com Claude (diários e crônica com IA; custa ~US$0,50)")
    b.set_defaults(fn=cmd_batch)

    c = sub.add_parser("calibrate", help="comparar a simulação com números reais (IBGE e crises reais)")
    c.add_argument("--scenario", default="no_electricity")
    c.add_argument("--pop", type=int, default=100)
    c.add_argument("--years", type=float, default=2.0)
    c.add_argument("--runs", type=int, default=40)
    c.add_argument("--seed0", type=int, default=1)
    c.add_argument("--workers", type=int, default=None)
    c.add_argument("--city", default="Vila Esperança")
    c.set_defaults(fn=cmd_calibrate)

    s = sub.add_parser("serve", help="abrir o painel web")
    s.add_argument("--port", type=int, default=8000)
    s.set_defaults(fn=cmd_serve)

    sc = sub.add_parser("scenarios", help="listar cenários")
    sc.set_defaults(fn=cmd_scenarios)

    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
