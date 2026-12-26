"use client";

import { tr as t, locale } from "@/lib/locale";
import { useCallback, useEffect, useId, useRef, useState } from "react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { LoadingPanel, StatePanel } from "@/components/state-panel";
import { formatBytes, formatPercentage } from "@/lib/format";
import { useDialogFocus } from "@/lib/use-dialog-focus";
import {
  disconnectUser,
  getUsageHistory,
  getUser,
  resetUserUsage,
} from "@/services/api";
import type { HotspotUser, UsageHistoryResponse, UsagePoint, UsageRange } from "@/types/user";

interface UserDetailsDialogProps {
  username: string;
  onClose: () => void;
  onChanged: () => void;
}

type DetailAction = "disconnect" | "reset" | null;

function normalizeHistory(response: UsageHistoryResponse | UsagePoint[]): UsagePoint[] {
  if (Array.isArray(response)) return response;
  return response.points ?? response.history ?? response.data ?? [];
}

function chartLabel(timestamp: string, range: UsageRange): string {
  const date = new Date(timestamp);
  if (Number.isNaN(date.getTime())) return timestamp;
  return new Intl.DateTimeFormat(locale(), range === "today"
    ? { hour: "numeric", minute: "2-digit" }
    : { month: "short", day: "numeric" }).format(date);
}

