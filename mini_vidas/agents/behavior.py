"""Escolha de ação por utilidade (barata, sem IA). A IA pode sobrescrever em momentos-chave."""
from __future__ import annotations

import math
import random
from typing import TYPE_CHECKING

from .person import Person

if TYPE_CHECKING:
    from ..sim.engine import World

# ação: descrição usada nos prompts
ACTIONS: dict[str, str] = {
    "trabalhar": "ir trabalhar na sua profissão e ganhar dinheiro",
    "plantar": "cultivar a horta/roça para produzir comida para a família",
    "cacar_pescar": "caçar, pescar ou coletar alimento na mata e no rio",
    "comprar_comida": "comprar comida no mercado",
    "buscar_agua": "buscar água no poço ou no rio",
    "buscar_lenha": "buscar lenha na mata para cozinhar (quando falta gás)",
    "socializar": "passar tempo com amigos, vizinhos ou família",
    "ajudar": "ajudar alguém necessitado (dar comida, cuidar, consolar)",
    "mutirao": "trabalhar como voluntário numa obra comunitária (poço, horta, escola, posto...)",
    "pedir_ajuda": "pedir comida a parentes, vizinhos ou à igreja",
    "cuidar_familia": "ficar em casa cuidando da família",
    "buscar_tratamento": "ir ao hospital ou procurar quem cuide da sua doença/ferimento",
    "rezar": "ir à igreja ou rezar",
    "descansar": "descansar e recuperar energia",
    "trocar": "fazer escambo: trocar o que tem por comida ou itens",
    "organizar_comunidade": "reunir vizinhos para organizar ajuda mútua, vigilância ou um grupo",
    "roubar": "roubar comida ou dinheiro de outra casa",
    "assaltar": "atacar alguém com violência para tomar o que tem",
    "saquear_mercado": "saquear o mercado junto com outras pessoas",
    "ir_embora": "abandonar a cidade de vez em busca de lugar melhor",
}

WORK_NEEDS_ELECTRICITY = {"operário", "costureira", "eletricista", "programador", "mecânico"}


def workplace_open(p: Person, world: "World") -> bool:
    r = world.city.rules
    if not p.employed:
        return False
    if p.profession in WORK_NEEDS_ELECTRICITY and not r.electricity:
        return p.profession == "mecânico" and world.rng.random() < 0.3  # bicos de conserto manual
    if p.profession in ("funcionário público", "policial", "professor") and not r.government:
        return False
    if p.profession in ("comerciante", "cozinheiro", "motorista") and not r.market_open:
        return False
    return True


