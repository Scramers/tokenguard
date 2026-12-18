"""Multi-agent local usage log & provider CSV spend / cache-waste auditor.

Supports:
- Claude Code JSONL (~/.claude/projects/**/*.jsonl)
- Codex / OpenCode / generic JSONL usage logs
- OpenAI, Anthropic, and OpenRouter usage CSV exports
"""

from __future__ import annotations

import csv
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from ..pricing import ModelPricing, get_model_pricing

TINY_TURN_INPUT_MAX = 4000
TINY_TURN_OUTPUT_MAX = 500
TARGET_CACHE_HIT_RATE = 0.80


@dataclass
class UsageEvent:
    source: str
    model: str
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    reported_cost_usd: Optional[float] = None
    timestamp: Optional[str] = None


@dataclass
class ModelUsageSummary:
    model: str
    provider: str
    turns: int
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    cache_hit_ratio: float
    total_cost_usd: float
    estimated_cache_waste_usd: float
    estimated_overprovisioned_waste_usd: float
    overprovisioned_turns: int
    recommended_fallback: Optional[str] = None


@dataclass
class UsageAuditReport:
    scanned_paths: List[str]
    files_parsed: int
    total_turns: int
    unknown_models: List[str]
    total_input_tokens: int
    total_output_tokens: int
    total_cache_read_tokens: int
    total_cache_write_tokens: int
    overall_cache_hit_ratio: float
    total_spend_usd: float
    estimated_cache_waste_usd: float
    estimated_overprovisioned_waste_usd: float
    total_estimated_waste_usd: float
    by_model: List[ModelUsageSummary]
    by_source: Dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _safe_int(val: Any) -> int:
    if val is None or val == "":
        return 0
    try:
        return max(0, int(float(str(val).replace(",", "").strip())))
    except (ValueError, TypeError):
        return 0


def _safe_float(val: Any) -> Optional[float]:
    if val is None or val == "":
        return None
    try:
        s = str(val).replace("$", "").replace(",", "").strip()
        return float(s)
    except (ValueError, TypeError):
        return None


def _extract_event_from_json_obj(obj: Dict[str, Any], default_source: str) -> Optional[UsageEvent]:
    """Extract a normalized UsageEvent from Claude Code, Codex, or generic JSONL lines."""
    if not isinstance(obj, dict):
        return None

    msg = obj.get("message")
    if isinstance(msg, dict) and isinstance(msg.get("usage"), dict):
        usage = msg["usage"]
        model = msg.get("model") or obj.get("model")
        if model:
            return UsageEvent(
                source="claude-code",
                model=str(model),
                input_tokens=_safe_int(usage.get("input_tokens")),
                output_tokens=_safe_int(usage.get("output_tokens")),
                cache_read_tokens=_safe_int(usage.get("cache_read_input_tokens")),
                cache_write_tokens=_safe_int(usage.get("cache_creation_input_tokens")),
                reported_cost_usd=_safe_float(obj.get("costUSD") or obj.get("cost_usd")),
                timestamp=str(obj.get("timestamp")) if obj.get("timestamp") else None,
            )

    usage = obj.get("usage")
    if isinstance(usage, dict):
        model = obj.get("model") or obj.get("model_id") or (obj.get("response") or {}).get("model")
        if model:
            details = usage.get("prompt_tokens_details") or usage.get("input_tokens_details") or {}
            cached = (
                _safe_int(usage.get("cache_read_input_tokens"))
                or _safe_int(usage.get("cached_tokens"))
                or _safe_int(details.get("cached_tokens") if isinstance(details, dict) else 0)
            )
            prompt_tok = _safe_int(usage.get("input_tokens") or usage.get("prompt_tokens"))
            if "prompt_tokens" in usage and cached > 0 and prompt_tok >= cached:
                prompt_tok = prompt_tok - cached
            return UsageEvent(
                source=str(obj.get("source") or default_source),
                model=str(model),
                input_tokens=prompt_tok,
                output_tokens=_safe_int(usage.get("output_tokens") or usage.get("completion_tokens")),
                cache_read_tokens=cached,
                cache_write_tokens=_safe_int(usage.get("cache_creation_input_tokens") or usage.get("cache_write_tokens")),
                reported_cost_usd=_safe_float(obj.get("cost_usd") or obj.get("cost")),
                timestamp=str(obj.get("timestamp") or obj.get("created_at") or "") or None,
            )

    model = obj.get("model") or obj.get("model_id")
    if model and any(k in obj for k in ("input_tokens", "prompt_tokens", "output_tokens", "completion_tokens")):
        return UsageEvent(
            source=str(obj.get("source") or default_source),
            model=str(model),
            input_tokens=_safe_int(obj.get("input_tokens") or obj.get("prompt_tokens")),
            output_tokens=_safe_int(obj.get("output_tokens") or obj.get("completion_tokens")),
            cache_read_tokens=_safe_int(obj.get("cache_read_tokens") or obj.get("cache_read_input_tokens") or obj.get("cached_tokens")),
            cache_write_tokens=_safe_int(obj.get("cache_write_tokens") or obj.get("cache_creation_input_tokens")),
            reported_cost_usd=_safe_float(obj.get("cost_usd") or obj.get("cost")),
            timestamp=str(obj.get("timestamp") or obj.get("date") or "") or None,
        )

    return None


