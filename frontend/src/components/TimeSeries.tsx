// 속력(SOG)·Transformer AE 재구성 오차 시계열 (목업 2 하단)
import { CartesianGrid, ComposedChart, Line, ReferenceArea, ReferenceLine, ResponsiveContainer, XAxis, YAxis } from "recharts";
import { AlertDetail, localTime } from "../api";

export function TimeSeries({ d, t, offset }: { d: AlertDetail; t: number; offset: number }) {
  const s = d.series ?? [];
  const data = s.map((x) => ({ x: Date.parse(x.ts), sog: x.missing ? null : x.sog, anomaly: x.anomaly }));
  const th = d.series_anomaly_threshold ?? 0;
  const start = Date.parse(d.start_ts);
  const end = Date.parse(d.end_ts);
  const x0 = data[0]?.x ?? start;
  const x1 = data[data.length - 1]?.x ?? end;
  const gapIn = d.type === "dark" && end > x0 && start < x1;
  const ev = d.event_details;
  const maxAnom = Math.max(0, ...data.map((p) => p.anomaly));
  const after = data.filter((p) => p.x >= end).map((p) => p.anomaly);
  const fmt = (v: number) => localTime(new Date(v).toISOString(), offset, false);
  return (
    <div className="card p-3 2xl:p-5 h-full flex flex-col">
      <div className="flex items-baseline gap-3 min-w-0">
        <h2 className="panel-title whitespace-nowrap">속력(SOG)·재구성 오차 시계열</h2>
        <span className="ml-auto text-muted text-[11px] 2xl:text-sm truncate">
          Transformer AutoEncoder 이상 점수 · 임계값 {th.toFixed(2)} (학습 분포 95%)
        </span>
      </div>
      <div className="flex-1 min-h-0 mt-2" data-testid="timeseries">
        {data.length === 0 ? (
          <div className="text-muted text-sm p-6">정적정보 불일치는 시계열 모델 평가 대상이 아닙니다.</div>
        ) : (
          <ResponsiveContainer width="100%" height="100%">
            <ComposedChart data={data} margin={{ top: 10, right: 20, left: 0, bottom: 0 }}>
              <CartesianGrid stroke="#1f2e4a" vertical={false} />
              <XAxis dataKey="x" type="number" domain={[x0, x1]} scale="time" tickFormatter={fmt} tick={{ fill: "#8a9bb8", fontSize: 12 }} tickCount={7} />
              <YAxis yAxisId="sog" tick={{ fill: "#8a9bb8", fontSize: 11 }} width={34} />
              <YAxis yAxisId="an" orientation="right" domain={[0, Math.max(1.2, maxAnom)]} tick={{ fill: "#c98a3c", fontSize: 11 }} width={34} tickFormatter={(v: number) => v.toFixed(1)} />
              {gapIn && (
                <ReferenceArea yAxisId="sog" x1={Math.max(start, x0)} x2={Math.min(end, x1)} fill="#ff5a5f" fillOpacity={0.1}
                  label={{ value: `AIS 공백 ${Math.round(Number(ev.gap_min ?? (end - start) / 60000))}분`, fill: "#ff7a7f", fontSize: 13, position: "insideTop" }} />
              )}
              <ReferenceLine yAxisId="an" y={th} stroke="#ff5a5f" strokeDasharray="5 5" label={{ value: "임계값", fill: "#ff7a7f", fontSize: 12, position: "insideTopRight" }} />
              <ReferenceLine yAxisId="sog" x={Math.min(Math.max(t, x0), x1)} stroke="#e6edf7" strokeOpacity={0.5} />
              <Line yAxisId="sog" dataKey="sog" stroke="#79a8ff" strokeWidth={2} dot={false} connectNulls={false} isAnimationActive={false} />
              <Line yAxisId="an" dataKey="anomaly" stroke="#ffa940" strokeWidth={2} dot={false} isAnimationActive={false} />
            </ComposedChart>
          </ResponsiveContainer>
        )}
      </div>
      {data.length > 0 && (
        <div className="flex flex-wrap gap-x-6 gap-y-0.5 text-[11.5px] 2xl:text-[13px] text-ink/90 mt-1 pl-8">
          <span className="flex items-center gap-2">
            <span className="w-2.5 h-2.5 rounded-full bg-[#79a8ff]" /> 속력(kn)
            {d.type === "dark" && ev.max_sog_before != null && ` — 소실 직전 ${Number(ev.max_sog_before).toFixed(0)}→${Number(ev.sog_before).toFixed(0)}kn`}
          </span>
          <span className="flex items-center gap-2">
            <span className="w-2.5 h-2.5 rounded-full bg-[#ffa940]" /> 이상 점수
            {d.type === "dark" && after.length ? ` — 재수신 직후 최대 ${Math.max(...after).toFixed(2)}` : ` — 최대 ${maxAnom.toFixed(2)}`}
          </span>
        </div>
      )}
    </div>
  );
}
