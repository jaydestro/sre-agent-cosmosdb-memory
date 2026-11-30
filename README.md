# IncidentMemory

IncidentMemory is an educational SRE agent application built with
Azure Cosmos DB, Microsoft Embedding 1, and Microsoft Agent Framework native
memory. It continuously observes a functional synthetic storefront, records
outages, investigates fresh telemetry against historical text and images, and
recalls verified outcomes during later incidents. A monitoring dashboard,
on-screen agent chat, CLI, and optional Copilot bridge expose the same application.

**Educational sample only: no production targets or real infrastructure
remediation.** All monitored infrastructure is simulated. The payments service and its failures
run through a bounded, single-process Python request pipeline with logical
frontend, gateway, checkout, payments, inventory, database, queue, pods, nodes,
network and firewall components. These are not separately deployed services or
a real Kubernetes cluster. Application persistence, AI, embeddings, private Blob
evidence, and agent memory use real Azure services when configured; Azure may
also host the educational demo itself, never a production monitoring controller.
There is no emulator-backed or offline agent mode; offline tests use doubles.

## What you will learn

- Separate operational state, multimodal evidence, and native agent memory.
- Combine document versioning, ETags, transactional outbox, and idempotent work.
- Retrieve historical images with text queries using one evidence vector space.
- Keep model suggestions separate from human approval and deterministic policy.
- Compare a first investigation with fresh-session recall of a verified outcome.
- Observe escalation, pause, usage, and recovery without granting a model Azure
  management privileges.

The patterns are useful beyond this workload, but this repository implements
Azure integrations only. It does not claim an implemented port to another cloud.

## Prerequisites

