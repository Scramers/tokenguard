import csv
import json
from pathlib import Path
from tokenguard.scanners.usage_logs import scan_usage_logs


def test_parse_claude_codex_and_csv(tmp_path: Path):
    # 1. Claude Code JSONL (low cache hit + tiny Opus turns -> triggers both cache waste & over-provisioned waste)
    claude_dir = tmp_path / ".claude" / "projects" / "demo"
    claude_dir.mkdir(parents=True)
    claude_lines = [
        {
            "type": "assistant",
            "timestamp": "2026-12-18T10:00:00Z",
            "message": {
                "model": "claude-opus-4-5-20251101",
                "usage": {
                    "input_tokens": 3000,
                    "output_tokens": 120,
                    "cache_read_input_tokens": 200,
                    "cache_creation_input_tokens": 500,
                },
            },
        },
        {
            "type": "assistant",
            "timestamp": "2026-12-18T10:05:00Z",
            "message": {
                "model": "claude-opus-4-5-20251101",
                "usage": {
                    "input_tokens": 3500,
                    "output_tokens": 200,
                    "cache_read_input_tokens": 300,
                    "cache_creation_input_tokens": 0,
                },
            },
        },
    ]
    (claude_dir / "session1.jsonl").write_text(
        "\n".join(json.dumps(x) for x in claude_lines), encoding="utf-8"
    )

    # 2. Codex / OpenAI JSONL
    codex_file = tmp_path / "codex_session.jsonl"
    codex_file.write_text(
        json.dumps(
            {
                "model": "gpt-5-codex",
                "usage": {
                    "prompt_tokens": 12000,
                    "completion_tokens": 800,
                    "prompt_tokens_details": {"cached_tokens": 9000},
                },
            }
        ),
        encoding="utf-8",
    )

    # 3. OpenRouter / OpenAI CSV export
    csv_file = tmp_path / "openai_usage.csv"
    with csv_file.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["timestamp", "model", "prompt_tokens", "completion_tokens", "cached_tokens"])
        w.writerow(["2026-12-18", "o3", "2500", "180", "0"])
        w.writerow(["2026-12-18", "deepseek/deepseek-v3", "10000", "2000", "5000"])

    report = scan_usage_logs([tmp_path])
    assert report.files_parsed == 3
    assert report.total_turns == 5
    assert report.total_spend_usd > 0
    assert report.estimated_cache_waste_usd > 0
    assert report.estimated_overprovisioned_waste_usd > 0
    models_found = {m.model for m in report.by_model}
    assert {"claude-opus-4.5", "gpt-5", "o3", "deepseek-v3"}.issubset(models_found)
