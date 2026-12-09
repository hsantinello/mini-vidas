"""Contágio: doenças passam de pessoa para pessoa pela rede de contatos do dia.

Cada pessoa registra onde esteve (casa, trabalho, escola, mercado, igreja, hospital) e com quem conversou.
No fim do dia, quem está doente com uma doença contagiosa pode infectar os moradores da mesma casa,
algumas pessoas que estiveram no mesmo lugar e quem teve contato direto com ela.
"""
from __future__ import annotations

from collections import defaultdict
from typing import TYPE_CHECKING

from ..agents.body import ILLNESSES, IMMUNITY_DAYS
from ..agents.person import Person

if TYPE_CHECKING:
    from .engine import World

# probabilidade de transmissão por contato e por dia: (casa, mesmo lugar, contato direto)
BETA = {
    "gripe": (0.06, 0.014, 0.05),
    "pneumonia": (0.008, 0.0015, 0.006),
    "diarreia": (0.035, 0.002, 0.004),   # fecal-oral: depende muito da água e da higiene da casa
    "cólera": (0.07, 0.004, 0.008),
}
WATERBORNE = ("diarreia", "cólera")
PLACE_CONTACTS = 6   # quantas pessoas do mesmo lugar cada doente encontra de perto
ACTION_PLACE = {"comprar_comida": "market", "saquear_mercado": "market", "trocar": "market", "rezar": "church",
                "buscar_tratamento": "hospital", "organizar_comunidade": "square"}


class Contacts:
    def __init__(self) -> None:
        self.places: dict[str, list[int]] = defaultdict(list)
        self.pairs: list[tuple[int, int]] = []

    def at(self, place: str, pid: int) -> None:
        self.places[place].append(pid)

    def met(self, a: int, b: int) -> None:
        self.pairs.append((a, b))


def record_action(world: "World", p: Person, action: str) -> None:
    from ..agents.behavior import workplace_open
    from ..agents.generator import PROFESSIONS
    c = world.contacts
    if action == "trabalhar" and workplace_open(p, world):
        c.at("work:" + PROFESSIONS.get(p.profession, (0, {}, 0, "square"))[3], p.id)
    elif action in ACTION_PLACE:
        c.at(ACTION_PLACE[action], p.id)


def record_school(world: "World") -> None:
    """Crianças de 6 a 17 anos vão à escola nos dias úteis enquanto há governo."""
    if not (world.city.rules.government or world.adapt.get("school")) or world.day % 7 >= 5:
        return
    for p in world.active_people():
        if 6 <= p.age < 18:
            world.contacts.at("school", p.id)


def susceptibility(p: Person, world: "World", illness: str) -> float:
    b = p.body
    if b.illness is not None or b.immune.get(illness, -1) > world.day:
        return 0.0
    s = 1 + b.hunger * 1.2 + (1 - b.health) * 0.8
    if p.is_elder or p.age < 5:
        s *= 1.4
    hh = world.city.households[p.household_id]
    if illness in ("gripe", "pneumonia"):
        if world.city.clock.season == "inverno":
            s *= 1.4
        if hh.cooking == "lenha" and (p.age < 5 or p.is_elder):
            s *= 1.3   # fumaça de fogão a lenha dentro de casa
    if illness in WATERBORNE:
        wq = world.city.stock.water_quality
        unsafe = 0.0 if world.city.rules.running_water else (1 - wq) * (0.35 if hh.cooking != "cru" else 1.0)
        s *= 1 + unsafe * 3 + (1.0 if hh.cooking == "cru" else 0)
    return s


def infect(world: "World", p: Person, illness: str, source: Person) -> None:
    p.body.illness = illness
    p.body.illness_severity = ILLNESSES[illness][0]
    world.infections_today += 1
    world.infections_total = getattr(world, "infections_total", 0) + 1


def spread(world: "World") -> None:
    """Transmissão do dia. Chamado depois das ações e antes do corpo de cada um ser atualizado."""
    rng, people, c = world.rng, world.people, world.contacts
    sick = [p for p in world.active_people()
            if p.body.illness in BETA and p.body.illness_severity > 0.05]
    if not sick:
        return
    where: dict[int, list[str]] = defaultdict(list)
    for place, ids in c.places.items():
        for pid in ids:
            where[pid].append(place)
    partners: dict[int, list[int]] = defaultdict(list)
    for a, b in c.pairs:
        partners[a].append(b)
        partners[b].append(a)

    new: list[tuple[Person, str, Person]] = []
    for s in sick:
        ill = s.body.illness
        bh, bp, bd = BETA[ill]
        strength = 0.5 + s.body.illness_severity   # mais grave = mais contagioso
        targets: list[tuple[int, float]] = []
        for pid in world.city.households[s.household_id].members:
            if pid != s.id:
                targets.append((pid, bh))
        for place in where.get(s.id, []):
            others = [i for i in c.places[place] if i != s.id]
            for pid in rng.sample(others, min(PLACE_CONTACTS, len(others))):
                targets.append((pid, bp * (2.0 if place == "hospital" else 1.0)))
        for pid in partners.get(s.id, []):
            targets.append((pid, bd))
        for pid, beta in targets:
            o = people.get(pid)
            if o is None or not o.active:
                continue
            if rng.random() < beta * strength * susceptibility(o, world, ill):
                new.append((o, ill, s))
    for o, ill, s in new:
        if o.body.illness is None:
            infect(world, o, ill, s)


__all__ = ["Contacts", "record_action", "record_school", "spread", "IMMUNITY_DAYS"]
