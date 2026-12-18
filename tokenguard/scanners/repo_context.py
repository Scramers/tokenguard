"""Repository AI-context & MCP tool-schema bloat scanner.

Detects always-loaded system instruction files (.cursorrules, CLAUDE.md, AGENTS.md, etc.)
and MCP configuration / tool JSON schemas, calculates per-turn token overhead, projects
monthly USD burn (with vs. without prompt caching), detects duplicate instructions, and
produces concrete dollar-saving recommendations.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from ..pricing import ModelPricing, get_model_pricing
from ..tokenizer import estimate_tokens, tokenizer_backend

SKIP_DIRS: Set[str] = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    "dist",
    "build",
    ".next",
    "target",
    ".tox",
    ".mypy_cache",
    ".pytest_cache",
}

EXACT_INSTRUCTION_NAMES: Set[str] = {
    ".cursorrules",
    "claude.md",
    "claude.local.md",
    "agents.md",
    "copilot-instructions.md",
    ".windsurfrules",
    ".clinerules",
}

EXACT_MCP_NAMES: Set[str] = {
    "mcp.json",
    ".mcp.json",
    "claude_desktop_config.json",
}

DEFAULT_MCP_SERVER_ESTIMATED_TOKENS = 1800
OVERSIZED_INSTRUCTION_TOKENS = 2000
OVERSIZED_MCP_TOOL_TOKENS = 1500


@dataclass
class ContextFileFinding:
    path: str
    category: str  # "instruction" | "mcp_config" | "mcp_schema" | "prompt_template"
    always_loaded: bool
    bytes_size: int
    tokens: int
    estimated_runtime_tokens: int
    warnings: List[str] = field(default_factory=list)


@dataclass
class McpServerAudit:
    name: str
    source_file: str
    tool_count: int
    schema_tokens: int
    estimated_total_tokens: int
    is_estimated: bool
    oversized_tools: List[Dict[str, Any]] = field(default_factory=list)


@dataclass
class DuplicateBlock:
    snippet: str
    tokens: int
    files: List[str]


@dataclass
class Recommendation:
    severity: str  # "high" | "medium" | "low"
    category: str
    title: str
    detail: str
    estimated_monthly_savings_usd: float


@dataclass
class RepoScanReport:
    root_path: str
    model: str
    tokenizer: str
    turns_per_day: int
    workdays_per_month: int
    team_size: int
    cache_hit_rate: float
    files: List[ContextFileFinding]
    mcp_servers: List[McpServerAudit]
    duplicates: List[DuplicateBlock]
    total_static_tokens: int
    total_always_loaded_tokens: int
    monthly_turns: int
    monthly_cost_uncached_usd: float
    monthly_cost_cached_usd: float
    monthly_cache_savings_usd: float
    recommendations: List[Recommendation]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _is_context_file(rel_path: Path) -> Optional[Tuple[str, bool]]:
    """Classify a relative path as an AI context file -> (category, always_loaded) or None."""
    name_lower = rel_path.name.lower()
    parts_lower = [p.lower() for p in rel_path.parts]

    if name_lower in EXACT_MCP_NAMES:
        return ("mcp_config", True)

    if name_lower in EXACT_INSTRUCTION_NAMES:
        return ("instruction", True)

    if ".cursor" in parts_lower and "rules" in parts_lower and rel_path.suffix.lower() in {".mdc", ".md"}:
        return ("instruction", True)

    if ".github" in parts_lower and name_lower == "copilot-instructions.md":
        return ("instruction", True)

    if "mcp" in name_lower and rel_path.suffix.lower() == ".json" and ("tool" in name_lower or "schema" in name_lower):
        return ("mcp_schema", True)

    if "prompts" in parts_lower and rel_path.suffix.lower() in {".md", ".txt", ".json", ".yaml", ".yml"}:
        return ("prompt_template", False)

    return None


def _project_monthly_input_cost(
    tokens_per_turn: int,
    pricing: ModelPricing,
    monthly_turns: int,
    cache_hit_rate: float,
) -> Tuple[float, float]:
    """Return (uncached_usd, cached_usd) for always-loaded context tokens."""
    if tokens_per_turn <= 0 or monthly_turns <= 0:
        return (0.0, 0.0)

    total_tokens = tokens_per_turn * monthly_turns
    uncached_usd = (total_tokens / 1_000_000.0) * pricing.input_per_m

    hit_rate = max(0.0, min(0.99, cache_hit_rate))
    cached_read_tokens = int(total_tokens * hit_rate)
    cache_write_tokens = int(total_tokens * min(1.0 - hit_rate, 0.10))
    uncached_remainder = max(0, total_tokens - cached_read_tokens - cache_write_tokens)

    cached_usd = pricing.calculate_cost(
        input_tokens=uncached_remainder,
        output_tokens=0,
        cache_read_tokens=cached_read_tokens,
        cache_write_tokens=cache_write_tokens,
    )
    return (round(uncached_usd, 4), round(cached_usd, 4))


def _audit_mcp_json_data(data: Any, source_label: str) -> List[McpServerAudit]:
    """Inspect mcp.json / claude_desktop_config.json / standalone tool schema JSON."""
    audits: List[McpServerAudit] = []
    if not isinstance(data, dict):
        return audits

    servers_map = data.get("mcpServers") or data.get("servers")
    if isinstance(servers_map, dict):
        for server_name, cfg in servers_map.items():
            if not isinstance(cfg, dict):
                continue
            tools = cfg.get("tools")
            if isinstance(tools, list) and tools:
                tool_tokens = 0
                oversized: List[Dict[str, Any]] = []
                for idx, tool in enumerate(tools):
                    t_str = json.dumps(tool, ensure_ascii=False)
                    t_tok = estimate_tokens(t_str, content_type="json")
                    tool_tokens += t_tok
                    t_name = tool.get("name", f"tool_{idx}") if isinstance(tool, dict) else f"tool_{idx}"
                    if t_tok >= OVERSIZED_MCP_TOOL_TOKENS:
                        oversized.append({"name": t_name, "tokens": t_tok})
                audits.append(
                    McpServerAudit(
                        name=str(server_name),
                        source_file=source_label,
                        tool_count=len(tools),
                        schema_tokens=tool_tokens,
                        estimated_total_tokens=tool_tokens,
                        is_estimated=False,
                        oversized_tools=oversized,
                    )
                )
            else:
                raw_cfg_tok = estimate_tokens(json.dumps(cfg, ensure_ascii=False), content_type="json")
                est_runtime = max(raw_cfg_tok, DEFAULT_MCP_SERVER_ESTIMATED_TOKENS)
                audits.append(
                    McpServerAudit(
                        name=str(server_name),
                        source_file=source_label,
                        tool_count=0,
                        schema_tokens=raw_cfg_tok,
                        estimated_total_tokens=est_runtime,
                        is_estimated=True,
                        oversized_tools=[],
                    )
                )

    top_tools = data.get("tools")
    if isinstance(top_tools, list) and top_tools:
        tool_tokens = 0
        oversized = []
        for idx, tool in enumerate(top_tools):
            t_str = json.dumps(tool, ensure_ascii=False)
            t_tok = estimate_tokens(t_str, content_type="json")
            tool_tokens += t_tok
            t_name = tool.get("name", f"tool_{idx}") if isinstance(tool, dict) else f"tool_{idx}"
            if t_tok >= OVERSIZED_MCP_TOOL_TOKENS:
                oversized.append({"name": t_name, "tokens": t_tok})
        audits.append(
            McpServerAudit(
                name=Path(source_label).stem,
                source_file=source_label,
                tool_count=len(top_tools),
                schema_tokens=tool_tokens,
                estimated_total_tokens=tool_tokens,
                is_estimated=False,
                oversized_tools=oversized,
            )
        )

    return audits


def _detect_duplicates(instruction_texts: Dict[str, str]) -> List[DuplicateBlock]:
    """Find duplicated instruction paragraphs across multiple context files."""
    if len(instruction_texts) < 2:
        return []

    block_map: Dict[str, Tuple[str, Set[str]]] = {}
    for rel_path, content in instruction_texts.items():
        paragraphs = [p.strip() for p in content.split("\n\n") if len(p.strip()) >= 80]
        for para in paragraphs:
            normalized = " ".join(para.lower().split())
            digest = hashlib.sha1(normalized.encode("utf-8")).hexdigest()
            if digest not in block_map:
                block_map[digest] = (para, {rel_path})
            else:
                block_map[digest][1].add(rel_path)

    duplicates: List[DuplicateBlock] = []
    for para, files in block_map.values():
        if len(files) >= 2:
            toks = estimate_tokens(para, content_type="prose")
            if toks >= 20:
                snippet = para.replace("\n", " ")[:100] + ("..." if len(para) > 100 else "")
                duplicates.append(
                    DuplicateBlock(snippet=snippet, tokens=toks, files=sorted(files))
                )
    return sorted(duplicates, key=lambda d: -d.tokens)


def scan_mcp_file(
    mcp_path: str | Path,
    model: str = "claude-sonnet-4.5",
    turns_per_day: int = 80,
    workdays_per_month: int = 22,
    team_size: int = 1,
    cache_hit_rate: float = 0.70,
) -> Dict[str, Any]:
    """Audit a single MCP configuration or tool-schema JSON file."""
    path = Path(mcp_path)
    pricing = get_model_pricing(model) or get_model_pricing("claude-sonnet-4.5")
    assert pricing is not None

    raw = path.read_text(encoding="utf-8", errors="replace")
    data = json.loads(raw)
    audits = _audit_mcp_json_data(data, str(path))
    total_tokens = sum(a.estimated_total_tokens for a in audits)
    monthly_turns = max(1, turns_per_day * workdays_per_month * team_size)
    uncached, cached = _project_monthly_input_cost(total_tokens, pricing, monthly_turns, cache_hit_rate)

    return {
        "file": str(path),
        "model": pricing.model_id,
        "tokenizer": tokenizer_backend(),
        "servers": [asdict(a) for a in audits],
        "server_count": len(audits),
        "total_estimated_tokens_per_turn": total_tokens,
        "monthly_turns": monthly_turns,
        "monthly_cost_uncached_usd": uncached,
        "monthly_cost_cached_usd": cached,
        "oversized_servers": [a.name for a in audits if a.estimated_total_tokens >= OVERSIZED_MCP_TOOL_TOKENS],
    }


def scan_repo_context(
    root: str | Path,
    model: str = "claude-sonnet-4.5",
    turns_per_day: int = 80,
    workdays_per_month: int = 22,
    team_size: int = 1,
    cache_hit_rate: float = 0.70,
) -> RepoScanReport:
    """Scan a repository for AI context files and MCP tool schemas."""
    root_path = Path(root).resolve()
    pricing = get_model_pricing(model) or get_model_pricing("claude-sonnet-4.5")
    assert pricing is not None

    findings: List[ContextFileFinding] = []
    mcp_servers: List[McpServerAudit] = []
    instruction_texts: Dict[str, str] = {}

    if root_path.is_file():
        candidates = [root_path]
        base_dir = root_path.parent
    else:
        base_dir = root_path
        candidates = []
        for path in sorted(root_path.rglob("*")):
            if any(part in SKIP_DIRS for part in path.relative_to(root_path).parts):
                continue
            if path.is_file():
                candidates.append(path)

    for file_path in candidates:
        rel = file_path.relative_to(base_dir)
        classified = _is_context_file(rel)
        if classified is None and not root_path.is_file():
            continue
        category, always_loaded = classified if classified else ("instruction", True)

        try:
            text = file_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue

        ctype = "json" if file_path.suffix.lower() == ".json" else "prose"
        static_tokens = estimate_tokens(text, content_type=ctype)
        runtime_tokens = static_tokens
        warnings: List[str] = []

        if category in {"mcp_config", "mcp_schema"}:
            try:
                parsed = json.loads(text)
                audits = _audit_mcp_json_data(parsed, str(rel))
                mcp_servers.extend(audits)
                if audits:
                    runtime_tokens = sum(a.estimated_total_tokens for a in audits)
                    if any(a.is_estimated for a in audits):
                        warnings.append(
                            f"Includes {sum(1 for a in audits if a.is_estimated)} MCP server(s) with estimated runtime tool schema overhead (~{DEFAULT_MCP_SERVER_ESTIMATED_TOKENS} tok/server)"
                        )
                    oversized_count = sum(len(a.oversized_tools) for a in audits)
                    if oversized_count:
                        warnings.append(f"{oversized_count} oversized MCP tool schema(s) (>{OVERSIZED_MCP_TOOL_TOKENS} tokens each)")
            except json.JSONDecodeError:
                warnings.append("Invalid JSON — unable to parse MCP server/tool definitions")
        elif category == "instruction":
            instruction_texts[str(rel)] = text
            if static_tokens >= OVERSIZED_INSTRUCTION_TOKENS:
                warnings.append(
                    f"Bloated always-loaded instruction file ({static_tokens:,} tokens > {OVERSIZED_INSTRUCTION_TOKENS:,} recommended limit)"
                )

        findings.append(
            ContextFileFinding(
                path=str(rel),
                category=category,
                always_loaded=always_loaded,
                bytes_size=len(text.encode("utf-8")),
                tokens=static_tokens,
                estimated_runtime_tokens=runtime_tokens,
                warnings=warnings,
            )
        )

    duplicates = _detect_duplicates(instruction_texts)
    total_static = sum(f.tokens for f in findings)
    total_always_loaded = sum(f.estimated_runtime_tokens for f in findings if f.always_loaded)

    monthly_turns = max(1, turns_per_day * workdays_per_month * team_size)
    uncached_usd, cached_usd = _project_monthly_input_cost(
        total_always_loaded, pricing, monthly_turns, cache_hit_rate
    )

    recommendations: List[Recommendation] = []
    for f in findings:
        if f.category == "instruction" and f.tokens >= OVERSIZED_INSTRUCTION_TOKENS:
            trimmable = int(f.tokens * 0.45)
            save_uncached, _ = _project_monthly_input_cost(trimmable, pricing, monthly_turns, 0.0)
            recommendations.append(
                Recommendation(
                    severity="high",
                    category="instruction_bloat",
                    title=f"Trim {f.path} ({f.tokens:,} tokens -> ~{f.tokens - trimmable:,} tokens)",
                    detail="Move verbose code examples and rarely-used checklists out of always-loaded rules into on-demand docs or path-scoped .mdc rules.",
                    estimated_monthly_savings_usd=round(save_uncached, 2),
                )
            )

    for srv in mcp_servers:
        if srv.oversized_tools:
            over_toks = sum(t["tokens"] for t in srv.oversized_tools)
            save_uncached, _ = _project_monthly_input_cost(int(over_toks * 0.6), pricing, monthly_turns, 0.0)
            tool_names = ", ".join(t["name"] for t in srv.oversized_tools[:3])
            recommendations.append(
                Recommendation(
                    severity="high",
                    category="mcp_schema_bloat",
                    title=f"Prune oversized MCP tools in '{srv.name}' ({tool_names})",
                    detail=f"{len(srv.oversized_tools)} tool schema(s) exceed {OVERSIZED_MCP_TOOL_TOKENS:,} tokens each. Shorten descriptions, remove redundant enum examples, or lazy-load tools.",
                    estimated_monthly_savings_usd=round(save_uncached, 2),
                )
            )
    if len(mcp_servers) >= 5:
        extra_servers = len(mcp_servers) - 3
        est_savable = extra_servers * DEFAULT_MCP_SERVER_ESTIMATED_TOKENS
        save_uncached, _ = _project_monthly_input_cost(est_savable, pricing, monthly_turns, 0.0)
        recommendations.append(
            Recommendation(
                severity="medium",
                category="mcp_server_count",
                title=f"Disable unused MCP servers ({len(mcp_servers)} active globally)",
                detail="Every enabled MCP server injects its full tool JSON schema into every prompt turn. Scope servers per project or disable rarely used servers.",
                estimated_monthly_savings_usd=round(save_uncached, 2),
            )
        )

    if duplicates:
        dup_tokens = sum(d.tokens * (len(d.files) - 1) for d in duplicates)
        save_uncached, _ = _project_monthly_input_cost(dup_tokens, pricing, monthly_turns, 0.0)
        recommendations.append(
            Recommendation(
                severity="medium",
                category="duplicate_rules",
                title=f"Deduplicate {len(duplicates)} repeated rule block(s) ({dup_tokens:,} wasted tokens/turn)",
                detail="Consolidate shared coding conventions into one canonical AGENTS.md / CLAUDE.md and reference it rather than copying across .cursorrules and CLAUDE.md.",
                estimated_monthly_savings_usd=round(save_uncached, 2),
            )
        )

    if total_always_loaded >= 1500 and (uncached_usd - cached_usd) >= 5.0:
        savings = uncached_usd - cached_usd
        recommendations.append(
            Recommendation(
                severity="medium",
                category="prompt_caching",
                title=f"Verify prompt caching is active ({int(cache_hit_rate * 100)}% hit rate saves ~${savings:,.2f}/mo)",
                detail="Keep static system instructions and MCP tool definitions at the top of the prompt prefix and avoid injecting dynamic timestamps before them.",
                estimated_monthly_savings_usd=round(savings, 2),
            )
        )

    return RepoScanReport(
        root_path=str(root_path),
        model=pricing.model_id,
        tokenizer=tokenizer_backend(),
        turns_per_day=turns_per_day,
        workdays_per_month=workdays_per_month,
        team_size=team_size,
        cache_hit_rate=cache_hit_rate,
        files=findings,
        mcp_servers=mcp_servers,
        duplicates=duplicates,
        total_static_tokens=total_static,
        total_always_loaded_tokens=total_always_loaded,
        monthly_turns=monthly_turns,
        monthly_cost_uncached_usd=uncached_usd,
        monthly_cost_cached_usd=cached_usd,
        monthly_cache_savings_usd=round(max(0.0, uncached_usd - cached_usd), 4),
        recommendations=sorted(recommendations, key=lambda r: -r.estimated_monthly_savings_usd),
    )
