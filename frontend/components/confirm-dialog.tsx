"use client";

import { tr as t } from "@/lib/locale";
import { useId } from "react";

import { useDialogFocus } from "@/lib/use-dialog-focus";

interface ConfirmDialogProps {
  title: string;
  description: string;
  confirmLabel: string;
  danger?: boolean;
  busy?: boolean;
  onCancel: () => void;
  onConfirm: () => Promise<void> | void;
}

export function ConfirmDialog({
  title,
  description,
  confirmLabel,
  danger = false,
  busy,
  onCancel,
  onConfirm,
}: ConfirmDialogProps) {
  const titleId = useId();
  const descriptionId = useId();
  const dialogRef = useDialogFocus(onCancel, busy);

  return (
    <div className="modal-backdrop modal-backdrop-top" role="presentation">
      <section
        ref={dialogRef}
        className="modal-card confirm-card"
        role="alertdialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={descriptionId}
      >
        <h2 id={titleId}>{title}</h2>
        <p id={descriptionId}>{description}</p>
        <div className="modal-actions">
          <button className="button button-ghost" onClick={onCancel} disabled={busy}>{t("Cancel")}</button>
          <button
            className={`button ${danger ? "button-danger" : "button-primary"}`}
            onClick={() => void onConfirm()}
            disabled={busy}
            autoFocus
          >
            {busy ? t("Working…") : confirmLabel}
          </button>
        </div>
      </section>
    </div>
  );
}
