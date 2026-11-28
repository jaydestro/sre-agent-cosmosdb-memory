import asyncio
import hashlib
import json
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.agent import AgentService
from app.errors import Unavailable
from app.monitoring import Monitor
from app.remediation import Governance
from app.security import Principal
from app.simulation import utcnow
from app.tools import DiagnosticTools


class Investigator:
    def __init__(self, governance, callback=None):
        self.governance = governance
        self.calls = []
        self.callback = callback

    async def analyze(self, incident_id, principal, question=""):
        self.calls.append((incident_id, principal, question))
        if self.callback:
            return await self.callback(incident_id, principal)
        tools = DiagnosticTools(
            self.governance.repo, self.governance.settings, principal, incident_id
        )
        for function in (tools.health, tools.config, tools.backend, tools.metrics):
            await function()
        proof = tools.verified_pool_proposal(100)
        proposal = None
        if proof:
            proposal = await asyncio.to_thread(
                self.governance.propose,
                incident_id,
                100,
                principal,
                evidence=[{"source": "current_diagnostic_tools", **proof["proof"]}],
            )
        return {
            "summary": "Current diagnostic result",
            "proposal": proposal,
            "diagnostic_proof": proof,
            "current_proof": proof is not None,
            "conclusion_status": (
                "supported_by_current_tools" if proof else "unverified_model_hypothesis"
            ),
        }


class Memory:
    def __init__(self):
        self.calls = []
        self.fail = True

    async def record_verified(self, result):
        self.calls.append(result)
        if self.fail:
            raise RuntimeError("transient memory failure")
        return {"status": "done"}


@pytest.fixture
def setup(repo, settings):
    settings.allow_azure_use = True
    governance = Governance(repo, settings)
    governance.simulation.initialize()
    admin = Principal("admin", frozenset({"admin"}), frozenset({settings.scope_id}))
    governance.set_mode("autonomous", admin, 1)
    return governance, admin


@pytest.mark.asyncio
async def test_unattended_monitor_detects_deduplicates_and_verifies(repo, settings, setup):
    governance, _ = setup
    investigator = Investigator(governance)
    monitor = Monitor(repo, settings, governance, investigator)
    first = await monitor.run_once()
    assert first["status"] == "queued"
    assert investigator.calls[0][1].kind == "service"
    assert investigator.calls[0][1].roles == frozenset({"operator"})
    assert len(repo.query("incident")) == 1
    second = await monitor.run_once()
    assert second["status"] == "healthy"
    assert second["results"][0]["verified"]
    await monitor.run_once()
    assert len(investigator.calls) == 1
    assert len(repo.query("resolution")) == 1


@pytest.mark.asyncio
async def test_disabled_azure_escalates_without_invoking_model(repo, settings, setup):
    governance, _ = setup
    settings.allow_azure_use = False
    investigator = Investigator(governance)
    monitor = Monitor(repo, settings, governance, investigator)
    assert (await monitor.run_once())["status"] == "escalated"
    assert investigator.calls == []
    assert repo.query("incident")[0]["error"] == "Unavailable"
    assert repo.query("audit", filters={"incident_id": repo.query("incident")[0]["id"]})


@pytest.mark.asyncio
async def test_model_failure_is_durable_and_not_fake_success(repo, settings, setup):
    governance, _ = setup

    async def fail(*_):
        raise RuntimeError("secret model endpoint should not be persisted")

    investigator = Investigator(governance, fail)
    monitor = Monitor(repo, settings, governance, investigator)
    assert (await monitor.run_once())["status"] == "escalated"
    assert (await monitor.run_once())["status"] == "escalated"
    assert len(investigator.calls) == 1
    assert repo.query("incident")[0]["error"] == "RuntimeError"
    assert not repo.query("remediation")
    assert governance.simulation.snapshot()["pool_size"] == 50


@pytest.mark.asyncio
async def test_pause_during_investigation_prevents_new_authorization(repo, settings, setup):
    governance, admin = setup

    async def pause(*_):
        governance.set_mode("paused", admin, governance.control()["version"])
        return {"summary": "Pool exhaustion"}

    monitor = Monitor(repo, settings, governance, Investigator(governance, pause))
    assert (await monitor.run_once())["status"] == "escalated"
    assert not repo.query("outbox")
    assert governance.simulation.snapshot()["pool_size"] == 50


