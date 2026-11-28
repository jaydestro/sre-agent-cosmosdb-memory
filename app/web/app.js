"use strict";

const $ = (id) => document.getElementById(id);
let current = null;
let polling = null;
let busy = false;
const imageURLs = new Set();
let selectedPath = null;
let selectedStep = 0;
let lastInvestigation = null;
let sessionProposal = null;
let selectedCase = null;
const observations = new Map();
const conversation = [];
const questionChoices = [
  ["Why failing?", "Why are payments failing?"],
  ["Fresh health", "Investigate payment health with fresh evidence."],
  ["Pool checks", "Investigate payments connection pool exhaustion."],
  ["Deployment", "Investigate the payments deployment configuration."],
  ["Compare memory", "Compare current payments diagnostics with verified historical memory."],
  ["Recall recovery", "Recall verified payments recovery procedures and check current health."],
];
const lessonControls = [
  "baseline-panel", "scenario-panel", "chat-panel", "evidence-panel",
  "proposal-panel", "memory-panel", "limits-panel", "pause-panel",
];
const lessons = [
  {
    id: "baseline", title: "Observe & set up",
    intro: "The observer watches in every mode: detect → triage → compare → authorize only permitted actions → verify → remember → watch again.",
    action: "Read the snapshot and current control state. Run an explicit read-only synthetic request probe. Bootstrap missing logical infrastructure only with separate consent if needed. Do not start a second server if one is already running.",
    expected: "A Python request response and trace, sampled failures, persisted health/version, current mode, worker state and separate reasoning/policy limits. Probe JSON keeps logical 500/503 inside HTTP 200; the separate local storefront route exposes that actual HTTP status. Neither is an external-service outage. A healthy baseline is not a tutorial recovery.",
    code: [["app/main.py", "create_app · status / sandbox_request / sandbox_storefront"], ["app/monitoring.py", "Monitor.run / run_once / observe_once / _observe"], ["app/simulation.py", "Simulation.snapshot / request / bootstrap · SyntheticRuntime.request / workload"]],
    sdk: "FastAPI serves this page. azure-cosmos reads persisted synthetic workload state; Monitor runs in this server process without a browser. This demo is not an external-API HTTP health watcher.",
    store: "operations", types: "service, service_observation, control, incident, audit · partition /scope_id",
    memory: "Existing cases are background knowledge, not proof that this lesson ran. Watch and act are separate; paused, expired or spent policy is displayed honestly.",
    command: "incident-memory status\nincident-memory sandbox probe\n# Only if logical infrastructure is missing, with explicit consent:\nincident-memory sandbox init --consent",
  },
  {
    id: "inject", title: "Inject a failure",
    intro: "Create a controlled development symptom, only after deliberately selecting Guarded mode.",
    action: "Set Guarded as an administrator, then explicitly choose a failure: pool exhaustion, Black Friday surge, fake node pressure, bad rollout, checkout defect or logical firewall block. Run a read-only probe and inspect the propagated Python response. Never inject into an autonomous loop by accident.",
    expected: "A scenario acknowledgement and changed synthetic service/topology state. The Kubernetes-style graph is deterministic and fake. Pool adjustment remains the bounded recovery path; unsupported/destructive plans need human review, never executable approval.",
    code: [["app/simulation.py", "Simulation.inject · SyntheticRuntime.request · calculate_checkout"], ["app/remediation.py", "Governance.set_mode"], ["app/main.py", "create_app · scenario"]],
    sdk: "azure-cosmos persists the designated synthetic payments workload. No resource provisioning or external workload mutation.",
    store: "operations", types: "service, audit, control · partition /scope_id",
    memory: "A failure alone is not a learned case. Recovery must first be applied and independently verified.",
    command: "incident-memory status\nincident-memory mode guarded --expected-version <CONTROL_VERSION>\nincident-memory scenario pool_exhaustion\nincident-memory sandbox probe\n# Other explicitly chosen scenarios include black_friday, node_pressure,\n# bad_rollout, checkout_bug and firewall_block. No automatic injection.",
  },
  {
    id: "investigate", title: "Investigate",
    intro: "Trace fresh diagnostics before accepting a hypothesis. The background observer triages each new case through the same AgentService independently of chat or remediation mode.",
    action: "Run a registered payments question. Optionally compare with memory disabled. Inspect the concise tool outcomes and whether the conclusion has current tool proof.",
    expected: "An incident ID, summary, actual model/token usage, bounded diagnostic tool activity and possibly a safe pool proposal or nonexecutable escalation. An unsupported model hypothesis remains unverified; it cannot grant approval.",
    code: [["app/agent.py", "AgentService.analyze / _reason"], ["app/agent.py", "InvocationBudget"], ["app/tools.py", "DiagnosticTools.verified_pool_proposal"]],
    sdk: "Microsoft Agent Framework Agent + FoundryChatClient runs the reasoning model; read-only DiagnosticTools collect current config/backend/metrics/health. The reasoning model compares historical references against these results.",
    store: "operations", types: "incident, remediation, current service · partition /scope_id",
    memory: "Native recalled cases can prioritize actual diagnostic tools. They neither replace fresh telemetry nor authorize a pool change.",
    command: "incident-memory chat\n# Single-turn runtime chat:\nincident-memory chat --question 'Why are payments failing?'\n# Existing explicit investigation CLI is also available:\nincident-memory investigate --question 'Why are payments failing?' --without-memory",
  },
  {
    id: "evidence", title: "Compare evidence",
    intro: "Connect old text, errors and dashboard images to the current diagnosis without mistaking historical graphs for live measurements.",
    action: "Inspect the latest investigation's retrieved hits, source labels, capture time and vector distance. Expand a private image only if available.",
    expected: "Real retrieval results with model, latency and RU. Empty results, missing capture time or unavailable images remain explicit. Vector similarity is not causal proof.",
    code: [["app/evidence.py", "EvidenceService.search / image_bytes"], ["app/embeddings.py", "Embeddings._embed"], ["app/agent.py", "AgentService._reason"]],
    sdk: "azure-data-ai InferenceClient.get_embeddings creates ME1 text/query/image vectors; azure-cosmos VectorDistance retrieves matches. Private Blob image bytes are scope-authorized and hash-checked. The reasoning model—not the embedding model—compares evidence.",
    store: "evidence", types: "evidence, embedding_cache · /scope_id · ME1 dense float32, 1536 dimensions",
    memory: "ME1 multimodal evidence embeddings are a separate space from native memory text embeddings, even though both use 1536-dimensional vectors.",
    command: "# Inspect the evidence object in the previous investigation JSON.\n# CLI does not have a separate evidence command.\nincident-memory status",
  },
  {
    id: "recovery", title: "Approve & verify",
    intro: "A human exact approval in Guarded mode and independent worker verification are different events.",
    action: "Inspect a proposal's before/after value, target version, expiry and exact digest. Approve or reject explicitly; then refresh to inspect the worker's persisted verification.",
    expected: "Approval returns queued. Only later server verification may confirm applied and healthy. Expired or changed proposals cannot be approved; unrelated historical proposals are not this session's recovery.",
    code: [["app/remediation.py", "Governance.approve / _preconditions / _verify"], ["app/monitoring.py", "Monitor.run_once"], ["app/main.py", "create_app · approve"]],
    sdk: "azure-cosmos optimistic conditions and transactional batches bind governance state and action. The server worker executes and independently checks the synthetic outcome.",
    store: "operations", types: "remediation, authorization, outbox, resolution, memory_outbox, audit · /scope_id",
    memory: "Only an applied, healthy, verified resolution can feed native memory processing. Approval alone never means memory was learned.",
    command: "incident-memory status\n# Copy and inspect an exact proposal ID and lowercase 64-character digest:\nincident-memory approve <PROPOSAL_ID> --digest <EXACT_DIGEST>\n# Or reject the same exact proposal (not both):\nincident-memory reject <PROPOSAL_ID> --digest <EXACT_DIGEST>\nincident-memory status",
  },
  {
    id: "memory", title: "Inspect memory",
    intro: "Follow a verified case from durable resolution to retrieval-ready knowledge, without claiming a total count or a new learned case.",
    action: "Read the authorized list. Expand records to inspect native type, incident/resolution/thread provenance, processing status and human review. Review or invalidate only with an explicit reason.",
    expected: "A bounded list of facts, episodes and procedures that passed server receipt, scope, content-hash and vector readback checks. Empty is not proof that all native storage is empty. Pending/retry records are not listed as ready.",
    code: [["app/memory.py", "MemoryService.record_verified / _resolution_documents"], ["app/memory.py", "MemoryService._trusted / list / recall"], ["app/monitoring.py", "Monitor._record_memory"]],
    sdk: "azure-cosmos-agent-memory AsyncCosmosMemoryClient processes turns via process_now; AsyncEmbeddingsClient creates separate native text embeddings. Typed EpisodicRecord/ProceduralRecord references are persisted and read back.",
    store: "native_memory", types: "fact, episodic, procedural; companion -turns / -summaries · hierarchical /user_id + /thread_id",
    memory: "Resolution → native turn/processing → extracted facts + episode/procedure → scope/hash/vector readback → complete receipt → future recall. Complete ≠ reviewed. Invalidation excludes recall even when deletion must retry. Raw vectors/hashes and pending counts are not returned here.",
    command: "incident-memory memories\n# Review/invalidate are Web actions; no CLI command is provided.",
  },
  {
    id: "recurrence", title: "Bound recurrence",
    intro: "The observer continues in every mode: detect executed workload problems, triage new cases and compare verified knowledge. Autonomous remediation remains a separate bounded policy decision.",
    action: "Inspect current expiry, attempts/actions spent, cooldown and suspension first. Only deliberately enable Autonomous after checking the policy. Use the injection step in Guarded for another controlled failure.",
    expected: "The worker can detect and investigate without a browser. Recall may guide checks; fresh proof and current policy govern remediation. Expired/spent bounds or contradictions block recovery or escalate; old healthy state proves no recurrence.",
    code: [["app/monitoring.py", "Monitor.run_once"], ["app/remediation.py", "Governance.authorize_policy / _preconditions"], ["app/policy.py", "evaluate_policy"]],
    sdk: "Monitor coordinates Microsoft Agent Framework reasoning, native memory recall and azure-cosmos governance. Background watching executes bounded SyntheticRuntime workload diagnostics on persisted state, not external API polling.",
    store: "operations", types: "control, incident, remediation, authorization, audit · /scope_id",
    memory: "A verified case is reusable knowledge, never action permission. Current authorization does NOT enforce a memory-exists prerequisite. Mode changes do not replenish spent budgets.",
    command: "incident-memory status\n# Review bounds before an explicit mode change:\nincident-memory mode autonomous --expected-version <CONTROL_VERSION>\n# Optional narrower policy uses an explicit timezone expiry; does not reset spent budgets:\nincident-memory mode autonomous --expected-version <CONTROL_VERSION> --expires-at <ISO_WITH_TIMEZONE> --max-actions 1 --max-attempts 1 --cooldown-seconds 60\nincident-memory status",
  },
  {
    id: "pause", title: "Escalate & pause",
    intro: "Stop when the current facts contradict the case. Accountable escalation is a successful safety behavior, not a reason to bypass policy.",
    action: "Read current suspension and the incident escalation inbox. Pause explicitly as administrator when further actions should stop. Add a bounded business-context note if useful; it informs diagnosis without granting permissions.",
    expected: "A pause acknowledgement and persisted paused action mode; observation continues. Context is human-attributed and revision-bound. Destructive plans stay nonexecutable outside the safe action path. Missing permissions or stale versions return errors, not simulated success.",
    code: [["app/monitoring.py", "Monitor._incident_error"], ["app/remediation.py", "Governance._escalate / set_mode"], ["app/simulation.py", "calculate_checkout / CHECKOUT_PATCH"]],
    sdk: "FastAPI authorizes the human operation; azure-cosmos preserves control and audit state. No model or recalled memory elevates the operator.",
    store: "operations", types: "control, incident, audit · /scope_id",
    memory: "Contradictory or invalidated cases must not replace current proof. Memory review is explicit human governance, not permission to act.",
    command: "incident-memory status\nincident-memory mode paused --expected-version <CONTROL_VERSION>\nincident-memory incidents\n# Optional human note, not an approval:\nincident-memory context <INCIDENT_ID> --note 'Black Friday traffic expected' --expected-revision <CONTEXT_REVISION>\nincident-memory status",
  },
];

