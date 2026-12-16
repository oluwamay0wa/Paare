const STORAGE_KEY = "paare_last_scan_v4";
const WELCOME_SEEN_KEY = "paare_welcome_seen_v1";

const FRIENDLY_BADGES = {
  HIGH: "Easy to Remove",
  MEDIUM: "Moderate Effort",
  LOW: "Harder / Manual",
  NONE: "Protected / Public",
};

const CONFIDENCE_LABELS = {
  EXACT: "Exact Handle / Email",
  LIKELY: "Likely You",
  POSSIBLE: "Possible Match",
};

let currentRecords = [];
let activeFilter = "ALL";
let activeModalRecord = null;
let timerInterval = null;

// DOM Elements
const welcomeScreen = document.getElementById("welcomeScreen");
const appWorkspace = document.getElementById("appWorkspace");
const startAppBtn = document.getElementById("startAppBtn");
const showWelcomeBtn = document.getElementById("showWelcomeBtn");

const serverStatus = document.getElementById("serverStatus");
const serverStatusText = document.getElementById("serverStatusText");
const scanForm = document.getElementById("scanForm");
const scanBtn = document.getElementById("scanBtn");
const clearCacheBtn = document.getElementById("clearCacheBtn");
const progressPanel = document.getElementById("progressPanel");
const progressHeadline = document.getElementById("progressHeadline");
const progressFill = document.getElementById("progressFill");
const elapsedTimer = document.getElementById("elapsedTimer");
const errorBox = document.getElementById("errorBox");
const resultsSection = document.getElementById("resultsSection");
const resultsBody = document.getElementById("resultsBody");

function openWorkspace() {
  welcomeScreen.classList.add("hidden");
  appWorkspace.classList.remove("hidden");
  localStorage.setItem(WELCOME_SEEN_KEY, "1");
}

function openWelcome() {
  appWorkspace.classList.add("hidden");
  welcomeScreen.classList.remove("hidden");
}

startAppBtn.addEventListener("click", openWorkspace);
showWelcomeBtn.addEventListener("click", openWelcome);

async function checkServerHealth() {
  try {
    const res = await fetch("/health");
    if (res.ok) {
      serverStatus.classList.add("online");
      serverStatusText.textContent = "Ready to Scan";
    }
  } catch {
    serverStatusText.textContent = "Waking Server...";
    setTimeout(checkServerHealth, 4000);
  }
}

function startTimer() {
  const start = Date.now();
  elapsedTimer.textContent = "0.0s";
  clearInterval(timerInterval);
  timerInterval = setInterval(() => {
    const secs = ((Date.now() - start) / 1000).toFixed(1);
    elapsedTimer.textContent = `${secs}s`;
  }, 100);
}

function stopTimer() {
  clearInterval(timerInterval);
}

function setStepState(stepNum, state, text, pct) {
  const el = document.getElementById(`step${stepNum}`);
  const label = document.getElementById(`step${stepNum}Text`);
  el.classList.remove("active", "done");
  if (state) el.classList.add(state);
  label.textContent = text;
  if (typeof pct === "number") {
    progressFill.style.width = `${pct}%`;
  }
}

function showError(msg) {
  const cleanMsg =
    msg && (msg.includes("503") || msg.includes("UNAVAILABLE") || msg.includes("{"))
      ? "Our AI service is briefly busy. Please wait a few seconds and try again."
      : msg || "We hit a snag completing that request. Please try again.";
  errorBox.textContent = cleanMsg;
  errorBox.classList.remove("hidden");
}

function hideError() {
  errorBox.classList.add("hidden");
}

function saveToStorage() {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(currentRecords));
  clearCacheBtn.classList.remove("hidden");
}

function loadFromStorage() {
  const seenWelcome = localStorage.getItem(WELCOME_SEEN_KEY);
  const raw = localStorage.getItem(STORAGE_KEY);

  if (raw) {
    try {
      const parsed = JSON.parse(raw);
      if (Array.isArray(parsed) && parsed.length > 0) {
        currentRecords = parsed;
        clearCacheBtn.classList.remove("hidden");
        openWorkspace();
        renderDashboard();
        return;
      }
    } catch {
      localStorage.removeItem(STORAGE_KEY);
    }
  }

  if (seenWelcome === "1") {
    openWorkspace();
  }
}

