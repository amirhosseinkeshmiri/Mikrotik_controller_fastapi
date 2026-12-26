import { tr, num } from "./locale";
export interface UserFormValues {
  displayName: string;
  username: string;
  password: string;
  trafficLimitGb: string;
  deviceLimit: string;
  active: boolean;
}

export interface UserPayload {
  display_name: string;
  mikrotik_username: string;
  traffic_limit_bytes: number;
  device_limit: number;
  active: boolean;
  password?: string;
}

const GIBIBYTE = 1024 ** 3;

export function bytesToGigabytes(gigabytes: number): number {
  return Math.round(gigabytes * GIBIBYTE);
}

export function bytesAsGigabytes(bytes: number): number {
  return bytes / GIBIBYTE;
}

export function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return num(0)+" "+tr("B");

  const units = ["B", "KB", "MB", "GB", "TB"];
  const unitIndex = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1);
  const value = bytes / 1024 ** unitIndex;
  const precision = value >= 10 || Number.isInteger(value) ? 0 : 1;

  return `${num(Number(value.toFixed(precision)))} ${tr(units[unitIndex])}`;
}

export function formatPercentage(value: number): string {
  const bounded = Math.min(100, Math.max(0, Number.isFinite(value) ? value : 0));
  return `${num(Math.round(bounded))}%`;
}

export function userFormToPayload(
  values: UserFormValues,
  mode: "create" | "edit",
): UserPayload {
  const payload: UserPayload = {
    display_name: values.displayName.trim(),
    mikrotik_username: values.username.trim(),
    traffic_limit_bytes: bytesToGigabytes(Number(values.trafficLimitGb)),
    device_limit: Number.parseInt(values.deviceLimit, 10),
    active: values.active,
  };

  if (mode === "create" || values.password.trim()) {
    payload.password = values.password;
  }

  return payload;
}