@pytest.mark.asyncio
async def test_deployment_error_does_not_generate_pool_correction(repo, settings, setup):
    governance, _ = setup
    state = governance.simulation.snapshot()
    repo.patch(
        state["id"], [{"op": "set", "path": "/config_valid", "value": False}], state["_etag"]
    )
    monitor = Monitor(repo, settings, governance, Investigator(governance))
    assert (await monitor.run_once())["status"] == "escalated"
    assert not repo.query("authorization")
    assert governance.simulation.snapshot()["pool_size"] == 50


@pytest.mark.asyncio
async def test_memory_outbox_retries_only_verified_resolution(repo, settings, setup):
    governance, _ = setup
    memory = Memory()
    monitor = Monitor(repo, settings, governance, Investigator(governance), memory)
    await monitor.run_once()
    await monitor.run_once()
    pending = repo.query("memory_outbox", filters={"status": "pending"})
    assert len(pending) == 1 and pending[0]["attempts"] == 1
    assert memory.calls[0]["status"] == "verified"
    memory.fail = False
    await monitor.run_once()
    assert repo.query("memory_outbox")[0]["status"] == "done"
    assert len(memory.calls) == 2


@pytest.mark.asyncio
async def test_one_bounded_worker_and_stop(repo, settings, setup):
    governance, _ = setup
    entered = asyncio.Event()
    release = asyncio.Event()

    async def wait(*_):
        entered.set()
        await release.wait()
        return {"summary": "Pool exhaustion"}

    monitor = Monitor(repo, settings, governance, Investigator(governance, wait))
    task = asyncio.create_task(monitor.run_once())
    await entered.wait()
    assert (await monitor.run_once())["status"] == "busy"
    release.set()
    await task
    run = asyncio.create_task(monitor.run())
    await asyncio.sleep(0)
    monitor.stop()
    await asyncio.wait_for(run, timeout=1)


@pytest.mark.asyncio
async def test_same_monitor_task_recovers_when_query_and_audit_both_fail(
    repo, settings, setup, monkeypatch, caplog
):
    governance, _ = setup
    monitor = Monitor(repo, settings, governance, Investigator(governance))
    assert (await monitor.run_once())["status"] == "queued"
    proposal = repo.query("remediation")[0]
    assert repo.query("outbox")[0]["status"] == "pending"
    settings.monitor_interval_seconds = 0.01
    loop = asyncio.get_running_loop()
    audit_failed, verified = asyncio.Event(), asyncio.Event()
    original_query, original_create, original_batch = repo.query, repo.create, repo.batch

    def unavailable_query(*args, **kwargs):
        raise Unavailable("Cosmos outage")

    def unavailable_audit(*args, **kwargs):
        loop.call_soon_threadsafe(audit_failed.set)
        raise Unavailable("Cosmos audit unavailable")

    def observe_batch(*args, **kwargs):
        result = original_batch(*args, **kwargs)
        if original_query("resolution", filters={"proposal_id": proposal["id"]}):
            loop.call_soon_threadsafe(verified.set)
        return result

    monkeypatch.setattr(repo, "query", unavailable_query)
    monkeypatch.setattr(repo, "create", unavailable_audit)
    monkeypatch.setattr(repo, "batch", observe_batch)
    task = asyncio.create_task(monitor.run())
    try:
        await asyncio.wait_for(audit_failed.wait(), timeout=1)
        monkeypatch.setattr(repo, "query", original_query)
        monkeypatch.setattr(repo, "create", original_create)
        await asyncio.wait_for(verified.wait(), timeout=1)
        assert not task.done()
        assert repo.read(proposal["id"])["status"] == "verified"
        assert repo.query("outbox")[0]["status"] == "done"
        assert governance.simulation.snapshot()["healthy"]
        assert "audit could not be persisted" in caplog.text
        assert not [entry for entry in repo.query("audit") if entry["event"] == "monitor_error"]
    finally:
        monitor.stop()
        await asyncio.wait_for(task, timeout=1)


