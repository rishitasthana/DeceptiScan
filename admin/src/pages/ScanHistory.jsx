import React, { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, reportUrl } from "../api/client";
import Pager from "../components/Pager";
import RiskBadge from "../components/RiskBadge";
import RiskGauge from "../components/RiskGauge";
import Status from "../components/Status";
import { useApi } from "../hooks/useApi";

const PAGE_SIZE = 25;

export default function ScanHistory() {
  const [params, setParams] = useSearchParams();
  const query = params.get("q") || "";
  const [search, setSearch] = useState(query);
  const [page, setPage] = useState(1);
  const [exportState, setExportState] = useState({ busy: false, error: "" });
  const { data, loading, error, refetch } = useApi(
    () => api.getProducts(page, PAGE_SIZE, query), [page, query]
  );
  const products = data?.data || [];

  useEffect(() => { setSearch(query); setPage(1); }, [query]);

  // Search once typing pauses, not on every key press.
  useEffect(() => {
    if (search === query) return undefined;
    const timer = setTimeout(() => setParams(search ? { q: search } : {}, { replace: true }), 300);
    return () => clearTimeout(timer);
  }, [search]);

  async function handleExport() {
    setExportState({ busy: true, error: "" });
    try {
      const url = URL.createObjectURL(await api.exportScans());
      const link = document.createElement("a");
      link.href = url;
      link.download = "deceptiscan-scans.csv";
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      setExportState({ busy: false, error: "" });
    } catch (e) {
      setExportState({ busy: false, error: e.message });
    }
  }

  return (
    <div className="page-container" style={{ display: "flex", flexDirection: "column", gap: 24 }}>
      <div className="flex-between">
        <div>
          <h1 style={{ fontSize: 24 }}>Scan History</h1>
          <p className="text-muted">Every scanned domain, riskiest first</p>
        </div>
        <div style={{ display: "flex", gap: 12 }}>
          <button className="btn" onClick={handleExport} disabled={exportState.busy}>
            {exportState.busy ? "Exporting…" : "Export CSV"}
          </button>
          <button className="btn" onClick={refetch}>Refresh</button>
        </div>
      </div>
      {exportState.error && <p role="alert" style={{ color: "var(--critical)" }}>Export failed: {exportState.error}</p>}

      <div className="bento-card" style={{ padding: 0 }}>
        <div className="flex-between" style={{ padding: "20px 24px" }}>
          <span>{data?.total ?? 0} domain{data?.total === 1 ? "" : "s"}</span>
          <input
            className="field" aria-label="Filter by domain" placeholder="Filter by domain…"
            value={search} onChange={(e) => setSearch(e.target.value)}
          />
        </div>

        <Status
          loading={loading && !data} error={error} onRetry={refetch}
          empty={!products.length && (query ? `No domains match "${query}".` : "No scans yet. Scan a page with the extension.")}
        />

        {!error && products.length > 0 && (
          <div style={{ overflowX: "auto" }}>
            <table className="data-table">
              <thead><tr><th>Domain</th><th>Latest risk</th><th>Scans</th><th>Last scanned</th><th>Report</th></tr></thead>
              <tbody>
                {products.map((p) => (
                  <tr key={p.domain}>
                    <td style={{ fontWeight: 600 }}>
                      <Link to={`/domains/${encodeURIComponent(p.domain)}`} style={{ textDecoration: "underline" }}>{p.domain}</Link>
                    </td>
                    <td>
                      <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
                        <RiskGauge score={p.last_risk_score} level={p.risk_level} size={44} />
                        <RiskBadge level={p.risk_level} />
                      </div>
                    </td>
                    <td>{p.scan_count}</td>
                    <td>{new Date(p.last_scanned_at).toLocaleString()}</td>
                    <td>
                      {p.scan_id && <a className="btn" href={reportUrl(p.scan_id)} target="_blank" rel="noreferrer">Open</a>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div style={{ padding: "16px 24px" }}>
          <Pager page={page} pageSize={PAGE_SIZE} total={data?.total || 0} onChange={setPage} />
        </div>
      </div>
    </div>
  );
}
