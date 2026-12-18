"""TokenGuard CLI: AI coding spend, prompt-cache waste, and MCP context bloat auditor."""

from __future__ import annotations

import argparse
import json
import sys
from typing import List, Optional, Sequence

from . import __version__
from .pricing import PRICING_UPDATED, list_models
from .scanners.repo_context import RepoScanReport, scan_mcp_file, scan_repo_context
from .scanners.usage_logs import UsageAuditReport, scan_usage_logs


class _Colors:
    def __init__(self, enabled: bool) -> None:
        self.enabled = enabled

    def wrap(self, code: str, text: str) -> str:
        return f"\033[{code}m{text}\033[0m" if self.enabled else text

    def bold(self, text: str) -> str:
        return self.wrap("1", text)

    def dim(self, text: str) -> str:
        return self.wrap("2", text)

    def green(self, text: str) -> str:
        return self.wrap("32", text)

    def yellow(self, text: str) -> str:
        return self.wrap("33", text)

    def red(self, text: str) -> str:
        return self.wrap("31", text)

    def cyan(self, text: str) -> str:
        return self.wrap("36", text)


def _format_table(headers: List[str], rows: List[List[str]], right_align: Optional[set] = None) -> str:
    right_align = right_align or set()
    widths = [len(h) for h in headers]
    for row in rows:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(cell))

    def fmt_row(cells: List[str]) -> str:
        parts = []
        for i, cell in enumerate(cells):
            parts.append(cell.rjust(widths[i]) if i in right_align else cell.ljust(widths[i]))
        return "  ".join(parts)

    sep = "  ".join("-" * w for w in widths)
    lines = [fmt_row(headers), sep]
    lines.extend(fmt_row(r) for r in rows)
    return "\n".join(lines)


def _print_repo_report(report: RepoScanReport, c: _Colors) -> None:
    print(c.bold(f"TokenGuard v{__version__} — Repo Context & MCP Bloat Audit"))
    print(c.dim(f"Root: {report.root_path} | Model: {report.model} | Tokenizer: {report.tokenizer}"))
    print()

    if not report.files:
        print(c.green("No AI instruction files or MCP configs detected in this repository."))
        return

    rows = []
    for f in sorted(report.files, key=lambda x: -x.estimated_runtime_tokens):
        status = "WARN" if f.warnings else "OK"
        rows.append([
            f.path,
            f.category,
            "yes" if f.always_loaded else "no",
            f"{f.tokens:,}",
            f"{f.estimated_runtime_tokens:,}",
            status,
        ])

    print(_format_table(
        ["File", "Category", "Always-On", "Static Tok", "Runtime Tok", "Status"],
        rows,
        right_align={3, 4},
    ))
    print()

    print(c.bold("Monthly Cost Projection") + c.dim(
        f" ({report.turns_per_day} turns/day x {report.workdays_per_month}d x {report.team_size} dev = {report.monthly_turns:,} turns/mo)"
    ))
    uncached_s = f"${report.monthly_cost_uncached_usd:,.2f} / mo"
    cached_s = f"${report.monthly_cost_cached_usd:,.2f} / mo"
    print(f"  Always-loaded context / turn : {c.cyan(f'{report.total_always_loaded_tokens:,} tokens')}")
    print(f"  Without prompt caching       : {c.yellow(uncached_s)}")
    print(f"  With {int(report.cache_hit_rate * 100)}% prompt cache hit  : {c.green(cached_s)} (saves ${report.monthly_cache_savings_usd:,.2f}/mo)")

    if report.mcp_servers:
        print()
        print(c.bold(f"MCP Servers Detected ({len(report.mcp_servers)})"))
        mcp_rows = [
            [
                s.name,
                str(s.tool_count) if not s.is_estimated else "est",
                f"{s.estimated_total_tokens:,}",
                str(len(s.oversized_tools)),
                s.source_file,
            ]
            for s in report.mcp_servers
        ]
        print(_format_table(["Server", "Tools", "Est Tok/Turn", "Oversized", "Source"], mcp_rows, right_align={1, 2, 3}))

    if report.recommendations:
        print()
        print(c.bold("Top Optimization Recommendations"))
        for rec in report.recommendations[:6]:
            badge = c.red("[HIGH]") if rec.severity == "high" else c.yellow("[MED] ")
            print(f"  {badge} {rec.title} (~${rec.estimated_monthly_savings_usd:,.2f}/mo potential savings)")
            print(c.dim(f"         {rec.detail}"))