def score_actions(p: Person, world: "World") -> dict[str, float]:
    """Utilidade de cada ação para esta pessoa hoje."""
    city, r = world.city, world.city.rules
    hh = city.households[p.household_id]
    pers, b, m, n = p.personality, p.body, p.mind, p.needs
    hh_size = max(1, len([i for i in hh.members if world.people[i].active]))
    food_days = hh.food / hh_size
    water_days = hh.water / hh_size
    food_pressure = max(0.0, 1 - food_days / 4)       # 1 = sem comida em casa
    water_pressure = 0.0 if r.running_water else max(0.0, 1 - water_days / 3)
    money_pressure = max(0.0, 1 - hh.money / (40 * hh_size))
    desperation = max(b.hunger, food_pressure * 0.7) * (1 + p.days_hungry / 15)
    s: dict[str, float] = {}

    s["trabalhar"] = (0.55 + money_pressure * 0.5 + pers.conscientiousness * 0.3 + n.purpose * 0.2) if workplace_open(p, world) else -1
    s["plantar"] = (food_pressure * 0.6 + p.skills.get("agricultura", 0) * 0.5 + (0.3 if hh.has_garden else -0.1)
                    + (0.3 if not r.market_open or r.imports < 0.5 else 0)) * (1.2 if city.clock.season != "inverno" else 0.7)
    wild_ratio = city.wild_food / max(1.0, city.wild_food_capacity)
    s["cacar_pescar"] = food_pressure * 0.8 + p.skills.get("sobrevivência", 0) * 0.5 + wild_ratio * 0.2 - 0.25
    stock = city.stock
    gas_need = 0.12 + 0.05 * hh_size
    gas_days = hh.gas / gas_need
    can_gas = r.market_open and stock.gas_bottles >= 1 and hh.money >= stock.gas_price
    gas_pressure = max(0.0, 1 - gas_days / 6) if can_gas else 0.0
    can_buy = stock.market_food > 1 and hh.money >= stock.market_price   # mercado ou feira
    s["comprar_comida"] = (food_pressure * 1.3 + gas_pressure * 0.9 + 0.1) if (can_buy or can_gas) else -1
    # lenha: quando o gás está acabando e não dá para comprar outro
    wood_days = hh.firewood / ((0.8 + 0.7 * hh_size) * world.adapt.get("stove", 1.0))
    fuel_pressure = 0.0 if (gas_days > 8 or (can_gas and gas_days > 2)) else max(0.0, 1 - wood_days / 5) * (1 if gas_days < 3 else 0.5)
    wood_ratio = city.wood / max(1.0, city.wood_capacity)
    # sem fogo não se come arroz e feijão: é tão urgente quanto a própria comida (se houver comida em casa)
    has_food = min(1.0, food_days / 2)
    s["buscar_lenha"] = (fuel_pressure * (0.9 + has_food * 0.9) + (0.4 if hh.cooking == "cru" else 0)
                         + p.skills.get("sobrevivência", 0) * 0.2 - 0.1 - (1 - wood_ratio) * 0.2 - water_pressure * 0.8) if fuel_pressure > 0 else -1
    s["buscar_agua"] = water_pressure * 2.2 if not r.running_water else -1   # sede mata em dias: vem antes de tudo
    s["socializar"] = n.belonging * 0.8 + pers.extraversion * 0.4 - desperation * 0.4
    s["ajudar"] = (pers.empathy * 0.6 + m.morality * 0.3 - food_pressure * 0.6 - 0.3
                   + world.neighbors_in_need(p) * 0.4)
    s["cuidar_familia"] = 0.2 + world.family_sick_or_kids(p) * 0.5
    # mutirão: só existe se há obra em andamento; quem tem o básico garantido e espírito coletivo vai
    if world.projects and any(st["done"] is None for st in world.projects.values()):
        s["mutirao"] = (0.2 + pers.agreeableness * 0.3 + pers.conscientiousness * 0.15 + (0.25 if p.group_id else 0)
                        + (0.2 if world.council else 0) + n.purpose * 0.3
                        - food_pressure * 0.7 - water_pressure * 1.0 - (1 - b.energy) * 0.3)
    # antes de roubar, quase todo mundo pede (orgulho e vergonha pesam, e quem já pediu muito evita voltar)
    s["pedir_ajuda"] = (min(1.3, desperation * 0.8) + pers.agreeableness * 0.2 - n.esteem * 0.1 - 0.2
                        - p.asked_help * 0.15 - water_pressure * 1.0) if food_pressure > 0.5 else -1
    s["buscar_tratamento"] = (b.illness_severity * 1.8 + b.injured * 1.5 - 0.1) if (b.illness or b.injured > 0.15) else -1
    s["rezar"] = pers.faith * 0.6 + m.stress * 0.4 - 0.3
    s["descansar"] = (1 - b.energy) * 1.0 + b.illness_severity * 0.5
    s["trocar"] = food_pressure * 0.6 + p.skills.get("negociação", 0) * 0.4 - 0.25 if not can_buy else -1
    crisis = world.crisis_level()
    s["organizar_comunidade"] = (pers.leadership * 0.5 + pers.empathy * 0.15 + crisis * 1.3 - 0.75)         if p.group_id is None and crisis > 0.2 else -1

    # crimes: só quando a moral cede à necessidade/ganância
    temptation = desperation * 0.55 + pers.greed * 0.45 + pers.impulsivity * 0.2 + (1 - world.effective_police()) * 0.2
    # depois de um crime, quem ainda tem consciência segura a mão por um tempo (medo, culpa)
    if p.days_since_crime < 20:
        temptation -= m.morality * 0.6 + (1 - pers.impulsivity) * 0.2
    # crime exige ocasião e coragem; ninguém sai roubando todo dia
    temptation -= 0.25 * (1 - pers.courage)
    # quem já foi descoberto sabe que será vigiado e pode apanhar; quem ainda tem nome a zelar também pesa isso
    temptation -= (0.12 * (1 - p.reputation) + p.mind.fear * 0.4 * p.reputation)
    cooldown = p.days_since_crime < 7
    s["roubar"] = -1 if cooldown else temptation - m.morality * 1.25 - 0.2
    s["assaltar"] = -1 if cooldown else         temptation * 0.9 + pers.courage * 0.2 + (0.2 if hh.weapons else 0) - m.morality * 1.6 - 0.45
    s["saquear_mercado"] = (temptation * 0.8 + world.unrest * 0.8 - m.morality * 1.1 - 0.3) if city.stock.market_food > 5 else -1
    wb = p.wellbeing
    s["ir_embora"] = ((1 - wb) * 0.9 + pers.openness * 0.2 + pers.courage * 0.15 - 0.85 - len(p.family_ids()) * 0.04
                      - (0.2 if p.group_id else 0)) if wb < 0.5 else -1

    # grupos mudam comportamento
    g = world.groups.get(p.group_id) if p.group_id is not None else None
    if g:
        if g.kind == "gangue":
            s["roubar"] += 0.25
            s["assaltar"] += 0.2
        elif g.kind in ("cooperativa", "comunidade religiosa"):
            s["ajudar"] += 0.25
            s["plantar"] += 0.15
            s["roubar"] -= 0.3
        elif g.kind == "milícia de bairro":
            s["socializar"] += 0.1
            s["assaltar"] -= 0.3

    if p.is_child:
        allowed = ("socializar", "descansar", "buscar_agua", "cuidar_familia") + (("buscar_lenha",) if p.age >= 10 else ())
        return {k: v for k, v in s.items() if k in allowed} or {"descansar": 1}
    if p.is_elder:
        s["trabalhar"] = -1 if p.profession == "aposentado" else s["trabalhar"]
        s["assaltar"] -= 0.5
        s["cacar_pescar"] -= 0.3
    return s


def choose_action(scores: dict[str, float], p: Person, rng: random.Random) -> str:
    """Softmax com temperatura ligada à impulsividade."""
    temp = 0.08 + p.personality.impulsivity * 0.12
    items = [(a, v) for a, v in scores.items() if v > -0.9]
    if not items:
        return "descansar"
    mx = max(v for _, v in items)
    weights = [math.exp((v - mx) / temp) for _, v in items]
    return rng.choices([a for a, _ in items], weights)[0]


def top_options(scores: dict[str, float], k: int = 6) -> list[str]:
    """Opções mais plausíveis (oferecidas à IA quando ela decide)."""
    ranked = sorted(((a, v) for a, v in scores.items() if v > -0.9), key=lambda x: -x[1])
    opts = [a for a, _ in ranked[:k]]
    # dilemas morais aparecem como opção se estiverem minimamente tentadores
    for crime in ("roubar", "assaltar", "saquear_mercado"):
        if crime in scores and scores[crime] > -0.6 and crime not in opts:
            opts.append(crime)
    return opts
