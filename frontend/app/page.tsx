"use client";

import { StatusCard } from "@/components/status-card";
import { useHealth } from "@/hooks/use-health";

export default function Home() {
  const { data, loading, error } = useHealth();
  const backendStatus = loading ? "Checking…" : error ? "Unavailable" : "Connected";
  const routerStatus = loading
    ? "Checking…"
    : error
      ? "Unknown"
      : (data?.mikrotik ?? "Unknown");

  return (
    <main className="mx-auto flex min-h-screen max-w-3xl items-center px-6 py-16">
      <section className="w-full">
        <p className="text-sm font-semibold uppercase tracking-[0.2em] text-blue-600">
          System status
        </p>
        <h1 className="mt-3 text-3xl font-bold tracking-tight text-slate-950 sm:text-4xl">
          MikroTik HotSpot Manager
        </h1>
        <p className="mt-3 text-slate-600">
          Local service connectivity overview
        </p>

        <div className="mt-8 grid gap-4 sm:grid-cols-2">
          <StatusCard
            label="Backend Status"
            status={backendStatus}
            healthy={loading ? null : !error}
          />
          <StatusCard
            label="Router Status"
            status={routerStatus}
            healthy={loading || error ? null : data?.mikrotik === "connected"}
          />
        </div>
      </section>
    </main>
  );
}