def _print_usage_report(report: UsageAuditReport, c: _Colors) -> None:
    print(c.bold(f"TokenGuard v{__version__} — AI Spend & Cache-Waste Audit"))
    print(c.dim(f"Files parsed: {report.files_parsed} | Total turns: {report.total_turns:,}"))
    print()

    if report.total_turns == 0:
        print(c.yellow("No usage records found in the specified path(s)."))
        return

    rows = []
    for m in report.by_model:
        waste_sum = m.estimated_cache_waste_usd + m.estimated_overprovisioned_waste_usd
        rows.append([
            m.model,
            f"{m.turns:,}",
            f"{m.input_tokens:,}",
            f"{m.cache_read_tokens:,}",
            f"{m.output_tokens:,}",
            f"{m.cache_hit_ratio * 100:.1f}%",
            f"${m.total_cost_usd:,.2f}",
            f"${waste_sum:,.2f}",
        ])

    print(_format_table(
        ["Model", "Turns", "Input Tok", "Cache Read", "Output Tok", "Cache Hit", "Spend", "Est Waste"],
        rows,
        right_align={1, 2, 3, 4, 5, 6, 7},
    ))
    print()
    spend_s = f"${report.total_spend_usd:,.2f}"
    hit_s = f"{report.overall_cache_hit_ratio * 100:.1f}%"
    cw_s = f"${report.estimated_cache_waste_usd:,.2f}"
    op_s = f"${report.estimated_overprovisioned_waste_usd:,.2f}"
    tw_s = f"${report.total_estimated_waste_usd:,.2f}"
    print(f"  Total Spend                  : {c.bold(spend_s)}")
    print(f"  Overall Cache-Hit Ratio      : {c.cyan(hit_s)}")
    print(f"  Est. Cache-Miss Waste        : {c.yellow(cw_s)}")
    print(f"  Est. Over-Provisioned Waste  : {c.yellow(op_s)}")
    print(f"  Total Recoverable Waste      : {c.red(tw_s)}")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tokenguard",
        description="AI coding spend, prompt-cache waste, and MCP context bloat auditor.",
    )
    parser.add_argument("--version", action="version", version=f"tokenguard {__version__}")
    parser.add_argument("--no-color", action="store_true", help="Disable ANSI color output.")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--no-color", action="store_true", default=argparse.SUPPRESS, help="Disable ANSI color output.")

    sub = parser.add_subparsers(dest="command", required=True)

    p_scan = sub.add_parser("scan", parents=[common], help="Audit a repository for AI context & MCP bloat.")
    p_scan.add_argument("path", nargs="?", default=".", help="Repository path to scan (default: .)")
    p_scan.add_argument("--model", default="claude-sonnet-4.5", help="Target model ID for cost projection.")
    p_scan.add_argument("--turns-per-day", type=int, default=80, help="Estimated agent turns per dev per day.")
    p_scan.add_argument("--workdays", type=int, default=22, help="Workdays per month.")
    p_scan.add_argument("--team-size", type=int, default=1, help="Number of developers.")
    p_scan.add_argument("--cache-hit-rate", type=float, default=0.70, help="Expected prompt cache hit ratio (0.0-0.99).")
    p_scan.add_argument("--fail-on-bloat", type=int, default=None, help="Exit 2 if always-loaded tokens exceed threshold.")
    p_scan.add_argument("--budget-limit", type=float, default=None, help="Exit 2 if monthly uncached cost exceeds USD limit.")
    p_scan.add_argument("--json", action="store_true", help="Output structured JSON.")

    p_logs = sub.add_parser("logs", parents=[common], help="Audit local Claude Code / Codex JSONL or provider CSV usage logs.")
    p_logs.add_argument("paths", nargs="*", help="Log file(s) or directory(ies). Defaults to ~/.claude/projects and ~/.codex/sessions.")
    p_logs.add_argument("--budget-limit", type=float, default=None, help="Exit 2 if total spend exceeds USD limit.")
    p_logs.add_argument("--json", action="store_true", help="Output structured JSON.")

    p_mcp = sub.add_parser("mcp", parents=[common], help="Audit a single mcp.json or tool schema JSON file.")
    p_mcp.add_argument("file", help="Path to mcp.json / claude_desktop_config.json / tool schema JSON.")
    p_mcp.add_argument("--model", default="claude-sonnet-4.5", help="Target model ID for cost projection.")
    p_mcp.add_argument("--turns-per-day", type=int, default=80, help="Estimated turns per day.")
    p_mcp.add_argument("--team-size", type=int, default=1, help="Number of developers.")
    p_mcp.add_argument("--fail-on-bloat", type=int, default=None, help="Exit 2 if MCP tokens/turn exceed threshold.")
    p_mcp.add_argument("--json", action="store_true", help="Output structured JSON.")

    p_price = sub.add_parser("pricing", parents=[common], help="List built-in 2026 LLM pricing table (USD per 1M tokens).")
    p_price.add_argument("--provider", default=None, help="Filter by provider (anthropic, openai, google, deepseek, xai).")
    p_price.add_argument("--json", action="store_true", help="Output structured JSON.")

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    use_color = (not args.no_color) and sys.stdout.isatty() and (not getattr(args, "json", False))
    c = _Colors(use_color)

    if args.command == "scan":
        report = scan_repo_context(
            args.path,
            model=args.model,
            turns_per_day=args.turns_per_day,
            workdays_per_month=args.workdays,
            team_size=args.team_size,
            cache_hit_rate=args.cache_hit_rate,
        )
        if args.json:
            print(json.dumps(report.to_dict(), indent=2))
        else:
            _print_repo_report(report, c)

        if args.fail_on_bloat is not None and report.total_always_loaded_tokens > args.fail_on_bloat:
            if not args.json:
                print(c.red(f"\nFAIL: Always-loaded tokens ({report.total_always_loaded_tokens:,}) exceeded --fail-on-bloat ({args.fail_on_bloat:,})."))
            return 2
        if args.budget_limit is not None and report.monthly_cost_uncached_usd > args.budget_limit:
            if not args.json:
                print(c.red(f"\nFAIL: Monthly uncached projection (${report.monthly_cost_uncached_usd:,.2f}) exceeded --budget-limit (${args.budget_limit:,.2f})."))
            return 2
        return 0

    if args.command == "logs":
        report = scan_usage_logs(args.paths or None)
        if args.json:
            print(json.dumps(report.to_dict(), indent=2))
        else:
            _print_usage_report(report, c)
        if args.budget_limit is not None and report.total_spend_usd > args.budget_limit:
            if not args.json:
                print(c.red(f"\nFAIL: Total spend (${report.total_spend_usd:,.2f}) exceeded --budget-limit (${args.budget_limit:,.2f})."))
            return 2
        return 0

    if args.command == "mcp":
        res = scan_mcp_file(
            args.file,
            model=args.model,
            turns_per_day=args.turns_per_day,
            team_size=args.team_size,
        )
        if args.json:
            print(json.dumps(res, indent=2))
        else:
            print(c.bold(f"TokenGuard v{__version__} — MCP Bloat Audit"))
            print(c.dim(f"File: {res['file']} | Model: {res['model']}"))
            print()
            rows = [
                [s["name"], str(s["tool_count"]) if not s["is_estimated"] else "est", f"{s['estimated_total_tokens']:,}", str(len(s["oversized_tools"]))]
                for s in res["servers"]
            ]
            print(_format_table(["Server", "Tools", "Est Tok/Turn", "Oversized Tools"], rows, right_align={1, 2, 3}))
            print()
            tok_s = f"{res['total_estimated_tokens_per_turn']:,} tokens"
            u_s = f"${res['monthly_cost_uncached_usd']:,.2f} / mo"
            c_s = f"${res['monthly_cost_cached_usd']:,.2f} / mo"
            print(f"  Total MCP overhead / turn : {c.cyan(tok_s)}")
            print(f"  Monthly cost (uncached)   : {c.yellow(u_s)}")
            print(f"  Monthly cost (70% cache)  : {c.green(c_s)}")
        if args.fail_on_bloat is not None and res["total_estimated_tokens_per_turn"] > args.fail_on_bloat:
            return 2
        return 0

    if args.command == "pricing":
        models = list_models(provider=args.provider)
        if args.json:
            print(json.dumps({"updated": PRICING_UPDATED, "models": [m.to_dict() for m in models]}, indent=2))
        else:
            print(c.bold(f"TokenGuard Pricing Registry (Verified {PRICING_UPDATED}, USD per 1M tokens)"))
            print()
            rows = [
                [
                    m.model_id,
                    m.provider,
                    f"${m.input_per_m:.2f}",
                    f"${m.output_per_m:.2f}",
                    f"${m.cache_read_per_m:.3f}",
                    f"${m.cache_write_per_m:.3f}",
                    f"{m.context_window // 1000:,}K",
                ]
                for m in models
            ]
            print(_format_table(["Model", "Provider", "Input", "Output", "Cache Read", "Cache Write", "Context"], rows, right_align={2, 3, 4, 5, 6}))
        return 0

    return 1
