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
    continuity: ["CONTINUITY STUDIO", "Goals and governed learning"],
    systems: ["RUNTIME TELEMETRY", "Systems and boundaries"],
  };
  $("#view-kicker").textContent = labels[name][0];
  $("#view-title").textContent = labels[name][1];
  document.querySelector(".rail").classList.remove("open");
  if (name === "approvals") loadApprovals();
  if (name === "continuity") loadContinuity();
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
    const continuityCount = (state.status.planning?.open_goal_count || 0)
      + (state.status.memory_review_count || 0)
      + (state.status.continuity_signals?.open_curiosity_count || 0)
      + (state.status.continuity_signals?.unresolved_care_count || 0);
    $("#continuity-badge").textContent = continuityCount;
    $("#continuity-badge").classList.toggle("hidden", continuityCount === 0);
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

async function summarizeSession(deriveMemory = false) {
  if (!state.sessionId) {
    toast("Select or start a thread first", true);
    return;
  }
  const action = deriveMemory ? "derive reviewed memory from" : "summarize";
  const confirmed = await confirmExact(
    `${deriveMemory ? "Derive memory" : "Summarize thread"}`,
    JSON.stringify({
      session_id: state.sessionId,
      action,
      model_generation: false,
      automatic_memory_acceptance: false,
    }, null, 2),
  );
  if (!confirmed) return;
  try {
    const endpoint = deriveMemory
      ? "/api/session/derive-memory"
      : "/api/session/summary";
    const result = await api(endpoint, {
      method: "POST",
      body: JSON.stringify({ session_id: state.sessionId }),
    });
    if (deriveMemory) {
      toast(result.created
        ? "Session memory added to the review queue"
        : "Matching session memory already exists");
      await loadContinuity();
    } else {
      toast(`Summary generated from ${result.source_turn_count} source turn(s)`);
    }
    await Promise.all([loadSessions(), loadStatus()]);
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

async function loadContinuity() {
  const goalList = $("#goal-list");
  const memoryList = $("#memory-review-list");
  const sourceList = $("#memory-source-list");
  const checkpointList = $("#checkpoint-list");
  const curiosityList = $("#curiosity-list");
  const careList = $("#care-list");
  const emotionList = $("#emotion-list");
  const consentList = $("#consent-list");
  goalList.innerHTML = '<div class="empty-state">Loading durable goals…</div>';
  memoryList.innerHTML = '<div class="empty-state">Loading review queue…</div>';
  sourceList.innerHTML = '<div class="empty-state">Loading source vault…</div>';
  checkpointList.innerHTML = '<div class="empty-state">Loading neural lineage…</div>';
  curiosityList.innerHTML = '<div class="empty-state">Loading unresolved questions…</div>';
  careList.innerHTML = '<div class="empty-state">Loading care records…</div>';
  emotionList.innerHTML = '<div class="empty-state">Loading tone signals…</div>';
  consentList.innerHTML = '<div class="empty-state">Loading consent history…</div>';
  try {
    const [goals, memories, sources, checkpoints, curiosities, emotions, consents, careRecords] = await Promise.all([
      api("/api/goals?limit=100"),
      api("/api/memory-review?limit=100"),
      api("/api/memory-sources?limit=100"),
      api("/api/guardian/checkpoints?namespace=project-lumina&limit=100"),
      api("/api/curiosity?limit=100"),
      api("/api/emotion-signals?limit=100"),
      api("/api/consent?limit=100"),
      api("/api/care-records?limit=100"),
    ]);
    $("#goal-summary").textContent = `${goals.length} recorded`;
    $("#memory-review-summary").textContent = `${memories.length} awaiting review`;
    $("#memory-source-summary").textContent = `${sources.length} content-hashed`;
    goalList.innerHTML = goals.length ? goals.map((goal) => `
      <article class="continuity-card" data-goal="${escapeHtml(goal.id)}">
        <div class="approval-top">
          <div>
            <p class="eyebrow">${escapeHtml(goal.status)} · priority ${goal.priority}</p>
            <h4>${escapeHtml(goal.title)}</h4>
          </div>
          <code>${escapeHtml(goal.id)}</code>
        </div>
        ${goal.description ? `<p>${escapeHtml(goal.description)}</p>` : ""}
        <div class="task-list">
          ${goal.tasks.map((task) => {
            const nextAction = taskNextAction(task, goal);
            return `
            <div class="task-row" data-task="${escapeHtml(task.id)}">
              <div>
                <strong>${task.position + 1}. ${escapeHtml(task.title)}</strong>
                <small>${escapeHtml(task.status)} · ${escapeHtml(task.risk_class)}${task.requires_approval ? " · approval required for execution" : ""}</small>
              </div>
              ${nextAction ? `<button class="secondary compact task-action" type="button" data-next="${nextAction}">${escapeHtml(nextAction)}</button>` : ""}
            </div>
          `}).join("")}
        </div>
        <div class="approval-actions">
          ${goal.status === "proposed" ? '<button class="primary goal-action" data-status="active" type="button">Activate</button>' : ""}
          ${goal.status === "active" ? '<button class="secondary goal-action" data-status="paused" type="button">Pause</button>' : ""}
          ${goal.status === "paused" ? '<button class="primary goal-action" data-status="active" type="button">Resume</button>' : ""}
          ${["proposed", "active", "paused"].includes(goal.status) ? '<button class="secondary danger goal-action" data-status="cancelled" type="button">Cancel</button>' : ""}
        </div>
      </article>
    `).join("") : '<div class="empty-state">No durable goals yet. Create one above.</div>';

    memoryList.innerHTML = memories.length ? memories.map((memory) => `
      <article class="continuity-card" data-memory="${escapeHtml(memory.id)}">
        <p class="eyebrow">${escapeHtml(memory.kind)} · confidence ${Math.round(memory.confidence * 100)}%</p>
        <h4>${escapeHtml(memory.title)}</h4>
        <p>${escapeHtml(memory.content)}</p>
        ${memory.source_document_id ? `<code>source ${escapeHtml(memory.source_document_id)} · lines ${escapeHtml(memory.source_locator.start_line)}–${escapeHtml(memory.source_locator.end_line)}</code>` : ""}
        <div class="approval-actions">
          <button class="secondary danger memory-review-action" data-decision="rejected" type="button">Reject</button>
          <button class="primary memory-review-action" data-decision="accepted" type="button">Accept</button>
        </div>
      </article>
    `).join("") : '<div class="empty-state">No memory candidates await review.</div>';

    sourceList.innerHTML = sources.length ? sources.map((source) => `
      <article class="continuity-card" data-source="${escapeHtml(source.id)}">
        <p class="eyebrow">${escapeHtml(source.state)} · ${source.byte_count} bytes</p>
        <h4>${escapeHtml(source.title)}</h4>
        <p>${escapeHtml(source.relative_path)}</p>
        <code>sha256 ${escapeHtml(source.sha256)}</code>
        <div class="approval-actions">
          <button class="secondary source-verify-action" type="button">Verify integrity</button>
        </div>
      </article>
    `).join("") : '<div class="empty-state">No Markdown sources have been imported.</div>';

    checkpointList.innerHTML = checkpoints.length ? checkpoints.map((item) => `
      <div class="status-row">
        <i class="${item.active && item.valid ? "ready" : item.valid ? "" : "warn"}"></i>
        <strong>${escapeHtml(item.id)}${item.active ? " · active" : ""}</strong>
        <small>${item.valid ? "hash verified" : "invalid"} · ${escapeHtml(item.created_at)}</small>
      </div>
    `).join("") : '<div class="empty-state">No Guardian checkpoint exists until an interaction is explicitly learned.</div>';

    const openCuriosity = curiosities.filter((item) => ["open", "researching"].includes(item.status));
    $("#curiosity-summary").textContent = `${openCuriosity.length} unresolved`;
    curiosityList.innerHTML = openCuriosity.length ? openCuriosity.map((item) => `
      <article class="continuity-card" data-curiosity="${escapeHtml(item.id)}">
        <p class="eyebrow">${escapeHtml(item.status)} · no action authority</p>
        <h4>${escapeHtml(item.question)}</h4>
        ${item.rationale ? `<p>${escapeHtml(item.rationale)}</p>` : ""}
        <div class="approval-actions">
          ${item.status === "open" ? '<button class="secondary curiosity-action" data-status="researching" type="button">Researching</button>' : ""}
          <button class="secondary curiosity-action" data-status="archived" type="button">Archive</button>
          <button class="primary curiosity-action" data-status="answered" type="button">Answer</button>
        </div>
      </article>
    `).join("") : '<div class="empty-state">No explicit unresolved questions are open.</div>';

    const pendingCare = careRecords.filter((item) => item.review_status === "candidate");
    const unresolvedCare = careRecords.filter((item) => item.review_status === "accepted" && !item.resolved);
    $("#care-summary").textContent = `${pendingCare.length} review · ${unresolvedCare.length} unresolved`;
    careList.innerHTML = careRecords.length ? careRecords.map((item) => `
      <article class="continuity-card" data-care="${escapeHtml(item.id)}">
        <p class="eyebrow">${escapeHtml(item.record_type)} · ${escapeHtml(item.severity)} · ${escapeHtml(item.review_status)}${item.resolved ? " · resolved" : ""}</p>
        <h4>${escapeHtml(item.title)}</h4>
        ${item.details ? `<p>${escapeHtml(item.details)}</p>` : ""}
        <div class="approval-actions">
          ${item.review_status === "candidate" ? '<button class="secondary danger care-review-action" data-decision="rejected" type="button">Reject</button><button class="primary care-review-action" data-decision="accepted" type="button">Accept</button>' : ""}
          ${item.review_status === "accepted" ? `<button class="secondary care-resolve-action" data-resolved="${item.resolved ? "false" : "true"}" type="button">${item.resolved ? "Reopen" : "Resolve"}</button>` : ""}
        </div>
      </article>
    `).join("") : '<div class="empty-state">No operator-authored care or safety records.</div>';

    emotionList.innerHTML = emotions.length ? emotions.slice(0, 12).map((item) => `
      <div class="status-row">
        <i class=""></i>
        <strong>${escapeHtml(item.label)} · ${Math.round(item.intensity * 100)}%</strong>
        <small>${escapeHtml(item.detected_at)}</small>
      </div>
    `).join("") : '<div class="empty-state">No strong lexical tone signal has been recorded.</div>';

    consentList.innerHTML = consents.length ? consents.slice(0, 12).map((item) => `
      <div class="status-row">
        <i class="${item.decision === "allow" ? "ready" : "warn"}"></i>
        <strong>${escapeHtml(item.decision)} · ${escapeHtml(item.category)}</strong>
        <small>${escapeHtml(item.created_at)}</small>
      </div>
    `).join("") : '<div class="empty-state">No exact approval decision has been recorded.</div>';

    $$(".goal-action").forEach((button) => {
      button.addEventListener("click", () => {
        const goalId = button.closest("[data-goal]").dataset.goal;
        changeGoalStatus(goalId, button.dataset.status);
      });
    });
    $$(".task-action").forEach((button) => {
      button.addEventListener("click", () => {
        const goalId = button.closest("[data-goal]").dataset.goal;
        const taskId = button.closest("[data-task]").dataset.task;
        changeTaskStatus(goalId, taskId, button.dataset.next);
      });
    });
    $$(".memory-review-action").forEach((button) => {
      button.addEventListener("click", () => {
        const memoryId = button.closest("[data-memory]").dataset.memory;
        reviewMemory(memoryId, button.dataset.decision);
      });
    });
    $$(".source-verify-action").forEach((button) => {
      button.addEventListener("click", () => {
        const sourceId = button.closest("[data-source]").dataset.source;
        verifyMemorySource(sourceId);
      });
    });
    $$(".curiosity-action").forEach((button) => {
      button.addEventListener("click", () => {
        const curiosityId = button.closest("[data-curiosity]").dataset.curiosity;
        changeCuriosityStatus(curiosityId, button.dataset.status);
      });
    });
    $$(".care-review-action").forEach((button) => {
      button.addEventListener("click", () => {
        const careId = button.closest("[data-care]").dataset.care;
        reviewCareRecord(careId, button.dataset.decision);
      });
    });
    $$(".care-resolve-action").forEach((button) => {
      button.addEventListener("click", () => {
        const careId = button.closest("[data-care]").dataset.care;
        resolveCareRecord(careId, button.dataset.resolved === "true");
      });
    });
    const continuityCount = goals.filter((goal) => ["proposed", "active", "paused"].includes(goal.status)).length
      + memories.length
      + openCuriosity.length
      + pendingCare.length
      + unresolvedCare.length;
    $("#continuity-badge").textContent = continuityCount;
    $("#continuity-badge").classList.toggle("hidden", continuityCount === 0);
  } catch (error) {
    goalList.innerHTML = `<div class="empty-state">${escapeHtml(error.message)}</div>`;
    memoryList.innerHTML = '<div class="empty-state">Unavailable.</div>';
    sourceList.innerHTML = '<div class="empty-state">Unavailable.</div>';
    checkpointList.innerHTML = '<div class="empty-state">Unavailable.</div>';
    curiosityList.innerHTML = '<div class="empty-state">Unavailable.</div>';
    careList.innerHTML = '<div class="empty-state">Unavailable.</div>';
    emotionList.innerHTML = '<div class="empty-state">Unavailable.</div>';
    consentList.innerHTML = '<div class="empty-state">Unavailable.</div>';
  }
}

function taskNextAction(task, goal) {
  const completed = new Set(
    goal.tasks.filter((item) => item.status === "completed").map((item) => item.id),
  );
  const dependenciesComplete = task.depends_on.every((id) => completed.has(id));
  if (task.status === "pending") return dependenciesComplete ? "ready" : "";
  if (task.status === "ready") return goal.status === "active" ? "in_progress" : "";
  if (task.status === "blocked" || task.status === "failed") return "pending";
  if (task.status === "in_progress") return "completed";
  return "";
}

async function changeGoalStatus(goalId, status) {
  const confirmed = await confirmExact(
    `Set goal ${status}`,
    JSON.stringify({ goal_id: goalId, status, execution: "none" }, null, 2),
  );
  if (!confirmed) return;
  try {
    await api("/api/goals/status", {
      method: "POST",
      body: JSON.stringify({ goal_id: goalId, status }),
    });
    toast(`Goal is now ${status}`);
    await Promise.all([loadContinuity(), loadStatus()]);
  } catch (error) { toast(error.message, true); }
}

async function changeTaskStatus(goalId, taskId, status) {
  const confirmed = await confirmExact(
    `Set task ${status}`,
    JSON.stringify({
      goal_id: goalId,
      task_id: taskId,
      status,
      planner_executes_task: false,
    }, null, 2),
  );
  if (!confirmed) return;
  try {
    await api("/api/goals/task-status", {
      method: "POST",
      body: JSON.stringify({ goal_id: goalId, task_id: taskId, status }),
    });
    toast(`Task is now ${status}`);
    await Promise.all([loadContinuity(), loadStatus()]);
  } catch (error) { toast(error.message, true); }
}

async function reviewMemory(memoryId, decision) {
  const confirmed = await confirmExact(
    `${decision === "accepted" ? "Accept" : "Reject"} memory`,
    JSON.stringify({ memory_id: memoryId, decision }, null, 2),
  );
  if (!confirmed) return;
  try {
    await api("/api/memory/review", {
      method: "POST",
      body: JSON.stringify({ memory_id: memoryId, decision }),
    });
    toast(`Memory ${decision}`);
    await Promise.all([loadContinuity(), loadStatus()]);
  } catch (error) { toast(error.message, true); }
}

async function verifyMemorySource(sourceId) {
  try {
    const result = await api("/api/memory/verify", {
      method: "POST",
      body: JSON.stringify({ source_id: sourceId }),
    });
    const integrity = result.integrity;
    toast(
      integrity.valid
        ? `Source verified: ${integrity.indexed_fragments} fragment(s)`
        : `Source failed verification: ${integrity.status}`,
      !integrity.valid,
    );
    await loadContinuity();
  } catch (error) { toast(error.message, true); }
}

async function changeCuriosityStatus(curiosityId, status) {
  const answerSummary = status === "answered"
    ? (window.prompt("Source-backed answer summary (optional):") || "")
    : "";
  const confirmed = await confirmExact(
    `Set curiosity ${status}`,
    JSON.stringify({
      curiosity_id: curiosityId,
      status,
      answer_summary: answerSummary,
      action_authority: false,
    }, null, 2),
  );
  if (!confirmed) return;
  try {
    await api("/api/curiosity/status", {
      method: "POST",
      body: JSON.stringify({
        curiosity_id: curiosityId,
        status,
        answer_summary: answerSummary,
      }),
    });
    toast(`Curiosity item is now ${status}`);
    await Promise.all([loadContinuity(), loadStatus()]);
  } catch (error) { toast(error.message, true); }
}

async function reviewCareRecord(careRecordId, decision) {
  const confirmed = await confirmExact(
    `${decision === "accepted" ? "Accept" : "Reject"} care record`,
    JSON.stringify({
      care_record_id: careRecordId,
      decision,
      automatic_diagnosis: false,
      action_authority: false,
    }, null, 2),
  );
  if (!confirmed) return;
  try {
    await api("/api/care/review", {
      method: "POST",
      body: JSON.stringify({ care_record_id: careRecordId, decision }),
    });
    toast(`Care record ${decision}`);
    await Promise.all([loadContinuity(), loadStatus()]);
  } catch (error) { toast(error.message, true); }
}

async function resolveCareRecord(careRecordId, resolved) {
  const confirmed = await confirmExact(
    `${resolved ? "Resolve" : "Reopen"} care record`,
    JSON.stringify({ care_record_id: careRecordId, resolved }, null, 2),
  );
  if (!confirmed) return;
  try {
    await api("/api/care/resolve", {
      method: "POST",
      body: JSON.stringify({ care_record_id: careRecordId, resolved }),
    });
    toast(`Care record ${resolved ? "resolved" : "reopened"}`);
    await Promise.all([loadContinuity(), loadStatus()]);
  } catch (error) { toast(error.message, true); }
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
      ["Sources", status.stats.memory_sources || 0, "Verified Markdown documents"],
      ["Goals", status.stats.goals || 0, "Manual continuity plans"],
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
$("#summarize-session").addEventListener("click", () => summarizeSession(false));
$("#derive-session-memory").addEventListener("click", () => summarizeSession(true));
$("#refresh-sessions").addEventListener("click", loadSessions);
$("#refresh-approvals").addEventListener("click", loadApprovals);
$("#refresh-continuity").addEventListener("click", loadContinuity);
$("#refresh-systems").addEventListener("click", loadSystems);
$("#mobile-menu").addEventListener("click", () => document.querySelector(".rail").classList.toggle("open"));
$("#memory-search").addEventListener("submit", (event) => {
  event.preventDefault();
  const query = $("#memory-query").value.trim();
  if (query) searchMemory(query);
});
$("#goal-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const title = $("#goal-title").value.trim();
  if (!title) return;
  const tasks = $("#goal-tasks").value
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean)
    .map((line) => ({ title: line }));
  try {
    await api("/api/goals", {
      method: "POST",
      body: JSON.stringify({
        title,
        description: $("#goal-description").value.trim(),
        success_criteria: $("#goal-success").value.trim(),
        tasks,
      }),
    });
    event.target.reset();
    toast("Durable goal proposed; no task was executed");
    await Promise.all([loadContinuity(), loadStatus()]);
  } catch (error) { toast(error.message, true); }
});
$("#memory-source-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const title = $("#memory-source-title").value.trim();
  const content = $("#memory-source-content").value.trim();
  if (!title || !content) return;
  const tags = $("#memory-source-tags").value
    .split(",")
    .map((tag) => tag.trim())
    .filter(Boolean);
  const confirmed = await confirmExact(
    "Import Markdown source",
    JSON.stringify({
      title,
      utf8_characters: content.length,
      tags,
      memory_state: "candidate",
      automatic_acceptance: false,
    }, null, 2),
  );
  if (!confirmed) return;
  try {
    const result = await api("/api/memory/import", {
      method: "POST",
      body: JSON.stringify({
        title,
        content,
        tags,
        origin: "web-console-inline",
      }),
    });
    event.target.reset();
    toast(
      `${result.fragment_count} source fragment(s) added to the review queue`,
    );
    await Promise.all([loadContinuity(), loadStatus()]);
  } catch (error) { toast(error.message, true); }
});
$("#care-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const payload = {
    record_type: $("#care-type").value,
    severity: $("#care-severity").value,
    title: $("#care-title").value.trim(),
    details: $("#care-details").value.trim(),
    impact_score: 0,
    session_id: state.sessionId,
  };
  if (!payload.title) return;
  const confirmed = await confirmExact(
    "Propose care record",
    JSON.stringify({
      ...payload,
      review_status: "candidate",
      automatic_diagnosis: false,
    }, null, 2),
  );
  if (!confirmed) return;
  try {
    await api("/api/care-records", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    event.target.reset();
    toast("Care record added to the review queue");
    await Promise.all([loadContinuity(), loadStatus()]);
  } catch (error) { toast(error.message, true); }
});
$("#backup-button").addEventListener("click", async () => {
  const confirmed = await confirmExact("Create verified backup", "Create a new immutable .luminabackup archive in the Lumina exports folder.");
  if (!confirmed) return;
  try {
    const result = await api("/api/backup", { method: "POST", body: "{}" });
    toast(`Backup created: ${result.path}`);
  } catch (error) { toast(error.message, true); }
});

Promise.all([loadStatus(), loadSessions(), loadApprovals(), loadContinuity()]).catch((error) => toast(error.message, true));
