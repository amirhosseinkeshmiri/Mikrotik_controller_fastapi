interface StatePanelProps {
  title: string;
  description: string;
  action?: React.ReactNode;
  tone?: "neutral" | "error";
}

export function StatePanel({ title, description, action, tone = "neutral" }: StatePanelProps) {
  return (
    <div
      className={`state-panel ${tone === "error" ? "state-panel-error" : ""}`}
      role={tone === "error" ? "alert" : undefined}
    >
      <div>
        <h2>{title}</h2>
        <p>{description}</p>
      </div>
      {action}
    </div>
  );
}

export function LoadingPanel({ label }: { label: string }) {
  return (
    <div className="loading-panel" role="status" aria-live="polite">
      <span className="spinner" aria-hidden="true" />
      <span>{label}</span>
    </div>
  );
}