function recordObservation(step, message) {
  observations.set(step, `${new Date().toLocaleTimeString()} · ${message}`);
  renderObservation();
}

function renderObservation() {
  const lesson = lessons[selectedStep];
  $("step-observation").textContent = observations.get(lesson.id) ||
    (selectedPath === "cli" ? "Instructions viewed. Terminal operations are not tracked as lesson completion." :
      "Instructions viewed. No operation verified for this step in this browser session.");
}

function renderLesson(focus = false) {
  const lesson = lessons[selectedStep];
  $("step-number").textContent = `${selectedPath === "cli" ? "CLI COMPANION" : selectedPath === "web" ? "WEB GUIDE" : "OPTIONAL GUIDE"} · STEP ${selectedStep + 1} OF ${lessons.length}`;
  $("task-title").textContent = lesson.title;
  $("task-intro").textContent = lesson.intro;
  $("guide-action").textContent = lesson.action;
  $("guide-expected").textContent = lesson.expected;
  $("guide-sdk").textContent = lesson.sdk;
  const configured = current?.storage?.[lesson.store];
  $("guide-storage").textContent = `Configured container: ${configured || "unavailable (see Settings defaults)"} · ${lesson.types}. Partition design is defined in infra/cosmos-containers.bicep; this snapshot is not a topology audit.`;
  $("guide-memory").textContent = lesson.memory;
  $("guide-code").replaceChildren();
  for (const [file, symbol] of lesson.code) {
    const link = node("a", `${file} · ${symbol}`);
    link.href = `https://github.com/jaydestro/sre-agent-cosmosdb-memory/blob/main/${file}`;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    const item = node("li");
    item.append(link);
    $("guide-code").append(item);
  }
  if ($("guide-code").nextElementSibling) $("guide-code").nextElementSibling.textContent =
    "Source links open the public repository; SDK links open official documentation.";
  $("copilot-prompt").textContent = `Read ${lesson.code.map(([file, symbol]) => `${file} (${symbol})`).join(", ")} in this repository. Explain the actual SDK call path, partition/provenance checks and safety boundary for "${lesson.title}". Do not execute commands, change mode, approve actions, provision resources, or treat memory as authority. Separate implemented behavior from assumptions.`;
  $("cli-command").textContent = lesson.command;
  $("runtime-chat-guide").textContent = "incident-memory chat starts bounded registered-question runtime chat; /quit, EOF or Ctrl+C exits. Use incident-memory chat --question 'Why are payments failing?' for one question, optionally --incident-id ID or --without-memory. It calls the same governed SRE service, never auto-approves.";
  $("copilot-bridge-guide").textContent = "Optional runtime bridge: repository .mcp.json configures the incidentMemory MCP server (app/copilot.py; optional setup: uv pip install \".[copilot]\"). Tools: status, incidents, memories, sandbox_probe (read-only) and investigate (can create a case/nonexecuting proposal). The fixed copilot agent identity has no human approval, rejection, mode, scenario, bootstrap or context tools. It calls the same governed service, not a separate observer or recovery engine. Code-reading prompts below remain supplemental guidance.";
  $("cli-task").hidden = selectedPath !== "cli";
  $("choose-web").setAttribute("aria-pressed", String(selectedPath === "web"));
  $("choose-cli").setAttribute("aria-pressed", String(selectedPath === "cli"));
  for (const button of document.querySelectorAll("[data-step]")) {
    if (Number(button.dataset.step) === selectedStep) button.setAttribute("aria-current", "step");
    else button.removeAttribute("aria-current");
  }
  $("previous-step").disabled = selectedStep === 0;
  $("next-step").disabled = selectedStep === lessons.length - 1;
  renderObservation();
  if (focus) $("task-title").focus();
}

