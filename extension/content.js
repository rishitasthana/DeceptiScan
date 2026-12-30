/**
 * Content script for the Dark Pattern Detector extension.
 *
 * Responsibilities:
 * 1. Extract visible T&C text and linked PDF URLs from the DOM
 * 2. Ask the background worker to screenshot and analyze the page
 * 3. Inject a Shadow DOM floating overlay with the risk score and top patterns
 * 4. Highlight the flagged clauses in the page on request
 */

(async function () {
  "use strict";

  const API_BASE = "http://localhost:8000";
  const OVERLAY_HOST_ID = "__dpd_overlay_host__";

  // ── Guard: don't run setup multiple times, but always keep message listeners active ──────────────
  if (window.__dpd_content_script_loaded__) {
    // Listeners are already registered — nothing more to do.
    return;
  }
  window.__dpd_content_script_loaded__ = true;

  // ── 1. Extract text content ─────────────────────────────────────────────────

  const TEXT_SELECTOR = "p, li, span, div.terms, div.tc, article, section";

  /**
   * Extract visible text from the page. Text inside an element that was already
   * taken is skipped, so nested elements do not repeat it.
   * @returns {string} Visible text, one block per line.
   */
  function extractText() {
    const taken = new WeakSet();
    const parts = new Set();

    document.querySelectorAll(TEXT_SELECTOR).forEach((el) => {
      for (let parent = el.parentElement; parent; parent = parent.parentElement) {
        if (taken.has(parent)) return;
      }
      const text = el.innerText?.trim();
      if (text && text.length > 30) {
        taken.add(el);
        parts.add(text);
      }
    });

    return [...parts].join("\n").substring(0, 50000); // Cap at 50k chars
  }

  /**
   * Extract all PDF links from the page.
   * @returns {string[]} Array of absolute PDF URLs.
   */
  function extractPdfUrls() {
    const links = [...document.querySelectorAll("a[href]")];
    return links
      .map((a) => a.href)
      .filter((href) => href.toLowerCase().includes(".pdf"))
      .slice(0, 10);
  }

  // ── 2. Shadow DOM overlay ───────────────────────────────────────────────────

  /** Escape text for use in HTML. */
  function esc(value) {
    return String(value ?? "").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
  }

  function injectOverlay(scanResult) {
    document.getElementById(OVERLAY_HOST_ID)?.remove();
    const host = document.createElement("div");
    host.id = OVERLAY_HOST_ID;
    host.style.cssText = "position:fixed;top:0;right:0;z-index:2147483647;pointer-events:none;";
    document.body.appendChild(host);

    const shadow = host.attachShadow({ mode: "closed" });

    const { risk_score, top_patterns, scan_id } = scanResult;
    const isHighRisk = ["high", "critical"].includes(risk_score.level);
    
    // Determine level colors based on css variables later, or inline
    const levelColor = {
      critical: "#DC2626",
      high: "#EA580C",
      medium: "#CA8A04",
      low: "#16A34A",
    }[risk_score.level] || "#64748B";

    const patternHTML = (top_patterns || [])
      .slice(0, 3)
      .map((p) => {
        const label = p.label || (p.labels && p.labels[0]) || "unknown";
        const explanation = p.explanation || p.description || "";
        return `<div class="pattern-item">
          <svg class="pattern-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="8" x2="12" y2="12"></line><line x1="12" y1="16" x2="12.01" y2="16"></line></svg>
          <div class="pattern-content">
            <span class="pattern-label">${esc(_humanize(label))}</span>
            <p class="pattern-desc">${esc(explanation)}</p>
            ${quoteElement(p, "pattern-desc")?.outerHTML || ""}
            ${p.recommendation ? `<p class="pattern-desc"><strong>What you can do:</strong> ${esc(p.recommendation)}</p>` : ""}
          </div>
        </div>`;
      })
      .join("");

    shadow.innerHTML = `
      <style>
        :host {
          --primary: #4F46E5;
          --primary-hover: #4338CA;
          --bg-color: #FFFFFF;
          --surface-color: #F8FAFC;
          --text-primary: #0F172A;
          --text-secondary: #64748B;
          --border-color: #E2E8F0;
          --danger: #DC2626;
        }

        @media (prefers-color-scheme: dark) {
          :host {
            --primary: #6366F1;
            --primary-hover: #4F46E5;
            --bg-color: #0F172A;
            --surface-color: #1E293B;
            --text-primary: #F8FAFC;
            --text-secondary: #94A3B8;
            --border-color: #334155;
            --danger: #F87171;
          }
        }

        .dpd-card {
          position: fixed;
          top: 24px;
          right: 24px;
          width: 320px;
          background: var(--bg-color);
          border-radius: 16px;
          border: 1px solid var(--border-color);
          box-shadow: 0 10px 25px rgba(0,0,0,0.1), 0 0 0 1px rgba(0,0,0,0.05);
          font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
          color: var(--text-primary);
          pointer-events: all;
          animation: slideIn 0.4s cubic-bezier(0.34, 1.56, 0.64, 1);
          overflow: hidden;
          display: flex;
          flex-direction: column;
        }
        
        @media (max-width: 600px) {
          .dpd-card {
            top: auto;
            bottom: 0;
            right: 0;
            left: 0;
            width: 100%;
            border-radius: 20px 20px 0 0;
            animation: slideUp 0.4s cubic-bezier(0.34, 1.56, 0.64, 1);
          }
        }

        @keyframes slideIn {
          from { transform: translateX(120%); opacity: 0; }
          to   { transform: translateX(0);   opacity: 1; }
        }
        
        @keyframes slideUp {
          from { transform: translateY(100%); opacity: 0; }
          to   { transform: translateY(0);   opacity: 1; }
        }

        .dpd-header {
          padding: 16px;
          display: flex;
          align-items: center;
          justify-content: space-between;
        }

        .dpd-title {
          font-size: 14px;
          font-weight: 600;
          color: var(--text-primary);
          display: flex;
          align-items: center;
          gap: 6px;
        }

        .dpd-close {
          cursor: pointer;
          color: var(--text-secondary);
          background: none;
          border: none;
          padding: 4px;
          border-radius: 6px;
          display: flex;
          align-items: center;
          justify-content: center;
        }
        .dpd-close:hover { background: var(--surface-color); }

        .dpd-score-section {
          padding: 0 24px 20px;
          display: flex;
          flex-direction: column;
          align-items: center;
          text-align: center;
        }

        .dpd-score-ring {
          width: 72px;
          height: 72px;
          border-radius: 50%;
          display: flex;
          align-items: center;
          justify-content: center;
          font-size: 28px;
          font-weight: 700;
          border: 4px solid ${levelColor};
          color: var(--text-primary);
          margin-bottom: 12px;
        }

        .dpd-risk-text {
          font-size: 14px;
          font-weight: 600;
          color: ${isHighRisk ? 'var(--danger)' : 'var(--text-primary)'};
          margin-bottom: 4px;
        }
        
        .dpd-scan-text {
          font-size: 12px;
          color: var(--text-secondary);
        }

        .dpd-patterns {
          padding: 16px 20px;
          border-top: 1px solid var(--border-color);
          display: flex;
          flex-direction: column;
          gap: 12px;
        }

        .pattern-item {
          display: flex;
          gap: 12px;
          padding: 12px;
          background: var(--surface-color);
          border-radius: 12px;
          border: 1px solid var(--border-color);
        }
        
        .pattern-icon {
          width: 20px;
          height: 20px;
          color: var(--danger);
          flex-shrink: 0;
          margin-top: 2px;
        }

        .pattern-label {
          font-size: 13px;
          font-weight: 600;
          color: var(--text-primary);
          display: block;
          margin-bottom: 2px;
        }

        .pattern-desc {
          font-size: 12px;
          color: var(--text-secondary);
          margin: 0;
          line-height: 1.4;
        }

        .dpd-footer {
          padding: 16px 20px;
          display: flex;
          flex-direction: column;
          gap: 12px;
          align-items: center;
        }

        .dpd-btn-primary {
          width: 100%;
          padding: 12px;
          border-radius: 8px;
          border: none;
          font-size: 13px;
          font-weight: 600;
          cursor: pointer;
          background: var(--primary);
          color: white;
          transition: background 0.2s;
        }
        .dpd-btn-primary:hover { background: var(--primary-hover); }

        .dpd-dismiss-btn {
          background: none;
          border: none;
          color: var(--text-secondary);
          font-size: 12px;
          cursor: pointer;
        }
        .dpd-dismiss-btn:hover { color: var(--text-primary); }
        
        .dpd-branding {
          font-size: 10px;
          color: var(--text-secondary);
          text-transform: uppercase;
          letter-spacing: 0.5px;
          margin-top: 4px;
        }
      </style>

      <div class="dpd-card" id="dpd-main">
        <div class="dpd-header">
          <div class="dpd-title">DeceptiScan</div>
          <button class="dpd-close" id="dpd-close" aria-label="Close">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="18" y1="6" x2="6" y2="18"></line><line x1="6" y1="6" x2="18" y2="18"></line></svg>
          </button>
        </div>

        <div class="dpd-score-section">
          <div class="dpd-score-ring">${Number(risk_score.score)}</div>
          <div class="dpd-risk-text">${esc(_humanize(risk_score.level))} Risk</div>
          <div class="dpd-scan-text">Score out of 10</div>
        </div>

        ${top_patterns && top_patterns.length > 0 ? `
        <div class="dpd-patterns">
          ${patternHTML}
        </div>` : `
        <p class="pattern-desc" style="padding: 0 20px 16px; text-align: center;">No dark patterns found in the text of this page.</p>`}

        <div class="dpd-footer">
          <button class="dpd-btn-primary" id="dpd-highlight-btn">Highlight on Page</button>
          <button class="dpd-btn-primary" id="dpd-report-btn">See Full Report →</button>
          <button class="dpd-dismiss-btn" id="dpd-dismiss-btn">Dismiss</button>
          <div class="dpd-branding">DeceptiScan v${chrome.runtime.getManifest().version}</div>
        </div>
      </div>
    `;

    // ── Event listeners ─────────────────────────────────────────────────────
    shadow.getElementById("dpd-close").addEventListener("click", () => host.remove());
    shadow.getElementById("dpd-dismiss-btn").addEventListener("click", () => host.remove());
    shadow.getElementById("dpd-report-btn").addEventListener("click", () => {
      window.open(`${API_BASE}/report/html/${encodeURIComponent(scan_id)}`, "_blank", "noopener");
    });
    shadow.getElementById("dpd-highlight-btn").addEventListener("click", (e) => {
      const count = highlightClauses(scanResult);
      e.target.textContent = count ? `Highlighted ${count}` : "No matching text on this page";
    });
  }

  function injectLoadingOverlay() {
    const host = document.createElement("div");
    host.id = OVERLAY_HOST_ID;
    host.style.cssText = "position:fixed;top:0;right:0;z-index:2147483647;pointer-events:none;";
    document.body.appendChild(host);

    const shadow = host.attachShadow({ mode: "closed" });
    shadow.innerHTML = `
      <style>
        :host {
          --primary: #4F46E5;
          --bg-color: #FFFFFF;
          --text-primary: #0F172A;
          --text-secondary: #64748B;
          --border-color: #E2E8F0;
        }

        @media (prefers-color-scheme: dark) {
          :host {
            --primary: #6366F1;
            --bg-color: #0F172A;
            --text-primary: #F8FAFC;
            --text-secondary: #94A3B8;
            --border-color: #334155;
          }
        }

        .dpd-card {
          position: fixed; top: 24px; right: 24px; width: 280px;
          background: var(--bg-color);
          border-radius: 16px; border: 1px solid var(--border-color);
          box-shadow: 0 10px 25px rgba(0,0,0,0.1);
          font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
          color: var(--text-primary); pointer-events: all;
          animation: slideIn 0.4s cubic-bezier(0.34,1.56,0.64,1);
        }
        
        @media (max-width: 600px) {
          .dpd-card {
            top: auto; bottom: 0; right: 0; left: 0; width: 100%;
            border-radius: 20px 20px 0 0;
            animation: slideUp 0.4s cubic-bezier(0.34, 1.56, 0.64, 1);
          }
        }

        @keyframes slideIn { from{transform:translateX(120%);opacity:0} to{transform:translateX(0);opacity:1} }
        @keyframes slideUp { from{transform:translateY(100%);opacity:0} to{transform:translateY(0);opacity:1} }
        
        .dpd-scanning { padding: 24px 20px; text-align: center; color: var(--text-secondary); font-size: 13px; font-weight: 500;}
        .dpd-spinner {
          width: 32px; height: 32px;
          border: 3px solid var(--border-color); border-top-color: var(--primary);
          border-radius: 50%; animation: spin 0.8s linear infinite; margin: 0 auto 12px;
        }
        @keyframes spin { to { transform: rotate(360deg); } }
      </style>
      <div class="dpd-card">
        <div class="dpd-scanning">
          <div class="dpd-spinner"></div>
          Analyzing financial integrity...
        </div>
      </div>
    `;
    return host;
  }

  /**
   * Convert a snake_case label to human-readable title case.
   * @param {string} label - Snake-case label string.
   * @returns {string} Human-readable string.
   */
  function _humanize(label) {
    const clean = String(label).split('.').pop();
    return clean
      .replace(/_/g, " ")
      .replace(/\b\w/g, (c) => c.toUpperCase());
  }

  // ── 3. Highlight flagged clauses ───────────────────────────────────────────

  const HIGHLIGHT_ATTR = "data-dpd-highlight";

  /** Undo highlightClauses(). */
  function clearHighlights() {
    document.querySelectorAll(`[${HIGHLIGHT_ATTR}]`).forEach((el) => {
      el.style.outline = el.getAttribute(HIGHLIGHT_ATTR);
      el.removeAttribute(HIGHLIGHT_ATTR);
    });
  }

  /**
   * Outline the smallest element around each flagged clause and scroll to the first.
   * @param {object} scanResult - A ScanResult.
   * @returns {number} How many elements were outlined.
   */
  function highlightClauses(scanResult) {
    clearHighlights();
    const normalize = (text) => (text || "").replace(/\s+/g, " ").trim();
    const flagged = (scanResult?.nlp_results || []).filter((c) => !c.labels.includes("clean"));
    const candidates = [...document.querySelectorAll(`${TEXT_SELECTOR}, div, td`)]
      .map((el) => ({ el, text: normalize(el.textContent) }))
      .filter((c) => c.text.length >= 20)
      .sort((a, b) => a.text.length - b.text.length);

    const found = new Set();
    for (const clause of flagged) {
      const needle = normalize(clause.text).slice(0, 200);
      const match = candidates.find((c) => c.text.includes(needle) && c.el.getClientRects().length);
      if (match) found.add(match.el);
    }
    found.forEach((el) => {
      el.setAttribute(HIGHLIGHT_ATTR, el.style.outline);
      el.style.outline = "3px solid #EA580C";
    });
    [...found].sort((a, b) => a.getBoundingClientRect().top - b.getBoundingClientRect().top)[0]
      ?.scrollIntoView({ behavior: "smooth", block: "center" });
    return found.size;
  }

  // ── 4. Scanning ─────────────────────────────────────────────────────────────

  /** The scan in progress, shared by everyone who asks for one. */
  let currentScan = null;

  function startScan() {
    currentScan ??= runScan().finally(() => { currentScan = null; });
    return currentScan;
  }

  /**
   * Extract, analyze and show the overlay if the user's settings ask for it.
   * @returns {Promise<object>} The scan result.
   * @throws {Error} With a message fit for the user.
   */
  async function runScan() {
    // Remove our own marks first, so they are not in the screenshot.
    document.getElementById(OVERLAY_HOST_ID)?.remove();
    clearHighlights();

    const text = extractText();
    if (text.length < 50) throw new Error("Not enough text on this page to analyze");

    const response = chrome.runtime.sendMessage({
      type: "SCAN_PAGE",
      page: {
        text,
        domain: window.location.hostname,
        pdf_urls: extractPdfUrls(),
        page_title: document.title.slice(0, 500),
      },
    });
    // The screenshot is taken first; show progress only once that is done.
    const loadingTimer = setTimeout(injectLoadingOverlay, 1000);
    try {
      const { success, result, error } = await response;
      if (!success || !result) throw new Error(error || "The scan returned no result");
      clearTimeout(loadingTimer);
      document.getElementById(OVERLAY_HOST_ID)?.remove();
      const settings = await chrome.storage.local.get({ settingOverlayToggle: true, settingRiskThreshold: "3" });
      if (settings.settingOverlayToggle && result.risk_score.score >= Number(settings.settingRiskThreshold)) {
        injectOverlay(result);
      }
      return result;
    } catch (err) {
      clearTimeout(loadingTimer);
      document.getElementById(OVERLAY_HOST_ID)?.remove();
      throw err;
    }
  }

  chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
    if (message.type === "CLEAR_OVERLAY") {
      document.getElementById(OVERLAY_HOST_ID)?.remove();
    }
    if (message.type === "HIGHLIGHT") {
      sendResponse({ count: highlightClauses(message.result) });
    }
    if (message.type === "TRIGGER_SCAN") {
      startScan()
        .then((result) => sendResponse({ success: true, result }))
        .catch((err) => sendResponse({ success: false, error: err.message }));
      return true; // keep channel open for async response
    }
    return false;
  });

  // ── Auto-scan: only for financial pages ─────────────────────────────────────

  const URL_KEYWORDS = [
    "loan", "credit", "insurance", "invest", "bank", "finance",
    "bajaj", "hdfc", "icici", "paytm", "zerodha", "groww", "policy",
    "sbi", "axis", "kotak", "flipkart", "amazon", "coverfox", "digit",
    "kuvera", "policybazaar",
  ];

  // Single words such as "terms" appear on most sites, so several are required.
  const BODY_KEYWORDS = [
    "credit", "card", "loan", "mortgage", "insurance", "invest",
    "bank", "finance", "terms", "conditions", "agreement",
  ];
  const MIN_BODY_KEYWORDS = 4;

  const { settingAutoScan } = await chrome.storage.local.get({ settingAutoScan: true });
  if (!settingAutoScan) return;

  // A page asking for a password may show private data. Scan it only on request.
  if (document.querySelector('input[type="password"]')) return;

  const address = (window.location.hostname + window.location.pathname).toLowerCase();
  const pageText = document.body?.innerText?.toLowerCase() || "";
  const isFinancialPage =
    URL_KEYWORDS.some((kw) => address.includes(kw)) ||
    BODY_KEYWORDS.filter((kw) => pageText.includes(kw)).length >= MIN_BODY_KEYWORDS;

  if (isFinancialPage) {
    startScan().catch((err) => console.warn("[DPD] Auto-scan failed:", err.message));
  }
})();
