"""O "cérebro" híbrido: escolhe quem pensa com IA hoje, chama o modelo e aplica o resultado com validação."""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..agents.behavior import top_options
from ..agents.memory import remember
from ..agents.person import Person, clamp
from ..config import SimConfig
from . import prompts
from .llm import LLMClient
from .triggers import trigger

if TYPE_CHECKING:
    from ..sim.engine import World

SOCIAL_ACTIONS = {"socializar", "ajudar", "roubar", "assaltar", "trocar"}


@dataclass
class AppliedDecision:
    action: str
    target_id: int | None


class Brain:
    def __init__(self, cfg: SimConfig) -> None:
        self.cfg = cfg
        self.llm = LLMClient(cfg.budget_usd, dry_run=cfg.dry_run, workers=cfg.llm_workers, backend=cfg.llm_backend)
        self.decisions = 0
        self.diaries = 0
        self._month_thoughts: list[str] = []
        self._warned_budget = False

    @property
    def live(self) -> bool:
        return not self.cfg.dry_run and not self.llm.exhausted

    @property
    def spent(self) -> float:
        return self.llm.spent

    @property
    def calls(self) -> int:
        return self.llm.calls

    # ------------------------------------------------------------- decisões
    def _targets(self, world: "World", p: Person, options: list[str]) -> list[Person]:
        if not SOCIAL_ACTIONS & set(options):
            return []
        cands = []
        for i, r in sorted(p.relations.items(), key=lambda x: -abs(x[1].affinity))[:12]:
            o = world.people[i]
            if o.active and o.household_id != p.household_id:
                cands.append(o)
        if any(a in options for a in ("roubar", "assaltar")):
            v = world.pick_victim(p, None)
            if v and v not in cands:
                cands.append(v)
        return cands[:7]

    def decide(self, world: "World", act: list[Person], scores: dict) -> dict[int, AppliedDecision]:
        if self.llm.exhausted:
            if not self._warned_budget:
                print(f"  [IA] orçamento de US${self.cfg.budget_usd:.2f} atingido; seguindo só com regras.")
                self._warned_budget = True
            return {}
        cands = []
        for p in act:
            t = trigger(world, p, scores[p.id], self.cfg.agent_quota_per_month)
            if t:
                cands.append((t[0], p, t[1]))
        cands.sort(key=lambda x: -x[0])
        cands = cands[: self.cfg.max_llm_calls_per_day]
        jobs = []
        for _, p, reason in cands:
            options = top_options(scores[p.id])
            targets = self._targets(world, p, options)
            jobs.append((p, options, targets, prompts.decision_prompt(world, p, options, targets, reason)))
            p.llm_calls_this_month += 1

        system = prompts.agent_system(world)
        results = self.llm.map(
            lambda j: self.llm.parse(self.cfg.model_agent, system, j[3], prompts.Decision, est_out=260),
            jobs)
        out: dict[int, AppliedDecision] = {}
        for (p, options, targets, _), d in zip(jobs, results):
            if d is None:
                continue
            applied = self._apply(world, p, d, options, targets)
            if applied:
                out[p.id] = applied
        self.decisions += len(out)
        return out

    def _apply(self, world: "World", p: Person, d: prompts.Decision, options: list[str],
               targets: list[Person]) -> AppliedDecision | None:
        action = d.acao.strip().lower()
        if action not in options:
            return None  # IA saiu do cardápio: ignora e deixa as regras decidirem
        target_id = None
        if d.alvo:
            alvo = d.alvo.strip().lower()
            for t in targets:
                if t.name.lower() == alvo or t.name.split()[0].lower() == alvo.split()[0]:
                    target_id = t.id
                    break
        m = p.mind
        m.mood = clamp(m.mood + max(-0.3, min(0.3, d.humor_delta)))
        m.stress = clamp(m.stress + max(-0.3, min(0.3, d.estresse_delta)))
        if d.nova_crenca:
            m.beliefs = (m.beliefs + [d.nova_crenca.strip()])[-8:]
        if d.novo_objetivo:
            p.goals = (p.goals + [d.novo_objetivo.strip()])[-4:]
        p.last_thought = d.pensamento.strip()
        remember(p, world.day, f"Pensei: \"{p.last_thought}\" e decidi {action.replace('_', ' ')}.", 5, ["decisão"])
        if world.store:
            world.store.add_diary(p.id, world.day, "pensamento", p.last_thought, "ia")
            if d.fala:
                world.store.add_diary(p.id, world.day, "fala", d.fala.strip(), "ia")
        if p.featured or action in ("roubar", "assaltar", "ir_embora", "organizar_comunidade", "saquear_mercado"):
            self._month_thoughts.append(f"- {p.short()}: \"{p.last_thought}\" → {action}")
        return AppliedDecision(action, target_id)

    # --------------------------------------------------------------- diários
    def end_of_day(self, world: "World") -> None:
        if self.llm.exhausted:
            return
        every = max(1, self.cfg.diary_every_days)
        due = [p for p in world.active_people() if p.featured and (world.day + p.id * 3) % every == every - 1]
        if not due:
            return
        jobs = [(p, prompts.diary_prompt(world, p)) for p in due]
        results = self.llm.map(
            lambda j: self.llm.parse(self.cfg.model_agent, prompts.DIARY_SYSTEM, j[1], prompts.DiaryEntry,
                                     max_tokens=2000, est_out=350), jobs)
        for (p, _), e in zip(jobs, results):
            if e is None:
                continue
            for c in e.crencas[:2]:
                p.mind.beliefs = (p.mind.beliefs + [c.strip()])[-8:]
            p.mind.mood = clamp(p.mind.mood + max(-0.2, min(0.2, e.humor_delta)))
            if world.store:
                world.store.add_diary(p.id, world.day, "diário", e.texto.strip(), "ia")
            self._month_thoughts.append(f"- Diário de {p.short()}: {e.texto.strip()[:300]}")
            self.diaries += 1

    # -------------------------------------------------------------- narrador
    def narrate(self, world: "World", d0: int, d1: int, st: dict, events, causes: dict,
                year_st: dict | None = None) -> str | None:
        """Crônica mensal com o modelo barato; no último mês do ano, o narrador caprichado faz também o balanço."""
        chars, self._month_thoughts = self._month_thoughts[-25:], []
        user = prompts.narrator_prompt(world, d0, d1, st, events, causes, chars, year_st)
        if year_st:
            return self.llm.text(self.cfg.model_narrator, prompts.NARRATOR_SYSTEM + prompts.YEAR_EXTRA, user,
                                 est_out=1400)
        return self.llm.text(self.cfg.model_narrator_monthly, prompts.NARRATOR_SYSTEM, user, effort="low")
