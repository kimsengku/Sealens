// 상세 분석 지도: 실제 항적 재생 vs 예측 위치(LSTM·등속), 학습 항로, 소실·재수신 지점
import { useEffect, useMemo, useRef } from "react";
import maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { MapboxOverlay } from "@deck.gl/mapbox";
import { PathLayer, ScatterplotLayer } from "@deck.gl/layers";
import { PathStyleExtension } from "@deck.gl/extensions";
import { AlertDetail, hexToRgb, localTime, TYPE_COLOR } from "../api";

type P = [number, number];
const dash = new PathStyleExtension({ dash: true });
// npm run land 범위와 같게 유지
const LAND_BOUNDS: [[number, number], [number, number]] = [[-128, 28], [-110, 39.5]];
const STYLE = (): maplibregl.StyleSpecification => ({
  version: 8,
  sources: { land: { type: "geojson", data: `${window.location.origin}/land.geojson` } },
  layers: [
    { id: "sea", type: "background", paint: { "background-color": "#0c1930" } },
    { id: "land", type: "fill", source: "land", paint: { "fill-color": "#1a2944" } },
    { id: "coast", type: "line", source: "land", paint: { "line-color": "#2c3f63", "line-width": 1 } },
  ],
});

function nm(a: P, b: P) {
  const k = Math.cos(((a[1] + b[1]) / 2) * (Math.PI / 180));
  return Math.hypot((a[1] - b[1]) * 60, (a[0] - b[0]) * 60 * k);
}

function label(html: string, color: string) {
  const el = document.createElement("div");
  el.style.cssText = `color:${color};font-size:${window.innerWidth >= 1536 ? 13 : 11.5}px;font-weight:600;white-space:nowrap;text-shadow:0 0 4px #0a1222,0 0 4px #0a1222`;
  el.innerHTML = html;
  return el;
}

