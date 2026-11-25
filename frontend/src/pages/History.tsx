// 이력: 전체 경보 검색 (7일 일괄 처리 + 실시간 재생)
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { EventType, getJSON, LEVEL_NAME, Level, localTime, riskColor, STATUS_NAME, TYPE_COLOR, TYPE_SHORT } from "../api";
import { useMapConfig } from "../useMapConfig";

interface Row {
  id: number;
  type: EventType;
  type_name: string;
  vessels: string[];
  risk: number;
  level: Level;
  alert: boolean;
  status: string;
  source: "noaa" | "live";
  start_ts: string;
  end_ts: string;
  reasons: string[];
  rule_score: number;
}

const PAGE = 20;

function Select({ value, onChange, options, label }: { value: string; onChange: (v: string) => void; options: [string, string][]; label: string }) {
  return (
    <label className="flex flex-col gap-1 text-xs text-muted">
      {label}
      <select value={value} onChange={(e) => onChange(e.target.value)} className="bg-panel2 border border-line rounded-lg px-3 py-2 text-sm text-ink">
        {options.map(([v, t]) => <option key={v} value={v}>{t}</option>)}
      </select>
    </label>
  );
}

export function History() {
  const nav = useNavigate();
  const cfg = useMapConfig();
  const off = cfg?.utc_offset_hours ?? 0;
  const [f, setF] = useState({ type: "", level: "", status: "", source: "", vessel: "", min_risk: "0", sort: "time" });
  const [page, setPage] = useState(0);
  const [data, setData] = useState<{ total: number; items: Row[] } | null>(null);

  useEffect(() => {
    const q = new URLSearchParams({ limit: String(PAGE), offset: String(page * PAGE), sort: f.sort, min_risk: f.min_risk });
    (["type", "level", "status", "source", "vessel"] as const).forEach((k) => f[k] && q.set(k, f[k]));
    const t = window.setTimeout(() => getJSON<{ total: number; items: Row[] }>(`/alerts/search?${q}`).then(setData).catch(() => undefined), 200);
    return () => window.clearTimeout(t);
  }, [f, page]);

  const set = (k: keyof typeof f) => (v: string) => {
    setPage(0);
    setF((x) => ({ ...x, [k]: v }));
  };
  const pages = data ? Math.max(1, Math.ceil(data.total / PAGE)) : 1;

  return (
    <div className="page">
      <header className="flex items-baseline gap-3 flex-wrap">
        <h1 className="title">경보 이력</h1>
        <span className="text-muted text-xs 2xl:text-sm">일괄 처리(NOAA 7일) + 실시간 재생 경보 · 행을 누르면 상세 분석</span>
      </header>
      <div className="card p-3 2xl:p-4 grid grid-cols-2 md:grid-cols-4 xl:grid-cols-7 gap-3" data-testid="history-filters">
        <Select label="유형" value={f.type} onChange={set("type")} options={[["", "전체"], ...(Object.keys(TYPE_SHORT) as EventType[]).map((t) => [t, TYPE_SHORT[t]] as [string, string])]} />
        <Select label="위험 등급" value={f.level} onChange={set("level")} options={[["", "전체"], ...(Object.keys(LEVEL_NAME) as Level[]).map((l) => [l, LEVEL_NAME[l]] as [string, string])]} />
        <Select label="처리 상태" value={f.status} onChange={set("status")} options={[["", "전체"], ...Object.entries(STATUS_NAME)]} />
        <Select label="출처" value={f.source} onChange={set("source")} options={[["", "전체"], ["noaa", "일괄 처리(7일)"], ["live", "실시간 재생"]]} />
        <Select label="최소 위험도" value={f.min_risk} onChange={set("min_risk")} options={[["0", "0 이상"], ["50", "50 이상(주의)"], ["70", "70 이상(높음)"], ["85", "85 이상(매우 높음)"]]} />
        <Select label="정렬" value={f.sort} onChange={set("sort")} options={[["time", "최근 순"], ["risk", "위험도 순"]]} />
        <label className="flex flex-col gap-1 text-xs text-muted">
          선박 ID
          <input value={f.vessel} onChange={(e) => set("vessel")(e.target.value)} placeholder="예: P-0009" className="bg-panel2 border border-line rounded-lg px-3 py-2 text-sm text-ink placeholder:text-muted/60" data-testid="vessel-search" />
        </label>
      </div>

      <div className="card flex-1 min-h-[400px] lg:min-h-0 flex flex-col overflow-hidden">
        <div className="overflow-auto flex-1">
          <table className="w-full text-[13px] 2xl:text-sm" data-testid="history-table">
            <thead className="sticky top-0 bg-panel text-muted text-left">
              <tr className="border-b border-line">
                <th className="px-4 py-2.5 font-medium">경보</th>
                <th className="px-3 py-2.5 font-medium">시각(현지)</th>
                <th className="px-3 py-2.5 font-medium">유형</th>
                <th className="px-3 py-2.5 font-medium">선박</th>
                <th className="px-3 py-2.5 font-medium text-right">위험도</th>
                <th className="px-3 py-2.5 font-medium text-right">규칙</th>
                <th className="px-3 py-2.5 font-medium">판단 근거</th>
                <th className="px-3 py-2.5 font-medium">상태</th>
                <th className="px-3 py-2.5 font-medium">출처</th>
              </tr>
            </thead>
            <tbody>
              {data?.items.map((r) => (
                <tr key={r.id} onClick={() => nav(`/alerts/${r.id}`)} className="border-b border-line/60 hover:bg-panel2/70 cursor-pointer">
                  <td className="px-4 py-2 text-muted tabular-nums">#{r.id}</td>
                  <td className="px-3 py-2 tabular-nums whitespace-nowrap">{localTime(r.end_ts, off)}</td>
                  <td className="px-3 py-2 whitespace-nowrap"><span style={{ color: TYPE_COLOR[r.type] }}>●</span> {TYPE_SHORT[r.type]}</td>
                  <td className="px-3 py-2 whitespace-nowrap font-medium">{r.vessels.join(" ↔ ")}</td>
                  <td className="px-3 py-2 text-right font-bold tabular-nums" style={{ color: riskColor(r.risk) }}>{r.risk}</td>
                  <td className="px-3 py-2 text-right text-muted tabular-nums">{r.rule_score}</td>
                  <td className="px-3 py-2 text-muted max-w-[420px] truncate" title={r.reasons.join(" · ")}>{r.reasons.join(" · ")}</td>
                  <td className="px-3 py-2 whitespace-nowrap">{STATUS_NAME[r.status] ?? r.status}</td>
                  <td className="px-3 py-2 whitespace-nowrap text-muted">{r.source === "live" ? "실시간" : "일괄"}</td>
                </tr>
              ))}
              {data && data.items.length === 0 && (
                <tr><td colSpan={9} className="text-center text-muted py-10">조건에 맞는 경보가 없습니다.</td></tr>
              )}
            </tbody>
          </table>
        </div>
        <div className="flex items-center gap-3 px-4 py-2.5 border-t border-line text-sm">
          <span className="text-muted">총 {data?.total.toLocaleString() ?? "-"}건</span>
          <div className="ml-auto flex items-center gap-2">
            <button disabled={page === 0} onClick={() => setPage((p) => p - 1)} className="pill disabled:opacity-40">이전</button>
            <span className="tabular-nums">{page + 1} / {pages}</span>
            <button disabled={page + 1 >= pages} onClick={() => setPage((p) => p + 1)} className="pill disabled:opacity-40" data-testid="next-page">다음</button>
          </div>
        </div>
      </div>
    </div>
  );
}
