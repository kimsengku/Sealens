// 통계: 실측 성능(metrics.json) + 7일 경보 집계 — 모든 수치는 스크립트 실측값
import { useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { EventType, getJSON, STATUS_NAME, TYPE_COLOR, TYPE_SHORT } from "../api";

interface Det { precision: number; recall: number; f1: number; average_precision: number }
interface Overview {
  data: { rows_total: number; rows_final: number; vessels_final: number; trips: number; time_start: string; time_end: string; region: string };
  routes: { count: number; holdout_inside: number };
  detection: Record<string, Det>;
  best_method: string;
  per_type_recall: Record<string, { windows: number; recall: number; rules_recall: number }>;
  windows: { test_positive: number; test_negative: number };
  seeds: { seed: number; f1: number | null }[];
  lstm: { horizon_min: number; ade_nm: number; fde_nm: number; dead_reckoning_ade_nm: number; dead_reckoning_fde_nm: number;
          rollout_horizon_min: number; rollout_fde_nm: number; rollout_dead_reckoning_fde_nm: number };
  realtime: { ingest_msgs_per_sec: number; detect_sec_mean: number; score_ms_mean: number; max_speed_estimate: number; ws_rtt_ms_median: number };
  daily: ({ date: string } & Record<EventType, number>)[];
  risk_hist: { bin: string; count: number }[];
  by_type: { type: EventType; type_name: string; events: number; ge50: number; alerts: number; rule_avg: number; risk_avg: number }[];
  status: Record<string, number>;
  measured_at: string;
}

const METHOD_NAME: Record<string, string> = {
  rules: "규칙만", transformer_ae: "Transformer AE", isolation_forest: "Isolation Forest", "ai_mean(TAE+IF)": "AI 평균(TAE+IF)",
  "hybrid_max(rules,AI)": "규칙·AI 최댓값", "hybrid_lr(stacked)": "로지스틱 결합", "hybrid_gbm(supervised)": "결합 모델(GBM) ★",
};
const AX = { fill: "#8a9bb8", fontSize: 12 };
const TIP = { contentStyle: { background: "#0f1a2e", border: "1px solid #1f2e4a", borderRadius: 8 }, labelStyle: { color: "#e6edf7" } };

function Kpi({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="card px-4 py-3 2xl:px-5 2xl:py-4 min-w-0">
      <div className="text-muted text-[13px] truncate">{label}</div>
      <div className="text-[clamp(20px,1.8vw,30px)] font-bold tabular-nums mt-0.5">{value}</div>
      {sub && <div className="text-muted text-xs mt-0.5 truncate">{sub}</div>}
    </div>
  );
}

export function Stats() {
  const [o, setO] = useState<Overview | null>(null);
  useEffect(() => {
    getJSON<Overview>("/stats/overview").then(setO).catch(() => undefined);
  }, []);
  if (!o) return <div className="p-10 text-muted">불러오는 중…</div>;
  const best = o.detection["hybrid_gbm(supervised)"];
  const det = Object.entries(o.detection).map(([k, v]) => ({ name: METHOD_NAME[k] ?? k, F1: v.f1, Precision: v.precision, Recall: v.recall }));
  const seedF1 = [best?.f1, ...o.seeds.map((s) => s.f1)].filter((x): x is number => x != null);
  const types: EventType[] = ["dark", "rendezvous", "deviation", "loitering", "static_mismatch"];
  const typeNames: Record<string, string> = { dark: "신호 소실", rendezvous: "접선", deviation: "항로 이탈", loitering: "배회" };

  return (
    <div className="page lg:overflow-y-auto">
      <header className="flex items-baseline gap-3 flex-wrap">
        <h1 className="title">통계 · 성능</h1>
        <span className="text-muted text-xs 2xl:text-sm">모든 수치는 스크립트 실측값 (docs/results/metrics.json · RESULTS.md){o.measured_at ? ` · 모델 평가 ${o.measured_at.slice(0, 10)}` : ""}</span>
      </header>

      <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-3">
        <Kpi label="결합 모델 F1 (합성 이상 시험)" value={best ? best.f1.toFixed(3) : "-"} sub={`목표 ≥ 0.85 · 시드 3개 ${seedF1.map((x) => x.toFixed(2)).join("/")}`} />
        <Kpi label="Precision / Recall" value={best ? `${best.precision.toFixed(2)} / ${best.recall.toFixed(2)}` : "-"} sub={`시험 이상 ${o.windows.test_positive} · 정상 ${o.windows.test_negative} 윈도우`} />
        <Kpi label={`LSTM ${o.lstm.horizon_min}분 예측 ADE`} value={`${o.lstm.ade_nm?.toFixed(2)} NM`} sub={`등속 ${o.lstm.dead_reckoning_ade_nm?.toFixed(2)} NM · ${o.lstm.rollout_horizon_min}분 FDE ${o.lstm.rollout_fde_nm?.toFixed(2)}/${o.lstm.rollout_dead_reckoning_fde_nm?.toFixed(2)}`} />
        <Kpi label="학습 데이터 (NOAA)" value={`${(o.data.rows_final / 1e6).toFixed(2)}M 행`} sub={`선박 ${o.data.vessels_final}척 · 항해 ${o.data.trips} · 7일`} />
        <Kpi label="실시간 처리량" value={`${o.realtime.ingest_msgs_per_sec?.toLocaleString()} msg/s`} sub={`탐지 ${o.realtime.detect_sec_mean}초 · 이론 최대 ×${Math.round(o.realtime.max_speed_estimate)}`} />
        <Kpi label="WebSocket 왕복 지연" value={`${o.realtime.ws_rtt_ms_median} ms`} sub={`학습 항로 ${o.routes.count}개 · 다음날 포함률 ${(o.routes.holdout_inside * 100).toFixed(0)}%`} />
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-3 2xl:gap-4">
        <div className="card p-3 2xl:p-5 h-[300px] flex flex-col">
          <h2 className="panel-title mb-2">탐지 방법별 성능 (시험 날짜 6~7일)</h2>
          <div className="flex-1 min-h-0" data-testid="method-chart">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={det} layout="vertical" margin={{ left: 10, right: 20 }}>
                <CartesianGrid stroke="#1f2e4a" horizontal={false} />
                <XAxis type="number" domain={[0, 1]} tick={AX} />
                <YAxis type="category" dataKey="name" tick={AX} width={130} />
                <Tooltip {...TIP} formatter={(v: number) => v.toFixed(3)} />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                <Bar dataKey="F1" fill="#ff5a5f" />
                <Bar dataKey="Precision" fill="#4f8cff" />
                <Bar dataKey="Recall" fill="#3ddc84" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
        <div className="card p-3 2xl:p-5 h-[300px] flex flex-col">
          <h2 className="panel-title mb-2">일별 경보 (위험도 50 이상, 일괄 처리 7일)</h2>
          <div className="flex-1 min-h-0" data-testid="daily-chart">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={o.daily}>
                <CartesianGrid stroke="#1f2e4a" vertical={false} />
                <XAxis dataKey="date" tick={AX} tickFormatter={(d: string) => d.slice(5)} />
                <YAxis tick={AX} allowDecimals={false} width={30} />
                <Tooltip {...TIP} />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                {types.map((t) => <Bar key={t} dataKey={t} name={TYPE_SHORT[t]} stackId="a" fill={TYPE_COLOR[t] === "#ffa940" && t === "loitering" ? "#ff7a1a" : TYPE_COLOR[t]} />)}
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-3 gap-3 2xl:gap-4">
        <div className="card p-3 2xl:p-5 h-[280px] flex flex-col">
          <h2 className="panel-title mb-2">위험도 분포 (일괄 처리 이벤트 전체)</h2>
          <div className="flex-1 min-h-0">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={o.risk_hist}>
                <CartesianGrid stroke="#1f2e4a" vertical={false} />
                <XAxis dataKey="bin" tick={{ ...AX, fontSize: 11 }} />
                <YAxis tick={AX} width={34} />
                <Tooltip {...TIP} />
                <Bar dataKey="count" name="이벤트 수" fill="#4f8cff" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
        <div className="card p-3 2xl:p-5">
          <h2 className="panel-title mb-3">유형별 규칙 점수 → AI 위험도</h2>
          <table className="w-full text-[13px]" data-testid="type-table">
            <thead className="text-muted"><tr><th className="text-left py-1 font-medium">유형</th><th className="text-right font-medium">이벤트</th><th className="text-right font-medium">규칙 평균</th><th className="text-right font-medium">위험도 평균</th><th className="text-right font-medium">경보</th></tr></thead>
            <tbody>
              {o.by_type.map((r) => (
                <tr key={r.type} className="border-t border-line/60">
                  <td className="py-1.5"><span style={{ color: TYPE_COLOR[r.type] }}>●</span> {r.type_name}</td>
                  <td className="text-right tabular-nums">{r.events}</td>
                  <td className="text-right tabular-nums text-muted">{r.rule_avg}</td>
                  <td className="text-right tabular-nums">{r.risk_avg}</td>
                  <td className="text-right tabular-nums font-semibold">{r.alerts}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="text-muted text-xs mt-3">규칙만으로는 항로 이탈이 과다(규칙 평균 높음)했으나 AI 결합 위험도로 대부분 걸러짐</div>
        </div>
        <div className="card p-3 2xl:p-5">
          <h2 className="panel-title mb-3">유형별 재현율 · 처리 상태</h2>
          <div className="flex flex-col gap-2 text-[13px]">
            {Object.entries(o.per_type_recall).filter(([, v]) => v.windows).map(([k, v]) => (
              <div key={k} className="flex items-center gap-3">
                <span className="w-16 shrink-0">{typeNames[k] ?? k}</span>
                <div className="flex-1 h-2.5 rounded-full bg-panel2 overflow-hidden"><div className="h-full rounded-full bg-ok" style={{ width: `${v.recall * 100}%` }} /></div>
                <span className="w-32 shrink-0 text-right tabular-nums whitespace-nowrap">{(v.recall * 100).toFixed(0)}% <span className="text-muted">(규칙 {(v.rules_recall * 100).toFixed(0)}%)</span></span>
              </div>
            ))}
          </div>
          <div className="mt-4 flex flex-wrap gap-2 text-xs" data-testid="status-counts">
            {Object.entries(o.status).map(([k, n]) => <span key={k} className="pill">{STATUS_NAME[k] ?? k} {n}</span>)}
          </div>
        </div>
      </div>
    </div>
  );
}
