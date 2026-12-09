"""Aplica as ações ao mundo. A IA nunca cria recursos: só escolhe a ação; as regras decidem o resultado."""
from __future__ import annotations

from typing import TYPE_CHECKING

from ..agents.behavior import workplace_open
from ..agents.generator import PROFESSIONS
from ..agents.memory import remember
from ..agents.person import Person, clamp
from . import society

if TYPE_CHECKING:
    from .engine import World


def apply_action(world: "World", p: Person, action: str, target_id: int | None = None) -> str:
    from .health import record_action
    fn = HANDLERS.get(action, _rest)
    p.last_action = action
    record_action(world, p, action)
    return fn(world, p, target_id)


def _hh(world, p):
    return world.city.households[p.household_id]


def _work(world: "World", p: Person, _t) -> str:
    if not workplace_open(p, world):
        return _rest(world, p, None)
    r = world.city.rules
    base = PROFESSIONS.get(p.profession, (0, {}, 5, ""))[2]
    wage = base * (0.6 + p.personality.conscientiousness * 0.6) / r.price_level
    if p.profession == "agricultor":
        produced = (2.2 + p.skills.get("agricultura", 0.5) * 2.5) * r.farm_productivity * world.season_factor() * world.adapt.get("farm", 1.0)
        keep = produced * (0.35 if r.market_open else 0.6)   # sem mercado formal, vende na feira
        _hh(world, p).food += keep
        world.city.stock.market_food += produced - keep
        wage *= 0.8
    elif p.profession == "caçador/pescador":
        got = world.take_wild_food(1.5 + p.skills.get("sobrevivência", 0.5) * 2)
        _hh(world, p).food += got * 0.5
        world.city.stock.market_food += got * 0.5
    elif p.profession == "cozinheiro":
        world.city.stock.market_food += 0.5
    elif p.profession in ("médico", "enfermeiro"):
        world.medical_staff_today += 1 if p.profession == "enfermeiro" else 2.5
    elif p.profession == "policial":
        world.police_today += 1
    if p.profession in ("funcionário público", "professor", "policial", "médico", "enfermeiro") and not r.government:
        wage *= 0.1  # sem governo, quase ninguém paga
    _hh(world, p).money += wage
    p.needs.purpose = clamp(p.needs.purpose - 0.06)
    p.needs.esteem = clamp(p.needs.esteem - 0.03)
    p.body.energy = clamp(p.body.energy - 0.15)
    return f"trabalhou como {p.job}"


def _farm(world: "World", p: Person, _t) -> str:
    r = world.city.rules
    hh = _hh(world, p)
    skill = p.skills.get("agricultura", 0.2)
    produced = (0.6 + skill * 2.2) * r.farm_productivity * world.season_factor() * (1.3 if hh.has_garden else 0.7) * world.adapt.get("farm", 1.0)
    produced *= 1 + min(hh.tools, 3) * 0.1
    hh.food += produced
    if not hh.has_garden and world.rng.random() < 0.03 + skill * 0.05:
        hh.has_garden = True
        remember(p, world.day, "Consegui montar uma horta no quintal.", 4, ["comida"])
    p.skills["agricultura"] = min(1.0, skill + 0.002)
    p.needs.purpose = clamp(p.needs.purpose - 0.04)
    p.body.energy = clamp(p.body.energy - 0.15)
    return f"cultivou e colheu {produced:.1f} porções"


def _forage(world: "World", p: Person, _t) -> str:
    skill = p.skills.get("sobrevivência", 0.2)
    want = 0.8 + skill * 2.5
    got = world.take_wild_food(want)
    _hh(world, p).food += got
    p.skills["sobrevivência"] = min(1.0, skill + 0.003)
    p.body.energy = clamp(p.body.energy - 0.2)
    if world.rng.random() < 0.006 * (1.5 - skill):
        p.body.injured = clamp(p.body.injured + 0.3)
        remember(p, world.day, "Me machuquei feio na mata.", 6, ["ferimento"])
        world.log.add(world.day, "acidente", f"{p.short()} se feriu caçando na mata.", 3, [p.id])
    return f"caçou/pescou {got:.1f} porções"


