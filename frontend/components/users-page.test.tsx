import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { UserDetailsDialog } from "@/components/user-details-dialog";
import { UsersPage } from "@/components/users-page";
import {
  createUser,
  deleteUser,
  disconnectUser,
  getUsageHistory,
  getUser,
  getUsers,
  resetUserUsage,
  setUserEnabled,
  updateUser,
} from "@/services/api";

vi.mock("recharts", () => ({
  ResponsiveContainer: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
  AreaChart: ({ children, data }: { children: React.ReactNode; data: unknown }) => (
    <div>
      <span data-testid="chart-data">{JSON.stringify(data)}</span>
      {children}
    </div>
  ),
  Area: () => null,
  CartesianGrid: () => null,
  XAxis: () => null,
  YAxis: () => null,
  Tooltip: () => null,
  Legend: () => null,
}));

vi.mock("@/services/api", () => ({
  getUsers: vi.fn(),
  getUser: vi.fn(),
  createUser: vi.fn(),
  updateUser: vi.fn(),
  deleteUser: vi.fn(),
  setUserEnabled: vi.fn(),
  disconnectUser: vi.fn(),
  resetUserUsage: vi.fn(),
  getUsageHistory: vi.fn(),
}));

const user = {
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
  active_devices: [
    {
      id: "*A1",
      address: "10.0.0.20",
      mac_address: null,
      uptime: null,
      bytes_in: 1024,
      bytes_out: 2048,
    },
  ],
};

const history = [
  { sampled_at: "2026-09-20T09:00:00Z", bytes_in: 1024, bytes_out: 2048, total_bytes: 3072 },
];

function setupDefaults() {
  vi.mocked(getUsers).mockResolvedValue([user]);
  vi.mocked(getUser).mockResolvedValue(user);
  vi.mocked(getUsageHistory).mockResolvedValue(history);
  vi.mocked(createUser).mockResolvedValue(user);
  vi.mocked(updateUser).mockResolvedValue(user);
  vi.mocked(deleteUser).mockResolvedValue();
  vi.mocked(setUserEnabled).mockResolvedValue(user);
  vi.mocked(disconnectUser).mockResolvedValue();
  vi.mocked(resetUserUsage).mockResolvedValue();
}