@pytest.mark.asyncio
async def test_timeout_is_durable_escalation(repo, settings, setup):
    governance, _ = setup
    settings.agent_timeout_seconds = 0.01

    async def never(*_):
        await asyncio.sleep(60)

    monitor = Monitor(repo, settings, governance, Investigator(governance, never))
    result = await monitor.run_once()
    assert result["status"] == "escalated"
    assert repo.query("incident")[0]["error"] == "TimeoutError"


@pytest.mark.asyncio
async def test_repeated_distinct_model_failures_suspend(repo, settings, setup):
    governance, _ = setup

    async def fail(*_):
        raise RuntimeError()

    monitor = Monitor(repo, settings, governance, Investigator(governance, fail))
    for index in range(3):
        state = governance.simulation.snapshot()
        repo.patch(
            state["id"], [{"op": "set", "path": "/version", "value": index + 2}], state["_etag"]
        )
        await monitor.run_once()
    assert governance.control()["suspended"]
    assert governance.control()["model_failures"] == 3


@pytest.mark.asyncio
async def test_paused_worker_observes_and_triages_without_new_actions(repo, settings, setup):
    governance, admin = setup
    value = governance.propose("incident:pause", 100, admin)
    governance.authorize_policy(value["id"])
    governance.set_mode("paused", admin, governance.control()["version"])
    calls = []

    async def reason(question, artifacts, recalled, tools, budget, principal, enabled):
        calls.append("triage")
        for function in (tools.health, tools.config, tools.backend, tools.metrics):
            await function()
        return json.dumps({"summary": "Pool failure while paused", "proposed_value": 100})

    investigator = actual_agent(repo, settings, governance, reason)
    monitor = Monitor(repo, settings, governance, investigator)
    assert (await monitor.run_once())["status"] == "escalated"
    assert calls == ["triage"]
    assert (await monitor.run_once())["status"] == "escalated"
    assert calls == ["triage"]
    assert repo.read(value["id"])["status"] == "escalated"
    assert governance.simulation.snapshot()["pool_size"] == 50
    assert repo.read(f"observation:{settings.service_id}")["severity"] == "SEV2"


@pytest.mark.asyncio
async def test_pending_memory_extraction_is_not_confirmed(repo, settings, setup):
    governance, _ = setup

    class PendingMemory:
        async def record_verified(self, result):
            return {"status": "pending"}

    monitor = Monitor(repo, settings, governance, Investigator(governance), PendingMemory())
    await monitor.run_once()
    await monitor.run_once()
    assert repo.query("memory_outbox")[0]["status"] == "pending"
    await monitor.run_once()
    await monitor.run_once()
    assert repo.query("memory_outbox")[0]["status"] == "escalated"


@pytest.mark.asyncio
async def test_expired_investigation_lease_recovers_fresh_session(repo, settings, setup):
    governance, _ = setup
    investigator = Investigator(governance)
    monitor = Monitor(repo, settings, governance, investigator)
    # Persist an incident as if a process died after claiming, before model execution.
    snapshot = governance.simulation.snapshot()
    key = f"{settings.scope_id}:{snapshot['version']}:{snapshot['root_cause']}"
    incident_id = "incident:" + hashlib.sha256(key.encode()).hexdigest()[:32]
    repo.create(
        governance.document(
            "incident",
            incident_id,
            version=1,
            status="investigating",
            thread_id=incident_id,
            root_cause=snapshot["root_cause"],
            target_version=snapshot["version"],
            lease_expires_at=(utcnow() - timedelta(seconds=1)).isoformat(),
        )
    )
    result = await monitor.run_once()
    assert result["status"] == "queued"
    assert len(investigator.calls) == 1
    assert repo.read(incident_id)["version"] == 2
    assert len(repo.query("incident")) == 1


def actual_agent(repo, settings, governance, reason):
    settings.foundry_endpoint = "https://foundry.invalid"
    settings.reasoning_deployment = "reasoning"
    settings.embedding_endpoint = "https://embedding.invalid"
    evidence = SimpleNamespace(search=AsyncMock(return_value={"hits": [], "ru": 0}))
    memory = SimpleNamespace(recall=AsyncMock(return_value={"memories": [], "ru": 0}))
    service = AgentService(repo, settings, evidence, memory, governance)
    service._reason = reason
    return service


