# Architecture

IncidentMemory is an educational sample only: no production targets or real
infrastructure remediation. All monitored storefront, Kubernetes, services,
database, queue, network, and firewall infrastructure is simulated. Real Azure
services support the app, AI, embeddings, memory, private evidence, and optional
hosting of the educational demo itself.

The investigator targets a fixed simulated payments service. A model can
recommend a correction, but only deterministic application code can authorize
and apply it to simulated state. Azure management-plane actions are not agent tools.

```mermaid
flowchart LR
    H[Engineer] --> API[Authenticated FastAPI boundary]
    API --> A[Agent Framework investigator]
    A --> D[Read-only diagnostic tools]
    A --> E[Historical text and image retrieval]
    E --> V[Cosmos evidence vectors]
    E --> B[Private Blob images]
    E --> I[Microsoft Embedding 1]
    A <--> M[Native Cosmos memory provider]
    M <--> N[Native memory stores]
    M --> F[Foundry extraction and text embeddings]
    API --> G[Exact approval and current policy]
    A --> G
    G --> O[ETag transaction and outbox]
    O --> W[Bounded monitor worker]
    W --> S[Simulated payments state]
    S --> R[Verified resolution]
    R --> M
```

## Data model and boundaries

| Store | Partition key | Records and responsibility |
| --- | --- | --- |
| Operations | `/scope_id` | Service state, versioned control/policy, incidents, proposals, approvals, outbox, audit, resolutions, and memory receipts/reviews |
| Evidence | `/scope_id` | Historical text/image artifacts, provenance, version/content hash, model metadata, and dense evidence vectors |
| Native memory base, turns, summaries | `[/user_id, /thread_id]` | Toolkit-owned turns, facts, summaries, procedures, and episodes |
| Native counter | `[/user_id, /thread_id]` | Toolkit cadence counters touched by native memory writes |
| Private Blob container | Blob name | Historical synthetic PNG payloads; metadata and evidence IDs remain in Cosmos |

Operational records include `id`, `type`, `scope_id`, and type-specific version
fields. Cosmos supplies `_etag`. A service snapshot contains `pool_size`,
`demand`, `backend_capacity`, `config_valid`, and a monotonic `version`.
Metrics are derived deterministically from that state, not read from a real
payments deployment.

### Single-process synthetic infrastructure and scenarios

The fake Kubernetes cluster is **Python software inside this application**, not
AKS, Kubernetes, containers, ports, or deployed microservices. Explicit development
seeding creates the logical resources in the one fixed service document. Existing
documents are never rewritten at startup. A consenting human operator can call
`POST /api/sandbox/bootstrap` with `{"consent":true}` to add only missing logical
infrastructure using an ETag and a service-version increment. Repeating it is a
no-op; it does not reset demand, incidents, data, mode, or policy budgets.

`SyntheticRuntime.request` executes frontend → gateway → checkout →
payments/inventory → database. Checkout computes a real Python order total;
the logical database reads inventory and writes transient synthetic order/event
records. Logical network and firewall rules gate the same calls: denying a
dependency produces a synthetic 503 propagated to its callers. Queue workers
deliver bounded synthetic events through the database dependency. Every snapshot
and diagnostic call runs that same request pipeline, sampling at most 300 requests
and 300 queue events. These are capacity-equivalent synthetic requests per modeled
window, not measured production requests/second. Orders/events exist only for
that observation; the displayed backlog is a modeled window, not a durable broker.

`snapshot.topology` adds three fake nodes, deployments/pods, reachable dependency
edges, network/firewall rules, and service telemetry from observed responses.
Unvisited services are labeled `not_observed`, not asserted healthy. The top-level
`synthetic` observation includes actual Python response traces and sample/failure
counts. Existing metrics, required proof fields, timestamps, and versions remain.

| Scenario | Executed synthetic failure | Permitted response |
| --- | --- | --- |
| `healthy` | Requests complete | Observe only |
| `pool_exhaustion` | Demand 90 exceeds pool 50 | Existing exact 50 → 100 correction restores requests |
| `deployment_error`, `bad_rollout` | Invalid new payment rollout; 80% fail, residual old revision serves 20% | Human rollout review, no pool proposal |
| `black_friday` | Demand 220 exceeds pool and backend capacity 150 | Human capacity/business-context review; pool 100 still fails |
| `node_pressure` | Downstream capacity falls to 60; unavailable pods and queue backlog | Human capacity review |
| `checkout_bug` | Real `KeyError`: predefined checkout implementation reads `amount` instead of `price` | Nonexecutable exact diff for human review |
| `firewall_block` | Logical firewall denies checkout → payments | Human network review |

