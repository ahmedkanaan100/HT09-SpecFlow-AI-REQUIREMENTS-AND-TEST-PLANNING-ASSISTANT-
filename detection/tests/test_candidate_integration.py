"""Student B: automatic candidates reach pair-mode analysis; no live API calls."""
from conftest import req, entry, tool_out
from specflow_detect.llm_client import ScriptedClient
from specflow_detect.pipeline import Detector
from specflow_detect import constants as C


def test_automatic_candidates_reach_pair_analysis_after_prechecks():
    client = ScriptedClient([
        tool_out(entry("A", []), entry("B", [])),
        tool_out(entry("A", [], related="B")),
    ])
    result = Detector(client).run([
        req("A", "The system shall save files."),
        req("B", "The system shall save files."),
        req("EMPTY", ""),
    ])
    assert result.stats["pairs_total"] == result.stats["pairs_checked"] == 1
    assert result.stats["pairs_error"] == 0
    assert result.stats["requirements_skipped_empty"] == 1
    assert len(client.calls) == 2
    call = result.calls[-1]
    assert call["mode"] == C.MODE_PAIR
    assert "The system shall save files." in call["input"]
    assert any(c["kind"] == "pair" and c["status"] == C.CHECK_CHECKED for c in result.checks)


def test_explicit_empty_candidates_disable_automatic_generation():
    client = ScriptedClient([tool_out(entry("A", []), entry("B", []))])
    result = Detector(client).run([
        req("A", "The system shall save files."),
        req("B", "The system shall save files."),
    ], candidate_pairs=[])
    assert result.stats["pairs_total"] == 0
    assert len(client.calls) == 1
