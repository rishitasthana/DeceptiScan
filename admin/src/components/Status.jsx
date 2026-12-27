import React from "react";

/** Loading, error and empty states shared by the pages. */
export default function Status({ loading, error, empty, onRetry }) {
  if (loading) {
    return <div className="flex-center" style={{ padding: 40 }}><div className="spinner" /></div>;
  }
  if (error) {
    return (
      <div className="flex-center" role="alert" style={{ padding: 40, flexDirection: "column", gap: 12 }}>
        <p style={{ color: "var(--critical)" }}>{error}</p>
        {onRetry && <button className="btn" onClick={onRetry}>Try again</button>}
      </div>
    );
  }
  return empty ? <div className="flex-center text-muted" style={{ padding: 40 }}><p>{empty}</p></div> : null;
}
