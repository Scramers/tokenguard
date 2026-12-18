import json
from pathlib import Path
from tokenguard.cli import main


def test_cli_pricing_json(capsys):
    rc = main(["pricing", "--provider", "anthropic", "--json"])
    assert rc == 0
    data = json.loads(capsys.readouterr().out)
    assert len(data["models"]) >= 6


def test_cli_scan_and_fail_on_bloat(tmp_path: Path, capsys):
    (tmp_path / "CLAUDE.md").write_text("Rule line. " * 400, encoding="utf-8")
    rc_ok = main(["scan", str(tmp_path), "--json"])
    assert rc_ok == 0
    out = json.loads(capsys.readouterr().out)
    assert out["total_always_loaded_tokens"] > 500

    rc_fail = main(["scan", str(tmp_path), "--fail-on-bloat", "100", "--no-color"])
    assert rc_fail == 2


def test_cli_logs_budget_limit(tmp_path: Path, capsys):
    log = tmp_path / "usage.jsonl"
    log.write_text(
        json.dumps({"model": "claude-opus-4.5", "input_tokens": 500_000, "output_tokens": 100_000}),
        encoding="utf-8",
    )
    rc = main(["logs", str(log), "--budget-limit", "1.00", "--no-color"])
    assert rc == 2
