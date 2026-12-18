"""Fast, calibrated token estimator with optional tiktoken auto-detection.

Zero mandatory third-party dependencies: uses content-aware heuristics calibrated
against cl100k_base / o200k_base across prose, code, JSON schemas, and CJK text.
"""

from __future__ import annotations

import math
import re

_TIKTOKEN_ENC = None
_TIKTOKEN_CHECKED = False


def _get_tiktoken():
    global _TIKTOKEN_ENC, _TIKTOKEN_CHECKED
    if not _TIKTOKEN_CHECKED:
        _TIKTOKEN_CHECKED = True
        try:
            import tiktoken  # type: ignore

            try:
                _TIKTOKEN_ENC = tiktoken.get_encoding("o200k_base")
            except Exception:
                _TIKTOKEN_ENC = tiktoken.get_encoding("cl100k_base")
        except Exception:
            _TIKTOKEN_ENC = None
    return _TIKTOKEN_ENC


_CJK_RE = re.compile(r"[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]")
_PUNCT_RE = re.compile(r"""[{}\[\]():;,."'=<>+\-*/\\|&!@#$%^~\x60?]""")
_WORD_RE = re.compile(r"[A-Za-z0-9_]+")


def estimate_tokens(text: str, content_type: str = "auto", use_tiktoken: bool = True) -> int:
    """Estimate token count for text.

    Args:
        text: Input text string.
        content_type: One of "auto", "prose", "code", "json".
        use_tiktoken: Auto-use tiktoken if installed in the environment.
    """
    if not text:
        return 0

    if use_tiktoken:
        enc = _get_tiktoken()
        if enc is not None:
            return len(enc.encode(text, disallowed_special=()))

    cjk_chars = len(_CJK_RE.findall(text))
    non_cjk = text if cjk_chars == 0 else _CJK_RE.sub(" ", text)

    ctype = content_type.lower()
    if ctype == "auto":
        stripped = text.lstrip()
        if stripped.startswith("{") or stripped.startswith("["):
            ctype = "json"
        else:
            punct_ratio = len(_PUNCT_RE.findall(non_cjk)) / max(1, len(non_cjk))
            ctype = "code" if punct_ratio > 0.08 else "prose"

    if ctype == "json":
        chars_per_token = 3.1
    elif ctype == "code":
        chars_per_token = 3.4
    else:
        chars_per_token = 4.0

    non_cjk_len = len(non_cjk.strip())
    char_est = non_cjk_len / chars_per_token if non_cjk_len else 0.0
    words = len(_WORD_RE.findall(non_cjk))
    puncts = len(_PUNCT_RE.findall(non_cjk))
    struct_est = words * 1.18 + puncts * 0.45

    non_cjk_tokens = (char_est * 0.65 + struct_est * 0.35) if non_cjk_len else 0.0
    cjk_tokens = cjk_chars * 1.15

    return max(1, int(math.ceil(non_cjk_tokens + cjk_tokens)))


def tokenizer_backend(use_tiktoken: bool = True) -> str:
    """Return the active tokenizer backend name."""
    if use_tiktoken and _get_tiktoken() is not None:
        return "tiktoken"
    return "heuristic-calibrated"
