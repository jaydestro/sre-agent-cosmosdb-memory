import json
import subprocess
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

from app.config import Settings
from app.main import create_app
from scripts.seed import consent

ROOT = Path(__file__).resolve().parents[2]


def test_delivered_console_has_accessible_primary_controls_and_no_inline_script():
    with TestClient(create_app(Settings(_env_file=None))) as client:
        response = client.get("/")
        assert response.status_code == 200
        for text in (
            'lang="en"',
            'aria-live="polite"',
            "Live service metrics",
            "Historical evidence",
            "Approval",
            "Approval &amp; verification",
            "Emergency stop",
            "Verified native memory inspection",
            "Durable worker, elevation and action history",
            "Developer setup required",
        ):
            assert text in response.text
        assert '<script src="/static/app.js" defer></script>' in response.text
        assert "onclick=" not in response.text
        assert client.get("/static/styles.css").status_code == 200


def test_browser_code_only_uses_text_nodes_for_untrusted_content():
    source = (ROOT / "app" / "web" / "app.js").read_text(encoding="utf-8")
    for sink in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval("):
        assert sink not in source
    assert "textContent" in source
    assert "X-Requested-With" in source and "IncidentMemory" in source
    assert "URL.createObjectURL" in source
    assert "setInterval" in source and "10000" in source


def test_javascript_is_valid():
    completed = subprocess.run(
        ["node", "--check", str(ROOT / "app" / "web" / "app.js")],
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stderr


def run_browser_script(script):
    """Exercise the packaged controller in a dependency-free DOM/event harness."""
    harness = r"""
const fs = require("fs"), vm = require("vm"), assert = require("assert/strict");
class Element {
  constructor(tag = "div") {
    this.tagName = tag; this.children = []; this.dataset = {}; this.listeners = {};
    this.attributes = {}; this.hidden = false; this.disabled = false;
    this._value = ""; this.selected = false;
    this.checked = false; this._text = ""; this.elements = [];
  }
  get options() { return this.children.filter(child => child.tagName === "option"); }
  get value() {
    return this.tagName === "select" ?
      this.options.find(option => option.selected)?.value || "" : this._value;
  }
  set value(value) {
    if (this.tagName === "select") {
      for (const option of this.options) option.selected = option.value === String(value);
    } else this._value = String(value);
  }
  normalizeSelection() {
    if (this.tagName === "select" && !this.options.some(option => option.selected))
      if (this.options[0]) this.options[0].selected = true;
  }
  set textContent(value) { this._text = String(value); this.children = []; }
  get textContent() { return this._text + this.children.map(child => child.textContent).join(" "); }
  append(...children) { this.children.push(...children); this.normalizeSelection(); }
  prepend(...children) { this.children.unshift(...children); }
  replaceChildren(...children) {
    this._text = ""; this.children = children; this.normalizeSelection();
  }
  get firstChild() { return this.children[0]; }
  setAttribute(key, value) { this.attributes[key] = value; }
  removeAttribute(key) { delete this.attributes[key]; }
  addEventListener(event, callback) { (this.listeners[event] ||= []).push(callback); }
  contains(element) {
    return this.elements.includes(element) ||
      this.children.some(child => child === element || child.contains(element));
  }
  focus() { document.activeElement = this; }
  async trigger(event = "click") {
    for (const callback of this.listeners[event] || []) await callback({preventDefault() {}});
  }
}
const html = fs.readFileSync("app/web/index.html", "utf8");
const all = [], ids = {}, stack = [];
for (const match of html.matchAll(/<(\/?)([a-z][a-z0-9]*)\b([^>]*)>/g)) {
  if (match[1]) { stack.pop(); continue; }
  const element = new Element(match[2]), attrs = match[3];
  const id = attrs.match(/\bid="([^"]+)"/), task = attrs.match(/data-task="([^"]+)"/);
  const mode = attrs.match(/data-mode="([^"]+)"/);
  const value = attrs.match(/\bvalue="([^"]*)"/);
  if (id) ids[id[1]] = element;
  if (task) element.dataset.task = task[1];
  if (mode) element.dataset.mode = mode[1];
  element.hidden = /\bhidden\b/.test(attrs);
  element.disabled = /\bdisabled\b/.test(attrs);
  element.checked = /\bchecked\b/.test(attrs);
  if (value) element.value = value[1];
  all.push(element);
  stack.at(-1)?.append(element);
  if (!["input", "meta", "link", "img", "br", "hr"].includes(match[2])) stack.push(element);
}
ids["policy-form"].elements = ["policy-expiry", "policy-actions", "policy-attempts",
  "policy-cooldown", "policy-rollback"].map(id => ids[id]);
ids["investigation-form"].elements = ["question", "incident", "use-memory"].map(id => ids[id]);
ids["context-form"].elements = ["context-incident", "context-note"].map(id => ids[id]);
const descendants = () => {
  const result = new Set(all);
  function visit(element) {
    for (const child of element.children) { result.add(child); visit(child); }
  }
  for (const element of all) visit(element);
  return [...result];
};
const document = {
  activeElement: null, hidden: false,
  getElementById: id => ids[id],
  createElement: tag => new Element(tag),
  querySelectorAll(selector) {
    return descendants().filter(element => selector.split(",").some(part => {
      part = part.trim();
      if (part === "[data-task]") return element.dataset.task !== undefined;
      if (part === "[data-mode]" || part === "button[data-mode]")
        return element.dataset.mode !== undefined;
      if (part === "[data-step]") return element.dataset.step !== undefined;
      if (part === "[data-web-action]") return element.dataset.webAction !== undefined;
      if (part.includes(" button")) {
        const parent = ids[part.split(" ")[0].slice(1)];
        const found = [];
        function scan(item) {
          for (const child of item.children) { found.push(child); scan(child); }
        }
        scan(parent);
        return found.includes(element) && element.tagName === "button";
      }
      return part.startsWith("#") && ids[part.slice(1)] === element;
    }));
  },
};
const requests = [];
let status = {
  available: true, operator: {subject: "engineer-a", roles: ["admin"]},
  live: {healthy: true, version: 42, observed_at: "2026-11-28T12:00:00Z",
    metrics: {error_rate: 0, latency_ms: 12, pool_utilization: .2}, pool_size: 100},
  control: {mode: "autonomous", version: 20, actions: 1, attempts: 3,
    policy: {enabled: true, expires_at: "2000-01-01T00:00:00Z",
      max_actions: 10, max_attempts: 3, cooldown_seconds: 60}},
  worker: {running: true, interval_seconds: 10, browser_required: false},
  observer: {simulated: true, phase: "observing", healthy: true, version: 42,
    severity: null, last_observed_at: "2026-11-28T12:00:00Z",
    incident_id: null, triage_status: "not_started", sampled_requests: 90,
    scaled_requests_per_day: 7776000, volume_is_scaled: true,
    traffic_scaling: "hypothetical demand rate x 86400; not measured throughput"},
  agent_role: {name: "Scoped SRE", instructions: "Read-only fixed SRE instructions",
    scope: "fixed-scope", service: "payments", authority: false},
  agent_limits: {max_steps: 7, max_tool_calls: 9, max_generated_tokens: 1234, timeout_seconds: 45},
  storage: {operations: "ops", evidence: "ev", native_memory: "native"},
  scenario_enabled: true, incidents: [], memory_reviews: [],
  proposals: [{id: "old", operation: "pool_adjust", status: "verified",
    resolution_id: "old-resolution"}],
  history: [{event: "verified", proposal_id: "old", created_at: "2000-01-01T00:00:00Z"}],
  snapshot_cache_seconds: 10,
};
let memoryResult = {items: []}, failedStatus = false, confirmResult = true;
let pollingCallback = null, investigationWait = null;
let sandboxResult = {simulated: true, version: 42, observed_at: "2026-11-28T12:00:00Z",
  state_status: "needs_human_review", sampled_requests: 90, sampled_failures: 90,
  response: {status_code: 503, root_cause: "network_blocked",
    trace: [{service: "payments", status_code: 503, error: "network_blocked"}],
    body: {error: "network_blocked"}}};
let investigateResult = {incident: "incident:new", summary: "<img src=x onerror=alert(1)>",
  conclusion_status: "unverified_model_hypothesis", current_proof: false,
  memory: {processing_status: "ready", memories: []}, evidence: {hits: []}, tool_activity: []};
const context = vm.createContext({
  document, window: {confirm: () => confirmResult, prompt: () => "explicit reason"},
  console, Date, Map, Set, URL,
  setInterval: callback => {pollingCallback = callback; return 1;},
  clearInterval: () => {pollingCallback = null;},
  fetch: async (path, options = {}) => {
    requests.push({path, options});
    if (path.endsWith("/image")) return {ok: true,
      blob: async () => new Blob(["private"], {type: "image/png"})};
    if (path === "/api/status") return {ok: !failedStatus, json: async () =>
      failedStatus ? {error: "Unavailable", available: false, setup: "Retry setup"} : status};
    if (path === "/api/memories") return {ok: true, json: async () => memoryResult};
    if (path === "/api/investigate") return {ok: true, json: async () => {
      if (investigationWait) await investigationWait;
      return investigateResult;
    }};
    if (path === "/api/sandbox/request") return {ok: true, json: async () => sandboxResult};
    if (path === "/api/sandbox/bootstrap") return {ok: true, json: async () =>
      ({simulated: true, initialized: true, changed: false, version: 42, authority: false})};
    return {ok: true, json: async () => ({status: "queued"})};
  },
});
vm.runInContext(fs.readFileSync("app/web/app.js", "utf8"), context);
const tick = async () => { for (let i = 0; i < 4; i++) await new Promise(setImmediate); };
const run = code => vm.runInContext(code, context);
(async () => {
  await tick();
"""
    completed = subprocess.run(
        [
            "node",
            "-e",
            harness + script + "\n})().catch(error => {console.error(error); process.exit(1);});",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0, completed.stderr


def test_navigation_is_read_only_and_history_never_completes_lesson():
    run_browser_script(
        r"""
assert.equal(ids.workspace.hidden, false);
assert.equal(ids.entry.hidden, false);
assert.equal(ids.guide.hidden, false);
assert.ok(ids.guide.contains(ids.entry));
assert.ok(!ids.guide.contains(ids["baseline-panel"]));
assert.equal(ids["chat-panel"].hidden, false);
assert.deepEqual(requests.map(item => item.path), ["/api/status"]);
await ids["choose-web"].trigger();
assert.equal(ids.workspace.hidden, false);
assert.equal(ids["baseline-panel"].hidden, false);
assert.match(ids["mode-description"].textContent, /autonomous.*20/);
assert.match(ids["step-observation"].textContent, /No operation verified/);
assert.equal(ids.inject.disabled, true);
assert.equal(ids["enable-autonomous"].disabled, true);
assert.match(ids.limits.textContent, /1234/);
assert.match(ids.limits.textContent, /3 \/ 3/);
for (const step of ids["step-nav"].children) {
  await step.trigger();
  assert.equal(ids["baseline-panel"].hidden, false);
  assert.equal(ids["chat-panel"].hidden, false);
  assert.equal(ids.guide.hidden, false);
}
assert.match(ids["task-title"].textContent, /Escalate/);
assert.match(ids["step-observation"].textContent, /No operation verified/);
assert.equal(ids["baseline-panel"].hidden, false);
assert.equal(ids["emergency-stop"].disabled, false);
assert.equal(requests.length, 1);
await ids["change-path"].trigger();
await ids["choose-cli"].trigger();
assert.equal(ids["cli-task"].hidden, false);
assert.match(ids["cli-command"].textContent, /--expected-version <CONTROL_VERSION>/);
assert.equal(ids["policy-form"].hidden, false);
assert.equal(ids["chat-panel"].hidden, false);
assert.match(ids["agent-phase"].textContent, /observing/);
assert.match(ids["step-observation"].textContent, /Terminal operations are not tracked/);
assert.equal(requests.length, 1);
"""
    )


def test_memory_view_distinguishes_native_types_review_and_bounded_empty_results():
    run_browser_script(
        r"""
await ids["choose-web"].trigger();
await ids["step-nav"].children[5].trigger();
assert.equal(ids["memories"].children.length, 0);
memoryResult = {items: [
  {id: "f", memory_type: "fact", content: "<img onerror=alert(1)>",
    review: "unreviewed", processing_status: "complete"},
  {id: "e", memory_type: "episodic", review: "reviewed", processing_status: "complete"},
  {id: "p", memory_type: "procedural", review: "unreviewed", processing_status: "complete"},
]};
await ids["load-memories"].trigger();
assert.match(ids["memory-count"].textContent, /fact: 1.*episodic: 1.*procedural: 1/);
assert.match(ids["memory-count"].textContent, /not total native storage count/);
assert.ok(ids.memories.children.every(item => item.tagName === "details" && !item.open));
assert.match(ids.memories.textContent, /<img onerror=alert\(1\)>/);
assert.match(ids["step-observation"].textContent, /Not a claim that a new case was learned/);
memoryResult = {items: []};
await ids["load-memories"].trigger();
assert.match(ids.memories.textContent, /pending, excluded or older/);
assert.match(ids["memory-count"].textContent, /0 visible/);
assert.ok(requests.every(item => item.options.method !== "POST"));
"""
    )


def test_health_phase_severity_role_and_scaled_traffic_use_server_observations():
    run_browser_script(
        r"""
status.live.healthy = false; status.live.root_cause = "backend_overload";
status.live.topology = {simulated: true, services: [
  {id: "gateway", status: "healthy", error_rate: 0, latency_ms: 80},
  {id: "payments", status: "degraded", error_rate: .5, latency_ms: 1200},
  {id: "checkout", status: "degraded", error_rate: 1, latency_ms: 1800},
  {id: "inventory", status: "not_observed", error_rate: 0, observed: false}],
  dependencies: [{source: "checkout", target: "payments", reachable: false}],
  network: [{source: "checkout", target: "payments", enabled: true}],
  firewall: [{source: "checkout", target: "payments", allow: false}]};
status.observer.phase = "triaging"; status.observer.severity = "SEV2";
status.observer.incident_id = "case:live";
status.incidents = [{id: "case:live", severity: "SEV2", status: "investigating"},
  {id: "case:recovered", severity: "SEV1", status: "recovered_observed"}];
await ids.refresh.trigger();
const cards = ids["service-health"].children;
assert.ok(cards[0].className.includes("good"));
assert.ok(cards[1].className.includes("warning"));
assert.ok(cards[2].className.includes("bad"));
assert.ok(cards[3].className.includes("unknown"));
assert.match(cards[3].textContent, /No sampled requests/);
assert.match(ids["network-health"].textContent, /blocked: 1.*denied firewall rules: 1/);
assert.match(ids["agent-phase"].textContent, /triaging.*SEV2/);
assert.match(ids["known-cases"].textContent, /SEV2.*investigating.*case:live/);
assert.ok(!ids["known-cases"].textContent.includes("case:recovered"));
assert.match(ids["traffic-summary"].textContent, /7776000.*sample: 90.*Not a load benchmark/);
assert.match(ids["agent-role"].textContent, /Read-only fixed SRE instructions/);
for (const step of ids["step-nav"].children) await step.trigger();
await ids["choose-cli"].trigger();
assert.match(ids["agent-phase"].textContent, /triaging.*SEV2/);
assert.equal(requests.length, 2);
failedStatus = true;
await ids.refresh.trigger();
assert.match(ids["agent-phase"].textContent, /unavailable/);
assert.ok(!ids["service-health"].children.some(item => item.className?.includes("good")));
assert.match(ids["current-problems"].textContent, /unavailable/);
"""
    )


def test_question_chips_do_not_send_and_chat_history_is_bounded_text_only():
    run_browser_script(
        r"""
await ids["question-chips"].children[2].trigger();
assert.match(ids.question.value, /connection pool exhaustion/);
assert.equal(requests.length, 1);
for (let index = 0; index < 8; index++) {
  await ids["investigation-form"].trigger("submit");
}
assert.equal(requests.filter(item => item.options.method === "POST").length, 8);
assert.equal(ids.conversation.children.length, 12);
assert.match(ids.conversation.textContent, /SRE agent/);
assert.match(ids.conversation.textContent, /<img src=x onerror=alert\(1\)>/);
assert.match(ids.conversation.textContent, /Case incident:new.*unverified_model_hypothesis/);
assert.ok(!ids.conversation.children.some(item => item.tagName === "img"));
for (const step of ids["step-nav"].children) await step.trigger();
assert.equal(ids["chat-panel"].hidden, false);
assert.equal(ids["baseline-panel"].hidden, false);
assert.equal(ids.conversation.children.length, 12);
"""
    )


def test_agent_identity_can_investigate_but_human_controls_stay_disabled():
    run_browser_script(
        r"""
status.operator = {subject: "copilot", kind: "agent", roles: ["operator", "viewer"]};
status.control.mode = "guarded";
status.proposals = [{id: "candidate", operation: "pool_adjust", status: "proposed",
  digest: "a".repeat(64), expires_at: "2099-01-01T00:00:00Z"}];
await ids.refresh.trigger();
assert.ok(ids["investigation-form"].elements.every(item => !item.disabled));
assert.equal(ids["sandbox-probe"].disabled, false);
assert.equal(ids["sandbox-init"].disabled, true);
assert.equal(ids.inject.disabled, true);
assert.equal(ids["emergency-stop"].disabled, true);
assert.ok(ids["context-form"].elements.every(item => item.disabled));
assert.ok(document.querySelectorAll("#proposals button").every(item => item.disabled));
await ids["choose-cli"].trigger();
assert.equal(ids["sandbox-init"].disabled, true);
assert.match(ids["runtime-chat-guide"].textContent, /runtime chat.*never auto-approves/);
assert.match(ids["copilot-bridge-guide"].textContent, /investigate.*nonexecuting proposal/);
assert.ok(requests.every(item => item.options.method !== "POST"));
"""
    )


def test_polling_retains_existing_case_and_context_drafts_outside_bounded_snapshot():
    run_browser_script(
        r"""
status.incidents = [{id: "incident:selected", status: "open",
  business_context: {note: "Earlier context", revision: 2}},
  {id: "incident:other", status: "open"}];
await ids.refresh.trigger();
ids.incident.value = "incident:selected";
await ids.incident.trigger("change");
ids["context-incident"].value = "incident:selected";
await ids["context-incident"].trigger("change");
ids.question.value = "Investigate payment health with fresh evidence.";
ids["use-memory"].checked = false;
ids["context-note"].value = "Keep this unsent business context";
ids.question.focus();
status.incidents = [{id: "incident:other", status: "open"}];
pollingCallback(); await tick();
assert.equal(ids.incident.value, "incident:selected");
assert.equal(ids["context-incident"].value, "incident:selected");
assert.match(ids.incident.textContent, /outside.*snapshot/);
assert.equal(ids.question.value, "Investigate payment health with fresh evidence.");
assert.equal(ids["use-memory"].checked, false);
assert.equal(ids["context-note"].value, "Keep this unsent business context");
investigateResult.incident = "incident:selected";
await ids["investigation-form"].trigger("submit");
const sent = requests.find(item => item.path === "/api/investigate");
assert.deepEqual(JSON.parse(sent.options.body), {
  question: "Investigate payment health with fresh evidence.",
  memory_enabled: false, incident_id: "incident:selected"});
assert.match(ids.conversation.textContent, /Case incident:selected/);
assert.ok(!ids.conversation.textContent.includes("Requesting a new scoped case"));
"""
    )


def test_refresh_preserves_focused_case_picker_and_explicit_new_case_choice():
    run_browser_script(
        r"""
status.incidents = [{id: "incident:existing", status: "open"}];
await ids.refresh.trigger();
ids.incident.value = "incident:existing"; ids.incident.focus();
status.incidents = [{id: "incident:replacement", status: "open"}];
pollingCallback(); await tick();
assert.equal(ids.incident.value, "incident:existing");
ids.question.focus();
pollingCallback(); await tick();
assert.equal(ids.incident.value, "incident:existing");
ids.incident.value = "";
await ids.incident.trigger("change");
pollingCallback(); await tick();
assert.equal(ids.incident.value, "");
await ids["investigation-form"].trigger("submit");
const sent = requests.find(item => item.path === "/api/investigate");
assert.equal(JSON.parse(sent.options.body).incident_id, undefined);
"""
    )


def test_investigation_reply_does_not_overwrite_new_case_or_context_drafts():
    run_browser_script(
        r"""
status.incidents = [{id: "incident:submitted", status: "open"},
  {id: "incident:next", status: "open"}, {id: "incident:context", status: "open"}];
await ids.refresh.trigger();
ids.incident.value = "incident:submitted";
await ids.incident.trigger("change");
let finish;
investigationWait = new Promise(resolve => {finish = resolve;});
investigateResult.incident = "incident:submitted";
const pending = ids["investigation-form"].trigger("submit");
await tick();
ids.incident.value = "incident:next";
await ids.incident.trigger("change");
ids["context-incident"].value = "incident:context";
await ids["context-incident"].trigger("change");
ids.question.value = "Compare current payments diagnostics with verified historical memory.";
ids["use-memory"].checked = false;
ids["context-note"].value = "Unsent context for the next case";
finish(); await pending;
assert.equal(ids.incident.value, "incident:next");
assert.equal(ids["context-incident"].value, "incident:context");
assert.equal(ids.question.value,
  "Compare current payments diagnostics with verified historical memory.");
assert.equal(ids["use-memory"].checked, false);
assert.equal(ids["context-note"].value, "Unsent context for the next case");
assert.match(ids.conversation.textContent, /SRE agent.*Case incident:submitted/);
assert.equal(JSON.parse(requests.find(item =>
  item.path === "/api/investigate").options.body).incident_id, "incident:submitted");
"""
    )


def test_investigation_hypothesis_and_pause_remain_separate_and_stale_controls_disable():
    run_browser_script(
        r"""
await ids["choose-web"].trigger();
await ids["step-nav"].children[2].trigger();
await ids["investigation-form"].trigger("submit");
assert.match(ids.answer.textContent, /<img src=x onerror=alert\(1\)>/);
assert.match(ids["step-observation"].textContent,
  /unverified_model_hypothesis.*No current tool proof/);
assert.match(ids.evidence.textContent, /No historical evidence hits/);
assert.equal(requests.filter(item => item.options.method === "POST").length, 1);
run("busy = true");
await ids["emergency-stop"].trigger();
const pause = requests.find(item => item.path === "/api/mode");
assert.deepEqual(JSON.parse(pause.options.body), {mode: "paused", expected_version: 20});
assert.equal(pause.options.headers["X-Requested-With"], "IncidentMemory");
failedStatus = true;
run("busy = false");
await ids["refresh"].trigger();
assert.equal(ids.setup.hidden, false);
assert.equal(ids["emergency-stop"].disabled, true);
assert.equal(ids.inject.disabled, true);
assert.ok(ids["investigation-form"].elements.every(item => item.disabled));
assert.match(ids.notice.textContent, /Unavailable/);
"""
    )


def test_fake_topology_and_escalation_context_are_observations_not_execution():
    run_browser_script(
        r"""
status.live.topology = {simulated: true, kind: "single_process_fake_kubernetes",
  scenario: "black_friday", version: 42, nodes: [{id: "node-1", status: "ready"}],
  pods: [{id: "pod-1", status: "running"}], deployments: [], services: [],
  dependencies: [{source: "gateway", target: "payments"}],
  queue: {backlog_events: 10}};
status.incidents = [{id: "incident:review", status: "escalated",
  business_context: {note: "Earlier note", author: "human", revision: 2},
  escalation: {status: "requires_human_review", executable: false,
    blocked_operations: ["queue_purge"], reason: "<script>untrusted</script>"}}];
await ids["choose-web"].trigger();
await ids["refresh"].trigger();
assert.match(ids.topology.textContent, /gateway → payments/);
assert.match(ids.topology.textContent, /Simulated nodes/);
assert.equal(ids["topology-panel"].open, undefined);
await ids["open-escalations"].trigger();
assert.equal(ids["pause-panel"].hidden, false);
assert.match(ids.notifications.textContent, /queue_purge/);
assert.match(ids.notifications.textContent, /<script>untrusted<\/script>/);
assert.ok(!ids.notifications.children.some(item => item.tagName === "button"));
ids["context-incident"].value = "incident:review";
await ids["context-incident"].trigger("change");
assert.match(ids["current-case-status"].textContent, /escalated.*not executable/);
ids["context-note"].value = "  Black Friday traffic expected  ";
await ids["context-form"].trigger("submit");
await tick();
const request = requests.find(item => item.path.endsWith("/context"));
assert.deepEqual(JSON.parse(request.options.body),
  {note: "Black Friday traffic expected", expected_revision: 2});
assert.equal(requests.filter(item => item.options.method === "POST").length, 1);
assert.match(ids["step-observation"].textContent, /No permissions or approvals granted/);
"""
    )


def test_synthetic_response_failure_is_inspectable_and_bootstrap_requires_explicit_consent():
    run_browser_script(
        r"""
await ids["choose-web"].trigger();
assert.ok(!requests.some(item => item.path.startsWith("/api/sandbox")));
await ids["sandbox-probe"].trigger();
assert.match(ids["sandbox-result"].textContent, /needs_human_review.*503.*network_blocked/);
assert.match(ids["sandbox-result"].textContent, /payments.*503/);
assert.ok(!ids.notice.className.includes("error"));
assert.match(ids["step-observation"].textContent, /Not a recovery, approval or learned case/);
await ids["sandbox-init"].trigger();
assert.match(ids.notice.textContent, /consent is required/);
assert.ok(!requests.some(item => item.path === "/api/sandbox/bootstrap"));
ids["sandbox-consent"].checked = true;
await ids["sandbox-init"].trigger();
const bootstrap = requests.find(item => item.path === "/api/sandbox/bootstrap");
assert.deepEqual(JSON.parse(bootstrap.options.body), {consent: true});
assert.match(ids["step-observation"].textContent, /Changed: false.*No resources provisioned/);
assert.ok(!requests.some(item => item.path === "/api/mode" || item.path === "/api/scenario"));
"""
    )


def test_exact_approval_queue_and_verified_resolution_are_separate_observations():
    run_browser_script(
        r"""
await ids["choose-web"].trigger();
const own = {id: "new-proposal", operation: "pool_adjust", status: "proposed",
  digest: "a".repeat(64), expires_at: "2099-01-01T00:00:00Z",
  current_value: 50, proposed_value: 100, target_version: 42};
status.proposals.push(own);
investigateResult.proposal = own;
await ids["step-nav"].children[2].trigger();
await ids["investigation-form"].trigger("submit");
await ids["step-nav"].children[4].trigger();
assert.match(ids["step-observation"].textContent, /verification not confirmed/);
const approve = document.querySelectorAll("#proposals button")
  .filter(item => item.textContent === "Approve exact action").at(-1);
confirmResult = false;
await approve.trigger();
assert.ok(!requests.some(item => item.path.endsWith("/approve")));
confirmResult = true;
own.status = "queued";
await approve.trigger();
const request = requests.find(item => item.path.endsWith("/approve"));
assert.deepEqual(JSON.parse(request.options.body), {digest: own.digest});
assert.match(ids["step-observation"].textContent, /queued.*verification not confirmed/);
own.status = "verified"; own.resolution_id = "resolution:new";
await ids["refresh-verification"].trigger();
assert.match(ids["step-observation"].textContent,
  /verified resolution resolution:new.*memory readiness is separate/);
assert.ok(!requests.some(item => item.path.startsWith("/api/memories")));
"""
    )


def test_private_image_is_fetched_only_when_evidence_is_expanded():
    run_browser_script(
        r"""
await ids["choose-web"].trigger();
investigateResult.evidence = {model: "ME1", hits: [
  {id: "image:test", kind: "image", title: "Historical graph",
    image_ref: "/api/evidence/image:test/image"}]};
await ids["step-nav"].children[2].trigger();
await ids["investigation-form"].trigger("submit");
assert.ok(!requests.some(item => item.path.endsWith("/image")));
await ids["step-nav"].children[3].trigger();
const disclosure = ids.evidence.children.find(item => item.tagName === "details");
disclosure.open = true;
await disclosure.trigger("toggle");
assert.equal(requests.filter(item => item.path.endsWith("/image")).length, 1);
assert.ok(disclosure.textContent.includes("Historical graph"));
disclosure.open = false; await disclosure.trigger("toggle");
disclosure.open = true; await disclosure.trigger("toggle");
assert.equal(requests.filter(item => item.path.endsWith("/image")).length, 1);
"""
    )


def test_synthetic_artifacts_are_actual_decodable_images_and_real_text():
    manifest = json.loads((ROOT / "app" / "data" / "artifacts.json").read_text(encoding="utf-8"))
    assert len([item for item in manifest if item["kind"] == "image"]) == 3
    for item in manifest:
        path = ROOT / "app" / "data" / item["file"]
        if item["kind"] == "image":
            with Image.open(path) as image:
                assert image.size == (1200, 720)
                assert image.format == "PNG"
                image.verify()
        else:
            text = path.read_text(encoding="utf-8")
            assert "Synthetic" in text
            assert len(text) > 500


def test_scripts_refuse_unconsented_live_writes_without_clients():
    import pytest

    from app.errors import Forbidden, Unavailable

    with pytest.raises(Forbidden):
        consent(Settings(_env_file=None, allow_azure_use=True), False)
    with pytest.raises(Unavailable):
        consent(Settings(_env_file=None, allow_azure_use=False), True)
    with pytest.raises(Forbidden):
        consent(
            Settings(
                _env_file=None,
                allow_azure_use=True,
                cosmos_endpoint="https://example.invalid",
                app_env="production",
            ),
            True,
        )


async def test_all_live_script_entrypoints_gate_before_any_clients(monkeypatch):
    import pytest

    from app.errors import Forbidden, Unavailable
    from scripts.evaluate import evaluate
    from scripts.reset import reset
    from scripts.seed import seed

    def forbidden_client(*args, **kwargs):
        raise AssertionError("The live client must never be constructed")

    monkeypatch.setattr("app.cosmos.CosmosRepository", forbidden_client)
    disabled = Settings(_env_file=None, allow_azure_use=False)
    enabled = disabled.model_copy(update={"allow_azure_use": True})
    for command, args in ((seed, ()), (reset, ("healthy",)), (evaluate, ())):
        with pytest.raises(Forbidden):
            await command(enabled, False, *args)
        with pytest.raises(Unavailable):
            await command(disabled, True, *args)
