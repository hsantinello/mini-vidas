"""Adaptação no longo prazo: a cidade aprende a viver no novo mundo.

Três mecanismos, inspirados no que crises longas reais mostraram:
- Obras comunitárias (mutirões): poços, fogões eficientes, hortas coletivas, roda d'água, bosque de lenha, energia
  solar no posto de saúde, saneamento, escola e posto de saúde comunitários, rota de comércio com cidades vizinhas.
  (Cuba: hortas urbanas, tração animal, "medicina verde"; Porto Rico: microrredes solares comunitárias e cozinhas
  comunitárias; Sarajevo: fogões improvisados e hortas nos parques.)
- Conselho comunitário: quando o governo some e a crise persiste, os moradores elegem um conselho, organizam vigia
  noturna, dividem comida e escolhem as obras. (Venezuela: conselhos comunais; Porto Rico: lideranças locais.)
- Chegada de famílias: gente das cidades grandes (que ficam piores sem energia) chega no começo; quando a cidade se
  reorganiza, alguns que partiram voltam e outros chegam.
Cada obra precisa de alguém com a habilidade certa, de dias de trabalho de voluntários e às vezes de materiais.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Callable

from ..agents.memory import remember
from ..agents.person import Person, clamp

if TYPE_CHECKING:
    from .engine import World


@dataclass
class Project:
    key: str
    name: str
    description: str
    skill: str              # habilidade necessária
    min_skill: float        # alguém na cidade precisa ter pelo menos isso
    labor: float            # dias-pessoa de trabalho (ajustados pela habilidade de quem trabalha)
    need: Callable[["World"], float]      # 0..1: quanto a cidade precisa disso agora
    effect: Callable[["World"], str]      # aplica e devolve o texto do evento
    requires: Callable[["World"], bool] = lambda w: True


def _no_power(w) -> bool:
    return not w.city.rules.electricity


def _fx_wells(w):
    hhs = [h for h in w.city.households.values() if not h.has_well]
    for h in w.rng.sample(hhs, int(len(hhs) * 0.6)):
        h.has_well = True
    w.adapt["water"] = w.adapt.get("water", 0) + 0.1
    return "Os poços comunitários ficaram prontos: a maioria das casas agora tem água perto."


def _fx_stoves(w):
    w.adapt["stove"] = 0.6
    return "Os moradores aprenderam a fazer fogões eficientes de barro: gastam 40% menos lenha e fazem menos fumaça."


def _fx_garden(w):
    w.adapt["farm"] = w.adapt.get("farm", 1.0) * 1.12
    for h in w.city.households.values():
        if w.rng.random() < 0.3:
            h.has_garden = True
    return "As hortas comunitárias se espalharam pelos terrenos vazios e quintais da cidade."


def _fx_wheel(w):
    w.adapt["farm"] = w.adapt.get("farm", 1.0) * 1.15
    return "A roda d'água e o moinho começaram a funcionar: moer grãos e irrigar ficou muito mais fácil."


def _fx_woodlot(w):
    w.adapt["woodlot_day"] = w.day
    return "Plantaram um bosque de eucalipto e sabiá para lenha. Em uns dois anos vai dar para cortar."


def _fx_solar(w):
    w.adapt["cold_chain"] = True
    w.adapt["health"] = w.adapt.get("health", 0) + 0.15
    return ("Com placas solares e baterias tiradas de carros, o posto de saúde voltou a ter luz e geladeira: "
            "dá para guardar insulina e vacinas.")


def _fx_health_post(w):
    w.adapt["health"] = w.adapt.get("health", 0) + 0.15
    w.adapt["herbal"] = True
    return "Abriu o posto de saúde comunitário, com remédios caseiros e de plantas cultivados na própria cidade."


def _fx_sanitation(w):
    w.adapt["water"] = w.adapt.get("water", 0) + 0.25
    return "Fossas, filtros de areia e o costume de ferver a água reduziram muito as diarreias."


def _fx_school(w):
    w.adapt["school"] = True
    for p in w.active_people():
        if 6 <= p.age < 18:
            p.mind.hope = clamp(p.mind.hope + 0.15)
            p.needs.purpose = clamp(p.needs.purpose - 0.2)
    return "A escola comunitária reabriu, com professores voluntários e aulas à luz do dia."


def _fx_trade(w):
    w.adapt["trade"] = w.adapt.get("trade", 0) + 0.12
    return "Abriram uma rota de comércio com as cidades vizinhas, de bicicleta e carroça: chegam sal, remédio e ferramentas."


def _food_need(w):
    act = w.active_people()
    return clamp(sum(p.body.hunger for p in act) / max(1, len(act)) * 3 + (0.4 if w.city.rules.imports < 0.3 else 0))


def _skill_holder(w, skill, minimum) -> Person | None:
    best = max((p for p in w.active_people() if 16 <= p.age <= 72), key=lambda p: p.skills.get(skill, 0), default=None)
    return best if best and best.skills.get(skill, 0) >= minimum else None


PROJECTS: dict[str, Project] = {p.key: p for p in [
    Project("pocos", "poços comunitários", "cavar poços para não depender de buscar água longe", "construção", 0.5, 350,
            lambda w: 0.0 if w.city.rules.running_water else 0.9, _fx_wells),
    Project("fogoes", "fogões eficientes", "fogões de barro que gastam menos lenha", "construção", 0.35, 175,
            lambda w: (1 - w.city.wood / max(1, w.city.wood_capacity)) * 0.8 + 0.2 if _no_power(w) else 0, _fx_stoves,
            lambda w: any(h.cooking == "lenha" for h in w.city.households.values())),
    Project("hortas", "hortas comunitárias", "transformar terrenos vazios em hortas coletivas", "agricultura", 0.5, 400,
            _food_need, _fx_garden),
    Project("roda", "roda d'água e moinho", "força da água para moer e irrigar", "mecânica", 0.6, 800,
            lambda w: _food_need(w) * 0.7 + 0.2 if _no_power(w) else 0, _fx_wheel,
            lambda w: w.adapt["features"]["rio"]),
    Project("bosque", "bosque de lenha", "plantar árvores de crescimento rápido para lenha", "agricultura", 0.4, 450,
            lambda w: (1 - w.city.wood / max(1, w.city.wood_capacity)) if _no_power(w) else 0, _fx_woodlot),
    Project("solar", "energia solar no posto de saúde", "placas solares e baterias para a geladeira de remédios",
            "engenharia", 0.6, 650, lambda w: 0.8 if _no_power(w) else 0, _fx_solar,
            lambda w: w.adapt["features"]["pecas_solares"]),   # nem toda cidade tem painel e bateria para aproveitar
    Project("posto", "posto de saúde comunitário", "atendimento organizado e remédios de plantas", "medicina", 0.55, 375,
            lambda w: 0.9 - w.city.rules.hospital_efficiency, _fx_health_post),
    Project("saneamento", "saneamento e filtros", "fossas, filtros de areia e água fervida", "construção", 0.4, 500,
            lambda w: (1 - w.city.stock.water_quality) * 1.2 if not w.city.rules.running_water else 0, _fx_sanitation),
    Project("escola", "escola comunitária", "reabrir as aulas com professores voluntários", "ensino", 0.5, 150,
            lambda w: 0.6 if not w.city.rules.government else 0, _fx_school),
    Project("comercio", "rota de comércio", "trocas regulares com cidades vizinhas", "negociação", 0.55, 450,
            lambda w: 0.8 - w.city.rules.imports, _fx_trade),
]}


# ------------------------------------------------------------------ obras
def active_projects(w: "World") -> list[str]:
    return [k for k, st in w.projects.items() if st["done"] is None]


def start_projects(w: "World") -> None:
    """Uma vez por mês: se há gente organizada, a cidade escolhe a próxima obra de que mais precisa."""
    organized = w.council is not None or any(g.kind in ("cooperativa", "comunidade religiosa", "milícia de bairro")
                                            for g in w.groups.values())
    if not organized or w.crisis_level() < 0.15 and w.council is None:
        return
    max_active = 1 if (not w.council or w.council.get("kind") == "milícia") else 2
    if len(active_projects(w)) >= max_active or w.day - w.adapt.get("last_start", -999) < 60:
        return
    options = []
    for p in PROJECTS.values():
        if p.key in w.projects:
            continue
        holder = _skill_holder(w, p.skill, p.min_skill)
        if holder is None:
            continue
        need = p.need(w)
        if need > 0.25 and p.requires(w):
            options.append((need + w.rng.random() * 0.2, p, holder))
    if not options:
        return
    _, proj, holder = max(options, key=lambda x: x[0])
    w.adapt["last_start"] = w.day
    w.projects[proj.key] = {"progress": 0.0, "started": w.day, "done": None, "leader": holder.id, "workers": set(),
                            "checkpoint": 0.0}
    who = "o conselho" if w.council else "um grupo de moradores"
    w.log.add(w.day, "obra", f"{who.capitalize()} começou a obra: {proj.name} ({proj.description}), "
                             f"com {holder.short()} à frente.", 7, [holder.id])
    remember(holder, w.day, f"Estou liderando a obra: {proj.name}.", 7, ["obra", "comunidade"])
    holder.needs.purpose = clamp(holder.needs.purpose - 0.3)


def review_projects(w: "World") -> None:
    """Obra que ficou dois meses quase parada é abandonada (falta de gente, de material, de ânimo)."""
    for key in active_projects(w):
        st = w.projects[key]
        if w.day - st["started"] < 60:
            continue
        gained = st["progress"] - st["checkpoint"]
        st["checkpoint"] = st["progress"]
        if gained < PROJECTS[key].labor * 0.04 and w.rng.random() < 0.6:
            del w.projects[key]
            w.adapt["abandoned"] = w.adapt.get("abandoned", 0) + 1
            w.log.add(w.day, "obra abandonada", f"A obra '{PROJECTS[key].name}' foi abandonada: faltou gente para trabalhar.", 6)


def work_on_project(w: "World", p: Person) -> str:
    act = active_projects(w)
    if not act:
        return ""
    key = min(act, key=lambda k: w.projects[k]["progress"] / PROJECTS[k].labor)
    proj, st = PROJECTS[key], w.projects[key]
    gain = 0.6 + p.skills.get(proj.skill, 0.1) * 1.6
    if w.council:
        gain *= 1.2
    st["progress"] += gain
    st["workers"].add(p.id)
    p.skills[proj.skill] = min(1.0, p.skills.get(proj.skill, 0.1) + 0.004)   # aprende fazendo
    p.body.energy = clamp(p.body.energy - 0.2)
    p.needs.purpose = clamp(p.needs.purpose - 0.05)
    p.needs.belonging = clamp(p.needs.belonging - 0.03)
    if st["progress"] >= proj.labor:
        _finish(w, key)
    return f"trabalhou no mutirão: {proj.name}"


def _finish(w: "World", key: str) -> None:
    proj, st = PROJECTS[key], w.projects[key]
    st["done"] = w.day
    text = proj.effect(w)
    w.log.add(w.day, "obra concluída", text, 8, [st["leader"]] + list(st["workers"])[:8])
    for pid in st["workers"]:
        q = w.people.get(pid)
        if q and q.active:
            remember(q, w.day, f"Terminamos a obra: {proj.name}. Valeu cada dia de trabalho.", 7, ["obra", "orgulho"])
            q.needs.esteem = clamp(q.needs.esteem - 0.15)
    for q in w.active_people():
        q.mind.hope = clamp(q.mind.hope + 0.04)


# ------------------------------------------------------------------ conselho
def monthly_council(w: "World") -> None:
    r = w.city.rules
    if r.government:
        return
    act = [p for p in w.active_people() if p.age >= 18]
    if not act:
        return
    gang = max((g for g in w.groups.values() if g.kind == "gangue"), key=lambda g: len(g.members), default=None)
    strong_gang = gang is not None and len(gang.members) >= max(4, len(act) * 0.08)
    # caminho sombrio: uma gangue forte toma o poder (antes do conselho ou dando um golpe nele)
    if strong_gang and (w.council is None or w.council.get("kind") != "milícia"):
        if w.rng.random() < (0.25 if w.council is None else 0.05):
            _militia_takeover(w, gang)
            return
    if w.council is not None and w.council.get("kind") == "milícia":
        _militia_resistance(w, act)
        return
    if w.council is None:
        crisis = w.crisis_level()
        months_without = (w.day - w.adapt.get("gov_lost_day", w.day)) / 30
        organized = sum(1 for p in act if p.group_id) / len(act)
        # coesão: confiança e moral ajudam; tensão social e gangues atrapalham
        morality = sum(p.mind.morality for p in act) / len(act)
        gangs = sum(len(g.members) for g in w.groups.values() if g.kind == "gangue")
        chance = (0.02 + organized * 0.35 + crisis * 0.08 + min(months_without, 12) * 0.004
                  + (morality - 0.55) * 0.3 - w.unrest * 0.2 - gangs * 0.02) * w.adapt["features"]["coesao"]
        if months_without >= 1 and w.rng.random() < chance:
            _elect(w, act, first=True)
    else:
        c = w.council
        leader = w.people.get(c["leader"])
        if c.get("kind") != "milícia" and (leader is None or not leader.active or w.day - c["elected"] >= 360):
            _elect(w, act, first=False)


def _elect(w: "World", adults: list[Person], first: bool) -> None:
    def votes(c: Person) -> float:
        respect = sum(max(0.0, v.rel(c.id).affinity) + v.rel(c.id).respect for v in adults if v is not c) / max(1, len(adults))
        incumbent = 0.2 if w.council and w.council["leader"] == c.id else 0.0
        return (c.personality.leadership * 0.6 + respect * 0.6 + c.mind.morality * 0.2 - c.reputation * 0.8
                + incumbent + w.rng.random() * 0.15)
    cands = sorted(adults, key=votes, reverse=True)[:3]
    leader = cands[0]
    members = [leader.id] + [c.id for c in cands[1:]]
    old = w.council["leader"] if w.council else None
    w.adapt["council"] = True
    w.adapt["guard"] = 0.3
    w.council = {"leader": leader.id, "members": members, "elected": w.day, "founded": w.council["founded"] if w.council else w.day}
    eleito = "eleita" if leader.sex == "F" else "eleito"
    if first:
        text = (f"Sem governo há meses, os moradores fizeram uma assembleia na praça e criaram o Conselho Comunitário. "
                f"{leader.short()} foi {eleito} para coordenar.")
    elif old == leader.id:
        text = f"{leader.short()} foi re{eleito} para coordenar o Conselho Comunitário."
    else:
        text = f"Nova eleição no Conselho Comunitário: {leader.short()} agora coordena a cidade."
    w.log.add(w.day, "conselho", text, 8 if first else 6, members)
    remember(leader, w.day, f"Fui {eleito} para coordenar o Conselho Comunitário. É muita responsabilidade.", 9,
             ["liderança", "comunidade"])
    leader.needs.esteem = clamp(leader.needs.esteem - 0.3)
    for p in adults:
        p.mind.hope = clamp(p.mind.hope + 0.05)
        p.mind.trust_institutions = clamp(p.mind.trust_institutions + 0.05)


def _militia_takeover(w: "World", gang) -> None:
    boss = w.people[gang.leader]
    w.council = {"kind": "milícia", "leader": boss.id, "members": list(gang.members), "elected": w.day,
                 "founded": w.day, "group": gang.id}
    w.adapt["council"] = False
    w.adapt["guard"] = 0.4
    w.adapt["militia"] = True
    w.log.add(w.day, "milícia",
              f"O grupo '{gang.name}', de {boss.short()}, tomou o controle da cidade: diz que garante a ordem, "
              f"mas cobra 'taxa' de todas as casas.", 9, [boss.id] + list(gang.members)[:6])
    for p in w.active_people():
        if p.id not in gang.members:
            p.mind.fear = clamp(p.mind.fear + 0.2)
            p.mind.hope = clamp(p.mind.hope - 0.05)
            remember(p, w.day, f"Agora quem manda é o pessoal do {boss.name}. Tem que pagar e ficar quieto.", 8,
                     ["milícia", "medo"], [boss.id])


def _militia_resistance(w: "World", adults: list[Person]) -> None:
    """Uma vez por mês, os moradores podem se levantar contra a milícia (mais fácil se ela encolheu)."""
    g = w.groups.get(w.council.get("group"))
    members = len(g.members) if g else 0
    morality = sum(p.mind.morality for p in adults) / max(1, len(adults))
    chance = 0.01 + max(0.0, morality - 0.5) * 0.1 + (0.1 if members < 3 else 0)
    if w.rng.random() < chance:
        w.log.add(w.day, "levante", "Os moradores se uniram e expulsaram a milícia. A cidade vai eleger um conselho.", 9)
        if g:
            for mid in list(g.members):
                q = w.people[mid]
                q.reputation = clamp(q.reputation + 0.3)
        w.council = None
        w.adapt.pop("militia", None)
        w.adapt["guard"] = 0.0
        _elect(w, adults, first=True)


def militia_extortion(w: "World") -> None:
    """A 'taxa' da milícia: tira um pouco de cada casa e leva para os membros."""
    if not (w.council and w.council.get("kind") == "milícia"):
        return
    g = w.groups.get(w.council.get("group"))
    if not g or not g.members:
        return
    homes = {w.people[m].household_id for m in g.members if w.people[m].active}
    if not homes:
        return
    take_f = take_m = 0.0
    for hh in w.city.households.values():
        if hh.id in homes:
            continue
        f, m = hh.food * 0.01, hh.money * 0.01
        hh.food -= f
        hh.money -= m
        take_f += f
        take_m += m
    for h in homes:
        w.city.households[h].food += take_f / len(homes)
        w.city.households[h].money += take_m / len(homes)


def guard_strength(w: "World") -> float:
    """Vigia noturna organizada pelo conselho (ou a 'ordem' da milícia): faz o papel de uma polícia fraca."""
    return w.adapt.get("guard", 0.0) if w.council else 0.0


def council_redistribution(w: "World") -> None:
    """O conselho recolhe parte da sobra de quem tem fartura e distribui para quem passa fome."""
    if not w.council:
        return
    c = w.city
    pool = 0.0
    for hh in c.households.values():
        n = sum(1 for i in hh.members if w.people[i].active)
        if n and hh.food / n > 10:
            give = (hh.food - 10 * n) * 0.03
            hh.food -= give
            pool += give
    hungry = [hh for hh in c.households.values()
              if any(w.people[i].active and w.people[i].body.hunger > 0.4 for i in hh.members)]
    if not hungry:
        c.stock.market_food += pool
        return
    share = pool / len(hungry)
    for hh in hungry:
        hh.food += share


# ------------------------------------------------------------------ chegadas
def monthly_arrivals(w: "World") -> None:
    """Famílias chegando: no começo, gente fugindo das cidades grandes; depois, quem volta quando a cidade melhora."""
    from ..agents.generator import SURNAMES, make_person
    from ..world.city import Household
    r = w.city.rules
    crisis = w.crisis_level()
    act = w.active_people()
    food_pc = (sum(h.food for h in w.city.households.values()) + w.city.stock.market_food) / max(1, len(act))
    if food_pc < 5:
        return                                      # ninguém vem para onde falta comida
    p = 0.0
    if not r.electricity and w.day < 360:
        p += 0.06                                   # refugiados da capital
    recovered = len([k for k, st in w.projects.items() if st["done"] is not None])
    if w.council and crisis < 0.4:
        p += 0.01 + recovered * 0.004               # notícia de que a cidade se organizou
    if r.electricity:
        p += 0.03                                   # fluxo normal (substitui quem se muda)
    if w.rng.random() >= p:
        return
    rng = w.rng
    hid = max(w.city.households) + 1
    hh = Household(id=hid, money=max(0, rng.gauss(80, 60)), food=rng.uniform(1, 6), water=rng.uniform(2, 6),
                   tools=rng.randint(0, 2), security=rng.uniform(0.2, 0.5))
    hh.gas, hh.firewood, hh.ties_outside = 0.0, 0.0, False
    w.city.households[hid] = hh
    surname = rng.choice(SURNAMES)
    size = rng.choice([1, 2, 2, 3, 3, 4])
    members = []
    for i in range(size):
        age = rng.uniform(20, 50) if i < 2 else rng.uniform(1, 16)
        sex = rng.choice("MF")
        q = make_person(rng, w.next_id, age, sex, surname, hid)
        w.next_id += 1
        q.born_day = None
        w.people[q.id] = q
        hh.members.append(q.id)
        members.append(q)
    for a in members:
        for b in members:
            if a is not b:
                kind = "cônjuge" if a.age >= 18 and b.age >= 18 else ("filho" if b.age < 18 and a.age >= 18 else
                                                                     "pai" if a.age < 18 and b.age >= 18 else "irmão")
                a.rel(b.id).kind = kind
                a.rel(b.id).affinity = 0.7
                a.rel(b.id).trust = 0.7
        remember(a, w.day, "Chegamos a esta cidade procurando um lugar para recomeçar.", 8, ["mudança", "esperança"])
    origin = "fugindo da capital, onde a situação está pior" if (not r.electricity and w.day < 360) else "atraída pela notícia de que a cidade se reorganizou"
    who = (f"{members[0].short()} chegou sozinho" if members[0].sex == "M" else f"{members[0].short()} chegou sozinha")         if size == 1 else f"A família {surname} ({size} pessoas) chegou"
    w.log.add(w.day, "chegada", f"{who} à cidade, {origin.replace('atraída', 'atraído' if size == 1 and members[0].sex == 'M' else 'atraída')}.",
              6, [m.id for m in members])
    w.arrivals_total = getattr(w, "arrivals_total", 0) + size


def monthly(w: "World") -> None:
    review_projects(w)
    if not w.city.rules.government and "gov_lost_day" not in w.adapt:
        w.adapt["gov_lost_day"] = w.day
    monthly_council(w)
    start_projects(w)
    monthly_arrivals(w)


def daily(w: "World") -> None:
    if w.council and w.council.get("kind") == "milícia":
        militia_extortion(w)
    else:
        council_redistribution(w)
