/**
 * Popup script for the DeceptiScan extension.
 */

const API_BASE = "http://localhost:8000";
let currentScan = null;

/** True while a scan is in-flight — prevents double-clicks launching parallel scans. */
let _isScanRunning = false;

const LEVEL_COLORS = {
  critical: "var(--critical-text)",
  high: "var(--high-text)",
  medium: "var(--medium-text)",
  low: "var(--low-text)",
};

const LEVEL_BG = {
  critical: "var(--critical-bg)",
  high: "var(--high-bg)",
  medium: "var(--medium-bg)",
  low: "var(--low-bg)",
};

// Map of common dark pattern categories to SVG icons
const PATTERN_ICONS = {
  "auto_renewal": `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="18" rx="2" ry="2"></rect><line x1="16" y1="2" x2="16" y2="6"></line><line x1="8" y1="2" x2="8" y2="6"></line><line x1="3" y1="10" x2="21" y2="10"></line></svg>`,
  "hidden_fee": `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"></path><line x1="1" y1="1" x2="23" y2="23"></line></svg>`,
  "urgency": `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"></circle><polyline points="12 6 12 12 16 14"></polyline></svg>`,
  "default": `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="8" x2="12" y2="12"></line><line x1="12" y1="16" x2="12.01" y2="16"></line></svg>`
};

function getIconForLabel(label) {
  const lbl = label.toLowerCase();
  if (lbl.includes("renew") || lbl.includes("subscription")) return PATTERN_ICONS.auto_renewal;
  if (lbl.includes("fee") || lbl.includes("cost") || lbl.includes("charge")) return PATTERN_ICONS.hidden_fee;
  if (lbl.includes("urgency") || lbl.includes("time") || lbl.includes("countdown")) return PATTERN_ICONS.urgency;
  return PATTERN_ICONS.default;
}

/**
 * Show a specific state section and hide all others inside Home view.
 */
function showState(stateId) {
  const states = ["loading-state", "no-scan-state", "result-state", "not-financial-state"];
  states.forEach((id) => {
    const el = document.getElementById(id);
    if (!el) return;
    if (id === stateId) {
      el.classList.remove("hidden");
    } else {
      el.classList.add("hidden");
    }
  });
}

/**
 * Handle bottom navigation tab switching.
 */
function setupTabs() {
  const navItems = document.querySelectorAll(".nav-item");
  const views = document.querySelectorAll(".view-section");

  navItems.forEach(item => {
    item.addEventListener("click", () => {
      // Update active nav
      navItems.forEach(nav => nav.classList.remove("active"));
      item.classList.add("active");

      // Show target view
      const targetId = item.getAttribute("data-target");
      if (targetId === "view-history") {
        loadHistory();
      }

      views.forEach(view => {
        if (view.id === targetId) {
          view.classList.add("active");
        } else {
          view.classList.remove("active");
        }
      });
    });
  });
}

/**
 * Show toast notification helper
 */
function showToast(message) {
  const toast = document.getElementById("toast-message");
  if (!toast) return;
  toast.textContent = message;
  toast.classList.remove("hidden");
  setTimeout(() => {
    toast.classList.add("hidden");
  }, 2500);
}

/** Create an element with a class and text. */
function make(tag, className, text) {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (text != null) el.textContent = text;
  return el;
}

/** Ask the background worker for something. Throws with its error message. */
async function ask(type, extra = {}) {
  const response = await chrome.runtime.sendMessage({ type, ...extra });
  if (!response?.success) throw new Error(response?.error || "No answer from the extension");
  return response.result;
}

/** Address of the shareable report of a scan. */
function reportUrl(scanId) {
  return `${API_BASE}/report/html/${encodeURIComponent(scanId)}`;
}

function openReport(scanId) {
  chrome.tabs.create({ url: reportUrl(scanId) });
}

