"""Deterministic, persisted development-only workload; no Kubernetes resources."""

from datetime import datetime, timezone

from app.errors import Conflict, Forbidden, Invalid, Unavailable
from app.security import authorize


def utcnow():
    return datetime.now(timezone.utc)


def timestamp():
    return utcnow().isoformat()


EDGES = (
    ("frontend", "gateway"),
    ("gateway", "checkout"),
    ("checkout", "payments"),
    ("checkout", "inventory"),
    ("payments", "database"),
    ("inventory", "database"),
    ("queue-workers", "database"),
)
CHECKOUT_PATCH = (
    "--- checkout_fixture.py (buggy_total)\n"
    "+++ checkout_fixture.py (fixed)\n"
    "@@ calculate_checkout(items) @@\n"
    "-    return sum(item['amount'] for item in items)\n"
    "+    return sum(item['price'] for item in items)\n"
)


def logical_infrastructure():
    """Build logical resources only; persistence is an explicit seed/bootstrap action."""
    return {
        "simulated": True,
        "nodes": ["node-1", "node-2", "node-3"],
        "services": [
            "frontend",
            "gateway",
            "checkout",
            "payments",
            "inventory",
            "database",
            "queue-workers",
        ],
        "network": [
            {"source": source, "target": target, "enabled": True} for source, target in EDGES
        ],
        "firewall": [
            {"source": source, "target": target, "allow": True} for source, target in EDGES
        ],
        "database": {"name": "fake-payments-database", "external_connection": False},
        "queue": {"name": "fake-order-events", "purge_implemented": False},
        "checkout_variant": "fixed",
    }


def calculate_checkout(items, variant):
    if variant == "buggy_total":
        return sum(item["amount"] for item in items)
    return sum(item["price"] for item in items)