- Python 3.11 or later and [uv](https://docs.astral.sh/uv/).
- [Azure CLI](https://learn.microsoft.com/cli/azure/install-azure-cli) for local
  Microsoft Entra sign-in.
- An Azure subscription with permission to provision a dedicated development
  resource group and assign the required data roles, or an administrator who
  prepares those resources for you.
- Azure Cosmos DB for NoSQL, a companion Microsoft InferenceService embedding
  account, private Blob Storage, and Foundry model deployments. See
  [Azure setup](docs/azure-setup.md) for the resource and configuration contract.
- A reasoning deployment supporting tool calling and image input, a native-memory
  extraction deployment, and a separate native-memory text-embedding deployment.
  Confirm availability, quota, lifecycle, and network access for your region.

Using real services incurs charges, including idle provisioned Cosmos throughput.
See [cost controls](docs/costs.md) before provisioning or running the simulation.

## Install and start

From the repository root, on Windows PowerShell, macOS, or Linux:

```text
uv sync --extra dev
uv run python -m app.cli --help
uv run python -m app.cli
```

For a standard installed package, use an activated virtual environment:

```text
python -m pip install .
incident-memory --help
incident-memory
```

Use `python -m pip install ".[dev]"` for contributor tooling. After installation,
the `incident-memory`, `incident-memory-seed`, `incident-memory-reset`, and
`incident-memory-evaluate` commands work outside the checkout; public UI and
synthetic fixtures are package resources. Configure environment variables or a
private `.env` in the directory where you run the command.

Open <http://127.0.0.1:8000>. The application serves its console and
`GET /health/live` without Azure access. Investigation remains unavailable until
live configuration and seeding are complete. Keep the loopback binding and
one worker: the monitor runs in the application process, not in the browser.

### Configure your Azure resources

1. Follow [Azure setup](docs/azure-setup.md); runtime startup does not provision
   resources or assign roles.
2. Copy `.env.example` to `.env` and fill in your own resource endpoints and
   deployment names. `.env` is private local configuration, not source code.
3. Authenticate and choose your subscription:

   ```text
   az login
   az account set --subscription "<subscription-id>"
   ```

4. Set `ALLOW_AZURE_USE=true` only when ready to make data and inference calls.
   For the fixture walkthrough also set `ALLOW_DEMO_RESET=true`, keep
   `APP_ENV=development`, `SCOPE_ID=demo-payments-development`, and
   `SERVICE_ID=payments`.
5. Seed the supplied synthetic historical evidence and service records:

   ```text
   uv run python -m scripts.seed --confirm-azure-use
   uv run python -m app.cli
   ```

   Installed equivalents are `incident-memory-seed --confirm-azure-use` and
   `incident-memory`.

Local development uses Azure CLI credentials through `DefaultAzureCredential`;
Azure hosting of the educational demo uses a configured managed identity.
`APP_ENV` and non-development settings select demo authentication/deployment
behavior, never production monitoring or remediation. Cosmos account-key mode is an
explicit alternative, not an automatic fallback when Entra access fails.

Follow the [simulation walkthrough](docs/demo.md) for the first human-approved
pool correction, verified memory, bounded autonomous recurrence, deployment-error
escalation, and safe pause/reset.

### Explore monitoring and agent memory

The Web console keeps service health, agent activity, current cases and chat
available while the right-hand walkthrough explains each step and its source
code. Choose Web controls or the CLI companion; choosing a path does not change
permissions or execute commands.

With the application running and the development settings above enabled:

```text
incident-memory status
incident-memory sandbox init --consent
incident-memory sandbox probe
incident-memory incidents
incident-memory chat
```

Bootstrap adds missing logical infrastructure without resetting workload state,
history or policy budgets. The probe executes the Python workload without
remediation. `GET /sandbox/storefront` exposes its actual HTTP 200, 500 or 503
response separately from the monitoring console.

Use the walkthrough to inject pool exhaustion, Black Friday demand, node
pressure, a bad rollout, a checkout code bug or a firewall block. The observer
continues while remediation is paused or its policy is expired or spent. It
deduplicates cases and gives each newly detected case one bounded automatic
triage attempt. Hypothetical daily traffic is scaled from a bounded sample, not
a load benchmark or millions of generated customer records.

In guarded mode, a human must approve an exact supported proposal. Autonomous
execution additionally requires the current policy, fresh diagnostics, scope,
expiry, concurrency and remaining budgets. Only the bounded payment-pool change
is executable. Unsupported infrastructure operations and checkout patch diffs
remain review-only; destructive operations are not implemented. A human can add
business context to an escalated case without changing its authorization.

For optional VS Code Copilot Chat access, install the extra:

```text
uv sync --extra dev --extra copilot
```

The workspace [`.mcp.json`](.mcp.json) launches the local stdio bridge. Review the
server and tools in your client; configuration is not permission to run them.
Its five tools are `status`, `incidents`, `memories`, `sandbox_probe` and
`investigate`. They use a fixed agent identity without human approval or admin
privileges. The bridge has no policy, reset, context-write, code-execution or
approval tools, and does not expose Azure MCP at runtime.

### Data, tools and safety

| Store | Partitioning | Purpose |
| --- | --- | --- |
| Operational documents | `/scope_id` | Service state, observations, cases, approvals, outbox and audit |
| Historical evidence | `/scope_id` | Text and private images with 1536-dimensional Microsoft Embedding 1 vectors |
| Native agent memory | `/user_id`, `/thread_id` hierarchical keys | Turns, summaries, facts, episodes and procedures in a separate Foundry text-embedding space |

Microsoft Embedding 1 creates representations; Cosmos DB vector search retrieves
similar evidence; the reasoning agent compares it with current telemetry.
Historical graphs and human notes are not fresh measurements or authority.
Memory is useful knowledge, never a permission store or model-weight retraining.
Only an applied correction with independently verified recovery can become a
trusted learned resolution; merely observing a recovered service is different.

The [agent](app/agent.py) establishes its scoped SRE role and accepts registered
diagnostic questions, not arbitrary prompts. Its [tools](app/tools.py) read
health, configuration, backend metrics, logs, deployment history, topology and
historical evidence for the fixed service scope. Model/tool calls, output and
elapsed time are bounded. [Deterministic governance](app/remediation.py), not a
model or recalled procedure, authorizes and verifies changes.

See [architecture](docs/architecture.md) for SDK interfaces, vector policies,
provenance and the memory data flow, and [security](docs/security.md) for the
identity and prompt boundaries. These controls are educational examples for the
simulation only, not a production-target option or a universal prompt-injection defense.

## Validate changes

These checks do not establish live Azure connectivity or model behavior:

```text
uv run ruff check .
uv run ruff format --check .
uv run pytest tests/unit tests/security
uv run mypy app scripts
uv run pip-audit
```

The [ordinary CI workflow](.github/workflows/ci.yml) runs without cloud credentials.
The optional [live integration workflow](.github/workflows/live-integration.yml)
uses a manually dispatched protected environment and workload identity federation.
Its integration checks are not a substitute for observing the agent walkthrough.

## Documentation

| Guide | Purpose |
| --- | --- |
| [Azure setup](docs/azure-setup.md) | Resources, roles, model deployments, and settings |
| [Architecture](docs/architecture.md) | Data model, patterns, tools, memory, and monitoring |
| [Simulation walkthrough](docs/demo.md) | Runnable investigation, approval, recurrence, and reset |
| [Security](docs/security.md) | Prompt boundaries, identity, authority, and private evidence |
| [Compatibility](docs/compatibility.md) | Version-specific SDK, model, and vector requirements |
| [Costs](docs/costs.md) | Throughput floors, inference costs, and bounded usage |

Design-pattern references:
[Azure-Samples/cosmos-db-design-patterns](https://github.com/Azure-Samples/cosmos-db-design-patterns).
The application is [MIT licensed](LICENSE); preserve upstream notices when
copying dependency or sample code.
