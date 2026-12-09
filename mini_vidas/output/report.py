"""Relatórios narrativos mensais e diários (com IA ou por modelo de texto)."""
from __future__ import annotations

import json
from typing import TYPE_CHECKING

from ..agents.memory import recent
from ..world.clock import MONTHS

if TYPE_CHECKING:
    from ..sim.engine import World


def _period_stats(world: "World", d0: int, d1: int) -> dict:
    rows = world.store.db.execute("SELECT data FROM daily WHERE day>=? AND day<? ORDER BY day", (d0, d1)).fetchall()
    days = [json.loads(r[0]) for r in rows]
    if not days:
        return {}
    first, last = days[0], days[-1]
    return {
        "pop_inicio": first["population"], "pop_fim": last["population"],
        "nascimentos": sum(d["births"] for d in days), "mortes": sum(d["deaths"] for d in days),
        "crimes": sum(d["crimes"] for d in days), "assassinatos": sum(d["murders"] for d in days),
        "fome_media": round(sum(d["hunger"] for d in days) / len(days), 3),
        "saude_media": round(last["health"], 3), "humor": round(last["mood"], 3), "estresse": round(last["stress"], 3),
        "esperanca": round(last["hope"], 3), "moral": round(last["morality"], 3),
        "desemprego": last["unemployment"], "grupos": last["groups"], "preco_comida": last["food_price"],
        "doentes": last["sick"], "migraram_total": last["migrated"], "crise": last["crisis"],
        "acoes_comuns": sorted(last["actions"].items(), key=lambda x: -x[1])[:6],
    }


def _causes(world: "World", d0: int, d1: int) -> dict[str, int]:
    c: dict[str, int] = {}
    for e in world.log.between(d0, d1):
        if e.kind == "morte":
            k = e.data.get("cause", "?")
            c[k] = c.get(k, 0) + 1
    return c


def template_report(world: "World", d0: int, d1: int, st: dict, events) -> str:
    clock = world.city.clock
    y = d0 // 360 + 1
    m = (d0 % 360) // 30 + 1
    lines = [f"# {world.city.name} — {MONTHS[m - 1]} do Ano {y}", ""]
    lines.append(f"**População:** {st['pop_inicio']} → {st['pop_fim']}  |  **Nascimentos:** {st['nascimentos']}  |  "
                 f"**Mortes:** {st['mortes']}  |  **Crimes:** {st['crimes']}  |  **Grupos ativos:** {st['grupos']}")
    lines.append(f"**Fome média:** {st['fome_media']:.0%}  |  **Humor:** {st['humor']:.0%}  |  **Esperança:** "
                 f"{st['esperanca']:.0%}  |  **Desemprego:** {st['desemprego']:.0%}  |  **Preço da comida:** R${st['preco_comida']}")
    causes = _causes(world, d0, d1)
    if causes:
        lines.append("**Causas de morte:** " + ", ".join(f"{k} ({v})" for k, v in sorted(causes.items(), key=lambda x: -x[1])))
    lines += ["", "## Acontecimentos marcantes", ""]
    for e in events[:15]:
        lines.append(f"- *{clock.label(e.day)}* — {e.text}")
    if not events:
        lines.append("- Um mês tranquilo, sem grandes acontecimentos.")
    return "\n".join(lines)


def monthly_report(world: "World", d0: int, d1: int) -> None:
    st = _period_stats(world, d0, d1)
    if not st:
        return
    events = sorted([e for e in world.log.between(d0, d1) if e.importance >= 5 and e.kind != "ajuda"],
                    key=lambda e: (-e.importance, e.day))
    text, source = None, "modelo"
    brain = world.brain
    if brain is not None and (brain.live or brain.cfg.dry_run):
        year_st = _period_stats(world, max(0, d1 - 360), d1) if d1 % 360 == 0 else None
        text = brain.narrate(world, d0, d1, st, events[:40], _causes(world, d0, d1), year_st)
        if text:
            source = "ia"
    if not text:
        text = template_report(world, d0, d1, st, events)
    world.store.add_report("mês", d0, d1, text, source)
    rep_dir = world.store.dir / "relatorios"
    rep_dir.mkdir(exist_ok=True)
    y, m = d0 // 360 + 1, (d0 % 360) // 30 + 1
    (rep_dir / f"ano{y:02d}_mes{m:02d}.md").write_text(text, encoding="utf-8")

    # diários por modelo de texto quando a IA não está ativa
    if brain is None or not brain.live:
        for p in world.people.values():
            if p.featured and p.active and recent(p, d1, d1 - d0, 4):
                world.store.add_diary(p.id, d1 - 1, "diário", template_diary(world, p, d0, d1), "modelo")
    world.store.db.commit()


def template_diary(world: "World", p, d0: int, d1: int) -> str:
    mems = sorted(recent(p, d1, d1 - d0, 3), key=lambda m: -m.importance)[:5]
    b, m = p.body, p.mind
    feel = ("Estou bem" if m.mood > 0.65 else "Ando desanimado(a)" if m.mood < 0.4 else "Vou levando")
    body = []
    if b.hunger > 0.6:
        body.append("a fome está apertando")
    if b.illness:
        body.append(f"estou com {b.illness}")
    if m.stress > 0.6:
        body.append("não consigo dormir de preocupação")
    txt = feel + (", " + ", ".join(body) if body else "") + "."
    if mems:
        txt += " Este mês: " + " ".join(x.text for x in mems)
    return txt
