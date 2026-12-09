"""Loop principal da simulação (1 tick = 1 dia)."""
from __future__ import annotations

import random
import time
from typing import Callable

from ..agents import behavior
from ..agents.body import daily_body
from ..agents.generator import PROFESSIONS, generate_population, make_person
from ..agents.memory import remember
from ..agents.mind import daily_mind, daily_needs
from ..agents.person import Person, Relationship, clamp
from ..config import DAYS_PER_MONTH, SimConfig
from ..world.city import City
from . import adaptation, health, society
from .actions import apply_action
from .events import EventLog


class World:
    def __init__(self, cfg: SimConfig, scenario, brain=None, store=None,
                 progress: Callable[[str], None] | None = None, daily=None) -> None:
        self.cfg = cfg
        self.rng = random.Random(cfg.seed)
        self.city = City(cfg.city_name)
        self.people: dict[int, Person] = generate_population(self.city, cfg.population, self.rng)
        self.next_id = max(self.people) + 1
        self.log = EventLog()
        self.groups: dict[int, society.Group] = {}
        self.scenario = scenario
        self.brain = brain
        self.daily = daily          # decisor da rotina (ex.: JevClient); None = regras
        self.observers: list = []   # funções chamadas no fim de cada dia (ex.: coleta do modo lote)
        self.llm_today = self.daily_today = 0
        self.store = store
        self.progress = progress or (lambda s: None)
        self.unrest = 0.0
        self._crisis_cache = (-1, 0.0)
        self.initial_population = len(self.people)
        self.adapt: dict = {}          # efeitos das obras comunitárias (ver sim/adaptation.py)
        self.projects: dict = {}
        self.council: dict | None = None
        self.city.adapt = self.adapt   # o corpo (body.py) só enxerga a cidade

        pop = len(self.people)
        s = self.city.stock
        s.market_food = pop * 3
        s.medicine = pop * 0.5
        self.city.wild_food_capacity = pop * 2.0
        self.city.wild_food = self.city.wild_food_capacity
        # lenha seca ao alcance a pé: dá para algumas semanas de cozinha da cidade inteira, depois só o que rebrota
        self.city.wood_capacity = pop * 300.0
        self.city.wood = self.city.wood_capacity
        # gás de cozinha: cada casa está em algum ponto do seu botijão (sorteio separado p/ não mudar a população)
        frng = random.Random(cfg.seed * 7919 + 1)
        for hh in self.city.households.values():
            hh.gas = frng.uniform(1, 13) + (13 if frng.random() < 0.3 else 0)   # 30% têm um botijão reserva
        s.gas_bottles = len(self.city.households) * 0.3
        for hh in self.city.households.values():
            hh.ties_outside = frng.random() < 0.45   # parentes/conhecidos em outra cidade que podem receber
        # características fixas desta cidade (sorteio separado): rio para roda d'água, peças para energia solar,
        # tradição de organização comunitária
        self.adapt["features"] = {"rio": frng.random() < 0.65, "pecas_solares": frng.random() < 0.5,
                                  "coesao": frng.uniform(0.4, 1.4)}

        for p in self.rng.sample(sorted(self._adults(), key=lambda x: x.id), min(cfg.featured_characters, len(self._adults()))):
            p.featured = True
        self._reset_daily()
        scenario.on_start(self)

    # ------------------------------------------------------------------ util
    @property
    def day(self) -> int:
        return self.city.clock.day

    def active_people(self) -> list[Person]:
        return [p for p in self.people.values() if p.active]

    def _adults(self) -> list[Person]:
        return [p for p in self.people.values() if p.active and p.age >= 18]

    def _reset_daily(self) -> None:
        self.medical_staff_today = 0.0
        self.police_today = 0
        self.food_demand_today = 0.0
        self.looters_today: list[int] = []
        self.births_today = 0
        self.deaths_today = 0
        self.aid_baskets_today = 0
        self.contacts = health.Contacts()
        self.infections_today = 0

    def season_factor(self) -> float:
        return {"verão": 1.1, "outono": 1.0, "inverno": 0.55, "primavera": 1.2}[self.city.clock.season]

    def take_wild_food(self, want: float) -> float:
        ratio = self.city.wild_food / max(1.0, self.city.wild_food_capacity)
        got = min(self.city.wild_food, want * (0.3 + ratio * 0.9) * self.season_factor())
        self.city.wild_food -= got
        return got

    def medical_capacity(self) -> float:
        return self.medical_staff_today / max(1.0, len(self.active_people()) * 0.02)

    def crisis_level(self) -> float:
        if self._crisis_cache[0] == self.day:
            return self._crisis_cache[1]
        act = self.active_people()
        if not act:
            return 0.0
        hunger = sum(p.body.hunger for p in act) / len(act)
        wb = sum(p.wellbeing for p in act) / len(act)
        adults = [p for p in act if 18 <= p.age < 65]
        productive = ("plantar", "mutirao", "cacar_pescar", "trabalhar", "buscar_lenha", "cuidar_familia")
        # perdeu o emprego conta inteiro; perdeu mas vive de roça/mutirão conta metade
        unemployed = sum((0.5 if p.last_action in productive else 1.0) for p in adults
                         if not behavior.workplace_open(p, self)) / max(1, len(adults)) if adults else 0
        safety = sum(p.needs.safety for p in act) / len(act)
        c = clamp(hunger * 0.35 + (1 - wb) * 0.25 + unemployed * 0.2 + safety * 0.2 + self.unrest * 0.2)
        self._crisis_cache = (self.day, c)
        return c

    def neighbors(self, p: Person) -> list[int]:
        out = []
        for h in range(p.household_id - 3, p.household_id + 4):
            hh = self.city.households.get(h)
            if hh and h != p.household_id:
                out.extend(i for i in hh.members if self.people[i].active)
        return out

    def neighbors_in_need(self, p: Person) -> float:
        known = [self.people[i] for i, r in p.relations.items() if r.affinity > 0.2]
        if not known:
            return 0.0
        return sum(1 for o in known[:15] if o.active and o.body.hunger > 0.5) / min(15, len(known))

    def family_sick_or_kids(self, p: Person) -> float:
        hh = self.city.households[p.household_id]
        mem = [self.people[i] for i in hh.members if i != p.id and self.people[i].active]
        if not mem:
            return 0.0
        return min(1.0, sum(1 for m in mem if m.body.illness or m.age < 6) * 0.4)

    def pick_contact(self, p: Person, target_id: int | None, need_food: bool = False) -> Person | None:
        if target_id is not None and target_id in self.people and self.people[target_id].active:
            return self.people[target_id]
        cands = [(i, r) for i, r in p.relations.items() if self.people[i].active and r.affinity > -0.2]
        if need_food:
            cands = [(i, r) for i, r in cands if self.city.households[self.people[i].household_id].food > 4]
        if not cands:
            nb = self.neighbors(p)
            return self.people[self.rng.choice(nb)] if nb else None
        weights = [0.2 + max(0, r.affinity) for _, r in cands]
        return self.people[self.rng.choices([i for i, _ in cands], weights)[0]]

    def pick_needy(self, p: Person, target_id: int | None) -> Person | None:
        if target_id is not None and target_id in self.people and self.people[target_id].active:
            return self.people[target_id]
        cands = [self.people[i] for i, r in p.relations.items() if r.affinity > 0 and self.people[i].active
                 and self.people[i].household_id != p.household_id]
        cands = [o for o in cands if o.body.hunger > 0.35 or o.body.illness]
        if not cands:
            return None
        return max(cands, key=lambda o: o.body.hunger + p.rel(o.id).affinity)

    def pick_victim(self, p: Person, target_id: int | None, violent: bool = False) -> Person | None:
        if target_id is not None and target_id in self.people:
            t = self.people[target_id]
            if t.active and t.household_id != p.household_id:
                return t
        fam = set(p.family_ids())
        pool = self.neighbors(p) + self.rng.sample(list(self.people), min(25, len(self.people)))
        best, best_s = None, -9.0
        for i in pool:
            o = self.people[i]
            if not o.active or o.id == p.id or o.id in fam or o.household_id == p.household_id or o.is_child:
                continue
            hh = self.city.households[o.household_id]
            rel = p.relations.get(o.id)
            s = hh.food * 0.1 + hh.money * 0.004 - (rel.affinity if rel else 0) * 1.5 - hh.security * 0.5
            if violent:
                s += (1 - o.body.health) + (0.5 if o.is_elder else 0) - o.skills.get("combate", 0)
            s += self.rng.random() * 0.5
            if s > best_s:
                best, best_s = o, s
        return best

    def guard_bonus(self, victim: Person) -> float:
        g = self.groups.get(victim.group_id) if victim.group_id else None
        bonus = 0.3 if g and g.kind == "milícia de bairro" else 0.0
        if g and g.kind == "gangue":
            bonus += 0.15  # mexer com membro de gangue é perigoso
        return bonus

    def effective_police(self) -> float:
        """Polícia de verdade enquanto há governo; depois, só a vigia do conselho comunitário (se houver)."""
        r = self.city.rules
        return r.police_strength if r.government else adaptation.guard_strength(self)

    def police_catches(self, p: Person, violent: bool = False) -> bool:
        r = self.city.rules
        if not r.government:
            g = adaptation.guard_strength(self)
            return g > 0 and self.rng.random() < g * 0.35 * (1.3 if violent else 1)
        coverage = min(1.0, self.police_today / max(1.0, len(self.active_people()) * 0.01))
        return self.rng.random() < r.police_strength * (0.15 + coverage * 0.35) * (1.3 if violent else 1)

    # ------------------------------------------------------------ vida/morte
    def kill(self, p: Person, cause: str, killer: Person | None = None) -> None:
        if not p.alive:
            return
        p.alive = False
        p.death_day = self.day
        p.death_cause = cause
        self.deaths_today += 1
        if p.group_id and p.group_id in self.groups:
            self.groups[p.group_id].members.discard(p.id)
        self.log.add(self.day, "morte", f"{p.short()} morreu ({cause}).",
                     8 if cause in ("assassinato", "fome", "desidratação") else 6, [p.id] + ([killer.id] if killer else []),
                     cause=cause)
        for oid, r in p.relations.items():
            o = self.people.get(oid)
            if not o or not o.active:
                continue
            close = r.kind in ("cônjuge", "filho", "filha", "pai", "mãe", "irmão", "irmã")
            if close or r.affinity > 0.6:
                imp = 9 if close else 6
                remember(o, self.day, f"{p.name} ({r.kind}) morreu de {cause}.", imp, ["morte", "luto"], [p.id])
                o.mind.mood = clamp(o.mind.mood - (0.35 if close else 0.12))
                o.mind.stress = clamp(o.mind.stress + (0.25 if close else 0.08))
                if killer and close:
                    o.rel(killer.id).affinity = -1.0
                    o.rel(killer.id).kind = "inimigo"
                    remember(o, self.day, f"{killer.name} matou {p.name}. Nunca vou perdoar.", 10, ["vingança", "ódio"],
                             [killer.id])

    def migrate(self, p: Person) -> None:
        hh = self.city.households[p.household_id]
        group = [p]
        if p.age >= 18:
            group += [self.people[i] for i in hh.members if i != p.id and self.people[i].active
                      and (self.people[i].age < 18 or p.rel(i).kind == "cônjuge")]
        for m in group:
            m.left_city = True
            m.death_day = self.day
        names = ", ".join(m.name for m in group[1:])
        self.log.add(self.day, "migração",
                     f"{p.short()} abandonou a cidade" + (f" levando {names}." if names else "."), 6, [m.id for m in group])
        for m in group:
            for oid, r in m.relations.items():
                o = self.people.get(oid)
                if o and o.active and r.affinity > 0.5:
                    remember(o, self.day, f"{m.name} foi embora da cidade.", 5, ["despedida"], [m.id])

    def maybe_romance(self, a: Person, b: Person) -> None:
        if a.age < 18 or b.age < 18 or abs(a.age - b.age) > 15 or a.sex == b.sex:
            return
        if self._spouse(a) or self._spouse(b) or b.id in a.family_ids():
            return
        ra, rb = a.rel(b.id), b.rel(a.id)
        if ra.affinity > 0.75 and rb.affinity > 0.7 and self.rng.random() < 0.04:
            ra.kind = rb.kind = "cônjuge"
            ra.trust = rb.trust = 0.8
            ha, hb = self.city.households[a.household_id], self.city.households[b.household_id]
            dst, src = (ha, hb) if ha.money >= hb.money else (hb, ha)
            mover = b if dst is ha else a
            src.members.remove(mover.id)
            dst.members.append(mover.id)
            mover.household_id = dst.id
            move = min(src.food * 0.5, 10.0)
            src.food -= move
            dst.food += move
            for x, y in ((a, b), (b, a)):
                remember(x, self.day, f"Casei com {y.name}!", 9, ["amor", "casamento"], [y.id])
                x.mind.mood = clamp(x.mind.mood + 0.2)
            self.log.add(self.day, "casamento", f"{a.short()} e {b.short()} se casaram.", 6, [a.id, b.id])

    def _spouse(self, p: Person) -> Person | None:
        for i, r in p.relations.items():
            if r.kind == "cônjuge" and self.people[i].active:
                return self.people[i]
        return None

    def _births(self) -> None:
        r = self.city.rules
        for p in self.active_people():
            if p.sex != "F" or not (18 <= p.age <= 44):
                continue
            if p.body.pregnant_days == 0:
                sp = self._spouse(p)
                if sp and sp.household_id == p.household_id:
                    prob = 0.11 / 360 * r.birth_rate * (0.4 + p.wellbeing) * (0.6 if p.body.hunger > 0.5 else 1)
                    if self.rng.random() < prob:
                        p.body.pregnant_days = 1
                        remember(p, self.day, "Descobri que estou grávida.", 8, ["gravidez", "família"])
            elif p.body.pregnant_days >= 270:
                p.body.pregnant_days = 0
                self._give_birth(p)

    def _give_birth(self, mom: Person) -> None:
        r = self.city.rules
        hh = self.city.households[mom.household_id]
        sp = self._spouse(mom)
        sex = self.rng.choice("MF")
        baby = make_person(self.rng, self.next_id, 0.0, sex, mom.name.split()[-1], hh.id)
        baby.born_day = self.day
        self.next_id += 1
        self.people[baby.id] = baby
        hh.members.append(baby.id)
        for parent in filter(None, (mom, sp)):
            parent.relations[baby.id] = Relationship("filho" if sex == "M" else "filha", 0.9, 0.9, 0.5)
            baby.relations[parent.id] = Relationship("pai" if parent.sex == "M" else "mãe", 0.9, 0.9, 0.5)
            remember(parent, self.day, f"Nasceu meu filho(a) {baby.name.split()[0]}!", 9, ["nascimento", "família"], [baby.id])
            parent.mind.hope = clamp(parent.mind.hope + 0.15)
        self.births_today += 1
        self.log.add(self.day, "nascimento", f"Nasceu {baby.name}, filho(a) de {mom.name}.", 5, [baby.id, mom.id])
        risk = 0.002 + (0.02 if r.hospital_efficiency < 0.5 else 0) + mom.body.hunger * 0.03
        if self.rng.random() < risk:
            self.kill(mom, "complicações no parto")

    def _coming_of_age(self, p: Person) -> None:
        before = int(p.age - 1 / 360)
        if int(p.age) == before:
            return
        if int(p.age) == 14 and p.profession == "criança":
            p.profession = "estudante"
        elif int(p.age) == 18 and p.profession in ("estudante", "criança"):
            names = [n for n in PROFESSIONS if n != "desempregado"]
            prof = self.rng.choices(names, [PROFESSIONS[n][0] for n in names])[0]
            p.profession = prof
            p.employed = True
            for k, v in PROFESSIONS[prof][1].items():
                p.skills[k] = max(p.skills.get(k, 0), v * 0.7)
            remember(p, self.day, f"Fiz 18 anos e comecei a trabalhar como {prof}.", 6, ["trabalho"])
        elif int(p.age) == 65 and p.profession not in ("aposentado",):
            p.profession = "aposentado"
            p.employed = False

    # ------------------------------------------------------------- economia
    def _economy(self) -> None:
        c, r, s = self.city, self.city.rules, self.city.stock
        pop = len(self.active_people())
        s.market_food += pop * 0.7 * r.imports * (1 if r.market_open else 0)
        s.medicine = min(pop * 1.0, s.medicine + pop * 0.01 * r.imports)
        s.market_food *= 1 - r.food_spoilage
        for hh in c.households.values():
            # em casa a comida dura mais (despensa, conserva); gerador ajuda a manter a geladeira
            hh.food *= 1 - r.food_spoilage * 0.6 * (0.4 if hh.has_generator and not r.electricity else 1)
            if r.running_water:
                hh.water = max(hh.water, len(hh.members) * 2.0)
        # quem tem muita comida sobrando vende parte (feira, vizinhos): ninguém guarda 2 meses de comida parada
        for hh in c.households.values():
            n = sum(1 for i in hh.members if self.people[i].active)
            if n and hh.food / n > 15:
                sold = (hh.food - 15 * n) * 0.05
                hh.food -= sold
                s.market_food += sold
                hh.money += sold * s.market_price * 0.8
        supply_days = s.market_food / max(1.0, pop * 0.6)
        target = 3.0 * r.price_level * clamp(1.6 / (0.4 + supply_days / 2.5), 0.5, 10)
        s.market_price += (target - s.market_price) * 0.2
        wq_target = 1.0 if r.running_water else min(0.95, 0.55 - r.water_scarcity * 0.3 + self.adapt.get("water", 0))
        s.water_quality += (wq_target - s.water_quality) * 0.05
        # natureza se recompõe devagar
        c.wild_food += c.wild_food_capacity * 0.015 * (1 - c.wild_food / max(1.0, c.wild_food_capacity))
        wr = c.wood / max(1.0, c.wood_capacity)
        c.wood += c.wood_capacity * 0.008 * wr * (1 - wr) + c.wood_capacity * 0.0003   # rebrota (logística)
        if "woodlot_day" in self.adapt and self.day > self.adapt["woodlot_day"] + 720:   # bosque plantado já dá corte
            c.wood += c.wood_capacity * 0.006 * (1 - wr)
        # obras: rota de comércio traz comida e remédio; remédios de plantas no posto comunitário
        if self.adapt.get("trade"):
            s.market_food += pop * 0.7 * self.adapt["trade"]
            s.medicine += pop * 0.003
            s.gas_bottles += len(c.households) / 38 * self.adapt["trade"]
        if self.adapt.get("herbal"):
            s.medicine += pop * 0.002
        # gás de cozinha chega com as importações; falta = preço dispara
        n_hh = sum(1 for h in c.households.values() if any(self.people[i].active for i in h.members))
        s.gas_bottles += n_hh / 38 * r.imports * (1 if r.market_open else 0)
        s.gas_bottles = min(s.gas_bottles, n_hh * 0.6)
        scarcity = max(0.0, 1 - s.gas_bottles / max(1.0, n_hh * 0.15))
        s.gas_price += (11 * r.price_level * (1 + scarcity * 2.5) - s.gas_price) * 0.15
        # aposentadoria e auxílio
        if r.government:
            for p in self.active_people():
                if p.profession == "aposentado":
                    c.households[p.household_id].money += 4
                elif p.age >= 18 and not behavior.workplace_open(p, self) and p.profession != "aposentado":
                    c.households[p.household_id].money += 1.5
            self._social_safety_net()

    def _social_safety_net(self) -> None:
        """Enquanto há governo: auxílio às famílias pobres com filhos (tipo Bolsa Família) e cesta básica de
        emergência para quem está com fome e sem dinheiro (CRAS, igrejas, ONGs). Some quando o governo cai."""
        c, s = self.city, self.city.stock
        for hh in c.households.values():
            mem = [self.people[i] for i in hh.members if self.people[i].active]
            if not mem:
                continue
            n = len(mem)
            kids = sum(1 for m in mem if m.age < 18)
            if kids and hh.money < 12 * n:
                hh.money += 1.6 + 0.4 * sum(1 for m in mem if m.age < 7)
            starving = any(m.body.hunger > 0.5 for m in mem)
            if starving and hh.food < 1 and hh.money < s.market_price * n and s.market_food > n * 3:
                basket = min(n * 2.0, s.market_food * 0.05)
                s.market_food -= basket
                hh.food += basket
                self.aid_baskets_today += 1
                self.aid_baskets_total = getattr(self, "aid_baskets_total", 0) + 1

    def _kin_support(self) -> None:
        """Parentes em outras casas dividem comida com quem ficou sem nada (a principal rede de apoio real)."""
        c = self.city
        for hh in c.households.values():
            mem = [self.people[i] for i in hh.members if self.people[i].active]
            if not mem or hh.food / len(mem) >= 0.5:
                continue
            donors = {}
            for m in mem:
                for fid in m.family_ids():
                    f = self.people.get(fid)
                    if f and f.active and f.household_id != hh.id:
                        donors[f.household_id] = f
            for dh_id, f in donors.items():
                dh = c.households[dh_id]
                dn = max(1, sum(1 for i in dh.members if self.people[i].active))
                if dh.food / dn > 3:
                    gift = min(dh.food * 0.15, len(mem) * 2.0)
                    dh.food -= gift
                    hh.food += gift
                    self.kin_gifts_total = getattr(self, "kin_gifts_total", 0) + 1
                    if self.rng.random() < 0.1:
                        remember(mem[0], self.day, f"{f.name} dividiu comida com a gente.", 5, ["família", "ajuda"], [f.id])
                    break
            else:
                # sem parente com sobra: um vizinho com fartura às vezes divide
                for m in mem:
                    for nid in self.neighbors(m)[:8]:
                        o = self.people[nid]
                        dh = c.households[o.household_id]
                        dn = max(1, sum(1 for i in dh.members if self.people[i].active))
                        if dh is not hh and dh.food / dn > 8 and self.rng.random() < 0.15 + o.personality.empathy * 0.35:
                            gift = min(dh.food * 0.1, len(mem) * 1.5)
                            dh.food -= gift
                            hh.food += gift
                            self.neighbor_gifts_total = getattr(self, "neighbor_gifts_total", 0) + 1
                            break
                    else:
                        continue
                    break
        # comida sobrando na feira (vai estragar) vira doação: sopão da igreja, feirantes, mutirão
        s = c.stock
        pop = len(self.active_people())
        if s.market_food > pop * 4:
            for hh in c.households.values():
                mem = [self.people[i] for i in hh.members if self.people[i].active]
                if mem and hh.food / len(mem) < 0.5 and any(m.body.hunger > 0.4 for m in mem):
                    give = len(mem) * 1.0
                    s.market_food -= give
                    hh.food += give
                    self.soup_total = getattr(self, "soup_total", 0) + 1

    def _background_violence(self) -> None:
        """Violência interpessoal de fundo (brigas, vinganças, conflitos), que existe em qualquer cidade
        brasileira: ~22 homicídios por 100 mil por ano. Sobe com tensão social, armas e falta de polícia."""
        r = self.city.rules
        base = 22e-5 / 360
        police = self.effective_police()
        for p in self.active_people():
            if p.age < 15 or p.age > 70:
                continue
            m = 3.0 if (p.sex == "M" and p.age < 35) else (1.0 if p.sex == "M" else 0.25)
            m *= (1 + (1 - p.mind.morality) * 2) * (0.5 + p.personality.impulsivity)
            m *= (1.6 if self.city.households[p.household_id].weapons else 1) * (1 + self.unrest * 3) * (1.6 - police * 0.6)
            m *= 1 + p.reputation
            if self.rng.random() >= base * m / 1.3:
                continue
            enemies = [self.people[i] for i, rr in p.relations.items() if rr.affinity < -0.3
                       and self.people.get(i) and self.people[i].active and self.people[i].household_id != p.household_id]
            pool = enemies or [self.people[i] for i in self.neighbors(p) if self.people[i].active and self.people[i].age >= 15]
            if not pool:
                continue
            victim = self.rng.choice(pool)
            p.crimes += 1
            p.reputation = clamp(p.reputation + 0.5)
            self.log.add(self.day, "briga", f"Uma briga entre {p.short()} e {victim.short()} terminou em morte.", 8,
                         [p.id, victim.id])
            remember(p, self.day, f"Matei {victim.name} numa briga.", 10, ["crime", "culpa", "violência"], [victim.id])
            self.kill(victim, "assassinato", killer=p)
            if self.police_catches(p, violent=True):
                p.left_city = True   # preso e levado para fora da cidade
                p.death_day = self.day
                self.log.add(self.day, "prisão", f"{p.short()} foi preso pelo homicídio.", 7, [p.id])

    def _monthly_migration(self) -> None:
        """Uma vez por mês, cada família avalia ir embora. Sem crise, poucos saem (estudo, trabalho);
        numa crise sem fim à vista, sai quem tem para onde ir e dinheiro para a viagem."""
        crisis = self.crisis_level()
        for hh in list(self.city.households.values()):
            adults = [self.people[i] for i in hh.members if self.people[i].active and self.people[i].age >= 18]
            if not adults:
                continue
            head = max(adults, key=lambda a: (a.personality.openness + a.personality.courage, -a.age))
            ties = getattr(hh, "ties_outside", False)
            p = 0.0007 + 0.0007 * (head.age < 30)                       # mudança "normal"
            p += 0.022 * crisis ** 1.5 * (1.0 if ties else 0.25)         # fuga da crise
            p *= (1.3 if hh.money > 150 else 0.7 if hh.money < 30 else 1.0)
            p *= 0.5 if head.group_id else 1.0
            p *= 0.6 if all(a.age >= 65 for a in adults) else 1.0
            p *= 0.6 + head.personality.openness * 0.8
            if self.rng.random() < p:
                self.migrate(head)
                for a in adults:   # outros adultos da casa costumam ir junto
                    if a.active and self.rng.random() < 0.7:
                        self.migrate(a)

    def _care_for_orphans(self) -> None:
        """Crianças que ficaram sem nenhum adulto em casa vão morar com um parente ou alguém próximo."""
        c = self.city
        for hh in list(c.households.values()):
            mem = [self.people[i] for i in hh.members if self.people[i].active]
            if not mem or any(m.age >= 18 for m in mem):
                continue
            kids = sorted(mem, key=lambda m: -m.age)
            # parentes: os das crianças e os dos pais que morreram ou partiram
            cand: dict[int, float] = {}
            for k in kids:
                for pid, r in k.relations.items():
                    o = self.people.get(pid)
                    if not o:
                        continue
                    if o.active and o.age >= 18:
                        cand[pid] = max(cand.get(pid, 0), 2.0 if pid in k.family_ids() else r.affinity)
                    if r.kind in ("pai", "mãe"):
                        for gid in o.family_ids():
                            g = self.people.get(gid)
                            if g and g.active and g.age >= 18:
                                cand[gid] = max(cand.get(gid, 0), 1.8)
            homes = {}
            for pid, score in cand.items():
                h = self.people[pid].household_id
                if h != hh.id:
                    homes[h] = max(homes.get(h, 0), score)
            if not homes:  # ninguém conhecido: a família com mais folga acolhe
                others = [h for h in c.households.values() if h.id != hh.id
                          and any(self.people[i].active and self.people[i].age >= 18 for i in h.members)]
                if not others:
                    continue
                dst = max(others, key=lambda h: (h.food + h.money / 3) / max(1, len(h.members)))
            else:
                dst = c.households[max(homes, key=lambda h: (homes[h], c.households[h].money))]
            for k in kids:
                hh.members.remove(k.id)
                dst.members.append(k.id)
                k.household_id = dst.id
            dst.food += hh.food; dst.money += hh.money; dst.water += hh.water
            hh.food = hh.money = hh.water = 0
            adults = [self.people[i] for i in dst.members if self.people[i].active and self.people[i].age >= 18]
            guardian = max(adults, key=lambda a: a.personality.empathy)
            names = ", ".join(k.name for k in kids)
            self.log.add(self.day, "acolhimento", f"{guardian.short()} acolheu em casa {names}, que estavam sem adulto.",
                         6, [guardian.id] + [k.id for k in kids])
            for k in kids:
                k.rel(guardian.id).affinity = max(k.rel(guardian.id).affinity, 0.6)
                guardian.rel(k.id).affinity = max(guardian.rel(k.id).affinity, 0.6)
                remember(k, self.day, f"Fui morar com {guardian.name}.", 8, ["família", "luto"], [guardian.id])
            remember(guardian, self.day, f"Acolhi {names} em casa.", 7, ["família", "ajuda"], [k.id for k in kids])

    def _cook(self, hh, n: int) -> None:
        """Escolhe o combustível do dia: gás se houver, senão lenha, senão come cru."""
        gas_need = 0.12 + 0.05 * n          # kg/dia: família de 4 gasta um botijão em ~40 dias
        wood_need = (0.8 + 0.7 * n) * self.adapt.get("stove", 1.0)   # kg/dia; fogão eficiente gasta menos
        if hh.food <= 0:
            hh.cooking = "nada"   # não tinha o que cozinhar
        elif hh.gas >= gas_need:
            hh.gas -= gas_need
            hh.cooking = "gás"
        elif hh.firewood >= wood_need:
            hh.firewood -= wood_need
            hh.cooking = "lenha"
        else:
            hh.gas = hh.firewood = 0.0
            hh.cooking = "cru"

    def _consume(self) -> None:
        r = self.city.rules
        for hh in self.city.households.values():
            mem = [self.people[i] for i in hh.members if self.people[i].active]
            if not mem:
                continue
            n = len(mem)
            self._cook(hh, n)
            share_food = min(1.0, hh.food / n)
            hh.food -= share_food * n
            if hh.cooking == "cru":
                share_food *= 0.7   # arroz, feijão e farinha crus quase não alimentam
            if r.running_water:
                share_water = 1.0
            else:
                share_water = min(1.0, hh.water / n)
                hh.water -= share_water * n
            # pais empáticos dão sua parte aos filhos quando falta
            kids = [m for m in mem if m.age < 14]
            for m in mem:
                f = share_food
                if share_food < 1 and kids:
                    if m in kids:
                        f = min(1.0, share_food * 1.4)
                    elif m.personality.empathy > 0.5:
                        f = share_food * 0.75
                m.body.hunger = clamp(m.body.hunger + 0.18 - 0.45 * f)
                m.body.thirst = clamp(m.body.thirst + 0.45 - 0.7 * share_water)

    def _looting(self) -> None:
        if len(self.looters_today) >= 3:
            n = len(self.looters_today)
            self.log.add(self.day, "saque", f"{n} pessoas saquearam o Mercado Central.", 8, self.looters_today[:10])
            self.unrest = clamp(self.unrest + 0.1)
            if n >= 6:
                self.city.rules.market_open = False if self.city.rules.imports < 0.5 else self.city.rules.market_open

    # ----------------------------------------------------------------- dia
    def step(self) -> None:
        self._reset_daily()
        self.scenario.on_day(self)
        self._economy()

        health.record_school(self)
        act = self.active_people()
        scores = {p.id: behavior.score_actions(p, self) for p in act}

        llm_decisions = {}
        if self.brain is not None:
            llm_decisions = self.brain.decide(self, act, scores)
        # rotina diária: o Jev decide por quem o Claude não decidiu (se ativado); senão, regras
        daily_decisions = {}
        if self.daily is not None:
            daily_decisions = self.daily.decide(self, [p for p in act if p.id not in llm_decisions], scores)
        self.llm_today, self.daily_today = len(llm_decisions), len(daily_decisions)

        order = act[:]
        self.rng.shuffle(order)
        for p in order:
            if not p.active:
                continue
            d = llm_decisions.get(p.id) or daily_decisions.get(p.id)
            if d is not None:
                apply_action(self, p, d.action, d.target_id)
            else:
                apply_action(self, p, behavior.choose_action(scores[p.id], p, self.rng))

        self._consume()
        self._looting()
        health.spread(self)

        hungry = 0
        for p in self.active_people():
            daily_needs(p, self.city)
            daily_mind(p)
            cause = daily_body(p, self.city, self.rng)
            if cause:
                self.kill(p, cause)
                continue
            self._coming_of_age(p)
            p.days_since_crime += 1
            if p.asked_help and self.day % 10 == 0:
                p.asked_help -= 1
            if p.body.hunger > 0.6:
                hungry += 1
                if p.days_hungry in (7, 30, 60):
                    remember(p, self.day, f"Já são {p.days_hungry} dias passando fome.", 7, ["fome"])
        self._births()
        self._care_for_orphans()
        self._kin_support()
        adaptation.daily(self)
        self._background_violence()
        if self.city.clock.day_of_month == 10:
            adaptation.monthly(self)
        if self.city.clock.day_of_month == 1:
            self._monthly_migration()
        act = self.active_people()
        self.unrest = clamp(self.unrest * 0.95 + (hungry / max(1, len(act))) * 0.08 * (1.5 - self.effective_police()))

        society.daily_groups(self)
        if self.city.clock.day_of_month == 15:
            society.monthly_group_formation(self)

        if self.brain is not None:
            self.brain.end_of_day(self)

        if self.store:
            self.store.save_day(self)
        for obs in self.observers:
            obs(self)
        self.city.clock.tick()

    def run(self) -> None:
        total = self.cfg.days
        t0 = time.time()
        for _ in range(total):
            if not self.active_people():
                self.log.add(self.day, "fim", "Não restou ninguém na cidade.", 10)
                break
            self.step()
            if self.city.clock.is_month_start:
                self._month_end(self.day - DAYS_PER_MONTH, self.day)
                self.progress(f"{self.city.clock.label(self.day - 1)} | pop {len(self.active_people())} | "
                              f"crise {self.crisis_level():.2f} | {time.time() - t0:.0f}s"
                              + (("" if self.brain.llm.backend == "claude-code" and not self.cfg.dry_run else f" | IA US${self.brain.spent:.3f}")
                                 + f" | {self.brain.calls} chamadas" if self.brain else "")
                              + (f" | Jev US${self.daily.spent:.3f}" if self.daily else ""))
        if not self.city.clock.is_month_start:
            self._month_end(self.day - self.city.clock.day_of_month + 1, self.day)
        if self.store:
            self.store.finish(self)

    def _month_end(self, d0: int, d1: int) -> None:
        for p in self.people.values():
            p.llm_calls_this_month = 0
        if self.store:
            from ..output.report import monthly_report
            monthly_report(self, d0, d1)
