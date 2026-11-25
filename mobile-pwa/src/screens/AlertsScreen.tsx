// 목업 3 왼쪽: 알림 배너 + 이상 경보 목록
import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { bannerText, CHIP, dataTime, EventType, hm, MAlert, MList, riskColor, TYPE_SHORT } from "../api";
import { LiveAlert } from "../useAlerts";

const ORDER: EventType[] = ["dark", "rendezvous", "deviation", "loitering", "static_mismatch"];

export function RiskBox({ risk }: { risk: number }) {
  const c = riskColor(risk);
  return (
    <div className="w-14 h-14 shrink-0 rounded-2xl grid place-items-center text-[22px] font-bold tabular-nums" style={{ color: c, background: c + "26" }}>
      {risk}
    </div>
  );
}

export function AlertCard({ a, onClick }: { a: MAlert; onClick: () => void }) {
  const sub = a.type === "dark" ? a.vessel_group : a.extra || a.vessel_group;
  return (
    <button onClick={onClick} className="card w-full text-left flex items-center gap-4 px-4 py-3.5 active:bg-panel2" data-testid="m-alert">
      <RiskBox risk={a.risk} />
      <div className="min-w-0 flex-1">
        <div className="font-semibold text-[16px] truncate flex items-center gap-1.5">
          {a.status === "new" && <span className="w-1.5 h-1.5 rounded-full bg-dark shrink-0" />}
          {a.vessels.join(" ↔ ")} · {TYPE_SHORT[a.type]}
        </div>
        <div className="text-muted text-[13.5px] truncate mt-0.5">
          {hm(a.end_ts)} · {a.where} · {sub}
        </div>
      </div>
    </button>
  );
}

export function AlertsScreen({ list, latest }: { list: MList | null; latest: LiveAlert | null }) {
  const nav = useNavigate();
  const [filter, setFilter] = useState<EventType | "all">("all");
  const alerts = useMemo(
    () => (list?.alerts ?? []).filter((a) => filter === "all" || a.type === filter).sort((x, y) => y.risk - x.risk || y.end_ts.localeCompare(x.end_ts)),
    [list, filter],
  );
  const banner = useMemo(() => {
    const all = list?.alerts ?? [];
    return (latest && all.find((a) => a.id === latest.id)) || all.filter((a) => a.risk >= 85).sort((x, y) => y.end_ts.localeCompare(x.end_ts))[0];
  }, [list, latest]);
  const chips = ORDER.filter((t) => (list?.counts[t] ?? 0) > 0);

  return (
    <div className="px-4 pt-3 pb-4 flex flex-col gap-4">
      {banner && (
        <button onClick={() => nav(`/alerts/${banner.id}`)} className="text-left rounded-2xl border border-line bg-[#1b2740] px-4 py-3.5 shadow-lg" data-testid="banner">
          <div className="flex items-center gap-2 text-muted text-[13px]">
            <span className="w-5 h-5 rounded-md bg-gradient-to-br from-sky-500 to-teal-400 grid place-items-center text-[9px] font-bold text-white">SL</span>
            SeaLens · 지금
          </div>
          <div className="mt-2 font-semibold text-[15px]" style={{ color: riskColor(banner.risk) }}>
            🚨 [위험도 {banner.risk}] {banner.type_name}
          </div>
          <div className="text-[14px] leading-relaxed text-ink/90 mt-0.5">
            {bannerText(banner, banner.gap_min ?? undefined, banner.pred_error_nm ?? undefined)}
          </div>
        </button>
      )}

      <div className="flex items-center mt-1">
        <h1 className="text-[26px] font-bold">이상 경보</h1>
        <span className="ml-auto text-[13px] px-3 py-1 rounded-full border border-dark/60 text-[#ff8a8f] bg-dark/10" data-testid="unconfirmed">
          미확인 {list?.unconfirmed ?? 0}
        </span>
      </div>

      <div className="text-muted text-[12px] -mt-2" data-testid="data-clock">
        {list?.clock ? `과거 AIS 재생 중(실시간 재현) · 데이터 시각 ${dataTime(list.clock)} PST` : "과거 AIS 데이터 기준 경보"}
      </div>

      <div className="flex gap-2 overflow-x-auto no-scrollbar -mx-1 px-1" data-testid="chips">
        <Chip on={filter === "all"} onClick={() => setFilter("all")}>전체 {list?.total ?? 0}</Chip>
        {chips.map((t) => (
          <Chip key={t} on={filter === t} onClick={() => setFilter(t)}>
            {CHIP[t]} {list?.counts[t]}
          </Chip>
        ))}
      </div>

      <div className="flex flex-col gap-3">
        {!list && <div className="text-muted text-sm py-8 text-center">불러오는 중…</div>}
        {list && alerts.length === 0 && <div className="text-muted text-sm py-8 text-center">경보가 없습니다.</div>}
        {alerts.slice(0, 30).map((a) => (
          <AlertCard key={a.id} a={a} onClick={() => nav(`/alerts/${a.id}`)} />
        ))}
      </div>
    </div>
  );
}

function Chip({ on, onClick, children }: { on: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button onClick={onClick} className={`shrink-0 px-4 py-2 rounded-full text-[14px] border ${on ? "bg-info border-info text-white" : "bg-panel border-line text-ink/85"}`}>
      {children}
    </button>
  );
}
