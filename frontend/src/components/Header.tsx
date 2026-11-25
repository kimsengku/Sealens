import { useEffect, useState } from "react";
import { localTime, ReplayStatus } from "../api";

interface Props {
  title: string;
  subtitle: string;
  status: ReplayStatus | null;
  connected: boolean;
  offset: number;
  tz: string;
}

/** 지금 실제 시각 (한국 시간) */
function useNowKst() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const t = window.setInterval(() => setNow(new Date()), 15_000);
    return () => window.clearInterval(t);
  }, []);
  return localTime(now.toISOString(), 9);
}

export function Header({ title, subtitle, status, connected, offset, tz }: Props) {
  const live = connected && status?.running;
  const now = useNowKst();
  return (
    <header className="flex items-center gap-x-4 gap-y-2 flex-wrap">
      <h1 className="title">{title}</h1>
      <span className="text-muted text-xs 2xl:text-sm">{subtitle}</span>
      <div className="ml-auto flex items-center gap-2 flex-wrap">
        {/* 유료 실시간 피드 대신 과거 AIS를 시간순으로 재생 → '실시간 재현'임을 분명히 표시 */}
        <span className="pill flex items-center gap-2" data-testid="live-pill" title="NOAA 과거 AIS(2023-01)를 시간순으로 재생해 실시간 관제를 재현합니다">
          <span className={`w-2.5 h-2.5 rounded-full ${live ? "bg-ok shadow-[0_0_8px_#3ddc84]" : status?.loading ? "bg-dev" : "bg-muted"}`} />
          {live ? `과거 AIS 재생 중 (실시간 재현) ×${status?.speed}` : status?.loading ? "재생 준비 중" : connected ? "재생 정지" : "서버 연결 중"}
        </span>
        <span className="pill" data-testid="clock" title="재생 중인 데이터의 시각 (해역 현지 시각)">
          <span className="text-muted">데이터 시각 </span>
          {localTime(status?.clock ?? null, offset)} {tz}
        </span>
        <span className="pill hidden md:inline" data-testid="now" title="지금 실제 시각">
          <span className="text-muted">현재 </span>
          {now} KST
        </span>
      </div>
    </header>
  );
}