async function postJson(endpoint, payload) {
  const res = await fetch(endpoint, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await res.json();
  if (!res.ok) {
    throw new Error(data.detail || "Unable to complete request right now.");
  }
  return data;
}

function computeMatchConfidence(item, queryCtx) {
  if (item.confidence && CONFIDENCE_LABELS[item.confidence]) {
    return item.confidence;
  }

  const haystack = `${item.url || ""} ${item.subject || ""} ${item.notes || ""}`.toLowerCase();
  const hasEmail = queryCtx.email && haystack.includes(queryCtx.email.toLowerCase());
  const hasUsername = queryCtx.usernames.some(
    (u) => u.length >= 3 && haystack.includes(u.toLowerCase())
  );

  if (hasEmail || hasUsername) {
    return "EXACT";
  }

  const nameTokens = queryCtx.name
    .toLowerCase()
    .split(/\s+/)
    .filter((t) => t.length >= 2);
  const allNameTokensMatch =
    nameTokens.length > 0 && nameTokens.every((tok) => haystack.includes(tok));
  const hasLocation =
    queryCtx.location && haystack.includes(queryCtx.location.toLowerCase());

  if (allNameTokensMatch && (hasLocation || nameTokens.length >= 2)) {
    return "LIKELY";
  }

  return "POSSIBLE";
}

scanForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  hideError();

  const name = document.getElementById("fullName").value.trim();
  const usernamesRaw = document.getElementById("usernames").value;
  const email = document.getElementById("email").value.trim();
  const location = document.getElementById("location").value.trim();
  const deep = document.getElementById("deepScan").checked;

  const usernames = usernamesRaw
    .split(",")
    .map((u) => u.trim().replace(/^@/, ""))
    .filter(Boolean);

  scanBtn.disabled = true;
  scanBtn.textContent = "Scanning...";
  progressPanel.classList.remove("hidden");
  resultsSection.classList.add("hidden");

  startTimer();
  progressHeadline.textContent = "Searching public sites & data brokers...";
  setStepState(1, "active", "Searching web & social platforms...", 25);
  setStepState(2, "", "Waiting for search results...");
  setStepState(3, "", "Ready when you pick a result");

  try {
    const discoverData = await postJson("/discover", {
      name,
      usernames,
      email,
      location,
      deep,
    });

    if (!discoverData.urls || discoverData.urls.length === 0) {
      setStepState(1, "done", "No public links found", 100);
      progressHeadline.textContent = "Scan complete";
      showError("No public results came up for those details. Try adding a username or removing the city/keyword filter.");
      return;
    }

    setStepState(1, "done", `Found ${discoverData.total} public links`, 55);
    progressHeadline.textContent = `Analyzing ${discoverData.total} links...`;
    setStepState(2, "active", "Checking privacy laws & removability...", 75);

    const classifyData = await postJson("/classify", {
      urls: discoverData.urls,
    });

    setStepState(2, "done", `Analyzed ${classifyData.total} items`, 100);
    setStepState(3, "done", "Click 'Get Removal Guide' on any row");
    progressHeadline.textContent = "Scan complete!";

    const queryCtx = { name, usernames, email, location };
    const confRank = { EXACT: 1, LIKELY: 2, POSSIBLE: 3 };

    currentRecords = classifyData.results.map((item, idx) => ({
      id: idx + 1,
      ...item,
      confidence: computeMatchConfidence(item, queryCtx),
      output_type: "",
      request_content: "",
      status: "Found",
    }));

    // Rank strongest identity matches first, then by removal urgency
    currentRecords.sort((a, b) => {
      const cDiff = (confRank[a.confidence] || 3) - (confRank[b.confidence] || 3);
      if (cDiff !== 0) return cDiff;
      return (a.priority || 5) - (b.priority || 5);
    });

    saveToStorage();
    renderDashboard();
  } catch (err) {
    progressHeadline.textContent = "Scan paused";
    showError(err.message);
  } finally {
    stopTimer();
    scanBtn.disabled = false;
    scanBtn.textContent = "Find My Footprint";
  }
});

