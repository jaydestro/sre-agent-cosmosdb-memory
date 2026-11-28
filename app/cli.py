"""Serve the console or call its governed loopback development API."""

import argparse
import http.client
import ipaddress
import json
import re
import sys
from datetime import datetime
from typing import Any, NoReturn
from urllib.parse import quote, urlsplit

from app.config import Settings

DEFAULT_BASE = "http://127.0.0.1:8000"


class CommandError(Exception):
    pass


def fail(message: str, **details: Any) -> int:
    print(json.dumps({"error": message, **details}), file=sys.stderr)
    return 1


class Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        fail("Invalid command arguments. Use --help.")
        raise SystemExit(2)


def identifier(value: str) -> str:
    if not 1 <= len(value) <= 160 or not re.fullmatch(r"[\w:.-]+", value):
        raise argparse.ArgumentTypeError("Expected a server identifier.")
    return value


def digest(value: str) -> str:
    if not re.fullmatch(r"[0-9a-f]{64}", value):
        raise argparse.ArgumentTypeError("Expected an exact lowercase SHA-256 digest.")
    return value


def bounded(low: int, high: int | None = None):
    def parse(value: str) -> int:
        try:
            number = int(value)
        except ValueError:
            raise argparse.ArgumentTypeError("Expected an integer.") from None
        if number < low or (high is not None and number > high):
            raise argparse.ArgumentTypeError("Value is outside supported bounds.")
        return number

    return parse


def expiration(value: str) -> str:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if not 20 <= len(value) <= 40 or parsed.utcoffset() is None:
            raise ValueError
    except ValueError:
        raise argparse.ArgumentTypeError("Expected an ISO timestamp with timezone.") from None
    return value


def question(value: str) -> str:
    value = value.strip()
    if not 1 <= len(value) <= 2000:
        raise argparse.ArgumentTypeError("Question must contain 1..2000 characters.")
    return value


def registered_question(value: str) -> str:
    from app.agent import validate_question
    from app.errors import ApplicationError

    try:
        return validate_question(question(value))
    except ApplicationError:
        raise argparse.ArgumentTypeError("Choose a registered payments SRE question.") from None


def note(value: str) -> str:
    value = value.strip()
    if not 1 <= len(value) <= 1000:
        raise argparse.ArgumentTypeError("Context note must contain 1..1000 characters.")
    return value


def parser() -> Parser:
    root = Parser(description=__doc__)
    root.add_argument("--base-url", default=DEFAULT_BASE, help="HTTP loopback development origin")
    root.add_argument("--operator", type=identifier, help="Local identity (default: Settings)")
    commands = root.add_subparsers(dest="command")
    commands.add_parser("serve", help="Start the single-worker console (also the default)")
    commands.add_parser("status", help="Read current state, proposals, policy, and worker status")
    commands.add_parser("incidents", help="Read the durable incident inbox from current status")
    context = commands.add_parser("context", help="Add advisory business context to an incident")
    context.add_argument("incident_id", type=identifier)
    context.add_argument("--note", required=True, type=note)
    context.add_argument("--expected-revision", required=True, type=bounded(0))
    commands.add_parser("memories", help="Read authorized native memories")
    mode = commands.add_parser("mode", help="Set mode with an explicit current control version")
    mode.add_argument("mode", choices=("guarded", "autonomous", "paused"))
    mode.add_argument("--expected-version", required=True, type=bounded(1))
    mode.add_argument("--expires-at", type=expiration)
    mode.add_argument("--max-actions", type=bounded(1, 10))
    mode.add_argument("--max-attempts", type=bounded(1, 3))
    mode.add_argument("--cooldown-seconds", type=bounded(30, 3600))
    scenario = commands.add_parser("scenario", help="Inject a permitted development fixture")
    scenario.add_argument(
        "scenario",
        choices=(
            "pool_exhaustion",
            "deployment_error",
            "healthy",
            "black_friday",
            "node_pressure",
            "bad_rollout",
            "checkout_bug",
            "firewall_block",
        ),
    )
    sandbox = commands.add_parser(
        "sandbox", help="Initialize or probe the local synthetic software"
    )
    sandbox_commands = sandbox.add_subparsers(dest="sandbox_command", required=True)
    initialize = sandbox_commands.add_parser("init", help="Add missing sandbox state without reset")
    initialize.add_argument("--consent", action="store_true", required=True)
    sandbox_commands.add_parser("probe", help="Read synthetic responses without changing state")
    investigate = commands.add_parser(
        "investigate", help="Run the server's registered investigator"
    )
    investigate.add_argument("--question", type=question, default="Why are payments failing?")
    investigate.add_argument("--incident-id", type=identifier)
    investigate.add_argument("--without-memory", action="store_true")
    chat = commands.add_parser("chat", help="Interactive bounded SRE investigations, not approvals")
    chat.add_argument(
        "--question", type=registered_question, help="Ask once instead of interactively"
    )
    chat.add_argument("--incident-id", type=identifier)
    chat.add_argument("--without-memory", action="store_true")
    for action in ("approve", "reject"):
        proposal = commands.add_parser(action, help=f"{action.title()} an inspected exact proposal")
        proposal.add_argument("proposal_id", type=identifier)
        proposal.add_argument("--digest", required=True, type=digest)
    return root


