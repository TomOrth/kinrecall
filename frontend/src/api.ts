export type HealthResponse = {
  status: "ok" | "degraded";
  service: string;
  version: string;
  database: "ok" | "error";
};

function parseHealth(data: unknown): HealthResponse {
  if (typeof data !== "object" || data === null) {
    throw new Error("invalid health response");
  }
  const record = data as Record<string, unknown>;
  if (
    (record.status !== "ok" && record.status !== "degraded") ||
    (record.database !== "ok" && record.database !== "error") ||
    typeof record.service !== "string" ||
    typeof record.version !== "string"
  ) {
    throw new Error("invalid health response");
  }
  return {
    status: record.status,
    service: record.service,
    version: record.version,
    database: record.database,
  };
}

export async function fetchHealth(): Promise<HealthResponse> {
  const response = await fetch("/api/health");
  return parseHealth(await response.json());
}