function openControl(id) {
  const control = $(id);
  if (control.tagName.toLowerCase() === "details") control.open = true;
  control.scrollIntoView?.({block: "start"});
}

function appendConversation(role, text, details = "") {
  conversation.push({role, text, details});
  if (conversation.length > 12) conversation.splice(0, conversation.length - 12);
  $("conversation").replaceChildren();
  for (const message of conversation) {
    const entry = node("article", null, `chat-message ${message.role === "You" ? "user-message" : "agent-message"}`);
    entry.append(node("strong", message.role), node("p", message.text));
    if (message.details) entry.append(node("small", message.details));
    $("conversation").append(entry);
  }
}

function node(tag, text, className) {
  const element = document.createElement(tag);
  if (text !== undefined && text !== null) element.textContent = String(text);
  if (className) element.className = className;
  return element;
}

function printable(value) {
  if (value === undefined || value === null) return "Not recorded";
  return typeof value === "object" ? JSON.stringify(value) : String(value);
}

function fields(container, values) {
  for (const [name, value] of Object.entries(values)) {
    container.append(node("dt", name), node("dd", printable(value)));
  }
}

function refreshCaseOptions(select, incidents, placeholder) {
  const selected = select.value;
  const empty = node("option", placeholder);
  empty.value = "";
  const options = [empty];
  for (const incident of incidents) {
    const option = node("option", `${incident.id} · ${incident.status || "open"}`);
    option.value = incident.id;
    options.push(option);
  }
  if (selected && !options.some(option => option.value === selected)) {
    const retained = node("option", `${selected} · outside latest snapshot (selection retained)`);
    retained.value = selected;
    options.push(retained);
  }
  select.replaceChildren(...options);
  select.value = selected;
}

function selectReturnedCase(id) {
  const select = $("incident");
  if (!Array.from(select.options).some(option => option.value === id)) {
    const option = node("option", `${id} · latest investigation (awaiting snapshot)`);
    option.value = id;
    select.append(option);
  }
  select.value = id;
}

function notice(message, error = false) {
  $("notice").textContent = message;
  $("notice").className = error ? "notice error" : "notice";
}

async function api(path, body) {
  const options = {credentials: "same-origin", headers: {}};
  if (body !== undefined) {
    options.method = "POST";
    options.headers["Content-Type"] = "application/json";
    options.headers["X-Requested-With"] = "IncidentMemory";
    options.body = JSON.stringify(body);
  }
  const response = await fetch(path, options);
  const result = await response.json();
  if (!response.ok) {
    if (result.available === false) showSetup(result);
    throw new Error(result.error || result.setup || "Request unavailable.");
  }
  return result;
}

function showSetup(result) {
  current = null;
  $("setup").hidden = false;
  $("setup-detail").textContent = result.setup || "Live services are unavailable.";
  if (result.operator) $("identity").textContent = result.operator.subject;
  $("mode-description").textContent = "Live control unavailable. Previously displayed results may be stale.";
  for (const button of document.querySelectorAll("button[data-mode], #emergency-stop, #prepare-guarded, #enable-autonomous, #inject, #sandbox-probe, #sandbox-init, #proposals button, #memories button")) button.disabled = true;
  for (const form of [$("investigation-form"), $("policy-form"), $("context-form")]) {
    for (const input of form.elements) input.disabled = true;
  }
  if (polling) clearInterval(polling);
  polling = null;
  $("auto-refresh").checked = false;
  $("metrics").replaceChildren();
  $("observed").textContent = "Status unavailable. No current telemetry confirmed.";
  renderMonitoring({});
  renderObserver({});
  renderLesson();
}

async function act(work) {
  if (busy) return;
  busy = true;
  try {
    notice("Working…");
    const result = await work();
    if (result !== false) notice("Request completed. Inspect its observation; no tutorial completion is inferred.");
    else notice("Cancelled. No operation was requested.");
  } catch (error) {
    notice(error.message, true);
  } finally {
    busy = false;
  }
}

function can(role) {
  const roles = current?.operator?.roles || [];
  return roles.includes("admin") || roles.includes(role);
}

function canHuman(role) {
  return can(role) && !["agent", "service"].includes(current?.operator?.kind);
}

