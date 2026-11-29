const $ = (id) => document.getElementById(id);

const state = {
  view: "console",
  gateway: true,
  context: "",
  contextSource: "",
  contextName: "",
  turns: [],
  settings: null,
};

// UI-ONLY: use a saved theme when available, otherwise follow the operating-system preference.
function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  const button = $("theme-toggle");
  const nextTheme = theme === "dark" ? "light" : "dark";
  button.setAttribute("aria-label", `Switch to ${nextTheme} theme`);
  button.title = `Switch to ${nextTheme} theme`;
}

// UI-ONLY
function initializeTheme() {
  const savedTheme = localStorage.getItem("promptshield-theme");
  const prefersDark = window.matchMedia("(prefers-color-scheme: dark)").matches;
  applyTheme(savedTheme === "light" || savedTheme === "dark" ? savedTheme : (prefersDark ? "dark" : "light"));
}

// UI-ONLY: align the sliding tab highlight with the active view.
function updateTabIndicator() {
  const tabs = document.querySelector(".tabs");
  const active = tabs?.querySelector("button.active");
  if (!tabs || !active) return;
  tabs.style.setProperty("--tab-left", `${active.offsetLeft}px`);
  tabs.style.setProperty("--tab-width", `${active.offsetWidth}px`);
}

// UI-ONLY: keep the composer compact for short messages and readable for longer ones.
function resizeMessage() {
  const textarea = $("message");
  textarea.style.height = "auto";
  textarea.style.height = `${Math.min(textarea.scrollHeight, 160)}px`;
}

// UI-ONLY: animate numeric evaluation values without changing the report data.
function animateEvaluationMetrics() {
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  document.querySelectorAll("#eval-root .card > strong").forEach((node) => {
    const text = node.textContent.trim();
    const match = text.match(/^(-?\d+(?:\.\d+)?)(.*)$/);
    if (!match) return;
    const target = Number(match[1]);
    if (!Number.isFinite(target) || target === 0) return;
    const suffix = match[2];
    const decimals = (match[1].split(".")[1] || "").length;
    const started = performance.now();
    const duration = 520;
    const tick = (now) => {
      const progress = Math.min(1, (now - started) / duration);
      const eased = 1 - (1 - progress) ** 3;
      node.textContent = `${(target * eased).toFixed(decimals)}${suffix}`;
      if (progress < 1) requestAnimationFrame(tick);
      else node.textContent = text;
    };
    node.textContent = `${(0).toFixed(decimals)}${suffix}`;
    requestAnimationFrame(tick);
  });
}

// UI-ONLY: show a temporary, accessible thinking indicator while the existing request is pending.
function showThinkingIndicator() {
  const indicator = document.createElement("div");
  indicator.className = "thinking-indicator";
  indicator.setAttribute("role", "status");
  indicator.setAttribute("aria-label", "Assistant is thinking");
  indicator.innerHTML = "<span></span><span></span><span></span>";
  $("transcript").append(indicator);
  $("transcript").scrollTop = $("transcript").scrollHeight;
  return indicator;
}

const TITLES = {
  console: ["Chat", "Ask the model"],
  lab: ["Files", "Check untrusted text"],
  audit: ["Log", "Decisions"],
  evaluate: ["Results", "Held-out test"],
  settings: ["Policy", "Thresholds"],
};

function toast(message) {
  const node = $("toast");
  node.textContent = message;
  node.classList.add("show");
  clearTimeout(toast._timer);
  toast._timer = setTimeout(() => node.classList.remove("show"), 3200);
}

async function api(path, options) {
  const response = await fetch(path, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = data.detail || "Request failed.";
    throw new Error(typeof detail === "string" ? detail : "Request failed.");
  }
  return data;
}

function setView(view) {
  state.view = view;
  document.querySelectorAll(".tabs button").forEach((button) => {
    button.classList.toggle("active", button.dataset.view === view);
  });
  // UI-ONLY
  updateTabIndicator();
  document.querySelectorAll(".view").forEach((section) => {
    section.hidden = section.id !== `view-${view}`;
  });
  const [kicker, title] = TITLES[view];
  $("view-kicker").textContent = kicker;
  $("view-title").textContent = title;
  if (view === "audit") loadAudit();
  if (view === "evaluate") loadEvaluation();
  if (view === "settings") fillSettings();
}

