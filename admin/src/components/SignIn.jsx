import React, { useState } from "react";
import { adminKey, api } from "../api/client";

/** Asks for the admin key and checks it against the backend. */
export default function SignIn({ onSignedIn }) {
  const [key, setKey] = useState("");
  const [error, setError] = useState("");
  const [checking, setChecking] = useState(false);

  async function handleSubmit(e) {
    e.preventDefault();
    setChecking(true);
    setError("");
    try {
      await api.checkKey(key.trim());
      adminKey.set(key.trim());
      onSignedIn();
    } catch (err) {
      setError(err.message);
    } finally {
      setChecking(false);
    }
  }

  return (
    <div className="flex-center" style={{ height: "100vh", padding: 16 }}>
      <form className="bento-card" onSubmit={handleSubmit} style={{ width: 380, gap: 16 }}>
        <h1 style={{ fontSize: 22 }}>DeceptiScan Admin</h1>
        <label htmlFor="admin-key" className="text-secondary">
          Admin key (ADMIN_API_KEY in backend/.env)
        </label>
        <input
          id="admin-key"
          className="field"
          type="password"
          autoComplete="current-password"
          value={key}
          onChange={(e) => setKey(e.target.value)}
          required
          autoFocus
        />
        {error && <p role="alert" style={{ color: "var(--critical)" }}>{error}</p>}
        <button className="btn btn-accent" type="submit" disabled={checking}>
          {checking ? "Checking…" : "Sign in"}
        </button>
      </form>
    </div>
  );
}
