"""Step 3 (tokenization): tiktoken for strict context budgeting, bge sub-word tokenizer for
the embedding window (bge-base accepts at most 512 tokens)."""
from __future__ import annotations

from functools import lru_cache

import tiktoken


@lru_cache(maxsize=1)
def _enc():
    return tiktoken.get_encoding("cl100k_base")


@lru_cache(maxsize=1)
def _bge():
    from tokenizers import Tokenizer

    return Tokenizer.from_pretrained("BAAI/bge-base-en-v1.5")


def count_tokens(text: str) -> int:
    return len(_enc().encode(text))


def bge_token_count(text: str) -> int:
    return len(_bge().encode(text).ids)


def tail_tokens(text: str, n: int) -> str:
    """Last ~n tokens of text, snapped forward to a sentence boundary when possible."""
    ids = _enc().encode(text)
    if len(ids) <= n:
        return text
    tail = _enc().decode(ids[-n:])
    for sep in (". ", "\n"):
        i = tail.find(sep)
        if 0 <= i < len(tail) - 10:
            return tail[i + len(sep):].strip()
    return tail.strip()