def _buy(world: "World", p: Person, _t) -> str:
    s, hh = world.city.stock, _hh(world, p)
    size = max(1, sum(1 for i in hh.members if world.people[i].active))
    bought_gas = ""
    # gás primeiro: sem ele não dá para cozinhar o que se compra
    if hh.gas < 4 and s.gas_bottles >= 1 and hh.money >= s.gas_price and world.city.rules.market_open:
        hh.money -= s.gas_price
        s.gas_bottles -= 1
        hh.gas += 13
        bought_gas = "comprou um botijão de gás"
    if s.market_food <= 1:   # comida local (feira) continua à venda mesmo com o mercado formal fechado
        return bought_gas or "tentou comprar comida mas não conseguiu"
    want = size * (2 + p.personality.conscientiousness * 3)  # quem é previdente estoca mais
    affordable = hh.money / max(0.1, s.market_price)
    qty = min(want, affordable, s.market_food)
    if qty <= 0:
        return bought_gas or "tentou comprar comida mas não conseguiu"
    hh.money -= qty * s.market_price
    s.market_food -= qty
    hh.food += qty
    world.food_demand_today += qty
    return f"comprou {qty:.0f} porções de comida" + (f" e {bought_gas.replace('comprou ', '')}" if bought_gas else "")


def _mutirao(world: "World", p: Person, _t) -> str:
    from .adaptation import work_on_project
    return work_on_project(world, p) or _rest(world, p, None)


def _ask_help(world: "World", p: Person, _t) -> str:
    hh = _hh(world, p)
    n = max(1, sum(1 for i in hh.members if world.people[i].active))
    p.asked_help += 1
    asked = [i for i in p.family_ids()] + world.neighbors(p)[:10]
    world.rng.shuffle(asked)
    for oid in asked[:5]:
        o = world.people.get(oid)
        if not o or not o.active or o.household_id == hh.id:
            continue
        oh = _hh(world, o)
        on = max(1, sum(1 for i in oh.members if world.people[i].active))
        if oh.food / on < 2.5:
            continue
        r = o.rel(p.id)
        chance = 0.25 + o.personality.empathy * 0.4 + r.affinity * 0.3 + (0.25 if oid in p.family_ids() else 0) - p.reputation * 0.4
        if world.rng.random() < chance:
            gift = min(oh.food * 0.2, n * 2.0)
            oh.food -= gift
            hh.food += gift
            world.contacts.met(p.id, o.id)
            r.affinity = clamp(r.affinity + 0.03, -1, 1)
            p.rel(o.id).affinity = clamp(p.rel(o.id).affinity + 0.1, -1, 1)
            world.log.add(world.day, "ajuda", f"{o.short()} deu {gift:.0f} porções a {p.short()}, que pediu ajuda.", 2, [o.id, p.id])
            if world.rng.random() < 0.2:
                remember(p, world.day, f"Precisei pedir comida a {o.name}. {o.name.split()[0]} ajudou.", 5, ["ajuda", "vergonha"], [o.id])
            return f"pediu ajuda e ganhou {gift:.0f} porções de {o.name}"
    p.needs.esteem = clamp(p.needs.esteem + 0.05)
    if world.rng.random() < 0.15:
        remember(p, world.day, "Pedi ajuda e ninguém pôde dar nada.", 5, ["fome", "desamparo"])
    return "pediu ajuda, mas ninguém pôde dar"


def _firewood(world: "World", p: Person, _t) -> str:
    c = world.city
    ratio = c.wood / max(1.0, c.wood_capacity)
    # com a mata perto desmatada, é preciso andar horas e se volta com menos (mas sempre se acha alguma coisa)
    full = (10 + p.skills.get("sobrevivência", 0.2) * 8 + p.skills.get("força", 0.3) * 6) * (0.5 if p.age < 14 else 1.0)
    near = min(c.wood, full * (ratio ** 0.5))
    c.wood -= near
    far = max(0.0, full * 0.45 - near) if near < full * 0.45 else 0.0
    got = near + far
    _hh(world, p).firewood += got
    p.body.energy = clamp(p.body.energy - 0.25 - (1 - ratio) * 0.15)
    if world.rng.random() < 0.003 + (1 - ratio) * 0.003:
        p.body.injured = clamp(p.body.injured + 0.25)
        remember(p, world.day, "Me cortei feio buscando lenha.", 6, ["ferimento"])
        world.log.add(world.day, "acidente", f"{p.short()} se feriu buscando lenha.", 3, [p.id])
    if ratio < 0.15 and world.rng.random() < 0.05:
        remember(p, world.day, "Não sobrou lenha perto da cidade, tive que andar horas.", 5, ["lenha"])
    return f"trouxe {got:.0f} kg de lenha"


def _water(world: "World", p: Person, _t) -> str:
    hh = _hh(world, p)
    size = max(1, sum(1 for i in hh.members if world.people[i].active))
    scarcity = world.city.rules.water_scarcity
    got = (size * 2.5 + 3) * (1 - scarcity * 0.7) * (1.5 if hh.has_well else 1)
    hh.water += got
    p.body.energy = clamp(p.body.energy - 0.12)
    return f"buscou {got:.0f} porções de água"


