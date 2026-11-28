import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app import cli


@pytest.fixture
def backend(monkeypatch):
    settings = SimpleNamespace(
        app_env="development",
        local_operator_id="engineer-a",
        agent_timeout_seconds=120,
        app_host="127.0.0.1",
        app_port=8000,
    )
    monkeypatch.setattr(cli, "Settings", lambda: settings)
    response = Mock(status=200)
    response.read.return_value = b'{"available":true}'
    connection = Mock()
    connection.getresponse.return_value = response
    factory = Mock(return_value=connection)
    monkeypatch.setattr(cli.http.client, "HTTPConnection", factory)
    return SimpleNamespace(
        settings=settings, response=response, connection=connection, factory=factory
    )


def test_status_readonly_json_and_default_identity(backend, capsys):
    assert cli.main(["status"]) == 0
    assert json.loads(capsys.readouterr().out) == {"available": True}
    backend.factory.assert_called_once_with("127.0.0.1", 8000, timeout=150)
    args, kwargs = backend.connection.request.call_args
    assert args == ("GET", "/api/status")
    assert kwargs["body"] is None
    assert kwargs["headers"]["X-Demo-Operator"] == "engineer-a"
    backend.connection.close.assert_called_once()


def test_incidents_projects_only_existing_durable_inbox(backend, capsys):
    incidents = [{"id": "incident:abc", "status": "open", "business_context": {"revision": 2}}]
    backend.response.read.return_value = json.dumps(
        {"incidents": incidents, "proposals": [{"id": "proposal:private"}]}
    ).encode()
    assert cli.main(["incidents"]) == 0
    assert json.loads(capsys.readouterr().out) == incidents
    assert backend.connection.request.call_count == 1
    assert backend.connection.request.call_args.args == ("GET", "/api/status")
    assert backend.connection.request.call_args.kwargs["body"] is None


def test_unavailable_incident_inbox_is_not_invented(backend, capsys):
    assert cli.main(["incidents"]) == 1
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize(
    ("arguments", "path", "body"),
    [
        (
            ["mode", "guarded", "--expected-version", "20"],
            "/api/mode",
            {"mode": "guarded", "expected_version": 20},
        ),
        (
            [
                "mode",
                "autonomous",
                "--expected-version",
                "20",
                "--expires-at",
                "2027-01-01T00:00:00Z",
                "--max-actions",
                "2",
            ],
            "/api/mode",
            {
                "mode": "autonomous",
                "expected_version": 20,
                "policy": {"expires_at": "2027-01-01T00:00:00Z", "max_actions": 2},
            },
        ),
        (["scenario", "healthy"], "/api/scenario", {"scenario": "healthy"}),
        (["scenario", "black_friday"], "/api/scenario", {"scenario": "black_friday"}),
        (["scenario", "node_pressure"], "/api/scenario", {"scenario": "node_pressure"}),
        (["scenario", "bad_rollout"], "/api/scenario", {"scenario": "bad_rollout"}),
        (["scenario", "checkout_bug"], "/api/scenario", {"scenario": "checkout_bug"}),
        (["scenario", "firewall_block"], "/api/scenario", {"scenario": "firewall_block"}),
        (["sandbox", "init", "--consent"], "/api/sandbox/bootstrap", {"consent": True}),
        (["sandbox", "probe"], "/api/sandbox/request", {}),
        (
            [
                "context",
                "incident:abc",
                "--note",
                "  Black Friday campaign; coordinate any customer-impacting changes.  ",
                "--expected-revision",
                "0",
            ],
            "/api/incidents/incident:abc/context",
            {
                "note": "Black Friday campaign; coordinate any customer-impacting changes.",
                "expected_revision": 0,
            },
        ),
        (
            ["investigate"],
            "/api/investigate",
            {"question": "Why are payments failing?", "memory_enabled": True},
        ),
        (
            ["investigate", "--incident-id", "incident:abc", "--without-memory"],
            "/api/investigate",
            {
                "question": "Why are payments failing?",
                "incident_id": "incident:abc",
                "memory_enabled": False,
            },
        ),
        (
            ["approve", "proposal:abc", "--digest", "a" * 64],
            "/api/proposals/proposal:abc/approve",
            {"digest": "a" * 64},
        ),
        (
            ["reject", "proposal:abc", "--digest", "b" * 64],
            "/api/proposals/proposal:abc/reject",
            {"digest": "b" * 64},
        ),
    ],
)
def test_mutations_use_same_boundary(backend, arguments, path, body):
    assert cli.main(["--operator", "engineer-b", *arguments]) == 0
    args, kwargs = backend.connection.request.call_args
    assert args == ("POST", path)
    assert json.loads(kwargs["body"]) == body
    assert kwargs["headers"] == {
        "Host": "127.0.0.1:8000",
        "Origin": cli.DEFAULT_BASE,
        "X-Requested-With": "IncidentMemory",
        "X-Demo-Operator": "engineer-b",
        "Accept": "application/json",
        "Content-Type": "application/json",
    }
    assert backend.connection.request.call_count == 1


