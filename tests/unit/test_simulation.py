import pytest

from app.errors import Conflict, Forbidden, Invalid, Unavailable
from app.remediation import Governance
from app.security import Principal
from app.simulation import Simulation, calculate_checkout


def operator(settings):
    return Principal("operator", frozenset({"operator"}), frozenset({settings.scope_id}))


def test_seed_is_insert_only_and_metrics_are_derived(repo, settings):
    simulation = Simulation(repo, settings)
    with pytest.raises(Unavailable):
        simulation.snapshot()
    simulation.initialize()
    original = simulation.snapshot()
    assert original["root_cause"] == "pool_exhaustion"
    assert original["metrics"]["error_rate"] > 0.4
    simulation.initialize()
    assert simulation.snapshot()["_etag"] == original["_etag"]
    changed = repo.patch(
        original["id"], [{"op": "set", "path": "/pool_size", "value": 100}], original["_etag"]
    )
    simulation.initialize()
    assert simulation.snapshot()["healthy"]
    assert simulation.snapshot()["_etag"] == changed["_etag"]


def test_injection_requires_explicit_development_human_operator(repo, settings):
    simulation = Simulation(repo, settings)
    simulation.initialize()
    with pytest.raises(Forbidden):
        simulation.inject("healthy", operator(settings))
    settings.allow_demo_reset = True
    with pytest.raises(Forbidden):
        simulation.inject(
            "healthy",
            Principal("worker", frozenset({"operator"}), frozenset({settings.scope_id}), "service"),
        )
    with pytest.raises(Invalid):
        simulation.inject("unknown", operator(settings))
    before = simulation.snapshot()["version"]
    deployed = simulation.inject("deployment_error", operator(settings))
    assert deployed["root_cause"] == "deployment_error"
    assert simulation.snapshot()["version"] == before + 1
    assert simulation.inject("healthy", operator(settings))["healthy"]


def test_seed_and_reset_refuse_other_scope(repo, settings):
    settings.scope_id = "production"
    with pytest.raises(Forbidden):
        Simulation(repo, settings).initialize()


def test_actual_request_failure_propagates_and_exact_safe_fix_recovers(repo, settings):
    governance = Governance(repo, settings)
    simulation = governance.simulation
    simulation.initialize()
    before = simulation.snapshot()
    request = simulation.request()
    assert request["response"]["status_code"] == 503
    trace = request["response"]["trace"]
    assert all(
        item["status_code"] == 503
        for item in trace
        if item["service"] in {"frontend", "gateway", "checkout", "payments"}
    )
    assert simulation.snapshot()["synthetic"] == before["synthetic"]
    action = governance.propose("incident:recovery", 100, operator(settings))
    reviewer = Principal("reviewer", frozenset({"operator"}), frozenset({settings.scope_id}))
    governance.approve(action["id"], action["digest"], reviewer)
    governance.execute_pending()
    after = simulation.snapshot()
    assert simulation.request()["response"]["status_code"] == 200
    assert after["synthetic"]["sampled_failures"] < before["synthetic"]["sampled_failures"]
    for service in after["topology"]["services"]:
        if service["id"] in {"frontend", "gateway", "checkout", "payments"}:
            assert service["observed"] and service["error_rate"] == 0


@pytest.mark.parametrize(
    "scenario,cause",
    [
        ("black_friday", "backend_overload"),
        ("node_pressure", "backend_overload"),
        ("bad_rollout", "deployment_error"),
        ("checkout_bug", "checkout_bug"),
        ("firewall_block", "network_blocked"),
    ],
)
def test_scenarios_execute_correlated_failures_not_decorative_states(
    repo, settings, scenario, cause
):
    settings.allow_demo_reset = True
    simulation = Simulation(repo, settings)
    simulation.initialize()
    state = simulation.inject(scenario, operator(settings))
    assert state["root_cause"] == cause
    assert state["synthetic"]["sampled_failures"] > 0
    assert simulation.request()["response"]["status_code"] in {500, 503}
    services = {service["id"]: service for service in state["topology"]["services"]}
    assert services["frontend"]["error_rate"] == state["error_rate"]
    assert services["gateway"]["error_rate"] == services["checkout"]["error_rate"]
    if scenario == "node_pressure":
        assert state["topology"]["queue"]["backlog_events"] > 0
        assert any(node["status"] == "MemoryPressure" for node in state["topology"]["nodes"])
    if scenario == "bad_rollout":
        assert any(pod["status"] == "CrashLoopBackOff" for pod in state["topology"]["pods"])
    if scenario == "black_friday":
        current = repo.read(simulation.state_id)
        repo.patch(
            current["id"], [{"op": "set", "path": "/pool_size", "value": 100}], current["_etag"]
        )
        assert not simulation.snapshot()["healthy"]
        assert simulation.request()["response"]["status_code"] == 503


