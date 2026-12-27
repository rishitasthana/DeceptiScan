import React, { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, reportUrl } from "../api/client";
import Pager from "../components/Pager";
import RiskBadge from "../components/RiskBadge";
import Status from "../components/Status";
import { useApi } from "../hooks/useApi";
import { humanize } from "../utils";

const PAGE_SIZE = 50;

/** Distinct patterns found in a scan. */
function patternsOf(scan) {
  const labels = [
    ...(scan.nlp_results || []).flatMap((c) => c.labels || []),
    ...(scan.cv_results || []).map((p) => p.label),
  ];
  return [...new Set(labels)].filter((l) => l !== "clean").map(humanize);
}

export default function DomainDetail() {
  const { domain } = useParams();
  const [page, setPage] = useState(1);
  const { data, loading, error, refetch } = useApi(
    () => api.getProductScans(domain, page, PAGE_SIZE), [domain, page]
  );
  const scans = data?.data || [];
  const trend = [...scans].reverse().map((s) => ({
    time: new Date(s.scanned_at).toLocaleString(),
    score: s.risk_score.score,
  }));

  return (
    <div className="page-container" style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <div>
        <Link to="/history" className="text-secondary">← Scan history</Link>
        <h1 style={{ fontSize: 24, overflowWrap: "anywhere" }}>{domain}</h1>
      </div>
      <Status loading={loading && !data} error={error} onRetry={refetch} />

      {!error && trend.length > 1 && (
        <div className="bento-card">
          <h2 className="card-title">Risk score over time</h2>
          <ResponsiveContainer width="100%" height={220}>
            <LineChart data={trend}>
              <CartesianGrid stroke="var(--border)" vertical={false} />
              <XAxis dataKey="time" tick={{ fill: "var(--text-secondary)", fontSize: 11 }} minTickGap={40} />
              <YAxis domain={[0, 10]} width={32} tick={{ fill: "var(--text-secondary)", fontSize: 11 }} />
              <Tooltip contentStyle={{ background: "var(--bg-card)", border: "1px solid var(--border)" }} />
              <Line dataKey="score" name="Risk score" stroke="var(--accent)" strokeWidth={2} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}

      {!error && scans.length > 0 && (
        <div className="bento-card" style={{ padding: 0 }}>
          <div style={{ overflowX: "auto" }}>
            <table className="data-table">
              <thead><tr><th>Scanned</th><th>Risk</th><th>Patterns found</th><th>Report</th></tr></thead>
              <tbody>
                {scans.map((s) => (
                  <tr key={s.scan_id}>
                    <td>{new Date(s.scanned_at).toLocaleString()}</td>
                    <td><RiskBadge level={s.risk_score.level} score={s.risk_score.score} /></td>
                    <td>{patternsOf(s).join(", ") || "None"}</td>
                    <td><a className="btn" href={reportUrl(s.scan_id)} target="_blank" rel="noreferrer">Open</a></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div style={{ padding: "16px 24px" }}>
            <Pager page={page} pageSize={PAGE_SIZE} total={data.total} onChange={setPage} />
          </div>
        </div>
      )}
    </div>
  );
}
