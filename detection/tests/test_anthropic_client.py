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
    assert k["model"] == "test-model" and k["system"] == "SYSTEM"
    # temperature is sent only when the installed SDK still accepts it (newer SDKs dropped the parameter)
    assert k.get("temperature") == c.temperature and c.temperature in (0.0, None)
    assert k["messages"] == [{"role": "user", "content": "USER"}]
    assert k["tools"] == [TOOL] and k["tool_choice"] == {"type": "tool", "name": "report_findings"}
    assert out.tool_input == {"results": []} and out.input_tokens == 123 and out.output_tokens == 45 and out.error is None


def test_request_parameters_follow_the_environment(monkeypatch):
    """Workspace id, an omitted temperature and the model name all come from the environment."""
    monkeypatch.setenv("ANTHROPIC_WORKSPACE_ID", "wrkspc_test")
    c = make(reply([SimpleNamespace(type="tool_use", name="report_findings", input={"results": []})]))
    c.complete("S", "U", TOOL)
    if c._workspace_kwarg:
        assert c._client.messages.kwargs["workspace_id"] == "wrkspc_test"
    else:  # older SDKs: sent as a default header on the client instead
        assert "workspace_id" not in c._client.messages.kwargs

    none_temp = make(reply([SimpleNamespace(type="tool_use", name="report_findings", input={"results": []})]),
                     temperature=None)
    monkeypatch.setenv("SPECFLOW_TEMPERATURE", "none")
    none_temp.temperature = None
    none_temp.complete("S", "U", TOOL)
    assert "temperature" not in none_temp._client.messages.kwargs

    monkeypatch.setenv("SPECFLOW_MODEL", "env-model")
    assert AnthropicClient(api_key="k").model == "env-model"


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


class RejectForcedOnce(FakeMessages):
    """Models that reject a forced tool_choice: the first request 400s, the retry uses tool_choice auto."""

    def __init__(self, ok):
        super().__init__(ok)
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if kwargs["tool_choice"]["type"] == "tool":
            body = {"type": "error", "error": {"type": "invalid_request_error",
                                               "message": 'tool_choice: type "tool" and "any" are not supported for this model.'}}
            raise anthropic.BadRequestError("tool_choice not supported", response=_response(400, body), body=body)
        return self.behaviour


def _response(status, body):
    try:
        import httpx2 as http
    except ImportError:  # pragma: no cover
        import httpx as http
    return http.Response(status, json=body, request=_request())


def test_falls_back_to_auto_tool_choice_when_the_model_rejects_forced_tool_use():
    c = make(None)
    fake = RejectForcedOnce(reply([SimpleNamespace(type="tool_use", name="report_findings", input={"results": []})]))
    c._client = SimpleNamespace(messages=fake)
    out = c.complete("SYSTEM", "USER", TOOL)
    assert out.error is None and out.tool_input == {"results": []}
    assert [k["tool_choice"]["type"] for k in fake.calls] == ["tool", "auto"]
    assert "report_findings" in fake.calls[1]["system"] and fake.calls[1]["system"].startswith("SYSTEM")
    c.complete("SYSTEM", "USER", TOOL)                      # remembered: no second rejected request
    assert [k["tool_choice"]["type"] for k in fake.calls] == ["tool", "auto", "auto"]
