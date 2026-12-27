import React from "react";
import { NavLink } from "react-router-dom";

const NAV_ITEMS = [
  { 
    path: "/", 
    label: "Overview", 
    icon: <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><rect x="3" y="3" width="18" height="18" rx="2" ry="2"></rect><line x1="3" y1="9" x2="21" y2="9"></line><line x1="9" y1="21" x2="9" y2="9"></line></svg>
  },
  { 
    path: "/history", 
    label: "Scan History", 
    icon: <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><circle cx="12" cy="12" r="10"></circle><polyline points="12 6 12 12 16 14"></polyline></svg>
  },
  { 
    path: "/flags", 
    label: "Flag Queue", 
    icon: <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M4 15s1-1 4-1 5 2 8 2 4-1 4-1V3s-1 1-4 1-5-2-8-2-4 1-4 1z"></path><line x1="4" y1="22" x2="4" y2="15"></line></svg>
  },
  { 
    path: "/metrics", 
    label: "Model Metrics", 
    icon: <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><polyline points="22 12 18 12 15 21 9 3 6 12 2 12"></polyline></svg>
  },
];

export default function Sidebar({ pendingReports }) {
  return (
    <aside style={{
      width: "var(--sidebar-w)",
      background: "var(--bg-card)",
      borderRadius: "var(--radius-lg)",
      display: "flex",
      flexDirection: "column",
      padding: "24px 20px",
      flexShrink: 0,
    }}>
      {/* Logo */}
      <div style={{ display: "flex", alignItems: "center", gap: 12, marginBottom: 40, padding: "0 8px" }}>
        <div style={{
          width: 36, height: 36,
          background: "linear-gradient(135deg, #333 0%, #111 100%)",
          borderRadius: "50%",
          display: "flex", alignItems: "center", justifyContent: "center",
          border: "2px solid #333"
        }}>
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" style={{ color: "var(--accent)" }}><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"></path></svg>
        </div>
        <span style={{ fontSize: 16, fontWeight: 700, letterSpacing: 0.5, color: "var(--text-primary)" }}>DeceptiScan</span>
      </div>

      {/* Navigation */}
      <div style={{ fontSize: 11, color: "var(--text-muted)", textTransform: "uppercase", letterSpacing: 1, marginBottom: 12, padding: "0 8px", fontWeight: 600 }}>
        Dashboard
      </div>
      
      <nav style={{ flex: 1, display: "flex", flexDirection: "column", gap: 6 }}>
        {NAV_ITEMS.map((item) => (
          <NavLink
            key={item.path}
            to={item.path}
            end={item.path === "/"}
            style={({ isActive }) => ({
              display: "flex",
              alignItems: "center",
              gap: 12,
              padding: "12px 16px",
              borderRadius: "var(--radius-md)",
              fontSize: 14,
              fontWeight: 500,
              textDecoration: "none",
              color: isActive ? "var(--text-primary)" : "var(--text-secondary)",
              background: isActive ? "var(--bg-active)" : "transparent",
              transition: "all 0.2s",
            })}
          >
            {({ isActive }) => (
              <>
                <span style={{ 
                  display: "flex", alignItems: "center", justifyContent: "center",
                  opacity: isActive ? 1 : 0.6 
                }}>
                  {item.icon}
                </span>
                <span style={{ flex: 1 }}>{item.label}</span>
                {item.path === "/flags" && pendingReports > 0 && (
                  <span style={{
                    background: isActive ? "var(--accent-transparent)" : "var(--bg-active)",
                    color: isActive ? "var(--accent)" : "var(--text-muted)",
                    padding: "2px 8px",
                    borderRadius: 12,
                    fontSize: 11,
                    fontWeight: 600,
                  }}>
                    {pendingReports}
                  </span>
                )}
              </>
            )}
          </NavLink>
        ))}
      </nav>
    </aside>
  );
}