export function UserDetailsDialog({ username, onClose, onChanged }: UserDetailsDialogProps) {
  const titleId = useId();
  const [user, setUser] = useState<HotspotUser | null>(null);
  const [range, setRange] = useState<UsageRange>("today");
  const [history, setHistory] = useState<UsagePoint[]>([]);
  const [loading, setLoading] = useState(true);
  const [historyLoading, setHistoryLoading] = useState(true);
  const [error, setError] = useState(false);
  const [historyError, setHistoryError] = useState(false);
  const [confirmAction, setConfirmAction] = useState<DetailAction>(null);
  const [actionBusy, setActionBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const userControllerRef = useRef<AbortController | null>(null);
  const historyControllerRef = useRef<AbortController | null>(null);
  const dialogRef = useDialogFocus(onClose, Boolean(confirmAction));

  const loadUser = useCallback(async () => {
    userControllerRef.current?.abort();
    const controller = new AbortController();
    userControllerRef.current = controller;
    setLoading(true);
    setError(false);
    try {
      const response = await getUser(username, controller.signal);
      if (controller.signal.aborted) return;
      setUser(response);
    } catch (loadError) {
      if (controller.signal.aborted || (loadError instanceof DOMException && loadError.name === "AbortError")) return;
      setError(true);
    } finally {
      if (!controller.signal.aborted) setLoading(false);
    }
  }, [username]);

  const loadHistory = useCallback(async () => {
    historyControllerRef.current?.abort();
    const controller = new AbortController();
    historyControllerRef.current = controller;
    setHistoryLoading(true);
    setHistoryError(false);
    try {
      const response = await getUsageHistory(username, range, controller.signal);
      if (controller.signal.aborted) return;
      setHistory(normalizeHistory(response));
    } catch (loadError) {
      if (controller.signal.aborted || (loadError instanceof DOMException && loadError.name === "AbortError")) return;
      setHistory([]);
      setHistoryError(true);
    } finally {
      if (!controller.signal.aborted) setHistoryLoading(false);
    }
  }, [range, username]);

  useEffect(() => {
    const timer = setTimeout(() => void loadUser(), 0);
    return () => {
      clearTimeout(timer);
      userControllerRef.current?.abort();
    };
  }, [loadUser]);

  useEffect(() => {
    const timer = setTimeout(() => void loadHistory(), 0);
    return () => {
      clearTimeout(timer);
      historyControllerRef.current?.abort();
    };
  }, [loadHistory]);

  async function runAction() {
    if (!confirmAction) return;
    setActionBusy(true);
    setActionError(null);
    try {
      if (confirmAction === "disconnect") await disconnectUser(username);
      else await resetUserUsage(username);
      setConfirmAction(null);
      await Promise.all([loadUser(), loadHistory()]);
      onChanged();
    } catch {
      setActionError(t("The action could not be completed. Check the backend connection and try again."));
      setConfirmAction(null);
    } finally {
      setActionBusy(false);
    }
  }

  const chartData = history.map((point) => ({
    ...point,
    label: chartLabel(point.sampled_at, range),
    Download: point.bytes_in,
    Upload: point.bytes_out,
  }));

  return (
    <div className="modal-backdrop" role="presentation">
      <section
        ref={dialogRef}
        className="modal-card details-card"
        role="dialog"
        aria-modal={confirmAction ? undefined : true}
        aria-hidden={confirmAction ? true : undefined}
        aria-labelledby={titleId}
      >
        <div className="modal-header">
          <div>
            <p className="eyebrow">{t("User activity")}</p>
            <h2 id={titleId}>{user ? `${user.display_name} ${t("details")}` : t("User details")}</h2>
          </div>
          <button className="icon-button" onClick={onClose} aria-label={t("Close dialog")} autoFocus>×</button>
        </div>

        {loading && <LoadingPanel label={t("Loading user details")} />}
        {!loading && error && (
          <StatePanel title={t("Could not load user details")} description={t("The user record is currently unavailable.")} tone="error" action={<button className="button button-secondary" onClick={() => void loadUser()}>{t("Retry")}</button>} />
        )}

        {!loading && user && (
          <div className="details-stack">
            <div className="details-hero">
              <div>
                <span className={`status-tag ${user.online ? "status-online" : "status-offline"}`}>{user.online ? t("Online") : t("Offline")}</span>
                {!user.active && <span className="status-tag status-disabled">{t("Disabled")}</span>}
                <p className="secondary-text">@{user.mikrotik_username}</p>
              </div>
              <div className="inline-actions">
                <button className="button button-secondary" onClick={() => setConfirmAction("disconnect")} disabled={!user.online}>{t("Disconnect session")}</button>
                <button className="button button-danger-outline" onClick={() => setConfirmAction("reset")}>{t("Reset usage")}</button>
              </div>
            </div>

            {actionError && <p className="form-error" role="alert">{actionError}</p>}

            <section className="detail-metrics" aria-label={t("User traffic summary")}>
              <div><span>{t("Used")}</span><strong>{formatBytes(user.total_bytes)}</strong></div>
              <div><span>{t("Remaining")}</span><strong>{formatBytes(user.remaining_bytes)}</strong></div>
              <div><span>{t("Usage")}</span><strong>{formatPercentage(user.usage_percentage)}</strong></div>
              <div><span>{t("Uptime")}</span><strong>{user.uptime || "—"}</strong></div>
            </section>

            <section className="details-section">
              <div className="section-heading compact"><div><p className="eyebrow">{t("Connections")}</p><h3>{t("Active devices")}</h3></div><span>{user.active_device_count} / {user.device_limit}</span></div>
              {user.active_devices?.length ? (
                <div className="device-grid">
                  {user.active_devices.map((device) => (
                    <article className="device-card" key={device.id}>
                      <span>{device.address ?? t("Address unavailable")}</span>
                      <strong>{device.mac_address ?? t("MAC unavailable")}</strong>
                      <small>{t("Uptime")} {device.uptime ?? "—"}</small>
                      <small>{formatBytes(device.bytes_in)} {t("down")} / {formatBytes(device.bytes_out)} {t("up")}</small>
                    </article>
                  ))}
                </div>
              ) : <p className="empty-inline">{t("No active devices are connected.")}</p>}
            </section>

            <section className="details-section">
              <div className="section-heading compact">
                <div><p className="eyebrow">{t("Traffic history")}</p><h3>{t("Usage over time")}</h3></div>
                <div className="segmented-control" aria-label={t("Usage history range")}>
                  {(["today", "7d", "30d"] as UsageRange[]).map((value) => (
                    <button key={value} className={range === value ? "active" : ""} onClick={() => {
                      setHistoryLoading(true);
                      setHistoryError(false);
                      setRange(value);
                    }} aria-pressed={range === value}>
                      {value === "today" ? t("Today") : value === "7d" ? t("Last 7 days") : t("Last 30 days")}
                    </button>
                  ))}
                </div>
              </div>

              {historyLoading ? <LoadingPanel label={t("Loading usage history")} /> : historyError ? (
                <StatePanel title={t("Usage history unavailable")} description={t("Traffic history could not be loaded for this range.")} tone="error" action={<button className="button button-secondary" onClick={() => void loadHistory()}>{t("Retry")}</button>} />
              ) : history.length ? (
                <div className="usage-chart" role="img" aria-label={`${user.display_name} ${t("traffic history chart")}`}>
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart data={chartData} margin={{ top: 16, right: 8, left: 0, bottom: 0 }}>
                      <defs>
                        <linearGradient id="downloadFill" x1="0" y1="0" x2="0" y2="1"><stop offset="5%" stopColor="#0f62fe" stopOpacity={0.28}/><stop offset="95%" stopColor="#0f62fe" stopOpacity={0}/></linearGradient>
                        <linearGradient id="uploadFill" x1="0" y1="0" x2="0" y2="1"><stop offset="5%" stopColor="#24a148" stopOpacity={0.2}/><stop offset="95%" stopColor="#24a148" stopOpacity={0}/></linearGradient>
                      </defs>
                      <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#e0e0e0" />
                      <XAxis dataKey="label" tickLine={false} axisLine={false} />
                      <YAxis tickFormatter={(value) => formatBytes(Number(value))} tickLine={false} axisLine={false} width={70} />
                      <Tooltip formatter={(value) => formatBytes(Number(value))} />
                      <Legend />
                      <Area type="monotone" name={t("Download")} dataKey="Download" stroke="#0f62fe" fill="url(#downloadFill)" strokeWidth={2} />
                      <Area type="monotone" name={t("Upload")} dataKey="Upload" stroke="#24a148" fill="url(#uploadFill)" strokeWidth={2} />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>
              ) : <p className="empty-inline">{t("No traffic samples are available for this range.")}</p>}
            </section>
          </div>
        )}
      </section>

      {confirmAction && user && (
        <ConfirmDialog
          title={confirmAction === "disconnect" ? `${t("Disconnect")} ${user.display_name}?` : `${t("Reset")} ${user.display_name} ${t("usage")}?`}
          description={confirmAction === "disconnect" ? t("This ends the user's current hotspot session. They can reconnect if the account remains enabled.") : t("This clears the tracked usage counters for this user. This action cannot be undone.")}
          confirmLabel={confirmAction === "disconnect" ? t("Disconnect now") : t("Reset usage data")}
          danger
          busy={actionBusy}
          onCancel={() => setConfirmAction(null)}
          onConfirm={runAction}
        />
      )}
    </div>
  );
}
