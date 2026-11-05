import importlib.util
from pathlib import Path

path = Path(__file__).resolve().parents[1] / 'scripts/evaluate_candidates.py'
spec = importlib.util.spec_from_file_location('candidate_eval', path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def test_candidate_evaluation_counts_known_outcomes():
    rows = [
        dict(case='tp', text_a='Save files', text_b='Save files', duplicate=True),
        dict(case='fp', text_a='Save files', text_b='Save files', duplicate=False),
        dict(case='fn', text_a='abc', text_b='xyz', duplicate=True),
        dict(case='tn', text_a='abc', text_b='xyz', duplicate=False),
    ]
    result = module.evaluate(rows, 0.65)
    assert [result[k] for k in ['TP', 'FP', 'FN', 'TN']] == [1, 1, 1, 1]
    assert result['precision'] == result['recall'] == 0.5
