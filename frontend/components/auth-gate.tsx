"use client";

import { FormEvent, type ReactNode, useEffect, useState } from "react";

import { tr as t } from "@/lib/locale";
import { AppShell } from "@/components/app-shell";
import { ApiError, getSession, login, logout } from "@/services/api";

type AuthState = "loading" | "authenticated" | "anonymous";

export function AuthGate({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AuthState>("loading");
  const [username, setUsername] = useState("admin");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    const unauthorized = () => setState("anonymous");
    window.addEventListener("auth:unauthorized", unauthorized);
    void getSession(controller.signal)
      .then((session) => setState(session.authenticated ? "authenticated" : "anonymous"))
      .catch((sessionError) => {
        if (!(sessionError instanceof DOMException && sessionError.name === "AbortError")) {
          setState("anonymous");
        }
      });
    return () => {
      controller.abort();
      window.removeEventListener("auth:unauthorized", unauthorized);
    };
  }, []);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(username, password);
      setPassword("");
      setState("authenticated");
    } catch (loginError) {
      setPassword("");
      setError(loginError instanceof ApiError ? loginError.message : "Sign in failed. Try again.");
    } finally {
      setBusy(false);
    }
  }

  async function signOut() {
    try {
      await logout();
    } finally {
      setState("anonymous");
    }
  }

  if (state === "loading") {
    return <div className="auth-gate"><p role="status">{t("Restoring secure session…")}</p></div>;
  }

  if (state === "anonymous") {
    return (
      <div className="auth-gate">
        <form className="auth-card" onSubmit={submit}>
          <p className="eyebrow">MikroTik HotSpot Manager</p>
          <h1>Administrator sign in</h1>
          <p>Sign in to continue to the Dashboard and Users workspace.</p>
          <label htmlFor="admin-username">Username</label>
          <input id="admin-username" autoComplete="username" value={username} onChange={(event) => setUsername(event.target.value)} required />
          <label htmlFor="admin-password">Password</label>
          <input id="admin-password" type="password" autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} required />
          {error && <p className="form-error" role="alert">{error}</p>}
          <button className="button button-primary" type="submit" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
        </form>
      </div>
    );
  }

  if (process.env.NEXT_PUBLIC_DESKTOP === "1") return <>{children}</>;
  return <AppShell onLogout={signOut}>{children}</AppShell>;
}
