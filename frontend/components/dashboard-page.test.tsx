import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { StrictMode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { DashboardPage } from "@/components/dashboard-page";
import { getDashboard } from "@/services/api";

vi.mock("@/services/api", () => ({
  getDashboard: vi.fn(),
}));

const dashboard = {
  total_users: 2,
  online_users: 1,
  traffic_today_bytes: 1_073_741_824,
  traffic_today_complete: true,
  total_traffic_bytes: 5_368_709_120,
  users: [
    {
      display_name: "Ada Lovelace",
      mikrotik_username: "ada",
      traffic_limit_bytes: 10_737_418_240,
      device_limit: 2,
      active: true,
      online: true,
      bytes_in: 536_870_912,
      bytes_out: 536_870_912,
      total_bytes: 1_073_741_824,
      remaining_bytes: 9_663_676_416,
      usage_percentage: 10,
      active_device_count: 1,
      uptime: "2h 12m",
      sync_status: "in_sync",
      sync_error: null,
    },
  ],
};

describe("DashboardPage", () => {
  beforeEach(() => {
    vi.mocked(getDashboard).mockReset();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("loads immediately after StrictMode remounts the polling effect", async () => {
    vi.mocked(getDashboard)
      .mockImplementationOnce((signal) => new Promise((_, reject) => {
        signal?.addEventListener("abort", () => reject(new DOMException("Aborted", "AbortError")), { once: true });
      }))
      .mockResolvedValueOnce(dashboard);

    render(<StrictMode><DashboardPage pollIntervalMs={60_000} /></StrictMode>);

    expect(await screen.findByText("Ada Lovelace")).toBeInTheDocument();
    expect(getDashboard).toHaveBeenCalledTimes(2);
  });

  it("aborts the active dashboard request on unmount", async () => {
    vi.mocked(getDashboard).mockImplementation((signal) => new Promise((_, reject) => {
      signal?.addEventListener("abort", () => reject(new DOMException("Aborted", "AbortError")), { once: true });
    }));

    const { unmount } = render(<DashboardPage />);
    const signal = vi.mocked(getDashboard).mock.calls[0][0];
    expect(signal?.aborted).toBe(false);

    unmount();
    await act(async () => {});

    expect(signal?.aborted).toBe(true);
  });

  it("polls at the configured interval without overlapping requests", async () => {
    vi.useFakeTimers();
    let resolveRefresh!: (value: typeof dashboard) => void;
    vi.mocked(getDashboard)
      .mockResolvedValueOnce(dashboard)
      .mockReturnValueOnce(new Promise((resolve) => { resolveRefresh = resolve; }));

    render(<DashboardPage pollIntervalMs={1_000} />);
    await act(async () => {});
    expect(getDashboard).toHaveBeenCalledTimes(1);

    await act(async () => { await vi.advanceTimersByTimeAsync(1_000); });
    expect(getDashboard).toHaveBeenCalledTimes(2);

    await act(async () => { await vi.advanceTimersByTimeAsync(5_000); });
    expect(getDashboard).toHaveBeenCalledTimes(2);

    await act(async () => { resolveRefresh(dashboard); });
    await act(async () => { await vi.advanceTimersByTimeAsync(1_000); });
    expect(getDashboard).toHaveBeenCalledTimes(3);
  });

  it("shows last-updated state and supports manual refresh", async () => {
    let resolveRefresh!: (value: typeof dashboard) => void;
    vi.mocked(getDashboard)
      .mockResolvedValueOnce(dashboard)
      .mockReturnValueOnce(new Promise((resolve) => { resolveRefresh = resolve; }));

    render(<DashboardPage pollIntervalMs={60_000} />);
    await screen.findByText("Ada Lovelace");
    expect(screen.getByRole("status")).toHaveTextContent("Last updated");

    await userEvent.click(screen.getByRole("button", { name: "Refresh" }));
    expect(screen.getByRole("button", { name: "Refreshing…" })).toBeDisabled();
    expect(getDashboard).toHaveBeenCalledTimes(2);

    await act(async () => { resolveRefresh(dashboard); });
    expect(screen.getByRole("button", { name: "Refresh" })).toBeEnabled();
  });

  it("shows loading and then renders live summary and users", async () => {
    let resolve!: (value: typeof dashboard) => void;
    vi.mocked(getDashboard).mockReturnValue(new Promise((done) => (resolve = done)));

    render(<DashboardPage />);
    expect(screen.getByRole("status")).toHaveTextContent("Loading dashboard");

    resolve(dashboard);

    expect(await screen.findByText("Ada Lovelace")).toBeInTheDocument();
    expect(screen.getByText("2", { selector: "strong" })).toBeInTheDocument();
    expect(screen.getAllByText("1 GB")).toHaveLength(2);
    expect(screen.getByText("Online", { selector: "span" })).toBeInTheDocument();
  });

  it("visibly labels incomplete daily traffic as degraded", async () => {
    vi.mocked(getDashboard).mockResolvedValue({ ...dashboard, traffic_today_complete: false });

    render(<DashboardPage />);

    expect(await screen.findByText("Daily traffic is incomplete")).toBeInTheDocument();
  });

  it("shows a useful empty state", async () => {
    vi.mocked(getDashboard).mockResolvedValue({ ...dashboard, total_users: 0, online_users: 0, users: [] });

    render(<DashboardPage />);

    expect(await screen.findByText("No hotspot users yet")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Add your first user" })).toHaveAttribute("href", "/users");
  });

  it("shows backend failures and retries", async () => {
    vi.mocked(getDashboard)
      .mockRejectedValueOnce(new Error("offline"))
      .mockResolvedValueOnce(dashboard);

    render(<DashboardPage />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Could not load the dashboard");

    await userEvent.click(screen.getByRole("button", { name: "Retry" }));

    await waitFor(() => expect(getDashboard).toHaveBeenCalledTimes(2));
    expect(await screen.findByText("Ada Lovelace")).toBeInTheDocument();
  });
});