/** Risk level of a single pattern, from its 0-1 severity. */
function severityLevel(severity = 0) {
  if (severity >= 0.85) return "critical";
  if (severity >= 0.65) return "high";
  if (severity >= 0.35) return "medium";
  return "low";
}

/** Build the card of one detected pattern. */
function patternCard(pattern) {
  const label = pattern.label || pattern.labels?.[0] || "unknown";
  const level = severityLevel(pattern.severity);

  const icon = make("div", "pattern-icon");
  icon.innerHTML = getIconForLabel(label); // One of the constant SVGs above
  const badge = make("span", "pattern-level", level.toUpperCase());
  badge.style.color = badge.style.borderColor = LEVEL_COLORS[level];
  const header = make("div", "pattern-header-row");
  header.append(make("span", "pattern-title", humanize(label)), badge);
  const content = make("div", "pattern-content");
  content.append(header, make("p", "pattern-desc", pattern.explanation || pattern.description || ""));
  const quote = quoteElement(pattern, "pattern-desc");
  if (quote) content.append(quote);
  if (pattern.recommendation) {
    content.append(make("p", "pattern-desc", `What you can do: ${pattern.recommendation}`));
  }
  const card = make("div", "pattern-item");
  card.append(icon, content);
  return card;
}

/** Show how many approved community reports the domain has. */
async function showCommunityWarning(domain) {
  const el = document.getElementById("community-warning");
  el.classList.add("hidden");
  try {
    const { total, patterns } = await ask("GET_COMMUNITY", { domain });
    if (!total) return;
    const names = patterns.slice(0, 2).map((p) => humanize(p.pattern_type)).join(", ");
    el.textContent = `${total} confirmed community report${total === 1 ? "" : "s"}: ${names}`;
    el.classList.remove("hidden");
  } catch (err) {
    console.warn("[DPD] Community reports unavailable:", err.message);
  }
}

/**
 * Render the scan result into the popup UI.
 */
function renderResult(scanResult) {
  currentScan = scanResult;
  const { risk_score, top_patterns = [], scan_id } = scanResult;
  const color = LEVEL_COLORS[risk_score.level] || "var(--text-secondary)";
  const bg = LEVEL_BG[risk_score.level] || "var(--border-color)";

  // Score ring
  const ring = document.getElementById("score-ring");
  ring.style.borderColor = color;
  ring.style.color = color;
  document.getElementById("score-value").textContent = risk_score.score;

  // Risk badge
  const badge = document.getElementById("risk-badge");
  const badgeText = document.getElementById("risk-badge-text");
  badgeText.textContent = `${risk_score.level} Risk${top_patterns.length ? " Detected" : ""}`.toUpperCase();
  badge.style.background = bg;
  badge.style.color = color;

  // Patterns. Built from DOM nodes, because this text comes from web pages.
  const container = document.getElementById("patterns-container");
  container.classList.toggle("hidden", top_patterns.length === 0);
  document.getElementById("no-patterns").classList.toggle("hidden", top_patterns.length > 0);
  document.getElementById("patterns-list").replaceChildren(...top_patterns.slice(0, 3).map(patternCard));

  document.getElementById("view-report-btn").onclick = () => openReport(scan_id);

  showState("result-state");
  showCommunityWarning(scanResult.domain);
}

/**
 * Render the scans stored on this device, newest first.
 */
async function loadHistory() {
  const empty = document.getElementById("history-empty");
  const list = document.getElementById("history-list");
  const clear = document.getElementById("btn-clear-history");
  let scans = [];
  try {
    scans = await ask("GET_HISTORY");
  } catch (err) {
    showToast(err.message);
  }

  document.getElementById("history-loading").classList.add("hidden");
  empty.classList.toggle("hidden", scans.length > 0);
  list.classList.toggle("hidden", scans.length === 0);
  clear.classList.toggle("hidden", scans.length === 0);
  list.replaceChildren(...scans.map((scan) => {
    const score = make("span", "pattern-level", `${scan.score}/10`);
    score.style.color = score.style.borderColor = LEVEL_COLORS[scan.level] || "var(--text-secondary)";
    const header = make("div", "pattern-header-row");
    header.append(make("span", "pattern-title", scan.domain), score);
    const content = make("div", "pattern-content");
    content.append(header, make("p", "pattern-desc", getTimeAgo(scan.scanned_at)));
    const row = make("button", "pattern-item");
    row.style.cssText = "cursor:pointer; width:100%; text-align:left; font:inherit; color:inherit;";
    row.append(content);
    row.onclick = () => openReport(scan.scan_id);
    return row;
  }));
}

