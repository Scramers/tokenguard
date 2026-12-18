# TokenGuard (`tokenguard`)

[![Live Calculator](https://img.shields.io/badge/Live%20Calculator-GitHub%20Pages-blue)](https://Scramers.github.io/tokenguard/) [![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE) [![Sponsor](https://img.shields.io/badge/Sponsor-GitHub%20Sponsors-ea4aaa)](https://github.com/sponsors/Scramers)

**Stop burning 40–65% of your AI coding budget on hidden MCP schemas, bloated `.cursorrules` / `CLAUDE.md` files, and broken prompt caches.**

`tokenguard` is a **zero-dependency, MIT-licensed** Python CLI & library that audits both sides of your AI coding spend:

1. **Static Repo & MCP Context Bloat Auditor** — Scans `.cursorrules`, `.cursor/rules/*.mdc`, `CLAUDE.md`, `AGENTS.md`, `copilot-instructions.md`, and `mcp.json` / tool JSON schemas to reveal your **always-loaded token tax per turn**, monthly USD burn (with vs. without prompt caching), duplicated rules, and oversized MCP tools (>1,500 tokens each).
2. **Multi-Agent Usage & Cache-Waste Auditor** — Parses local **Claude Code JSONL** (`~/.claude/projects/**/*.jsonl`), **Codex / OpenCode JSONL**, and **OpenAI / Anthropic / OpenRouter CSV exports** to compute real USD spend, cache-hit ratios, cache-miss waste, and over-provisioned flagship turns (e.g. Opus / o3 used on <500-token turns).
3. **CI Budget & Bloat Gate** — Enforce `--fail-on-bloat <tokens>` and `--budget-limit <usd>` in Pull Requests.

---

## Try the Free Online Calculator & Bloat Analyzer (No Login)

Paste your `mcp.json` or `.cursorrules` into our **100% client-side web tool** (zero server uploads, runs locally in your browser):
- **Live Web App:** https://Scramers.github.io/tokenguard/
- **Source (MIT):** https://github.com/Scramers/tokenguard

---

## Quick Start (Zero Dependencies, Python 3.9+)

```bash
pip install tokenguard
# or run directly from source without installing dependencies:
python3 -m tokenguard scan .
```

### 1. Audit your repo's always-loaded AI context & MCP overhead
```bash
tokenguard scan . --model claude-sonnet-4.5 --turns-per-day 80 --team-size 5
```

```text
TokenGuard v0.1.0 — Repo Context & MCP Bloat Audit
Root: /repo | Model: claude-sonnet-4.5 | Tokenizer: heuristic-calibrated

File            Category     Always-On  Static Tok  Runtime Tok  Status
--------------  -----------  ---------  ----------  -----------  ------
mcp.json        mcp_config   yes               420        7,200  WARN
.cursorrules    instruction  yes             3,450        3,450  WARN
CLAUDE.md       instruction  yes             1,120        1,120  OK

Monthly Cost Projection (80 turns/day x 22d x 5 dev = 8,800 turns/mo)
  Always-loaded context / turn : 11,770 tokens
  Without prompt caching       : $310.73 / mo
  With 70% prompt cache hit    : $101.76 / mo (saves $208.97/mo)

Top Optimization Recommendations
  [HIGH] Prune oversized MCP tools in 'github-enterprise' (~$95.04/mo potential savings)
  [HIGH] Trim .cursorrules (3,450 tokens -> ~1,898 tokens) (~$40.97/mo potential savings)
  [MED]  Deduplicate 2 repeated rule block(s) (~$11.88/mo potential savings)
```

### 2. Audit your local Claude Code, Codex, and CSV spend + cache waste
```bash
tokenguard logs                         # auto-discovers ~/.claude/projects & ~/.codex/sessions
tokenguard logs ./openai_usage.csv      # or point to any CSV / JSONL export
tokenguard logs --budget-limit 250.00   # exit code 2 if spend exceeds $250
```

### 3. Inspect a single `mcp.json` file
```bash
tokenguard mcp ~/.cursor/mcp.json --model claude-opus-5.5
```

### 4. View verified Dec 2026 LLM pricing (21 models across 5 providers)
```bash
tokenguard pricing
tokenguard pricing --provider anthropic
```

Override or add custom enterprise rates anytime with `TOKENGUARD_PRICING_FILE=/path/to/custom_pricing.json`.

---

## How TokenGuard Compares

| Capability | `ccusage` / `cctally` | **TokenGuard OSS (MIT)** | **TokenGuard Pro Kit** |
| :--- | :---: | :---: | :---: |
| Local Claude Code / Codex spend tracking | Yes | **Yes** | **Yes** |
| OpenAI / Anthropic / OpenRouter CSV parsing | No | **Yes** | **Yes** |
| Cache-miss & over-provisioned turn waste audit | Partial | **Yes** | **Yes** |
| Static `.cursorrules` / `CLAUDE.md` / `AGENTS.md` audit | No | **Yes** | **Yes** |
| MCP `mcp.json` & tool-schema token bloat audit | No | **Yes** | **Yes** |
| CI `--fail-on-bloat` & `--budget-limit` exit codes | No | **Yes** | **Yes** |
| GitHub Action PR Cost-Diff Bot (auto PR comment) | No | — | **Included** |
| Slack / Discord / Webhook Spend-Spike Alert Daemon | No | — | **Included** |
| Self-Contained Executive HTML Spend Dashboard | No | — | **Included** |
| Prompt & MCP Context Diet Playbook (40–65% cut) | No | — | **Included** |

> **Need automated PR Cost-Gates, Slack/Discord spend-spike alerts, and Executive HTML dashboards?**
> Get the **TokenGuard Pro Kit** ($19 Solo / $49 Team — one-time purchase, self-hosted, zero SaaS lock-in):
> - **Buy the Solo Pro Kit ($19), instant download via PayPal & card:** [Buy Pro Kit — $19 (Instant Download · PayPal & Card)](https://payhip.com/b/K1UtM)
> - **Team ($49) licenses / invoices:** [open a Pro Kit license request issue](https://github.com/Scramers/tokenguard/issues/new?title=TokenGuard%20Pro%20Kit%20license%20request) and we will reply with payment & delivery details.
> Direct payment: Base USDC `0x87c372788808f03E7250a335497EF3236aC949b2` · PayPal `zgj7334@gmail.com`

---

## License

MIT © 2026 TokenGuard Contributors
