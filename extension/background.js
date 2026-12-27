/**
 * Background service worker for the DeceptiScan extension.
 *
 * All backend calls are made here. Requests from a content script would carry the
 * page's origin and be blocked by CORS on every real site.
 */

const API_BASE = "http://localhost:8000";
const HISTORY_LIMIT = 50;
const TIMEOUT_MS = 90000;

/** Message type → async handler. The resolved value becomes `response.result`. */
const HANDLERS = {
  SCAN_PAGE: ({ page }, sender) => scanPage(page, sender.tab),
  GET_SCAN_RESULT: ({ domain }) => getStoredScan(domain),
  GET_HISTORY: () => getHistory(),
  CLEAR_HISTORY: () => clearHistory(),
  GET_COMMUNITY: ({ domain }) => callApi(`/community/summary/${encodeURIComponent(domain)}`),
  SUBMIT_REPORT: ({ report }) => callApi("/community/report", report),
};

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  const handler = Object.hasOwn(HANDLERS, message?.type) ? HANDLERS[message.type] : null;
  if (!handler) return false;
  handler(message, sender)
    .then((result) => sendResponse({ success: true, result }))
    .catch((err) => sendResponse({ success: false, error: err.message }));
  return true; // Keep the message channel open for the async response
});

/**
 * Call the backend and unwrap its { data, error, status_code } response.
 * @param {string} path - API path.
 * @param {object} [body] - JSON body. Makes the request a POST.
 * @returns {Promise<any>} The `data` field.
 */
async function callApi(path, body) {
  let response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      method: body ? "POST" : "GET",
      headers: body ? { "Content-Type": "application/json" } : {},
      body: body ? JSON.stringify(body) : undefined,
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
  } catch (err) {
    throw new Error(
      err.name === "TimeoutError" ? "The scan took too long" : "The backend cannot be reached. Is it running?"
    );
  }
  const payload = await response.json().catch(() => null);
  if (!response.ok) throw new Error(payload?.error || `Server error (HTTP ${response.status})`);
  return payload?.data ?? null;
}

/** Analyze a page sent by its content script and remember the result. */
async function scanPage(page, tab) {
  const result = await callApi("/analyze/full", { ...page, screenshot_b64: await captureTab(tab) });
  await storeScan(page.domain, result);
  return result;
}

/**
 * Capture the scanned tab as base64 PNG.
 * @returns {Promise<string|null>} Null if the tab is not the one on screen.
 */
async function captureTab(tab) {
  try {
    // captureVisibleTab records whatever is on screen, so never use it for a hidden tab.
    if (!tab || !(await chrome.tabs.get(tab.id)).active) return null;
    const dataUrl = await chrome.tabs.captureVisibleTab(tab.windowId, { format: "png" });
    if (!(await chrome.tabs.get(tab.id)).active) return null;
    return dataUrl.replace(/^data:image\/\w+;base64,/, "");
  } catch (err) {
    console.warn("[DPD] Screenshot unavailable:", err.message);
    return null;
  }
}

/** Save a scan and drop the oldest ones above the limit. */
async function storeScan(domain, result) {
  await chrome.storage.local.set({ [`scan:${domain}`]: result });
  const stale = (await getHistory()).slice(HISTORY_LIMIT);
  if (stale.length) await chrome.storage.local.remove(stale.map((s) => `scan:${s.domain}`));
}

/** Latest scan of a domain, or null. */
async function getStoredScan(domain) {
  const key = `scan:${domain}`;
  return (await chrome.storage.local.get(key))[key] || null;
}

/** Latest scan of each domain on this device, newest first. */
async function getHistory() {
  const stored = await chrome.storage.local.get(null);
  return Object.entries(stored)
    .filter(([key, scan]) => key.startsWith("scan:") && scan?.risk_score)
    .map(([, scan]) => ({
      domain: scan.domain,
      scan_id: scan.scan_id,
      score: scan.risk_score.score,
      level: scan.risk_score.level,
      scanned_at: scan.scanned_at,
    }))
    .sort((a, b) => new Date(b.scanned_at) - new Date(a.scanned_at));
}

/** Forget every scan stored on this device. */
async function clearHistory() {
  const keys = Object.keys(await chrome.storage.local.get(null)).filter((k) => k.startsWith("scan:"));
  await chrome.storage.local.remove(keys);
  return keys.length;
}

/** Clear stale overlays on navigation. */
chrome.tabs.onUpdated.addListener((tabId, changeInfo) => {
  if (changeInfo.status === "loading") {
    chrome.tabs.sendMessage(tabId, { type: "CLEAR_OVERLAY" }).catch(() => {});
  }
});
