"use client";

import { tr as t } from "@/lib/locale";
import { useId, useState } from "react";

import { bytesAsGigabytes, userFormToPayload, type UserFormValues } from "@/lib/format";
import { useDialogFocus } from "@/lib/use-dialog-focus";
import type { HotspotUser, UserWritePayload } from "@/types/user";

interface UserFormDialogProps {
  mode: "create" | "edit";
  user?: HotspotUser;
  busy?: boolean;
  error?: string | null;
  onClose: () => void;
  onSubmit: (payload: UserWritePayload) => Promise<void> | void;
}

const emptyForm: UserFormValues = {
  displayName: "",
  username: "",
  password: "",
  trafficLimitGb: "10",
  deviceLimit: "1",
  active: true,
};

export function UserFormDialog({ mode, user, busy, error, onClose, onSubmit }: UserFormDialogProps) {
  const titleId = useId();
  const dialogRef = useDialogFocus(onClose, busy);
  const [values, setValues] = useState<UserFormValues>(() =>
    mode === "edit" && user
      ? {
        displayName: user.display_name,
        username: user.mikrotik_username,
        password: "",
        trafficLimitGb: String(bytesAsGigabytes(user.traffic_limit_bytes)),
        deviceLimit: String(user.device_limit),
        active: user.active,
      }
      : emptyForm,
  );

  const title = mode === "create" ? t("Add hotspot user") : `${t("Edit")} ${user?.display_name ?? "user"}`;

  function update<K extends keyof UserFormValues>(key: K, value: UserFormValues[K]) {
    setValues((current) => ({ ...current, [key]: value }));
  }

  return (
    <div className="modal-backdrop" role="presentation" onMouseDown={(event) => {
      if (event.target === event.currentTarget && !busy) onClose();
    }}>
      <section ref={dialogRef} className="modal-card modal-form" role="dialog" aria-modal="true" aria-labelledby={titleId}>
        <div className="modal-header">
          <div>
            <p className="eyebrow">{t("User configuration")}</p>
            <h2 id={titleId}>{title}</h2>
          </div>
          <button className="icon-button" onClick={onClose} disabled={busy} aria-label={t("Close dialog")}>×</button>
        </div>

        <form onSubmit={(event) => {
          event.preventDefault();
          void onSubmit(userFormToPayload(values, mode));
        }}>
          <div className="form-grid">
            <label className="field">
              <span>{t("Display name")}</span>
              <input value={values.displayName} onChange={(event) => update("displayName", event.target.value)} required autoFocus />
            </label>
            <label className="field">
              <span>{t("Username")}</span>
              <input value={values.username} onChange={(event) => update("username", event.target.value)} required disabled={mode === "edit"} autoComplete="username" />
            </label>
            <label className="field field-wide">
              <span>{mode === "create" ? t("Password") : t("Password (leave blank to keep current)")}</span>
              <input
                aria-label={mode === "create" ? t("Password") : t("Password (leave blank to keep current)")}
                type="password"
                value={values.password}
                onChange={(event) => update("password", event.target.value)}
                required={mode === "create"}
                autoComplete="new-password"
              />
              <small>{t("Passwords are sent only when creating an account or entering a replacement.")}</small>
            </label>
            <label className="field">
              <span>{t("Traffic limit (GB)")}</span>
              <input type="number" min="0.1" step="0.1" value={values.trafficLimitGb} onChange={(event) => update("trafficLimitGb", event.target.value)} required />
            </label>
            <label className="field">
              <span>{t("Device limit")}</span>
              <input type="number" min="1" step="1" value={values.deviceLimit} onChange={(event) => update("deviceLimit", event.target.value)} required />
            </label>
            <label className="check-field field-wide">
              <input type="checkbox" checked={values.active} onChange={(event) => update("active", event.target.checked)} />
              <span>{t("Account enabled")}</span>
            </label>
          </div>

          {error && <p className="form-error" role="alert">{error}</p>}

          <div className="modal-actions">
            <button type="button" className="button button-ghost" onClick={onClose} disabled={busy}>{t("Cancel")}</button>
            <button type="submit" className="button button-primary" disabled={busy}>
              {busy ? t("Saving…") : mode === "create" ? t("Create user") : t("Save changes")}
            </button>
          </div>
        </form>
      </section>
    </div>
  );
}
