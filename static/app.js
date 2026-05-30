// ── Wizraven App ──────────────────────────────────────────────────────────────

const SCENARIOS = {
  "basic-routing": {
    level: "Level 1",
    title: "Static Routing",
    objective: "Add a static route on R1 so PC1 can reach PC2's network (10.0.3.0/24) via 10.0.2.2",
    topology: "PC1(10.0.1.2) ─── [Gi0/0:10.0.1.1/24] R1 [Gi0/1:10.0.2.1/24] ─── R2 ─── PC2(10.0.3.2)",
  },
  "ospf-lab": {
    level: "Level 2",
    title: "OSPF Area 0",
    objective: "Configure OSPF process 1 area 0 on R1. R2 and R3 are pre-configured peers.",
    topology: "R1[Lo0:1.1.1.1]─[Gi0/0:10.1.12.1/30]─R2─[10.1.23.0/30]─R3[Lo0:3.3.3.3]",
  },
  "acl-lab": {
    level: "Level 3",
    title: "Access Control Lists",
    objective: "1) Sales→Server TCP80 only  2) IT→Server all  3) Sales→IT deny",
    topology: "Sales(10.10.1.0/24)─[Gi0/0]─R1─[Gi0/1]─IT(10.10.2.0/24) / R1─[Gi0/2]─Server(10.10.3.0/24)",
  },
};

let gameSessionId = null;
let chatSessionId = null;
let currentScenario = "basic-routing";
let commandCount = 0;
let xp = 0;

// ── Init ──────────────────────────────────────────────────────────────────────

document.addEventListener("DOMContentLoaded", () => {
  loadScenario("basic-routing");

  document.getElementById("chat-input").addEventListener("keydown", e => {
    if (e.key === "Enter") sendChat();
  });
  document.getElementById("terminal-input").addEventListener("keydown", e => {
    if (e.key === "Enter") sendCommand();
  });
});

// ── Scenario Loading ──────────────────────────────────────────────────────────

async function loadScenario(scenarioId) {
  currentScenario = scenarioId;
  const sc = SCENARIOS[scenarioId];

  document.getElementById("scenario-level").textContent = sc.level;
  document.getElementById("scenario-title").textContent = sc.title;
  document.getElementById("scenario-objective").textContent = sc.objective;
  document.getElementById("scenario-topology").textContent = sc.topology;

  // Update active level
  document.querySelectorAll(".level-item").forEach(el => el.classList.remove("active"));
  const activeEl = document.querySelector(`[data-scenario="${scenarioId}"]`);
  if (activeEl) activeEl.classList.add("active");

  // Reset terminal
  clearTerminal();
  appendTerminal("Connecting to router...", "dim");
  commandCount = 0;
  setProgress(0);

  try {
    const res = await fetch("/api/game/start", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ scenario: scenarioId }),
    });
    const data = await res.json();
    if (data.error) {
      clearTerminal();
      appendTerminal("Error: " + data.error, "error");
      appendTerminal("Check terminal — is the Cerebras API key set in .env?", "dim");
      return;
    }
    gameSessionId = data.session_id;
    clearTerminal();
    appendTerminal(data.reply, "success");
    setProgress(5);
  } catch (err) {
    clearTerminal();
    appendTerminal("Error connecting to router: " + err.message, "error");
  }

  document.getElementById("terminal-input").focus();
}

// ── Terminal ──────────────────────────────────────────────────────────────────

function clearTerminal() {
  document.getElementById("terminal-body").innerHTML = "";
}

function appendTerminal(text, cls = "") {
  const body = document.getElementById("terminal-body");
  const div = document.createElement("div");
  div.className = "terminal-line " + cls;
  div.textContent = text;
  body.appendChild(div);
  body.scrollTop = body.scrollHeight;
}

function appendTerminalHTML(html) {
  const body = document.getElementById("terminal-body");
  const div = document.createElement("div");
  div.className = "terminal-line";
  div.innerHTML = html;
  body.appendChild(div);
  body.scrollTop = body.scrollHeight;
}

async function sendCommand() {
  const input = document.getElementById("terminal-input");
  const cmd = input.value.trim();
  if (!cmd) return;

  input.value = "";
  appendTerminal(">> " + cmd, "cmd");

  if (!gameSessionId) {
    appendTerminal("No active session. Click a level to start.", "error");
    return;
  }

  // Disable input while waiting
  input.disabled = true;

  try {
    const res = await fetch("/api/game/command", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: gameSessionId, command: cmd }),
    });
    const data = await res.json();

    if (data.error) {
      appendTerminal(data.error, "error");
    } else {
      appendTerminal(data.reply);
      commandCount++;
      // Progress heuristic
      const pct = Math.min(90, commandCount * 12);
      setProgress(pct);

      if (data.completed) {
        setProgress(100);
        setTimeout(() => showSuccess(), 800);
      }
    }
  } catch (err) {
    appendTerminal("[Network error: " + err.message + "]", "error");
  }

  input.disabled = false;
  input.focus();
}

