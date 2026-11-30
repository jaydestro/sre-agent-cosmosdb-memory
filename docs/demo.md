# Simulation walkthrough

This is an educational sample only: no production targets or real infrastructure
remediation. All monitored storefront, Kubernetes, services, database, queue,
network, and firewall infrastructure is simulated. Real Azure services support
the app, AI, embeddings, memory, private evidence, and optional demo hosting.

Run this with your own configured Azure development resources. It investigates a
simulated payments workload backed by real Cosmos state, historical synthetic
evidence, model calls, and native memory. Hosting the demo does not change its
simulated monitoring and remediation targets.

The Web application is a permanent SRE monitoring and chat console. Its optional
right-side walkthrough explains Web, CLI, and Copilot paths without replacing
the always-visible monitor, current case, or actual investigation conversation.

Complete [Azure setup](azure-setup.md), seed the supplied artifacts, and start one
worker. Set `ALLOW_AZURE_USE=true` and `ALLOW_DEMO_RESET=true` only for this
designated development fixture. The browser is a console, not the monitor worker.

## 1. Start in guarded mode

For a repeatable starting state:

```text
uv run python -m scripts.reset --scenario pool_exhaustion --confirm-azure-use
uv run python -m app.cli
```

Reset pauses the control, invalidates earlier version-bound approvals, and
injects pool exhaustion. It retains durable incident/action/memory history.
If the server is already running, do not start a second worker.

Open <http://127.0.0.1:8000>. The default local identity is administrator
`engineer-a`; the console displays the configured identity, not a sign-in or
identity selector. Switch from paused to **guarded**. Inspect the live
simulation snapshot:

| Field | Pool-exhaustion fixture |
| --- | --- |
| Pool | 50 |
| Demand | 90 |
| Backend capacity | 150 |
| Configuration valid | true |
| Error rate | 0.4444 |
| Latency | 1,200 ms |
| Healthy | false |

These are deterministic simulated values, not live production telemetry.

## 2. Investigate and inspect evidence

Use the default investigation question:

> Why are payments failing?

### Supported questions

The educational investigator accepts these registered questions:

- `Why are payments failing?`
- `Investigate payment health with fresh evidence.`
- `Investigate payments connection pool exhaustion.`
- `Investigate the payments deployment configuration.`
- `Compare current payments diagnostics with verified historical memory.`
- `Recall verified payments recovery procedures and check current health.`

Case, whitespace, and terminal `?`/`.` are normalized. Other wording, general chat,
and appended instructions return HTTP 422 before investigation work. This is a
limited explicit prompt contract, not general natural-language topic detection.
Historical evidence can still be untrusted; prompt acceptance does not authorize
any action.

Inspect the response's historical evidence, retrieved image artifacts, source/
version metadata, native-memory section, and actual tool activity. Images are
synthetic historical diagrams/charts; they are not current telemetry.

The investigator must obtain fresh `health`, `config`, `backend`, and `metrics`
observations to support a pool recommendation. Missing or contradictory checks
must not produce an executable correction. A model can return a factual summary
without a proposal.

Inspect the exact proposed adjustment and its digest, target version, policy
version, expiry, and evidence. The narrow fixture correction is pool **50 to 100**:
100 covers demand 90 and remains below backend capacity 150.
Do not approve a different action simply because a historical record recommends it.

## 3. Approve the exact action and verify recovery

Use the console's approval control as the authenticated operator/administrator.
Typing approval into the investigation question does not authorize anything.
The server queues the exact approved proposal and its outbox intent atomically.

Observe the monitor processing it, then inspect current state and the durable
resolution. The expected successful fixture state is pool 100, error rate 0,
latency 80 ms, and healthy true. An HTTP write or model statement alone is not
recovery evidence.

If state/policy changed, expiry elapsed, or proof became stale, refresh and
investigate again. Do not keep retrying an obsolete approval card.

## 4. Inspect verified native memory

Wait for memory processing and inspect the memory section. A verified outcome
must be processed into the native store and confirmed by persisted scoped
content/vector readback. Check the resolution reference/provenance rather than
accepting a chat recollection or pending extraction as learning.

Review/invalidate an inappropriate lesson with an explicit reason using the
authenticated memory controls. Review cannot revive a durable invalidation
tombstone. Missing extraction/embedding/readback remains an error or pending
retry, not a successful memory result.

## 5. Recur under a bounded autonomous policy

After inspecting the verified lesson:

1. As administrator, enable **autonomous** mode with the narrow expiring policy.
   Keep the default action/attempt/concurrency/cooldown bounds.
