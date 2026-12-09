"""Cliente Claude com orçamento, estimativa de custo (dry-run), paralelismo e saída estruturada.

Dois caminhos para falar com o Claude:
- "claude-code": usa o Claude Code instalado (`claude -p`), com o login e o plano de quem está rodando
  (Pro/Max). Não precisa de chave; o uso sai da cota do plano.
- "api": usa a API da Anthropic com ANTHROPIC_API_KEY (paga por token).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, TypeVar

from pydantic import BaseModel

from ..config import PRICES, has_api_credentials, has_claude_code

T = TypeVar("T", bound=BaseModel)

CHARS_PER_TOKEN = 3.2  # estimativa para português
CACHE_WRITE_FACTOR = 1.25  # escrever no cache (5 min) custa 25% a mais que a entrada normal


def thinking_for(model: str) -> dict | None:
    """Haiku decide de um cardápio curto: raciocínio desligado (os tokens de raciocínio são cobrados como saída).
    Outros modelos ficam no padrão (o Sonnet 5.5 não aceita desligar)."""
    return {"type": "disabled"} if "haiku" in model else None


class BudgetExceeded(Exception):
    pass


class LLMClient:
    def __init__(self, budget_usd: float, dry_run: bool = False, workers: int = 8, backend: str = "claude-code") -> None:
        self.backend = backend
        self.limit_hit = False      # o plano do Claude Code atingiu o limite de uso
        self.budget = budget_usd
        self.dry_run = dry_run
        self.workers = workers
        self.spent = 0.0
        self.calls = 0
        self.failures = 0
        self.est_input_tokens = 0
        self.est_output_tokens = 0
        self._lock = threading.Lock()
        self._est_cached: set[int] = set()   # prefixos que o dry-run considera já escritos no cache
        self.cache_read_tokens = 0
        self.client = None
        if not dry_run and backend == "claude-code":
            if not has_claude_code():
                raise SystemExit(
                    "Claude Code não encontrado. Instale (https://claude.com/claude-code), rode `claude` uma vez e\n"
                    "faça login com /login. Ou use --ia api (com ANTHROPIC_API_KEY), ou --no-llm (só regras).")
            self._exe = shutil.which("claude")
            self._cwd = tempfile.mkdtemp(prefix="mini_vidas_cc_")   # pasta vazia: nada de CLAUDE.md/config do projeto
        elif not dry_run:
            if not has_api_credentials():
                raise SystemExit(
                    "Nenhuma credencial da Anthropic encontrada.\n"
                    "Crie um arquivo .env na pasta do projeto com: ANTHROPIC_API_KEY=sua_chave\n"
                    "ou rode com --no-llm (só regras) ou --dry-run (estimar custo).")
            import anthropic
            self.client = anthropic.Anthropic(max_retries=3)

    @property
    def exhausted(self) -> bool:
        if self.dry_run:
            return False
        if self.backend == "claude-code":
            return self.limit_hit       # no plano não há gasto em dinheiro; para quando bate o limite de uso
        return self.spent >= self.budget

    # ------------------------------------------------------------ Claude Code
    @staticmethod
    def _cc_model(model: str) -> str:
        """O Claude Code aceita apelidos (haiku/sonnet/opus) que apontam para o modelo mais novo de cada linha;
        versões antigas do Claude Code não reconhecem os nomes completos mais recentes."""
        for alias in ("haiku", "sonnet", "opus"):
            if alias in model:
                return alias
        return model

    @staticmethod
    def _last_json(stdout: str) -> dict:
        """A saída pode trazer avisos antes do JSON; o resultado é a última linha que é um objeto JSON."""
        for line in reversed(stdout.strip().splitlines()):
            line = line.strip()
            if line.startswith("{"):
                return json.loads(line)
        raise ValueError(f"saída sem JSON: {stdout[:150]!r}")

    def _claude_code(self, model: str, system: str, user: str, schema: dict | None, effort: str) -> dict | None:
        args = [self._exe, "-p", "--model", self._cc_model(model), "--system-prompt", system, "--output-format", "json",
                "--tools", "", "--no-session-persistence", "--strict-mcp-config", "--disable-slash-commands",
                "--setting-sources", "project", "--effort", effort]
        if schema is not None:
            args += ["--json-schema", json.dumps(schema, ensure_ascii=False)]
        env = dict(os.environ)
        if thinking_for(model):
            env["MAX_THINKING_TOKENS"] = "0"   # o Claude Code 2.1.340 ignora para o Haiku 5.5; --effort low mantém curto
        try:
            proc = subprocess.run(args, input=user, capture_output=True, text=True, encoding="utf-8",
                                  cwd=self._cwd, env=env, timeout=300)
            data = self._last_json(proc.stdout)
        except Exception as e:  # noqa: BLE001
            self._fail(f"{type(e).__name__}: {str(e)[:200]}")
            return None
        if data.get("is_error"):
            msg = str(data.get("result", ""))
            low = msg.lower()
            if "authenticate" in low or "oauth" in low or "login" in low:
                if not self.limit_hit:
                    print("  [IA] o Claude Code não está logado: rode `claude` e faça /login. Seguindo só com regras.")
                self.limit_hit = True
            elif any(k in low for k in ("limit", "usage", "quota", "rate")):
                if not self.limit_hit:
                    print(f"  [IA] limite de uso do plano atingido ({msg[:120]}); seguindo só com regras.")
                self.limit_hit = True
            else:
                self._fail(msg[:200])
            return None
        u = data.get("usage") or {}
        with self._lock:
            self.calls += 1
            self.spent += float(data.get("total_cost_usd") or 0)   # custo equivalente em API (só informativo)
            self.cache_read_tokens += u.get("cache_read_input_tokens") or 0
        return data

    def _fail(self, msg: str) -> None:
        with self._lock:
            self.failures += 1
            n = self.failures
        if n <= 3:
            print(f"  [IA] erro: {msg}")

    def _charge(self, model: str, inp: int, out: int, cached: int = 0, written: int = 0) -> float:
        pr = PRICES.get(model, PRICES["claude-haiku-5-5"])
        cost = (inp * pr.input_per_m + written * pr.input_per_m * CACHE_WRITE_FACTOR
                + cached * pr.cache_read_per_m + out * pr.output_per_m) / 1e6
        with self._lock:
            self.spent += cost
            self.calls += 1
            self.cache_read_tokens += cached
        return cost

    def _estimate(self, model: str, system: str, user: str, out_tokens: int) -> None:
        sys_tok, user_tok = int(len(system) / CHARS_PER_TOKEN), int(len(user) / CHARS_PER_TOKEN)
        with self._lock:
            self.est_input_tokens += sys_tok + user_tok
            self.est_output_tokens += out_tokens
            key = hash((model, system))
            hit = key in self._est_cached
            if sys_tok >= 512 * 1.3:          # margem: abaixo do mínimo de 512 tokens o cache não funciona
                self._est_cached.add(key)
            elif not hit:
                hit = None
        if hit is None:
            self._charge(model, sys_tok + user_tok, out_tokens)
        elif hit:
            self._charge(model, user_tok, out_tokens, cached=sys_tok)
        else:
            self._charge(model, user_tok, out_tokens, written=sys_tok)

    def _extra(self, model: str) -> dict:
        t = thinking_for(model)
        return {"thinking": t} if t else {}

    def parse(self, model: str, system: str, user: str, schema: type[T], max_tokens: int = 1500,
              effort: str = "low", est_out: int = 250) -> T | None:
        """Chamada com saída estruturada (Pydantic). Retorna None em dry-run, erro ou orçamento esgotado."""
        if self.exhausted:
            return None
        if self.dry_run:
            self._estimate(model, system, user, est_out)
            return None
        if self.backend == "claude-code":
            data = self._claude_code(model, system, user, schema.model_json_schema(), effort)
            out = data and data.get("structured_output")
            if not out:
                return None
            try:
                return schema.model_validate(out)
            except Exception as e:  # noqa: BLE001
                self._fail(f"resposta fora do formato: {str(e)[:150]}")
                return None
        try:
            resp = self.client.messages.parse(
                model=model,
                max_tokens=max_tokens,
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": user}],
                output_config={"effort": effort},
                output_format=schema,
                **self._extra(model),
            )
        except Exception as e:  # noqa: BLE001 — falha de uma chamada não pode derrubar a simulação
            with self._lock:
                self.failures += 1
            if self.failures <= 3:
                print(f"  [IA] erro: {type(e).__name__}: {str(e)[:200]}")
            return None
        u = resp.usage
        self._charge(model, u.input_tokens, u.output_tokens, u.cache_read_input_tokens or 0,
                     u.cache_creation_input_tokens or 0)
        if resp.stop_reason == "refusal":
            return None
        return resp.parsed_output

    def text(self, model: str, system: str, user: str, max_tokens: int = 3000, effort: str = "medium",
             est_out: int = 900) -> str | None:
        if self.exhausted:
            return None
        if self.dry_run:
            self._estimate(model, system, user, est_out)
            return None
        if self.backend == "claude-code":
            data = self._claude_code(model, system, user, None, effort)
            return (str(data.get("result") or "").strip() or None) if data else None
        try:
            resp = self.client.messages.create(
                model=model, max_tokens=max_tokens,
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": user}],
                output_config={"effort": effort},
                **self._extra(model),
            )
        except Exception as e:  # noqa: BLE001
            with self._lock:
                self.failures += 1
            print(f"  [IA] erro no narrador: {type(e).__name__}: {str(e)[:200]}")
            return None
        u = resp.usage
        self._charge(model, u.input_tokens, u.output_tokens, u.cache_read_input_tokens or 0,
                     u.cache_creation_input_tokens or 0)
        if resp.stop_reason == "refusal":
            return None
        return "".join(b.text for b in resp.content if b.type == "text").strip() or None

    def map(self, fn: Callable[[Any], Any], items: list) -> list:
        """Executa chamadas em paralelo, preservando a ordem."""
        if not items:
            return []
        if self.dry_run or len(items) == 1:
            return [fn(x) for x in items]
        # a primeira chamada sozinha escreve o prefixo no cache; as outras, em paralelo, já leem dele
        first = fn(items[0])
        with ThreadPoolExecutor(max_workers=self.workers) as ex:
            return [first] + list(ex.map(fn, items[1:]))
