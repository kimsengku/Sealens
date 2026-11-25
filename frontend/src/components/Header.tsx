import { localTime, ReplayStatus } from "../api";

interface Props {
  title: string;
  subtitle: string;
  status: ReplayStatus | null;
  connected: boolean;
  offset: number;
  tz: string;
}

export function Header({ title, subtitle, status, connected, offset, tz }: Props) {
  const live = connected && status?.running;
  return (
    <header className="flex items-center gap-4 flex-wrap">
      <h1 className="text-[26px] font-bold tracking-tight">{title}</h1>
      <span className="text-muted text-sm">{subtitle}</span>
      <div className="ml-auto flex items-center gap-2 flex-wrap">
        <span className="pill flex items-center gap-2" data-testid="live-pill">
          <span className={`w-2.5 h-2.5 rounded-full ${live ? "bg-ok shadow-[0_0_8px_#3ddc84]" : status?.loading ? "bg-dev" : "bg-muted"}`} />
          {live ? `실시간 AIS 수신 중 · 재생 ×${status?.speed}` : status?.loading ? "재생 준비 중" : connected ? "재생 정지" : "서버 연결 중"}
        </span>
        <span className="pill" data-testid="clock">
          {localTime(status?.clock ?? null, offset)} {tz}
        </span>
        <span className="pill">관제사</span>
      </div>
    </header>
  );
}