@pytest.mark.parametrize("restriction", ["guarded", "paused", "expired", "spent", "suspended"])
@pytest.mark.asyncio
async def test_observation_and_once_per_case_triage_are_independent_of_action_authority(
    repo, settings, setup, restriction
):
    governance, admin = setup
    if restriction in {"guarded", "paused"}:
        governance.set_mode(restriction, admin, governance.control()["version"])
    else:
        control = governance.control()
        path, value = {
            "expired": ("/policy/expires_at", (utcnow() - timedelta(days=1)).isoformat()),
            "spent": ("/attempts", 3),
            "suspended": ("/suspended", True),
        }[restriction]
        repo.patch(control["id"], [{"op": "set", "path": path, "value": value}], control["_etag"])
    before = governance.control()
    calls = []

    async def reason(question, artifacts, recalled, tools, budget, principal, enabled):
        calls.append("triage")
        for function in (tools.health, tools.config, tools.backend, tools.metrics):
            await function()
        return json.dumps({"summary": "Observed current pool failure", "proposed_value": 100})

    monitor = Monitor(repo, settings, governance, actual_agent(repo, settings, governance, reason))
    first = await monitor.run_once()
    assert first["status"] == ("awaiting_approval" if restriction == "guarded" else "escalated")
    await monitor.run_once()
    assert calls == ["triage"]
    case = repo.query("incident")[0]
    assert case["monitor_case"] is True and case["severity"] == "SEV2"
    assert case["triage_status"] == "completed" and case["triage_attempts"] == 1
    observer = repo.read(f"observation:{settings.service_id}")
    assert observer["incident_id"] == case["id"] and observer["severity"] == "SEV2"
    assert observer["scaled_requests_per_day"] == 90 * 86400
    assert observer["sampled_requests"] == 90 and observer["volume_is_scaled"] is True
    assert repo.query("authorization") == repo.query("outbox") == []
    after = governance.control()
    assert after["attempts"] == before["attempts"] and after["actions"] == before["actions"]
    assert after["policy"] == before["policy"] and after["mode"] == before["mode"]


@pytest.mark.asyncio
async def test_severity_and_recovery_are_observed_without_ai_or_learning(repo, settings, setup):
    governance, admin = setup
    settings.allow_demo_reset = True
    settings.allow_azure_use = False
    investigator = Investigator(governance)
    monitor = Monitor(repo, settings, governance, investigator)
    human = repo.create(governance.document("incident", "incident:human", status="open"))
    governance.simulation.inject("checkout_bug", admin)
    await monitor.run_once()
    await monitor.run_once()
    cases = [case for case in repo.query("incident") if case.get("monitor_case")]
    assert len(cases) == 1 and cases[0]["severity"] == "SEV1"
    assert cases[0]["triage_status"] == "unavailable"
    assert investigator.calls == []
    governance.simulation.inject("healthy", admin)
    state = repo.read(governance.simulation.state_id)
    repo.patch(
        state["id"],
        [{"op": "set", "path": "/sandbox/firewall/6/allow", "value": False}],
        state["_etag"],
    )
    await monitor.run_once()
    observer = repo.read(f"observation:{settings.service_id}")
    assert observer["severity"] == "SEV3" and observer["healthy"] is False
    assert governance.simulation.snapshot()["error_rate"] == 0
    governance.simulation.inject("healthy", admin)
    await monitor.run_once()
    assert repo.read(human["id"]) == human
    for case in repo.query("incident"):
        if case.get("monitor_case"):
            assert case["status"] == "recovered_observed"
            assert case["health_verification"]["source"] == "executed_synthetic_pipeline"
    assert repo.query("resolution") == repo.query("memory_outbox") == []
    assert repo.read(f"observation:{settings.service_id}")["healthy"] is True