function renderStatus(value) {
  current = value;
  $("setup").hidden = true;
  $("identity").textContent = `${value.operator.subject} · ${value.operator.roles.join(", ")}`;
  const live = value.live || {};
  const metrics = live.metrics || {};
  $("metrics").replaceChildren();
  const displayed = {
    "Error rate": metrics.error_rate === undefined ? null : `${(metrics.error_rate * 100).toFixed(1)}%`,
    "Latency": metrics.latency_ms === undefined ? null : `${metrics.latency_ms} ms`,
    "Pool utilization": metrics.pool_utilization === undefined ? null :
      `${(metrics.pool_utilization * 100).toFixed(0)}%`,
    "Pool capacity": live.pool_size,
    "Observed condition": live.root_cause,
  };
  for (const [label, data] of Object.entries(displayed)) {
    const card = node("div", null, "metric");
    card.append(node("span", label), node("strong", printable(data)));
    $("metrics").append(card);
  }
  $("observed").textContent = `Observed ${printable(live.observed_at)} · service version ${
    printable(live.version)} · ${value.snapshot_cache_seconds}s snapshot cache`;
  const control = value.control || {};
  $("mode-description").textContent = `Mode: ${printable(control.mode)} · control version ${
    printable(control.version)}${control.suspended ? " · SUSPENDED" : ""}`;
  for (const button of document.querySelectorAll("[data-mode]")) {
    button.disabled = !canHuman("admin");
    button.setAttribute("aria-pressed", String(button.dataset.mode === control.mode));
  }
  $("emergency-stop").disabled = !canHuman("admin");
  $("prepare-guarded").disabled = !canHuman("admin");
  $("sandbox-probe").disabled = !can("operator");
  $("sandbox-init").disabled = !canHuman("operator") || !value.scenario_enabled;
  const expiry = Date.parse(control.policy?.expires_at);
  const policyUsable = control.policy?.enabled === true && Number.isFinite(expiry) &&
    expiry > Date.now() && !control.suspended &&
    (control.actions ?? 0) < (control.policy?.max_actions ?? 0) &&
    (control.attempts ?? 0) < (control.policy?.max_attempts ?? 0);
  $("enable-autonomous").disabled = !canHuman("admin") || !policyUsable;
  for (const input of $("policy-form").elements) input.disabled = !canHuman("admin");
  if (!$("policy-form").contains(document.activeElement)) {
    const policy = control.policy || {};
    const expiry = new Date(policy.expires_at);
    if (!Number.isNaN(expiry.getTime())) $("policy-expiry").value = expiry.toISOString().slice(0, 16);
    $("policy-actions").value = policy.max_actions ?? 10;
    $("policy-attempts").value = policy.max_attempts ?? 3;
    $("policy-cooldown").value = policy.cooldown_seconds ?? 30;
    $("policy-rollback").checked = policy.allow_rollback === true;
  }
  for (const input of $("investigation-form").elements) input.disabled = !can("operator");
  for (const input of $("context-form").elements) input.disabled = !canHuman("operator");
  $("policy").replaceChildren();
  fields($("policy"), {
    "Policy": control.policy,
    "Attempts / actions": `${control.attempts ?? 0} / ${control.actions ?? 0}`,
    "Worker running": value.worker?.running,
    "Worker interval (seconds)": value.worker?.interval_seconds,
    "Browser required": value.worker?.browser_required,
  });
  $("limits").replaceChildren();
  fields($("limits"), {
    "Worker": `${value.worker?.running ? "Running" : "Not running"} · every ${printable(value.worker?.interval_seconds)} seconds · browser not required`,
    "Agent model-call / step cap": value.agent_limits?.max_steps,
    "Agent tool-call cap": value.agent_limits?.max_tool_calls,
    "Aggregate generated-token cap": value.agent_limits?.max_generated_tokens,
    "Agent deadline (seconds)": value.agent_limits?.timeout_seconds,
    "Policy expiry (not agent timeout)": control.policy?.expires_at,
    "Attempts spent / policy cap": `${control.attempts ?? 0} / ${printable(control.policy?.max_attempts)}`,
    "Actions spent / policy cap": `${control.actions ?? 0} / ${printable(control.policy?.max_actions)}`,
    "Policy cooldown (seconds)": control.policy?.cooldown_seconds,
    "Policy budget/expiry eligibility": policyUsable ? "Within displayed bounds; fresh proof still required" :
      "Unavailable, disabled, suspended, expired or spent; inspect policy",
  });
  $("scenario-controls").hidden = !value.scenario_enabled;
  $("inject").disabled = !canHuman("operator") || control.mode !== "guarded" || !value.scenario_enabled;
  $("scenario-availability").textContent = !value.scenario_enabled ?
    "Development injection is disabled by server configuration." : control.mode !== "guarded" ?
      "Injection in this walkthrough requires explicitly selecting Guarded first." :
      "Guarded selected. Injection still requires a separate explicit action.";
  refreshCaseOptions($("incident"), value.incidents || [], "Create a new incident");
  renderProposals(value.proposals || []);
  const history = [...(value.history || []), ...(value.memory_reviews || [])];
  history.sort((a, b) => (Date.parse(b.observed_at || b.reviewed_at || b.created_at) || 0) -
    (Date.parse(a.observed_at || a.reviewed_at || a.created_at) || 0));
  renderHistory(history);
  renderTopology(live.topology);
  renderMonitoring(value);
  renderObserver(value);
  renderNotifications(value.incidents || []);
  renderCase();
  if (sessionProposal) {
    const proposal = (value.proposals || []).find(item => item.id === sessionProposal);
    if (proposal) {
      recordObservation("recovery", `This session's proposal ${proposal.id}: ${printable(proposal.status)}. ${
        proposal.status === "verified" && proposal.resolution_id ?
          `Server reports verified resolution ${proposal.resolution_id}. Governance verifies applied and healthy before this status; memory readiness is separate.` :
          "Applied-and-healthy verification not confirmed here."}`);
    } else {
      recordObservation("recovery", `Proposal ${sessionProposal} is outside this bounded snapshot. Current verification unavailable; earlier observations may be stale.`);
    }
  }
  renderLesson();
}

function renderMonitoring(value) {
  const live = value.live || {};
  const topology = live.topology || {};
  const services = topology.simulated === true && Array.isArray(topology.services) ? topology.services : [];
  $("service-health").replaceChildren();
  if (!services.length) $("service-health").append(node("p", "Current service observations unavailable. No health inferred from old cases."));
  for (const service of services.slice(0, 12)) {
    const state = service.status === "healthy" ? "good" : service.status === "degraded" ?
      (service.error_rate >= 1 ? "bad" : "warning") : "unknown";
    const card = node("article", null, `health-card ${state}`);
    card.append(node("strong", service.id), node("span", service.status || "Not observed", "health-state"));
    const errorRate = service.observed === false || service.status === "not_observed" ?
      "No sampled requests" : typeof service.error_rate === "number" ?
        `${(service.error_rate * 100).toFixed(1)}% errors` : "Error rate unavailable";
    card.append(node("small", `${errorRate} · ${printable(service.latency_ms)} ms`));
    $("service-health").append(card);
  }
  const links = Array.isArray(topology.dependencies) ? topology.dependencies : [];
  const blocked = links.filter(link => link.reachable === false);
  const unknown = links.filter(link => typeof link.reachable !== "boolean");
  const network = Array.isArray(topology.network) ? topology.network : [];
  const firewall = Array.isArray(topology.firewall) ? topology.firewall : [];
  $("network-health").textContent = links.length ?
    `Logical links: ${links.length} · blocked: ${blocked.length}${unknown.length ? ` · unobserved: ${unknown.length}` : ""} · disabled network rules: ${Array.isArray(topology.network) ? network.filter(rule => rule.enabled === false).length : "unreported"} · denied firewall rules: ${Array.isArray(topology.firewall) ? firewall.filter(rule => rule.allow === false).length : "unreported"}` :
    "Logical network observations unavailable.";
  const severity = value.observer?.version === live.version ? value.observer?.severity : null;
  $("current-problems").textContent = severity || live.healthy === false ?
    `Current server observation: ${printable(severity ? value.observer.root_cause || live.root_cause : live.root_cause)} · ${severity || "Severity not reported for this version"}.` :
    live.healthy === true ? "No current workload failure observed. Unresolved cases may still need review." :
      "Current workload health unavailable.";
  $("known-cases").replaceChildren();
  const active = (value.incidents || []).filter(incident => !["verified", "resolved", "rolled_back", "recovered_observed"].includes(incident.status));
  if (!active.length) $("known-cases").append(node("p", "No active cases in this bounded snapshot.", "muted"));
  for (const incident of active.slice(0, 5)) {
    const disclosure = node("details", null, "case-summary");
    disclosure.append(node("summary", `${incident.severity || "Severity not reported"} · ${incident.status || "Status unavailable"} · ${incident.id}`));
    disclosure.append(node("p", incident.escalation?.reason || incident.root_cause || incident.error || "No diagnostic outcome recorded."));
    const use = node("button", "Use case in agent chat", "secondary");
    use.type = "button";
    use.addEventListener("click", () => {
      selectedCase = incident.id;
      $("incident").value = incident.id;
      renderCase();
      $("question").focus();
    });
    disclosure.append(use);
    $("known-cases").append(disclosure);
  }
}