class SyntheticRuntime:
    """Execute bounded Python requests, not sockets, containers, or external services."""

    def __init__(self, state):
        self.state = state
        self.infrastructure = state.get("sandbox") or logical_infrastructure()
        self.database: dict = {
            "products": {"demo-order": {"stock": 1000}},
            "orders": {},
            "events": {},
        }
        infra = self.infrastructure
        if (
            not isinstance(infra, dict)
            or infra.get("checkout_variant") not in {"fixed", "buggy_total"}
            or infra.get("services") != logical_infrastructure()["services"]
            or any(
                not isinstance(infra.get(name), list) or len(infra[name]) != len(EDGES)
                for name in ("network", "firewall")
            )
        ):
            raise Invalid("Persisted synthetic infrastructure is invalid")
        for name, flag in (("network", "enabled"), ("firewall", "allow")):
            rules = infra[name]
            if any(
                not isinstance(rule, dict)
                or (rule.get("source"), rule.get("target")) not in EDGES
                or type(rule.get(flag)) is not bool
                for rule in rules
            ) or len({(rule["source"], rule["target"]) for rule in rules}) != len(EDGES):
                raise Invalid("Persisted synthetic network rules are invalid")

    def _reachable(self, source, target):
        return all(
            rule[flag]
            for name, flag in (("network", "enabled"), ("firewall", "allow"))
            for rule in self.infrastructure[name]
            if (rule["source"], rule["target"]) == (source, target)
        )

    def _database_request(self, index, operation, total):
        if index >= self.state["backend_capacity"]:
            return {"status_code": 503, "error": "backend_overload"}
        if operation == "payments":
            self.database["orders"][index] = {"total": total}
            return {"status_code": 200, "order_id": index}
        return {"status_code": 200, "stock": self.database["products"]["demo-order"]["stock"]}

    def request(self, index):
        trace = []

        def visit(name, status=200, cause=None):
            trace.append({"service": name, "status_code": status, "error": cause})
            return status == 200

        def edge(source, target):
            if not self._reachable(source, target):
                visit(target, 503, "network_blocked")
                return False
            return True

        def finish(cause, latency):
            status = 200 if cause == "healthy" else 500 if cause == "checkout_bug" else 503
            # A downstream failure becomes the response of each upstream caller.
            if status != 200:
                for item in trace:
                    if item["service"] in {"frontend", "gateway", "checkout"}:
                        item.update(status_code=status, error=cause)
            return {
                "simulated": True,
                "status_code": status,
                "root_cause": cause,
                "latency_ms": latency,
                "trace": trace,
                "body": {"order_total": 25} if status == 200 else {"error": cause},
            }

        visit("frontend")
        for source, target in EDGES[:2]:
            if not edge(source, target):
                return finish("network_blocked", 1400)
            visit(target)
        try:
            total = calculate_checkout(
                [{"price": 10}, {"price": 15}], self.infrastructure["checkout_variant"]
            )
        except KeyError:
            trace[-1].update(status_code=500, error="checkout_bug")
            return finish("checkout_bug", 1800)
        for source, target in EDGES[2:4]:
            if not edge(source, target):
                return finish("network_blocked", 1400)
            if target == "payments" and not self.state["config_valid"]:
                # The invalid new rollout fails 80%; residual old revision serves 20%.
                if index % 5 != 0:
                    visit(target, 503, "deployment_error")
                    return finish("deployment_error", 1800)
            if index >= self.state["backend_capacity"]:
                visit(target, 503, "backend_overload")
                if not edge(target, "database"):
                    return finish("network_blocked", 1400)
                database_result = self._database_request(index, target, total)
                visit("database", database_result["status_code"], database_result["error"])
                return finish("backend_overload", 1400)
            if target == "payments" and index >= self.state["pool_size"]:
                visit(target, 503, "pool_exhaustion")
                return finish("pool_exhaustion", 1200)
            visit(target)
            if not edge(target, "database"):
                trace[-2].update(status_code=503, error="network_blocked")
                return finish("network_blocked", 1400)
            database_result = self._database_request(index, target, total)
            visit("database", database_result["status_code"])
        response = finish("healthy", 80)
        response["body"]["order_total"] = total
        return response

    def workload(self):
        demand = self.state["demand"]
        count = min(demand, 300)
        responses = [self.request(index * demand // count) for index in range(count)]
        failed = [response for response in responses if response["status_code"] != 200]
        causes = {response["root_cause"] for response in failed}
        cause = next(
            (
                name
                for name in (
                    "network_blocked",
                    "checkout_bug",
                    "deployment_error",
                    "backend_overload",
                    "pool_exhaustion",
                )
                if name in causes
            ),
            "healthy",
        )
        service_results = {}
        for name in self.infrastructure["services"]:
            observed = [
                item
                for response in responses
                for item in response["trace"]
                if item["service"] == name
            ]
            service_results[name] = {
                "observed_requests": len(observed),
                "failed_requests": sum(item["status_code"] != 200 for item in observed),
            }
        queue_incoming = demand // 10
        queue_events = list(range(min(demand // 10, 300)))
        queue_delivered: list[dict] = []
        for event in queue_events:
            if not self._reachable("queue-workers", "database"):
                break
            if len(queue_delivered) >= self.state["backend_capacity"] // 10:
                break
            self.database["events"][event] = {"order_event": event}
            queue_delivered.append({"event_id": event, "destination": "fake-payments-database"})
        queue_processed = len(queue_delivered)
        return {
            "root_cause": cause,
            "error_rate": round(len(failed) / count, 4) if count else 0.0,
            "latency_ms": max((response["latency_ms"] for response in responses), default=80),
            "sampled_requests": count,
            "sampled_failures": len(failed),
            "services": service_results,
            "queue": {
                "incoming_rate": queue_incoming,
                "processing_rate": queue_processed,
                "backlog_events": round((queue_incoming - queue_processed) * 10, 4),
                "window_seconds": 10,
                "sampled_events": len(queue_events),
                "delivered_events": len(queue_delivered),
            },
            "response": responses[-1] if responses else self.request(0),
        }


def metrics(state, workload=None):
    workload = workload if workload is not None else SyntheticRuntime(state).workload()
    cause, error, latency = (workload[key] for key in ("root_cause", "error_rate", "latency_ms"))
    relief = state.get("restart_relief_until")
    if relief and utcnow() < datetime.fromisoformat(relief) and cause != "healthy":
        latency = max(100, latency // 2)
    return {
        "latency_ms": latency,
        "error_rate": round(error, 4),
        "pool_utilization": round(min(state["demand"] / state["pool_size"], 1.0), 4),
        "root_cause": cause,
        "healthy": cause == "healthy",
    }


def topology(state, derived, workload):
    """Project a correlated dependency graph from the one persisted service state."""
    demand = state["demand"]
    capacity = state["backend_capacity"]
    scenario = state.get("scenario", derived["root_cause"])
    pressure = scenario == "node_pressure" and capacity < demand
    runtime = SyntheticRuntime(state)
    dependencies = [
        {"source": source, "target": target, "reachable": runtime._reachable(source, target)}
        for source, target in EDGES
    ]
    nodes = [
        {
            "id": f"node-{index}",
            "status": "MemoryPressure" if pressure and index == 3 else "Ready",
            "cpu_utilization": round(min(demand / max(capacity, 1), 1.0), 4),
            "memory_utilization": 0.96 if pressure and index == 3 else 0.45,
        }
        for index in range(1, 4)
    ]
    deployments, pods = [], []
    for index, name in enumerate(
        ("frontend", "gateway", "checkout", "payments", "inventory", "database", "queue-workers")
    ):
        valid = state["config_valid"] if name == "payments" else True
        ready = (
            0
            if not valid
            else 1
            if pressure and name in {"inventory", "database", "queue-workers"}
            else 2
        )
        deployments.append(
            {"id": name, "desired_replicas": 2, "ready_replicas": ready, "config_valid": valid}
        )
        for replica in range(2):
            pods.append(
                {
                    "id": f"{name}-{replica + 1}",
                    "deployment": name,
                    "node": "node-3"
                    if replica >= ready and valid
                    else (f"node-{(index + replica) % 3 + 1}"),
                    "status": "CrashLoopBackOff"
                    if not valid
                    else ("Pending" if replica >= ready else "Running"),
                }
            )
    backend_success = min(demand, capacity)
    payments_success = round(demand * (1 - derived["error_rate"]), 4)
    checkout_success = min(payments_success, backend_success, 300)
    queue_incoming, queue_capacity = workload["queue"]["incoming_rate"], capacity // 10
    queue_processed = workload["queue"]["processing_rate"]
    services = []
    for name, requests, own_capacity, success, latency in (
        ("database", demand, capacity, backend_success, 1400 if demand > capacity else 30),
        ("inventory", demand, capacity, backend_success, 1420 if demand > capacity else 50),
        (
            "payments",
            demand,
            min(state["pool_size"], capacity),
            payments_success,
            derived["latency_ms"],
        ),
        ("checkout", demand, 300, checkout_success, derived["latency_ms"] + 20),
        ("gateway", demand, 300, min(checkout_success, 300), derived["latency_ms"] + 30),
        ("frontend", demand, 300, min(checkout_success, 300), derived["latency_ms"] + 40),
        (
            "queue-workers",
            queue_incoming,
            queue_capacity,
            queue_processed,
            1400 if queue_incoming > queue_capacity else 50,
        ),
    ):
        observed = workload["services"].get(name, {})
        observed_count = observed.get("observed_requests", 0)
        error = (
            round(observed.get("failed_requests", 0) / observed_count, 4) if observed_count else 0.0
        )
        if name == "queue-workers":
            success = workload["queue"]["processing_rate"]
            error = round((requests - success) / requests, 4) if requests else 0.0
        else:
            requests = (
                round(observed_count * demand / workload["sampled_requests"], 4)
                if workload["sampled_requests"]
                else 0
            )
            success = round(requests * (1 - error), 4)
        services.append(
            {
                "id": name,
                "request_rate": requests,
                "capacity": own_capacity,
                "successful_requests": success,
                "error_rate": error,
                "latency_ms": latency,
                "status": "degraded"
                if error > 0
                else (
                    "healthy" if observed_count > 0 or name == "queue-workers" else "not_observed"
                ),
                "observed_requests": observed_count,
                "observed_failures": observed.get("failed_requests", 0),
                "observed": observed_count > 0 or name == "queue-workers",
            }
        )
    return {
        "simulated": True,
        "kind": "single_process_fake_kubernetes",
        "scenario": scenario,
        "version": state["version"],
        "nodes": nodes,
        "deployments": deployments,
        "pods": pods,
        "dependencies": dependencies,
        "services": services,
        "queue": workload["queue"],
        "network": runtime.infrastructure["network"],
        "firewall": runtime.infrastructure["firewall"],
        "checkout_variant": runtime.infrastructure["checkout_variant"],
        "persisted_infrastructure": "sandbox" in state,
    }


class Simulation:
    def __init__(self, repo, settings):
        self.repo, self.settings = repo, settings
        self.state_id = f"service:{settings.service_id}"

    def initialize(self):
        if self.settings.scope_id != "demo-payments-development":
            raise Forbidden("Simulation seed is restricted to development")
        if self.repo.read(self.state_id):
            return
        try:
            self.repo.create(
                {
                    "id": self.state_id,
                    "scope_id": self.settings.scope_id,
                    "type": "service",
                    "service_id": self.settings.service_id,
                    "pool_size": 50,
                    "demand": 90,
                    "backend_capacity": 150,
                    "config_valid": True,
                    "version": 1,
                    "restart_count": 0,
                    "last_remediation": None,
                    "sandbox": logical_infrastructure(),
                }
            )
        except Conflict:
            if not self.repo.read(self.state_id):
                raise

    def snapshot(self):
        state = self.repo.read(self.state_id)
        if state is None:
            raise Unavailable("Run the explicit development seed first")
        if (
            state.get("scope_id") != self.settings.scope_id
            or state.get("service_id") != self.settings.service_id
            or state.get("type") != "service"
        ):
            raise Forbidden("Target scope mismatch")
        if (
            any(
                type(state.get(k)) is not int or state[k] <= 0
                for k in ("pool_size", "backend_capacity", "version")
            )
            or type(state.get("demand")) is not int
            or state["demand"] < 0
            or type(state.get("config_valid")) is not bool
            or type(state.get("restart_count")) is not int
            or state["restart_count"] < 0
        ):
            raise Invalid("Persisted simulation state is invalid")
        workload = SyntheticRuntime(state).workload()
        derived = metrics(state, workload)
        return {
            **state,
            "metrics": derived,
            **derived,
            "topology": topology(state, derived, workload),
            "synthetic": workload,
            "observed_at": timestamp(),
        }

    def inject(self, scenario, principal):
        if (
            self.settings.scope_id != "demo-payments-development"
            or not self.settings.allow_demo_reset
        ):
            raise Forbidden("Development reset is disabled")
        if principal.kind != "human":
            raise Forbidden("Human operator required")
        authorize(principal, "operator", self.settings.scope_id)
        scenarios = {
            "pool_exhaustion": (50, 90, 150, True),
            "healthy": (100, 90, 150, True),
            "deployment_error": (100, 90, 150, False),
            "black_friday": (50, 220, 150, True),
            "node_pressure": (100, 90, 60, True),
            "bad_rollout": (100, 90, 150, False),
            "checkout_bug": (100, 90, 150, True),
            "firewall_block": (100, 90, 150, True),
        }
        if scenario not in scenarios:
            raise Invalid("Unknown scenario")
        state = self.snapshot()
        pool, demand, capacity, valid = scenarios[scenario]
        infrastructure = logical_infrastructure()
        if scenario == "checkout_bug":
            infrastructure["checkout_variant"] = "buggy_total"
        if scenario == "firewall_block":
            infrastructure["firewall"][2]["allow"] = False
        values = {
            "pool_size": pool,
            "demand": demand,
            "backend_capacity": capacity,
            "config_valid": valid,
            "scenario": scenario,
            "version": state["version"] + 1,
            "last_remediation": None,
            "restart_relief_until": None,
            "sandbox": infrastructure,
        }
        self.repo.patch(
            self.state_id,
            [{"op": "set", "path": f"/{k}", "value": v} for k, v in values.items()],
            state["_etag"],
        )
        return self.snapshot()

    def bootstrap(self, principal):
        if self.settings.scope_id != "demo-payments-development" or (
            not self.settings.allow_demo_reset
        ):
            raise Forbidden("Explicit development bootstrap is disabled")
        if principal.kind != "human":
            raise Forbidden("Human operator required")
        authorize(principal, "operator", self.settings.scope_id)
        state = self.snapshot()
        if "sandbox" not in state:
            self.repo.patch(
                self.state_id,
                [
                    {"op": "set", "path": "/sandbox", "value": logical_infrastructure()},
                    {"op": "set", "path": "/version", "value": state["version"] + 1},
                ],
                state["_etag"],
            )
        return self.snapshot()

    def request(self):
        snapshot = self.snapshot()
        return {
            "simulated": True,
            "version": snapshot["version"],
            "observed_at": snapshot["observed_at"],
            "response": snapshot["synthetic"]["response"],
            "sampled_requests": snapshot["synthetic"]["sampled_requests"],
            "sampled_failures": snapshot["synthetic"]["sampled_failures"],
            "metrics": snapshot["metrics"],
        }
