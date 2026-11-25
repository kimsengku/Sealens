// 목업 3 오른쪽: 경보 상세 (작은 지도 + AI 요약 + 현장 정보 + 조치)
import { useEffect, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { getJSON, LEVEL, MDetail, riskColor, send, TYPE_COLOR } from "../api";

const HL = ["의도적 신호 차단 가능성이 높습니다", "의도적 신호 차단 가능성이 있습니다", "해상 접선 가능성", "환적 가능성"];

function MiniMap({ d }: { d: MDetail }) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!box.current) return;
    const main = (d.tracks[d.vessels[0]] ?? []).map((p) => [p[2], p[1]]);
    const t0 = Date.parse(d.start_ts) - 40 * 60_000;
    const t1 = Date.parse(d.end_ts) + 40 * 60_000;
    // 15분 넘는 공백은 선을 끊음
    const segs: number[][][] = [];
    let cur: number[][] = [];
    let prev = -Infinity;
    for (const p of d.tracks[d.vessels[0]] ?? []) {
      const t = Date.parse(p[0]);
      if (t - prev > 15 * 60_000 && cur.length) (segs.push(cur), (cur = []));
      cur.push([p[2], p[1]]);
      prev = t;
    }
    if (cur.length) segs.push(cur);
    const near = (d.tracks[d.vessels[0]] ?? []).filter((p) => Date.parse(p[0]) >= t0 && Date.parse(p[0]) <= t1).map((p) => [p[2], p[1]]);
    const pts: number[][] = [...(near.length ? near : main)];
    const P = d.points;
    if (P) pts.push([P.lost[1], P.lost[0]], [P.reappear[1], P.reappear[0]], [P.predicted[1], P.predicted[0]]);
    const lons = pts.map((p) => p[0]);
    const lats = pts.map((p) => p[1]);
    const m = new maplibregl.Map({
      container: box.current,
      style: {
        version: 8,
        sources: { land: { type: "geojson", data: `${location.origin}/land.geojson` } },
        layers: [
          { id: "sea", type: "background", paint: { "background-color": "#0c1930" } },
          { id: "land", type: "fill", source: "land", paint: { "fill-color": "#1a2944" } },
        ],
      },
      center: [d.lon, d.lat],
      zoom: 9,
      attributionControl: false,
      interactive: false,
    });
    const color = TYPE_COLOR[d.type];
    m.on("load", () => {
      m.fitBounds([[Math.min(...lons), Math.min(...lats)], [Math.max(...lons), Math.max(...lats)]], { padding: { top: 40, bottom: 40, left: 50, right: 80 }, duration: 0, maxZoom: 12 });
    });
    // 지도가 처음 다 그려진 뒤(idle) 항적 레이어를 추가 (load 직후 추가하면 화면에 나타나지 않는 문제, TROUBLESHOOTING 20)
    m.once("idle", () => {
      const add = (id: string, data: GeoJSON.Feature | GeoJSON.FeatureCollection, layer: Omit<maplibregl.LayerSpecification, "id" | "source">) => {
        m.addSource(id, { type: "geojson", data });
        m.addLayer({ id, source: id, ...layer } as maplibregl.LayerSpecification);
      };
      const line = (c: number[][]): GeoJSON.Feature => ({ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: c } });
      const pt = (c: number[]): GeoJSON.Feature => ({ type: "Feature", properties: {}, geometry: { type: "Point", coordinates: c } });
      if (d.route) add("route", line(d.route.coords.map((c) => [c[1], c[0]])), { type: "line", paint: { "line-color": "#1f4fa0", "line-width": 16, "line-opacity": 0.55 } });
      add("track", { type: "FeatureCollection", features: segs.map(line) }, { type: "line", paint: { "line-color": "#eef2f8", "line-width": 2.5 } });
      if (d.type !== "dark") {
        const ev = (d.tracks[d.vessels[0]] ?? []).filter((p) => p[0] >= d.start_ts && p[0] <= d.end_ts).map((p) => [p[2], p[1]]);
        if (ev.length > 1) add("ev", line(ev), { type: "line", paint: { "line-color": color, "line-width": 3.5 } });
      }
      Object.entries(d.tracks).filter(([v]) => v !== d.vessels[0]).forEach(([v, ps], i) =>
        add(`o${i}`, line(ps.map((p) => [p[2], p[1]])), { type: "line", paint: { "line-color": "#a78bfa", "line-width": 2.5 } }),
      );
      if (P) {
        add("gap", line([[P.lost[1], P.lost[0]], [P.reappear[1], P.reappear[0]]]), { type: "line", paint: { "line-color": "#ff5a5f", "line-width": 1.5, "line-dasharray": [2, 2] } });
        add("pred", line([[P.lost[1], P.lost[0]], [P.predicted[1], P.predicted[0]]]), { type: "line", paint: { "line-color": "#4f8cff", "line-width": 2.5, "line-dasharray": [2, 1.5] } });
        add("predpt", pt([P.predicted[1], P.predicted[0]]), { type: "circle", paint: { "circle-radius": 7, "circle-color": "rgba(0,0,0,0)", "circle-stroke-color": "#4f8cff", "circle-stroke-width": 2.5 } });
        add("lostpt", pt([P.lost[1], P.lost[0]]), { type: "circle", paint: { "circle-radius": 5.5, "circle-color": "#ff5a5f" } });
        add("reappt", pt([P.reappear[1], P.reappear[0]]), { type: "circle", paint: { "circle-radius": 6.5, "circle-color": "#ff5a5f" } });
        const lab = (c: number[], txt: string, col: string, anchor: maplibregl.PositionAnchor) => {
          const el = document.createElement("div");
          el.style.cssText = `color:${col};font-size:13px;font-weight:600;text-shadow:0 0 4px #0a1222`;
          el.textContent = txt;
          new maplibregl.Marker({ element: el, anchor, offset: anchor === "left" ? [10, 0] : anchor === "right" ? [-10, 0] : [0, 10] }).setLngLat(c as [number, number]).addTo(m);
        };
        lab([P.lost[1], P.lost[0]], "소실", "#ff7a7f", "right");
        lab([P.reappear[1], P.reappear[0]], "재수신", "#ff7a7f", "left");
        lab([P.predicted[1], P.predicted[0]], "예측 위치", "#79a8ff", "top");
      } else {
        const last = main[main.length - 1];
        if (last) add("cur", pt(last), { type: "circle", paint: { "circle-radius": 6, "circle-color": color, "circle-stroke-color": "#fff", "circle-stroke-width": 1.5 } });
      }
    });
    return () => m.remove();
  }, [d]);
  return <div ref={box} className="h-[clamp(200px,30vh,300px)] rounded-2xl overflow-hidden border border-line" data-testid="mini-map" />;
}

