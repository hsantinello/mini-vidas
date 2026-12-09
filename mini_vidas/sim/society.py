"""Grupos emergentes: cooperativas, gangues, milícias, comunidades religiosas."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from ..agents.memory import remember
from ..agents.person import Person

if TYPE_CHECKING:
    from .engine import World

GROUP_NAMES = {
    "cooperativa": ["Mutirão {}", "Cooperativa {}", "União do Bairro {}"],
    "gangue": ["Bonde do {}", "Os Lobos de {}", "Facção {}"],
    "milícia de bairro": ["Guarda Comunitária {}", "Vigília {}"],
    "comunidade religiosa": ["Irmandade {}", "Comunidade da Fé {}"],
}


@dataclass
class Group:
    id: int
    name: str
    kind: str
    leader: int
    founded_day: int
    members: set[int] = field(default_factory=set)
    food_pool: float = 0.0
    reputation: float = 0.5


def decide_group_kind(leader: Person) -> str:
    m, p = leader.mind, leader.personality
    if m.morality < 0.38 and p.greed > 0.45:
        return "gangue"
    if p.faith > 0.72:
        return "comunidade religiosa"
    if p.courage > 0.62 and m.trust_institutions < 0.5:
        return "milícia de bairro"
    return "cooperativa"


def recruitable(world: "World", leader: Person, kind: str) -> list[Person]:
    probe = Group(0, "", kind, leader.id, world.day)
    out = []
    for oid, rel in sorted(leader.relations.items(), key=lambda x: -x[1].affinity)[:25]:
        o = world.people.get(oid)
        if o and o.active and o.group_id is None and not o.is_child and wants_to_join(o, probe, leader, rel.affinity):
            out.append(o)
    return out


def try_found_group(world: "World", leader: Person) -> Group | None:
    """Só nasce um grupo se o fundador convencer pelo menos 3 pessoas."""
    kind = decide_group_kind(leader)
    if len(recruitable(world, leader, kind)) < 3:
        return None
    return found_group(world, leader, kind)


def found_group(world: "World", leader: Person, kind: str | None = None) -> Group:
    kind = kind or decide_group_kind(leader)
    gid = len(world.groups) + 1
    surname = leader.name.split()[-1]
    name = world.rng.choice(GROUP_NAMES[kind]).format(surname)
    g = Group(gid, name, kind, leader.id, world.city.clock.day, {leader.id})
    world.groups[gid] = g
    leader.group_id = gid
    leader.needs.purpose = max(0.0, leader.needs.purpose - 0.4)
    leader.needs.esteem = max(0.0, leader.needs.esteem - 0.3)
    remember(leader, world.day, f"Fundei o grupo '{name}' ({kind}).", 8, ["grupo", "liderança"])
    world.log.add(world.day, "grupo", f"{leader.short()} fundou '{name}', uma {kind}.", 7, [leader.id],
                  group=gid, group_kind=kind)
    # recruta conhecidos compatíveis
    for oid, rel in sorted(leader.relations.items(), key=lambda x: -x[1].affinity)[:25]:
        o = world.people.get(oid)
        if not o or not o.active or o.group_id is not None or o.is_child:
            continue
        if wants_to_join(o, g, leader, rel.affinity):
            join(world, o, g)
    return g


def wants_to_join(p: Person, g: Group, leader: Person, affinity: float) -> bool:
    fit = affinity * 0.6
    if g.kind == "gangue":
        fit += (0.5 - p.mind.morality) + p.personality.greed * 0.3 + p.body.hunger * 0.3
    elif g.kind == "comunidade religiosa":
        fit += p.personality.faith * 0.6 - 0.2
    elif g.kind == "milícia de bairro":
        fit += p.personality.courage * 0.3 + p.needs.safety * 0.4 - 0.2
    else:
        fit += p.personality.agreeableness * 0.3 + p.needs.belonging * 0.3 + p.body.hunger * 0.2 - 0.1
    return fit > 0.35


def join(world: "World", p: Person, g: Group) -> None:
    p.group_id = g.id
    g.members.add(p.id)
    p.needs.belonging = max(0.0, p.needs.belonging - 0.3)
    remember(p, world.day, f"Entrei no grupo '{g.name}' ({g.kind}), liderado por {world.people[g.leader].name}.",
             6, ["grupo"], [g.leader])


def daily_groups(world: "World") -> None:
    """Efeitos diários dos grupos."""
    for g in list(world.groups.values()):
        g.members = {m for m in g.members if world.people[m].active}
        if not g.members:
            if g.kind != "extinto":
                world.log.add(world.day, "grupo", f"O grupo '{g.name}' deixou de existir.", 5)
            g.kind = "extinto"
            continue
        if g.kind == "extinto":
            continue
        if g.leader not in g.members:
            new = max(g.members, key=lambda i: world.people[i].personality.leadership)
            world.log.add(world.day, "grupo", f"{world.people[new].short()} assumiu a liderança de '{g.name}'.", 5, [new])
            g.leader = new
        if g.kind in ("cooperativa", "comunidade religiosa"):
            _share_food(world, g)
        if g.kind == "comunidade religiosa":
            for m in g.members:
                world.people[m].mind.stress = max(0.0, world.people[m].mind.stress - 0.01)
        if g.kind == "milícia de bairro":
            for m in g.members:
                world.people[m].needs.safety = max(0.0, world.people[m].needs.safety - 0.02)


def _share_food(world: "World", g: Group) -> None:
    """Casas com sobra doam para casas do grupo em falta."""
    hhs = {world.people[m].household_id for m in g.members}
    homes = [world.city.households[h] for h in hhs]
    if len(homes) < 2:
        return
    sizes = {h.id: max(1, sum(1 for i in h.members if world.people[i].active)) for h in homes}
    rich = [h for h in homes if h.food / sizes[h.id] > 5]
    poor = [h for h in homes if h.food / sizes[h.id] < 1.5]
    for d in rich:
        for r in poor:
            give = min(d.food - 5 * sizes[d.id], 2 * sizes[r.id])
            if give > 0.5:
                d.food -= give
                r.food += give


def monthly_group_formation(world: "World") -> None:
    crisis = world.crisis_level()
    if crisis < 0.25:
        return
    candidates = [p for p in world.active_people() if p.group_id is None and not p.is_child
                  and p.personality.leadership > 0.68 and p.age >= 18]
    world.rng.shuffle(candidates)
    max_new = 1 + int(crisis * 3)
    for p in candidates[:max_new]:
        if world.rng.random() < crisis * 0.5:
            try_found_group(world, p)
    # recrutamento contínuo
    for g in world.groups.values():
        if g.kind == "extinto":
            continue
        leader = world.people[g.leader]
        for oid, rel in list(leader.relations.items())[:40]:
            o = world.people.get(oid)
            if o and o.active and o.group_id is None and not o.is_child and wants_to_join(o, g, leader, rel.affinity):
                join(world, o, g)