function renderDashboard() {
  resultsSection.classList.remove("hidden");

  document.getElementById("statTotal").textContent = currentRecords.length;
  document.getElementById("statHigh").textContent = currentRecords.filter((r) => r.removability === "HIGH").length;
  document.getElementById("statMedium").textContent = currentRecords.filter((r) => r.removability === "MEDIUM").length;
  document.getElementById("statLow").textContent = currentRecords.filter((r) => r.removability === "LOW").length;
  document.getElementById("statNone").textContent = currentRecords.filter((r) => r.removability === "NONE").length;

  renderTable();
}

function renderTable() {
  resultsBody.innerHTML = "";
  const POST_TYPES = new Set([
    "social_post",
    "forum_post",
    "news_article",
    "photo",
    "video",
    "other",
  ]);

  const filtered = currentRecords.filter((r) => {
    if (activeFilter === "ALL") return true;
    if (activeFilter === "TYPE_PROFILE") return r.content_type === "profile" || r.content_type === "data_broker";
    if (activeFilter === "TYPE_POST") return POST_TYPES.has(r.content_type);
    return r.removability === activeFilter;
  });

  if (filtered.length === 0) {
    resultsBody.innerHTML = `<tr><td colspan="6" style="color: var(--muted); text-align:center; padding: 2rem;">No results in this category.</td></tr>`;
    return;
  }

  filtered.forEach((rec) => {
    const tr = document.createElement("tr");
    const badgeLabel = FRIENDLY_BADGES[rec.removability] || rec.removability;
    const confKey = rec.confidence || "POSSIBLE";
    const confLabel = CONFIDENCE_LABELS[confKey] || "Possible Match";
    const btnLabel = rec.request_content ? "View Guide" : "Get Removal Guide";

    tr.innerHTML = `
      <td>
        <strong>${escapeHtml(rec.platform)}</strong>
        <br><small style="color:var(--muted)">${escapeHtml(rec.legal_basis || "Standard Policy")}</small>
      </td>
      <td>
        <span class="subject-text">${escapeHtml(rec.subject)}</span>
        <a class="url-link" href="${escapeHtml(rec.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(rec.url)}</a>
      </td>
      <td><span class="conf-badge conf-${confKey}">${confLabel}</span></td>
      <td><span class="badge badge-${rec.removability}">${badgeLabel}</span></td>
      <td>
        <select class="status-select" data-id="${rec.id}">
          <option value="Found" ${rec.status === "Found" ? "selected" : ""}>Not Started</option>
          <option value="Requested" ${rec.status === "Requested" ? "selected" : ""}>Request Sent</option>
          <option value="Removed" ${rec.status === "Removed" ? "selected" : ""}>Removed</option>
        </select>
      </td>
      <td>
        <button class="btn btn-secondary btn-sm view-btn" data-id="${rec.id}">${btnLabel}</button>
      </td>
    `;
    resultsBody.appendChild(tr);
  });

  document.querySelectorAll(".status-select").forEach((sel) => {
    sel.addEventListener("change", (e) => {
      const id = Number(e.target.dataset.id);
      const target = currentRecords.find((r) => r.id === id);
      if (target) {
        target.status = e.target.value;
        saveToStorage();
      }
    });
  });

  document.querySelectorAll(".view-btn").forEach((btn) => {
    btn.addEventListener("click", async (e) => {
      const button = e.currentTarget;
      const id = Number(button.dataset.id);
      const target = currentRecords.find((r) => r.id === id);
      if (!target) return;

      if (!target.request_content) {
        const origText = button.textContent;
        button.disabled = true;
        button.textContent = "Writing...";
        try {
          const res = await postJson("/generate-one", { item: target });
          target.output_type = res.request.output_type;
          target.request_content = res.request.content;
          saveToStorage();
          button.textContent = "View Guide";
        } catch (err) {
          showError(err.message);
          button.textContent = origText;
          button.disabled = false;
          return;
        } finally {
          button.disabled = false;
        }
      }

      openModal(target);
    });
  });
}

