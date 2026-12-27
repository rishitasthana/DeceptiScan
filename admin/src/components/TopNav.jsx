import React, { useState, useRef, useEffect } from "react";
import { Link, useNavigate } from "react-router-dom";
import { adminKey } from "../api/client";

export default function TopNav({ alerts }) {
  const navigate = useNavigate();
  const [query, setQuery] = useState("");
  const [showNotifs, setShowNotifs] = useState(false);
  
  const notifRef = useRef();

  useEffect(() => {
    function handleClickOutside(e) {
      if (notifRef.current && !notifRef.current.contains(e.target)) setShowNotifs(false);
    }
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);
  return (
    <header style={{
      height: "var(--nav-h)",
      display: "flex",
      alignItems: "center",
      justifyContent: "space-between",
      padding: "0 8px",
      flexShrink: 0,
    }}>
      {/* Search Bar */}
      <form role="search" onSubmit={(e) => { e.preventDefault(); navigate(`/history?q=${encodeURIComponent(query.trim())}`); }} style={{
        background: "var(--bg-card)",
        borderRadius: "var(--radius-lg)",
        padding: "12px 20px",
        display: "flex",
        alignItems: "center",
        gap: 12,
        width: 320,
      }}>
        <span style={{ color: "var(--text-muted)", display: "flex", alignItems: "center" }}>
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><circle cx="11" cy="11" r="8"></circle><line x1="21" y1="21" x2="16.65" y2="16.65"></line></svg>
        </span>
        <input 
          type="text" 
          placeholder="Search domains…"
          aria-label="Search domains"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          style={{
            background: "transparent",
            border: "none",
            outline: "none",
            color: "var(--text-primary)",
            fontSize: 14,
            width: "100%"
          }}
        />
      </form>

      {/* Right Actions */}
      <div style={{ display: "flex", alignItems: "center", gap: 16 }}>
        {/* Notifications */}
        <div style={{ position: "relative" }} ref={notifRef}>
          <button 
            aria-label={`High-risk alerts: ${alerts.length}`}
            onClick={() => { setShowNotifs(!showNotifs); }}
            style={{
              width: 44, height: 44, borderRadius: "50%",
              background: showNotifs ? "var(--bg-hover)" : "var(--bg-card)", color: "var(--text-secondary)",
              display: "flex", alignItems: "center", justifyContent: "center",
              fontSize: 16, cursor: "pointer", transition: "all 0.2s"
            }}
            onMouseOver={(e) => { e.currentTarget.style.color = "var(--text-primary)"; e.currentTarget.style.background = "var(--bg-hover)"; }}
            onMouseOut={(e) => { if(!showNotifs) { e.currentTarget.style.color = "var(--text-secondary)"; e.currentTarget.style.background = "var(--bg-card)"; } }}
          >
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9"></path><path d="M13.73 21a2 2 0 0 1-3.46 0"></path></svg>
            {alerts.length > 0 && <span style={{ position: "absolute", top: 8, right: 10, width: 8, height: 8, background: "var(--critical)", borderRadius: "50%" }}></span>}
          </button>
          
          {showNotifs && (
            <div style={{
              position: "absolute", top: 56, right: 0, width: 320,
              background: "var(--bg-card)", border: "1px solid var(--border)",
              borderRadius: "var(--radius-md)", boxShadow: "0 10px 30px rgba(0,0,0,0.5)",
              zIndex: 100, overflow: "hidden"
            }}>
              <div style={{ padding: "16px 20px", borderBottom: "1px solid var(--border)", fontWeight: 600 }}>High-risk scans, last 7 days</div>
              {alerts.length === 0 && <div className="text-muted" style={{ padding: "12px 20px" }}>None.</div>}
              {alerts.map((a) => (
                <Link key={a.scan_id} to={`/domains/${encodeURIComponent(a.domain)}`} onClick={() => setShowNotifs(false)} className="row-link" style={{ display: "block", padding: "12px 20px" }}>
                  <div style={{ fontWeight: 500, overflowWrap: "anywhere" }}>{a.domain}</div>
                  <div className="text-secondary" style={{ fontSize: 12 }}>Risk {a.score}/10, {new Date(a.scanned_at).toLocaleString()}</div>
                </Link>
              ))}
            </div>
          )}
        </div>
        
        <button className="btn" onClick={adminKey.clear}>Sign out</button>
      </div>
    </header>
  );
}