describe("UsersPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    setupDefaults();
  });

  it("exposes traffic usage as an accessible progressbar", async () => {
    render(<UsersPage />);

    const progress = await screen.findByRole("progressbar", { name: "Ada Lovelace traffic usage" });
    expect(progress).toHaveAttribute("aria-valuemin", "0");
    expect(progress).toHaveAttribute("aria-valuemax", "100");
    expect(progress).toHaveAttribute("aria-valuenow", "10");
  });

  it("keeps a newer search result when an older request resolves last", async () => {
    const older = { ...user, display_name: "Older result", mikrotik_username: "older" };
    const newer = { ...user, display_name: "Newer result", mikrotik_username: "newer" };
    let resolveOlder!: (value: typeof user[]) => void;
    vi.mocked(getUsers)
      .mockResolvedValueOnce([user])
      .mockReturnValueOnce(new Promise((resolve) => { resolveOlder = resolve; }))
      .mockResolvedValueOnce([newer]);

    render(<UsersPage />);
    await screen.findByText("Ada Lovelace");
    const search = screen.getByLabelText("Search users");

    await userEvent.clear(search);
    await userEvent.type(search, "older");
    await userEvent.click(screen.getByRole("button", { name: "Search" }));
    await userEvent.clear(search);
    await userEvent.type(search, "newer");
    await userEvent.click(screen.getByRole("button", { name: "Search" }));

    expect(await screen.findByText("Newer result")).toBeInTheDocument();
    await act(async () => { resolveOlder([older]); });
    expect(screen.queryByText("Older result")).not.toBeInTheDocument();
    expect(screen.getByText("Newer result")).toBeInTheDocument();
  });

  it("loads users and sends search terms through the API contract", async () => {
    render(<UsersPage />);
    expect(await screen.findByText("Ada Lovelace")).toBeInTheDocument();

    await userEvent.type(screen.getByLabelText("Search users"), "ada lovelace");
    await userEvent.click(screen.getByRole("button", { name: "Search" }));

    await waitFor(() => expect(getUsers).toHaveBeenLastCalledWith("ada lovelace", expect.any(AbortSignal)));
  });

  it("creates a user with GB conversion and password", async () => {
    render(<UsersPage />);
    await screen.findByText("Ada Lovelace");

    await userEvent.click(screen.getByRole("button", { name: "Add user" }));
    const dialog = screen.getByRole("dialog", { name: "Add hotspot user" });
    await userEvent.type(within(dialog).getByLabelText("Display name"), "Grace Hopper");
    await userEvent.type(within(dialog).getByLabelText("Username"), "grace");
    await userEvent.type(within(dialog).getByLabelText("Password"), "secret pass");
    await userEvent.clear(within(dialog).getByLabelText("Traffic limit (GB)"));
    await userEvent.type(within(dialog).getByLabelText("Traffic limit (GB)"), "25");
    await userEvent.clear(within(dialog).getByLabelText("Device limit"));
    await userEvent.type(within(dialog).getByLabelText("Device limit"), "3");
    await userEvent.click(within(dialog).getByRole("button", { name: "Create user" }));

    await waitFor(() =>
      expect(createUser).toHaveBeenCalledWith({
        display_name: "Grace Hopper",
        mikrotik_username: "grace",
        password: "secret pass",
        traffic_limit_bytes: 26_843_545_600,
        device_limit: 3,
        active: true,
      }),
    );
  });

  it("edits a user without exposing or resending a blank password", async () => {
    render(<UsersPage />);
    await screen.findByText("Ada Lovelace");

    await userEvent.click(screen.getByRole("button", { name: "Edit Ada Lovelace" }));
    const dialog = screen.getByRole("dialog", { name: "Edit Ada Lovelace" });
    expect(within(dialog).getByLabelText("Password (leave blank to keep current)")).toHaveValue("");
    await userEvent.clear(within(dialog).getByLabelText("Display name"));
    await userEvent.type(within(dialog).getByLabelText("Display name"), "Ada Byron");
    await userEvent.click(within(dialog).getByRole("button", { name: "Save changes" }));

    await waitFor(() => expect(updateUser).toHaveBeenCalled());
    expect(vi.mocked(updateUser).mock.calls[0][1]).not.toHaveProperty("password");
  });

  it("confirms status changes and deletion before mutating", async () => {
    render(<UsersPage />);
    await screen.findByText("Ada Lovelace");

    await userEvent.click(screen.getByRole("button", { name: "Disable Ada Lovelace" }));
    let dialog = screen.getByRole("alertdialog", { name: "Disable Ada Lovelace?" });
    await userEvent.click(within(dialog).getByRole("button", { name: "Disable user" }));
    await waitFor(() => expect(setUserEnabled).toHaveBeenCalledWith("ada", false));

    await userEvent.click(screen.getByRole("button", { name: "Delete Ada Lovelace" }));
    dialog = screen.getByRole("alertdialog", { name: "Delete Ada Lovelace?" });
    await userEvent.click(within(dialog).getByRole("button", { name: "Delete permanently" }));
    await waitFor(() => expect(deleteUser).toHaveBeenCalledWith("ada"));
  });

  it("dismisses a nested confirmation with Escape and restores focus", async () => {
    render(<UsersPage />);
    await screen.findByText("Ada Lovelace");
    await userEvent.click(screen.getByRole("button", { name: "View details" }));
    const details = await screen.findByRole("dialog", { name: "Ada Lovelace details" });
    const trigger = within(details).getByRole("button", { name: "Disconnect session" });

    await userEvent.click(trigger);
    expect(screen.getByRole("alertdialog", { name: "Disconnect Ada Lovelace?" })).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");

    expect(screen.queryByRole("alertdialog", { name: "Disconnect Ada Lovelace?" })).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
  });

  it("exposes only the confirmation as modal when opened from details", async () => {
    render(<UsersPage />);
    await screen.findByText("Ada Lovelace");
    await userEvent.click(screen.getByRole("button", { name: "View details" }));
    const details = await screen.findByRole("dialog", { name: "Ada Lovelace details" });

    await userEvent.click(within(details).getByRole("button", { name: "Disconnect session" }));

    expect(screen.getByRole("alertdialog", { name: "Disconnect Ada Lovelace?" })).toBeInTheDocument();
    expect(document.querySelectorAll('[aria-modal="true"]')).toHaveLength(1);
  });

  it("keeps keyboard focus contained inside a dialog", async () => {
    render(<UsersPage />);
    await screen.findByText("Ada Lovelace");

    await userEvent.click(screen.getByRole("button", { name: "Add user" }));
    const dialog = screen.getByRole("dialog", { name: "Add hotspot user" });
    const closeButton = within(dialog).getByRole("button", { name: "Close dialog" });
    closeButton.focus();
    expect(closeButton).toHaveFocus();

    await userEvent.tab({ shift: true });

    expect(within(dialog).getByRole("button", { name: "Create user" })).toHaveFocus();
  });

  it("dismisses a dialog with Escape and restores focus to its trigger", async () => {
    render(<UsersPage />);
    await screen.findByText("Ada Lovelace");
    const trigger = screen.getByRole("button", { name: "Add user" });

    await userEvent.click(trigger);
    expect(screen.getByRole("dialog", { name: "Add hotspot user" })).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");

    expect(screen.queryByRole("dialog", { name: "Add hotspot user" })).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
  });

  it("moves initial focus into the user-details dialog", async () => {
    render(<UsersPage />);
    await screen.findByText("Ada Lovelace");

    await userEvent.click(screen.getByRole("button", { name: "View details" }));

    expect(await screen.findByRole("button", { name: "Close dialog" })).toHaveFocus();
  });

  it("aborts older usage-history requests when the range changes", async () => {
    let resolveSevenDays!: (value: typeof history) => void;
    vi.mocked(getUsageHistory)
      .mockResolvedValueOnce(history)
      .mockReturnValueOnce(new Promise((resolve) => { resolveSevenDays = resolve; }))
      .mockResolvedValueOnce([
        { sampled_at: "2026-09-20T10:00:00Z", bytes_in: 4096, bytes_out: 8192, total_bytes: 12_288 },
      ]);

    render(<UsersPage />);
    await screen.findByText("Ada Lovelace");
    await userEvent.click(screen.getByRole("button", { name: "View details" }));
    const dialog = await screen.findByRole("dialog", { name: "Ada Lovelace details" });
    await within(dialog).findByTestId("chart-data");

    await userEvent.click(within(dialog).getByRole("button", { name: "Last 7 days" }));
    const sevenDaySignal = vi.mocked(getUsageHistory).mock.calls[1][2];
    expect(sevenDaySignal?.aborted).toBe(false);
    await userEvent.click(within(dialog).getByRole("button", { name: "Last 30 days" }));

    expect(sevenDaySignal?.aborted).toBe(true);
    await within(dialog).findByTestId("chart-data");
    await act(async () => { resolveSevenDays(history); });
    expect(within(dialog).getByTestId("chart-data")).toHaveTextContent("8192");
  });

  it("keeps newer user details when an older request resolves last", async () => {
    const newerUser = { ...user, display_name: "Grace Hopper", mikrotik_username: "grace" };
    let resolveOlder!: (value: typeof user) => void;
    vi.mocked(getUser)
      .mockReturnValueOnce(new Promise((resolve) => { resolveOlder = resolve; }))
      .mockResolvedValueOnce(newerUser);

    const { rerender } = render(
      <UserDetailsDialog username="ada" onClose={vi.fn()} onChanged={vi.fn()} />,
    );
    await waitFor(() => expect(getUser).toHaveBeenCalledWith("ada", expect.any(AbortSignal)));
    const olderSignal = vi.mocked(getUser).mock.calls[0][1];

    rerender(<UserDetailsDialog username="grace" onClose={vi.fn()} onChanged={vi.fn()} />);

    expect(await screen.findByRole("dialog", { name: "Grace Hopper details" })).toBeInTheDocument();
    expect(olderSignal?.aborted).toBe(true);
    await act(async () => { resolveOlder(user); });
    expect(screen.getByRole("dialog", { name: "Grace Hopper details" })).toBeInTheDocument();
  });

  it("builds chart labels from sampled_at usage timestamps", async () => {
    render(<UsersPage />);
    await screen.findByText("Ada Lovelace");

    await userEvent.click(screen.getByRole("button", { name: "View details" }));

    expect(await screen.findByTestId("chart-data")).toHaveTextContent('"label":');
  });

  it("shows details, active devices, usage ranges, and session actions", async () => {
    render(<UsersPage />);
    await screen.findByText("Ada Lovelace");

    await userEvent.click(screen.getByRole("button", { name: "View details" }));
    const dialog = await screen.findByRole("dialog", { name: "Ada Lovelace details" });
    expect(await within(dialog).findByText("10.0.0.20")).toBeInTheDocument();
    expect(within(dialog).getByText("MAC unavailable")).toBeInTheDocument();
    expect(within(dialog).getByText("Uptime —")).toBeInTheDocument();
    expect(within(dialog).getByText("1 KB down / 2 KB up")).toBeInTheDocument();
    expect(getUsageHistory).toHaveBeenCalledWith("ada", "today", expect.any(AbortSignal));

    await userEvent.click(within(dialog).getByRole("button", { name: "Last 7 days" }));
    await waitFor(() => expect(getUsageHistory).toHaveBeenLastCalledWith("ada", "7d", expect.any(AbortSignal)));

    await userEvent.click(within(dialog).getByRole("button", { name: "Disconnect session" }));
    let confirmation = screen.getByRole("alertdialog", { name: "Disconnect Ada Lovelace?" });
    await userEvent.click(within(confirmation).getByRole("button", { name: "Disconnect now" }));
    await waitFor(() => expect(disconnectUser).toHaveBeenCalledWith("ada"));

    await userEvent.click(within(dialog).getByRole("button", { name: "Reset usage" }));
    confirmation = screen.getByRole("alertdialog", { name: "Reset Ada Lovelace usage?" });
    await userEvent.click(within(confirmation).getByRole("button", { name: "Reset usage data" }));
    await waitFor(() => expect(resetUserUsage).toHaveBeenCalledWith("ada"));
  });
});
