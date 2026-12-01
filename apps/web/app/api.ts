export type Activity = {
  id: string;
  name: string;
  type: string | null;
  local_date: string | null;
  duration_seconds: number | null;
  distance_meters: number | null;
};

export type ActivityPage = {
  mode: "demo" | "real";
  source: "synthetic" | "garmin";
  total: number;
  activities: Activity[];
};

export type SyncJob = {
  id: string;
  status: string;
  page_count: number;
  processed_count: number;
  last_error: string | null;
};

export type ConnectionStatus = {
  mode: "demo" | "real";
  mcp_ready: boolean;
  garmin_tokens_present: boolean;
};

const base = process.env.API_BASE_URL ?? "http://127.0.0.1:8000";

export async function apiFetch<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = process.env.INTERNAL_API_TOKEN;
  const response = await fetch(`${base}${path}`, {
    ...options,
    cache: "no-store",
    headers: {
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...options.headers,
    },
    signal: AbortSignal.timeout(10000),
  });
  if (!response.ok) throw new Error(`API respondió ${response.status}`);
  return (await response.json()) as T;
}
