"""AnthropicClient against a fake SDK client: request shape, tool_use parsing, error handling.
(No network and no API key needed. A real call is made by scripts/run_detection.py --client anthropic.)"""
from types import SimpleNamespace

import anthropic
import pytest

from specflow_detect.llm_client import AnthropicClient
from specflow_detect.schemas import tool_definition

TOOL = tool_definition("report_findings")


def _request():
    """SDK versions differ: some use httpx, newer ones httpx2. Use whichever the installed SDK uses."""
    try:
        import httpx2 as http
    except ImportError:  # pragma: no cover
        import httpx as http
    return http.Request("POST", "https://api.anthropic.com/v1/messages")


class FakeMessages:
    def __init__(self, behaviour):
        self.behaviour, self.kwargs = behaviour, None

    def create(self, **kwargs):
        self.kwargs = kwargs
        if isinstance(self.behaviour, Exception):
            raise self.behaviour
        return self.behaviour


def make(behaviour, **kw):
    c = AnthropicClient(model="test-model", api_key="test-key", **kw)
    c._client = SimpleNamespace(messages=FakeMessages(behaviour))
    return c


def reply(content, stop="tool_use"):
    return SimpleNamespace(content=content, stop_reason=stop, usage=SimpleNamespace(input_tokens=123, output_tokens=45))


def test_request_uses_forced_tool_choice_system_prompt_and_temperature():
    c = make(reply([SimpleNamespace(type="tool_use", name="report_findings", input={"results": []})]), temperature=0.0)
    out = c.complete("SYSTEM", "USER", TOOL)
    k = c._client.messages.kwargs
    assert k["model"] == "test-model" and k["system"] == "SYSTEM" and k["temperature"] == 0.0
    assert k["messages"] == [{"role": "user", "content": "USER"}]
    assert k["tools"] == [TOOL] and k["tool_choice"] == {"type": "tool", "name": "report_findings"}
    assert out.tool_input == {"results": []} and out.input_tokens == 123 and out.output_tokens == 45 and out.error is None


def test_temperature_none_omits_the_parameter(monkeypatch):
    c = make(reply([SimpleNamespace(type="tool_use", name="report_findings", input={"results": []})]), temperature=None)
    monkeypatch.setenv("SPECFLOW_TEMPERATURE", "none")
    c.temperature = None
    c.complete("S", "U", TOOL)
    assert "temperature" not in c._client.messages.kwargs


def test_text_block_before_tool_use_is_ignored():
    c = make(reply([SimpleNamespace(type="text", text="thinking"), SimpleNamespace(type="tool_use", name="report_findings", input={"results": [1]})]))
    assert c.complete("S", "U", TOOL).tool_input == {"results": [1]}


def test_no_tool_call_is_reported_as_an_error_not_an_exception():
    out = make(reply([SimpleNamespace(type="text", text="sorry")])).complete("S", "U", TOOL)
    assert out.tool_input is None and "did not call the tool" in out.error


def test_api_errors_are_captured_for_the_pipeline_to_retry():
    err = anthropic.APIConnectionError(request=_request())
    out = make(err).complete("S", "U", TOOL)
    assert out.tool_input is None and out.error.startswith("APIConnectionError")


def test_model_comes_from_environment_when_not_given(monkeypatch):
    monkeypatch.setenv("SPECFLOW_MODEL", "env-model")
    assert AnthropicClient(api_key="k").model == "env-model"
