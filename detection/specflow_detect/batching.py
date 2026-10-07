"""Batching strategy (see docs/batching_note.md).

* Pass 1 (single): batches of N requirements in document order (default 8, planned range 5-10).
* Pass 2 (pair): batches of M candidate pairs, each carrying both requirement texts (default 6).
* A batch also closes when it would exceed max_chars.
* A very long requirement/pair is sent alone and is NEVER truncated (truncation would break
  verbatim-quote grounding).
"""
from __future__ import annotations

from typing import Callable, TypeVar

T = TypeVar("T")


def _chunk(items: list[T], cost: Callable[[T], int], batch_size: int, max_chars: int, long_chars: int) -> list[list[T]]:
    if batch_size < 1:
        raise ValueError("batch_size must be >= 1")
    batches: list[list[T]] = []
    current: list[T] = []
    current_chars = 0
    for item in items:
        c = cost(item)
        if c >= long_chars:
            if current:
                batches.append(current)
                current, current_chars = [], 0
            batches.append([item])
            continue
        if current and (len(current) >= batch_size or current_chars + c > max_chars):
            batches.append(current)
            current, current_chars = [], 0
        current.append(item)
        current_chars += c
    if current:
        batches.append(current)
    return batches


def chunk_requirements(reqs: list[dict], batch_size: int = 8, max_chars: int = 12000, long_chars: int = 4000) -> list[list[dict]]:
    return _chunk(reqs, lambda r: len(r["text"]), batch_size, max_chars, long_chars)


def chunk_pairs(pairs: list[dict], batch_size: int = 6, max_chars: int = 12000, long_chars: int = 4000) -> list[list[dict]]:
    return _chunk(pairs, lambda p: len(p["text_a"]) + len(p["text_b"]), batch_size, max_chars, long_chars)
