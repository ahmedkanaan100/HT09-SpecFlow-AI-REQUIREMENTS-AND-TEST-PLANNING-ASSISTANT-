import pytest

from specflow_detect.batching import chunk_pairs, chunk_requirements


def reqs(n, size=50):
    return [{"requirement_id": f"R{i}", "text": "x" * size} for i in range(n)]


def test_batches_respect_size_keep_order_and_lose_nothing():
    items = reqs(19)
    batches = chunk_requirements(items, batch_size=8)
    assert [len(b) for b in batches] == [8, 8, 3]
    assert [r["requirement_id"] for b in batches for r in b] == [r["requirement_id"] for r in items]


@pytest.mark.parametrize("size,expected", [(5, [5, 5, 5, 4]), (10, [10, 9]), (1, [1] * 19)])
def test_planned_batch_sizes(size, expected):
    assert [len(b) for b in chunk_requirements(reqs(19), batch_size=size)] == expected


def test_batch_closes_early_on_character_budget():
    batches = chunk_requirements(reqs(10, size=500), batch_size=8, max_chars=1200)
    assert all(sum(len(r["text"]) for r in b) <= 1200 for b in batches) and len(batches) > 2


def test_long_requirement_is_isolated_and_never_truncated():
    items = reqs(2) + [{"requirement_id": "LONG", "text": "y" * 5000}] + reqs(2)
    batches = chunk_requirements(items, batch_size=8, long_chars=4000)
    assert [[r["requirement_id"] for r in b] for b in batches] == [["R0", "R1"], ["LONG"], ["R0", "R1"]]
    assert len(batches[1][0]["text"]) == 5000


def test_empty_input_and_bad_batch_size():
    assert chunk_requirements([], batch_size=8) == []
    with pytest.raises(ValueError):
        chunk_requirements(reqs(3), batch_size=0)


def test_pair_batches_count_both_texts():
    pairs = [{"id_a": f"A{i}", "id_b": f"B{i}", "text_a": "a" * 100, "text_b": "b" * 100} for i in range(13)]
    assert [len(b) for b in chunk_pairs(pairs, batch_size=6)] == [6, 6, 1]
    big = pairs[:1] + [{"id_a": "X", "id_b": "Y", "text_a": "a" * 3000, "text_b": "b" * 3000}] + pairs[1:2]
    assert [len(b) for b in chunk_pairs(big, batch_size=6, long_chars=4000)] == [1, 1, 1]