def _parse_jsonl_file(path: Path) -> List[UsageEvent]:
    events: List[UsageEvent] = []
    source = "claude-code" if ".claude" in path.parts else ("codex" if "codex" in str(path).lower() else "jsonl")
    try:
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if not line or not line.startswith("{"):
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                ev = _extract_event_from_json_obj(obj, source)
                if ev and (ev.input_tokens + ev.output_tokens + ev.cache_read_tokens + ev.cache_write_tokens) > 0:
                    events.append(ev)
    except OSError:
        return []
    return events


def _pick_col(row: Dict[str, str], candidates: Tuple[str, ...]) -> Optional[str]:
    lower_map = {k.strip().lower(): v for k, v in row.items() if k is not None}
    for key in candidates:
        if key in lower_map and lower_map[key] != "":
            return lower_map[key]
    return None


def _parse_csv_file(path: Path) -> List[UsageEvent]:
    events: List[UsageEvent] = []
    try:
        with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                if not row:
                    continue
                model = _pick_col(row, ("model", "model_id", "model_name", "snapshot_id", "engine"))
                if not model:
                    continue
                inp = _safe_int(
                    _pick_col(
                        row,
                        (
                            "input_tokens",
                            "prompt_tokens",
                            "n_context_tokens_total",
                            "uncached_input_tokens",
                            "tokens_prompt",
                        ),
                    )
                )
                out = _safe_int(
                    _pick_col(
                        row,
                        (
                            "output_tokens",
                            "completion_tokens",
                            "n_generated_tokens_total",
                            "tokens_completion",
                        ),
                    )
                )
                cache_read = _safe_int(
                    _pick_col(
                        row,
                        (
                            "cache_read_tokens",
                            "cache_read_input_tokens",
                            "cached_tokens",
                            "input_cached_tokens",
                        ),
                    )
                )
                cache_write = _safe_int(
                    _pick_col(
                        row,
                        ("cache_write_tokens", "cache_creation_input_tokens"),
                    )
                )
                cost = _safe_float(_pick_col(row, ("cost_usd", "cost", "total_cost", "usage_usd")))
                ts = _pick_col(row, ("timestamp", "date", "created_at", "start_time"))
                if (inp + out + cache_read + cache_write) > 0 or (cost is not None and cost > 0):
                    events.append(
                        UsageEvent(
                            source=f"csv:{path.name}",
                            model=model.strip(),
                            input_tokens=inp,
                            output_tokens=out,
                            cache_read_tokens=cache_read,
                            cache_write_tokens=cache_write,
                            reported_cost_usd=cost,
                            timestamp=ts,
                        )
                    )
    except OSError:
        return []
    return events


def _discover_log_files(paths: Optional[Sequence[str | Path]]) -> Tuple[List[str], List[Path]]:
    if not paths:
        candidates = [
            Path.home() / ".claude" / "projects",
            Path.home() / ".codex" / "sessions",
        ]
        target_paths = [p for p in candidates if p.exists()]
    else:
        target_paths = [Path(p).expanduser() for p in paths]

    discovered: List[Path] = []
    scanned_labels: List[str] = []
    for p in target_paths:
        scanned_labels.append(str(p))
        if p.is_file():
            if p.suffix.lower() in {".jsonl", ".csv", ".json"}:
                discovered.append(p)
        elif p.is_dir():
            for child in sorted(p.rglob("*")):
                if child.is_file() and child.suffix.lower() in {".jsonl", ".csv"}:
                    discovered.append(child)
    return scanned_labels, discovered