function renderObserver(value) {
  const observer = value.observer || {};
  $("agent-phase").textContent = observer.phase ?
    `Agent phase: ${String(observer.phase).replaceAll("_", " ")}${observer.severity ? ` · ${observer.severity}` : ""}` :
    "Phase unavailable · no observer report received.";
  $("agent-observation").textContent = observer.last_observed_at ?
    `Observed ${observer.last_observed_at} · version ${printable(observer.version)} · case ${printable(observer.incident_id)} · triage ${printable(observer.triage_status)}` :
    "No persisted observer report available. Guide navigation does not set agent phase.";
  $("traffic-summary").textContent = observer.volume_is_scaled === true ?
    `Hypothetical scaled aggregate: ${printable(observer.scaled_requests_per_day)} requests/day · diagnostic sample: ${printable(observer.sampled_requests)} requests (bounded ≤300). ${printable(observer.traffic_scaling)}. Not a load benchmark.` :
    "Scaled traffic aggregate unavailable. No measured-throughput claim.";
  const role = value.agent_role;
  $("agent-role").textContent = role?.instructions || "Role configuration unavailable in this snapshot.";
  $("agent-role-source").textContent = role ?
    `${printable(role.name)} · scope ${printable(role.scope)} · service ${printable(role.service)} · authority ${printable(role.authority)}. Fixed source: app/agent.py · SRE_ROLE_INSTRUCTIONS / AgentService._reason.` :
    "No editable role or permission controls are provided.";
}

function renderTopology(topology) {
  $("topology").replaceChildren();
  if (topology?.simulated !== true) {
    $("topology").append(node("p", "Simulated topology unavailable in this snapshot. No cluster state inferred."));
    return;
  }
  const nodes = Array.isArray(topology.nodes) ? topology.nodes : [];
  const pods = Array.isArray(topology.pods) ? topology.pods : [];
  $("topology").append(node("p", `Simulated ${printable(topology.kind)} · scenario ${printable(topology.scenario)} · version ${printable(topology.version)} · ${nodes.length} nodes / ${pods.length} pods`));
  const graph = node("ul", null, "dependency-map");
  for (const edge of (topology.dependencies || []).slice(0, 20)) {
    graph.append(node("li", `${printable(edge.source)} → ${printable(edge.target)}${edge.reachable === false ? " · logically blocked" : ""}`));
  }
  $("topology").append(graph);
  for (const [label, records] of [["Simulated nodes", nodes], ["Simulated deployments", topology.deployments || []],
    ["Simulated pods", pods], ["Simulated service telemetry", topology.services || []],
    ["Logical network rules", topology.network || []], ["Logical firewall rules", topology.firewall || []]]) {
    const disclosure = node("details");
    disclosure.append(node("summary", `${label} (${records.length})`));
    for (const item of records.slice(0, 20)) {
      const list = node("dl");
      fields(list, item);
      disclosure.append(list);
    }
    $("topology").append(disclosure);
  }
  const queue = node("details");
  queue.append(node("summary", "Simulated queue observation (no purge/reset action)"));
  const details = node("dl");
  fields(details, topology.queue || {"State": "Unavailable"});
  queue.append(details);
  $("topology").append(queue);
}

function renderNotifications(incidents) {
  const escalated = incidents.filter(incident => incident.status === "escalated");
  $("open-escalations").textContent = `Read escalation inbox · ${escalated.length} in recent snapshot`;
  $("notifications").replaceChildren();
  if (!escalated.length) $("notifications").append(node("p", "No escalated incidents in this bounded snapshot. Not a claim that all historical cases are resolved."));
  for (const incident of escalated) {
    const disclosure = node("details");
    disclosure.append(node("summary", `${incident.id} · human review required`));
    const list = node("dl");
    fields(list, {
      "Status": incident.status,
      "Reason": incident.escalation?.reason || incident.error || incident.reason,
      "Suggested plan": incident.escalation || "Detailed plan unavailable in this snapshot.",
      "Action boundary": "Human review only. No destructive execution or permission from business context.",
      "Business context": incident.business_context || "No human note recorded.",
    });
    disclosure.append(list);
    if (incident.escalation?.patch_diff) {
      disclosure.append(node("h4", "Predefined code-fix diff · review only"),
        node("pre", incident.escalation.patch_diff),
        node("p", "No source editing, arbitrary execution or patch activation is available here."));
    }
    $("notifications").append(disclosure);
  }
  refreshCaseOptions($("context-incident"), incidents, "Choose a current incident");
  renderContext();
}

function renderContext() {
  const incident = (current?.incidents || []).find(item => item.id === $("context-incident").value);
  $("context-revision").textContent = incident ? `Expected context revision: ${incident.business_context?.revision ?? 0} (stale revisions are rejected)` :
    $("context-incident").value ? "Selected case is outside the latest snapshot; revision unavailable. Draft retained. Refresh or reselect before saving." :
      "Select an incident from the current snapshot.";
  $("context-current").textContent = incident?.business_context ?
    `Current human context: ${incident.business_context.note} · ${incident.business_context.author} · ${incident.business_context.updated_at}` :
    "No human context observed for this selection.";
}

function renderCase() {
  const incident = (current?.incidents || []).find(item => item.id === selectedCase);
  $("current-case-status").textContent = incident ?
    `Selected case ${incident.id} · server status: ${printable(incident.status)}${incident.escalation ? " · human review required; proposed destructive work is not executable" : ""}` :
    selectedCase ? `Selected case ${selectedCase} is outside the current bounded snapshot; status unavailable.` :
      "No case selected for this chat. Choose a current case or let the server create one.";
}

