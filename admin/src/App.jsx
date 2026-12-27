/**
 * Root App component with sign-in, routing and layout.
 */

import React, { useEffect, useState } from "react";
import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import TopNav from "./components/TopNav";
import Sidebar from "./components/Sidebar";
import SignIn from "./components/SignIn";
import Dashboard from "./pages/Dashboard";
import DomainDetail from "./pages/DomainDetail";
import ScanHistory from "./pages/ScanHistory";
import FlagQueue from "./pages/FlagQueue";
import ModelMetrics from "./pages/ModelMetrics";
import { adminKey, api, SIGNED_OUT_EVENT } from "./api/client";
import { useApi } from "./hooks/useApi";

function Layout() {
  const { data, refetch } = useApi(() => api.getOverview(7));
  const overview = data?.data;

  return (
    <div className="app-layout">
      <Sidebar pendingReports={overview?.pending_reports || 0} />
      <div style={{ flex: 1, display: "flex", flexDirection: "column", minWidth: 0 }}>
        <TopNav alerts={overview?.recent_alerts || []} />
        <main className="main-content">
          <Routes>
            <Route path="/" element={<Dashboard />} />
            <Route path="/history" element={<ScanHistory />} />
            <Route path="/domains/:domain" element={<DomainDetail />} />
            <Route path="/flags" element={<FlagQueue onReviewed={refetch} />} />
            <Route path="/metrics" element={<ModelMetrics />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </main>
      </div>
    </div>
  );
}

export default function App() {
  const [signedIn, setSignedIn] = useState(!!adminKey.get());

  useEffect(() => {
    const onSignedOut = () => setSignedIn(false);
    window.addEventListener(SIGNED_OUT_EVENT, onSignedOut);
    return () => window.removeEventListener(SIGNED_OUT_EVENT, onSignedOut);
  }, []);

  if (!signedIn) return <SignIn onSignedIn={() => setSignedIn(true)} />;
  return <BrowserRouter><Layout /></BrowserRouter>;
}