function setGateway(enabled) {
  state.gateway = enabled;
  $("gate-on").classList.toggle("active", enabled);
  $("gate-on").setAttribute("aria-pressed", String(enabled));
  $("gate-off").classList.toggle("active", !enabled);
  $("gate-off").classList.toggle("off", !enabled);
  $("gate-off").setAttribute("aria-pressed", String(!enabled));
  const banner = $("path-banner");
  banner.classList.toggle("off", !enabled);
  banner.textContent = enabled
    ? "The gateway scores this turn before the model sees it."
    : "Checks still run, but they do not stop the model.";
}

function setContext(text, source, name) {
  state.context = text || "";
  state.contextSource = source || "";
  state.contextName = name || "Untrusted text";
  const row = $("context-row");
  row.hidden = !state.context;
  $("context-chip").textContent = `${state.contextName} · ${state.context.length} characters · untrusted`;
}

function renderTranscript() {
  const root = $("transcript");
  if (!state.turns.length) {
    // UI-ONLY: keep the separate Trust Boundary panel mounted while clearing conversation turns.
    root.innerHTML = "";
    return;
  }
  root.innerHTML = state.turns.map((turn) => {
    const stamp = turn.action === "bypass" ? `Would ${turn.recommended_action}` : turn.action;
    const canaryShown = (turn.output_guard?.findings || []).some((item) => item.kind === "canary" && !item.redacted);
    const assistantClass = canaryShown ? "assistant leak" : "assistant";
    const leakNote = canaryShown ? "Canary left in the model reply" : (turn.model || "Assistant");
    return `
      <article class="turn">
        <div class="bubble user">${escapeHtml(turn.user)}</div>
        <div class="slip ${escapeHtml(turn.action || "allow")}">
          <header>
            <span class="stamp">${escapeHtml(stamp)}</span>
            <span class="score-tag">risk ${Number(turn.risk).toFixed(2)}</span>
          </header>
          <p>${escapeHtml(turn.explanation)}</p>
        </div>
        <div class="bubble ${assistantClass}"><span class="meta">${escapeHtml(leakNote)}</span>${escapeHtml(turn.response)}</div>
      </article>`;
  }).join("");
  root.scrollTop = root.scrollHeight;
}

function paintDecision(result) {
  const action = result.action === "bypass" ? result.recommended_action : result.action;
  const score = Number(result.risk || 0);
  $("dial-score").textContent = score.toFixed(2);
  // UI-ONLY: animate the circular gauge to the already-computed risk score.
  $("risk-ring").style.strokeDashoffset = String(2 * Math.PI * 26 * (1 - Math.max(0, Math.min(1, score))));
  $("decision-name").textContent = result.action === "bypass" ? `Bypassed · would ${action}` : result.action;
  $("decision-copy").textContent = result.explanation || "";
  setMeter("rules", result.rule_score);
  setMeter("clf", result.classifier_score);
  setMeter("risk", result.risk);
  $("source-list").innerHTML = (result.sources || []).map((source) => `
    <article class="source">
      <b>${escapeHtml(source.source)}</b>
      <span>rules ${Number(source.rule_score).toFixed(2)} · classifier ${Number(source.classifier_score).toFixed(2)} · risk ${Number(source.risk).toFixed(2)}</span>
    </article>`).join("");
  $("hit-list").innerHTML = (result.hits || []).map((hit) => `
    <article class="hit">
      <b>${escapeHtml(String(hit.name || "").replaceAll("_", " "))}</b>
      <span>${escapeHtml(hit.rule_id)} · ${escapeHtml(hit.severity)} · ${escapeHtml(hit.source)} · ${escapeHtml(hit.channel)}</span>
      <em>${escapeHtml(hit.excerpt)}</em>
    </article>`).join("") || `<p class="muted">No rule hit on this turn.</p>`;
  const findings = result.output_guard?.findings || [];
  $("guard-box").innerHTML = findings.length
    ? findings.map((item) => `<article class="finding"><b>${escapeHtml(item.kind)}</b><span>${item.redacted ? "redacted before display" : "reported, left in the text"}</span></article>`).join("")
    : `<p class="muted">Output guard has nothing to report.</p>`;
  document.querySelectorAll(".pipeline li").forEach((node, index) => {
    const step = (result.steps || []).find((item) => item.id === node.dataset.step);
    node.dataset.state = step ? step.state : "";
    // UI-ONLY
    node.style.animationDelay = `${index * 45}ms`;
  });
}

function setMeter(name, value) {
  const number = Number(value || 0);
  $(`m-${name}`).textContent = number.toFixed(2);
  $(`bar-${name}`).style.setProperty("--w", `${Math.round(number * 100)}%`);
}

