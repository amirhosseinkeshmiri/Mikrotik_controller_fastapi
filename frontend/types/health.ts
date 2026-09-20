export type ConnectionStatus = "connected" | "disconnected";

export interface HealthResponse {
  status: "ok";
  mikrotik: ConnectionStatus;
}

