// 설정: 실시간 재생 제어 + 현재 탐지 임계값(읽기 전용) + 데이터·모델 정보
import { useEffect, useState } from "react";
import { getJSON, localTime, postJSON, ReplayStatus } from "../api";
import { useMapConfig } from "../useMapConfig";

type Th = Record<string, Record<string, unknown> | string>;

const SECTION: Record<string, string> = {
  dark_activity: "1. AIS 신호 소실", rendezvous: "2. 선박 간 접선", deviation: "3. 정상 항로 이탈", loitering: "4. 장시간 배회",
  static_mismatch: "5. 정적정보 불일치", risk: "위험도 등급", live: "실시간 재생", mobile: "모바일 알림", dashboard: "관제 화면",
};
// 화면에 보여줄 주요 항목과 한글 이름 (전체 값은 backend/app/config/thresholds.yaml)
const KEYS: Record<string, [string, string, string?][]> = {
  dark_activity: [["min_gap_min", "소실 후보 최소 공백", "분"], ["max_gap_hours", "최대 공백", "시간"], ["decel_drop_kn", "소실 직전 급감속", "kn"], ["pred_error_flag_nm", "예측 위치 차이 가점", "NM"], ["predictor", "판정용 예측"]],
  rendezvous: [["max_distance_m", "두 선박 거리", "m 이내"], ["max_sog_kn", "저속 기준", "kn 이하"], ["min_duration_min", "지속 시간", "분 이상"]],
  deviation: [["min_deviation_nm", "차선 중심선 거리", "NM 이상"], ["min_width_ratio", "차선 폭 대비", "배 이상"], ["min_duration_min", "지속 시간", "분 이상"]],
  loitering: [["window_min", "관찰 시간", "분"], ["max_extent_nm", "머무는 범위", "NM 이내"], ["min_path_nm", "이동 거리", "NM 이상"]],
  static_mismatch: [["large_ship_min_length_m", "화물·유조선 최소 길이", "m"], ["fishing_like_min_ratio", "조업 같은 움직임 비율", ""]],
  risk: [["levels", "등급 경계"], ["utc_offset_hours", "해역 현지 시각", "시간 (UTC 기준)"]],
  live: [["default_speed", "기본 배속", "배"], ["detect_every_min", "탐지 주기(재생 시각)", "분"], ["buffer_hours", "탐지 버퍼", "시간"], ["min_alert_risk", "화면 표시 최소 위험도", ""]],
  mobile: [["push_min_risk", "푸시 발송 위험도", "이상"]],
};

function fmt(v: unknown): string {
  if (v && typeof v === "object") return Object.entries(v as Record<string, unknown>).map(([k, x]) => `${k} ${x}`).join(" · ");
  return String(v);
}