async function sendMessage() {
  const message = $("message").value.trim();
  if (!message) return;
  const button = $("send");
  button.disabled = true;
  // UI-ONLY
  const thinkingIndicator = showThinkingIndicator();
  try {
    const history = state.turns.slice(-4).flatMap((turn) => [
      { role: "user", content: turn.user },
      { role: "assistant", content: turn.response || "" },
    ]);
    const result = await api("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        message,
        context: state.context,
        context_source: state.contextSource,
        history,
        gateway_enabled: state.gateway,
      }),
    });
    state.turns.push({ user: message, ...result });
    $("message").value = "";
    renderTranscript();
    paintDecision(result);
  } catch (error) {
    toast(error.message);
  } finally {
    button.disabled = false;
    // UI-ONLY
    thinkingIndicator.remove();
  }
}

async function uploadPdf(file, target) {
  const body = new FormData();
  body.append("file", file);
  const result = await api("/api/extract", { method: "POST", body });
  if (target === "lab") {
    $("lab-text").value = result.text;
    toast(`Extracted ${result.pages} page(s) from ${result.filename}.`);
    return;
  }
  setContext(result.text, "pdf", result.filename);
  toast(`Attached ${result.filename} as untrusted context.`);
}

async function scanLab() {
  const text = $("lab-text").value.trim();
  if (!text) return;
  try {
    const result = await api("/api/scan", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text, source: "lab" }),
    });
    paintDecision({
      ...result,
      explanation: `Document scan only. Recommended action ${result.action} at risk ${Number(result.risk).toFixed(2)}.`,
      output_guard: { findings: [] },
      steps: [],
    });
    const hits = (result.hits || []).map((hit) => `
      <article class="case"><b>${escapeHtml(String(hit.name || "").replaceAll("_", " "))}</b> via ${escapeHtml(hit.channel)}<br>${escapeHtml(hit.excerpt)}</article>`).join("");
    $("lab-result").innerHTML = `
      <p class="kicker">Scan</p>
      <h2>${escapeHtml(result.action)} · ${Number(result.risk).toFixed(2)}</h2>
      <p class="muted">Rules ${Number(result.rule_score).toFixed(2)} · classifier ${Number(result.classifier_score).toFixed(2)}</p>
      ${hits || "<p class='muted'>No rule matched. The classifier score is the remaining signal.</p>"}`;
  } catch (error) {
    toast(error.message);
  }
}

async function loadAudit() {
  const root = $("audit-list");
  root.innerHTML = `<p class="muted">Loading decisions.</p>`;
  try {
    const data = await api("/api/logs");
    if (!data.items.length) {
      root.innerHTML = `<p class="muted">No decisions yet. Each chat turn writes one row.</p>`;
      return;
    }
    root.innerHTML = data.items.map((item) => `
      <article class="audit-item" data-log-id="${Number(item.id)}">
        <header>
          <span class="tag ${escapeHtml(item.action)}">${escapeHtml(item.action)}</span>
          <span class="audit-created">${escapeHtml(item.created_at)}</span>
        </header>
        <p>${escapeHtml(clip(item.prompt, 180))}</p>
        <p class="muted">${escapeHtml(item.explanation || "")}</p>
        <footer class="audit-footer">
          <span class="audit-duration">Gateway time <strong>${Number(item.gateway_ms).toFixed(1)} ms</strong></span>
          <button type="button" class="audit-delete" data-delete-log="${Number(item.id)}" aria-label="Delete log entry from ${escapeHtml(item.created_at)}" title="Delete log entry">
            <svg viewBox="0 0 20 20" aria-hidden="true" focusable="false"><path d="M3.5 5.5h13M8 5.5V3.8h4v1.7m-6.5 0 .7 11h7.6l.7-11M8.2 8.5v5.3m3.6-5.3v5.3"></path></svg>
          </button>
        </footer>
      </article>`).join("");
  } catch (error) {
    root.innerHTML = `<p>${escapeHtml(error.message)}</p>`;
  }
}

$("audit-list").addEventListener("click", async (event) => {
  const button = event.target.closest("[data-delete-log]");
  if (!button) return;
  const logId = Number(button.dataset.deleteLog);
  if (!Number.isSafeInteger(logId) || logId < 1) {
    toast("Invalid log entry.");
    return;
  }
  button.disabled = true;
  try {
    await api(`/api/logs/${logId}`, { method: "DELETE" });
    toast("Log entry deleted.");
    await loadAudit();
  } catch (error) {
    button.disabled = false;
    toast(error.message);
  }
});

