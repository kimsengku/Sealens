// 모바일 앱 API 형식·호출·표시 도우미
export type EventType = "dark" | "rendezvous" | "deviation" | "loitering" | "static_mismatch";

export interface MAlert {
  id: number;
  type: EventType;
  type_name: string;
  vessels: string[];
  risk: number;
  level: string;
  status: string;
  end_ts: string;
  lat: number;
  lon: number;
  where: string;
  vessel_group: string;
  extra: string;
  summary: string;
  gap_min?: number | null;
  pred_error_nm?: number | null;
}

export interface MList {
  source: string;
  clock: string | null;
  alerts: MAlert[];
  counts: Record<EventType, number>;
  total: number;
  unconfirmed: number;
}

export interface MDetail extends MAlert {
  tracks: Record<string, [string, number, number, number | null][]>;
  points?: { lost: [number, number]; reappear: [number, number]; predicted: [number, number] };
  route?: { coords: [number, number][]; width_nm: number };
  event_details: Record<string, number | string | null>;
  vessel: { type_group: string; flag: string; length_m: number | null };
  history: { days: number; by_type: Partial<Record<EventType, number>> };
  current: { sog: number | null; live: boolean };
  patrol: { name: string; distance_nm: number; eta_min: number };
  start_ts: string;
}

export const API = "/api";

export async function getJSON<T>(path: string): Promise<T> {
  const r = await fetch(API + path);
  if (!r.ok) throw new Error(`${path} ${r.status}`);
  return r.json() as Promise<T>;
}

export async function send<T>(path: string, method: string, body: unknown = {}): Promise<T> {
  const r = await fetch(API + path, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  if (!r.ok) throw new Error(`${path} ${r.status}`);
  return r.json() as Promise<T>;
}

export const wsUrl = () => `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}${API}/ws`;

export const TYPE_COLOR: Record<EventType, string> = {
  dark: "#ff5a5f", rendezvous: "#ffa940", loitering: "#ffa940", deviation: "#ffd23f", static_mismatch: "#4f8cff",
};
export const TYPE_SHORT: Record<EventType, string> = {
  dark: "AIS 신호 소실", rendezvous: "접선 의심", loitering: "배회", deviation: "항로 이탈", static_mismatch: "정보 불일치",
};
export const CHIP: Record<EventType, string> = {
  dark: "신호소실", rendezvous: "접선", deviation: "이탈", loitering: "배회", static_mismatch: "정보불일치",
};
export const LEVEL: Record<string, string> = { very_high: "매우 높음", high: "높음", caution: "주의", low: "낮음" };

export function riskColor(r: number) {
  return r >= 85 ? "#ff5a5f" : r >= 70 ? "#ffa940" : r >= 50 ? "#ffd23f" : "#4f8cff";
}

let offset = 0;
export function setOffset(h: number) {
  offset = h;
}
export function dataTime(iso: string | null | undefined) {
  if (!iso) return "";
  const d = new Date(new Date(iso).getTime() + offset * 3600_000);
  const p = (x: number) => String(x).padStart(2, "0");
  return `${d.getUTCFullYear()}-${p(d.getUTCMonth() + 1)}-${p(d.getUTCDate())} ${p(d.getUTCHours())}:${p(d.getUTCMinutes())}`;
}
export function hm(iso: string | null | undefined) {
  if (!iso) return "-";
  const d = new Date(new Date(iso).getTime() + offset * 3600_000);
  return `${String(d.getUTCHours()).padStart(2, "0")}:${String(d.getUTCMinutes()).padStart(2, "0")}`;
}

/** 알림 배너 문장: 소실은 목업 3 문장 형식, 나머지는 요약 첫 문장 */
export function bannerText(a: MAlert, gap?: number, err?: number) {
  if (a.type === "dark" && gap != null && err != null)
    return `선박 ${a.vessels[0]}이 ${a.where}에서 ${gap.toFixed(0)}분간 신호가 끊긴 뒤 예측 위치와 ${err.toFixed(1)}NM 떨어진 곳에서 재수신되었습니다.`;
  return a.summary.split(/(?<=다\.)\s/)[0];
}
