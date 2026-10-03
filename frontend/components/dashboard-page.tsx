"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";

import { LoadingPanel, StatePanel } from "@/components/state-panel";
import { UsersTable } from "@/components/users-table";
import { formatBytes } from "@/lib/format";
import { getDashboard } from "@/services/api";
import type { DashboardResponse } from "@/types/user";

const summaryCards = (data: DashboardResponse) => [
  { label: "Total users", value: data.total_users.toLocaleString(), detail: "Configured hotspot accounts" },
  { label: "Online now", value: data.online_users.toLocaleString(), detail: "Currently connected" },
  {
    label: "Traffic today",
    value: formatBytes(data.traffic_today_bytes),
    detail: data.traffic_today_complete ? "Combined upload and download" : "Daily traffic is incomplete",
  },
  { label: "All-time traffic", value: formatBytes(data.total_traffic_bytes), detail: "Across all managed users" },
];

const configuredPollInterval = Number(process.env.NEXT_PUBLIC_DASHBOARD_POLL_INTERVAL_MS);
export const DEFAULT_DASHBOARD_POLL_INTERVAL_MS = configuredPollInterval > 0
  ? configuredPollInterval
  : 15_000;

interface DashboardPageProps {
  pollIntervalMs?: number;
}

export function DashboardPage({ pollIntervalMs = DEFAULT_DASHBOARD_POLL_INTERVAL_MS }: DashboardPageProps) {
  const [data, setData] = useState<DashboardResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [refreshError, setRefreshError] = useState(false);
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null);
  const mountedRef = useRef(false);
  const hasDataRef = useRef(false);
  const inFlightRef = useRef(false);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const controllerRef = useRef<AbortController | null>(null);

  const loadDashboard = useCallback(async () => {
    if (inFlightRef.current) return;
    inFlightRef.current = true;
    if (hasDataRef.current) setRefreshing(true);
    else setLoading(true);
    setRefreshError(false);
    const controller = new AbortController();
    controllerRef.current = controller;
    try {
      const response = await getDashboard(controller.signal);
      if (!mountedRef.current) return;
      hasDataRef.current = true;
      setData(response);
      setError(false);
      setLastUpdated(new Date());
    } catch (loadError) {
      if (!mountedRef.current || (loadError instanceof DOMException && loadError.name === "AbortError")) return;
      if (hasDataRef.current) setRefreshError(true);
      else setError(true);
    } finally {
      if (controllerRef.current !== controller) return;
      inFlightRef.current = false;
      controllerRef.current = null;
      if (mountedRef.current) {
        setLoading(false);
        setRefreshing(false);
        timerRef.current = setTimeout(() => void loadDashboard(), pollIntervalMs);
      }
    }
  }, [pollIntervalMs]);

  useEffect(() => {
    mountedRef.current = true;
    controllerRef.current?.abort();
    inFlightRef.current = false;
    void loadDashboard();
    return () => {
      mountedRef.current = false;
      if (timerRef.current) clearTimeout(timerRef.current);
      controllerRef.current?.abort();
    };
  }, [loadDashboard]);

  const refreshNow = useCallback(() => {
    if (timerRef.current) clearTimeout(timerRef.current);
    timerRef.current = null;
    void loadDashboard();
  }, [loadDashboard]);

  return (
    <div className="page-stack">
      <header className="page-header">
        <div>
          <p className="eyebrow">Network overview</p>
          <h1>Dashboard</h1>
          <p>Monitor hotspot accounts, sessions, and traffic from one operational view.</p>
        </div>
        <div className="inline-actions">
          {lastUpdated && <span className="secondary-text" role="status">Last updated {lastUpdated.toLocaleTimeString()}</span>}
          <button className="button button-secondary" onClick={refreshNow} disabled={loading || refreshing}>
            {refreshing ? "Refreshing…" : "Refresh"}
          </button>
          <Link className="button button-primary" href="/users">Manage users</Link>
        </div>
      </header>

      {loading && <LoadingPanel label="Loading dashboard" />}

      {!loading && error && (
        <StatePanel
          title="Could not load the dashboard"
          description="The management API is unavailable. Check the backend connection and try again."
          tone="error"
          action={<button className="button button-secondary" onClick={refreshNow}>Retry</button>}
        />
      )}

      {!loading && data && (
        <>
          {refreshError && <p className="form-error" role="alert">Dashboard refresh failed. Showing the latest available data.</p>}
          <section className="summary-grid" aria-label="Dashboard summary">
            {summaryCards(data).map((card) => (
              <article className="summary-card" key={card.label}>
                <span>{card.label}</span>
                <strong>{card.value}</strong>
                <p>{card.detail}</p>
              </article>
            ))}
          </section>

          <section className="content-section">
            <div className="section-heading">
              <div>
                <p className="eyebrow">Live activity</p>
                <h2>Hotspot users</h2>
              </div>
              <Link href="/users" className="text-link">View all users</Link>
            </div>

            {data.users.length ? (
              <UsersTable users={data.users} />
            ) : (
              <StatePanel
                title="No hotspot users yet"
                description="Create the first account to begin tracking connections and traffic."
                action={<Link className="button button-primary" href="/users">Add your first user</Link>}
              />
            )}
          </section>
        </>
      )}
    </div>
  );
}
