interface StatusCardProps {
  label: string;
  status: string;
  healthy: boolean | null;
}

export function StatusCard({ label, status, healthy }: StatusCardProps) {
  const dotClass =
    healthy === null
      ? "bg-slate-400"
      : healthy
        ? "bg-emerald-500"
        : "bg-rose-500";

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <p className="text-sm font-medium text-slate-500">{label}</p>
      <div className="mt-3 flex items-center gap-3">
        <span className={`h-2.5 w-2.5 rounded-full ${dotClass}`} aria-hidden="true" />
        <p className="text-lg font-semibold capitalize text-slate-900">{status}</p>
      </div>
    </div>
  );
}

