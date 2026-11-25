// 이상 선박 상세 분석 (목업 2)
import { useEffect, useMemo, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { AlertDetail as Detail, AlertItem, getJSON, LEVEL_NAME, localTime, patchStatus, riskColor, STATUS_NAME, TYPE_COLOR } from "../api";
import { DetailMap } from "../components/DetailMap";
import { TimeSeries } from "../components/TimeSeries";
import { useMapConfig } from "../useMapConfig";

const HIGHLIGHT = ["의도적 신호 차단 가능성이 높습니다", "의도적 신호 차단 가능성이 있습니다", "해상 접선 가능성", "환적 가능성"];

function Summary({ text }: { text: string }) {
  const re = new RegExp(`(${HIGHLIGHT.join("|")})`);
  return (
    <p className="text-[13.5px] leading-6 text-ink/95">
      {text.split(re).map((part, i) => (HIGHLIGHT.includes(part) ? <b key={i} className="text-dev">{part}</b> : <span key={i}>{part}</span>))}
    </p>
  );
}

function Info({ k, v, color }: { k: string; v: string; color?: string }) {
  return (
    <div>
      <div className="text-muted text-[13px]">{k}</div>
      <div className="font-semibold text-[14px] 2xl:text-[16px]" style={{ color }}>{v}</div>
    </div>
  );
}

const DOT = { info: "#4f8cff", warn: "#ffa940", danger: "#ff5a5f" };
const PLAY_SPEED = 8;

export function AlertDetail() {
  const { id } = useParams();
  const nav = useNavigate();
  const cfg = useMapConfig();
  const [d, setD] = useState<Detail | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [t, setT] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [status, setStatus] = useState<string>("new");

  useEffect(() => {
    setD(null);
    getJSON<Detail>(`/alerts/${id}`)
      .then((x) => {
        setD(x);
        setStatus(x.status ?? "new");
      })
      .catch((e) => setErr(String(e)));
  }, [id]);

  const range = useMemo(() => {
    if (!d) return [0, 0];
    const ts = d.tracks[d.vessels[0]]?.map((p) => Date.parse(p[0])) ?? [];
    return ts.length ? [Math.min(...ts), Math.max(...ts)] : [Date.parse(d.start_ts), Date.parse(d.end_ts)];
  }, [d]);
  useEffect(() => {
    if (d) setT(range[1]); // 처음에는 전체 항적을 보여줌
  }, [d, range]);

  useEffect(() => {
    if (!playing) return;
    let last = performance.now();
    let raf = 0;
    const step = (now: number) => {
      // 실제 1초 = 재생 8분 (목업 ×8과 같은 표기: 1초에 8분 분량)
      setT((x) => {
        const nx = x + ((now - last) / 1000) * PLAY_SPEED * 60_000;
        if (nx >= range[1]) {
          setPlaying(false);
          return range[1];
        }
        return nx;
      });
      last = now;
      raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [playing, range]);

  if (err)
    return (
      <div className="p-10 flex flex-col gap-3">
        <div className="text-dark font-semibold">경보 #{id}를 찾을 수 없습니다.</div>
        <div className="text-muted text-sm">실시간 재생을 다시 시작하면 이전 실시간 경보는 초기화됩니다. 관제 화면에서 현재 경보를 선택해 주세요.</div>
        <button onClick={() => nav("/")} className="self-start pill">관제 화면으로</button>
      </div>
    );
  if (!d || !cfg) return <div className="p-10 text-muted">불러오는 중…</div>;

  const off = cfg.utc_offset_hours;
  const ev = d.event_details;
  const v = d.vessel;
  const shapMax = Math.max(0.01, ...d.shap.map((s) => s.contribution));
  const typeTags = [d.type_name];
  if (d.type === "dark" && Number(ev.pred_error_nm ?? 0) >= 3) typeTags.push("예측 위치 불일치");
  if (d.nearby_slow.length) typeTags.push("인근 저속 선박");
  const hist = d.history.by_type;
  // 재생은 지도에 보이는 구간(이벤트 시작 40분 전)부터
  const playStart = Math.max(range[0], Date.parse(d.start_ts) - 40 * 60_000);
  const gapPct = (x: number) => ((x - range[0]) / Math.max(1, range[1] - range[0])) * 100;

  const act = async (s: string) => {
    const next = status === s ? "ack" : s;
    const r = await patchStatus(d.id as number, next);
    setStatus(r.status);
  };

  return (
    <div className="page">
      <header className="flex items-center gap-x-3 gap-y-2 flex-wrap">
        <button onClick={() => nav(-1)} className="text-muted hover:text-ink text-xl">‹</button>
        <h1 className="title">이상 선박 상세 분석</h1>
        <span className="text-muted text-xs 2xl:text-base">경보 #{d.id} · 선박 {d.vessels.join(" ↔ ")} (MMSI 비공개)</span>
        <div className="md:ml-auto flex flex-wrap gap-2 min-w-0 max-w-full">
          <span className="pill font-semibold" style={{ color: riskColor(d.risk), borderColor: riskColor(d.risk) + "90", background: riskColor(d.risk) + "1a" }} data-testid="risk-pill">
            위험도 {d.risk} · {LEVEL_NAME[d.level]}
          </span>
          <span className="pill truncate max-w-full">유형: {typeTags.join(" + ")}</span>
        </div>
      </header>

      <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,1fr)_clamp(340px,31vw,520px)] gap-3 2xl:gap-4 flex-1 min-h-0">
        <div className="flex flex-col gap-3 2xl:gap-4 min-h-0 min-w-0">
          <div className="card relative overflow-hidden flex-[1.3] min-h-[440px] lg:min-h-0">
            <DetailMap d={d} t={t} offset={off} />
            <div className="absolute left-3 top-3 bg-bg/90 border border-line rounded-lg px-3 py-1.5 2xl:px-4 2xl:py-2 text-sm 2xl:text-base font-semibold">
              {d.type === "dark" ? <>항적 재생<span className="hidden sm:inline"> · 실제 항적 vs AI 예측 위치</span></> : `항적 재생 · ${d.type_name} 구간`}
            </div>
            <div className="hidden md:flex absolute left-3 right-3 2xl:right-auto bottom-[60px] 2xl:bottom-[68px] bg-bg/90 border border-line rounded-lg px-3 py-1.5 flex-wrap gap-x-3 gap-y-1 text-[11.5px] 2xl:text-[12.5px]">
              <span className="flex items-center gap-2"><span className="w-6 h-[3px] bg-white" /> 실제 AIS 항적</span>
              {d.type === "dark" && <span className="flex items-center gap-2"><span className="w-6 border-t-[3px] border-dashed border-[#4f8cff]" /> LSTM 예측</span>}
              {d.type === "dark" && <span className="flex items-center gap-2"><span className="w-6 border-t-2 border-dashed border-[#8fa3c4]" /> 등속 예측</span>}
              {d.type === "dark" && <span className="flex items-center gap-2"><span className="w-6 border-t-2 border-dotted border-dark" /> 신호 공백</span>}
              {d.type !== "dark" && <span className="flex items-center gap-2"><span className="w-6 h-1 rounded" style={{ background: TYPE_COLOR[d.type] }} /> {d.type_name} 구간</span>}
              {Object.keys(d.tracks).length > 1 && <span className="flex items-center gap-2"><span className="w-6 h-[3px] bg-[#a78bfa]" /> 관련 선박</span>}
              {d.route && <span className="flex items-center gap-2"><span className="w-6 h-2.5 rounded bg-[#1f4fa0]" /> 학습된 정상 항로</span>}
            </div>
            <div className="absolute left-3 right-3 bottom-3 bg-bg/90 border border-line rounded-lg px-3 py-2 2xl:px-4 2xl:py-2.5 flex items-center gap-3 2xl:gap-4">
              <button onClick={() => { if (t >= range[1]) setT(playStart); setPlaying((p) => !p); }} className="text-sky-300 text-lg w-5" data-testid="play">
                {playing ? "❚❚" : "▶"}
              </button>
              <div className="relative flex-1 h-5 flex items-center">
                <div className="absolute inset-x-0 h-1.5 rounded bg-panel2" />
                {/* 이벤트 구간(소실은 공백 구간)을 유형 색으로 표시 */}
                <div className="absolute h-1.5 rounded" style={{ background: TYPE_COLOR[d.type] + "b0", left: `${gapPct(Date.parse(d.start_ts))}%`, width: `${gapPct(Date.parse(d.end_ts)) - gapPct(Date.parse(d.start_ts))}%` }} />
                <div className="absolute h-1.5 rounded bg-info" style={{ width: `${gapPct(t)}%` }} />
                <input type="range" min={range[0]} max={range[1]} value={t} onChange={(e) => { setPlaying(false); setT(Number(e.target.value)); }}
                  className="absolute inset-0 w-full opacity-0 cursor-pointer" aria-label="재생 위치" />
                <div className="absolute w-4 h-4 rounded-full bg-white -translate-x-1/2" style={{ left: `${gapPct(t)}%` }} />
              </div>
              <span className="text-sm tabular-nums text-ink/90">{localTime(new Date(t).toISOString(), off, false)} / ×{PLAY_SPEED}</span>
            </div>
          </div>
          <div className="md:hidden card px-3 py-2 flex flex-wrap gap-x-3 gap-y-1 text-[11.5px]" data-testid="legend-below">
              <span className="flex items-center gap-2"><span className="w-6 h-[3px] bg-white" /> 실제 AIS 항적</span>
              {d.type === "dark" && <span className="flex items-center gap-2"><span className="w-6 border-t-[3px] border-dashed border-[#4f8cff]" /> LSTM 예측</span>}
              {d.type === "dark" && <span className="flex items-center gap-2"><span className="w-6 border-t-2 border-dashed border-[#8fa3c4]" /> 등속 예측</span>}
              {d.type === "dark" && <span className="flex items-center gap-2"><span className="w-6 border-t-2 border-dotted border-dark" /> 신호 공백</span>}
              {d.type !== "dark" && <span className="flex items-center gap-2"><span className="w-6 h-1 rounded" style={{ background: TYPE_COLOR[d.type] }} /> {d.type_name} 구간</span>}
              {Object.keys(d.tracks).length > 1 && <span className="flex items-center gap-2"><span className="w-6 h-[3px] bg-[#a78bfa]" /> 관련 선박</span>}
              {d.route && <span className="flex items-center gap-2"><span className="w-6 h-2.5 rounded bg-[#1f4fa0]" /> 학습된 정상 항로</span>}
          </div>
          <div className="flex-1 min-h-[220px] lg:min-h-0">
            <TimeSeries d={d} t={t} offset={off} />
          </div>
        </div>

        <div className="flex flex-col gap-3 min-h-0 min-w-0 lg:overflow-y-auto pr-1">
          <div className="card px-5 py-4">
            <h2 className="panel-title mb-2">선박 정보 (AIS 정적정보)</h2>
            <div className="grid grid-cols-2 gap-x-6 gap-y-2.5" data-testid="vessel-info">
              <Info k="선종" v={`${v.type_group}${v.vessel_type != null ? ` (코드 ${v.vessel_type})` : ""}`} />
              <Info k="국적 (MMSI 앞자리 기준)" v={v.flag} />
              <Info k="길이 / 폭" v={v.length_m != null ? `${v.length_m} m / ${v.width_m ?? "-"} m` : "미신고"} color={v.length_m == null ? "#ffa940" : undefined} />
              <Info k="관리 상태" v={STATUS_NAME[status] ?? status} color={status === "false_positive" ? "#8a9bb8" : status === "new" ? undefined : "#4f8cff"} />
              <Info k={`최근 ${d.history.days}일 소실 이력`} v={`${hist.dark ?? 0}회`} color={(hist.dark ?? 0) > 1 ? "#ff5a5f" : undefined} />
              <Info k="과거 유사 패턴" v={`접선 의심 ${hist.rendezvous ?? 0}회 · 배회 ${hist.loitering ?? 0}회`} color={(hist.rendezvous ?? 0) > 0 ? "#ffa940" : undefined} />
            </div>
          </div>

          <div className="card px-5 py-4">
            <h2 className="panel-title mb-1">AI 판단 근거 (SHAP 기여도)</h2>
            <div className="text-muted text-xs mb-3">
              결합 모델 이상 확률 {d.probability != null ? `${(d.probability * 100).toFixed(1)}%` : "-"} · 규칙 점수 {d.rule_score} · 기여도 단위: 로그 오즈
            </div>
            <div className="flex flex-col gap-2" data-testid="shap">
              {d.shap.length === 0 && <div className="text-muted text-sm">규칙 기반 판정(정적정보 불일치)이라 SHAP 값이 없습니다. 판단 근거: {d.reasons.join(" · ")}</div>}
              {d.shap.map((s) => (
                <div key={s.feature} className="grid grid-cols-[minmax(0,44%)_1fr_44px] items-center gap-2 2xl:gap-3 text-[12.5px] 2xl:text-[14px]">
                  <span className="truncate" title={`${s.label} = ${s.value_text}`}>{s.label} <span className="text-muted text-xs">{s.value_text}</span></span>
                  <div className="h-3 rounded-full bg-panel2 overflow-hidden">
                    <div className="h-full rounded-full bg-gradient-to-r from-[#ff8a3d] to-[#ff5a5f]" style={{ width: `${(s.contribution / shapMax) * 100}%` }} />
                  </div>
                  <span className="text-right tabular-nums">+{s.contribution.toFixed(2)}</span>
                </div>
              ))}
            </div>
            <div className="mt-3 rounded-xl border border-line bg-panel2/60 px-4 py-3">
              <div className="text-sky-300 font-semibold mb-1.5">📝 자동 요약 보고</div>
              <Summary text={d.summary} />
            </div>
          </div>

          <div className="card px-5 py-4">
            <h2 className="panel-title mb-2">이벤트 타임라인</h2>
            <ol className="relative flex flex-col gap-1.5 pl-1" data-testid="timeline">
              {d.timeline.map((x, i) => (
                <li key={i} className="flex items-start gap-2 2xl:gap-3 text-[12.5px] 2xl:text-[14px]">
                  <span className="mt-1.5 w-3 h-3 rounded-full shrink-0" style={{ background: DOT[x.level] }} />
                  <span className="font-semibold tabular-nums w-12">{localTime(x.ts, off, false)}</span>
                  <span>{x.text}</span>
                </li>
              ))}
            </ol>
            <div className="grid grid-cols-3 gap-3 mt-3" data-testid="actions">
              <button onClick={() => act("shared")} className={`rounded-xl py-2 2xl:py-2.5 text-[13px] 2xl:text-base font-semibold ${status === "shared" ? "bg-info/30 text-sky-200 border border-info" : "bg-info text-white"}`}>
                {status === "shared" ? "공유됨 ✓" : "관계기관 공유"}
              </button>
              <button onClick={() => act("false_positive")} className={`rounded-xl py-2 2xl:py-2.5 text-[13px] 2xl:text-base font-semibold border ${status === "false_positive" ? "border-muted text-muted" : "border-line bg-panel2"}`}>
                {status === "false_positive" ? "오탐 처리됨 ✓" : "오탐 처리"}
              </button>
              <button onClick={() => act("tracking")} className={`rounded-xl py-2 2xl:py-2.5 text-[13px] 2xl:text-base font-semibold border ${status === "tracking" ? "border-dark bg-dark/30 text-white" : "border-dark/60 bg-dark/10 text-[#ff8a8f]"}`}>
                {status === "tracking" ? "집중 추적 중 ✓" : "집중 추적 지정"}
              </button>
            </div>
            <div className="text-muted text-xs mt-2">버튼을 다시 누르면 '확인' 상태로 돌아갑니다. 상태는 서버(alerts.status)에 저장됩니다.</div>
          </div>
        </div>
      </div>
    </div>
  );
}

/** 메뉴 '분석': 가장 위험한 경보 상세로 이동 */
export function AnalysisIndex() {
  const nav = useNavigate();
  useEffect(() => {
    getJSON<AlertItem[]>("/alerts?limit=1&source=live")
      .then((a) => (a.length ? a : getJSON<AlertItem[]>("/alerts?limit=1")))
      .then((a) => a[0]?.id && nav(`/alerts/${a[0].id}`, { replace: true }))
      .catch(() => undefined);
  }, [nav]);
  return <div className="p-10 text-muted">가장 위험한 경보를 여는 중…</div>;
}
