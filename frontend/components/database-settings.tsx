"use client";

import { date, num, tr as t } from "@/lib/locale";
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
      setMessage(error instanceof Error && /password|damaged|archive/i.test(error.message) ? t("Check the archive, password and version.") : t("Check free space, permissions and database integrity."));
    } finally {
      setBusy(false);
      if (action === "backup" || action === "restore") setPassword("");
    }
  }

  useEffect(() => {
    const timer = setTimeout(() => { void run("info"); }, 0);
    return () => clearTimeout(timer);
  }, []);

  return <div className="backup"><section className="auth-card" style={{ maxWidth: "56rem", width: "100%" }}>
    <button className="button" disabled={busy} onClick={close}>{t("Back")}</button>
    <h1>{t("Database & Backup")}</h1>
    <p>{t("Includes demo data and portable router profiles. No router passwords or real usage history.")}</p>
    {info && <dl>
      <dt>{t("Database location")}</dt><dd style={{ overflowWrap: "anywhere" }}>{info.database}</dd>
      <dt>{t("Size (including WAL)")}</dt><dd>{num(info.size)} {t("bytes")}</dd>
      <dt>{t("Schema version")}</dt><dd>{info.schema}</dd>
      <dt>{t("Last successful backup")}</dt><dd>{info.lastBackup ? date(info.lastBackup) : t("None")}</dd>
    </dl>}
    <fieldset disabled={busy}>
      <button onClick={() => void run("folder")}>{t("Open Database Folder")}</button>
      <label>{t("Archive password (optional, for manual backup or restore)")}
        <input type="password" autoComplete="new-password" value={password}
          onChange={(event) => setPassword(event.target.value)} />
      </label>
      <button onClick={() => void run("backup", password)}>{t("Back Up…")}</button>
      <button onClick={() => void run("restore", password)}>{t("Restore…")}</button>
    </fieldset>
    {info && <form onSubmit={(event) => {
      event.preventDefault();
      void run("configure", {frequency: info.frequency, retention: info.retention});
    }}>
      <fieldset disabled={busy}>
        <legend>{t("Automatic backups (while running, unencrypted)")}</legend>
        <label>Schedule <select value={info.frequency} onChange={(event) => setInfo({...info, frequency: event.target.value})}>
          <option value="off">{t("Off")}</option><option value="daily">{t("Daily")}</option>
          <option value="weekly">{t("Weekly")}</option><option value="monthly">{t("Every 30 days")}</option>
        </select></label>
        <label>Keep automatic backups <input type="number" min={1} max={365} required
          value={info.retention} onChange={(event) => setInfo({...info, retention: Number(event.target.value)})} /></label>
        <p style={{ overflowWrap: "anywhere" }}>{info.destination}</p>
        <button type="button" onClick={() => void run("destination")}>{t("Choose Destination…")}</button>
        <button type="submit">{t("Save Schedule")}</button>
      </fieldset>
    </form>}
    {busy && <p role="status">{t("Working…")}</p>}
    {message && <p role="alert">{t(message)}</p>}
  </section></div>;
}
