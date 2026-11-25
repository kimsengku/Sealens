import { LiveStats } from "../api";

function Card({ label, value, unit, extra, testid }: { label: string; value: string; unit?: string; extra?: React.ReactNode; testid?: string }) {
  return (
    <div className="card px-4 py-3 2xl:px-6 2xl:py-5 min-w-0" data-testid={testid}>
      <div className="text-muted text-[13px] 2xl:text-[15px] mb-1 2xl:mb-2 truncate">{label}</div>
      <div className="flex items-baseline gap-2 flex-wrap">
        <span className="text-[clamp(24px,2.1vw,38px)] font-bold leading-none tabular-nums">{value}</span>
        {unit && <span className="text-muted text-xs 2xl:text-sm">{unit}</span>}
        {extra}
      </div>
    </div>
  );
}

export function KpiCards({ stats, activeVessels }: { stats: LiveStats | null; activeVessels: number | null }) {
  const diff = stats ? stats.alerts_today - stats.alerts_same_time_prev_day : 0;
  const f1 = stats?.model?.f1;
  return (
    <div className="grid grid-cols-2 md:grid-cols-5 gap-3 2xl:gap-4">
      <Card testid="kpi-vessels" label="모니터링 선박" value={activeVessels != null ? activeVessels.toLocaleString() : "-"} unit="척" />
      <Card
        testid="kpi-alerts"
        label="금일 이상 경보 (데이터 날짜)"
        value={stats ? String(stats.alerts_today) : "-"}
        extra={
          stats && (
            <span className={`text-xs 2xl:text-sm ${diff > 0 ? "text-dark" : "text-ok"}`}>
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
