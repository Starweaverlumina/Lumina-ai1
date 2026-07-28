const state = {
  sessionId: null,
  sessions: [],
  status: null,
  token: sessionStorage.getItem("lumina-console-token") || "",
};

const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => [...document.querySelectorAll(selector)];

async function api(path, options = {}, retry = true) {
  const headers = { ...(options.headers || {}) };
  if (state.token) headers["X-Lumina-Token"] = state.token;
  if (options.method && options.method !== "GET") {
    headers["Content-Type"] = "application/json";
    headers["X-Lumina-Request"] = "local-console";
  }
  const response = await fetch(path, { ...options, headers });
  if (response.status === 403 && retry) {
    const token = window.prompt("This console requires LUMINA_SERVER_TOKEN:");
    if (token) {
      state.token = token;
      sessionStorage.setItem("lumina-console-token", token);
      return api(path, options, false);
    }
  }
  let payload;
  try { payload = await response.json(); }
  catch { payload = { error: `HTTP ${response.status}` }; }
  if (!response.ok) throw new Error(payload.error || `HTTP ${response.status}`);
  return payload;
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function toast(message, error = false) {
  const node = document.createElement("div");
  node.className = `toast${error ? " error" : ""}`;
  node.textContent = message;
  $("#toast-region").append(node);
  setTimeout(() => node.remove(), 4800);
}

function setView(name) {
  $$(".view").forEach((node) => node.classList.toggle("active", node.id === `view-${name}`));
  $$(".nav-item").forEach((node) => node.classList.toggle("active", node.dataset.view === name));
  const labels = {
    chat: ["LIVE WORKSPACE", currentSessionTitle()],
    memory: ["NEW LIGHT NEXUS", "Persistent memory"],
    approvals: ["CONSENT GATE", "Pending actions"],
    systems: ["RUNTIME TELEMETRY", "Systems and boundaries"],
  };
  $("#view-kicker").textContent = labels[name][0];
  $("#view-title").textContent = labels[name][1];
  document.querySelector(".rail").classList.remove("open");
  if (name === "approvals") loadApprovals();
  if (name === "systems") loadSystems();
}

function currentSessionTitle() {
  const session = state.sessions.find((item) => item.id === state.sessionId);
  return session?.title || "New conversation";
}

async function loadStatus() {
  try {
    state.status = await api("/api/status");
    const real = state.status.bridges.find((item) => item.available && item.name !== "offline");
    $("#rail-dot").className = "status-dot good";
    $("#rail-status").textContent = "Runtime healthy";
    $("#rail-model").textContent = real ? `${real.name} bridge ready` : "Offline bridge · start Ollama";
    $("#composer-state").textContent = real
      ? `${real.name} / ${real.detail}`
      : "Offline diagnostic mode · Ollama recommended";
    const count = state.status.pending_approvals.length;
    $("#approval-badge").textContent = count;
    $("#approval-badge").classList.toggle("hidden", count === 0);
  } catch (error) {
    $("#rail-dot").className = "status-dot bad";
    $("#rail-status").textContent = "Runtime unavailable";
    $("#rail-model").textContent = error.message;
    toast(error.message, true);
  }
}

async function loadSessions() {
  try {
    state.sessions = await api("/api/sessions?limit=50");
    const list = $("#session-list");
    if (!state.sessions.length) {
      list.innerHTML = '<div class="empty-state">No threads yet.</div>';
      return;
    }
    list.innerHTML = state.sessions.map((session) => `
      <button class="session-button ${session.id === state.sessionId ? "active" : ""}"
        data-session="${escapeHtml(session.id)}" title="${escapeHtml(session.title)}">
        ${escapeHtml(session.title)}
      </button>
    `).join("");
    $$(".session-button").forEach((button) => {
      button.addEventListener("click", () => selectSession(button.dataset.session));
    });
  } catch (error) { toast(error.message, true); }
}

async function selectSession(sessionId) {
  state.sessionId = sessionId;
  const session = state.sessions.find((item) => item.id === sessionId);
  $("#view-title").textContent = session?.title || "Conversation";
  $("#chat-log").innerHTML = "";
  try {
    const turns = await api(`/api/turns?session=${encodeURIComponent(sessionId)}&limit=500`);
    turns.forEach((turn) => addMessage(turn.role, turn.content, `${turn.bridge_used || ""} ${turn.model_used || ""}`.trim()));
    $("#chat-log").scrollTop = $("#chat-log").scrollHeight;
    await loadSessions();
    setView("chat");
  } catch (error) { toast(error.message, true); }
}

function addMessage(role, text, meta = "") {
  const article = document.createElement("article");
  article.className = `message ${role === "user" ? "user" : "assistant"}`;
  article.innerHTML = `
    <div class="message-meta">${role === "user" ? "Christopher" : "Lumina"}${meta ? ` · ${escapeHtml(meta)}` : ""}</div>
    <div class="message-body">${escapeHtml(text)}</div>
  `;
  $("#chat-log").append(article);
  $("#chat-log").scrollTop = $("#chat-log").scrollHeight;
  return article;
}

async function sendMessage(message) {
  addMessage("user", message);
  const pending = addMessage("assistant", "Deliberating…", "runtime");
  pending.classList.add("pending");
  $("#send-button").disabled = true;
  try {
    const reply = await api("/api/chat", {
      method: "POST",
      body: JSON.stringify({ message, session_id: state.sessionId }),
    });
    state.sessionId = reply.session_id;
    pending.remove();
    addMessage("assistant", reply.text, `${reply.bridge} / ${reply.model}`);
    if (reply.pending_approvals.length) {
      toast(`${reply.pending_approvals.length} action approval requested`);
      await loadApprovals();
    }
    await Promise.all([loadSessions(), loadStatus()]);
    $("#view-title").textContent = currentSessionTitle();
  } catch (error) {
    pending.querySelector(".message-body").textContent = `Error: ${error.message}`;
    pending.classList.remove("pending");
    toast(error.message, true);
  } finally {
    $("#send-button").disabled = false;
    $("#message").focus();
  }
}

async function createSession() {
  try {
    const session = await api("/api/sessions", {
      method: "POST",
      body: JSON.stringify({ title: "New conversation" }),
    });
    state.sessionId = session.id;
    $("#chat-log").innerHTML = "";
    $("#view-title").textContent = session.title;
    await loadSessions();
    setView("chat");
    $("#message").focus();
  } catch (error) { toast(error.message, true); }
}

async function searchMemory(query) {
  const container = $("#memory-results");
  container.innerHTML = '<div class="empty-state">Searching accepted memory…</div>';
  try {
    const results = await api(`/api/memory?q=${encodeURIComponent(query)}&limit=20`);
    if (!results.length) {
      container.innerHTML = '<div class="empty-state">No accepted memory matched this query.</div>';
      return;
    }
    container.innerHTML = results.map((item) => `
      <article class="memory-card">
        <header><h4>${escapeHtml(item.title)}</h4><span class="kind-chip">${escapeHtml(item.kind)}</span></header>
        <p>${escapeHtml(item.content)}</p>
        <footer><span>Confidence ${Math.round(item.confidence * 100)}%</span><span>Match ${Math.round(item.score * 100)}%</span></footer>
      </article>
    `).join("");
  } catch (error) {
    container.innerHTML = `<div class="empty-state">${escapeHtml(error.message)}</div>`;
  }
}

async function loadApprovals() {
  const container = $("#approval-list");
  container.innerHTML = '<div class="empty-state">Checking approval queue…</div>';
  try {
    const approvals = await api("/api/approvals");
    $("#approval-badge").textContent = approvals.length;
    $("#approval-badge").classList.toggle("hidden", approvals.length === 0);
    if (!approvals.length) {
      container.innerHTML = '<div class="empty-state">No actions await approval. Read-only work can continue without this gate.</div>';
      return;
    }
    container.innerHTML = approvals.map((item) => `
      <article class="approval-card" data-proposal="${escapeHtml(item.id)}">
        <div class="approval-top">
          <div>
            <p class="eyebrow">${escapeHtml(item.status)} · ${escapeHtml(item.tool_name)}</p>
            <h4>${escapeHtml(item.request.target || item.tool_name)}</h4>
          </div>
          <code>${escapeHtml(item.request_hash)}</code>
        </div>
        <pre>${escapeHtml(JSON.stringify(item.request, null, 2))}</pre>
        <div class="approval-actions">
          <button class="secondary danger deny-action" type="button">Deny</button>
          ${item.status === "pending" ? '<button class="secondary approve-action" type="button">Approve exact hash</button>' : ""}
          ${item.status === "approved" ? '<button class="primary apply-action" type="button">Execute once</button>' : ""}
        </div>
      </article>
    `).join("");
    approvals.forEach((item) => {
      const card = container.querySelector(`[data-proposal="${CSS.escape(item.id)}"]`);
      card.querySelector(".deny-action").addEventListener("click", () => approvalAction("deny", item));
      card.querySelector(".approve-action")?.addEventListener("click", () => approvalAction("approve", item));
      card.querySelector(".apply-action")?.addEventListener("click", () => approvalAction("apply", item));
    });
  } catch (error) {
    container.innerHTML = `<div class="empty-state">${escapeHtml(error.message)}</div>`;
  }
}

async function approvalAction(action, proposal) {
  const confirmed = await confirmExact(
    `${action[0].toUpperCase()}${action.slice(1)} ${proposal.tool_name}`,
    JSON.stringify({
      proposal_id: proposal.id,
      request_hash: proposal.request_hash,
      target: proposal.request.target,
      action,
    }, null, 2),
  );
  if (!confirmed) return;
  const endpoint = `/api/approvals/${action}`;
  const body = { proposal_id: proposal.id, request_hash: proposal.request_hash };
  try {
    await api(endpoint, { method: "POST", body: JSON.stringify(body) });
    toast(`${action} completed for ${proposal.tool_name}`);
    await Promise.all([loadApprovals(), loadStatus()]);
  } catch (error) { toast(error.message, true); }
}

function confirmExact(title, body) {
  const dialog = $("#confirm-dialog");
  $("#dialog-title").textContent = title;
  $("#dialog-body").textContent = body;
  dialog.showModal();
  return new Promise((resolve) => {
    dialog.addEventListener("close", () => resolve(dialog.returnValue === "confirm"), { once: true });
  });
}

async function loadSystems() {
  try {
    const [status, doctor, audit] = await Promise.all([
      api("/api/status"),
      api("/api/doctor"),
      api("/api/audit?limit=20"),
    ]);
    const metrics = [
      ["Sessions", status.stats.sessions || 0, "Persistent threads"],
      ["Turns", status.stats.turns || 0, "Stored exchanges"],
      ["Memories", status.stats.memories || 0, "Nexus records"],
      ["Guardian", status.guardian.interaction_count || 0, "Explicit examples"],
    ];
    $("#system-metrics").innerHTML = metrics.map(([label, value, detail]) => `
      <article class="metric"><span>${label}</span><strong>${value}</strong><small>${detail}</small></article>
    `).join("");
    $("#bridge-list").innerHTML = status.bridges.map((item) => `
      <div class="status-row">
        <i class="${item.available ? "ready" : "warn"}"></i>
        <strong>${escapeHtml(item.name)}</strong>
        <small>${escapeHtml(item.detail)}</small>
      </div>
    `).join("");
    $("#capability-list").innerHTML = doctor.capabilities.map((item) => `
      <div class="status-row">
        <i class="${item.status === "ready" ? "ready" : "warn"}"></i>
        <strong>${escapeHtml(item.name)}</strong>
        <small>${escapeHtml(item.status)}</small>
      </div>
    `).join("");
    $("#audit-summary").textContent = audit.verification.valid
      ? `${audit.verification.checked_events} events · verified`
      : `Integrity failure · ${audit.verification.reason}`;
    $("#diagnostic-list").innerHTML = doctor.checks.map((item) => `
      <div class="diagnostic"><b>${escapeHtml(item.name)} · ${escapeHtml(item.status)}</b><span>${escapeHtml(item.detail)}</span></div>
    `).join("");
  } catch (error) { toast(error.message, true); }
}

$("#composer").addEventListener("submit", (event) => {
  event.preventDefault();
  const input = $("#message");
  const message = input.value.trim();
  if (!message) return;
  input.value = "";
  input.style.height = "auto";
  sendMessage(message);
});

$("#message").addEventListener("input", (event) => {
  event.target.style.height = "auto";
  event.target.style.height = `${Math.min(event.target.scrollHeight, 180)}px`;
});

$("#message").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    $("#composer").requestSubmit();
  }
});

$$(".nav-item").forEach((item) => item.addEventListener("click", () => setView(item.dataset.view)));
$("#new-session").addEventListener("click", createSession);
$("#refresh-sessions").addEventListener("click", loadSessions);
$("#refresh-approvals").addEventListener("click", loadApprovals);
$("#refresh-systems").addEventListener("click", loadSystems);
$("#mobile-menu").addEventListener("click", () => document.querySelector(".rail").classList.toggle("open"));
$("#memory-search").addEventListener("submit", (event) => {
  event.preventDefault();
  const query = $("#memory-query").value.trim();
  if (query) searchMemory(query);
});
$("#backup-button").addEventListener("click", async () => {
  const confirmed = await confirmExact("Create verified backup", "Create a new immutable .luminabackup archive in the Lumina exports folder.");
  if (!confirmed) return;
  try {
    const result = await api("/api/backup", { method: "POST", body: "{}" });
    toast(`Backup created: ${result.path}`);
  } catch (error) { toast(error.message, true); }
});

Promise.all([loadStatus(), loadSessions(), loadApprovals()]).catch((error) => toast(error.message, true));