def _socialize(world: "World", p: Person, target_id) -> str:
    o = world.pick_contact(p, target_id)
    if o is None:
        return _rest(world, p, None)
    world.contacts.met(p.id, o.id)
    for a, b in ((p, o), (o, p)):
        r = a.rel(b.id)
        r.affinity = clamp(r.affinity + 0.05 + world.rng.gauss(0, 0.03), -1, 1)
        r.trust = clamp(r.trust + 0.02)
        a.needs.belonging = clamp(a.needs.belonging - 0.15)
        a.mind.stress = clamp(a.mind.stress - 0.02)
    # romance entre solteiros adultos
    world.maybe_romance(p, o)
    if world.rng.random() < 0.05:
        remember(p, world.day, f"Conversei bastante com {o.name}.", 2, ["amizade"], [o.id])
    return f"passou tempo com {o.name}"


def _help(world: "World", p: Person, target_id) -> str:
    o = world.pick_needy(p, target_id)
    if o is None:
        return _socialize(world, p, None)
    world.contacts.met(p.id, o.id)
    my, their = _hh(world, p), _hh(world, o)
    gift = min(my.food * 0.25, 3.0)
    if gift >= 0.5 and my is not their:
        my.food -= gift
        their.food += gift
    o.mind.mood = clamp(o.mind.mood + 0.05)
    o.mind.hope = clamp(o.mind.hope + 0.03)
    r = o.rel(p.id)
    r.affinity = clamp(r.affinity + 0.15, -1, 1)
    r.trust = clamp(r.trust + 0.1)
    p.needs.esteem = clamp(p.needs.esteem - 0.08)
    p.needs.purpose = clamp(p.needs.purpose - 0.05)
    remember(o, world.day, f"{p.name} me ajudou quando eu precisava.", 6, ["ajuda", "gratidão"], [p.id])
    remember(p, world.day, f"Ajudei {o.name}, que estava passando necessidade.", 4, ["ajuda"], [o.id])
    world.log.add(world.day, "ajuda", f"{p.short()} ajudou {o.short()}.", 2, [p.id, o.id])
    return f"ajudou {o.name}"


def _family(world: "World", p: Person, _t) -> str:
    for fid in p.family_ids():
        f = world.people[fid]
        if f.active and f.household_id == p.household_id:
            f.needs.belonging = clamp(f.needs.belonging - 0.08)
            if f.body.illness:
                f.body.illness_severity = clamp(f.body.illness_severity - 0.02 - p.skills.get("medicina", 0) * 0.03)
    p.needs.belonging = clamp(p.needs.belonging - 0.1)
    return "cuidou da família"


def _treatment(world: "World", p: Person, _t) -> str:
    r, s = world.city.rules, world.city.stock
    eff = (r.hospital_efficiency + world.adapt.get("health", 0)) * min(1.0, 0.3 + world.medical_capacity())
    if s.medicine >= 1:
        s.medicine -= 1
        eff += 0.3
    b = p.body
    b.illness_severity = clamp(b.illness_severity - 0.12 * eff)
    b.injured = clamp(b.injured - 0.1 * eff)
    b.health = clamp(b.health + 0.02 * eff)
    if b.illness_severity <= 0.03:
        b.illness, b.illness_severity = None, 0.0
    return f"buscou tratamento (eficácia {eff:.0%})"


def _pray(world: "World", p: Person, _t) -> str:
    p.mind.stress = clamp(p.mind.stress - 0.05 - p.personality.faith * 0.05)
    p.mind.hope = clamp(p.mind.hope + 0.03 * p.personality.faith)
    p.needs.belonging = clamp(p.needs.belonging - 0.06)
    p.needs.purpose = clamp(p.needs.purpose - 0.03)
    return "rezou na igreja"


def _rest(world: "World", p: Person, _t) -> str:
    p.body.energy = clamp(p.body.energy + 0.2)
    p.mind.stress = clamp(p.mind.stress - 0.02)
    p.last_action = "descansar"
    return "descansou"