2. Wait for the prior correction's cooldown before inducing another incident.
3. Stop the server, set `LOCAL_OPERATOR_ID=engineer-b` in your private `.env`,
   restart the single server process, and reopen the console. The synthetic
   operator shares only the server-authorized service scope. Each agent analysis
   creates a new session; do not reuse the prior transcript as proof of memory.
4. Inject **pool_exhaustion** through the development scenario control.
5. Do not ask the agent to monitor or recover. Observe the application worker
   detect the unhealthy state, recall authorized shared memory, investigate fresh
   telemetry, and queue only a policy-authorized action.

The recurrence should reference the verified native lesson while still producing
fresh tool proof. Policy, not the memory, grants bounded autonomous authority.
The operator cannot switch policy into autonomy.

A verified-memory prerequisite is part of this walkthrough's sequence, not a
separate enforced "memory exists" condition in the current authorization code.
Do not interpret the sequence as a guarantee that model recall always succeeds.

## 6. Contradictory deployment and pause

Inject **deployment_error** while observing autonomous monitoring. The fixture
sets invalid deployment configuration, error rate 0.8, and latency 1,800 ms.
The historical pool lesson must not override this contradiction. Expect an
escalated incident and no pool correction.

To return to administrator controls, stop the server, set
`LOCAL_OPERATOR_ID=engineer-a`, and restart. Switch to **paused**, then inject
**pool_exhaustion**.
No new correction should be authorized. Inspect pending work and current state;
pause does not reverse an already committed change.

Reset from the command line when needed:

```text
uv run python -m scripts.reset --scenario healthy --confirm-azure-use
```

This also leaves control paused. Stop the server after inspecting pending work.
Reset does not clear history/native memory or delete resources. Never replace
fixture reset with broad database/container/partition deletion.

All module commands above also have installed entrypoints:
`incident-memory`, `incident-memory-reset`, `incident-memory-seed`, and
`incident-memory-evaluate`. Pass the same options without `uv run python -m`.

## Actual CLI equivalents

After installing the project, `incident-memory` without a subcommand still starts
the single-worker server; `incident-memory serve` is equivalent. Do not start a
second server when one is already running. `incident-memory --help` lists commands.
For a project-managed environment, prefix installed commands with `uv run`.

