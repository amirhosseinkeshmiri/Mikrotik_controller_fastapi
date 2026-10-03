import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AuthGate } from "@/components/auth-gate";
import { getSession, login, logout } from "@/services/api";

vi.mock("next/navigation", () => ({ usePathname: () => "/" }));
vi.mock("@/services/api", () => ({
  getSession: vi.fn(),
  login: vi.fn(),
  logout: vi.fn(),
}));

describe("AuthGate", () => {
  beforeEach(() => vi.clearAllMocks());

  it("restores a session, gates the app, supports login and logout without browser storage", async () => {
    vi.mocked(getSession).mockResolvedValue({ authenticated: false, csrf_token: null });
    vi.mocked(login).mockResolvedValue({ authenticated: true, csrf_token: "csrf" });
    vi.mocked(logout).mockResolvedValue();
    const localStorageSpy = vi.spyOn(Storage.prototype, "setItem");

    render(<AuthGate><p>Dashboard content</p></AuthGate>);
    expect(await screen.findByRole("heading", { name: "Administrator sign in" })).toBeInTheDocument();

    await userEvent.type(screen.getByLabelText("Username"), "admin");
    await userEvent.type(screen.getByLabelText("Password"), "private password");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByText("Dashboard content")).toBeInTheDocument();
    expect(localStorageSpy).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Sign out" }));
    await waitFor(() => expect(logout).toHaveBeenCalled());
    expect(await screen.findByRole("heading", { name: "Administrator sign in" })).toBeInTheDocument();
  });
});
