"""Configurações globais do MINI VIDAS."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUNS_DIR = ROOT / "runs"


def _load_dotenv() -> None:
    """Lê um .env simples na raiz do projeto (CHAVE=valor), sem dependência extra."""
    env = ROOT / ".env"
    if not env.exists():
        return
    for line in env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv()


@dataclass
class ModelPrice:
    input_per_m: float
    output_per_m: float
    cache_read_per_m: float


# Preços por 1M de tokens (US$) — ajuste se a tabela da Anthropic mudar.
PRICES: dict[str, ModelPrice] = {
    "claude-haiku-5-5": ModelPrice(0.10, 0.50, 0.01),
    "claude-sonnet-5-5": ModelPrice(2.00, 10.00, 0.10),
    "claude-opus-5-5": ModelPrice(4.00, 20.00, 0.20),
}


@dataclass
class SimConfig:
    population: int = 100
    years: float = 1.0
    seed: int = 42
    scenario: str = "baseline"
    city_name: str = "Vila Esperança"

    # --- IA ---
    use_llm: bool = True
    llm_backend: str = "claude-code"    # "claude-code" (login do Claude Code / plano Claude) ou "api" (chave da API)
    dry_run: bool = False               # só estima custo, não chama a API
    model_agent: str = "claude-haiku-5-5"   # decisões, conversas, diários
    model_narrator: str = "claude-sonnet-5-5"  # fechamento do ano (crônica + balanço anual)
    model_narrator_monthly: str = "claude-haiku-5-5"  # crônicas mensais (mais barato)
    budget_usd: float = 2.0             # teto de gasto por execução
    max_llm_calls_per_day: int = 40     # teto de chamadas por dia simulado (cidade toda)
    agent_quota_per_month: int = 4      # máx. decisões LLM por pessoa por mês
    diary_every_days: int = 30          # diário de cada personagem em destaque
    featured_characters: int = 8        # personagens acompanhados de perto (diários)
    llm_workers: int = 8                # chamadas paralelas

    # --- saída ---
    report_every: str = "month"         # "month" ou "year"
    out_dir: Path = field(default_factory=lambda: RUNS_DIR)

    @property
    def days(self) -> int:
        return int(self.years * 360)


DAYS_PER_MONTH = 30
DAYS_PER_YEAR = 360


def has_claude_code() -> bool:
    import shutil
    return shutil.which("claude") is not None


def has_api_credentials() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))
