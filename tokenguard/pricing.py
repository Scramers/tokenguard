"""Transparent, user-overridable 2026 LLM API pricing registry.

All prices are in USD per 1,000,000 tokens (MTok).
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, List, Optional

PRICING_UPDATED = "2026-12-18"


@dataclass(frozen=True)
class ModelPricing:
    model_id: str
    provider: str
    display_name: str
    input_per_m: float
    output_per_m: float
    cache_read_per_m: float
    cache_write_per_m: float
    context_window: int
    tier: str  # "flagship" | "balanced" | "fast" | "reasoning"
    recommended_fallback: Optional[str] = None

    def to_dict(self) -> Dict[str, object]:
        return asdict(self)

    def calculate_cost(
        self,
        input_tokens: int = 0,
        output_tokens: int = 0,
        cache_read_tokens: int = 0,
        cache_write_tokens: int = 0,
    ) -> float:
        """Compute USD cost for a single turn or aggregated usage record."""
        return (
            (max(0, input_tokens) / 1_000_000.0) * self.input_per_m
            + (max(0, output_tokens) / 1_000_000.0) * self.output_per_m
            + (max(0, cache_read_tokens) / 1_000_000.0) * self.cache_read_per_m
            + (max(0, cache_write_tokens) / 1_000_000.0) * self.cache_write_per_m
        )


DEFAULT_MODELS: Dict[str, ModelPricing] = {
    # Anthropic (Verified Dec 18, 2026 — docs.claude.com/en/docs/about-claude/pricing)
    "claude-opus-5.5": ModelPricing(
        model_id="claude-opus-5.5",
        provider="anthropic",
        display_name="Claude Opus 5.5",
        input_per_m=4.00,
        output_per_m=20.00,
        cache_read_per_m=0.20,
        cache_write_per_m=5.00,
        context_window=1_000_000,
        tier="flagship",
        recommended_fallback="claude-sonnet-5.5",
    ),
    "claude-sonnet-5.5": ModelPricing(
        model_id="claude-sonnet-5.5",
        provider="anthropic",
        display_name="Claude Sonnet 5.5",
        input_per_m=2.00,
        output_per_m=10.00,
        cache_read_per_m=0.10,
        cache_write_per_m=2.50,
        context_window=1_000_000,
        tier="balanced",
        recommended_fallback="claude-haiku-5.5",
    ),
    "claude-haiku-5.5": ModelPricing(
        model_id="claude-haiku-5.5",
        provider="anthropic",
        display_name="Claude Haiku 5.5",
        input_per_m=0.10,
        output_per_m=0.50,
        cache_read_per_m=0.01,
        cache_write_per_m=0.125,
        context_window=1_000_000,
        tier="fast",
    ),
    "claude-opus-4.5": ModelPricing(
        model_id="claude-opus-4.5",
        provider="anthropic",
        display_name="Claude Opus 4.5",
        input_per_m=5.00,
        output_per_m=25.00,
        cache_read_per_m=0.50,
        cache_write_per_m=6.25,
        context_window=200_000,
        tier="flagship",
        recommended_fallback="claude-sonnet-4.5",
    ),
    "claude-sonnet-4.5": ModelPricing(
        model_id="claude-sonnet-4.5",
        provider="anthropic",
        display_name="Claude Sonnet 4.5",
        input_per_m=3.00,
        output_per_m=15.00,
        cache_read_per_m=0.30,
        cache_write_per_m=3.75,
        context_window=1_000_000,
        tier="balanced",
        recommended_fallback="claude-haiku-4.5",
    ),
    "claude-haiku-4.5": ModelPricing(
        model_id="claude-haiku-4.5",
        provider="anthropic",
        display_name="Claude Haiku 4.5",
        input_per_m=1.00,
        output_per_m=5.00,
        cache_read_per_m=0.10,
        cache_write_per_m=1.25,
        context_window=200_000,
        tier="fast",
    ),
    # OpenAI (Verified Dec 18, 2026)
    "gpt-5": ModelPricing(
        model_id="gpt-5",
        provider="openai",
        display_name="GPT-5",
        input_per_m=1.25,
        output_per_m=10.00,
        cache_read_per_m=0.125,
        cache_write_per_m=1.25,
        context_window=400_000,
        tier="flagship",
        recommended_fallback="gpt-5-mini",
    ),
    "gpt-5-mini": ModelPricing(
        model_id="gpt-5-mini",
        provider="openai",
        display_name="GPT-5 mini",
        input_per_m=0.25,
        output_per_m=2.00,
        cache_read_per_m=0.025,
        cache_write_per_m=0.25,
        context_window=400_000,
        tier="fast",
    ),
    "gpt-5.4": ModelPricing(
        model_id="gpt-5.4",
        provider="openai",
        display_name="GPT-5.4",
        input_per_m=2.50,
        output_per_m=15.00,
        cache_read_per_m=0.25,
        cache_write_per_m=2.50,
        context_window=1_000_000,
        tier="flagship",
        recommended_fallback="gpt-5-mini",
    ),
    "gpt-4.1": ModelPricing(
        model_id="gpt-4.1",
        provider="openai",
        display_name="GPT-4.1",
        input_per_m=2.00,
        output_per_m=8.00,
        cache_read_per_m=0.50,
        cache_write_per_m=2.00,
        context_window=1_000_000,
        tier="balanced",
        recommended_fallback="gpt-4.1-mini",
    ),
    "gpt-4.1-mini": ModelPricing(
        model_id="gpt-4.1-mini",
        provider="openai",
        display_name="GPT-4.1 mini",
        input_per_m=0.40,
        output_per_m=1.60,
        cache_read_per_m=0.10,
        cache_write_per_m=0.40,
        context_window=1_000_000,
        tier="fast",
    ),
    "o3": ModelPricing(
        model_id="o3",
        provider="openai",
        display_name="OpenAI o3",
        input_per_m=2.00,
        output_per_m=8.00,
        cache_read_per_m=0.50,
        cache_write_per_m=2.00,
        context_window=200_000,
        tier="reasoning",
        recommended_fallback="o4-mini",
    ),
    "o4-mini": ModelPricing(
        model_id="o4-mini",
        provider="openai",
        display_name="OpenAI o4-mini",
        input_per_m=1.10,
        output_per_m=4.40,
        cache_read_per_m=0.275,
        cache_write_per_m=1.10,
        context_window=200_000,
        tier="fast",
    ),
    # Google Gemini (Verified Dec 18, 2026)
    "gemini-2.5-pro": ModelPricing(
        model_id="gemini-2.5-pro",
        provider="google",
        display_name="Gemini 2.5 Pro",
        input_per_m=1.25,
        output_per_m=10.00,
        cache_read_per_m=0.125,
        cache_write_per_m=1.25,
        context_window=1_000_000,
        tier="flagship",
        recommended_fallback="gemini-2.5-flash",
    ),
    "gemini-2.5-flash": ModelPricing(
        model_id="gemini-2.5-flash",
        provider="google",
        display_name="Gemini 2.5 Flash",
        input_per_m=0.30,
        output_per_m=2.50,
        cache_read_per_m=0.03,
        cache_write_per_m=0.30,
        context_window=1_000_000,
        tier="fast",
    ),
    # DeepSeek (Verified Dec 18, 2026)
    "deepseek-v3": ModelPricing(
        model_id="deepseek-v3",
        provider="deepseek",
        display_name="DeepSeek V3",
        input_per_m=0.27,
        output_per_m=1.10,
        cache_read_per_m=0.07,
        cache_write_per_m=0.27,
        context_window=128_000,
        tier="balanced",
    ),
    "deepseek-v3.2": ModelPricing(
        model_id="deepseek-v3.2",
        provider="deepseek",
        display_name="DeepSeek V3.2",
        input_per_m=0.28,
        output_per_m=0.40,
        cache_read_per_m=0.028,
        cache_write_per_m=0.28,
        context_window=164_000,
        tier="fast",
    ),
    "deepseek-r1": ModelPricing(
        model_id="deepseek-r1",
        provider="deepseek",
        display_name="DeepSeek R1",
        input_per_m=0.55,
        output_per_m=2.19,
        cache_read_per_m=0.14,
        cache_write_per_m=0.55,
        context_window=164_000,
        tier="reasoning",
        recommended_fallback="deepseek-v3.2",
    ),
    # xAI Grok (Verified Dec 18, 2026)
    "grok-4": ModelPricing(
        model_id="grok-4",
        provider="xai",
        display_name="Grok 4",
        input_per_m=3.00,
        output_per_m=15.00,
        cache_read_per_m=0.75,
        cache_write_per_m=3.00,
        context_window=256_000,
        tier="flagship",
        recommended_fallback="grok-code-fast",
    ),
    "grok-4.7": ModelPricing(
        model_id="grok-4.7",
        provider="xai",
        display_name="Grok 4.7",
        input_per_m=2.00,
        output_per_m=6.00,
        cache_read_per_m=0.50,
        cache_write_per_m=2.00,
        context_window=500_000,
        tier="flagship",
        recommended_fallback="grok-code-fast",
    ),
    "grok-code-fast": ModelPricing(
        model_id="grok-code-fast",
        provider="xai",
        display_name="Grok Code Fast",
        input_per_m=1.00,
        output_per_m=2.00,
        cache_read_per_m=0.20,
        cache_write_per_m=1.00,
        context_window=256_000,
        tier="fast",
    ),
}

MODEL_ALIASES: Dict[str, str] = {
    "claude-opus-4-5": "claude-opus-4.5",
    "claude-opus-4-5-20251101": "claude-opus-4.5",
    "claude-opus-4-6": "claude-opus-4.5",
    "claude-opus-4.6": "claude-opus-4.5",
    "claude-opus-4.7": "claude-opus-4.5",
    "claude-opus-5": "claude-opus-4.5",
    "claude-opus-5-5": "claude-opus-5.5",
    "claude-sonnet-4-5": "claude-sonnet-4.5",
    "claude-sonnet-4-5-20250929": "claude-sonnet-4.5",
    "claude-sonnet-4-6": "claude-sonnet-4.5",
    "claude-sonnet-4.6": "claude-sonnet-4.5",
    "claude-sonnet-5-5": "claude-sonnet-5.5",
    "claude-haiku-4-5": "claude-haiku-4.5",
    "claude-haiku-4-5-20251001": "claude-haiku-4.5",
    "claude-haiku-5-5": "claude-haiku-5.5",
    "gpt-5-codex": "gpt-5",
    "gpt-5-2025-08-07": "gpt-5",
    "gpt-4.1-2025-04-14": "gpt-4.1",
    "o3-2025-04-16": "o3",
    "o4-mini-2025-04-16": "o4-mini",
    "gemini-2.5-pro-preview": "gemini-2.5-pro",
    "gemini-2.5-flash-preview": "gemini-2.5-flash",
    "deepseek-chat": "deepseek-v3",
    "deepseek-reasoner": "deepseek-r1",
    "grok-code": "grok-code-fast",
    "grok-code-fast-1": "grok-code-fast",
}


def load_pricing_overrides(override_path: Optional[str] = None) -> Dict[str, ModelPricing]:
    """Load custom model pricing overrides from JSON file or TOKENGUARD_PRICING_FILE."""
    path_str = override_path or os.environ.get("TOKENGUARD_PRICING_FILE")
    if not path_str:
        return {}
    path = Path(path_str)
    if not path.is_file():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    result: Dict[str, ModelPricing] = {}
    for model_id, item in raw.items():
        result[model_id.lower()] = ModelPricing(
            model_id=model_id,
            provider=item.get("provider", "custom"),
            display_name=item.get("display_name", model_id),
            input_per_m=float(item["input_per_m"]),
            output_per_m=float(item["output_per_m"]),
            cache_read_per_m=float(item.get("cache_read_per_m", float(item["input_per_m"]) * 0.1)),
            cache_write_per_m=float(item.get("cache_write_per_m", float(item["input_per_m"]) * 1.25)),
            context_window=int(item.get("context_window", 200_000)),
            tier=item.get("tier", "balanced"),
            recommended_fallback=item.get("recommended_fallback"),
        )
    return result


def _normalize_model_name(model_name: str) -> str:
    cleaned = model_name.strip().lower()
    if "/" in cleaned:
        cleaned = cleaned.split("/", 1)[1]
    return cleaned


def get_model_pricing(
    model_name: str,
    overrides: Optional[Dict[str, ModelPricing]] = None,
) -> Optional[ModelPricing]:
    """Resolve a model name (including provider prefixes and dated snapshots) to pricing."""
    merged: Dict[str, ModelPricing] = dict(DEFAULT_MODELS)
    merged.update(load_pricing_overrides())
    if overrides:
        merged.update({k.lower(): v for k, v in overrides.items()})

    norm = _normalize_model_name(model_name)
    if norm in merged:
        return merged[norm]
    if norm in MODEL_ALIASES and MODEL_ALIASES[norm] in merged:
        return merged[MODEL_ALIASES[norm]]

    for alias, target in sorted(MODEL_ALIASES.items(), key=lambda kv: -len(kv[0])):
        if norm.startswith(alias):
            return merged.get(target)
    for key in sorted(merged.keys(), key=lambda k: -len(k)):
        if norm.startswith(key) or norm.replace("-", ".").startswith(key):
            return merged[key]
    return None


def list_models(
    provider: Optional[str] = None,
    overrides: Optional[Dict[str, ModelPricing]] = None,
) -> List[ModelPricing]:
    """Return all registered models, optionally filtered by provider."""
    merged: Dict[str, ModelPricing] = dict(DEFAULT_MODELS)
    merged.update(load_pricing_overrides())
    if overrides:
        merged.update({k.lower(): v for k, v in overrides.items()})
    models = list(merged.values())
    if provider:
        p = provider.strip().lower()
        models = [m for m in models if m.provider.lower() == p]
    return sorted(models, key=lambda m: (m.provider, -m.input_per_m, m.model_id))