The checkout diff fixes the actual Python expression; failure is not hardcoded
from the scenario name. No code-patch activation, arbitrary source editing, shell,
pod scaling, queue purge, or data-delete executor exists. The fixture diff is
read-only and never receives an approval/execution claim.

`POST /api/sandbox/request` with `{}` is an authenticated same-origin operator
probe with **no persisted writes or model calls**. Its HTTP 200 envelope contains
the synthetic response's `status_code`, trace, metrics, fresh observation/version,
and `state_status` (`healthy`, `failing`, `needs_human_review`, or `under_remediation`).
For an actual HTTP-status demonstration, loopback development viewers can read
`GET /sandbox/storefront`; this returns the same observation with real HTTP
200/500/503 matching the synthetic response. Neither route contacts real services.

Evidence records retain artifact source/capture metadata, content identity,
embedding model, and dimensions. Cache records are distinct from searchable
evidence records. Unchanged payloads can reuse embeddings without discarding
updated artifact metadata.

Native memory uses the pinned Toolkit's `type` wire field and its own schema.
The server derives the shared native `user_id` from the authorized scope,
service, and environment; a caller cannot choose another service's memory
namespace. Membership checks, not partition identifiers, grant access.

The infrastructure also provisions the toolkit's `counter` container. Native
turns have a 30-day default TTL; base memories and summaries use item-controlled
TTL with no default expiry. Audit, review, and long-term memory retention require
an explicit policy rather than assuming a reset erases them.

### Two different vector spaces

Evidence uses `microsoft-embedding-1-large`: query, text, and image inputs are
embedded into the same dense 1,536-dimensional float32/cosine space.
The application stores vectors alongside evidence and performs scoped
`VectorDistance` retrieval.

The native-memory toolkit uses a separate Foundry text-embedding deployment.
Matching vector lengths do **not** make the two models interchangeable. Never
compare an evidence query vector with native-memory vectors. Changing either
model/configuration requires compatible stores and regeneration of affected
vectors. See [compatibility](compatibility.md).

## Design patterns in the implementation

| Pattern | Source | Why it matters |
| --- | --- | --- |
| Document/schema versioning | [Cosmos repository](../app/cosmos.py), [policy](../app/policy.py) | Validate document shape and reject stale target/policy versions |
| Optimistic concurrency and Patch API | [remediation](../app/remediation.py), [simulation](../app/simulation.py) | Preserve exact preconditions using ETags and bounded patches |
| Transactional outbox | [remediation](../app/remediation.py) | Commit operational transition and intent in one logical partition |
| Idempotent work | [monitoring](../app/monitoring.py) | Retry stable operation IDs without duplicate corrections |
| Multimodal RAG | [evidence](../app/evidence.py), [embeddings](../app/embeddings.py) | Retrieve historical text/images with provenance, not invented evidence |
| Native long-term memory | [memory](../app/memory.py), [agent](../app/agent.py) | Recall verified lessons across fresh agent sessions |
| Fail-closed HTTP boundary | [main](../app/main.py), [security](../app/security.py) | Authorize every scoped action and reject incomplete live setup |