def _trade(world: "World", p: Person, _t) -> str:
    o = world.pick_contact(p, None, need_food=True)
    hh = _hh(world, p)
    if o is None:
        return _rest(world, p, None)
    other = _hh(world, o)
    skill = p.skills.get("negociação", 0.2)
    if other.food > 4 and (hh.money > 5 or hh.tools > 1):
        qty = min(other.food * 0.2, 1 + skill * 3)
        price = qty * world.city.stock.market_price * (1.2 - skill * 0.4)
        if hh.money >= price:
            hh.money -= price
            other.money += price
        else:
            hh.tools -= 1
            other.tools += 1
        other.food -= qty
        hh.food += qty
        p.skills["negociação"] = min(1.0, skill + 0.003)
        return f"trocou com {o.name} e conseguiu {qty:.1f} porções"
    return "tentou trocar, sem sucesso"


def _organize(world: "World", p: Person, _t) -> str:
    if p.group_id is not None:
        return _socialize(world, p, None)
    # prefere entrar no grupo de alguém de confiança a fundar outro
    for oid, rel in sorted(p.relations.items(), key=lambda x: -x[1].affinity)[:10]:
        o = world.people.get(oid)
        if o and o.active and o.group_id and rel.affinity > 0.4:
            g = world.groups[o.group_id]
            if g.kind != "extinto" and society.wants_to_join(p, g, world.people[g.leader], rel.affinity):
                society.join(world, p, g)
                return f"entrou no grupo '{g.name}'"
    if world.rng.random() < 0.15 + p.personality.leadership * 0.3:
        g = society.try_found_group(world, p)
        if g:
            return f"fundou o grupo '{g.name}'"
    p.needs.esteem = clamp(p.needs.esteem + 0.03)
    return "tentou organizar os vizinhos, mas pouca gente apareceu"


def _steal(world: "World", p: Person, target_id) -> str:
    victim = world.pick_victim(p, target_id)
    if victim is None:
        return _rest(world, p, None)
    vh, hh = _hh(world, victim), _hh(world, p)
    defense = vh.security * 0.5 + (0.2 if vh.weapons else 0) + world.guard_bonus(victim)
    success = world.rng.random() > defense * (1.2 - p.skills.get("sobrevivência", 0.3) * 0.4)
    p.crimes += 1
    if success:
        food = min(vh.food * 0.4, 6)
        money = min(vh.money * 0.3, 80)
        vh.food -= food
        vh.money -= money
        hh.food += food
        hh.money += money
        text = f"{p.short()} roubou a casa de {victim.short()} ({food:.0f} porções, R${money:.0f})."
    else:
        text = f"{p.short()} tentou roubar a casa de {victim.short()}, mas falhou."
    caught = world.police_catches(p)
    _crime_consequences(world, p, victim, "roubo", success, caught, text, 5)
    return text


def _assault(world: "World", p: Person, target_id) -> str:
    victim = world.pick_victim(p, target_id, violent=True)
    if victim is None:
        return _rest(world, p, None)
    hh, vh = _hh(world, p), _hh(world, victim)
    atk = p.skills.get("combate", 0.2) + p.personality.courage * 0.3 + (0.3 if hh.weapons else 0) + world.rng.random() * 0.5
    dfn = victim.skills.get("combate", 0.2) + victim.personality.courage * 0.2 + (0.3 if vh.weapons else 0) \
        + world.rng.random() * 0.5 + world.guard_bonus(victim)
    p.crimes += 1
    if atk > dfn:
        dmg = world.rng.uniform(0.05, 0.35) + (0.15 if hh.weapons else 0)
        victim.body.injured = clamp(victim.body.injured + dmg)
        victim.body.health = clamp(victim.body.health - dmg * 0.35)
        loot_f, loot_m = min(vh.food * 0.5, 8), min(vh.money * 0.5, 150)
        vh.food -= loot_f
        vh.money -= loot_m
        hh.food += loot_f
        hh.money += loot_m
        text = f"{p.short()} assaltou {victim.short()} com violência, deixando a vítima ferida."
        success = True
        if victim.body.health <= 0.02:
            victim.body.health = 0.0
            text = f"{p.short()} matou {victim.short()} durante um assalto."
            world.kill(victim, "assassinato", killer=p)
    else:
        p.body.injured = clamp(p.body.injured + world.rng.uniform(0.1, 0.4))
        text = f"{p.short()} tentou assaltar {victim.short()}, mas levou a pior."
        success = False
    caught = world.police_catches(p, violent=True)
    _crime_consequences(world, p, victim, "assalto", success, caught, text, 7)
    return text


def _loot(world: "World", p: Person, _t) -> str:
    s = world.city.stock
    world.looters_today.append(p.id)
    take = min(s.market_food, 4 + p.personality.greed * 6)
    s.market_food -= take
    _hh(world, p).food += take
    p.crimes += 1
    p.mind.morality = clamp(p.mind.morality - 0.03)
    remember(p, world.day, f"Participei do saque ao mercado e peguei {take:.0f} porções.", 6, ["crime", "saque"])
    return f"saqueou o mercado ({take:.0f} porções)"


