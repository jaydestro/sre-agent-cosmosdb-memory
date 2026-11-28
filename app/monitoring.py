"""One bounded unattended worker; every outcome is durably observable."""

import asyncio
import hashlib
import logging
from datetime import timedelta
from uuid import uuid4

from app.errors import Conflict, Unavailable
from app.policy import parse_time, validate_diagnostic_proof
from app.remediation import TARGET_FIELDS, content_digest, guard, replacement
from app.security import Principal
from app.simulation import timestamp, utcnow

LOG = logging.getLogger(__name__)


class Monitor:
    def __init__(self, repo, settings, governance, investigator, memory=None):
        self.repo, self.settings = repo, settings
        self.governance, self.investigator, self.memory = governance, investigator, memory
        self._stop = asyncio.Event()
        self._lock = asyncio.Lock()
        self._triage_task = None
        self.principal = Principal(
            "payments-monitor",
            frozenset({"operator"}),
            frozenset({settings.scope_id}),
            kind="service",
        )

    async def run_once(self):
        if self._lock.locked():
            return {"status": "busy"}
        async with self._lock:
            results = await asyncio.to_thread(self.governance.execute_pending)
            await self._record_memory()
            control = await asyncio.to_thread(self.governance.control)
            snapshot = await asyncio.to_thread(self.governance.simulation.snapshot)
            severity = self.severity(snapshot)
            await asyncio.to_thread(self._observe, snapshot, control, severity)
            investigation_control_version = control["version"]
            investigation_policy_digest = content_digest(control["policy"])
            if severity is None:
                return {"status": "healthy", "results": results}
            condition = snapshot["root_cause"] if not snapshot["healthy"] else "queue_degraded"
            key = f"{self.settings.scope_id}:{snapshot['version']}:{condition}"
            incident_id = "incident:" + hashlib.sha256(key.encode()).hexdigest()[:32]
            incident = await asyncio.to_thread(self.repo.read, incident_id)
            case_detected_needed = not incident or not incident.get("monitor_case")
            lease = (
                utcnow() + timedelta(seconds=self.settings.agent_timeout_seconds + 5)
            ).isoformat()
            lease_token = uuid4().hex
            if incident:
                if incident.get("triage_attempts", 0) >= 1:
                    if (
                        incident["status"] == "investigating"
                        and parse_time(incident["lease_expires_at"]) <= utcnow()
                    ):
                        await asyncio.to_thread(
                            self._incident_error,
                            incident_id,
                            "Triage lease expired",
                            incident.get("lease_token"),
                        )
                        incident = await asyncio.to_thread(self.repo.read, incident_id)
                    await asyncio.to_thread(self._case_observation, incident)
                    return {
                        "status": incident["status"],
                        "incident_id": incident_id,
                        "results": results,
                    }
                if incident["status"] not in {"investigating", "waiting_triage"} or (
                    incident["status"] == "investigating"
                    and parse_time(incident["lease_expires_at"]) > utcnow()
                ):
                    return {
                        "status": incident["status"],
                        "incident_id": incident_id,
                        "results": results,
                    }
                claim = replacement(
                    incident,
                    version=incident["version"] + 1,
                    lease_expires_at=lease,
                    lease_token=lease_token,
                    recovered_at=timestamp(),
                    status="investigating",
                    triage_attempts=1,
                    triage_status="in_progress",
                    monitor_case=True,
                    category="observer_open",
                    severity=severity,
                )
            else:
                incident = self.governance.document(
                    "incident",
                    incident_id,
                    version=1,
                    status="investigating",
                    target_version=snapshot["version"],
                    root_cause=condition,
                    thread_id=incident_id,
                    created_at=timestamp(),
                    lease_expires_at=lease,
                    lease_token=lease_token,
                    monitor_case=True,
                    category="observer_open",
                    severity=severity,
                    metrics=snapshot["metrics"],
                    sampled_requests=snapshot["synthetic"]["sampled_requests"],
                    triage_attempts=1,
                    triage_status="in_progress",
                )
                claim = ("create", (incident,))
            try:
                operations = [guard(snapshot), claim]
                if case_detected_needed:
                    operations.append(
                        (
                            "create",
                            (
                                self.governance._audit(
                                    f"{incident_id}:case_detected",
                                    "case_detected",
                                    incident_id=incident_id,
                                    severity=severity,
                                    target_version=snapshot["version"],
                                    root_cause=condition,
                                ),
                            ),
                        )
                    )
                await asyncio.to_thread(self.repo.batch, operations)
            except Conflict:
                return {"status": "deduplicated", "incident_id": incident_id, "results": results}
            await asyncio.to_thread(self._case_observation, incident_id)
            try:
                if not self.settings.allow_azure_use:
                    raise Unavailable("Azure investigation disabled; model fallback prohibited")
                analysis = await asyncio.wait_for(
                    self.investigator.analyze(
                        incident_id,
                        self.principal,
                        question="Investigate payment health with fresh evidence.",
                    ),
                    timeout=self.settings.agent_timeout_seconds,
                )
                if not isinstance(analysis, dict):
                    raise Unavailable("Investigator returned invalid structured output")
                if analysis.get("error") or analysis.get("status") in {"failed", "escalated"}:
                    raise Unavailable("Investigator did not complete successfully")
                owned_incident = await asyncio.to_thread(
                    self.governance._read, incident_id, "incident"
                )
                if (
                    owned_incident.get("lease_token") != lease_token
                    or owned_incident["status"] != "investigating"
                ):
                    raise Conflict("Investigation lease was superseded")
                control = await asyncio.to_thread(self.governance.control)
                escalation = analysis.get("escalation")
                if (
                    isinstance(escalation, dict)
                    and escalation.get("executable") is False
                    and escalation.get("status") == "requires_human_review"
                    and escalation.get("diagnostic_verified") is True
                    and escalation.get("target_version") == snapshot["version"]
                ):
                    fresh = await asyncio.to_thread(self.governance.simulation.snapshot)
                    if (
                        fresh["version"] != snapshot["version"]
                        or escalation.get("telemetry") != fresh["metrics"]
                    ):
                        raise Conflict("Target changed during human-review escalation")
                    await asyncio.to_thread(
                        self._finish_triage,
                        incident_id,
                        lease_token,
                        {"status": "escalated", "summary": analysis.get("summary")},
                        fresh,
                    )
                    await asyncio.to_thread(self._case_observation, incident_id)
                    return {
                        "status": "escalated",
                        "incident_id": incident_id,
                        "reason": escalation["reason"],
                        "results": results,
                    }
                suggested = analysis.get("proposal")
                if (
                    analysis.get("current_proof") is not True
                    or analysis.get("conclusion_status") != "supported_by_current_tools"
                    or not isinstance(suggested, dict)
                    or not suggested.get("id")
                ):
                    raise Unavailable("Investigation lacks a supported current-tool proposal")
                proposal = await asyncio.to_thread(
                    self.governance._read, suggested["id"], "remediation"
                )
                fresh = await asyncio.to_thread(self.governance.simulation.snapshot)
                proof = analysis.get("diagnostic_proof")
                if (
                    proposal["incident_id"] != incident_id
                    or proposal["target_state"] != {k: snapshot[k] for k in TARGET_FIELDS}
                    or fresh["version"] != snapshot["version"]
                    or suggested.get("target_version") != proposal["target_version"]
                    or suggested.get("digest") != proposal["digest"]
                    or proof != proposal.get("diagnostic_proof")
                    or not validate_diagnostic_proof(
                        proof, proposal, fresh, self.settings.agent_timeout_seconds
                    )
                ):
                    raise Conflict("Investigator diagnostic proof or target binding changed")
                if (
                    control["version"] != investigation_control_version
                    or content_digest(control["policy"]) != investigation_policy_digest
                ):
                    raise Conflict("Remediation control generation changed during triage")
                if control["mode"] != "autonomous" or control.get("suspended"):
                    await asyncio.to_thread(
                        self._finish_triage,
                        incident_id,
                        lease_token,
                        {
                            "status": "awaiting_approval",
                            "summary": analysis.get("summary"),
                            "proposal_id": proposal["id"],
                        },
                        fresh,
                    )
                    await asyncio.to_thread(self._case_observation, incident_id)
                    return {
                        "status": "awaiting_approval",
                        "incident_id": incident_id,
                        "results": results,
                    }
                decision = await asyncio.to_thread(self.governance.authorize_policy, proposal["id"])
                await asyncio.to_thread(
                    self._finish_triage,
                    incident_id,
                    lease_token,
                    {"summary": analysis.get("summary"), "proposal_id": proposal["id"]},
                )
                await asyncio.to_thread(self._case_observation, incident_id)
                return {
                    "status": decision["status"],
                    "incident_id": incident_id,
                    "results": results,
                }
            except asyncio.CancelledError:
                await asyncio.to_thread(
                    self._incident_error, incident_id, "Investigation cancelled", lease_token
                )
                raise
            except Exception as exc:
                await asyncio.to_thread(
                    self._incident_error,
                    incident_id,
                    type(exc).__name__,
                    lease_token,
                    count_model_failure=not isinstance(exc, Conflict),
                )
                await asyncio.to_thread(self._case_observation, incident_id)
                return {
                    "status": "escalated",
                    "incident_id": incident_id,
                    "error": type(exc).__name__,
                    "results": results,
                }

    def _finish_triage(self, incident_id, lease_token, values, target=None):
        for attempt in range(2):
            incident = self.governance._read(incident_id, "incident")
            if incident.get("lease_token") != lease_token:
                raise Conflict("Investigation lease was superseded")
            if incident["status"] in {"recovered_observed", "verified"}:
                return
            operations = []
            if target is not None:
                fresh = self.governance.simulation.snapshot()
                if any(fresh[key] != target[key] for key in (*TARGET_FIELDS, "metrics")):
                    raise Conflict("Target changed while completing triage")
                operations.append(guard(fresh))
            operations.append(
                replacement(incident, **values, triage_status="completed", updated_at=timestamp())
            )
            try:
                self.repo.batch(operations)
                return
            except Conflict:
                if attempt:
                    raise

    def _incident_error(self, incident_id, error, lease_token=None, *, count_model_failure=True):
        incident = self.governance._read(incident_id, "incident")
        if incident["status"] in {"recovered_observed", "verified"}:
            return
        if lease_token is not None and incident.get("lease_token") != lease_token:
            return
        event = "investigation_failed" if count_model_failure else "triage_conflicted"
        values = {
            "status": "escalated",
            "error": error,
            "updated_at": timestamp(),
            "triage_status": (
                "unavailable"
                if error == "Unavailable"
                else "failed"
                if count_model_failure
                else "completed"
            ),
        }
        if not count_model_failure and not incident.get("escalation"):
            values["escalation"] = {
                "status": "requires_human_review",
                "reason": "A concurrent state or control update invalidated automatic remediation.",
                "rule": "current_state_and_lease_binding",
                "action_risk": "blocked",
                "executable": False,
                "blocked_operations": [],
            }
        operations = [
            replacement(incident, **values),
            (
                "create",
                (
                    self.governance._audit(
                        f"{incident_id}:{event}",
                        event,
                        incident_id=incident_id,
                        error=error,
                        model_failure=count_model_failure,
                    ),
                ),
            ),
        ]
        if count_model_failure:
            control = self.governance._persist_control()
            failures = control.get("model_failures", 0) + 1
            operations.append(
                replacement(
                    control,
                    model_failures=failures,
                    suspended=control.get("suspended", False) or failures >= 3,
                )
            )
        try:
            self.repo.batch(operations)
        except Conflict:
            # The incident's winner is authoritative; never overwrite its newer state.
            return

    @staticmethod
    def severity(snapshot):
        if snapshot["error_rate"] >= 1:
            return "SEV1"
        if snapshot["error_rate"] > 0:
            return "SEV2"
        if snapshot["latency_ms"] > 500 or snapshot["synthetic"]["queue"]["backlog_events"] > 0:
            return "SEV3"
        return None

    def _observe(self, snapshot, control, severity):
        identifier = f"observation:{self.settings.service_id}"
        current = self.repo.read(identifier)
        phase = "remediating" if control.get("inflight") else "observing"
        if control.get("inflight"):
            outbox = self.repo.read(f"outbox:{control['inflight']}")
            if outbox and outbox.get("status") == "verifying":
                self.governance._scope(outbox)
                phase = "verifying"
        observation = self.governance.document(
            "service_observation",
            identifier,
            simulated=True,
            last_observed_at=snapshot["observed_at"],
            version=snapshot["version"],
            healthy=severity is None,
            severity=severity,
            root_cause=snapshot["root_cause"],
            phase=phase,
            incident_id=None,
            triage_status="not_started",
            sampled_requests=snapshot["synthetic"]["sampled_requests"],
            scaled_requests_per_day=snapshot["demand"] * 86400,
            volume_is_scaled=True,
            traffic_scaling="hypothetical demand rate x 86400; not measured throughput",
        )
        if current:
            self.governance._scope(current)
        operations = [
            replacement(current, **observation) if current else ("create", (observation,)),
        ]
        if severity is None:
            for incident in self.repo.query(
                "incident",
                filters={"service_id": self.settings.service_id, "category": "observer_open"},
                limit=20,
            ):
                if incident.get("monitor_case") is True and incident["status"] == "verified":
                    if len(operations) == 1:
                        operations.append(guard(snapshot))
                    operations.append(replacement(incident, category="observer_recovered"))
                    continue
                if incident.get("monitor_case") is True and incident["status"] not in {
                    "recovered_observed",
                    "verified",
                }:
                    if len(operations) == 1:
                        operations.append(guard(snapshot))
                    operations += [
                        replacement(
                            incident,
                            status="recovered_observed",
                            category="observer_recovered",
                            resolved_at=snapshot["observed_at"],
                            health_verification={
                                "healthy": True,
                                "metrics": snapshot["metrics"],
                                "target_version": snapshot["version"],
                                "observed_at": snapshot["observed_at"],
                                "sampled_requests": snapshot["synthetic"]["sampled_requests"],
                                "source": "executed_synthetic_pipeline",
                            },
                        ),
                        (
                            "create",
                            (
                                self.governance._audit(
                                    f"{incident['id']}:health_recovered:{snapshot['version']}",
                                    "case_health_recovered",
                                    incident_id=incident["id"],
                                    target_version=snapshot["version"],
                                    verified=True,
                                ),
                            ),
                        ),
                    ]
        self.repo.batch(operations)

    def _case_observation(self, incident):
        if isinstance(incident, str):
            incident = self.governance._read(incident, "incident")
        observation = self.repo.read(f"observation:{self.settings.service_id}")
        if observation["healthy"] or incident.get("target_version") != observation["version"]:
            return
        phase = {
            "investigating": "triaging",
            "waiting_triage": "observing",
            "awaiting_approval": "awaiting_approval",
            "queued": "remediating",
            "executing": "remediating",
            "verifying": "verifying",
        }.get(incident["status"], "needs_human_review")
        if incident.get("proposal_id") and phase == "remediating":
            outbox = self.repo.read(f"outbox:{incident['proposal_id']}")
            if outbox and outbox.get("status") == "verifying":
                self.governance._scope(outbox)
                phase = "verifying"
        self.repo.batch(
            [
                replacement(
                    observation,
                    phase=phase,
                    incident_id=incident["id"],
                    triage_status=incident.get("triage_status", "not_started"),
                )
            ]
        )

    async def observe_once(self):
        """Observe and open durable cases even while the sole triage task is waiting."""
        snapshot = await asyncio.to_thread(self.governance.simulation.snapshot)
        control = await asyncio.to_thread(self.governance.control)
        severity = self.severity(snapshot)
        await asyncio.to_thread(self._observe, snapshot, control, severity)
        if severity is None:
            return
        condition = snapshot["root_cause"] if not snapshot["healthy"] else "queue_degraded"
        key = f"{self.settings.scope_id}:{snapshot['version']}:{condition}"
        incident_id = "incident:" + hashlib.sha256(key.encode()).hexdigest()[:32]
        incident = await asyncio.to_thread(self.repo.read, incident_id)
        if not incident:
            incident = self.governance.document(
                "incident",
                incident_id,
                version=1,
                status="waiting_triage",
                monitor_case=True,
                category="observer_open",
                severity=severity,
                root_cause=condition,
                target_version=snapshot["version"],
                thread_id=incident_id,
                created_at=snapshot["observed_at"],
                metrics=snapshot["metrics"],
                sampled_requests=snapshot["synthetic"]["sampled_requests"],
                triage_attempts=0,
                triage_status="not_started",
            )
            try:
                await asyncio.to_thread(
                    self.repo.batch,
                    [
                        guard(snapshot),
                        ("create", (incident,)),
                        (
                            "create",
                            (
                                self.governance._audit(
                                    f"{incident_id}:case_detected",
                                    "case_detected",
                                    incident_id=incident_id,
                                    severity=severity,
                                    target_version=snapshot["version"],
                                    root_cause=condition,
                                ),
                            ),
                        ),
                    ],
                )
            except Conflict:
                return
        await asyncio.to_thread(self._case_observation, incident_id)

    async def _record_memory(self):
        if self.memory is None:
            return
        events = await asyncio.to_thread(
            self.repo.query, "memory_outbox", filters={"status": "pending"}, limit=10
        )
        for event in events:
            result = await asyncio.to_thread(
                self.governance._read, event["resolution_id"], "resolution"
            )
            if result["status"] != "verified" or not result["verified"]:
                raise Conflict("Unverified resolution cannot enter procedural memory")
            try:
                confirmation = await asyncio.wait_for(
                    self.memory.record_verified(result), timeout=self.settings.agent_timeout_seconds
                )
                if not isinstance(confirmation, dict) or confirmation.get("status") not in {
                    "confirmed",
                    "done",
                    "complete",
                }:
                    raise Unavailable("Memory extraction did not confirm durable completion")
                await asyncio.to_thread(
                    self.repo.batch,
                    [guard(result), replacement(event, status="done", completed_at=timestamp())],
                )
            except asyncio.CancelledError:
                raise
            except Conflict:
                continue
            except Exception as exc:
                try:
                    attempts = event.get("attempts", 0) + 1
                    await asyncio.to_thread(
                        self.repo.batch,
                        [
                            replacement(
                                event,
                                attempts=attempts,
                                status=("escalated" if attempts >= 3 else "pending"),
                                error=type(exc).__name__,
                                updated_at=timestamp(),
                            )
                        ],
                    )
                except Conflict:
                    continue

    async def run(self):
        self._stop.clear()
        try:
            while not self._stop.is_set():
                try:
                    if self._triage_task is not None and self._triage_task.done():
                        completed, self._triage_task = self._triage_task, None
                        completed.result()
                    await self.observe_once()
                    if self._triage_task is None:
                        self._triage_task = asyncio.create_task(
                            self.run_once(), name="bounded-case-triage"
                        )
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    try:
                        await asyncio.to_thread(
                            self.repo.create,
                            self.governance._audit(
                                f"monitor:{timestamp()}", "monitor_error", error=type(exc).__name__
                            ),
                        )
                    except Exception as audit_error:
                        LOG.warning(
                            "Monitor error audit could not be persisted (%s); "
                            "retrying next iteration.",
                            type(audit_error).__name__,
                        )
                try:
                    await asyncio.wait_for(
                        self._stop.wait(), timeout=self.settings.monitor_interval_seconds
                    )
                except asyncio.TimeoutError:
                    pass
        finally:
            if self._triage_task is not None:
                self._triage_task.cancel()
                await asyncio.gather(self._triage_task, return_exceptions=True)
                self._triage_task = None

    def stop(self):
        self._stop.set()