@pytest.mark.asyncio
async def test_model_wait_does_not_stall_new_outage_observation(repo, settings, setup):
    governance, admin = setup
    settings.allow_demo_reset = True
    settings.monitor_interval_seconds = 0.01
    entered, release = asyncio.Event(), asyncio.Event()

    async def wait(*args):
        entered.set()
        await release.wait()
        return {"summary": "No authority"}

    investigator = Investigator(governance, wait)
    monitor = Monitor(repo, settings, governance, investigator)
    task = asyncio.create_task(monitor.run())
    try:
        await asyncio.wait_for(entered.wait(), timeout=1)
        changed = governance.simulation.inject("bad_rollout", admin)

        async def observed_new_case():
            while len([case for case in repo.query("incident") if case.get("monitor_case")]) < 2:
                await asyncio.sleep(0.005)

        await asyncio.wait_for(observed_new_case(), timeout=1)
        observer = repo.read(f"observation:{settings.service_id}")
        assert observer["version"] == changed["version"]
        assert len(investigator.calls) == 1
        assert any(case["triage_status"] == "not_started" for case in repo.query("incident"))
    finally:
        release.set()
        monitor.stop()
        await asyncio.wait_for(task, timeout=1)


@pytest.mark.asyncio
async def test_healthy_observation_drains_only_open_owned_cases_in_bounded_batches(
    repo, settings, setup
):
    governance, admin = setup
    settings.allow_demo_reset = True
    governance.simulation.inject("healthy", admin)
    human = repo.create(governance.document("incident", "incident:human-bulk", status="open"))
    for index in range(25):
        repo.create(
            governance.document(
                "incident",
                f"incident:owned:{index}",
                status="escalated",
                monitor_case=True,
                category="observer_open",
                target_version=1,
            )
        )
    monitor = Monitor(repo, settings, governance, Investigator(governance))
    await monitor.observe_once()
    assert repo.query("incident", filters={"category": "observer_open"})
    await monitor.observe_once()
    assert repo.query("incident", filters={"category": "observer_open"}) == []
    assert repo.read(human["id"]) == human
    assert all(
        case["status"] == "recovered_observed"
        for case in repo.query("incident", filters={"category": "observer_recovered"})
    )
    assert repo.query("resolution") == repo.query("memory_outbox") == []


@pytest.mark.parametrize("kind", ["human", "agent"])
@pytest.mark.asyncio
async def test_parallel_same_case_chat_and_context_preserve_observer_lease_without_suspension(
    repo, settings, setup, monkeypatch, kind
):
    governance, admin = setup
    settings.allow_demo_reset = True
    entered, release = asyncio.Event(), asyncio.Event()
    manual = Principal(
        "copilot" if kind == "agent" else "engineer",
        frozenset({"operator", "viewer"}),
        frozenset({settings.scope_id}),
        kind,
    )

    async def reason(question, artifacts, recalled, tools, budget, principal, enabled):
        for function in (tools.health, tools.config, tools.backend, tools.metrics):
            await function()
        if principal.kind == "service":
            entered.set()
            await release.wait()
        return json.dumps(
            {"summary": "Observed invalid rollout; human review", "proposed_value": None}
        )

    service = actual_agent(repo, settings, governance, reason)
    monitor = Monitor(repo, settings, governance, service)
    original_batch = repo.batch
    raced = set()

    def write_context_during_manual_analysis(operations):
        audit = next(
            (
                operation[1][0]
                for operation in operations
                if operation[0] == "create"
                and operation[1][0].get("event") == "human_review_required"
                and operation[1][0].get("subject") == manual.subject
            ),
            None,
        )
        if audit and audit["incident_id"] not in raced:
            raced.add(audit["incident_id"])
            incident = repo.read(audit["incident_id"])
            repo.patch(
                incident["id"],
                [
                    {
                        "op": "set",
                        "path": "/business_context",
                        "value": {
                            "note": "Review rollout; never grant permission",
                            "author": "engineer",
                            "updated_at": utcnow().isoformat(),
                            "revision": 1,
                        },
                    }
                ],
                incident["_etag"],
            )
        return original_batch(operations)

    monkeypatch.setattr(repo, "batch", write_context_during_manual_analysis)
    for _ in range(3):
        entered.clear()
        release.clear()
        governance.simulation.inject("bad_rollout", admin)
        task = asyncio.create_task(monitor.run_once())
        await asyncio.wait_for(entered.wait(), timeout=1)
        incident = next(
            case for case in repo.query("incident") if case["status"] == "investigating"
        )
        result = await service.analyze(incident["id"], manual, memory_enabled=False)
        after_chat = repo.read(incident["id"])
        assert after_chat["status"] == "investigating"
        assert after_chat["lease_token"] == incident["lease_token"]
        assert after_chat["business_context"]["revision"] == 1
        assert result["escalation"]["executable"] is False
        release.set()
        assert (await task)["status"] == "escalated"
        assert repo.read(incident["id"])["triage_status"] == "completed"
    control = governance.control()
    assert control.get("model_failures", 0) == 0 and control["suspended"] is False
    assert repo.query("authorization") == repo.query("outbox") == []


