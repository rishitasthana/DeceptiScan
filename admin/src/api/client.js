/**
 * Axios API client configured for the Dark Pattern Detector backend.
 */

import axios from "axios";

const KEY_STORAGE = "deceptiscan.adminKey";

/** Backend address. The dev server proxies /api; set VITE_API_BASE for deployments. */
export const API_BASE = (import.meta.env.VITE_API_BASE || "/api").replace(/\/$/, "");

/** Fired when the backend rejects the stored admin key. */
export const SIGNED_OUT_EVENT = "deceptiscan:signed-out";

/*
 * The key is typed in by the admin and kept for this tab only. It must never come
 * from a VITE_ variable, because Vite writes those into the public JavaScript bundle.
 */
export const adminKey = {
  get: () => sessionStorage.getItem(KEY_STORAGE) || "",
  set: (key) => sessionStorage.setItem(KEY_STORAGE, key),
  clear: () => {
    sessionStorage.removeItem(KEY_STORAGE);
    window.dispatchEvent(new Event(SIGNED_OUT_EVENT));
  },
};

const client = axios.create({ baseURL: API_BASE, timeout: 30000 });

client.interceptors.request.use((config) => {
  if (!config.headers.has("X-API-Key")) config.headers.set("X-API-Key", adminKey.get());
  return config;
});

client.interceptors.response.use(
  (response) => response.data,
  (error) => {
    if (error.response?.status === 403 && adminKey.get()) adminKey.clear();
    const message = error.response
      ? error.response.data?.error || `The server answered with HTTP ${error.response.status}`
      : "The backend cannot be reached. Is it running?";
    return Promise.reject(new Error(message));
  }
);

export const api = {
  /** Check a key without storing it */
  checkKey: (key) => client.get("/stats/overview?days=1", { headers: { "X-API-Key": key } }),

  /** Fetch dashboard figures for the last N days */
  getOverview: (days = 7) => client.get(`/stats/overview?days=${days}`),

  /** Fetch paginated product list */
  getProducts: (page = 1, pageSize = 20, q = "") =>
    client.get("/products", { params: { page, page_size: pageSize, q } }),

  /** Fetch scan history for a domain */
  getProductScans: (domain, page = 1, pageSize = 50) =>
    client.get(`/products/${encodeURIComponent(domain)}`, { params: { page, page_size: pageSize } }),

  /** Download all scans as CSV */
  exportScans: () => client.get("/products/export.csv", { responseType: "blob" }),

  /** Fetch community reports by status */
  getCommunityReports: (status = "pending", page = 1, pageSize = 20) =>
    client.get("/community/reports", { params: { status, page, page_size: pageSize } }),

  /** Approve a community report */
  approveReport: (id) => client.patch(`/community/report/${encodeURIComponent(id)}/approve`),

  /** Reject a community report */
  rejectReport: (id) => client.patch(`/community/report/${encodeURIComponent(id)}/reject`),

  /** Fetch model performance metrics */
  getMetrics: () => client.get("/report/metrics"),
};

/** Address of the shareable HTML report for a scan */
export const reportUrl = (scanId) => `${API_BASE}/report/html/${encodeURIComponent(scanId)}`;

export default client;