def local_origin(value: str) -> str:
    try:
        parsed = urlsplit(value)
        host = parsed.hostname
        loopback = host == "localhost" or bool(host and ipaddress.ip_address(host).is_loopback)
        if (
            parsed.scheme != "http"
            or not loopback
            or parsed.username is not None
            or parsed.password is not None
            or parsed.path not in ("", "/")
            or "?" in value
            or "#" in value
            or any(character.isspace() for character in value)
            or "\\" in value
            or (parsed.port is not None and not 1 <= parsed.port <= 65535)
        ):
            raise ValueError
    except ValueError:
        raise CommandError("Only a plain HTTP loopback development origin is supported.") from None
    return f"http://{parsed.netloc}"


def request(
    base: str,
    operator: str | None,
    timeout: int,
    path: str,
    body: dict | None = None,
    *,
    agent: bool = False,
) -> Any:
    base = local_origin(base)
    if (agent and operator is not None) or (not agent and operator is None):
        raise CommandError("Use one fixed agent or human identity, never both.")
    identity = (
        {"X-Demo-Agent": "copilot"} if agent else {"X-Demo-Operator": identifier(operator or "")}
    )
    target = urlsplit(base)
    if target.hostname is None:
        raise CommandError("A loopback hostname is required.")
    host = "127.0.0.1" if target.hostname == "localhost" else target.hostname
    connection = http.client.HTTPConnection(host, target.port, timeout=timeout)
    try:
        connection.request(
            "GET" if body is None else "POST",
            path,
            body=None if body is None else json.dumps(body).encode("utf-8"),
            headers={
                "Host": target.netloc,
                "Origin": base,
                "X-Requested-With": "IncidentMemory",
                **identity,
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
        )
        response = connection.getresponse()
        if not 200 <= response.status < 300:
            # Do not follow redirects or reflect potentially sensitive server error bodies.
            raise CommandError(f"Backend returned HTTP {response.status}; inspect current status.")
        try:
            return json.loads(response.read())
        except (ValueError, UnicodeError):
            raise CommandError("Backend did not return valid JSON.") from None
    finally:
        connection.close()


def execute(args: argparse.Namespace, base: str, operator: str, timeout: int) -> Any:
    def call(path: str, body: dict | None = None) -> Any:
        return request(base, operator, timeout, path, body)

    if args.command in ("status", "memories"):
        return call(f"/api/{args.command}")
    if args.command == "incidents":
        status = call("/api/status")
        if not isinstance(status, dict) or not isinstance(status.get("incidents"), list):
            raise CommandError("The current incident inbox is unavailable.")
        return status["incidents"]
    if args.command == "context":
        return call(
            f"/api/incidents/{quote(args.incident_id, safe=':.-')}/context",
            {"note": args.note, "expected_revision": args.expected_revision},
        )
    if args.command == "sandbox":
        if args.sandbox_command == "init":
            return call("/api/sandbox/bootstrap", {"consent": args.consent})
        return call("/api/sandbox/request", {})
    if args.command == "mode":
        body: dict[str, Any] = {"mode": args.mode, "expected_version": args.expected_version}
        policy = {
            name: getattr(args, name)
            for name in ("expires_at", "max_actions", "max_attempts", "cooldown_seconds")
            if getattr(args, name) is not None
        }
        if policy:
            if "expires_at" not in policy:
                try:
                    policy["expires_at"] = call("/api/status")["control"]["policy"]["expires_at"]
                    expiration(policy["expires_at"])
                except (KeyError, TypeError, argparse.ArgumentTypeError):
                    raise CommandError(
                        "Current policy expiration is unavailable; specify it."
                    ) from None
            body["policy"] = policy
        return call("/api/mode", body)
    if args.command == "scenario":
        return call("/api/scenario", {"scenario": args.scenario})
    if args.command == "investigate":
        body = {"question": args.question, "memory_enabled": not args.without_memory}
        if args.incident_id is not None:
            body["incident_id"] = args.incident_id
        return call("/api/investigate", body)
    return call(
        f"/api/proposals/{quote(args.proposal_id, safe=':.-')}/{args.command}",
        {"digest": args.digest},
    )


def chat(args: argparse.Namespace, base: str, operator: str, timeout: int) -> int:
    if args.question is not None:
        args.command = "investigate"
        print(json.dumps(execute(args, base, operator, timeout), ensure_ascii=True))
        return 0
    from app.agent import SUPPORTED_QUESTIONS

    print(
        "Payments SRE chat: registered questions only. No automatic approvals. "
        "Enter /quit or finish input to exit.\n" + "\n".join(SUPPORTED_QUESTIONS),
        file=sys.stderr,
    )
    result = 0
    try:
        while True:
            print("SRE question> ", end="", file=sys.stderr, flush=True)
            value = input()
            if value.strip() == "/quit":
                break
            try:
                args.question = registered_question(value)
            except argparse.ArgumentTypeError:
                result = fail("Choose one of the registered SRE questions shown above.")
                continue
            args.command = "investigate"
            try:
                print(json.dumps(execute(args, base, operator, timeout), ensure_ascii=True))
            except CommandError as error:
                result = fail(str(error))
            except Exception:
                result = fail("The investigation could not complete; inspect backend status.")
    except (EOFError, KeyboardInterrupt):
        print("", file=sys.stderr)
    return result


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        base = local_origin(args.base_url)
        settings = Settings()
        if args.command in (None, "serve"):
            import uvicorn

            uvicorn.run("app.main:app", host=settings.app_host, port=settings.app_port, workers=1)
            return 0
        if settings.app_env != "development":
            raise CommandError("Synthetic CLI identities are restricted to development.")
        operator = identifier(args.operator or settings.local_operator_id)
        # Header values must be ASCII even though server resource identifiers accept Unicode.
        operator.encode("ascii")
        timeout = min(630, max(150, settings.agent_timeout_seconds + 30))
        if args.command == "chat":
            return chat(args, base, operator, timeout)
        result = execute(args, base, operator, timeout)
        print(json.dumps(result, ensure_ascii=True))
        return 0
    except CommandError as error:
        return fail(str(error))
    except KeyboardInterrupt:
        return fail("Interrupted; inspect backend status before retrying.")
    except Exception:
        return fail("The command could not complete; check local configuration and backend status.")


if __name__ == "__main__":
    raise SystemExit(main())
