"use client";

import { type ReactNode, useEffect, useRef, useState } from "react";
import { AuthGate } from "@/components/auth-gate";
import { DatabaseSettings } from "@/components/database-settings";

type Neighbor = { address: string; mac: string; identity?: string; version?: string; board?: string; platform?: string };
type Profile = { host: string; port: number; username: string; password: string; ca: string };
type Saved = Pick<Profile, "host" | "port" | "username">;
type Snapshot = Record<string, Record<string, unknown> | Record<string, unknown>[]>;
declare global {
  interface Window {
    desktopRouters?: {
      list(): Promise<Saved[]>;
      load(index: number): Promise<Profile | null>;
      save(profile: Profile): Promise<void>;
    };
  }
}

export function RouterConnection({ children }: { children: ReactNode }) {
  const [form, setForm] = useState<Profile>({ host: "", port: 443, username: "", password: "", ca: "" });
  const [remember, setRemember] = useState(false);
  const [saved, setSaved] = useState<Saved[]>([]);
  const [routers, setRouters] = useState<Neighbor[]>([]);
  const [warning, setWarning] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [finding, setFinding] = useState(false);
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [demo, setDemo] = useState(false);
  const [settings, setSettings] = useState(false);
  const discovery = useRef<AbortController | null>(null);

  async function refresh() {
    if (discovery.current) return;
    const controller = new AbortController();
    discovery.current = controller;
    setFinding(true);
    try {
      const response = await fetch("/api/desktop/neighbors", { signal: controller.signal });
      if (!response.ok) throw new Error("Discovery unavailable");
      const body = await response.json();
      setRouters(body.routers);
      setWarning(body.warning ?? "");
    } catch {
      if (!controller.signal.aborted) setWarning("Discovery unavailable. Enter an address manually.");
    } finally {
      if (discovery.current === controller) {
        discovery.current = null;
        setFinding(false);
      }
    }
  }

  useEffect(() => {
    const start = setTimeout(() => {
      void refresh();
      void window.desktopRouters?.list().then(setSaved).catch(() => setMessage("Secure storage unavailable."));
    }, 0);
    const timer = setInterval(() => { if (!demo) void refresh(); }, 15000);
    return () => {
      clearTimeout(start);
      clearInterval(timer);
      discovery.current?.abort();
      discovery.current = null;
    };
  }, [demo]);

  const set = <K extends keyof Profile>(key: K, value: Profile[K]) => {
    setForm((current) => ({ ...current, [key]: value }));
    setSnapshot(null);
  };

  async function connect(save: boolean) {
    setSnapshot(null);
    setBusy(true);
    setMessage("Connecting over HTTPS…");
    try {
      const profile = { ...form, host: form.host.trim() };
      const response = await fetch("/api/desktop/connect", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(profile),
      });
      const body = await response.json();
      if (!response.ok) throw new Error(typeof body.detail === "string" ? body.detail : "Check the address, port and username.");
      setSnapshot(body);
      setMessage(body.servers.length ? "Connected. Router data is read-only." : "Connected. No HotSpot servers were found.");
      if (save && remember) {
        if (!window.desktopRouters) throw new Error("Connected, but secure storage is unavailable.");
        await window.desktopRouters.save(profile);
        setSaved(await window.desktopRouters.list());
      }
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Connection failed.");
    } finally {
      setBusy(false);
      if (save) setForm((current) => ({ ...current, password: "" }));
    }
  }

  if (settings) return <DatabaseSettings close={() => setSettings(false)} />;
  const settingsButton = <button className="button" disabled={busy} onClick={() => {
    setForm((current) => ({...current, password: ""}));
    setSettings(true);
  }}>Settings → Database &amp; Backup</button>;
  if (demo) return <>{settingsButton}<button className="button" onClick={() => setDemo(false)}>Leave Demo Mode</button><AuthGate>{children}</AuthGate></>;
  return (
    <main className="auth-gate">
      <section className="auth-card" style={{ maxWidth: "64rem", width: "100%" }}>
        <h1>Router Connection</h1>
        {settingsButton}
        <p>Neighbors are unverified. Connect uses IP-based HTTPS REST.</p>
        <h2>Discovered Routers</h2>
        <button className="button" disabled={finding} onClick={() => void refresh()}>Refresh</button>
        {finding && <p>Listening for neighbors…</p>}
        {warning && <p role="status">{warning}</p>}
        <ul>{routers.map((device) => <li key={device.mac}>
          <button type="button" disabled={busy} onClick={() => set("host", device.address)}>
            {[device.identity, device.address, device.mac, device.version, device.board, device.platform].filter(Boolean).join(" · ")}
          </button>
        </li>)}</ul>
        <h2>Saved Routers</h2>
        <ul>{saved.map((profile, index) => <li key={JSON.stringify(profile)}>
          <button disabled={busy} onClick={() => void window.desktopRouters?.load(index).then((value) => {
            if (value) { setForm(value); setSnapshot(null); setRemember(true); }
          }).catch(() => setMessage("Could not unlock saved credentials."))}>
            {profile.username}@{profile.host}:{profile.port}
          </button>
        </li>)}</ul>
        <form onSubmit={(event) => { event.preventDefault(); void connect(true); }}>
          <fieldset disabled={busy}>
            <label>Connect To <input required value={form.host} onChange={(e) => set("host", e.target.value)} /></label>
            <label>Username <input required value={form.username} onChange={(e) => set("username", e.target.value)} /></label>
            <label>Password <input type="password" value={form.password} onChange={(e) => set("password", e.target.value)} /></label>
            <label>HTTPS Port <input type="number" min={1} max={65535} value={form.port} onChange={(e) => set("port", Number(e.target.value))} /></label>
            <label><input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} /> Remember Credentials</label>
            <details><summary>Advanced TLS Settings</summary>
              <p>Import a trusted router CA in PEM format. Hostname verification remains enabled.</p>
              <input aria-label="Router CA certificate" type="file" accept=".pem,.crt" onChange={(e) => {
                const file = e.target.files?.[0];
                if (!file) return;
                if (file.size > 65536) { setMessage("CA file exceeds 64 KiB."); return; }
                void file.text().then((pem) => set("ca", pem)).catch(() => setMessage("Could not read the CA file."));
              }} />
              {form.ca && <button type="button" onClick={() => set("ca", "")}>Remove imported CA</button>}
            </details>
            <button type="button" disabled={!form.host || !form.username} onClick={() => void connect(false)}>Test Connection</button>
            <button type="submit">Connect</button>
          </fieldset>
        </form>
        {message && <p role="status">{message}</p>}
        {snapshot && <article aria-label="Router information">
          {Object.entries(snapshot).map(([name, value]) => <section key={name}>
            <h2>{name}</h2>
            <pre style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{JSON.stringify(value, null, 2)}</pre>
          </section>)}
        </article>}
        <button className="button" disabled={busy} onClick={() => {
          setForm((current) => ({ ...current, password: "" }));
          setSnapshot(null);
          setDemo(true);
        }}>Explicit Demo Mode</button>
      </section>
    </main>
  );
}
