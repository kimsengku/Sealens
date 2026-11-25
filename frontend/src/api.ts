// 백엔드 API·WebSocket 형식과 호출 함수
export type EventType = "dark" | "rendezvous" | "deviation" | "loitering" | "static_mismatch";
export type Level = "very_high" | "high" | "caution" | "low";

export interface Vessel {
  id: string;
  lat: number;
  lon: number;
  sog: number | null;
  cog: number | null;
  ts: string;
  group: string;
}

export interface AlertItem {
  id: number | null;
  type: EventType;
  type_name: string;
  vessels: string[];
  risk: number;
  level: Level;
  alert: boolean;
  start_ts: string;
  end_ts: string;
  lat: number;
  lon: number;
  reasons: string[];
  summary: string;
  status?: string;
}

export interface ReplayStatus {
  running: boolean;
  loading: boolean;
  error: string | null;
  speed: number;
  clock: string | null;
  start_clock: string | null;
  active_vessels: number;
  tracked_vessels: number;
  alerts: number;
  detect_runs: number;
}

export interface HourBucket {
  hour: string;
  local_hour: number;
  count: number;
  dark: number;
  deviation: number;
  loitering: number;
  rendezvous: number;
  static_mismatch: number;
}

export interface LiveStats {
  clock: string;
  local_date: string;
  running: boolean;
  monitored_vessels: number | null;
  alerts_today: number;
  alerts_same_time_prev_day: number;
  by_type_today: Record<EventType, number>;
  hourly: HourBucket[];
  model: { f1: number; precision: number; recall: number; target: number } | null;
}

export interface RouteFeature {
  type: "Feature";
  geometry: { type: "LineString"; coordinates: [number, number][] };
  properties: { route_id: string; group: string; course: number; width_nm: number };
}

export interface MapConfig {
  bbox: { lat_min: number; lat_max: number; lon_min: number; lon_max: number };
  region_name: string;
  time_zone_label: string;
  utc_offset_hours: number;
  focus_zone: { name: string; bbox: { lat_min: number; lat_max: number; lon_min: number; lon_max: number } };
  routes: { type: "FeatureCollection"; features: RouteFeature[] };
}

export interface ShapItem {
  feature: string;
  label: string;
  value: number;
  value_text: string;
  contribution: number;
}

export interface AlertDetail extends AlertItem {
  tracks: Record<string, [string, number, number, number | null][]>;
  points?: {
    lost: [number, number];
    reappear: [number, number];
    predicted: [number, number];
    predicted_method?: string;
    dead_reckoning?: [number | null, number | null];
    lstm?: [number | null, number | null];
  };
  route?: { route_id: string; width_nm: number; coords: [number, number][] };
  event_details: Record<string, number | string | null | undefined>;
  series?: { ts: string; sog: number | null; missing: number; anomaly: number }[];
  series_anomaly_threshold?: number;
  vessel: { masked_id: string; type_group: string; vessel_type: number | null; length_m: number | null; width_m: number | null; flag: string; mmsi: string };
  history: { days: number; by_type: Partial<Record<EventType, number>> };
  timeline: { ts: string; level: "info" | "warn" | "danger"; text: string }[];
  nearby_slow: string[];
  night?: boolean;
  probability: number | null;
  method: string;
  rule_score: number;
  shap: ShapItem[];
}

export async function patchStatus(id: number, status: string): Promise<{ id: number; status: string }> {
  const r = await fetch(`${API}/alerts/${id}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ status }) });
  if (!r.ok) throw new Error(`status ${r.status}`);
  return r.json();
}

export const STATUS_NAME: Record<string, string> = {
  new: "신규", ack: "확인", false_positive: "오탐 처리됨", tracking: "집중 추적 중", shared: "관계기관 공유됨",
};

export const API = "/api";

export async function getJSON<T>(path: string): Promise<T> {
  const r = await fetch(API + path);
  if (!r.ok) throw new Error(`${path} ${r.status}`);
  return r.json() as Promise<T>;
}

export async function postJSON<T>(path: string, body: unknown = {}): Promise<T> {
  const r = await fetch(API + path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!r.ok) throw new Error(`${path} ${r.status}`);
  return r.json() as Promise<T>;
}

export function wsUrl(): string {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  return `${proto}://${location.host}${API}/ws`;
}

// 유형별 표시 색·이름 (목업 1 범례와 같은 체계)
export const TYPE_COLOR: Record<EventType, string> = {
  dark: "#ff5a5f",
  rendezvous: "#ffa940",
  loitering: "#ffa940",
  deviation: "#ffd23f",
  static_mismatch: "#4f8cff",
};
export const TYPE_SHORT: Record<EventType, string> = {
  dark: "신호 소실",
  rendezvous: "접선 의심",
  loitering: "배회",
  deviation: "항로 이탈",
  static_mismatch: "정보 불일치",
};
export const LEVEL_NAME: Record<Level, string> = { very_high: "매우 높음", high: "높음", caution: "주의", low: "낮음" };

export function riskColor(risk: number): string {
  if (risk >= 85) return "#ff5a5f";
  if (risk >= 70) return "#ffa940";
  if (risk >= 50) return "#ffd23f";
  return "#4f8cff";
}

export function hexToRgb(hex: string, a = 255): [number, number, number, number] {
  const n = parseInt(hex.slice(1), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255, a];
}

/** UTC ISO → 해역 현지 시각 문자열 */
export function localTime(iso: string | null, offsetHours: number, withDate = true): string {
  if (!iso) return "-";
  const d = new Date(new Date(iso).getTime() + offsetHours * 3600_000);
  const p = (x: number) => String(x).padStart(2, "0");
  const day = "일월화수목금토"[d.getUTCDay()];
  const hm = `${p(d.getUTCHours())}:${p(d.getUTCMinutes())}`;
  return withDate ? `${d.getUTCFullYear()}-${p(d.getUTCMonth() + 1)}-${p(d.getUTCDate())} (${day}) ${hm}` : hm;
}
