"""Corpo: fome, sede, doenças, envelhecimento, morte."""
from __future__ import annotations

import math
import random

from ..world.city import City
from .person import Person, clamp

ILLNESSES = {
    # nome: (gravidade inicial, progressão diária sem tratamento, contagiosa)
    "gripe": (0.2, 0.0, True),
    "diarreia": (0.3, 0.018, True),      # água contaminada
    "infecção": (0.35, 0.024, False),    # feridas sem tratamento
    "pneumonia": (0.4, 0.026, True),
    "cólera": (0.55, 0.045, True),       # água muito ruim
    "dengue": (0.3, 0.012, False),
}
# depois de se curar, a pessoa fica imune por um tempo
IMMUNITY_DAYS = {"gripe": 150, "pneumonia": 60, "diarreia": 40, "cólera": 200, "dengue": 360, "infecção": 0}


def daily_body(p: Person, city: City, rng: random.Random) -> str | None:
    """Atualiza o corpo. Retorna causa da morte se morrer hoje."""
    b = p.body
    r = city.rules
    p.age += 1 / 360

    # fome e sede: o consumo é feito pelo motor (household); aqui só os efeitos
    if b.hunger > 0.6:
        b.health -= 0.012 * (b.hunger - 0.5) * (1.5 if p.is_child or p.is_elder else 1)
        p.days_hungry += 1
    else:
        p.days_hungry = max(0, p.days_hungry - 1)
    if b.thirst > 0.6:
        b.health -= 0.06 * (b.thirst - 0.5)

    # energia
    b.energy = clamp(b.energy + 0.25 - b.hunger * 0.2 - b.illness_severity * 0.3)

    # adoecer "do nada" (vírus de fora, água, comida estragada, mosquito); o contágio entre pessoas
    # fica em sim/health.py
    hh = city.households[p.household_id]
    if b.illness is None:
        # água sem tratamento só faz mal de verdade se não dá para ferver
        water_bad = 0.0 if r.running_water else (1 - city.stock.water_quality) * (0.4 if hh.cooking != "cru" else 1.0)
        base = 0.0008 * r.disease_rate
        base *= 1 + b.hunger * 2 + water_bad * 6 + (0.5 if p.is_elder or p.age < 5 else 0)
        base += 0.004 if hh.cooking == "cru" else 0      # comida crua ou mal cozida
        if city.clock.season == "inverno":
            base *= 1.5
        if rng.random() < base:
            if hh.cooking == "cru" or (water_bad > 0.2 and rng.random() < 0.6):
                name = "cólera" if water_bad > 0.6 and rng.random() < 0.3 else "diarreia"
            elif b.injured > 0.3:
                name = "infecção"
            else:
                smoke = 2.0 if hh.cooking == "lenha" and (p.age < 5 or p.is_elder) else 1.0
                name = rng.choices(["gripe", "pneumonia", "dengue"], [75, 6 * smoke, 15])[0]
            if b.immune.get(name, -1) <= city.clock.day:
                b.illness = name
                b.illness_severity = ILLNESSES[name][0]
    else:
        _, prog, _ = ILLNESSES[b.illness]
        immune = (b.health * 0.6 + (1 - b.hunger) * 0.4) * (0.55 if p.is_elder else 0.8 if p.age < 5 else 1.0)
        b.illness_severity = clamp(b.illness_severity + prog - immune * 0.042)
        b.health -= b.illness_severity * 0.01
        if b.illness_severity <= 0.02:
            b.immune[b.illness] = city.clock.day + IMMUNITY_DAYS.get(b.illness, 0)
            b.illness, b.illness_severity = None, 0.0

    # doenças crônicas dependem de remédio/energia (insulina precisa de geladeira!)
    untreated = False
    no_meds = city.stock.medicine < len(b.chronic) * 3
    for c in b.chronic:
        if c == "diabetes":
            # só ~1 em 4 diabéticos usa insulina (que precisa de geladeira); os outros tomam comprimido
            insulin = (p.id * 2654435761) % 100 < 25
            cold = r.electricity or getattr(city, "adapt", {}).get("cold_chain", False)
            if insulin and (not cold or no_meds):
                # a insulina fora da geladeira dura ~1 mês; depois a piora é rápida
                b.health -= 0.002 if b.untreated_days < 30 else 0.012
                untreated = True
            elif no_meds:
                b.health -= 0.0012 * (1 + b.hunger)
                untreated = True
        elif c in ("hipertensão", "problema cardíaco") and no_meds:
            b.health -= 0.0025 * (1 + p.mind.stress)
            untreated = True
        elif c == "asma" and no_meds:
            b.health -= 0.001
            untreated = True
        elif c == "depressão":
            p.mind.mood = clamp(p.mind.mood - 0.003)

    b.untreated_days = b.untreated_days + 1 if untreated else 0

    # ferimentos curam devagar
    if b.injured > 0:
        b.injured = clamp(b.injured - 0.01 * r.hospital_efficiency - 0.004)
        b.health -= b.injured * 0.004

    # recuperação natural quando bem alimentado e saudável
    if b.hunger < 0.3 and b.thirst < 0.3 and b.illness is None and b.injured < 0.1 and not untreated:
        cap = 1 - max(0, p.age - 55) * 0.006
        b.health = min(cap, b.health + 0.006)

    # gravidez
    if b.pregnant_days > 0:
        b.pregnant_days += 1

    b.health = clamp(b.health)
    b.hunger = clamp(b.hunger)
    b.thirst = clamp(b.thirst)

    # morte
    if b.health <= 0.0:
        if b.thirst > 0.7:
            return "desidratação"
        if b.hunger > 0.7:
            return "fome"
        if b.illness:
            return b.illness
        if b.injured > 0.3:
            return "ferimentos"
        if b.chronic:
            return f"complicações de {b.chronic[0]}"
        return "saúde debilitada"
    # mortalidade natural por idade (Gompertz), maior se a saúde é baixa
    annual = 0.000044 * math.exp(0.088 * p.age) * (1 + (1 - b.health) * 1.5)
    if p.age < 1:
        annual += 0.012 * (3 if r.hospital_efficiency < 0.5 else 1)
    if rng.random() < annual / 360:
        return "causas naturais" if p.age > 60 else "acidente/causa súbita"
    return None