const ACTIONS = [
  { s: "dispatched", label: "현장 출동", done: "출동 지시됨 ✓", cls: "bg-info text-white", on: "bg-info/30 border border-info text-sky-200" },
  { s: "vhf", label: "VHF 호출", done: "VHF 호출 기록됨 ✓", cls: "bg-panel border border-line", on: "border border-info text-sky-200" },
  { s: "tracking", label: "집중 추적", done: "집중 추적 중 ✓", cls: "bg-dark/10 border border-dark/60 text-[#ff8a8f]", on: "bg-dark/30 border border-dark text-white" },
  { s: "false_positive", label: "오탐 신고", done: "오탐 신고됨 ✓", cls: "bg-panel border border-line", on: "border border-muted text-muted" },
];

export function DetailScreen() {
  const { id } = useParams();
  const nav = useNavigate();
  const [d, setD] = useState<MDetail | null>(null);
  const [status, setStatus] = useState("new");
  useEffect(() => {
    getJSON<MDetail>(`/mobile/alerts/${id}`).then((x) => (setD(x), setStatus(x.status))).catch(() => undefined);
  }, [id]);
  if (!d) return <div className="p-8 text-muted">불러오는 중…</div>;
  const c = riskColor(d.risk);
  const re = new RegExp(`(${HL.join("|")})`);
  const darkHist = d.history.by_type.dark ?? 0;
  const act = async (s: string) => {
    const r = await send<{ status: string }>(`/alerts/${d.id}`, "PATCH", { status: status === s ? "ack" : s });
    setStatus(r.status);
  };
  return (
    <div className="px-4 pt-3 pb-4 flex flex-col gap-3">
      <div className="flex items-center gap-2">
        <button onClick={() => nav(-1)} className="text-2xl text-ink/80 pr-1">‹</button>
        <h1 className="text-[24px] font-bold truncate">{d.vessels.join(" ↔ ")} 경보 상세</h1>
        <span className="ml-auto shrink-0 px-3 py-1 rounded-full text-[13px] font-semibold border" style={{ color: c, borderColor: c + "90", background: c + "1a" }}>
          {d.risk} {LEVEL[d.level]}
        </span>
      </div>
      <MiniMap d={d} />
      <div className="card px-4 py-3">
        <div className="font-semibold mb-1">AI 요약</div>
        <p className="text-[14px] leading-relaxed text-ink/90">
          {d.summary.split(re).map((p, i) => (HL.includes(p) ? <b key={i} className="text-meet">{p}</b> : <span key={i}>{p}</span>))}
        </p>
      </div>
      <div className="card px-4 py-3 grid grid-cols-2 gap-y-2 gap-x-3 text-[14.5px]" data-testid="field-info">
        <div><span className="text-muted">선종 </span><b>{d.vessel.type_group}</b></div>
        <div><span className="text-muted">국적 </span><b>{d.vessel.flag.replace(" (편의치적)", "")}</b></div>
        <div><span className="text-muted">{d.history.days}일 소실 </span><b className={darkHist > 1 ? "text-dark" : ""}>{darkHist}회</b></div>
        <div><span className="text-muted">{d.current.live ? "현재 속력 " : "속력 "}</span><b>{d.current.sog != null ? `${d.current.sog}kn` : "-"}</b></div>
        <div><span className="text-muted">기지 거리 </span><b className="text-sky-300">{d.patrol.distance_nm}NM</b></div>
        <div><span className="text-muted">도착 예상 </span><b className="text-sky-300">약 {d.patrol.eta_min}분</b></div>
      </div>
      <div className="grid grid-cols-2 gap-3" data-testid="m-actions">
        {ACTIONS.map((a) => (
          <button key={a.s} onClick={() => act(a.s)} className={`rounded-2xl py-3 font-semibold text-[15px] ${status === a.s ? a.on : a.cls}`}>
            {status === a.s ? a.done : a.label}
          </button>
        ))}
      </div>
      <div className="text-muted text-[11.5px] -mt-1">기지 거리·도착 예상은 {d.patrol.name} 기준 (함정 실시간 위치 미연동) · 버튼을 다시 누르면 '확인' 상태로 돌아갑니다</div>
    </div>
  );
}