/**
 * Format an ISO date string as a human-readable relative time (e.g. "2 min ago").
 * @param {string} iso - ISO 8601 date string.
 * @returns {string}
 */
function getTimeAgo(iso) {
  if (!iso) return "Unknown";
  const diff = Math.floor((Date.now() - new Date(iso).getTime()) / 1000);
  if (diff < 60) return "Just now";
  if (diff < 3600) return `${Math.floor(diff / 60)} min ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
  return new Date(iso).toLocaleDateString();
}

/**
 * Load settings from storage
 */
function loadSettings() {
  chrome.storage.local.get(
    {
      settingAutoScan: true,
      settingOverlayToggle: true,
      settingRiskThreshold: "3"
    },
    (items) => {
      document.getElementById("setting-auto-scan").checked = items.settingAutoScan;
      document.getElementById("setting-overlay-toggle").checked = items.settingOverlayToggle;
      document.getElementById("setting-risk-threshold").value = items.settingRiskThreshold;
    }
  );
}

/**
 * Bind settings event handlers
 */
function bindSettingsEvents() {
  document.getElementById("setting-auto-scan").onchange = (e) => {
    chrome.storage.local.set({ settingAutoScan: e.target.checked });
  };
  document.getElementById("setting-overlay-toggle").onchange = (e) => {
    chrome.storage.local.set({ settingOverlayToggle: e.target.checked });
  };
  document.getElementById("setting-risk-threshold").onchange = (e) => {
    chrome.storage.local.set({ settingRiskThreshold: e.target.value });
  };
}

/**
 * Convert snake_case to Title Case.
 */
function humanize(str) {
  const clean = String(str).split('.').pop();
  return clean.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}


/**
 * Ask the page's content script to scan. Tabs opened before the extension was
 * installed have none, so inject it and ask again.
 */
async function requestScan(tabId) {
  const message = { type: "TRIGGER_SCAN" };
  try {
    return await chrome.tabs.sendMessage(tabId, message);
  } catch {
    await chrome.scripting.executeScript({ target: { tabId }, files: ["quote.js", "content.js"] });
    return chrome.tabs.sendMessage(tabId, message);
  }
}

/** Number of the latest scan request; a cancelled scan must not change the view. */
let _scanRequest = 0;

/**
 * Scan the page and show the result.
 * @param {chrome.tabs.Tab} tab - The active tab.
 */
async function scanPage(tab) {
  if (_isScanRunning) {
    showToast("Scan already in progress…");
    return;
  }
  _isScanRunning = true;
  const request = ++_scanRequest;
  showState("loading-state");
  try {
    const response = await requestScan(tab.id);
    if (request !== _scanRequest) return;
    if (!response?.success) throw new Error(response?.error || "The page did not answer");
    renderResult(response.result);
  } catch (err) {
    if (request !== _scanRequest) return;
    console.error("[DPD] Scan failed:", err.message);
    showState("no-scan-state");
    showToast(err.message);
  } finally {
    if (request === _scanRequest) _isScanRunning = false;
  }
}

/** Send a community report about the current domain. */
async function submitReport(patternType, description, successText) {
  try {
    await ask("SUBMIT_REPORT", {
      report: { domain: currentScan.domain, pattern_type: patternType, description },
    });
    showToast(successText);
    return true;
  } catch (err) {
    showToast(err.message);
    return false;
  }
}

/** Bind the buttons that work without a scannable page. */
function bindGeneralEvents() {
  document.getElementById("btn-header-settings").onclick = () => {
    document.querySelector('.nav-item[data-target="view-settings"]').click();
  };
  document.getElementById("btn-clear-history").onclick = async () => {
    try {
      await ask("CLEAR_HISTORY");
      showToast("History cleared");
    } catch (err) {
      showToast(err.message);
    }
    loadHistory();
  };
}

/** Bind the buttons of the result view. */
function bindResultEvents(tab) {
  document.getElementById("btn-rescan").onclick = () => scanPage(tab);

  document.getElementById("btn-highlight").onclick = async () => {
    try {
      const { count } = await chrome.tabs.sendMessage(tab.id, { type: "HIGHLIGHT", result: currentScan });
      showToast(count ? `Highlighted ${count} on the page` : "No matching text on this page");
    } catch {
      showToast("Re-scan the page first");
    }
  };

  document.getElementById("btn-share-analysis").onclick = async () => {
    try {
      await navigator.clipboard.writeText(reportUrl(currentScan.scan_id));
      showToast("Copied report link!");
    } catch {
      showToast("Failed to copy link");
    }
  };

  document.getElementById("btn-report-false-positive").onclick = () =>
    submitReport("false_positive", "User reported false positive", "False positive reported!");

  const formContainer = document.getElementById("add-flag-form-container");
  document.getElementById("btn-add-my-flag").onclick = () => formContainer.classList.toggle("hidden");

  document.getElementById("form-add-flag").onsubmit = async (e) => {
    e.preventDefault();
    const description = document.getElementById("flag-description");
    const type = document.getElementById("flag-pattern-type").value;
    if (await submitReport(type, description.value, "Flag submitted for review!")) {
      description.value = "";
      formContainer.classList.add("hidden");
    }
  };

  document.getElementById("btn-expand-visual").onclick = () => {
    const section = document.getElementById("visual-analysis-section");
    const open = section.classList.toggle("hidden") === false;
    section.style.maxHeight = open ? "200px" : "0";
    section.style.overflowY = "auto";
    const found = (currentScan.cv_results || []).filter((r) => r.label !== "clean");
    document.getElementById("visual-regions-list").replaceChildren(
      ...(found.length
        ? found.map((r) => {
          const row = make("p", "", `: ${r.description} (${Math.round(r.confidence * 100)}% confidence)`);
          row.prepend(make("strong", "", humanize(r.label)));
          return row;
        })
        : [make("p", "", (currentScan.cv_results || []).length
            ? "No visual dark patterns detected on this page."
            : "Visual analysis was not run for this scan.")])
    );
  };
}

/**
 * Main popup initialization.
 */
async function init() {
  setupTabs();
  loadSettings();
  bindSettingsEvents();
  bindGeneralEvents();
  showState("loading-state");

  const scanButton = document.getElementById("btn-force-scan");
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab?.url?.startsWith("http")) {
    // Browser pages such as chrome:// cannot be scanned
    showState("no-scan-state");
    document.querySelector("#no-scan-state .state-desc").textContent = "Navigate to a webpage to scan it.";
    scanButton.disabled = true;
    return;
  }

  const domain = new URL(tab.url).hostname;
  document.getElementById("current-domain").textContent = domain;
  scanButton.onclick = () => scanPage(tab);
  document.getElementById("btn-cancel-scan").onclick = () => {
    _scanRequest++;
    _isScanRunning = false;
    showState("no-scan-state");
  };
  bindResultEvents(tab);

  const stored = await ask("GET_SCAN_RESULT", { domain }).catch(() => null);
  if (_isScanRunning) return;
  if (stored) renderResult(stored);
  else showState("no-scan-state");
}

document.addEventListener("DOMContentLoaded", init);