function renderSandbox(result) {
  $("sandbox-result").replaceChildren();
  if (result.simulated !== true) {
    $("sandbox-result").append(node("p", "Synthetic response unavailable; no workload result inferred."));
    return;
  }
  const response = result.response || {};
  $("sandbox-result").append(node("p", `Workload state: ${printable(result.state_status)} · synthetic HTTP-style response ${printable(response.status_code)} · ${printable(response.root_cause)}`),
    node("p", `Service version ${printable(result.version)} · observed ${printable(result.observed_at)} · sampled ${printable(result.sampled_requests)} requests / ${printable(result.sampled_failures)} failures`, "muted"));
  const disclosure = node("details");
  disclosure.append(node("summary", "Read the synthetic request trace and body"));
  const list = node("ol", null, "timeline");
  for (const hop of (response.trace || []).slice(0, 30)) {
    list.append(node("li", `${printable(hop.service)} · ${printable(hop.status_code)} · ${printable(hop.error)}`));
  }
  disclosure.append(list, node("pre", printable(response.body)), node("p", "The probe reads persisted state and runs bounded Python diagnostics; it does not mutate state, call a model or create network infrastructure."));
  $("sandbox-result").append(disclosure);
}

async function refresh() {
  try {
    renderStatus(await api("/api/status"));
  } catch (error) {
    if (current) showSetup({setup: "Status unavailable. Retry a read-only refresh; do not act on stale controls."});
    throw error;
  }
}

function actionButton(text, callback, disabled = false, className = "") {
  const button = node("button", text, className);
  button.type = "button";
  button.disabled = disabled;
  button.dataset.webAction = "";
  button.addEventListener("click", () => act(callback));
  return button;
}

function renderProposals(items) {
  $("proposals").replaceChildren();
  $("proposal-context").textContent = sessionProposal ? `Proposal explicitly investigated or acted on in this browser: ${sessionProposal}` :
    "No proposal from this browser investigation. Listed proposals are historical/current server state, not lesson progress.";
  if (!items.length) $("proposals").append(node("p", "No proposals recorded."));
  for (const proposal of items) {
    const detail = node("details");
    detail.append(node("summary", `${proposal.operation || "Proposed action"} · ${proposal.id} · ${proposal.status || "pending"}${proposal.id === sessionProposal ? " · this browser session" : " · server history"}`));
    detail.open = proposal.id === sessionProposal;
    const card = node("article", null, "proposal");
    card.append(node("h3", proposal.operation || "Proposed action"),
      node("p", `${proposal.id} · ${proposal.status || "pending"}`, "muted"));
    const details = node("dl");
    fields(details, {
      "Bound before value": proposal.before?.pool_size ?? proposal.current_value,
      "Live current value": current?.live?.pool_size,
      "Proposed value": proposal.proposed_value,
      "Target / version": `${printable(proposal.service_id)} / ${printable(proposal.target_version)}`,
      "Risk": proposal.risk,
      "Expected impact": proposal.expected_impact,
      "Expiry": proposal.expires_at,
      "Rollback controls": proposal.rollback || proposal.rollback_controls,
      "Exact approval digest": proposal.digest,
      "Persisted resolution ID": proposal.resolution_id,
    });
    card.append(details);
    const raw = node("details");
    raw.append(node("summary", "Evidence, policy decision and verification record"));
    const rawFields = node("dl");
    fields(rawFields, {"Evidence provenance": proposal.evidence, "Policy decision": proposal.policy_decision, "Verification record": "Detailed resolution readback is not returned in this snapshot. See persisted proposal status and resolution ID."});
    raw.append(rawFields);
    card.append(raw);
    const disabled = !canHuman("operator") || proposal.status !== "proposed" ||
      !proposal.digest || !Number.isFinite(Date.parse(proposal.expires_at)) ||
      Date.parse(proposal.expires_at) <= Date.now();
    const id = encodeURIComponent(proposal.id);
    card.append(actionButton("Approve exact action", async () => {
      if (!window.confirm(`Approve ${proposal.operation}: ${proposal.current_value} → ${
        proposal.proposed_value}, target version ${proposal.target_version}?\nDigest: ${
        proposal.digest}`)) return false;
      const result = await api(`/api/proposals/${id}/approve`, {digest: proposal.digest});
      sessionProposal = proposal.id;
      recordObservation("recovery", `Exact approval acknowledged for ${proposal.id}: ${printable(result.status)}. Not yet a verified recovery or learned memory.`);
      await refresh();
    }, disabled));
    card.append(actionButton("Reject", async () => {
      await api(`/api/proposals/${id}/reject`, {digest: proposal.digest});
      recordObservation("recovery", `Exact rejection acknowledged for ${proposal.id}. No recovery or memory learning claimed.`);
      await refresh();
    }, disabled, "secondary"));
    detail.append(card);
    $("proposals").append(detail);
  }
}

function renderHistory(items) {
  $("history").replaceChildren();
  if (!items.length) $("history").append(node("li", "No durable events recorded."));
  for (const event of items) {
    const item = node("li");
    item.append(node("strong", event.action || event.event || event.type),
      node("p", printable(event.summary || event.reason || event.decision ||
        event.error || event.mode || event.status || event.source)),
      node("small", `${printable(event.observed_at || event.reviewed_at ||
        event.created_at || event.timestamp)} · ${
        printable(event.subject || event.reviewed_by || event.actor || event.principal)} · ${
        printable(event.proposal_id || event.memory_id || event.incident_id)}`));
    $("history").append(item);
  }
}

async function renderEvidence(result) {
  for (const url of imageURLs) URL.revokeObjectURL(url);
  imageURLs.clear();
  $("evidence").replaceChildren();
  const retrieval = result.evidence || {};
  const records = Array.isArray(retrieval) ? retrieval : retrieval.hits || [];
  $("evidence").append(node("p", `Retrieval model: ${printable(retrieval.model)} · latency ${
    printable(retrieval.latency_ms)} ms · RU ${printable(retrieval.ru)}`, "muted"));
  if (!records.length) $("evidence").append(node("p", "No historical evidence hits returned for this investigation."));
  for (const hit of records) {
    const disclosure = node("details");
    disclosure.append(node("summary", `${hit.kind || "Evidence"} · ${hit.title || hit.id || "Historical evidence"}`));
    const card = node("article", null, "evidence-card");
    card.append(node("h4", hit.title || hit.id || "Historical evidence"));
    const details = node("dl");
    fields(details, {
      "Source": hit.source_label || hit.source || hit.source_name || hit.source_incident_id,
      "Capture time": hit.captured_at || hit.observed_at,
      "Score / vector distance": hit.score ?? hit.distance,
      "Model": hit.model || retrieval.model,
      "Summary": hit.summary || hit.text,
    });
    card.append(details);
    disclosure.append(card);
    $("evidence").append(disclosure);
    if (hit.id && (hit.kind === "image" || hit.content_type?.startsWith("image/") ||
      hit.image_ref || hit.image_id || hit.image_available)) {
      let requested = false;
      disclosure.addEventListener("toggle", async () => {
        if (!disclosure.open || requested) return;
        requested = true;
        try {
          const response = await fetch(`/api/evidence/${encodeURIComponent(hit.image_id || hit.id)}/image`,
            {credentials: "same-origin"});
          if (!response.ok) throw new Error("Historical image unavailable.");
          const blob = await response.blob();
          if (!["image/png", "image/jpeg", "image/webp"].includes(blob.type)) {
            throw new Error("Unsupported historical image.");
          }
          if (lastInvestigation !== result) return;
          const url = URL.createObjectURL(blob);
          imageURLs.add(url);
          const image = node("img");
          image.src = url;
          image.alt = String(hit.title || "Historical incident evidence");
          image.loading = "lazy";
          card.prepend(image);
        } catch (error) {
          card.append(node("p", error.message, "muted"));
        }
      });
    }
  }
}