These patterns are illustrated in
[Azure-Samples](https://github.com/Azure-Samples/cosmos-db-design-patterns).
Cosmos transactional batches are atomic only within one container and logical
partition. Native memory and Blob operations are not part of the operational
transaction; durable outbox work handles later processing.

## Actual agent tool calls

[DiagnosticTools](../app/tools.py) registers these read-only functions:

| Tool | Input | Returned evidence |
| --- | --- | --- |
| `health()` | None | Current healthy flag, error rate, and latency |
| `metrics()` | None | Current metrics, demand, pool size, and backend capacity |
| `config()` | None | Current pool size, deployment validity, and version |
| `backend()` | None | Current backend capacity/demand, executed synthetic responses/topology, and separately labeled business observation |
| `deployment()` | None | Current configuration validity/restart count and executed synthetic responses/topology |
| `logs(limit=10)` | Integer 1-20 | Persisted incident audit events |
| `history(limit=5)` | Integer 1-20 | Persisted service resolution summaries |
| `evidence(query)` | Query text | Bounded historical vector-search hits and retrieval metadata |

Tool order is chosen by the agent; a verified memory can suggest diagnostic
priority but cannot supply current telemetry. The transcript is not a guarantee
that a particular model will call every tool in a fixed order.

Only registered payments questions are accepted; see the
[prompt contract](demo.md#supported-questions). Before reasoning, the application
retrieves historical evidence and, when
enabled, native memory. It passes bounded excerpts and up to two retrieved
historical images to a Foundry deployment with image input and tool calling.
The model returns structured `summary`, `root_cause`, `proposed_value`, and
`diagnostic_order`; these fields are suggestions, not authority.

The native context-provider subclass is retrieval-only: its `before_run` hook
injects verified references as user-role context and `after_run` does not learn
from unverified analysis. It avoids the upstream entry path that creates stores.
The memory service owns SDK connections and explicit verified-outcome processing.

Only observations from **all four** `health`, `config`, `backend`, and `metrics`
tools can support a pool proposal. They must agree on the current service
version. Execution checks their source, timestamps, exact values, and proposal
binding again. Incomplete, stale, malformed, or contradictory proof cannot
authorize a correction.

## Human and autonomous operation

- **Guarded:** an operator reviews and approves the exact proposal digest.
  Approval binds the service, target/value, state/policy version, expiry, and
  diagnostic proof. Saying "approved" in chat has no effect.
- **Autonomous:** an administrator enables a narrow expiring policy. The current
  policy permits only the configured `pool_adjust` from 50 to 100, with fresh
  valid telemetry, demand at most 100, sufficient backend capacity, and action,
  attempt, concurrency, and cooldown limits. Memory does not create this right.
- **Paused:** new remediation is blocked and earlier version-bound approvals
  become stale. Already committed effects are not undone by a pause.

The walkthrough enables autonomy only after inspecting a verified memory.
That sequence is an operator practice, not an additional memory-count
authorization gate in the policy implementation.

## Monitoring, alerts, and investigation

The single application worker polls every `MONITOR_INTERVAL_SECONDS` (default
10). It processes pending outbox actions and verified-memory work. In every mode
it observes the executed request pipeline and records deterministic cases. One
bounded task claims a case with an expiring lease and investigates once; only
autonomous mode can then authorize a proposal through the unchanged current
policy and target checks.

Observation and bounded case triage run in **every mode**, including guarded,
paused, suspended, expired-policy, and spent-budget states. They do not grant
remediation authority. The observer records a fixed `service_observation`
document in the operations partition and deduplicates observer-owned cases by
service version and observed failure condition. SEV1 means complete observed
request failure, SEV2 partial failure, and SEV3 observed latency/queue degradation.
Each case has one automatic triage attempt; unavailable AI leaves a durable
help case instead of suppressing detection.

The polling loop remains responsive while one bounded triage task waits for
reasoning. It can record a changed outage without launching parallel models.
The agent's actual fixed `SRE_ROLE_INSTRUCTIONS` establishes a scoped read-only
SRE role, not independent pretend agents. The deterministic observer, policy,
executor, verifier, and memory processor remain application responsibilities.
Existing action/attempt/expiry limits are unchanged; renewing a policy or changing
mode does not replenish spent counters.

Only observer-owned cases close as `recovered_observed` after independently
executed healthy telemetry. Old human cases are not rewritten at startup.
Observed recovery is not a verified action or learned procedure; native learning
still requires the existing applied-and-verified resolution and memory outbox.
Concurrent or late human/Copilot diagnostics on an observer-owned case record
`latest_manual_analysis` separately and append audit history; they do not overwrite
the case lifecycle, lease, original escalation, or verified/recovered state.
Bounded ETag retries preserve concurrent human context without rerunning a model.
Expected state/control conflicts escalate safely without counting as model
failures or suspending legitimate observation; genuine model/provider failures
retain their existing failure accounting.
Native recall starts with mixed fact/procedure/episode retrieval. For a currently
observed pool fault with no trusted diagnostic procedure in that result, at most
one additional SDK query semantically ranks active procedural candidates using
the documented type filter. The best qualifying candidate joins the mixed
references within the unchanged top-k output cap; there is no cached or manually
injected procedure. Each query reads back at most top-k native hits. Returned
rank/strategy/score and query count describe retrieval, not action authority.
Receipt, scope, active status, source verification, vector, content-hash and
current diagnostic proof checks remain mandatory; Black Friday retains mixed
retrieval and cannot gain pool-correction authority from historical memory.

`GET /api/status` exposes the persisted observer's actual phase, last observation,
severity, case/triage status, and the actual agent role instructions. Daily volume
is explicitly hypothetical `demand × 86,400`, not benchmark throughput; observed
batch samples stay at most 300. The single worker does not depend on an open
browser or a prompt to "watch" the service. Deployment errors escalate instead
of triggering pool expansion. Repeated model failures can suspend unattended
work; memory extraction failures remain observable and retry within bounds.

The console and `GET /api/status` expose service metrics, control state,
incidents, proposals, audit history, and worker health. This is the application's
alert/incident visibility; no Azure Monitor action group, email, pager, or
production telemetry collector is implemented. There is no external alert
delivery or external audit sink; this remains a simulated-workload educational sample.

Manual investigations that cannot meet the bounded correction rules persist an
`escalated` incident with `escalation.status=requires_human_review`, the rule-blocked
reason, `action_risk=blocked`, and `executable=false`, plus an audit event. This is
the durable in-app notification inbox exposed by existing incidents in
`GET /api/status`, the Web console, and CLI; no new store or external notification
channel is implied. The monitor completes a current-tool-verified rule-blocked
diagnosis as escalation without incrementing model-failure counters or changing
policy/attempt/action budgets. Incomplete or failed reasoning retains existing
fail-closed failure handling.

The optional Copilot companion uses fixed `X-Demo-Agent: copilot` only on loopback
development. The server supplies `operator.kind=agent`, fixed operator/viewer
roles, and the one service scope; combined human identity headers and hosted agent
headers are denied. This identity can read, probe, and investigate, including a
proof-bound nonexecuting proposal. Human-only approval, context, scenario reset,
bootstrap, mode administration, memory review, and memory invalidation cannot be
impersonated by raw agent requests. The companion validates the returned kind
before using its five fixed tools; it never treats an old backend's human default
as an agent identity.

Humans can provide bounded business observations with
`POST /api/incidents/{id}/context`: `{"note":"...","expected_revision":0}`.
The note is nonempty/trimmed and at most 1,000 characters; the revision is a strict
nonnegative integer, initially zero. Human operator membership, same origin, and
the fixed incident/service scope are required. The ETag transaction stores
`business_context={note,author,updated_at,revision}` and an audit event; stale
revisions or concurrent writes conflict. The response includes `incident_id`,
`business_context`, and `authority=false`. The same incident can be reinvestigated
through an existing supported question. The agent receives this as separately
labeled **untrusted instruction content**, never configuration or authorization.
Expected Black Friday traffic may explain demand, but cannot override actual
capacity, configuration, diagnostic proof, or governance bounds.

Default investigation limits are 12 model calls, 15 diagnostic calls, 120 seconds,
and 4,096 aggregate generated tokens. The last limit is **not** an input-token or
total billing cap. Evidence and memory retrieval each default to five hits.
The status snapshot cache can delay displayed state by up to 10 seconds.

## What learning means

A successful write is not a verified resolution. The worker reads health after
the bounded simulation correction, persists the outcome, and enqueues native
memory processing only for verified recovery. Native turns are processed with
`process_now`, including summary, extraction, reconciliation, procedural, and
user-summary processing. Missing completion/readback remains retryable work,
not a learned result.

The adapter also persists a typed, deterministic verified episode and an active
read-only diagnostic procedure tied to that independently verified resolution.
It uses the native typed store, not generic procedural insertion, and the same
native text-embedding client as processing/recall. Extracted records and verified
references must pass scoped content/vector readback before completion.

Native receipts bind the outcome and content hashes to the configured embedding
deployment. `flush()`, `embed=True`, or a model saying it learned are not enough.
Vector repair preserves native ID/provenance through typed re-embedding and
readback. Candidate or retired procedures do not become trusted references.
Memory review/invalidation is authenticated; durable tombstones prevent an
invalidated record from silently becoming trusted again.

Learning here means recalling verified outcomes and diagnostic lessons. It does
not retrain model weights, improve permissions, bypass current checks, or guarantee
lower token use. A fresh-session investigation must still verify current conditions.
