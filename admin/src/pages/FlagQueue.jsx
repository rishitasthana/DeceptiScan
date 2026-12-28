import React, { useState } from "react";
import { api } from "../api/client";
import Pager from "../components/Pager";
import Status from "../components/Status";
import { useApi } from "../hooks/useApi";
import { humanize } from "../utils";

const STATUS_TABS = ["pending", "approved", "rejected", "all"];
const STATUS_BADGE = { approved: "badge-green", rejected: "badge-red" };
const PAGE_SIZE = 20;

export default function FlagQueue({ onReviewed }) {
  const [status, setStatus] = useState("pending");
  const [page, setPage] = useState(1);
  const [busyId, setBusyId] = useState(null);
  const [actionError, setActionError] = useState("");
  const { data, loading, error, refetch } = useApi(
    () => api.getCommunityReports(status, page, PAGE_SIZE), [status, page]
  );
  const reports = data?.data || [];

  async function review(id, action) {
    setBusyId(id);
    setActionError("");
    try {
      await action(id);
      // Step back when the last report on a later page has been handled.
      if (status === "pending" && reports.length === 1 && page > 1) setPage(page - 1);
      else await refetch();
      onReviewed?.();
    } catch (e) {
      setActionError(e.message);
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="page-container" style={{ display: "flex", flexDirection: "column", gap: 24 }}>
      <div className="flex-between">
        <div>
          <h1 style={{ fontSize: 24 }}>Flag Queue</h1>
          <p className="text-muted">Approved reports are shown as warnings to extension users</p>
        </div>
        <button className="btn" onClick={refetch}>Refresh</button>
      </div>

      <div className="bento-card" style={{ padding: 0 }}>
        <div className="flex-between" style={{ padding: "20px 24px" }}>
          <div style={{ display: "flex", gap: 8 }}>
            {STATUS_TABS.map((s) => (
              <button
                key={s} className={`btn ${status === s ? "btn-accent" : ""}`} aria-pressed={status === s}
                onClick={() => { setStatus(s); setPage(1); }}
              >
                {humanize(s)}
              </button>
            ))}
          </div>
          <span className="text-muted">{data?.total ?? 0} reports</span>
        </div>
        {actionError && (
          <p role="alert" style={{ color: "var(--critical)", padding: "0 24px 16px" }}>
            The review was not saved: {actionError}
          </p>
        )}

        <Status
          loading={loading && !data} error={error} onRetry={refetch}
          empty={!reports.length && `No ${status === "all" ? "" : `${status} `}reports.`}
        />

        {!error && reports.length > 0 && (
          <div style={{ overflowX: "auto" }}>
            <table className="data-table">
              <thead>
                <tr><th>Domain</th><th>Pattern</th><th>Description</th><th>Status</th><th>Submitted</th><th>Actions</th></tr>
              </thead>
              <tbody>
                {reports.map((r) => (
                  <tr key={r.id}>
                    <td style={{ fontWeight: 600 }}>{r.domain}</td>
                    <td>{humanize(r.pattern_type)}</td>
                    <td style={{ maxWidth: 320, overflowWrap: "anywhere" }}>{r.description}</td>
                    <td><span className={`badge ${STATUS_BADGE[r.status] || "badge-outline"}`}>{humanize(r.status)}</span></td>
                    <td>{new Date(r.created_at).toLocaleDateString()}</td>
                    <td>
                      {r.status === "pending" && (
                        <div style={{ display: "flex", gap: 8 }}>
                          <button className="btn btn-accent" disabled={!!busyId} onClick={() => review(r.id, api.approveReport)}>Approve</button>
                          <button className="btn btn-danger" disabled={!!busyId} onClick={() => review(r.id, api.rejectReport)}>Reject</button>
                        </div>
                      )}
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
