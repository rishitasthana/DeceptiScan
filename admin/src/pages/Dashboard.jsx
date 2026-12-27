import React, { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../api/client";
import RiskBadge from "../components/RiskBadge";
import Status from "../components/Status";
import { useApi } from "../hooks/useApi";
import { humanize, LEVEL_COLOR } from "../utils";

const PERIODS = [7, 30, 90];
const TOOLTIP = {
  contentStyle: { background: "var(--bg-card)", border: "1px solid var(--border)", borderRadius: 8 },
  itemStyle: { color: "var(--text-primary)" },
  cursor: { fill: "var(--bg-hover)" },
};

function Stat({ label, value, children }) {
  return (
    <div className="bento-card">
      <div className="text-secondary" style={{ fontSize: 13 }}>{label}</div>
      <div style={{ display: "flex", alignItems: "baseline", gap: 12 }}>
        <span style={{ fontSize: 32, fontWeight: 700 }}>{value}</span>
        {children}
      </div>
    </div>
  );
}

export default function Dashboard() {
  const navigate = useNavigate();
  const [days, setDays] = useState(7);
  const { data, loading, error, refetch } = useApi(() => api.getOverview(days), [days]);
  const o = data?.data;

  if (!o) return <div className="page-container"><Status loading={loading} error={error} onRetry={refetch} /></div>;

  const levels = Object.entries(o.risk_levels).map(([name, count]) => ({ name, count }));
  const change = o.scan_change_pct;
  const mostCommon = Math.max(1, ...o.top_patterns.map((p) => p.count));

  return (
    <div className="page-container" style={{ display: "flex", flexDirection: "column", gap: 16 }}>
      <div className="flex-between">
        <h1 style={{ fontSize: 24 }}>Overview</h1>
        <select
          className="field" aria-label="Period" value={days}
          onChange={(e) => setDays(Number(e.target.value))}
        >
          {PERIODS.map((d) => <option key={d} value={d}>Last {d} days</option>)}
        </select>
      </div>
      {error && <Status error={error} onRetry={refetch} />}

      <div className="card-grid">
        <Stat label="Scans" value={o.total_scans}>
          {change != null && (
            <span className="badge badge-outline">{change > 0 ? "+" : ""}{change}% vs previous period</span>
          )}
        </Stat>
        <Stat label="Domains" value={o.unique_domains} />
        <Stat label="Average risk" value={o.average_risk ?? "—"}>
          {o.average_risk != null && <span className="text-muted">out of 10</span>}
        </Stat>
        <Stat label="Reports to review" value={o.pending_reports}>
          {o.pending_reports > 0 && <Link to="/flags" style={{ color: "var(--accent)" }}>Review →</Link>}
        </Stat>
      </div>

      <div className="split-grid">
        <div className="bento-card">
          <h2 className="card-title">Scans per day</h2>
          <ResponsiveContainer width="100%" height={220}>
            <BarChart data={o.daily_scans}>
              <CartesianGrid stroke="var(--border)" vertical={false} />
              <XAxis dataKey="date" tickFormatter={(d) => d.slice(5)} tick={{ fill: "var(--text-secondary)", fontSize: 11 }} />
              <YAxis allowDecimals={false} width={32} tick={{ fill: "var(--text-secondary)", fontSize: 11 }} />
              <Tooltip {...TOOLTIP} />
              <Bar dataKey="count" name="Scans" fill="var(--accent)" radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>

        <div className="bento-card">
          <h2 className="card-title">Risk levels</h2>
          {o.total_scans === 0 ? <Status empty="No scans in this period." /> : (
            <>
              <ResponsiveContainer width="100%" height={160}>
                <PieChart>
                  <Pie data={levels} dataKey="count" nameKey="name" innerRadius={45} outerRadius={70} stroke="none">
                    {levels.map((l) => <Cell key={l.name} fill={LEVEL_COLOR[l.name]} />)}
                  </Pie>
                  <Tooltip {...TOOLTIP} />
                </PieChart>
              </ResponsiveContainer>
              <div style={{ display: "flex", justifyContent: "space-between", marginTop: 12 }}>
                {levels.map((l) => (
                  <div key={l.name} style={{ textAlign: "center", fontSize: 12 }}>
                    <span style={{ color: LEVEL_COLOR[l.name] }}>●</span> {humanize(l.name)}
                    <div style={{ fontWeight: 600 }}>{l.count}</div>
                  </div>
                ))}
              </div>
            </>
          )}
        </div>
      </div>

      <div className="split-grid">
        <div className="bento-card">
          <h2 className="card-title">Most common patterns</h2>
          {o.top_patterns.length === 0 && <Status empty="No dark patterns found in this period." />}
          {o.top_patterns.map((p) => (
            <div key={p.label} style={{ marginBottom: 12 }}>
              <div className="flex-between" style={{ fontSize: 13, marginBottom: 4 }}>
                <span>{humanize(p.label)}</span>
                <span className="text-muted">{p.count} scan{p.count === 1 ? "" : "s"}</span>
              </div>
              <div style={{ background: "var(--bg-input)", borderRadius: 4, height: 6 }}>
                <div style={{ width: `${(p.count / mostCommon) * 100}%`, height: 6, borderRadius: 4, background: "var(--accent)" }} />
              </div>
            </div>
          ))}
        </div>

        <div className="bento-card">
          <h2 className="card-title">Recent high-risk scans</h2>
          {o.recent_alerts.length === 0 && <Status empty="None in this period." />}
          {o.recent_alerts.map((a) => (
            <Link key={a.scan_id} to={`/domains/${encodeURIComponent(a.domain)}`} className="flex-between row-link">
              <span style={{ overflowWrap: "anywhere" }}>{a.domain}</span>
              <RiskBadge level={a.level} score={a.score} />
            </Link>
          ))}
          <button className="btn" style={{ marginTop: 16 }} onClick={() => navigate("/history")}>All domains</button>
        </div>
      </div>
    </div>
  );
}
