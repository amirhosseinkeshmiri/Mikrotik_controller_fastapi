import { tr as t } from "@/lib/locale";
import { formatBytes, formatPercentage } from "@/lib/format";
import type { HotspotUser } from "@/types/user";

interface UsersTableProps {
  users: HotspotUser[];
  onSelect?: (user: HotspotUser) => void;
  actions?: (user: HotspotUser) => React.ReactNode;
}

export function UsersTable({ users, onSelect, actions }: UsersTableProps) {
  return (
    <div className="table-scroll">
      <table className="data-table">
        <thead>
          <tr>
            <th scope="col">{t("User")}</th>
            <th scope="col">{t("Status")}</th>
            <th scope="col">{t("Usage")}</th>
            <th scope="col">{t("Devices")}</th>
            <th scope="col">{t("Uptime")}</th>
            {(onSelect || actions) && <th scope="col"><span className="sr-only">{t("Actions")}</span></th>}
          </tr>
        </thead>
        <tbody>
          {users.map((user) => (
            <tr key={user.mikrotik_username}>
              <td data-label={t("User")}>
                <strong>{user.display_name}</strong>
                <span className="secondary-text">@{user.mikrotik_username}</span>
              </td>
              <td data-label={t("Status")}>
                <span className={`status-tag ${user.online ? "status-online" : "status-offline"}`}>
                  {user.online ? t("Online") : t("Offline")}
                </span>
                {!user.active && <span className="status-tag status-disabled">{t("Disabled")}</span>}
                {user.sync_status !== "in_sync" && (
                  <span className="status-tag status-degraded" title={t("Router synchronization degraded")}>
                    {t("Sync degraded")}
                  </span>
                )}
              </td>
              <td data-label={t("Usage")} className="usage-cell">
                <div className="usage-label">
                  <span>{formatBytes(user.total_bytes)}</span>
                  <span>{formatPercentage(user.usage_percentage)}</span>
                </div>
                <div
                  className="progress-track"
                  role="progressbar"
                  aria-label={`${user.display_name} ${t("traffic usage")}`}
                  aria-valuemin={0}
                  aria-valuemax={100}
                  aria-valuenow={Math.min(100, Math.max(0, user.usage_percentage))}
                >
                  <span style={{ width: `${Math.min(100, Math.max(0, user.usage_percentage))}%` }} />
                </div>
              </td>
              <td data-label={t("Devices")}>{user.active_device_count} / {user.device_limit}</td>
              <td data-label={t("Uptime")}>{user.uptime || "—"}</td>
              {(onSelect || actions) && (
                <td className="row-actions">
                  {actions?.(user)}
                  {onSelect && (
                    <button className="button button-ghost button-small" onClick={() => onSelect(user)}>
                      {t("View details")}
                    </button>
                  )}
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