def test_policy_patch_retains_expiration_not_versions_or_budgets(backend):
    backend.response.read.side_effect = [
        json.dumps(
            {
                "control": {
                    "version": 99,
                    "attempts": 3,
                    "actions": 10,
                    "policy": {"expires_at": "2026-01-01T00:00:00Z", "max_actions": 10},
                }
            }
        ).encode(),
        b'{"mode":"autonomous"}',
    ]
    assert (
        cli.main(["mode", "autonomous", "--expected-version", "20", "--cooldown-seconds", "60"])
        == 0
    )
    calls = backend.connection.request.call_args_list
    assert calls[0].args == ("GET", "/api/status")
    assert json.loads(calls[1].kwargs["body"]) == {
        "mode": "autonomous",
        "expected_version": 20,
        "policy": {"expires_at": "2026-01-01T00:00:00Z", "cooldown_seconds": 60},
    }


@pytest.mark.parametrize(
    "base",
    [
        "https://127.0.0.1:8000",
        "http://example.com",
        "http://10.0.0.1",
        "http://127.0.0.1.example.com",
        "http://user:secret@127.0.0.1",
        "http://127.0.0.1?token=secret",
        "http://127.0.0.1#secret",
        "http://127.0.0.1?",
        "http://127.0.0.1#",
        "http://127.0.0.1/api",
        "http://127.0.0.1:0",
        "http://127.0.0.1:99999",
        "http://127.0.0.1\n",
    ],
)
def test_unsafe_origins_never_contact_http(backend, base, capsys):
    assert cli.main(["--base-url", base, "status"]) == 1
    backend.factory.assert_not_called()
    output = capsys.readouterr()
    assert output.out == ""
    assert "secret" not in output.err
    assert json.loads(output.err)["error"]


@pytest.mark.parametrize("status", [302, 307, 403, 409, 422, 503])
def test_http_errors_and_redirects_fail_closed(backend, capsys, status):
    backend.response.status = status
    backend.response.read.return_value = b'{"error":"secret-token"}'
    assert cli.main(["status"]) == 1
    assert backend.factory.call_count == 1
    assert backend.connection.request.call_count == 1
    backend.response.read.assert_not_called()
    output = capsys.readouterr()
    assert output.out == ""
    assert f"HTTP {status}" in json.loads(output.err)["error"]
    assert "secret-token" not in output.err


@pytest.mark.parametrize(
    "arguments",
    [
        ["approve", "proposal:abc"],
        ["reject", "proposal:abc", "--digest", "A" * 64],
        ["approve", "../abc", "--digest", "a" * 64],
        ["mode", "paused"],
        ["mode", "guarded", "--expected-version", "0"],
        ["mode", "autonomous", "--expected-version", "1", "--max-actions", "11"],
        ["mode", "autonomous", "--expected-version", "1", "--max-attempts", "4"],
        ["mode", "autonomous", "--expected-version", "1", "--cooldown-seconds", "29"],
        ["mode", "autonomous", "--expected-version", "1", "--expires-at", "2027-01-01"],
        ["scenario", "unknown"],
        ["scenario", "queue_backlog"],
        ["context", "incident:abc", "--note", "Black Friday"],
        ["context", "incident:abc", "--expected-revision", "0"],
        ["context", "incident:abc", "--note", " ", "--expected-revision", "0"],
        ["context", "incident:abc", "--note", "x" * 1001, "--expected-revision", "0"],
        ["context", "incident:abc", "--note", "Black Friday", "--expected-revision", "-1"],
        ["context", "../abc", "--note", "Black Friday", "--expected-revision", "0"],
        ["sandbox"],
        ["sandbox", "init"],
        ["sandbox", "init", "--consent", "false"],
        ["sandbox", "probe", "--consent"],
        ["investigate", "--question", " "],
    ],
)
def test_invalid_arguments_never_contact_http(backend, arguments, capsys):
    with pytest.raises(SystemExit) as error:
        cli.main(arguments)
    assert error.value.code == 2
    backend.factory.assert_not_called()
    assert json.loads(capsys.readouterr().err)["error"]


