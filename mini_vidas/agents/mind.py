"""Mente: necessidades psicológicas, humor, estresse, moral."""
from __future__ import annotations

from ..world.city import City
from .person import Person, clamp


def daily_needs(p: Person, city: City) -> None:
    n = p.needs
    r = city.rules
    # pertencimento decai sem convivência (o motor reduz quando socializa)
    n.belonging = clamp(n.belonging + 0.02 + (0.01 if p.personality.extraversion > 0.6 else 0))
    # propósito e estima caem sem trabalho/papel social
    n.purpose = clamp(n.purpose + (0.015 if not p.employed and not p.is_child else -0.005))
    n.esteem = clamp(n.esteem + 0.008)
    # segurança: polícia, governo, crime recente (o motor ajusta com eventos)
    adapt = getattr(city, "adapt", {})
    police = r.police_strength if r.government else adapt.get("guard", 0.0)
    disorder = 0 if r.government else (0.12 if adapt.get("council") else 0.25)   # conselho devolve parte da ordem
    target = 0.15 + disorder + (0.2 * (1 - police)) + p.body.hunger * 0.2
    n.safety = clamp(n.safety + (target - n.safety) * 0.1)


def daily_mind(p: Person) -> None:
    m, pers, b, n = p.mind, p.personality, p.body, p.needs
    deprivation = max(b.hunger, b.thirst) * 0.5 + (1 - b.health) * 0.3 + b.illness_severity * 0.2
    psych = (n.safety + n.belonging + n.esteem + n.purpose) / 4
    stress_target = clamp(deprivation * 0.8 + psych * 0.5 + m.fear * 0.3 + m.trauma * 0.3) * (0.6 + pers.neuroticism * 0.8)
    m.stress = clamp(m.stress + (stress_target - m.stress) * (0.15 - pers.resilience * 0.07))

    mood_target = clamp(0.12 + p.wellbeing * 0.62 - m.trauma * 0.3 - m.stress * 0.15 + pers.faith * 0.05
                        + (1 - pers.neuroticism) * 0.12)
    m.mood = clamp(m.mood + (mood_target - m.mood) * 0.12)
    hope_target = clamp(0.25 + m.mood * 0.5 + pers.faith * 0.15 + pers.resilience * 0.1 - m.trauma * 0.3)
    m.hope = clamp(m.hope + (hope_target - m.hope) * 0.02)
    m.fear = clamp(m.fear * 0.95 + n.safety * 0.02)
    m.trauma = clamp(m.trauma - 0.002 * (0.5 + pers.resilience))

    # moral sob pressão: fome prolongada corrói os limites; esperança e fé os reforçam
    if p.days_hungry > 5:
        erosion = 0.003 * (1 + pers.greed + pers.impulsivity - pers.empathy) * min(3, p.days_hungry / 10)
        m.morality = clamp(m.morality - erosion, 0.05, 1)
    else:
        baseline = 0.55 + pers.agreeableness * 0.25 + pers.empathy * 0.2 - pers.greed * 0.25
        m.morality = clamp(m.morality + (baseline - m.morality) * 0.005)
