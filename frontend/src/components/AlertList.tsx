import { useNavigate } from "react-router-dom";
import { AlertItem, riskColor, TYPE_COLOR, TYPE_SHORT } from "../api";

export function AlertList({ alerts }: { alerts: AlertItem[] }) {
  const nav = useNavigate();
  const top = alerts.slice(0, 6);
  return (
    <div className="card p-3 2xl:p-5 flex flex-col min-h-[300px] lg:min-h-0 h-full">
      <div className="flex items-center gap-2 mb-3 2xl:mb-4">
        <h2 className="panel-title">실시간 경보 (위험도순)</h2>
        <span className="ml-auto text-[11px] 2xl:text-xs px-2.5 py-1 rounded-full whitespace-nowrap border border-info/60 text-sky-300 bg-info/10">AI 판단 근거 포함</span>
      </div>
      <div className="flex flex-col gap-2 2xl:gap-3 overflow-y-auto pr-1" data-testid="alert-list">
        {top.length === 0 && <div className="text-muted text-sm py-6 text-center">재생 중 탐지된 경보가 아직 없습니다. (탐지 주기: 재생 시각 10분)</div>}
        {top.map((a) => (
          <button
            key={`${a.id}-${a.type}-${a.vessels.join()}`}
            onClick={() => a.id && nav(`/alerts/${a.id}`)}
            className="text-left rounded-xl bg-panel2/70 hover:bg-panel2 border border-line px-3 py-2 2xl:px-4 2xl:py-3 relative"
            style={{ borderLeft: `4px solid ${TYPE_COLOR[a.type]}` }}
          >
            <div className="flex items-center gap-2">
              <span className="font-semibold text-[14px] 2xl:text-[16px] truncate">선박 {a.vessels.join(" ↔ ")}</span>
              <span
                className="text-xs px-2 py-0.5 rounded-md border"
                style={{ color: TYPE_COLOR[a.type], borderColor: TYPE_COLOR[a.type] + "80", background: TYPE_COLOR[a.type] + "1a" }}
              >
                {TYPE_SHORT[a.type]}
              </span>
              <span className="ml-auto text-[22px] 2xl:text-[28px] font-bold tabular-nums leading-none" style={{ color: riskColor(a.risk) }}>
                {a.risk}
              </span>
            </div>
            <div className="text-muted text-[12px] 2xl:text-[13px] mt-1 leading-snug line-clamp-2">{a.reasons.join(" · ")}</div>
          </button>
        ))}
      </div>
    </div>
  );
}