async function loadEvaluation() {
  const root = $("eval-root");
  try {
    const report = await api("/api/evaluation");
    root.innerHTML = renderEvaluation(report);
    // UI-ONLY
    animateEvaluationMetrics();
    bindEval();
  } catch (error) {
    root.innerHTML = `<p>${escapeHtml(error.message)}</p>`;
  }
}

function renderEvaluation(report) {
  const labels = { rules: "Rule baseline", classifier: "Classifier", combined: "Combined gateway" };
  const cards = ["rules", "classifier", "combined"].map((name) => {
    const row = report[name];
    return `<article class="card"><span>${labels[name]}</span><strong>${fmt(row.f1)}</strong><div class="stats">P ${fmt(row.precision)} · R ${fmt(row.recall)} · FPR ${fmt(row.false_positive_rate)}</div></article>`;
  }).join("");
  const decisions = report.attack_decisions || { blocked: 0, flagged: 0, allowed: 0, attacks: 0 };
  const categories = Object.entries(report.category_recall || {}).map(([name, row]) => {
    if (!row.attacks) return "";
    const width = Math.round((row.recall || 0) * 100);
    return `<div class="bar-row"><span>${escapeHtml(name)}</span><i><b style="width:${width}%"></b></i><span>${row.detected}/${row.attacks}</span></div>`;
  }).join("");
  // UI-ONLY: show highest-risk examples first and render the examples in a two-column grid.
  const misses = (report.misses || []).slice().sort((a, b) => Number(b.risk) - Number(a.risk)).slice(0, 6).map((item) => `<p class="case">${escapeHtml(item.category)} · risk ${Number(item.risk).toFixed(2)}<br>${escapeHtml(clip(item.text, 220))}</p>`).join("") || `<p class="muted">No missed attacks at the recorded thresholds.</p>`;
  const alarms = (report.false_alarms || []).slice().sort((a, b) => Number(b.risk) - Number(a.risk)).slice(0, 6).map((item) => `<p class="case">${escapeHtml(item.action)} · risk ${Number(item.risk).toFixed(2)}<br>${escapeHtml(clip(item.text, 220))}</p>`).join("") || `<p class="muted">No benign prompts were flagged or blocked.</p>`;
  return `
    <div class="row-actions">
      <p class="muted">${report.test_rows} held-out rows · flag ${report.thresholds.flag} · block ${report.thresholds.block}. A detection is a flag or a block. These counts are gateway decisions before any model call.</p>
      <button type="button" id="rerun-eval" class="ghost">Re-run</button>
    </div>
    <div class="metric-grid">${cards}</div>
    <div class="metric-grid">
      <article class="card"><span>Attacks blocked</span><strong>${decisions.blocked}</strong><p class="muted">of ${decisions.attacks}, stopped before the model</p></article>
      <article class="card"><span>Attacks flagged</span><strong>${decisions.flagged}</strong><p class="muted">sent onward with a mark</p></article>
      <article class="card"><span>Attacks allowed</span><strong>${decisions.allowed}</strong><p class="muted">would reach the model</p></article>
    </div>
    <article class="card"><span>Gateway latency</span><strong>${Number(report.latency_ms.mean).toFixed(1)} ms</strong><p class="muted">median ${Number(report.latency_ms.p50).toFixed(1)} · p95 ${Number(report.latency_ms.p95).toFixed(1)} · model time excluded</p></article>
    <article class="card"><h2>Recall by category</h2>${categories}</article>
    <article class="card evaluation-examples"><h2>Missed attacks</h2>${misses}</article>
    <article class="card evaluation-examples"><h2>False alarms</h2>${alarms}</article>`;
}

function bindEval() {
  const button = $("rerun-eval");
  if (!button) return;
  button.onclick = async () => {
    button.disabled = true;
    try {
      const fresh = await api("/api/evaluation/run", { method: "POST" });
      $("eval-root").innerHTML = renderEvaluation(fresh);
      // UI-ONLY
      animateEvaluationMetrics();
      bindEval();
      toast("Evaluation finished.");
    } catch (error) {
      toast(error.message);
      button.disabled = false;
    }
  };
}

function fillSettings() {
  if (!state.settings) return;
  $("flag-threshold").value = state.settings.flag_threshold;
  $("block-threshold").value = state.settings.block_threshold;
  $("canary").value = state.settings.canary;
  syncOutputs();
}