async function investigate(event) {
  event.preventDefault();
  await act(async () => {
    const requestedCase = $("incident").value;
    const selectionAtSend = selectedCase;
    const body = {question: $("question").value, memory_enabled: $("use-memory").checked};
    if (requestedCase) body.incident_id = requestedCase;
    appendConversation("You", body.question, body.incident_id ? `Case ${body.incident_id}` : "Requesting a new scoped case");
    let result;
    try {
      result = await api("/api/investigate", body);
    } catch (error) {
      appendConversation("Request unavailable", error.message, "No investigation outcome verified.");
      throw error;
    }
    lastInvestigation = result;
    const resultCase = result.incident_id || (typeof result.incident === "string" ? result.incident : result.incident?.id);
    if (resultCase && $("incident").value === requestedCase) {
      selectReturnedCase(resultCase);
      if (selectedCase === selectionAtSend) selectedCase = resultCase;
    }
    sessionProposal = result.proposal?.id || null;
    const toolSummary = (result.tool_activity || []).slice(0, 6).map(item =>
      `${item.tool || item.name}: ${printable(item.summary || item.status)}`).join(" · ");
    appendConversation("SRE agent", printable(result.summary),
      `Case ${printable(resultCase)} · ${printable(result.conclusion_status)}${toolSummary ? ` · Tools: ${toolSummary}` : ""}`);
    recordObservation("investigate", `Investigation returned for ${printable(result.incident || result.incident_id)}. Conclusion: ${printable(result.conclusion_status)}. ${
      result.current_proof === true ? "Current tool proof reported; not approval." : "No current tool proof confirmed."}`);
    recordObservation("evidence", `Evidence retrieval returned ${(result.evidence?.hits || []).length} hits for this browser investigation. Historical similarity is not current verification.`);
    $("answer").replaceChildren(node("h3", "Investigation summary"),
      node("p", printable(result.summary)),
      node("small", `Model ${printable(result.model)} · usage ${printable(result.usage)} · incident ${
        printable(result.incident_id || (typeof result.incident === "string" ?
          result.incident : result.incident?.id))}`));
    if (result.escalation) {
      const escalation = node("details");
      escalation.append(node("summary", "Nonexecutable plan · human review required"));
      const values = node("dl");
      fields(values, result.escalation);
      escalation.append(values, node("p", "This plan has no execution/approval button. Human context does not authorize destructive operations."));
      if (result.escalation.patch_diff) {
        escalation.append(node("pre", result.escalation.patch_diff),
          node("p", "Predefined diff for human code review only. No patch activation or arbitrary source execution."));
      }
      $("answer").append(escalation);
    }
    $("tools").replaceChildren();
    for (const activity of result.tool_activity || []) {
      const item = node("li");
      item.append(node("strong", activity.tool || activity.name),
        node("p", printable(activity.summary || activity.status)),
        node("small", `Latency ${printable(activity.duration_ms ?? activity.latency_ms)} ms · ${
          printable(activity.source || activity.model || "")}`));
      $("tools").append(item);
    }
    const recalled = result.memory || {};
    $("recalled").replaceChildren(node("p", `Status: ${printable(recalled.processing_status)} · ${
      (recalled.memories || []).length} historical memory records · latency ${printable(recalled.latency_ms)} ms`));
    for (const memory of recalled.memories || []) {
      const detail = node("details");
      detail.append(node("summary", `Historical ${memory.memory_type || "memory"} ${memory.id} · ${memory.review}`),
        node("p", printable(memory.content)),
        node("small", `Source incident ${printable(memory.source_incident_id)} · resolution ${
          printable(memory.source_resolution_id)} · ${printable(memory.trust)}`));
      $("recalled").append(detail);
    }
    await renderEvidence(result);
    await refresh();
  });
}

async function memories() {
  let response;
  try {
    response = await api("/api/memories");
  } catch (error) {
    $("memory-count").textContent = "Memory listing unavailable. Previously loaded records are stale; no readiness or count confirmed.";
    $("memories").replaceChildren(node("p", "Retry Read memories when native memory services are available."));
    throw error;
  }
  const items = Array.isArray(response) ? response : response.items || response.memories || [];
  $("memories").replaceChildren();
  const counts = {};
  for (const memory of items) counts[memory.memory_type || "unspecified"] = (counts[memory.memory_type || "unspecified"] || 0) + 1;
  $("memory-count").textContent = `${items.length} visible retrieval-ready records (${Object.entries(counts).map(([kind, count]) => `${kind}: ${count}`).join(", ") || "none returned"}). Bounded authorized view, not total native storage count. Read ${new Date().toLocaleTimeString()}.`;
  recordObservation("memory", `Read ${items.length} authorized retrieval-ready records. Not a claim that a new case was learned by this lesson; pending/excluded counts unavailable.`);
  if (!items.length) $("memories").append(node("p", "No retrieval-ready records returned. Native storage may contain pending, excluded or older records outside this view."));
  for (const memory of items) {
    const disclosure = node("details");
    disclosure.append(node("summary", `${memory.memory_type || "Memory"} · ${memory.id} · ${memory.review || "review not recorded"}`));
    const card = node("article", null, "proposal");
    card.append(node("h3", memory.title || memory.id));
    const details = node("dl");
    fields(details, {
      "Native type": memory.memory_type,
      "Historical content": memory.procedure || memory.content || memory.summary,
      "Human review (separate from processing)": memory.review,
      "Processing status": memory.processing_status,
      "Reviewed by": memory.reviewed_by,
      "Provenance": memory.provenance || memory.source_ids || {
        incident: memory.source_incident_id, resolution: memory.source_resolution_id,
        thread: memory.source_thread_id, trust: memory.trust,
      },
      "Native thread": memory.thread_id,
      "Readiness checks": "Server list filters by complete receipt, verified resolution, scope/thread, content hash and valid vector. Raw hashes/vectors not returned.",
      "Validity / expiry (if provided)": memory.expires_at,
      "Last review": memory.reviewed_at,
      "Review reason": memory.review_reason || memory.reason,
    });
    card.append(details);
    for (const action of ["review", "invalidate"]) {
      card.append(actionButton(action === "review" ? "Review" : "Invalidate", async () => {
        const reason = window.prompt(`Reason to ${action} this procedure (required):`);
        if (!reason?.trim()) return false;
        await api(`/api/memories/${encodeURIComponent(memory.id)}/${action}`, {reason});
        await memories();
        recordObservation("memory", `${action} acknowledged for ${memory.id}; invalidated records are excluded from retrieval, deletion may require retry.`);
        await refresh();
      }, !canHuman("operator") || !memory.id, "secondary"));
    }
    disclosure.append(card);
    $("memories").append(disclosure);
  }
}

