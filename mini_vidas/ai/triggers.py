"""Quando um habitante "merece" pensar com a IA (o resto do tempo, regras baratas decidem)."""
from __future__ import annotations

from typing import TYPE_CHECKING

from ..agents.person import Person

if TYPE_CHECKING:
    from ..sim.engine import World

CRIMES = ("roubar", "assaltar", "saquear_mercado")


def trigger(world: "World", p: Person, scores: dict[str, float], quota: int) -> tuple[float, str] | None:
    """Retorna (prioridade, motivo) ou None."""
    if p.is_child or p.llm_calls_this_month >= quota:
        return None
    pri, reasons = 0.0, []
    best_ok = max((v for a, v in scores.items() if a not in CRIMES), default=0)
    best_crime = max((scores.get(c, -9) for c in CRIMES), default=-9)

    if best_crime > best_ok - 0.12 and best_crime > -0.2:
        pri += 3 + best_crime
        reasons.append("Dilema moral: a necessidade está empurrando para algo que vai contra seus princípios.")
    if p.body.hunger > 0.75:
        pri += 2
        reasons.append("A fome está insuportável.")
    if p.body.thirst > 0.7:
        pri += 2
        reasons.append("A sede está insuportável.")
    fresh = [m for m in p.memories[-6:] if world.day - m.day <= 1 and m.importance >= 8 and "cenário" not in m.tags]
    if fresh:
        pri += 2.5
        reasons.append(f"Algo marcante acabou de acontecer: {fresh[-1].text}")
    if scores.get("ir_embora", -9) > -0.15:
        pri += 1.5
        reasons.append("Está pensando seriamente em abandonar a cidade.")
    if scores.get("organizar_comunidade", -9) > 0.05:
        pri += 1.2
        reasons.append("Sente que talvez devesse liderar e organizar as pessoas.")
    scen = [m for m in p.memories[-3:] if world.day - m.day <= 0 and "cenário" in m.tags]
    if scen and (p.featured or p.personality.leadership > 0.7):
        pri += 1.5
        reasons.append(f"Acaba de saber: {scen[-1].text}")
    if pri <= 0:
        return None
    return pri, " ".join(reasons[:3])
