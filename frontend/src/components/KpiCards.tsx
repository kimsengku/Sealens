import { LiveStats } from "../api";

function Card({ label, value, unit, extra, testid }: { label: string; value: string; unit?: string; extra?: React.ReactNode; testid?: string }) {
  return (
    <div className="card px-6 py-5" data-testid={testid}>
      <div className="text-muted text-[15px] mb-2">{label}</div>
      <div className="flex items-baseline gap-2">
        <span className="text-[38px] font-bold leading-none tabular-nums">{value}</span>
        {unit && <span className="text-muted text-sm">{unit}</span>}
        {extra}
      </div>
    </div>
  );
}

export function KpiCards({ stats, activeVessels }: { stats: LiveStats | null; activeVessels: number | null }) {
  const diff = stats ? stats.alerts_today - stats.alerts_same_time_prev_day : 0;
  const f1 = stats?.model?.f1;
  return (
    <div className="grid grid-cols-5 gap-4">
      <Card testid="kpi-vessels" label="모니터링 선박" value={activeVessels != null ? activeVessels.toLocaleString() : "-"} unit="척" />
      <Card
        testid="kpi-alerts"
        label="금일 이상 경보"
        value={stats ? String(stats.alerts_today) : "-"}
        extra={
          stats && (
            <span className={`text-sm ml-1 ${diff > 0 ? "text-dark" : "text-ok"}`}>
              {diff > 0 ? "▲" : diff < 0 ? "▼" : "−"} {Math.abs(diff)} (전일 같은 시각 대비)
            </span>
          )
        }
      />
      <Card testid="kpi-dark" label="AIS 신호 소실" value={stats ? String(stats.by_type_today.dark) : "-"} unit="건" />
      <Card testid="kpi-meet" label="선박 간 접선 의심" value={stats ? String(stats.by_type_today.rendezvous) : "-"} unit="건" />
      <Card
        testid="kpi-f1"
        label="모델 탐지 성능 (합성 이상 시험)"
        value={f1 != null ? f1.toFixed(2) : "-"}
        unit={`F1 · 목표 ≥ ${stats?.model?.target ?? 0.85}`}
      />
    </div>
  );
}
