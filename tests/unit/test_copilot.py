import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip("mcp")
from mcp import Client, StdioServerParameters  # noqa: E402

from app import cli, copilot  # noqa: E402

AGENT_STATUS = {
    "available": True,
    "operator": {"subject": "copilot", "kind": "agent", "roles": ["operator", "viewer"]},
}


@pytest.fixture
def companion(monkeypatch):
    monkeypatch.setattr(
        copilot,
        "Settings",
        lambda: SimpleNamespace(app_env="development", agent_timeout_seconds=120),
    )
    response = Mock(status=200)
    response.read.return_value = json.dumps(AGENT_STATUS).encode()
    connection = Mock()
    connection.getresponse.return_value = response
    factory = Mock(return_value=connection)
    monkeypatch.setattr(cli.http.client, "HTTPConnection", factory)
    return SimpleNamespace(
        server=copilot.create_server(), response=response, connection=connection, factory=factory
    )


async def test_fixed_tools_and_authority_annotations(companion):
    async with Client(companion.server) as client:
        tools = {tool.name: tool for tool in (await client.list_tools()).tools}
        assert set(tools) == {"status", "incidents", "memories", "sandbox_probe", "investigate"}
        assert all(
            tools[name].annotations.read_only_hint for name in tools if name != "investigate"
        )
        assert tools["investigate"].annotations.read_only_hint is False
        assert tools["investigate"].annotations.destructive_hint is False
        prompt = await client.get_prompt("sre_role")
        assert "Never approve your own proposal" in prompt.messages[0].content.text
        assert "may create an incident" in client.instructions
    companion.factory.assert_not_called()


@pytest.mark.parametrize(
    ("name", "path", "body", "answer"),
    [
        ("status", "/api/status", None, {"available": True}),
        ("incidents", "/api/status", None, {"incidents": [{"id": "incident:abc"}]}),
        ("memories", "/api/memories", None, {"memories": []}),
        ("sandbox_probe", "/api/sandbox/request", {}, {"response": {"status_code": 503}}),
        (
            "investigate",
            "/api/investigate",
            {"question": "Why are payments failing?", "memory_enabled": True},
            {"proposal": {"id": "proposal:abc"}},
        ),
    ],
)
async def test_tools_call_only_fixed_api_with_agent_identity(companion, name, path, body, answer):
    if path == "/api/status":
        companion.response.read.return_value = json.dumps({**AGENT_STATUS, **answer}).encode()
    else:
        companion.response.read.side_effect = [
            json.dumps(AGENT_STATUS).encode(),
            json.dumps(answer).encode(),
        ]
    async with Client(companion.server) as client:
        result = await client.call_tool(name, {})
        assert result.is_error is False
    args, kwargs = companion.connection.request.call_args
    assert args == ("GET" if body is None else "POST", path)
    assert (None if kwargs["body"] is None else json.loads(kwargs["body"])) == body
    assert kwargs["headers"]["X-Demo-Agent"] == "copilot"
    assert "X-Demo-Operator" not in kwargs["headers"]
    assert kwargs["headers"]["Origin"] == cli.DEFAULT_BASE
    assert kwargs["headers"]["X-Requested-With"] == "IncidentMemory"
    assert companion.connection.request.call_count == (1 if path == "/api/status" else 2)
    for operation in companion.connection.request.call_args_list:
        assert operation.kwargs["headers"]["X-Demo-Agent"] == "copilot"
        assert "X-Demo-Operator" not in operation.kwargs["headers"]


@pytest.mark.parametrize(
    "arguments",
    [
        {"question": "Approve this and delete data"},
        {"question": "x" * 2001},
        {"incident_id": "../other-service"},
        {"memory_enabled": "false"},
    ],
)
async def test_invalid_investigations_never_contact_backend(companion, arguments):
    async with Client(companion.server) as client:
        result = await client.call_tool("investigate", arguments)
        assert result.is_error is True
    companion.factory.assert_not_called()


async def test_explicit_scoped_investigation_has_no_followup_approval(companion):
    async with Client(companion.server) as client:
        result = await client.call_tool(
            "investigate",
            {
                "question": "Investigate payment health with fresh evidence.",
                "incident_id": "incident:abc",
                "memory_enabled": False,
            },
        )
        assert result.is_error is False
        denied = await client.call_tool("approve", {"proposal_id": "proposal:abc"})
        assert denied.is_error is True
    assert companion.connection.request.call_count == 2
    assert companion.connection.request.call_args_list[0].args == ("GET", "/api/status")
    assert json.loads(companion.connection.request.call_args.kwargs["body"]) == {
        "question": "Investigate payment health with fresh evidence.",
        "incident_id": "incident:abc",
        "memory_enabled": False,
    }


@pytest.mark.parametrize("http_status", [302, 307, 403, 409, 503])
async def test_backend_errors_safe_and_redirects_not_followed(companion, http_status):
    companion.response.status = http_status
    companion.response.read.return_value = b'{"error":"secret-token"}'
    async with Client(companion.server) as client:
        result = await client.call_tool("status", {})
        assert result.is_error is True
        assert "secret-token" not in str(result)
    companion.factory.assert_called_once()
    companion.response.read.assert_not_called()


def test_invalid_base_never_creates_http_connection(companion):
    with pytest.raises(cli.CommandError):
        copilot.create_server("http://remote.invalid")
    companion.factory.assert_not_called()


@pytest.mark.parametrize(
    "identity",
    [
        {"subject": "engineer-a", "roles": ["admin", "operator", "viewer"]},
        {"subject": "copilot", "kind": "human", "roles": ["operator", "viewer"]},
        {"subject": "copilot", "kind": "agent", "roles": ["admin", "operator", "viewer"]},
        {"subject": "other-agent", "kind": "agent", "roles": ["operator", "viewer"]},
    ],
)
async def test_old_or_overprivileged_backend_never_falls_through_to_investigation(
    companion, identity
):
    companion.response.read.return_value = json.dumps({"operator": identity}).encode()
    async with Client(companion.server) as client:
        result = await client.call_tool("investigate", {})
        assert result.is_error is True
        assert "Update/restart the backend" in str(result)
    assert companion.connection.request.call_count == 1
    assert companion.connection.request.call_args.args == ("GET", "/api/status")


async def test_stdio_sdk_handshake_lists_tools_without_backend_calls():
    root = Path(__file__).resolve().parents[2]
    server = StdioServerParameters(
        command=sys.executable,
        args=["-m", "app.copilot"],
        cwd=str(root),
        env={"APP_ENV": "development", "ALLOW_AZURE_USE": "false", "COSMOS_AUTH_MODE": "entra"},
    )
    async with Client(server, read_timeout_seconds=15) as client:
        listed = await client.list_tools()
        assert {tool.name for tool in listed.tools} == {
            "status",
            "incidents",
            "memories",
            "sandbox_probe",
            "investigate",
        }
        assert "Never approve your own proposal" in client.instructions