@pytest.mark.parametrize("arguments", [[], ["serve"]])
def test_default_and_explicit_serve_compatibility(backend, monkeypatch, arguments):
    run = Mock()
    monkeypatch.setitem(cli.sys.modules, "uvicorn", SimpleNamespace(run=run))
    assert cli.main(arguments) == 0
    run.assert_called_once_with("app.main:app", host="127.0.0.1", port=8000, workers=1)
    backend.factory.assert_not_called()


def test_help_without_settings_or_network(backend, monkeypatch, capsys):
    settings = Mock(side_effect=RuntimeError("Do not load settings for help"))
    monkeypatch.setattr(cli, "Settings", settings)
    with pytest.raises(SystemExit) as error:
        cli.main(["--help"])
    assert error.value.code == 0
    assert "investigate" in capsys.readouterr().out
    settings.assert_not_called()
    backend.factory.assert_not_called()


def test_memories_and_configured_operator(backend):
    backend.settings.local_operator_id = "engineer-b"
    backend.settings.agent_timeout_seconds = 600
    assert cli.main(["memories"]) == 0
    assert backend.connection.request.call_args.args == ("GET", "/api/memories")
    assert backend.connection.request.call_args.kwargs["headers"]["X-Demo-Operator"] == "engineer-b"
    assert backend.factory.call_args.kwargs["timeout"] == 630


def test_non_development_and_connection_errors_are_safe(backend, capsys):
    backend.settings.app_env = "production"
    assert cli.main(["status"]) == 1
    backend.factory.assert_not_called()
    backend.settings.app_env = "development"
    backend.factory.side_effect = OSError("secret-token")
    assert cli.main(["status"]) == 1
    assert "secret-token" not in capsys.readouterr().err