function setProgress(pct) {
  document.getElementById("progress-fill").style.width = pct + "%";
  document.getElementById("progress-pct").textContent = pct + "%";
}

// ── Hint & Check ─────────────────────────────────────────────────────────────

async function sendHint() {
  if (!gameSessionId) return;
  appendTerminal(">> [requesting hint...]", "dim");
  const res = await fetch("/api/game/command", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ session_id: gameSessionId, command: "give me a hint for this scenario without giving the full answer" }),
  });
  const data = await res.json();
  appendTerminal(data.reply, "info");
}

async function checkWork() {
  if (!gameSessionId) return;
  appendTerminal(">> evaluate my config", "cmd");
  const res = await fetch("/api/game/command", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ session_id: gameSessionId, command: "evaluate my config" }),
  });
  const data = await res.json();
  appendTerminal(data.reply);
  if (data.completed) {
    setProgress(100);
    setTimeout(() => showSuccess(), 800);
  }
}

function resetGame() {
  gameSessionId = null;
  loadScenario(currentScenario);
}

// ── Success Modal + Box Save ──────────────────────────────────────────────────

async function showSuccess() {
  const sc = SCENARIOS[currentScenario];
  document.getElementById("modal-body").textContent =
    `You've successfully completed ${sc.title}! Great work configuring the router.`;
  document.getElementById("success-modal").style.display = "flex";
  addXP(100);

  // Auto-save config to Box
  try {
    const res = await fetch("/api/box/save", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        session_id: gameSessionId,
        scenario: currentScenario,
        username: "Vanitha",
      }),
    });
    const data = await res.json();
    const boxEl = document.getElementById("modal-box-status");
    if (data.success) {
      boxEl.innerHTML = `📦 Config saved to Box! <a href="${data.url}" target="_blank" style="color:#00d4ff">View file →</a>`;
      boxEl.style.display = "block";
    }
  } catch (_) {}
}

function nextLevel() {
  document.getElementById("success-modal").style.display = "none";
  const levels = Object.keys(SCENARIOS);
  const idx = levels.indexOf(currentScenario);
  if (idx < levels.length - 1) {
    loadScenario(levels[idx + 1]);
  }
}

// ── XP ────────────────────────────────────────────────────────────────────────

function addXP(amount) {
  xp += amount;
  document.getElementById("xp-count").textContent = xp + " XP";
}

// ── Knowledge Chat ────────────────────────────────────────────────────────────

async function sendChat() {
  const input = document.getElementById("chat-input");
  const btn = document.getElementById("chat-btn");
  const msg = input.value.trim();
  if (!msg) return;

  input.value = "";
  addChatMsg(msg, "user");
  btn.disabled = true;

  // Typing indicator
  const typingId = addTyping();

  try {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: msg, session_id: chatSessionId }),
    });
    const data = await res.json();
    chatSessionId = data.session_id;
    removeTyping(typingId);
    addChatMsg(data.reply, "assistant");
    // Show Apify source badge if present
    if (data.apify_source) {
      addChatMsg(data.apify_source, "assistant-meta");
    }
  } catch (err) {
    removeTyping(typingId);
    addChatMsg("Sorry, I had a connection issue. Try again!", "assistant");
  }

  btn.disabled = false;
  input.focus();
}

function addChatMsg(text, role) {
  const container = document.getElementById("chat-messages");
  const div = document.createElement("div");
  div.className = "msg " + role;

  const avatar = document.createElement("div");
  avatar.className = "msg-avatar";
  avatar.textContent = role === "user" ? "V" : "W";

  const bubble = document.createElement("div");
  bubble.className = "msg-bubble";
  // Format: wrap `code` in <code> tags
  bubble.innerHTML = text
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/^#### (.+)$/gm, "<strong style='color:var(--cyan)'>$1</strong>")
    .replace(/^### (.+)$/gm,  "<strong style='color:var(--cyan);font-size:14px'>$1</strong>")
    .replace(/^## (.+)$/gm,   "<strong style='color:var(--text)'>$1</strong>")
    .replace(/\*\*([^*]+)\*\*/g, "<strong style='color:var(--cyan)'>$1</strong>")
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/^---$/gm, "<hr style='border-color:var(--border);margin:6px 0'>")
    .replace(/^\d+\. (.+)$/gm, "<div style='margin:2px 0'>$1</div>")
    .replace(/\n/g, "<br>");

  div.appendChild(avatar);
  div.appendChild(bubble);
  container.appendChild(div);
  container.scrollTop = container.scrollHeight;
}

function addTyping() {
  const container = document.getElementById("chat-messages");
  const id = "typing-" + Date.now();
  const div = document.createElement("div");
  div.className = "msg assistant";
  div.id = id;
  div.innerHTML = `
    <div class="msg-avatar">W</div>
    <div class="msg-bubble">
      <div class="typing"><span></span><span></span><span></span></div>
    </div>`;
  container.appendChild(div);
  container.scrollTop = container.scrollHeight;
  return id;
}

function removeTyping(id) {
  const el = document.getElementById(id);
  if (el) el.remove();
}
