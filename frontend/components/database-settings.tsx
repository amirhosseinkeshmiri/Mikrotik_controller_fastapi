"use client";

import { useEffect, useState } from "react";

type Info = {
  database: string; size: number; schema: number; lastBackup?: string;
  destination: string; frequency: string; retention: number;
};

declare global {
  interface Window {
    desktopDatabase?: {
      run(action: string, value?: unknown): Promise<Info | string | undefined>;
    };
  }
}

export function DatabaseSettings({ close }: { close: () => void }) {
  const [info, setInfo] = useState<Info>();
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  async function run(action: string, value?: unknown) {
    setBusy(true);
    setMessage("");
    try {
      const api = window.desktopDatabase;
      if (!api) throw new Error("Open this page in the desktop application.");
      if (action !== "info") {
        const result = await api.run(action, value);
        if (typeof result === "string" && result) throw new Error(result);
      }
      const result = await api.run("info");
      if (result && typeof result !== "string") setInfo(result);
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Database operation failed.");
    } finally {
      setBusy(false);
      if (action === "backup" || action === "restore") setPassword("");
    }
  }

  useEffect(() => {
    const timer = setTimeout(() => { void run("info"); }, 0);
    return () => clearTimeout(timer);
  }, []);

  return <main className="auth-gate"><section className="auth-card" style={{ maxWidth: "56rem", width: "100%" }}>
    <button className="button" disabled={busy} onClick={close}>Back</button>
    <h1>Settings → Database &amp; Backup</h1>
    <p>Backups contain the demo database and portable router profiles. Router passwords are excluded.
      Real-router usage history is unavailable in this version.</p>
    {info && <dl>
      <dt>Database location</dt><dd style={{ overflowWrap: "anywhere" }}>{info.database}</dd>
      <dt>Size (including WAL)</dt><dd>{info.size.toLocaleString()} bytes</dd>
      <dt>Schema version</dt><dd>{info.schema}</dd>
      <dt>Last successful backup</dt><dd>{info.lastBackup ? new Date(info.lastBackup).toLocaleString() : "None"}</dd>
    </dl>}
    <fieldset disabled={busy}>
      <button onClick={() => void run("folder")}>Open Database Folder</button>
      <label>Archive password (optional, for manual backup or restore)
        <input type="password" autoComplete="new-password" value={password}
          onChange={(event) => setPassword(event.target.value)} />
      </label>
      <button onClick={() => void run("backup", password)}>Back Up…</button>
      <button onClick={() => void run("restore", password)}>Restore…</button>
    </fieldset>
    {info && <form onSubmit={(event) => {
      event.preventDefault();
      void run("configure", {frequency: info.frequency, retention: info.retention});
    }}>
      <fieldset disabled={busy}>
        <legend>Automatic backups (while running, unencrypted)</legend>
        <label>Schedule <select value={info.frequency} onChange={(event) => setInfo({...info, frequency: event.target.value})}>
          <option value="off">Off</option><option value="daily">Daily</option>
          <option value="weekly">Weekly</option><option value="monthly">Every 30 days</option>
        </select></label>
        <label>Keep automatic backups <input type="number" min={1} max={365} required
          value={info.retention} onChange={(event) => setInfo({...info, retention: Number(event.target.value)})} /></label>
        <p style={{ overflowWrap: "anywhere" }}>{info.destination}</p>
        <button type="button" onClick={() => void run("destination")}>Choose Destination…</button>
        <button type="submit">Save Schedule</button>
      </fieldset>
    </form>}
    {busy && <p role="status">Working…</p>}
    {message && <p role="alert">{message}</p>}
  </section></main>;
}