def test_network_and_firewall_rules_change_the_same_python_request_responses(repo, settings):
    settings.allow_demo_reset = True
    simulation = Simulation(repo, settings)
    simulation.initialize()
    simulation.inject("healthy", operator(settings))
    for name, flag in (("network", "enabled"), ("firewall", "allow")):
        current = repo.read(simulation.state_id)
        repo.patch(
            current["id"],
            [{"op": "set", "path": f"/sandbox/{name}/0/{flag}", "value": False}],
            current["_etag"],
        )
        snapshot = simulation.snapshot()
        assert snapshot["root_cause"] == "network_blocked"
        assert (
            snapshot["synthetic"]["sampled_failures"] == snapshot["synthetic"]["sampled_requests"]
        )
        assert simulation.request()["response"]["status_code"] == 503
        current = repo.read(simulation.state_id)
        repo.patch(
            current["id"],
            [{"op": "set", "path": f"/sandbox/{name}/0/{flag}", "value": True}],
            current["_etag"],
        )
        assert simulation.request()["response"]["status_code"] == 200


def test_bootstrap_explicit_idempotent_and_never_resets_existing_state(repo, settings):
    settings.allow_demo_reset = True
    simulation = Simulation(repo, settings)
    simulation.initialize()
    current = repo.read(simulation.state_id)
    repo.patch(current["id"], [{"op": "remove", "path": "/sandbox"}], current["_etag"])
    legacy = repo.read(simulation.state_id)
    simulation.initialize()
    simulation.snapshot()
    assert repo.read(simulation.state_id) == legacy
    initialized = simulation.bootstrap(operator(settings))
    assert initialized["pool_size"] == legacy["pool_size"]
    assert initialized["demand"] == legacy["demand"]
    assert initialized["version"] == legacy["version"] + 1
    assert simulation.bootstrap(operator(settings))["_etag"] == initialized["_etag"]
    assert repo.query("control") == []
    with pytest.raises(Conflict):
        repo.patch(
            legacy["id"], [{"op": "set", "path": "/pool_size", "value": 100}], legacy["_etag"]
        )


def test_fixture_fix_changes_real_responses_without_resetting_scenario(repo, settings, monkeypatch):
    settings.allow_demo_reset = True
    with pytest.raises(KeyError):
        calculate_checkout([{"price": 10}], "buggy_total")
    assert calculate_checkout([{"price": 10}], "fixed") == 10
    simulation = Simulation(repo, settings)
    simulation.initialize()
    failed = simulation.inject("checkout_bug", operator(settings))
    assert simulation.request()["response"]["status_code"] == 500
    monkeypatch.setattr(
        "app.simulation.calculate_checkout",
        lambda items, variant: sum(item["price"] for item in items),
    )
    recovered = simulation.snapshot()
    assert recovered["scenario"] == "checkout_bug"
    assert recovered["_etag"] == failed["_etag"]
    assert simulation.request()["response"]["status_code"] == 200


def test_runtime_work_is_bounded_even_for_high_persisted_demand(repo, settings):
    simulation = Simulation(repo, settings)
    simulation.initialize()
    current = repo.read(simulation.state_id)
    repo.patch(current["id"], [{"op": "set", "path": "/demand", "value": 10000}], current["_etag"])
    state = simulation.snapshot()
    assert state["synthetic"]["sampled_requests"] == 300
    assert state["synthetic"]["sampled_failures"] > 0
