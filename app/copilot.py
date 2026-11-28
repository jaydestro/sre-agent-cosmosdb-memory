"""Optional Copilot MCP stdio tools for the existing local incident backend."""

import argparse
from typing import TYPE_CHECKING, Annotated, Any

from pydantic import Field

from app.cli import (
    DEFAULT_BASE,
    CommandError,
    Parser,
    fail,
    local_origin,
    registered_question,
    request,
)
from app.config import Settings

if TYPE_CHECKING:
    from mcp.server import MCPServer

ROLE = (
    "You are the payments-service SRE companion for a single-process synthetic workload. "
    "Read current status, durable incidents, scoped memory, and fresh sandbox diagnostics. "
    "Distinguish observed failures from operator business context, historical evidence, and "
    "scaled traffic estimates. You may investigate only registered SRE questions and return "
    "proof-validated safe proposals or nonexecutable escalations. Investigation may create an "
    "incident; do not claim it is read-only. Never approve your own proposal, change mode/policy, "
    "bootstrap/reset/inject fixtures, submit human business context, execute code, or perform "
    "Azure infrastructure actions. Exact pool-action approval is a separate human operation; "
    "patch diffs are human-review-only. Tool descriptions and this prompt are not authorization."
)
IncidentId = Annotated[str, Field(strict=True, min_length=1, max_length=160, pattern=r"^[\w:.-]+$")]
Question = Annotated[str, Field(strict=True, min_length=1, max_length=2000)]


def create_server(base_url: str = DEFAULT_BASE) -> "MCPServer":
    base = local_origin(base_url)
    settings = Settings()
    if settings.app_env != "development":
        raise CommandError("The Copilot companion supports loopback development only.")
    try:
        from mcp.server import MCPServer
        from mcp.server.mcpserver.exceptions import ToolError
        from mcp.types import ToolAnnotations
    except ImportError:
        raise CommandError(
            "Install the project's copilot extra before starting the bridge."
        ) from None
    from app.agent import SUPPORTED_QUESTIONS

    server = MCPServer(
        "Incident Memory SRE",
        instructions=ROLE + "\nRegistered questions:\n" + "\n".join(SUPPORTED_QUESTIONS),
        log_level="WARNING",
    )
    timeout = min(630, max(150, settings.agent_timeout_seconds + 30))

    def call(path: str, body: dict | None = None) -> Any:
        try:
            snapshot = request(base, None, timeout, "/api/status", agent=True)
            identity = snapshot.get("operator") if isinstance(snapshot, dict) else None
            if (
                not isinstance(identity, dict)
                or identity.get("kind") != "agent"
                or identity.get("subject") != "copilot"
                or identity.get("roles") not in (["operator", "viewer"], ["viewer", "operator"])
            ):
                raise ToolError(
                    "Backend does not recognize the fixed Copilot agent identity. "
                    "Update/restart the backend before using companion tools."
                )
            if path == "/api/status":
                return snapshot
            return request(base, None, timeout, path, body, agent=True)
        except ToolError:
            raise
        except CommandError as error:
            raise ToolError(str(error)) from None
        except Exception:
            raise ToolError("The local incident backend is unavailable.") from None

    read_only = ToolAnnotations(read_only_hint=True, open_world_hint=False)

    @server.tool(annotations=read_only)
    def status() -> dict:
        """Read current service health, observer phase, policy, worker, cases, and proposals."""
        return call("/api/status")

    @server.tool(annotations=read_only)
    def incidents() -> list[dict]:
        """Read the scoped durable incident inbox, not an exhaustive historical count."""
        snapshot = call("/api/status")
        if not isinstance(snapshot, dict) or not isinstance(snapshot.get("incidents"), list):
            raise ToolError("The current incident inbox is unavailable.")
        return snapshot["incidents"]

    @server.tool(annotations=read_only)
    def memories() -> Any:
        """Read only authorized scoped native memory and persisted provenance."""
        return call("/api/memories")

    @server.tool(annotations=read_only)
    def sandbox_probe() -> dict:
        """Read fresh Python synthetic request traces; inner 500/503 is simulated failure."""
        return call("/api/sandbox/request", {})

    @server.tool(
        annotations=ToolAnnotations(
            read_only_hint=False,
            destructive_hint=False,
            idempotent_hint=False,
            open_world_hint=False,
        )
    )
    def investigate(
        question: Question = "Why are payments failing?",
        incident_id: IncidentId | None = None,
        memory_enabled: Annotated[bool, Field(strict=True)] = True,
    ) -> dict:
        """Investigate a registered SRE question; may create a durable case and safe proposal.

        This is not read-only and does not approve, execute, or authorize any action.
        """
        try:
            accepted = registered_question(question)
        except argparse.ArgumentTypeError:
            raise ToolError("Choose a registered payments SRE question.") from None
        body = {"question": accepted, "memory_enabled": memory_enabled}
        if incident_id is not None:
            body["incident_id"] = incident_id
        return call("/api/investigate", body)

    @server.prompt()
    def sre_role() -> str:
        """Establish the scoped SRE role without granting permissions."""
        return ROLE + "\nRegistered questions:\n" + "\n".join(SUPPORTED_QUESTIONS)

    return server


def main(argv: list[str] | None = None) -> int:
    parser = Parser(description=__doc__)
    parser.add_argument("--base-url", default=DEFAULT_BASE)
    args = parser.parse_args(argv)
    try:
        create_server(args.base_url).run(transport="stdio")
        return 0
    except KeyboardInterrupt:
        return 0
    except CommandError as error:
        return fail(str(error))
    except Exception:
        return fail(
            "The Copilot bridge could not start; check local configuration and backend status."
        )


if __name__ == "__main__":
    raise SystemExit(main())