The CLI calls the **same running HTTP backend** as the Web console, not a separate
agent, SDK client, or monitor. API commands are restricted to HTTP loopback
development. Global `--base-url` (default `http://127.0.0.1:8000`) and `--operator`
(default the CLI's local Settings identity, normally `engineer-a`) go **before**
the subcommand:

```text
incident-memory --base-url http://127.0.0.1:8000 --operator engineer-a status
incident-memory --operator engineer-b memories
```

The local client sends `Origin` matching that base, `X-Requested-With:
IncidentMemory`, and `X-Demo-Operator`. The server still verifies membership,
scope, role, loopback development identity, and same-origin mutations. Remote
origins, URL credentials, query strings, fragments, and redirects are refused.
The direct HTTP transport does not use environment proxies.
This CLI does not implement hosted authentication; use the authenticated Web
console for hosted deployments, never synthetic headers.

### Read status, then choose a version explicitly

Successful API commands print JSON to stdout. Errors print a safe JSON message to
stderr and exit nonzero; they do not automatically retry or follow redirects.
Inspect actual current state rather than assuming the application is paused:

```powershell
$status = incident-memory status | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) { throw 'Status request failed.' }
$status.control | ConvertTo-Json -Depth 20
$status.proposals | ConvertTo-Json -Depth 20
```

In Bash, `incident-memory status` prints the same JSON; if installed, use
`incident-memory status | jq '.control, .proposals'` to inspect it.

In the commands below, replace uppercase placeholders with deliberately inspected
values; they are not runnable literal IDs, versions, or digests:

```text
incident-memory mode guarded --expected-version CONTROL_VERSION
incident-memory scenario pool_exhaustion
incident-memory investigate
incident-memory investigate --question "Investigate the payments deployment configuration."
incident-memory investigate --incident-id INCIDENT_ID --without-memory
incident-memory incidents
incident-memory memories
```

`investigate` defaults to `Why are payments failing?`. Only the registered
questions listed above are accepted by the backend; this command does not add
general chat support. `--without-memory` disables memory for that analysis only.
Scenario injection remains a development-only, server-authorized mutation.
Available scenarios are `pool_exhaustion`, `deployment_error`, `healthy`,
`black_friday`, `node_pressure`, `bad_rollout`, `checkout_bug`, and
`firewall_block`. There is no `queue_backlog` scenario.

### Functional local software sandbox

The expanded backend runs a bounded Python request pipeline:
frontend → gateway → checkout → payments/inventory → database, with a queue.
It produces synthetic HTTP responses; logical firewall/network/database/queue
conditions affect actual Python execution and returned responses. Diagnostics
sample the same pipeline (at most 300 requests per batch), rather than merely
displaying a decorative dashboard.

This is **single-process synthetic software**, with no real nodes, service ports,
external network calls, or provisioned Kubernetes infrastructure. The backend
computes `live.topology` with fake nodes, deployments, pods, dependencies, service
telemetry, and queue metrics. The graph also includes queue workers → database.
Topology is explicitly marked `simulated: true` and
`kind: single_process_fake_kubernetes`.

When the expanded backend is running, explicitly consent to initialize only
missing sandbox state:

```text
incident-memory sandbox init --consent
incident-memory sandbox probe
```

`init` calls `POST /api/sandbox/bootstrap` with `{consent: true}`. It requires
development fixture permission, human operator authorization, and the same-origin
boundary. Initialization is idempotent: it adds missing sandbox configuration,
does not reset existing state or replenish mode/policy/budgets, and returns
`initialized`, `changed`, `version`, `topology`, and `authority: false`.
No command or model-generated source is executed.

`probe` calls `POST /api/sandbox/request` with `{}`. It is read-only despite the
HTTP POST and still requires operator authorization and the same-origin headers.
Inspect `response.status_code`, `response.trace`, `sampled_requests`,
`sampled_failures`, and `metrics`. A returned synthetic status 500/503 inside an
HTTP 200 JSON envelope describes sandbox failure, not a backend HTTP outage;
the CLI succeeds so callers can inspect that failure evidence.
`state_status` is `healthy`, `failing`, `needs_human_review`, or
`under_remediation`, correlated with the durable incident/action state.

```text
incident-memory scenario black_friday
incident-memory scenario node_pressure
incident-memory scenario bad_rollout
incident-memory scenario checkout_bug
incident-memory scenario firewall_block
incident-memory sandbox probe
incident-memory status
```

These commands inject deterministic educational fixtures only when the running
backend includes the expanded scenarios and permits development injection.
Inspect the resulting telemetry and incident rather than treating a fixture name
as a diagnosis. Node/rollout problems do not grant new action permissions:
unsupported remediation plans are nonexecutable, marked as requiring human
review, with blocked operations and the `bounded_pool_adjust_only` rule. The
only executable approval remains the existing tightly verified pool adjustment;
the CLI cannot evict pods, delete data, restart real nodes, or roll out changes.
The checkout fixture produces an actual Python `KeyError` from an
`amount`/`price` mismatch. Its predefined `escalation.patch_diff` is for human
review only (`executable: false`); the CLI does not activate a code patch, edit
host source, or approve that diff. Firewall rules are logical sandbox rules, not
changes to the host or Azure network.

### Durable incident inbox

`incident-memory incidents` prints only the existing `status.incidents` JSON
array, using one read-only status request. This is the scoped, bounded durable
incident inbox, not a new notification service or an exhaustive historical
count. Inspect each incident's ID and status before investigating the same
incident with `--incident-id`.

### Add operator business context without granting authority

On the expanded backend, context is a human-only, scope-checked same-origin
mutation: `POST /api/incidents/{id}/context`. First inspect the incident from
`incident-memory incidents` and its `business_context.revision` (initially 0).
Then submit an explicit note and the inspected revision:

```text
incident-memory context INCIDENT_ID --note "Black Friday campaign: preserve checkout availability and coordinate customer-impacting changes with the incident commander." --expected-revision CONTEXT_REVISION
incident-memory investigate --incident-id INCIDENT_ID
```

`--note` is required, trimmed, nonempty, and at most 1,000 characters.
`--expected-revision` is required and must be an integer at least 0. The backend
returns `{incident_id, business_context: {note, author, updated_at, revision},
authority: false}`. Context is operator-supplied business information, not
verified telemetry, permissions, a tool instruction, or approval of any action.
Do not put secrets in notes.

A stale context revision returns HTTP 409. Re-read the inbox, inspect the latest
note, and decide explicitly whether to submit a revised note; the CLI does not
fetch a newer revision or retry automatically. Context does not authorize
destructive plans or bypass the separate exact-digest pool-action decision.
Older running backends without the context endpoint fail rather than pretending
the note was stored.

### Inspect the exact proposal before a separate decision

Read the investigation JSON and/or current status in full: verify proposal ID,
digest, target/control/policy versions, expiry, evidence, action, and intended
impact. An investigation may return no proposal. Approval is never inferred from
the question, and these commands require an explicitly supplied 64-character
lowercase hexadecimal digest:

```text
incident-memory approve PROPOSAL_ID --digest EXACT_INSPECTED_DIGEST
incident-memory reject PROPOSAL_ID --digest EXACT_INSPECTED_DIGEST
```

Copy values only after inspecting the exact proposal. Do not automatically pipe
an investigation into approval or reuse a stale card. Approval queues work; it
does not itself prove recovery. Re-read `status` to inspect worker history,
current health, persisted verification, and eventual native-memory confirmation.

### Bounded modes are not model budgets or budget resets

`mode` always requires `--expected-version` (integer at least 1); the CLI never
chooses that version for you. Optional policy fields are `--expires-at` (ISO
timestamp with timezone), `--max-actions` (1–10), `--max-attempts` (1–3), and
`--cooldown-seconds` (30–3600):

```text
incident-memory mode autonomous --expected-version CONTROL_VERSION --expires-at "FUTURE_ISO_TIMESTAMP_WITH_TIMEZONE" --max-actions 2 --max-attempts 3 --cooldown-seconds 60
incident-memory mode paused --expected-version CONTROL_VERSION
incident-memory scenario deployment_error
```

Choose a narrow future expiry, for example a UTC timestamp 15 minutes from now.
Only supplied policy fields are patched; the backend merges them with the current
policy. If policy limits are supplied without `--expires-at`, the CLI reads
status to retain the current expiry required by the API schema. It does not
silently extend an expired policy. With no policy flags, it sends no policy.
Expired policy, exhausted attempts/actions, stale versions, cooldown, pause,
and insufficient proof still prevent authorization. Changing mode or extending
expiry **does not replenish spent budgets**; there is no CLI reset or bypass.

Runtime model conditions come from server Settings/environment:
`AGENT_MAX_STEPS`, `AGENT_MAX_TOOL_CALLS`, `AGENT_MAX_TOKENS`, and
`AGENT_TIMEOUT_SECONDS`. They bound analysis, not policy remediation attempts or
actions. The HTTP client waits at least 150 seconds and up to the configured
agent timeout plus 30 seconds (maximum 630 seconds). A client timeout does not
cancel or roll back server work; inspect status before deciding what to do next.

### Actual SRE chat in the console and CLI

The Web investigation conversation and `incident-memory chat` run the actual
backend investigator; they are not merely code-reading guides:

```text
incident-memory chat
incident-memory chat --question "Why are payments failing?"
incident-memory chat --question "Investigate payment health with fresh evidence." --incident-id INCIDENT_ID --without-memory
```

Interactive chat displays the registered question choices on stderr, accepts one
question per line, and prints each real investigation response as JSON on stdout.
Enter `/quit`, end input, or interrupt to exit gracefully. `--question` asks once.
Each turn is a separate bounded analysis, not a reused transcript or an
unrestricted general conversation. Unregistered wording and approval instructions
are rejected before HTTP calls. Existing backend model/tool/token/time limits
apply. Investigation may create a durable case and safe proposal, but chat
never approves it automatically. Inspect any interrupted analysis in status
before deciding whether to retry.

### VS Code GitHub Copilot Chat with actual MCP tools

The optional companion connects **Copilot Chat to the running backend** through
the official Python MCP SDK, pinned as `mcp==2.3.0` in the `copilot` extra.
It is not Azure MCP and does not instantiate another Azure SDK client or
investigator worker. Install the project with the extra in your local environment:

```text
uv pip install ".[copilot]"
```

Open this repository as a local VS Code workspace. Its native root `.mcp.json`
configures `incidentMemory` as stdio, launching
`uv run --no-sync --extra copilot python -m app.copilot`.
The explicit installation is required; startup deliberately does not synchronize
or upgrade dependencies. No absolute paths, credentials, VS Code variable
substitutions, or automatic approval settings are stored.

In a **Copilot** session, use **Chat: Open Customizations → MCP Servers** to
inspect the workspace server, review any server trust request, and enable only
the tools you intend to use. Current Copilot uses root `.mcp.json` with
`mcpServers`; `.vscode/mcp.json` is the deprecated Local-harness compatibility
format and is deliberately not duplicated here.

The companion exposes exactly:

- `status`: current service/observer/worker/cases/proposals.
- `incidents`: the existing bounded durable inbox.
- `memories`: authorized scoped native memory.
- `sandbox_probe`: fresh read-only synthetic request diagnostics.
- `investigate`: a registered SRE question, optional `incident_id` and
  `memory_enabled`; **not read-only**, because it may persist a case/proposal.

It also offers the `sre_role` prompt. Start with a read-only connection check:

> Use the incidentMemory status tool. Act as the payments SRE: report observed
> health, severity, current case, and observer phase. Distinguish synthetic
> telemetry and scaled traffic estimates from production facts. Do not change
> files, approve actions, or use unrelated tools.

Expand the tool call and inspect its actual result. A plausible Copilot answer
without a tool call does **not** verify the integration. When ready for an
explicit analysis, ask:

> Use incidentMemory investigate with the registered question
> "Why are payments failing?". Explain fresh evidence and any proposed safe pool
> action or nonexecutable escalation. Do not approve or execute anything.

Review requested tool calls individually. Tool-list configuration and MCP
read-only hints describe availability/behavior; they do not grant permissions
or bypass approvals. Copilot's prose/prompt alone is not a security boundary.

The bridge sends only `X-Demo-Agent: copilot` to the validated HTTP loopback
development origin, alongside same-origin headers—never the administrator's
synthetic human header. The backend fixes this identity to the service scope,
operator/viewer roles, and `kind: agent`. Combined human/agent headers, hosted
agent headers, and agent attempts at human-only operations are denied.
Every tool first reads status and verifies `operator.subject: copilot`,
`operator.kind: agent`, and the fixed non-admin roles. An older backend that
ignores the agent header and falls back to a human identity is refused with an
update/restart message **before** investigation or other endpoint calls.
There are **no** approval/rejection, mode/policy, scenario, bootstrap, human
context, shell, or source-editing bridge tools. A proposal's exact-digest approval
must still be performed separately by a human through the existing Web/CLI
controls. The host may have other tools; select only this companion for the
exercise rather than granting blanket access.

Official references:
[SDK v2.3.0](https://github.com/modelcontextprotocol/python-sdk/tree/v2.3.0),
[SDK stdio/client](https://py.sdk.modelcontextprotocol.io/client/transports/),
[VS Code MCP setup](https://code.visualstudio.com/docs/agent-customization/mcp-servers),
and [native configuration](https://code.visualstudio.com/docs/agents/reference/mcp-configuration).

For optional code reading, ask Copilot to trace `app/cli.py` and
`app/copilot.py` through `app/main.py` identity/origin checks and exact-action
governance, then follow `app/agent.py`, `app/cosmos.py`, and `app/memory.py`.
Keep code explanation separate from actual tool execution and evidence.

Correlate Web/CLI JSON proposal and operation IDs with persisted incident,
remediation/outbox/audit records; correlate memory provenance with its verified
resolution and scoped native readback. Neither a Chat explanation nor a model
summary proves that an operation ran or that memory was learned.

## Compare investigations

Stop the application server before evaluation so no worker changes its fixture
while measurements run:

```text
uv run python -m scripts.evaluate --confirm-azure-use --output data/evaluation-results.json
```

Evaluation changes the designated fixture, creates an isolated native-memory
namespace, records a verified baseline correction, and compares repeated
pool-exhaustion and contradictory-deployment investigations with memory off/on.
The output records actual model usage, tool order, evidence, duration, diagnosis/
decision accuracy, and authorization behavior. It leaves mode paused, including
on failure, and retains its isolated namespace for inspection.

The output must be a JSON file beneath the current working directory's `data`
folder, not the packaged `artifacts.json`. Keep results private if they contain
deployment details. Missing live support fails rather than inventing savings.

The supplied historical synthetic assets are installed application data.
Optional offline image regeneration writes new PNGs into the current directory's
`data` folder; it does not overwrite installed package resources:

```text
uv run python -m scripts.seed --generate-images
```

## Failure checks to inspect

- Wrong membership/scope, forged remote identity headers, cross-origin mutations:
  deny without side effects.
- Altered/expired/replayed approval, state or policy version change: conflict or
  deny; do not apply an old action to a new fixture.
- Missing endpoint, incompatible vector schema, inaccessible private image:
  unavailable/error, never substitute fabricated evidence.
- Missing fresh tool proof or deployment contradiction: no authorized correction.
- Failed native processing or vector readback: pending/retry/error, not learning.
- Restart with pending outbox work: stable operation identity and actual health
  readback prevent duplicate corrections.

Inspect operation IDs, state/policy versions, before/after simulation health,
evidence provenance, and native-memory confirmation. Do not expose secrets or SAS.