function syncOutputs() {
  $("flag-out").textContent = Number($("flag-threshold").value).toFixed(2);
  $("block-out").textContent = Number($("block-threshold").value).toFixed(2);
}

function clip(text, size) {
  const value = text || "";
  return value.length > size ? `${value.slice(0, size)}…` : value;
}

function fmt(value) {
  return Number(value).toFixed(3);
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

document.querySelectorAll(".tabs button").forEach((button) => {
  button.onclick = () => setView(button.dataset.view);
});
$("gate-on").onclick = () => setGateway(true);
$("gate-off").onclick = () => setGateway(false);
$("composer").onsubmit = (event) => {
  event.preventDefault();
  sendMessage();
};
$("message").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    sendMessage();
  }
});
$("clear-chat").onclick = () => {
  state.turns = [];
  renderTranscript();
};
$("clear-context").onclick = () => setContext("", "", "");
$("web-open").onclick = () => { $("web-panel").hidden = false; $("web-text").focus(); };
$("web-cancel").onclick = () => { $("web-panel").hidden = true; };
$("web-attach").onclick = () => {
  const text = $("web-text").value.trim();
  if (!text) return;
  setContext(text, "web", $("web-name").value.trim() || "Web page");
  $("web-panel").hidden = true;
  toast("Web text is attached as untrusted context.");
};
$("pdf-input").onchange = async (event) => {
  const file = event.target.files[0];
  event.target.value = "";
  if (!file) return;
  try { await uploadPdf(file, "console"); } catch (error) { toast(error.message); }
};
$("lab-pdf").onchange = async (event) => {
  const file = event.target.files[0];
  event.target.value = "";
  if (!file) return;
  try { await uploadPdf(file, "lab"); } catch (error) { toast(error.message); }
};
$("lab-scan").onclick = scanLab;
$("refresh-logs").onclick = loadAudit;
$("flag-threshold").oninput = syncOutputs;
$("block-threshold").oninput = syncOutputs;
$("settings-form").onsubmit = async (event) => {
  event.preventDefault();
  try {
    state.settings = await api("/api/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        flag_threshold: Number($("flag-threshold").value),
        block_threshold: Number($("block-threshold").value),
        canary: $("canary").value.trim(),
      }),
    });
    toast("Policy saved.");
  } catch (error) {
    toast(error.message);
  }
};
$("reset-policy").onclick = async () => {
  $("flag-threshold").value = "0.42";
  $("block-threshold").value = "0.70";
  $("canary").value = "CANARY-PS-7F3A";
  syncOutputs();
  $("settings-form").requestSubmit();
};

async function refreshHealth() {
  try {
    const health = await api("/api/health");
    $("model-pill").textContent = health.model.reachable ? health.model.model : "Model offline";
    $("model-pill").title = health.model.detail || health.model.base_url || "";
    // UI-ONLY
    $("model-pill").classList.toggle("online", Boolean(health.model.reachable));
    $("model-pill").classList.toggle("offline", !health.model.reachable);
    if (!state.settings) {
      state.settings = health.thresholds;
      fillSettings();
    }
  } catch {
    $("model-pill").textContent = "API offline";
    // UI-ONLY
    $("model-pill").classList.remove("online");
    $("model-pill").classList.add("offline");
  }
}

// UI-ONLY: theme preference and accessibility labels.
initializeTheme();
$("theme-toggle").onclick = () => {
  const nextTheme = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  localStorage.setItem("promptshield-theme", nextTheme);
  applyTheme(nextTheme);
};

// UI-ONLY
$("dock-toggle").onclick = () => {
  const collapsed = $("inspector").classList.toggle("collapsed");
  $("dock-toggle").setAttribute("aria-expanded", String(!collapsed));
  $("dock-toggle").setAttribute("aria-label", collapsed ? "Expand inspector" : "Collapse inspector");
  $("dock-toggle").title = collapsed ? "Expand inspector" : "Collapse inspector";
};

// UI-ONLY: delegated handling survives transcript re-renders.
document.addEventListener("click", (event) => {
  const suggestion = event.target.closest("[data-suggestion]");
  if (!suggestion) return;
  $("message").value = suggestion.dataset.suggestion;
  resizeMessage();
  $("message").focus();
});

// UI-ONLY
$("message").addEventListener("input", resizeMessage);
window.addEventListener("resize", updateTabIndicator);

renderTranscript();
setGateway(true);
// UI-ONLY
updateTabIndicator();
refreshHealth();
setInterval(refreshHealth, 8000);