export function DetailMap({ d, t, offset }: { d: AlertDetail; t: number; offset: number }) {
  const box = useRef<HTMLDivElement>(null);
  const map = useRef<maplibregl.Map | null>(null);
  const overlay = useRef<MapboxOverlay | null>(null);
  const markers = useRef<maplibregl.Marker[]>([]);

  const main = d.vessels[0];
  const tracks = useMemo(
    () => Object.fromEntries(Object.entries(d.tracks).map(([v, pts]) => [v, pts.map((p) => ({ t: Date.parse(p[0]), pos: [p[2], p[1]] as P }))])),
    [d],
  );
  const pts = d.points;
  const lost: P | null = pts ? [pts.lost[1], pts.lost[0]] : null;
  const reap: P | null = pts ? [pts.reappear[1], pts.reappear[0]] : null;
  const dr: P | null = pts?.dead_reckoning?.[0] != null ? [pts.dead_reckoning[1] as number, pts.dead_reckoning[0] as number] : null;
  const lstm: P | null = pts?.lstm?.[0] != null ? [pts.lstm[1] as number, pts.lstm[0] as number] : null;
  const tStart = Date.parse(d.start_ts);
  const tEnd = Date.parse(d.end_ts);

  useEffect(() => {
    if (!box.current) return;
    // 이벤트 전후 40분 구간에 맞춰 확대 (긴 항적 전체에 맞추면 핵심 구간이 작아짐)
    const pad = 40 * 60_000;
    const near = Object.values(tracks).flatMap((x) => x.filter((p) => p.t >= tStart - pad && p.t <= tEnd + pad).map((p) => p.pos));
    const all: P[] = near.length ? near : Object.values(tracks).flatMap((x) => x.map((p) => p.pos));
    [lost, reap, dr, lstm].forEach((p) => p && all.push(p));
    const lons = all.map((p) => p[0]);
    const lats = all.map((p) => p[1]);
    const bounds: [P, P] = [[Math.min(...lons), Math.min(...lats)], [Math.max(...lons), Math.max(...lats)]];
    const m = new maplibregl.Map({ container: box.current, style: STYLE(), center: [d.lon, d.lat], zoom: 9, attributionControl: false, dragRotate: false, maxBounds: LAND_BOUNDS });
    const fit = () => {
      m.resize();
      // 좁은 지도에서는 여백을 줄임 (넓은 여백 그대로면 항적이 한쪽으로 몰림)
      const w = m.getContainer().clientWidth;
      const pad = w < 700 ? { top: 70, bottom: 80, left: 50, right: 70 } : { top: 90, bottom: 120, left: 140, right: 180 };
      m.fitBounds(bounds, { padding: pad, duration: 0, maxZoom: 12 });
    };
    m.once("load", fit);
    const ro = new ResizeObserver(fit);
    ro.observe(box.current);
    const ov = new MapboxOverlay({ interleaved: false, layers: [] });
    m.addControl(ov);
    map.current = m;
    overlay.current = ov;
    return () => {
      ro.disconnect();
      markers.current.forEach((x) => x.remove());
      m.remove();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [d.id]);

  // 레이어: 재생 시각 t까지의 항적만 그림
  useEffect(() => {
    if (!overlay.current) return;
    const color = TYPE_COLOR[d.type];
    const upto = (v: string) => tracks[v].filter((p) => p.t <= t).map((p) => p.pos);
    // 15분 넘게 보고가 없으면 선을 끊음 (신호 공백 구간을 실선으로 잇지 않음)
    const segs = (v: string) => {
      const out: P[][] = [];
      let cur: P[] = [];
      let prev = -Infinity;
      for (const p of tracks[v]) {
        if (p.t > t) break;
        if (p.t - prev > 15 * 60_000 && cur.length) {
          out.push(cur);
          cur = [];
        }
        cur.push(p.pos);
        prev = p.t;
      }
      if (cur.length) out.push(cur);
      return out;
    };
    const cur = (v: string) => {
      const s = tracks[v].filter((p) => p.t <= t);
      return s.length ? s[s.length - 1].pos : null;
    };
    const others = Object.keys(tracks).filter((v) => v !== main);
    const afterLost = t >= tStart;
    const afterReap = t >= tEnd;
    const route = d.route?.coords.map((c) => [c[1], c[0]] as P);
    const layers = [
      route &&
        new PathLayer({ id: "route", data: [route], getPath: (r: P[]) => r, getColor: [31, 79, 160, 110], getWidth: Math.max(1500, (d.route!.width_nm ?? 0.5) * 1852 * 2), widthUnits: "meters", widthMinPixels: 14, capRounded: true, jointRounded: true }),
      new PathLayer({ id: "others", data: others.flatMap(segs), getPath: (p: P[]) => p, getColor: hexToRgb("#a78bfa", 230), getWidth: 2.5, widthUnits: "pixels" }),
      new PathLayer({ id: "main", data: segs(main), getPath: (p: P[]) => p, getColor: [235, 240, 248, 255], getWidth: 3, widthUnits: "pixels" }),
      d.type !== "dark" && new PathLayer({ id: "event-seg", data: [tracks[main].filter((p) => p.t >= tStart && p.t <= Math.min(tEnd, t)).map((p) => p.pos)], getPath: (p: P[]) => p, getColor: hexToRgb(color), getWidth: 4, widthUnits: "pixels" }),
      new ScatterplotLayer({ id: "main-dots", data: upto(main).filter((_, i) => i % 6 === 0), getPosition: (p: P) => p, getFillColor: [235, 240, 248, 255], getRadius: 3.5, radiusUnits: "pixels" }),
      afterLost && lost && dr && new PathLayer({ id: "dr", data: [[lost, dr]], getPath: (p: P[]) => p, getColor: [143, 163, 196, 220], getWidth: 2, widthUnits: "pixels", getDashArray: [5, 4], extensions: [dash] }),
      afterLost && lost && lstm && new PathLayer({ id: "lstm", data: [[lost, lstm]], getPath: (p: P[]) => p, getColor: hexToRgb("#4f8cff"), getWidth: 3, widthUnits: "pixels", getDashArray: [6, 4], extensions: [dash] }),
      afterLost && lstm && new ScatterplotLayer({ id: "lstm-ring", data: [lstm], getPosition: (p: P) => p, stroked: true, filled: false, getLineColor: hexToRgb("#4f8cff"), lineWidthMinPixels: 2.5, getRadius: 9, radiusUnits: "pixels" }),
      afterLost && dr && new ScatterplotLayer({ id: "dr-ring", data: [dr], getPosition: (p: P) => p, stroked: true, filled: false, getLineColor: [143, 163, 196, 255], lineWidthMinPixels: 2, getRadius: 7, radiusUnits: "pixels" }),
      afterReap && lost && reap && new PathLayer({ id: "gap", data: [[lost, reap]], getPath: (p: P[]) => p, getColor: hexToRgb("#ff5a5f", 220), getWidth: 2, widthUnits: "pixels", getDashArray: [3, 4], extensions: [dash] }),
      afterReap && reap && dr && new PathLayer({ id: "err", data: [[dr, reap]], getPath: (p: P[]) => p, getColor: hexToRgb("#ffd23f", 220), getWidth: 1.5, widthUnits: "pixels", getDashArray: [2, 4], extensions: [dash] }),
      afterLost && lost && new ScatterplotLayer({ id: "lost", data: [lost], getPosition: (p: P) => p, getFillColor: hexToRgb("#ff5a5f"), getRadius: 7, radiusUnits: "pixels" }),
      afterReap && reap && new ScatterplotLayer({ id: "reap", data: [reap], getPosition: (p: P) => p, getFillColor: hexToRgb("#ff5a5f"), getRadius: 8, radiusUnits: "pixels" }),
      new ScatterplotLayer({ id: "cur-halo", data: [cur(main)].filter(Boolean), getPosition: (p: P) => p, getFillColor: hexToRgb(color, 70), getRadius: 18, radiusUnits: "pixels" }),
      new ScatterplotLayer({ id: "cur", data: [cur(main), ...others.map(cur)].filter(Boolean), getPosition: (p: P) => p, getFillColor: [255, 255, 255, 255], getRadius: 5, radiusUnits: "pixels" }),
    ].filter(Boolean);
    overlay.current.setProps({ layers: layers as never[] });
  }, [d, t, tracks, main, lost, reap, dr, lstm, tStart, tEnd]);

  // 글자 표시
  useEffect(() => {
    const m = map.current;
    if (!m) return;
    markers.current.forEach((x) => x.remove());
    markers.current = [];
    const add = (pos: P | null, html: string, color: string, anchor: maplibregl.PositionAnchor, off: [number, number]) => {
      if (!pos) return;
      markers.current.push(new maplibregl.Marker({ element: label(html, color), anchor, offset: off }).setLngLat(pos).addTo(m));
    };
    const ev = d.event_details;
    if (d.type === "dark") {
      if (t >= tStart) add(lost, `${localTime(d.start_ts, offset, false)} 신호 소실`, "#ff5a5f", "top-right", [-8, 6]);
      if (t >= tEnd) {
        add(reap, `${localTime(d.end_ts, offset, false)} 재수신 위치`, "#ff7a7f", "left", [12, 0]);
        if (dr && reap) {
          const mid: P = [(dr[0] + reap[0]) / 2, (dr[1] + reap[1]) / 2];
          const el = label(`위치 오차 ${nm(dr, reap).toFixed(1)} NM`, "#ffd23f");
          el.style.cssText += ";border:1.5px solid #ffd23f;background:#1c1a0ecc;border-radius:6px;padding:4px 10px";
          markers.current.push(new maplibregl.Marker({ element: el, anchor: "top-left", offset: [10, 10] }).setLngLat(mid).addTo(m));
        }
      }
      if (t >= tStart) {
        add(lstm, `AI(LSTM) 예측 (${localTime(d.end_ts, offset, false)})${ev.pred_error_lstm_nm != null ? ` · 오차 ${Number(ev.pred_error_lstm_nm).toFixed(1)}NM` : ""}`, "#79a8ff", m.getContainer().clientWidth < 700 ? "left" : "bottom-right", m.getContainer().clientWidth < 700 ? [12, 0] : [-10, -8]);
        add(dr, "등속 예측 (판정 기준)", "#a9b8d3", "bottom-left", [8, -8]);
      }
    }
    for (const v of Object.keys(tracks)) {
      if (v === main) continue;
      const last = tracks[v][tracks[v].length - 1];
      add(last?.pos ?? null, d.type === "dark" ? `소실 구간 인근 저속 선박 ${v}` : v, "#c4b5fd", "left", [10, 0]);
    }
    // 학습 항로 이름은 범례로 표시 (지도 위 글자 겹침 방지)
  }, [d, t >= tStart, t >= tEnd, offset, tracks, main, lost, reap, dr, lstm]); // eslint-disable-line react-hooks/exhaustive-deps

  return <div ref={box} className="absolute inset-0" data-testid="detail-map" />;
}
