"use client";

import { tr as t, locale } from "@/lib/locale";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";

import { LoadingPanel, StatePanel } from "@/components/state-panel";
import { UsersTable } from "@/components/users-table";
import { formatBytes } from "@/lib/format";
import { getDashboard } from "@/services/api";
import type { DashboardResponse } from "@/types/user";

const summaryCards = (data: DashboardResponse) => [
  { label: t("Total users"), value: data.total_users.toLocaleString(locale()), detail: t("Configured hotspot accounts") },
  { label: t("Online now"), value: data.online_users.toLocaleString(locale()), detail: t("Currently connected") },
  {
    label: t("Traffic today"),
    value: formatBytes(data.traffic_today_bytes),
    detail: data.traffic_today_complete ? t("Combined upload and download") : t("Daily traffic is incomplete"),
  },
  { label: t("All-time traffic"), value: formatBytes(data.total_traffic_bytes), detail: t("Across all managed users") },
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
          <p className="eyebrow">{t("Network overview")}</p>
          <h1>{t("Dashboard")}</h1>
          <p>{t("Monitor hotspot accounts, sessions, and traffic from one operational view.")}</p>
        </div>
        <div className="inline-actions">
          {lastUpdated && <span className="secondary-text" role="status">{t("Last updated")} {lastUpdated.toLocaleTimeString(locale())}</span>}
          <button className="button button-secondary" onClick={refreshNow} disabled={loading || refreshing}>
            {refreshing ? t("Refreshing…") : t("Refresh")}
          </button>
          <Link className="button button-primary" href="/users">{t("Manage users")}</Link>
        </div>
      </header>

      {loading && <LoadingPanel label={t("Loading dashboard")} />}

      {!loading && error && (
        <StatePanel
          title={t("Could not load the dashboard")}
          description={t("The management API is unavailable. Check the backend connection and try again.")}
          tone="error"
          action={<button className="button button-secondary" onClick={refreshNow}>{t("Retry")}</button>}
        />
      )}

      {!loading && data && (
        <>
          {refreshError && <p className="form-error" role="alert">{t("Dashboard refresh failed. Showing the latest available data.")}</p>}
          <section className="summary-grid" aria-label={t("Dashboard summary")}>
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
                <p className="eyebrow">{t("Live activity")}</p>
                <h2>{t("Hotspot users")}</h2>
              </div>
              <Link href="/users" className="text-link">{t("View all users")}</Link>
            </div>

            {data.users.length ? (
              <UsersTable users={data.users} />
            ) : (
              <StatePanel
                title={t("No hotspot users yet")}
                description={t("Create the first account to begin tracking connections and traffic.")}
                action={<Link className="button button-primary" href="/users">{t("Add your first user")}</Link>}
              />
            )}
          </section>
        </>
      )}
    </div>
  );
}
