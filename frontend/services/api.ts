import type { HealthResponse } from "@/types/health";
import type {
  DashboardResponse,
  HotspotUser,
  UsageHistoryResponse,
  UsageRange,
  UserWritePayload,
} from "@/types/user";

const apiUrl = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
let csrfToken: string | null = null;
let idempotencyKeyFactory = () => globalThis.crypto.randomUUID();

export interface SessionResponse {
  authenticated: boolean;
  csrf_token: string | null;
}

export function setCsrfToken(token: string | null): void {
  csrfToken = token;
}

export function configureIdempotencyKeyFactory(factory: () => string): void {
  idempotencyKeyFactory = factory;
}

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  const method = (init.method ?? "GET").toUpperCase();
  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (!["GET", "HEAD", "OPTIONS"].includes(method) && csrfToken && !headers.has("X-CSRF-Token")) {
    headers.set("X-CSRF-Token", csrfToken);
  }

  const response = await fetch(`${apiUrl}${path}`, {
    cache: "no-store",
    credentials: "include",
    ...init,
    headers,
  });

  if (response.status === 401 && typeof window !== "undefined") {
    setCsrfToken(null);
    window.dispatchEvent(new Event("auth:unauthorized"));
  }
  if (!response.ok) {
    let message = `Request failed with status ${response.status}`;
    try {
      const body = (await response.json()) as { detail?: string; message?: string };
      message = body.detail ?? body.message ?? message;
    } catch {
      // Keep the status-based fallback for non-JSON failures.
    }
    throw new ApiError(message, response.status);
  }

  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

function userPath(username: string): string {
  return `/api/users/${encodeURIComponent(username)}`;
}

export async function login(username: string, password: string): Promise<SessionResponse> {
  const result = await request<SessionResponse>("/api/auth/login", {
    method: "POST",
    body: JSON.stringify({ username, password }),
  });
  setCsrfToken(result.csrf_token);
  return result;
}

export async function getSession(signal?: AbortSignal): Promise<SessionResponse> {
  const result = await request<SessionResponse>("/api/auth/session", { signal });
  setCsrfToken(result.csrf_token);
  return result;
}

export async function logout(): Promise<void> {
  await request<void>("/api/auth/logout", { method: "POST" });
  setCsrfToken(null);
}

export function getHealth(signal?: AbortSignal): Promise<HealthResponse> {
  return request<HealthResponse>("/api/health", { signal });
}

export function getDashboard(signal?: AbortSignal): Promise<DashboardResponse> {
  return request<DashboardResponse>("/api/dashboard", { signal });
}

export function getUsers(search = "", signal?: AbortSignal): Promise<HotspotUser[]> {
  const params = new URLSearchParams();
  if (search.trim()) params.set("search", search.trim());
  const query = params.toString();
  return request<HotspotUser[]>(`/api/users${query ? `?${query}` : ""}`, { signal });
}

export function getUser(username: string, signal?: AbortSignal): Promise<HotspotUser> {
  return request<HotspotUser>(userPath(username), { signal });
}

export function createUser(payload: UserWritePayload, signal?: AbortSignal): Promise<HotspotUser> {
  return request<HotspotUser>("/api/users", {
    method: "POST",
    body: JSON.stringify(payload),
    signal,
  });
}

export function updateUser(
  username: string,
  payload: UserWritePayload,
  signal?: AbortSignal,
): Promise<HotspotUser> {
  return request<HotspotUser>(userPath(username), {
    method: "PATCH",
    body: JSON.stringify(payload),
    signal,
  });
}

export function deleteUser(username: string, signal?: AbortSignal): Promise<void> {
  return request<void>(userPath(username), { method: "DELETE", signal });
}

export function setUserEnabled(username: string, enabled: boolean, signal?: AbortSignal): Promise<HotspotUser> {
  return request<HotspotUser>(`${userPath(username)}/${enabled ? "enable" : "disable"}`, {
    method: "POST",
    signal,
  });
}

export function disconnectUser(username: string, signal?: AbortSignal): Promise<void> {
  return request<void>(`${userPath(username)}/disconnect`, { method: "POST", signal });
}

export function resetUserUsage(username: string, signal?: AbortSignal): Promise<void> {
  return request<void>(`${userPath(username)}/reset-usage`, {
    method: "POST",
    headers: { "Idempotency-Key": idempotencyKeyFactory() },
    signal,
  });
}

export function getUsageHistory(
  username: string,
  range: UsageRange,
  signal?: AbortSignal,
): Promise<UsageHistoryResponse | import("@/types/user").UsagePoint[]> {
  return request(`${userPath(username)}/usage-history?range=${range}`, { signal });
}