@pytest.mark.asyncio
async def test_context_race_at_triage_completion_preserves_safe_policy_recovery(
    repo, settings, setup, monkeypatch
):
    governance, _ = setup

    async def reason(question, artifacts, recalled, tools, budget, principal, enabled):
        for function in (tools.health, tools.config, tools.backend, tools.metrics):
            await function()
        return json.dumps({"summary": "Current safe pool proof", "proposed_value": 100})

    monitor = Monitor(repo, settings, governance, actual_agent(repo, settings, governance, reason))
    original_batch = repo.batch
    raced = False

    def context_before_completed_case(operations):
        nonlocal raced
        transition = next(
            (
                operation[1][1]
                for operation in operations
                if operation[0] == "replace"
                and operation[1][1].get("type") == "incident"
                and operation[1][1].get("triage_status") == "completed"
            ),
            None,
        )
        if transition and not raced:
            raced = True
            current = repo.read(transition["id"])
            repo.patch(
                current["id"],
                [
                    {
                        "op": "set",
                        "path": "/business_context",
                        "value": {
                            "note": "Context is observation only",
                            "author": "engineer",
                            "updated_at": utcnow().isoformat(),
                            "revision": 1,
                        },
                    }
                ],
                current["_etag"],
            )
        return original_batch(operations)

    monkeypatch.setattr(repo, "batch", context_before_completed_case)
    assert (await monitor.run_once())["status"] == "queued"
    assert (await monitor.run_once())["status"] == "healthy"
    case = repo.query("incident")[0]
    assert case["business_context"]["revision"] == 1 and case["status"] == "verified"
    assert governance.control().get("model_failures", 0) == 0
    assert governance.control()["attempts"] == governance.control()["actions"] == 1
    assert repo.query("resolution")[0]["verification"]["applied"] is True


@pytest.mark.asyncio
async def test_rule_blocked_capacity_is_durable_without_reset_or_model_failure(
    repo, settings, setup
):
    governance, admin = setup
    settings.allow_demo_reset = True
    governance.simulation.inject("black_friday", admin)
    before = governance.control()

    async def reason(question, artifacts, recalled, tools, budget, principal, enabled):
        for function in (tools.health, tools.config, tools.backend, tools.metrics):
            await function()
        return json.dumps({"summary": "Backend overloaded", "proposed_value": 100})

    monitor = Monitor(repo, settings, governance, actual_agent(repo, settings, governance, reason))
    result = await monitor.run_once()
    assert result["status"] == "escalated"
    incident = repo.query("incident")[0]
    assert incident["status"] == "escalated"
    assert incident["escalation"]["diagnostic_verified"] is True
    assert incident["escalation"]["executable"] is False
    assert {key: value for key, value in governance.control().items() if key != "_etag"} == {
        key: value for key, value in before.items() if key != "_etag"
    }
    assert repo.query("authorization") == repo.query("outbox") == []
    assert (await monitor.run_once())["incident_id"] == incident["id"]


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["unknown", "no_tools", "contradictory"])
async def test_actual_agent_unsupported_proof_never_generates_fallback(
    repo, settings, setup, outcome
):
    governance, _ = setup
    if outcome == "contradictory":
        state = governance.simulation.snapshot()
        repo.patch(
            state["id"], [{"op": "set", "path": "/config_valid", "value": False}], state["_etag"]
        )
    calls = []

    async def reason(question, artifacts, recalled, tools, budget, principal, enabled):
        calls.append(outcome)
        if outcome == "contradictory":
            for function in (tools.health, tools.config, tools.backend, tools.metrics):
                await function()
        return json.dumps(
            {
                "summary": "Unverified model hypothesis",
                "root_cause": "unknown" if outcome == "unknown" else "pool_exhaustion",
                "proposed_value": None if outcome == "unknown" else 100,
                "current_proof": True,
            }
        )

    monitor = Monitor(repo, settings, governance, actual_agent(repo, settings, governance, reason))
    assert (await monitor.run_once())["status"] == "escalated"
    assert (await monitor.run_once())["status"] == "escalated"
    assert len(calls) == 1
    assert repo.query("incident")[0]["status"] == "escalated"
    incident = repo.query("incident")[0]
    if outcome == "contradictory":
        assert incident["escalation"]["diagnostic_verified"] is True
        assert governance.control().get("model_failures", 0) == 0
    else:
        assert incident["error"] == "Unavailable"
    assert not repo.query("remediation")
    assert not repo.query("authorization")
    assert not repo.query("outbox")
    assert governance.simulation.snapshot()["pool_size"] == 50


