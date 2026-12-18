import json
from pathlib import Path
from tokenguard.scanners.repo_context import scan_mcp_file, scan_repo_context


def test_repo_scan_detects_bloat_duplicates_and_mcp(tmp_path: Path):
    shared_block = (
        "Always run pytest and ruff before committing changes to any Python module. "
        "Ensure every public function has strict typing, docstrings, and zero unhandled exceptions "
        "when parsing user-provided configuration files."
    )
    # Bloated .cursorrules (>2000 tokens)
    cursorrules = shared_block + "\n\n" + ("Follow strict TypeScript and Python architectural invariants across every microservice endpoint. " * 260)
    (tmp_path / ".cursorrules").write_text(cursorrules, encoding="utf-8")

    # CLAUDE.md duplicating shared_block
    (tmp_path / "CLAUDE.md").write_text("# Repo Rules\n\n" + shared_block + "\n\nUse uv for Python.", encoding="utf-8")

    # mcp.json with 1 oversized tool (>1500 tokens) + 1 estimated server
    huge_desc = "Detailed schema field documentation and usage instructions for enterprise query execution. " * 180
    mcp_cfg = {
        "mcpServers": {
            "github-enterprise": {
                "command": "npx",
                "args": ["-y", "@modelcontextprotocol/server-github"],
                "tools": [
                    {
                        "name": "query_everything",
                        "description": huge_desc,
                        "inputSchema": {"type": "object", "properties": {"q": {"type": "string"}}},
                    }
                ],
            },
            "postgres-local": {
                "command": "npx",
                "args": ["-y", "@modelcontextprotocol/server-postgres"],
            },
        }
    }
    (tmp_path / "mcp.json").write_text(json.dumps(mcp_cfg, indent=2), encoding="utf-8")

    report = scan_repo_context(tmp_path, model="claude-sonnet-4.5", turns_per_day=100, team_size=5)
    assert len(report.files) == 3
    assert len(report.mcp_servers) == 2
    assert len(report.duplicates) >= 1
    assert report.total_always_loaded_tokens > 5000
    assert report.monthly_cost_uncached_usd > report.monthly_cost_cached_usd
    assert any(r.category == "instruction_bloat" for r in report.recommendations)
    assert any(r.category == "mcp_schema_bloat" for r in report.recommendations)
    assert any(r.category == "duplicate_rules" for r in report.recommendations)


def test_scan_mcp_file(tmp_path: Path):
    mcp_file = tmp_path / ".mcp.json"
    mcp_file.write_text(
        json.dumps({"mcpServers": {"a": {"command": "node"}, "b": {"command": "python"}}}),
        encoding="utf-8",
    )
    res = scan_mcp_file(mcp_file, model="gpt-5", turns_per_day=50, team_size=2)
    assert res["server_count"] == 2
    assert res["total_estimated_tokens_per_turn"] == 3600
    assert res["monthly_cost_uncached_usd"] > res["monthly_cost_cached_usd"]