export function Settings() {
  const cfg = useMapConfig();
  const [st, setSt] = useState<ReplayStatus | null>(null);
  const [th, setTh] = useState<Th | null>(null);
  const [speed, setSpeed] = useState("8");
  const [start, setStart] = useState("2023-01-07T00:00");
  const [msg, setMsg] = useState("");
  const refresh = () => getJSON<ReplayStatus>("/replay/status").then(setSt).catch(() => undefined);
  useEffect(() => {
    refresh();
    getJSON<Th>("/config/thresholds").then(setTh).catch(() => undefined);
    const t = window.setInterval(refresh, 2000);
    return () => window.clearInterval(t);
  }, []);

  const act = async (fn: () => Promise<unknown>, done: string) => {
    setMsg("처리 중…");
    try {
      await fn();
      setMsg(done);
      refresh();
    } catch (e) {
      setMsg(`실패: ${e}`);
    }
  };
  const off = cfg?.utc_offset_hours ?? 0;

  return (
    <div className="page lg:overflow-y-auto">
      <header className="flex items-baseline gap-3 flex-wrap">
        <h1 className="title">설정</h1>
        <span className="text-muted text-xs 2xl:text-sm">실시간 재생 제어 · 탐지 기준 확인</span>
      </header>

      <div className="grid grid-cols-1 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)] gap-3 2xl:gap-4">
        <div className="flex flex-col gap-3">
          <div className="card p-4 2xl:p-5 flex flex-col gap-3" data-testid="replay-panel">
            <h2 className="panel-title">실시간 재현 (과거 AIS를 시간순으로 재생)</h2>
            <div className="grid grid-cols-2 gap-2 text-sm">
              <div><span className="text-muted">상태 </span><b className={st?.running ? "text-ok" : "text-muted"}>{st?.loading ? "준비 중" : st?.running ? "재생 중" : "정지"}</b></div>
              <div><span className="text-muted">배속 </span><b>×{st?.speed}</b></div>
              <div className="col-span-2"><span className="text-muted">데이터 시각(재생 중) </span><b>{localTime(st?.clock ?? null, off)} {cfg?.time_zone_label}</b></div>
              <div><span className="text-muted">추적 선박 </span><b>{st?.tracked_vessels ?? 0}척</b></div>
              <div><span className="text-muted">실시간 경보 </span><b>{st?.alerts ?? 0}건</b></div>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <label className="flex flex-col gap-1 text-xs text-muted">
                배속
                <select value={speed} onChange={(e) => setSpeed(e.target.value)} className="bg-panel2 border border-line rounded-lg px-3 py-2 text-sm text-ink" data-testid="speed">
                  {["1", "4", "8", "16", "30", "60", "120"].map((s) => <option key={s} value={s}>×{s}</option>)}
                </select>
              </label>
              <label className="flex flex-col gap-1 text-xs text-muted">
                시작 시각 (UTC, 데이터 2023-01-01~07)
                <input type="datetime-local" value={start} min="2023-01-01T06:00" max="2023-01-07T23:00" onChange={(e) => setStart(e.target.value)} className="bg-panel2 border border-line rounded-lg px-3 py-2 text-sm text-ink" />
              </label>
            </div>
            <div className="flex flex-wrap gap-2">
              <button className="rounded-xl px-4 py-2 bg-info text-white font-semibold" data-testid="replay-start"
                onClick={() => act(() => postJSON("/replay/start", { speed: Number(speed), start_ts: `${start}:00Z` }), "재생을 처음부터 시작했습니다 (이전 실시간 경보는 초기화).")}>
                처음부터 재생
              </button>
              <button className="rounded-xl px-4 py-2 border border-line bg-panel2" onClick={() => act(() => postJSON("/replay/speed", { speed: Number(speed) }), `배속을 ×${speed}로 바꿨습니다.`)}>
                배속만 변경
              </button>
              <button className="rounded-xl px-4 py-2 border border-dark/60 text-[#ff8a8f]" onClick={() => act(() => postJSON("/replay/stop"), "재생을 멈췄습니다.")}>
                정지
              </button>
            </div>
            {msg && <div className="text-sm text-sky-300">{msg}</div>}
          </div>

          <div className="card p-4 2xl:p-5 text-sm flex flex-col gap-1.5">
            <h2 className="panel-title mb-1">데이터 · 모델</h2>
            <div><span className="text-muted">해역 </span>{cfg?.region_name} (현지 시각 UTC{off >= 0 ? "+" : ""}{off})</div>
            <div><span className="text-muted">데이터 </span>NOAA MarineCadastre AIS 2023-01-01~07 (부산 해수부 데이터 미확보 — 공공데이터포털 접속 불가)</div>
            <div><span className="text-muted">모델 </span>규칙 5종 + Transformer AE + Isolation Forest → 결합(GBM), 항적 예측 LSTM</div>
            <div><span className="text-muted">모바일 알림 </span>http://localhost:5174 · 설정 탭에서 알림 받기</div>
            <div className="text-muted text-xs mt-1">기준값을 바꾸려면 <code>backend/app/config/thresholds.yaml</code> 수정 후 백엔드를 다시 시작하세요.</div>
          </div>
        </div>

        <div className="card p-4 2xl:p-5" data-testid="thresholds">
          <h2 className="panel-title mb-3">현재 탐지 기준 (읽기 전용)</h2>
          {!th && <div className="text-muted text-sm">불러오는 중…</div>}
          {th && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-x-6 gap-y-4 text-[13px]">
              {Object.entries(KEYS).map(([sec, rows]) => {
                const v = th[sec] as Record<string, unknown> | undefined;
                if (!v) return null;
                return (
                  <div key={sec}>
                    <div className="font-semibold mb-1.5 text-sky-300">{SECTION[sec]}</div>
                    {rows.map(([k, name, unit]) => v[k] !== undefined && (
                      <div key={k} className="flex justify-between gap-3 py-0.5 border-b border-line/40">
                        <span className="text-muted">{name}</span>
                        <span className="tabular-nums text-right">{fmt(v[k])}{unit ? ` ${unit}` : ""}</span>
                      </div>
                    ))}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
