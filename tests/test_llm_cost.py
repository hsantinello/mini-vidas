from mini_vidas.ai import prompts
from mini_vidas.ai.llm import CHARS_PER_TOKEN, LLMClient, thinking_for
from mini_vidas.config import SimConfig
from mini_vidas.scenarios.base import load_scenario
from mini_vidas.sim.engine import World


def test_haiku_runs_without_thinking_and_sonnet_keeps_default():
    assert thinking_for("claude-haiku-5-5") == {"type": "disabled"}
    assert thinking_for("claude-sonnet-5-5") is None


def test_shared_decision_prefix_is_long_enough_to_cache_and_cheaper_on_reuse():
    w = World(SimConfig(population=30, years=1, seed=1, use_llm=False), load_scenario("no_electricity"))
    system = prompts.agent_system(w)
    assert len(system) / CHARS_PER_TOKEN >= 512 * 1.3
    c = LLMClient(10, dry_run=True)
    c._estimate("claude-haiku-5-5", system, "ficha", 100)
    first = c.spent
    c._estimate("claude-haiku-5-5", system, "ficha", 100)
    assert c.spent - first < first * 0.5          # a segunda chamada lê o prefixo do cache


class _Proc:
    def __init__(self, data):
        import json
        self.stdout = "[aviso qualquer]" + chr(10) + json.dumps(data)


def _cc_client(monkeypatch, reply):
    import mini_vidas.ai.llm as llm
    monkeypatch.setattr(llm, "has_claude_code", lambda: True)
    monkeypatch.setattr(llm.shutil, "which", lambda _: "claude")
    seen = {}

    def fake_run(args, **kw):
        seen["args"], seen["input"], seen["env"] = args, kw.get("input"), kw.get("env")
        return _Proc(reply)
    monkeypatch.setattr(llm.subprocess, "run", fake_run)
    return LLMClient(1, backend="claude-code"), seen


def test_claude_code_backend_parses_structured_output(monkeypatch):
    out = {"pensamento": "Tô com fome.", "acao": "comer", "humor_delta": 0.1, "estresse_delta": -0.1}
    c, seen = _cc_client(monkeypatch, {"is_error": False, "structured_output": out, "total_cost_usd": 0.001})
    d = c.parse("claude-haiku-5-5", "sistema", "ficha da pessoa", prompts.Decision)
    assert d.acao == "comer"
    assert seen["input"] == "ficha da pessoa"              # a ficha vai pelo stdin, não pela linha de comando
    assert "--json-schema" in seen["args"] and seen["args"][seen["args"].index("--tools") + 1] == ""
    assert seen["env"]["MAX_THINKING_TOKENS"] == "0"
    assert seen["args"][seen["args"].index("--model") + 1] == "haiku"
    assert not c.exhausted                                 # no plano, gasto em dólar não para a simulação


def test_claude_code_backend_stops_on_usage_limit(monkeypatch):
    c, _ = _cc_client(monkeypatch, {"is_error": True, "result": "Claude usage limit reached. Resets at 5pm"})
    assert c.text("claude-haiku-5-5", "s", "u") is None
    assert c.exhausted