def scan_usage_logs(
    paths: Optional[Iterable[str | Path]] = None,
) -> UsageAuditReport:
    """Scan local JSONL/CSV usage logs and compute spend, cache efficiency, and waste."""
    path_list = list(paths) if paths is not None else None
    scanned_labels, files = _discover_log_files(path_list)

    events: List[UsageEvent] = []
    for f in files:
        if f.suffix.lower() == ".csv":
            events.extend(_parse_csv_file(f))
        else:
            events.extend(_parse_jsonl_file(f))

    grouped: Dict[str, List[UsageEvent]] = {}
    for ev in events:
        grouped.setdefault(ev.model, []).append(ev)

    unknown_models: List[str] = []
    by_model: List[ModelUsageSummary] = []
    by_source: Dict[str, float] = {}

    total_in = total_out = total_cr = total_cw = 0
    total_spend = total_cache_waste = total_overprov_waste = 0.0

    for model_name, evs in grouped.items():
        pricing: Optional[ModelPricing] = get_model_pricing(model_name)
        if pricing is None:
            unknown_models.append(model_name)

        m_in = sum(e.input_tokens for e in evs)
        m_out = sum(e.output_tokens for e in evs)
        m_cr = sum(e.cache_read_tokens for e in evs)
        m_cw = sum(e.cache_write_tokens for e in evs)

        m_cost = 0.0
        m_overprov_waste = 0.0
        m_overprov_turns = 0

        fallback_pricing: Optional[ModelPricing] = None
        if pricing and pricing.recommended_fallback:
            fallback_pricing = get_model_pricing(pricing.recommended_fallback)

        for e in evs:
            if e.reported_cost_usd is not None:
                ev_cost = e.reported_cost_usd
            elif pricing is not None:
                ev_cost = pricing.calculate_cost(
                    e.input_tokens, e.output_tokens, e.cache_read_tokens, e.cache_write_tokens
                )
            else:
                ev_cost = 0.0

            m_cost += ev_cost
            by_source[e.source] = round(by_source.get(e.source, 0.0) + ev_cost, 6)

            if (
                pricing is not None
                and fallback_pricing is not None
                and pricing.tier in {"flagship", "reasoning"}
                and e.output_tokens <= TINY_TURN_OUTPUT_MAX
                and e.input_tokens <= TINY_TURN_INPUT_MAX
            ):
                alt_cost = fallback_pricing.calculate_cost(
                    e.input_tokens, e.output_tokens, e.cache_read_tokens, e.cache_write_tokens
                )
                if ev_cost > alt_cost:
                    m_overprov_waste += ev_cost - alt_cost
                    m_overprov_turns += 1

        prompt_total = m_in + m_cr + m_cw
        cache_hit_ratio = (m_cr / prompt_total) if prompt_total > 0 else 0.0

        m_cache_waste = 0.0
        if pricing is not None and prompt_total >= 5000 and cache_hit_ratio < TARGET_CACHE_HIT_RATE:
            target_cached = int(prompt_total * TARGET_CACHE_HIT_RATE)
            recoverable_tokens = max(0, target_cached - m_cr)
            delta_per_m = max(0.0, pricing.input_per_m - pricing.cache_read_per_m)
            m_cache_waste = (recoverable_tokens / 1_000_000.0) * delta_per_m

        total_in += m_in
        total_out += m_out
        total_cr += m_cr
        total_cw += m_cw
        total_spend += m_cost
        total_cache_waste += m_cache_waste
        total_overprov_waste += m_overprov_waste

        by_model.append(
            ModelUsageSummary(
                model=pricing.model_id if pricing else model_name,
                provider=pricing.provider if pricing else "unknown",
                turns=len(evs),
                input_tokens=m_in,
                output_tokens=m_out,
                cache_read_tokens=m_cr,
                cache_write_tokens=m_cw,
                cache_hit_ratio=round(cache_hit_ratio, 4),
                total_cost_usd=round(m_cost, 4),
                estimated_cache_waste_usd=round(m_cache_waste, 4),
                estimated_overprovisioned_waste_usd=round(m_overprov_waste, 4),
                overprovisioned_turns=m_overprov_turns,
                recommended_fallback=pricing.recommended_fallback if pricing else None,
            )
        )

    by_model.sort(key=lambda m: -m.total_cost_usd)
    grand_prompt = total_in + total_cr + total_cw
    overall_hit = (total_cr / grand_prompt) if grand_prompt > 0 else 0.0

    return UsageAuditReport(
        scanned_paths=scanned_labels,
        files_parsed=len(files),
        total_turns=len(events),
        unknown_models=sorted(set(unknown_models)),
        total_input_tokens=total_in,
        total_output_tokens=total_out,
        total_cache_read_tokens=total_cr,
        total_cache_write_tokens=total_cw,
        overall_cache_hit_ratio=round(overall_hit, 4),
        total_spend_usd=round(total_spend, 4),
        estimated_cache_waste_usd=round(total_cache_waste, 4),
        estimated_overprovisioned_waste_usd=round(total_overprov_waste, 4),
        total_estimated_waste_usd=round(total_cache_waste + total_overprov_waste, 4),
        by_model=by_model,
        by_source={k: round(v, 4) for k, v in sorted(by_source.items(), key=lambda kv: -kv[1])},
    )