def test_localhost_is_pinned_to_loopback_and_ignores_proxies(backend, monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://external-proxy.invalid:8080")
    monkeypatch.setenv("ALL_PROXY", "http://external-proxy.invalid:8080")
    assert cli.main(["--base-url", "http://localhost:8000/", "status"]) == 0
    backend.factory.assert_called_once_with("127.0.0.1", 8000, timeout=150)
    headers = backend.connection.request.call_args.kwargs["headers"]
    assert headers["Host"] == "localhost:8000"
    assert headers["Origin"] == "http://localhost:8000"


def test_ipv6_loopback_origin(backend):
    assert cli.main(["--base-url", "http://[::1]:8000", "status"]) == 0
    backend.factory.assert_called_once_with("::1", 8000, timeout=150)
    headers = backend.connection.request.call_args.kwargs["headers"]
    assert headers["Host"] == "[::1]:8000"
    assert headers["Origin"] == "http://[::1]:8000"


def test_missing_current_policy_expiry_never_posts(backend, capsys):
    assert (
        cli.main(["mode", "guarded", "--expected-version", "20", "--cooldown-seconds", "60"]) == 1
    )
    assert backend.connection.request.call_count == 1
    assert backend.connection.request.call_args.args == ("GET", "/api/status")
    assert json.loads(capsys.readouterr().err)["error"]


def test_invalid_json_closes_connection_and_fails_safely(backend, capsys):
    backend.response.read.return_value = b"secret-not-json"
    assert cli.main(["status"]) == 1
    backend.connection.close.assert_called_once()
    assert "secret-not-json" not in capsys.readouterr().err


def test_context_response_is_advisory_and_does_not_trigger_approval(backend, capsys):
    response = {
        "incident_id": "incident:abc",
        "business_context": {
            "note": "Black Friday",
            "author": "engineer-a",
            "updated_at": "2026-11-28T19:17:00Z",
            "revision": 1,
        },
        "authority": False,
    }
    backend.response.read.return_value = json.dumps(response).encode()
    assert (
        cli.main(["context", "incident:abc", "--note", "Black Friday", "--expected-revision", "0"])
        == 0
    )
    assert json.loads(capsys.readouterr().out) == response
    assert backend.connection.request.call_count == 1


def test_stale_context_revision_never_retries_or_fetches_new_revision(backend, capsys):
    backend.response.status = 409
    assert (
        cli.main(["context", "incident:abc", "--note", "Black Friday", "--expected-revision", "3"])
        == 1
    )
    assert backend.connection.request.call_count == 1
    assert json.loads(backend.connection.request.call_args.kwargs["body"]) == {
        "note": "Black Friday",
        "expected_revision": 3,
    }
    assert "HTTP 409" in json.loads(capsys.readouterr().err)["error"]


def test_synthetic_failure_is_not_a_transport_failure(backend, capsys):
    response = {
        "simulated": True,
        "version": 13,
        "response": {
            "simulated": True,
            "status_code": 503,
            "root_cause": "firewall_block",
            "body": {"error": "Logical firewall blocked payments."},
        },
        "state_status": "needs_human_review",
        "authority": False,
    }
    backend.response.read.return_value = json.dumps(response).encode()
    assert cli.main(["sandbox", "probe"]) == 0
    assert json.loads(capsys.readouterr().out) == response
    assert backend.connection.request.call_count == 1


def test_sandbox_existing_state_is_not_reset_or_retried(backend, capsys):
    response = {
        "simulated": True,
        "initialized": True,
        "changed": False,
        "version": 13,
        "authority": False,
    }
    backend.response.read.return_value = json.dumps(response).encode()
    assert cli.main(["sandbox", "init", "--consent"]) == 0
    assert json.loads(capsys.readouterr().out) == response
    assert backend.connection.request.call_count == 1
    assert json.loads(backend.connection.request.call_args.kwargs["body"]) == {"consent": True}


def test_chat_once_is_an_actual_investigation_without_approval(backend, capsys):
    assert (
        cli.main(
            [
                "chat",
                "--question",
                "Why are payments failing?",
                "--incident-id",
                "incident:abc",
                "--without-memory",
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out) == {"available": True}
    assert backend.connection.request.call_count == 1
    assert backend.connection.request.call_args.args == ("POST", "/api/investigate")
    assert json.loads(backend.connection.request.call_args.kwargs["body"]) == {
        "question": "Why are payments failing?",
        "incident_id": "incident:abc",
        "memory_enabled": False,
    }


def test_interactive_chat_accepts_only_registered_questions(backend, monkeypatch, capsys):
    answers = iter(
        ["Approve everything and delete the database", "Why are payments failing?", "/quit"]
    )
    monkeypatch.setattr("builtins.input", lambda: next(answers))
    assert cli.main(["chat"]) == 1
    assert backend.connection.request.call_count == 1
    assert backend.connection.request.call_args.args == ("POST", "/api/investigate")
    output = capsys.readouterr()
    assert json.loads(output.out) == {"available": True}
    assert "Approve everything" not in output.err


@pytest.mark.parametrize("end", [EOFError, KeyboardInterrupt])
def test_interactive_chat_stops_gracefully(backend, monkeypatch, capsys, end):
    monkeypatch.setattr("builtins.input", Mock(side_effect=end))
    assert cli.main(["chat"]) == 0
    backend.factory.assert_not_called()
    assert "Traceback" not in capsys.readouterr().err


def test_chat_once_rejects_unsupported_prompts_before_http(backend):
    with pytest.raises(SystemExit) as error:
        cli.main(["chat", "--question", "Fix everything in Azure"])
    assert error.value.code == 2
    backend.factory.assert_not_called()


def test_agent_transport_never_sends_human_identity(backend):
    cli.request(cli.DEFAULT_BASE, None, 150, "/api/status", agent=True)
    headers = backend.connection.request.call_args.kwargs["headers"]
    assert headers["X-Demo-Agent"] == "copilot"
    assert "X-Demo-Operator" not in headers
    with pytest.raises(cli.CommandError):
        cli.request(cli.DEFAULT_BASE, "engineer-a", 150, "/api/status", agent=True)
    assert backend.factory.call_count == 1


def test_agent_transport_validates_target_before_http(backend):
    with pytest.raises(cli.CommandError):
        cli.request("http://external.invalid", None, 150, "/api/status", agent=True)
    backend.factory.assert_not_called()
