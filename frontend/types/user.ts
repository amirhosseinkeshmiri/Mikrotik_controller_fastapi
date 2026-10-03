export interface ActiveDevice {
  id: string;
  address: string | null;
  mac_address: string | null;
  uptime: string | null;
  bytes_in: number;
  bytes_out: number;
}

export interface HotspotUser {
  display_name: string;
  mikrotik_username: string;
  traffic_limit_bytes: number;
  device_limit: number;
  active: boolean;
  online: boolean;
  bytes_in: number;
  bytes_out: number;
  total_bytes: number;
  remaining_bytes: number;
  usage_percentage: number;
  active_device_count: number;
  uptime: string | null;
  sync_status: string;
  sync_error: string | null;
  active_devices?: ActiveDevice[];
}

export interface DashboardResponse {
  total_users: number;
  online_users: number;
  traffic_today_bytes: number;
  traffic_today_complete: boolean;
  total_traffic_bytes: number;
  users: HotspotUser[];
}

export interface UserWritePayload {
  display_name?: string;
  mikrotik_username?: string;
  password?: string;
  traffic_limit_bytes?: number;
  device_limit?: number;
  active?: boolean;
}

export type UsageRange = "today" | "7d" | "30d";

export interface UsagePoint {
  sampled_at: string;
  bytes_in: number;
  bytes_out: number;
  total_bytes: number;
}

export interface UsageHistoryResponse {
  range?: UsageRange;
  points?: UsagePoint[];
  history?: UsagePoint[];
  data?: UsagePoint[];
}
