"""Conector do Jev (TypeSafe AI) para as decisões diárias.

O Jev não gera texto: recebe a ficha da pessoa (state) e uma pergunta de múltipla escolha (criteria)
e devolve probabilidades para cada opção. Aqui ele substitui a fórmula de regras na rotina diária;
o Claude continua cuidando dos momentos-chave, pensamentos, diários e narração.

API: POST https://api.typesafe.ai/v1/systemone  (docs.typesafe.ai)
"""
from __future__ import annotations

import os
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import TYPE_CHECKING

import httpx

from ..agents.behavior import ACTIONS, top_options
from ..agents.person import Person
from . import prompts

if TYPE_CHECKING:
    from ..sim.engine import World

API_URL = "https://api.typesafe.ai/v1/systemone"
PRICE_PER_M_INPUT = 0.042   # US$ por milhão de tokens de entrada (saída é grátis) — typesafe.ai/pricing
CHARS_PER_TOKEN = 3.2

INSTRUCTIONS = (
    "Esta é a ficha de um morador de uma cidade simulada: personalidade, corpo, mente, necessidades, "
    "casa, família, relações e memórias. Considerando quem esta pessoa é e o que ela está vivendo, "
    "qual destas ações ela mais provavelmente faria hoje? Pense como um ser humano real com essa história, "
    "não como alguém idealizado."
)


@dataclass
class JevDecision:
    action: str
    target_id: int | None
    probabilities: dict[str, float]
    confidence: float


def has_jev_credentials() -> bool:
    return bool(os.environ.get("TYPESAFE_API_KEY"))


class JevClient:
    def __init__(self, budget_usd: float = 5.0, model: str = "jev-latest", dry_run: bool = False,
                 workers: int = 16, share: float = 1.0, seed: int = 0,
                 transport: httpx.BaseTransport | None = None) -> None:
        self.budget = budget_usd
        self.model = model
        self.dry_run = dry_run
        self.workers = workers
        self.share = share
        self.rng = random.Random(seed + 7)
        self.spent = 0.0
        self.calls = 0
        self.decisions = 0
        self.failures = 0
        self.input_tokens = 0
        self.disabled_reason: str | None = None
        self._consecutive_fail = 0
        self._lock = threading.Lock()
        self._warned_budget = False
        self.http = None
        if not dry_run:
            key = os.environ.get("TYPESAFE_API_KEY")
            if not key and transport is None:
                raise SystemExit(
                    "Nenhuma chave do Jev encontrada.\n"
                    "Crie a chave em console.typesafe.ai/keys e adicione ao .env: TYPESAFE_API_KEY=sua_chave\n"
                    "ou rode com --dry-run para estimar o custo.")
            self.http = httpx.Client(
                timeout=30.0, transport=transport,
                headers={"Authorization": f"Bearer {key or 'test'}", "Content-Type": "application/json"})

    @property
    def active(self) -> bool:
        if self.disabled_reason:
            return False
        if not self.dry_run and self.spent >= self.budget:
            if not self._warned_budget:
                print(f"  [Jev] orçamento de US${self.budget:.2f} atingido; rotina volta para as regras.")
                self._warned_budget = True
            return False
        return True

    # ------------------------------------------------------------------ API
    def _charge(self, tokens: int) -> None:
        with self._lock:
            self.input_tokens += tokens
            self.spent += tokens * PRICE_PER_M_INPUT / 1e6
            self.calls += 1

    def _disable(self, reason: str) -> None:
        with self._lock:
            if not self.disabled_reason:
                self.disabled_reason = reason
                print(f"  [Jev] desativado: {reason}. A rotina volta para as regras.")

    def ask(self, state: str, criteria: dict[str, str]) -> tuple[str, dict[str, float], float] | None:
        """Faz uma pergunta de escolha. Retorna (escolha, probabilidades, confiança) ou None."""
        if not self.active:
            return None
        body = {"model": self.model, "state": state,
                "questions": {"acao": {"type": "choice", "instructions": INSTRUCTIONS, "criteria": criteria}}}
        if self.dry_run:
            self._charge(int((len(state) + len(INSTRUCTIONS) + sum(len(k) + len(v) for k, v in criteria.items()))
                             / CHARS_PER_TOKEN))
            return None
        for attempt in range(4):
            try:
                r = self.http.post(API_URL, json=body)
            except httpx.HTTPError as e:
                err = f"conexão: {type(e).__name__}"
                time.sleep(0.5 * 2 ** attempt)
                continue
            if r.status_code == 200:
                data = r.json()
                self._charge(int(data.get("usage", {}).get("input_tokens", 0)))
                ans = data.get("answers", {}).get("acao") or {}
                choice = ans.get("choice")
                if choice not in criteria:
                    return self._fail("resposta sem escolha válida")
                self._consecutive_fail = 0
                return choice, ans.get("probabilities") or {choice: 1.0}, float(ans.get("confidence", 0))
            if r.status_code == 401:
                self._disable("chave inválida (401) — confira TYPESAFE_API_KEY")
                return None
            if r.status_code in (429, 529):
                wait = float(r.headers.get("retry-after", 0) or 0) or 0.5 * 2 ** attempt
                time.sleep(min(wait, 10))
                err = f"HTTP {r.status_code}"
                continue
            return self._fail(f"HTTP {r.status_code}: {r.text[:200]}")
        return self._fail(err)

    def _fail(self, msg: str) -> None:
        with self._lock:
            self.failures += 1
            self._consecutive_fail += 1
            n, streak = self.failures, self._consecutive_fail
        if n <= 3:
            print(f"  [Jev] erro: {msg}")
        if streak >= 25:
            self._disable(f"{streak} falhas seguidas (último erro: {msg})")
        return None

    # ------------------------------------------------------------- decisões
    def decide(self, world: "World", people: list[Person], scores: dict) -> dict[int, JevDecision]:
        if not self.active or not people:
            return {}
        chosen = [p for p in people if not p.is_child and self.rng.random() < self.share]
        situation = prompts.city_situation(world)
        jobs = []
        for p in chosen:
            options = top_options(scores[p.id], k=8)
            if len(options) < 2:
                continue
            state = f"SITUAÇÃO DA CIDADE:\n{situation}\n\nFICHA:\n{prompts.character_sheet(world, p, mem_k=6)}"
            jobs.append((p, state, {a: ACTIONS[a] for a in options}))
        if self.dry_run or len(jobs) <= 1:
            results = [self.ask(s, c) for _, s, c in jobs]
        else:
            with ThreadPoolExecutor(max_workers=self.workers) as ex:
                results = list(ex.map(lambda j: self.ask(j[1], j[2]), jobs))
        out: dict[int, JevDecision] = {}
        for (p, _, criteria), res in zip(jobs, results):
            if res is None:
                continue
            choice, probs, conf = res
            # sorteia segundo as probabilidades do Jev: gente de verdade nem sempre faz o mais provável
            labels = [a for a in criteria if probs.get(a, 0) > 0]
            if labels:
                choice = world.rng.choices(labels, [probs[a] for a in labels])[0]
            out[p.id] = JevDecision(choice, None, probs, conf)
        self.decisions += len(out)
        return out

    def close(self) -> None:
        if self.http:
            self.http.close()