@pytest.mark.asyncio
async def test_actual_agent_complete_current_proof_authorizes_same_target(repo, settings, setup):
    governance, _ = setup

    async def reason(question, artifacts, recalled, tools, budget, principal, enabled):
        for function in (tools.health, tools.config, tools.backend, tools.metrics):
            await function()
        return json.dumps(
            {
                "summary": "Current tools prove pool exhaustion",
                "root_cause": "pool_exhaustion",
                "proposed_value": 100,
            }
        )

    monitor = Monitor(repo, settings, governance, actual_agent(repo, settings, governance, reason))
    assert (await monitor.run_once())["status"] == "queued"
    proposal = repo.query("remediation")[0]
    assert proposal["diagnostic_proof"]["target_version"] == proposal["target_version"]
    assert proposal["target_version"] == governance.simulation.snapshot()["version"]
    assert (await monitor.run_once())["results"][0]["verified"]
    assert governance.simulation.snapshot()["pool_size"] == 100


@pytest.mark.asyncio
async def test_actual_agent_current_proof_becomes_stale_before_proposal(repo, settings, setup):
    governance, _ = setup

    async def reason(question, artifacts, recalled, tools, budget, principal, enabled):
        for function in (tools.health, tools.config, tools.backend, tools.metrics):
            await function()
        state = governance.simulation.snapshot()
        repo.patch(
            state["id"],
            [{"op": "set", "path": "/version", "value": state["version"] + 1}],
            state["_etag"],
        )
        return json.dumps(
            {
                "summary": "Old observations cannot authorize a changed target",
                "root_cause": "pool_exhaustion",
                "proposed_value": 100,
            }
        )

    monitor = Monitor(repo, settings, governance, actual_agent(repo, settings, governance, reason))
    assert (await monitor.run_once())["status"] == "escalated"
    assert (await monitor.run_once())["status"] == "escalated"
    assert not repo.query("authorization")
    assert not repo.query("outbox")
    assert governance.simulation.snapshot()["pool_size"] == 50


@pytest.mark.asyncio
@pytest.mark.parametrize("changed", ["mode_generation", "target_generation"])
async def test_actual_agent_fresh_proof_cannot_cross_investigation_generation(
    repo, settings, setup, changed
):
    governance, admin = setup

    async def reason(question, artifacts, recalled, tools, budget, principal, enabled):
        if changed == "mode_generation":
            governance.set_mode("guarded", admin, governance.control()["version"])
            governance.set_mode("autonomous", admin, governance.control()["version"])
        else:
            state = governance.simulation.snapshot()
            repo.patch(
                state["id"],
                [{"op": "set", "path": "/version", "value": state["version"] + 1}],
                state["_etag"],
            )
        for function in (tools.health, tools.config, tools.backend, tools.metrics):
            await function()
        return json.dumps(
            {
                "summary": "Proof after generation changed cannot authorize the old investigation",
                "root_cause": "pool_exhaustion",
                "proposed_value": 100,
            }
        )

    monitor = Monitor(repo, settings, governance, actual_agent(repo, settings, governance, reason))
    assert (await monitor.run_once())["status"] == "escalated"
    assert (await monitor.run_once())["status"] == "escalated"
    assert not repo.query("authorization")
    assert not repo.query("outbox")
    assert governance.simulation.snapshot()["pool_size"] == 50
    assert governance.control().get("model_failures", 0) == 0