async function changeMode(mode, policy) {
  if (!current?.control) throw new Error("Refresh a current control version before changing mode.");
  const body = {mode, expected_version: current.control.version};
  if (policy) body.policy = policy;
  await api("/api/mode", body);
  recordObservation(mode === "paused" ? "pause" : mode === "guarded" ? "inject" : "recurrence",
    `Mode request acknowledged: ${mode}. Spent budgets are not reset; this is not a verified recovery.`);
  await refresh();
}

$("refresh").addEventListener("click", () => act(async () => {
  await refresh();
  recordObservation("baseline", "Snapshot read successfully. Current state is an observation, not a tutorial recovery.");
}));
$("investigation-form").addEventListener("submit", investigate);
$("load-memories").addEventListener("click", () => act(memories));
for (const button of document.querySelectorAll("[data-mode]")) {
  button.addEventListener("click", () => act(async () => {
    if (button.dataset.mode === "autonomous" &&
      !window.confirm("Enable bounded autonomous execution under the current policy?")) return false;
    await changeMode(button.dataset.mode);
  }));
}
$("emergency-stop").addEventListener("click", async () => {
  try {
    await changeMode("paused");
    notice("Pause acknowledged. Completed actions are not undone.");
  } catch (error) {
    notice(error.message, true);
  }
});
$("prepare-guarded").addEventListener("click", () => act(() => changeMode("guarded")));
$("enable-autonomous").addEventListener("click", () => act(async () => {
  if (!window.confirm("Enable Autonomous under the displayed current policy? This does not reset spent budgets.")) return false;
  await changeMode("autonomous");
}));
$("policy-form").addEventListener("submit", (event) => {
  event.preventDefault();
  act(() => changeMode(current.control.mode, {
    expires_at: new Date(`${$("policy-expiry").value}Z`).toISOString(),
    max_actions: Number($("policy-actions").value),
    max_attempts: Number($("policy-attempts").value),
    cooldown_seconds: Number($("policy-cooldown").value),
    allow_rollback: $("policy-rollback").checked,
  }));
});
$("inject").addEventListener("click", () => act(async () => {
  if (!current || current.control.mode !== "guarded") throw new Error("Select Guarded and refresh before injecting a failure.");
  if (!window.confirm("Change only the designated development payments workload?")) return false;
  await api("/api/scenario", {scenario: $("scenario").value});
  recordObservation("inject", `Development scenario ${$("scenario").value} acknowledged. No recovery or learned memory inferred.`);
  await refresh();
}));
$("auto-refresh").addEventListener("change", () => {
  if (polling) clearInterval(polling);
  polling = $("auto-refresh").checked ? setInterval(() => {
    if (!document.hidden && !busy) act(refresh);
  }, 10000) : null;
});
for (const [index, lesson] of lessons.entries()) {
  const button = node("button", `${index + 1}. ${lesson.title}`);
  button.type = "button";
  button.dataset.step = String(index);
  button.addEventListener("click", () => {
    selectedStep = index;
    renderLesson(true);
  });
  $("step-nav").append(button);
}
for (const path of ["web", "cli"]) {
  $(`choose-${path}`).addEventListener("click", () => {
    selectedPath = path;
    renderLesson(true);
  });
}
$("change-path").addEventListener("click", () => {
  selectedPath = null;
  renderLesson();
  $("choose-web").focus();
});
for (const [id, direction] of [["previous-step", -1], ["next-step", 1]]) {
  $(id).addEventListener("click", () => {
    selectedStep = Math.max(0, Math.min(lessons.length - 1, selectedStep + direction));
    renderLesson(true);
  });
}
$("cli-refresh").addEventListener("click", () => act(refresh));
for (const id of ["refresh-verification", "refresh-incidents"]) {
  $(id).addEventListener("click", () => act(refresh));
}
$("sandbox-probe").addEventListener("click", () => act(async () => {
  const result = await api("/api/sandbox/request", {});
  renderSandbox(result);
  recordObservation(lessons[selectedStep].id, `Read-only synthetic probe returned ${printable(result.response?.status_code)}; server workload state ${printable(result.state_status)}. Not a recovery, approval or learned case.`);
}));
$("sandbox-init").addEventListener("click", () => act(async () => {
  if (!$("sandbox-consent").checked) throw new Error("Explicit synthetic bootstrap consent is required.");
  if (!window.confirm("Initialize only missing logical infrastructure? This preserves mode and spent budgets; adding missing state changes service version.")) return false;
  const result = await api("/api/sandbox/bootstrap", {consent: true});
  recordObservation("baseline", `Synthetic bootstrap acknowledged. Changed: ${printable(result.changed)} · version ${printable(result.version)}. No resources provisioned or budgets replenished.`);
  await refresh();
}));
$("open-escalations").addEventListener("click", () => {
  selectedStep = lessons.findIndex(lesson => lesson.id === "pause");
  renderLesson();
  openControl("pause-panel");
  $("help-title").focus();
});
$("context-incident").addEventListener("change", () => {
  selectedCase = $("context-incident").value || null;
  renderContext();
  renderCase();
});
$("incident").addEventListener("change", () => {
  selectedCase = $("incident").value || null;
  renderCase();
});
$("context-form").addEventListener("submit", (event) => {
  event.preventDefault();
  act(async () => {
    const incident = (current?.incidents || []).find(item => item.id === $("context-incident").value);
    if (!incident) throw new Error("Choose an incident from a fresh snapshot first.");
    const note = $("context-note").value.trim();
    if (!note) throw new Error("A nonempty human context note is required.");
    const result = await api(`/api/incidents/${encodeURIComponent(incident.id)}/context`, {
      note, expected_revision: incident.business_context?.revision ?? 0,
    });
    recordObservation("pause", `Human context saved for ${incident.id}, revision ${printable(result.business_context?.revision)}. No permissions or approvals granted.`);
    await refresh();
  });
});
$("guide-open-control").addEventListener("click", () => openControl(lessonControls[selectedStep]));
for (const [label, question] of questionChoices) {
  const button = node("button", label, "secondary");
  button.type = "button";
  button.addEventListener("click", () => {
    $("question").value = question;
    $("question").focus();
  });
  $("question-chips").append(button);
}
renderLesson();
act(async () => {
  await refresh();
  if ($("auto-refresh").checked) {
    polling = setInterval(() => {
      if (!document.hidden && !busy) act(refresh);
    }, 10000);
  }
});
