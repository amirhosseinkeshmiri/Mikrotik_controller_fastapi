import { afterEach, describe, expect, it, vi } from "vitest";

import {
  configureIdempotencyKeyFactory,
  createUser,
  deleteUser,
  disconnectUser,
  getDashboard,
  getUser,
  getUsageHistory,
  getUsers,
  resetUserUsage,
  setCsrfToken,
  setUserEnabled,
  updateUser,
} from "@/services/api";

const jsonResponse = (body: unknown, status = 200) =>
  new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });

afterEach(() => vi.unstubAllGlobals());

describe("API client", () => {
  it("uses cookie credentials, CSRF, and one injected idempotency key per reset action", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(null, 204));
    vi.stubGlobal("fetch", fetchMock);
    setCsrfToken("csrf-value");
    configureIdempotencyKeyFactory(() => "stable-reset-key");

    await resetUserUsage("ada");

    const init = fetchMock.mock.calls[0][1] as RequestInit;
    const headers = new Headers(init.headers);
    expect(init.credentials).toBe("include");
    expect(headers.get("X-CSRF-Token")).toBe("csrf-value");
    expect(headers.get("Idempotency-Key")).toBe("stable-reset-key");
  });

  it("forwards AbortSignal to requests", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ total_users: 0, users: [] }));
    vi.stubGlobal("fetch", fetchMock);
    const controller = new AbortController();

    await getDashboard(controller.signal);

    expect(fetchMock).toHaveBeenCalledWith(
      "http://localhost:8000/api/dashboard",
      expect.objectContaining({ signal: controller.signal }),
    );
  });

  it("uses the dashboard and encoded user read contracts", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse({ total_users: 0, users: [] }))
      .mockResolvedValueOnce(jsonResponse([]))
      .mockResolvedValueOnce(jsonResponse({ mikrotik_username: "a/b" }));
    vi.stubGlobal("fetch", fetchMock);

    await getDashboard();
    await getUsers("ada lovelace");
    await getUser("a/b");

    expect(fetchMock).toHaveBeenNthCalledWith(
      1,
      "http://localhost:8000/api/dashboard",
      expect.objectContaining({ cache: "no-store" }),
    );
    expect(fetchMock).toHaveBeenNthCalledWith(
      2,
      "http://localhost:8000/api/users?search=ada+lovelace",
      expect.objectContaining({ cache: "no-store" }),
    );
    expect(fetchMock).toHaveBeenNthCalledWith(
      3,
      "http://localhost:8000/api/users/a%2Fb",
      expect.objectContaining({ cache: "no-store" }),
    );
  });

  it("uses the create, update, and delete contracts", async () => {
    const payload = {
      display_name: "Ada",
      mikrotik_username: "ada",
      traffic_limit_bytes: 1024,
      device_limit: 2,
      active: true,
      password: "secret",
    };
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse(payload, 201))
      .mockResolvedValueOnce(jsonResponse(payload))
      .mockResolvedValueOnce(jsonResponse(null, 204));
    vi.stubGlobal("fetch", fetchMock);

    await createUser(payload);
    await updateUser("ada", { display_name: "Ada L." });
    await deleteUser("ada");

    expect(fetchMock).toHaveBeenNthCalledWith(
      1,
      "http://localhost:8000/api/users",
      expect.objectContaining({ method: "POST", body: JSON.stringify(payload) }),
    );
    expect(fetchMock).toHaveBeenNthCalledWith(
      2,
      "http://localhost:8000/api/users/ada",
      expect.objectContaining({ method: "PATCH", body: JSON.stringify({ display_name: "Ada L." }) }),
    );
    expect(fetchMock).toHaveBeenNthCalledWith(
      3,
      "http://localhost:8000/api/users/ada",
      expect.objectContaining({ method: "DELETE" }),
    );
  });

  it("uses status, session, reset, and usage-history action contracts", async () => {
    const fetchMock = vi.fn().mockImplementation(() =>
      Promise.resolve(jsonResponse({ ok: true })),
    );
    vi.stubGlobal("fetch", fetchMock);

    await setUserEnabled("ada", true);
    await setUserEnabled("ada", false);
    await disconnectUser("ada");
    await resetUserUsage("ada");
    await getUsageHistory("ada", "30d");

    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([
      "http://localhost:8000/api/users/ada/enable",
      "http://localhost:8000/api/users/ada/disable",
      "http://localhost:8000/api/users/ada/disconnect",
      "http://localhost:8000/api/users/ada/reset-usage",
      "http://localhost:8000/api/users/ada/usage-history?range=30d",
    ]);
    expect(fetchMock.mock.calls.slice(0, 4).every(([, init]) => init.method === "POST")).toBe(true);
  });

  it("types 204 session and reset actions as void", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(null, 204)));

    const disconnected: Promise<void> = disconnectUser("ada");
    const reset: Promise<void> = resetUserUsage("ada");

    await expect(disconnected).resolves.toBeUndefined();
    await expect(reset).resolves.toBeUndefined();
  });

  it("exposes backend error detail through ApiError", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(jsonResponse({ detail: "Router unavailable" }, 503)),
    );

    await expect(getDashboard()).rejects.toEqual(
      expect.objectContaining({ status: 503, message: "Router unavailable", name: "ApiError" }),
    );
  });
});