document.getElementById("filterPills").addEventListener("click", (e) => {
  if (!e.target.classList.contains("pill")) return;
  document.querySelectorAll(".pill").forEach((p) => p.classList.remove("active"));
  e.target.classList.add("active");
  activeFilter = e.target.dataset.filter;
  renderTable();
});

const requestModal = document.getElementById("requestModal");
function openModal(rec) {
  activeModalRecord = rec;
  const badge = document.getElementById("modalBadge");
  badge.className = `badge badge-${rec.removability}`;
  badge.textContent = FRIENDLY_BADGES[rec.removability] || rec.removability;

  document.getElementById("modalTitle").textContent = `${rec.platform} — ${rec.output_type || "Action Guide"}`;
  document.getElementById("modalUrl").textContent = rec.url;
  document.getElementById("modalReason").textContent = rec.removability_reason;
  document.getElementById("modalContent").value = rec.request_content;
  requestModal.classList.remove("hidden");
}

document.getElementById("closeModalBtn").addEventListener("click", () => {
  requestModal.classList.add("hidden");
});

requestModal.addEventListener("click", (e) => {
  if (e.target === requestModal) requestModal.classList.add("hidden");
});

document.getElementById("copyRequestBtn").addEventListener("click", async () => {
  const text = document.getElementById("modalContent").value;
  await navigator.clipboard.writeText(text);
  const btn = document.getElementById("copyRequestBtn");
  btn.textContent = "Copied!";
  setTimeout(() => (btn.textContent = "Copy Message"), 1500);
});

document.getElementById("downloadTxtBtn").addEventListener("click", () => {
  if (!activeModalRecord) return;
  const blob = new Blob([activeModalRecord.request_content], { type: "text/plain;charset=utf-8" });
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  const slug = activeModalRecord.platform.toLowerCase().replace(/[^a-z0-9]+/g, "_");
  link.download = `${slug}_${activeModalRecord.suggested_action}.txt`;
  link.click();
});

const downloadZipBtn = document.getElementById("downloadZipBtn");
downloadZipBtn.addEventListener("click", async () => {
  if (!currentRecords.length || typeof JSZip === "undefined") return;

  const missing = currentRecords.filter((r) => !r.request_content);
  if (missing.length > 0) {
    downloadZipBtn.disabled = true;
    downloadZipBtn.textContent = `Preparing ${missing.length} guides...`;
    try {
      const res = await postJson("/generate", { scan_results: missing });
      const reqMap = new Map(res.requests.map((r) => [r.url, r]));
      currentRecords.forEach((rec) => {
        const found = reqMap.get(rec.url);
        if (found) {
          rec.output_type = found.output_type;
          rec.request_content = found.content;
        }
      });
      saveToStorage();
      renderTable();
    } catch (err) {
      showError(err.message);
      return;
    } finally {
      downloadZipBtn.disabled = false;
      downloadZipBtn.textContent = "Download All Requests (.zip)";
    }
  }

  const zip = new JSZip();
  currentRecords.forEach((rec, i) => {
    const slug = rec.platform.toLowerCase().replace(/[^a-z0-9]+/g, "_");
    const header = [
      `PAÁRÉ — ${(rec.output_type || "Action Guide").toUpperCase()}`,
      `Platform    : ${rec.platform}`,
      `URL         : ${rec.url}`,
      `Match       : ${CONFIDENCE_LABELS[rec.confidence] || "Possible Match"}`,
      `Difficulty  : ${FRIENDLY_BADGES[rec.removability] || rec.removability}`,
      `Legal Basis : ${rec.legal_basis}`,
      "------------------------------------------------------------",
      "",
    ].join("\n");
    zip.file(`${String(i + 1).padStart(2, "0")}_${slug}_${rec.suggested_action}.txt`, header + rec.request_content);
  });

  const blob = await zip.generateAsync({ type: "blob" });
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = "paare_removal_guides.zip";
  link.click();
});

clearCacheBtn.addEventListener("click", () => {
  localStorage.removeItem(STORAGE_KEY);
  currentRecords = [];
  resultsSection.classList.add("hidden");
  clearCacheBtn.classList.add("hidden");
});

function escapeHtml(str) {
  return String(str || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

checkServerHealth();
loadFromStorage();