def _leave(world: "World", p: Person, _t) -> str:
    world.migrate(p)
    return "foi embora da cidade"


def _crime_consequences(world: "World", p: Person, victim: Person, kind: str, success: bool, caught: bool,
                        text: str, importance: int) -> None:
    world.log.add(world.day, kind, text + (" Foi preso." if caught else ""), importance, [p.id, victim.id],
                  success=success, caught=caught)
    remember(victim, world.day, f"Fui vítima de {kind} por {p.name}." if world.rng.random() < 0.6
             else f"Fui vítima de {kind}; não sei quem foi.", importance, ["crime", "medo"],
             [p.id])
    victim.mind.fear = clamp(victim.mind.fear + 0.3)
    vh = world.city.households[victim.household_id]
    vh.security = clamp(vh.security + 0.12)  # a vítima tranca a casa, arruma cachorro, vigia
    p.days_since_crime = 0
    victim.needs.safety = clamp(victim.needs.safety + 0.35)
    victim.mind.trust_institutions = clamp(victim.mind.trust_institutions - 0.05)
    r = victim.rel(p.id)
    r.affinity = clamp(r.affinity - 0.6, -1, 1)
    r.trust = 0.0
    r.kind = "inimigo" if r.kind not in ("cônjuge", "filho", "filha", "pai", "mãe", "irmão", "irmã") else r.kind
    remember(p, world.day, f"Cometi {kind} contra {victim.name}." + (" Fui pego." if caught else ""),
             importance - 1, ["crime", "culpa"] if p.mind.morality > 0.3 else ["crime"], [victim.id])
    p.mind.stress = clamp(p.mind.stress + p.mind.morality * 0.15)  # culpa
    for fid in victim.family_ids():
        f = world.people[fid]
        if f.active:
            f.needs.safety = clamp(f.needs.safety + 0.15)
            f.rel(p.id).affinity = clamp(f.rel(p.id).affinity - 0.3, -1, 1)
    # bairro fica mais inseguro
    for nid in world.neighbors(victim)[:8]:
        world.people[nid].needs.safety = clamp(world.people[nid].needs.safety + 0.05)
    # cidade pequena: todo mundo se conhece. Mesmo sem polícia, o ladrão costuma ser descoberto, perde a
    # confiança da vizinhança, e às vezes apanha ("justiça com as próprias mãos")
    if not caught and world.rng.random() < 0.4 + (0.15 if kind == "assalto" else 0):
        p.reputation = clamp(p.reputation + 0.35)
        for nid in world.neighbors(victim)[:12] + victim.family_ids():
            o = world.people.get(nid)
            if o and o.active and o.id != p.id:
                o.rel(p.id).affinity = clamp(o.rel(p.id).affinity - 0.25, -1, 1)
                o.rel(p.id).trust = clamp(o.rel(p.id).trust - 0.3)
        remember(p, world.day, "Descobriram que fui eu. Agora a vizinhança me olha torto.", 7, ["crime", "vergonha"])
        if world.rng.random() < 0.25 * (1.5 - world.city.rules.police_strength):
            p.body.injured = clamp(p.body.injured + world.rng.uniform(0.1, 0.35))
            p.mind.fear = clamp(p.mind.fear + 0.4)
            world.log.add(world.day, "justiçamento", f"Vizinhos de {victim.short()} deram uma surra em {p.short()}.",
                          6, [p.id, victim.id])
            remember(p, world.day, "Os vizinhos me pegaram e me bateram.", 8, ["violência", "medo"])
    if caught:
        hh = _hh(world, p)
        hh.money *= 0.6
        p.needs.esteem = clamp(p.needs.esteem + 0.3)
        remember(p, world.day, "Fui preso e humilhado na frente de todos.", 7, ["prisão", "vergonha"])


HANDLERS = {
    "trabalhar": _work, "plantar": _farm, "cacar_pescar": _forage, "comprar_comida": _buy,
    "buscar_agua": _water, "socializar": _socialize, "ajudar": _help, "cuidar_familia": _family,
    "buscar_tratamento": _treatment, "rezar": _pray, "descansar": _rest, "trocar": _trade,
    "organizar_comunidade": _organize, "roubar": _steal, "assaltar": _assault,
    "saquear_mercado": _loot, "ir_embora": _leave, "buscar_lenha": _firewood, "pedir_ajuda": _ask_help, "mutirao": _mutirao,
}
