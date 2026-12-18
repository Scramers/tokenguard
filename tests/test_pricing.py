import json
from pathlib import Path
from tokenguard.pricing import PRICING_UPDATED, get_model_pricing, list_models


def test_builtin_models_present():
    assert PRICING_UPDATED == "2026-12-18"
    models = list_models()
    assert len(models) >= 18
    for expected in [
        "claude-opus-5.5",
        "claude-sonnet-5.5",
        "claude-opus-4.5",
        "claude-sonnet-4.5",
        "claude-haiku-4.5",
        "gpt-5",
        "gpt-4.1",
        "o3",
        "o4-mini",
        "gemini-2.5-pro",
        "gemini-2.5-flash",
        "deepseek-v3",
        "deepseek-r1",
        "grok-4",
        "grok-code-fast",
    ]:
        assert get_model_pricing(expected) is not None, f"Missing {expected}"


def test_alias_and_prefix_resolution():
    p1 = get_model_pricing("anthropic/claude-sonnet-4-5-20250929")
    assert p1 is not None and p1.model_id == "claude-sonnet-4.5"
    p2 = get_model_pricing("openai/gpt-5-codex")
    assert p2 is not None and p2.model_id == "gpt-5"
    p3 = get_model_pricing("x-ai/grok-code")
    assert p3 is not None and p3.model_id == "grok-code-fast"


def test_cost_calculation():
    sonnet = get_model_pricing("claude-sonnet-4.5")
    assert sonnet is not None
    # 1M input ($3) + 1M output ($15) + 1M cache_read ($0.30) + 1M cache_write ($3.75) = $22.05
    cost = sonnet.calculate_cost(1_000_000, 1_000_000, 1_000_000, 1_000_000)
    assert abs(cost - 22.05) < 1e-6


def test_override_file(tmp_path: Path, monkeypatch):
    override = {
        "my-custom-coder": {
            "provider": "internal",
            "input_per_m": 1.5,
            "output_per_m": 6.0,
            "cache_read_per_m": 0.15,
            "cache_write_per_m": 1.875,
        }
    }
    p = tmp_path / "pricing.json"
    p.write_text(json.dumps(override), encoding="utf-8")
    monkeypatch.setenv("TOKENGUARD_PRICING_FILE", str(p))
    m = get_model_pricing("my-custom-coder")
    assert m is not None
    assert m.input_per_m == 1.5
    assert m.output_per_m == 6.0
