import { Bar, BarChart, Cell, LabelList, ResponsiveContainer, XAxis } from "recharts";
import { EventType, HourBucket, LiveStats, TYPE_COLOR } from "../api";

const NAMES: Record<EventType, string> = {
  dark: "AIS 신호 소실",
  deviation: "항로 이탈",
  loitering: "배회",
  rendezvous: "선박 간 접선",
  static_mismatch: "정보 불일치",
};

function dominant(h: HourBucket): EventType | null {
  if (!h.count) return null;
  const types: EventType[] = ["dark", "rendezvous", "loitering", "deviation", "static_mismatch"];
  return types.reduce((a, b) => (h[b] > h[a] ? b : a));
}

function barColor(h: HourBucket): string {
  const d = dominant(h);
  if (d === "dark" && h.dark * 2 >= h.count) return TYPE_COLOR.dark;
  if ((d === "rendezvous" || d === "loitering") && (h.rendezvous + h.loitering) * 2 >= h.count) return TYPE_COLOR.loitering;
  if (d === "deviation") return TYPE_COLOR.deviation;
  return "#2f7cf0";
}

export function HourlyChart({ stats }: { stats: LiveStats | null }) {
  const data = (stats?.hourly ?? []).map((h) => ({ ...h, label: `${h.local_hour}시` }));
  const maxIdx = data.reduce((m, h, i, arr) => (h.count > arr[m].count ? i : m), 0);
  const peak = data[maxIdx];
  const night = peak && (peak.local_hour >= 19 || peak.local_hour < 6);
  const peakText = peak && peak.count > 0 ? `${night ? "야간 " : ""}${NAMES[dominant(peak) ?? "dark"]} 집중` : "";
  return (
    <div className="card p-3 2xl:p-5 h-[200px] lg:h-full flex flex-col">
      <h2 className="panel-title mb-1">시간대별 이상 이벤트 (최근 24시간)</h2>
      <div className="flex-1 min-h-0" data-testid="hourly-chart">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} margin={{ top: 24, right: 8, left: 8, bottom: 0 }}>
            <XAxis dataKey="label" tick={{ fill: "#8a9bb8", fontSize: 12 }} axisLine={false} tickLine={false} interval={3} />
            <Bar dataKey="count" radius={[4, 4, 0, 0]} minPointSize={3}>
              {data.map((h, i) => (
                <Cell key={i} fill={h.count ? barColor(h) : "#1b2c4a"} />
              ))}
              <LabelList
                dataKey="count"
                content={(p) => {
                  const { x, y, width, index } = p as { x: number; y: number; width: number; index: number };
                  if (index !== maxIdx || !peakText) return null;
                  return (
                    <text x={x + width / 2} y={y - 8} textAnchor="middle" fill={barColor(data[index])} fontSize={13}>
                      {peakText}
                    </text>
                  );
                }}
              />
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}

export function TypeBars({ stats }: { stats: LiveStats | null }) {
  const order: EventType[] = ["dark", "deviation", "loitering", "rendezvous", "static_mismatch"];
  const counts = stats?.by_type_today;
  const max = Math.max(1, ...order.map((t) => counts?.[t] ?? 0));
  return (
    <div className="card p-3 2xl:p-5 h-full flex flex-col">
      <h2 className="panel-title mb-2 2xl:mb-4">유형별 이상 탐지 (금일)</h2>
      <div className="flex flex-col justify-between flex-1 gap-1" data-testid="type-bars">
        {order.map((t) => {
          const n = counts?.[t] ?? 0;
          return (
            <div key={t} className="flex items-center gap-3 text-[12.5px] 2xl:text-sm">
              <span className="w-24 2xl:w-28 text-ink/90 truncate">{NAMES[t]}</span>
              <div className="flex-1 h-2.5 rounded-full bg-panel2 overflow-hidden">
                <div className="h-full rounded-full" style={{ width: `${(n / max) * 100}%`, background: TYPE_COLOR[t] }} />
              </div>
              <span className="w-6 text-right tabular-nums">{n}</span>
            </div>
          );
        })}
      </div>
    </div>
  );
}
