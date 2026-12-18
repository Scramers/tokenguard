from tokenguard.tokenizer import estimate_tokens, tokenizer_backend


def test_empty_string():
    assert estimate_tokens("") == 0


def test_prose_vs_json_vs_code():
    prose = "Write clean, well-tested Python code with type annotations and clear docstrings. " * 20
    code = "def compute_delta(items: list[dict[str, float]]) -> float:\n    return sum(x['v'] for x in items)\n" * 10
    js = '{"name":"search_issues","description":"Search repository issues","inputSchema":{"type":"object","properties":{"query":{"type":"string"}}}}' * 5

    t_prose = estimate_tokens(prose, content_type="prose", use_tiktoken=False)
    t_code = estimate_tokens(code, content_type="code", use_tiktoken=False)
    t_json = estimate_tokens(js, content_type="json", use_tiktoken=False)

    assert 200 <= t_prose <= 500
    assert 150 <= t_code <= 450
    assert 150 <= t_json <= 400


def test_cjk_text():
    text = "请遵循团队代码规范，不要在生产环境输出敏感日志。"
    tokens = estimate_tokens(text, use_tiktoken=False)
    assert tokens >= len(text)


def test_backend_name():
    assert tokenizer_backend(use_tiktoken=False) == "heuristic-calibrated"
