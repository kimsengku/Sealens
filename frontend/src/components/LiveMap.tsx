// 실시간 항적 지도: MapLibre(오프라인 해안선) + deck.gl(학습 항로·선박·경보 항적)
import { useEffect, useMemo, useRef, useState } from "react";
import maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { MapboxOverlay } from "@deck.gl/mapbox";
import { PathLayer, ScatterplotLayer, TextLayer } from "@deck.gl/layers";
import { PathStyleExtension } from "@deck.gl/extensions";
import { AlertDetail, AlertItem, getJSON, hexToRgb, MapConfig, TYPE_COLOR, Vessel } from "../api";

// geojson은 지도 작업 스레드에서 읽으므로 절대 주소여야 함 (TROUBLESHOOTING 15)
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

interface Props {
  config: MapConfig | null;
  vessels: Map<string, Vessel>;
  version: number;
  alerts: AlertItem[];
}

const dash = new PathStyleExtension({ dash: true });

export function LiveMap({ config, vessels, version, alerts }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const map = useRef<maplibregl.Map | null>(null);
  const overlay = useRef<MapboxOverlay | null>(null);
  const markers = useRef<maplibregl.Marker[]>([]);
  const [details, setDetails] = useState<Record<number, AlertDetail>>({});

  // 지도 생성 (한 번)
  useEffect(() => {
    if (!box.current || !config) return;
    const b = config.bbox;
    const m = new maplibregl.Map({
      container: box.current,
      style: STYLE(),
      center: [(b.lon_min + b.lon_max) / 2, (b.lat_min + b.lat_max) / 2],
      zoom: 7,
      attributionControl: false,
      dragRotate: false,
      maxBounds: LAND_BOUNDS, // 해안선 데이터 범위 밖은 보이지 않게
    });
    // 레이아웃이 잡힌 뒤 해역에 맞춤 (생성 순간에는 영역 크기가 0일 수 있음)
    const fit = () => {
      m.resize();
      m.fitBounds([[b.lon_min, b.lat_min], [b.lon_max, b.lat_max]], { padding: { top: 60, bottom: 20, left: 20, right: 20 }, duration: 0 });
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
  }, [config]);

  // 상위 경보 상세(항적·소실 지점) 불러오기
  const top = useMemo(() => alerts.filter((a) => a.id != null).slice(0, 6), [alerts]);
  useEffect(() => {
    top.forEach((a) => {
      if (a.id != null && !details[a.id]) {
        getJSON<AlertDetail>(`/alerts/${a.id}`)
          .then((d) => setDetails((prev) => ({ ...prev, [a.id as number]: d })))
          .catch(() => undefined);
      }
    });
  }, [top, details]);

  // 경보 선박 → 유형 (가장 위험한 경보 기준)
  const flagged = useMemo(() => {
    const f = new Map<string, AlertItem>();
    for (const a of alerts) for (const v of a.vessels) if (!f.has(v)) f.set(v, a);
    return f;
  }, [alerts]);

  // deck.gl 레이어 갱신
  useEffect(() => {
    if (!overlay.current || !config) return;
    const all = Array.from(vessels.values());
    const normal = all.filter((v) => !flagged.has(v.id));
    const hot = all.filter((v) => flagged.has(v.id));
    const routes = config.routes.features;
    const shown = top.map((a) => (a.id != null ? details[a.id] : undefined)).filter(Boolean) as AlertDetail[];
    const trackPaths = shown.flatMap((d) =>
      Object.entries(d.tracks).map(([vid, pts]) => ({
        path: pts.map((p) => [p[2], p[1]] as [number, number]),
        color: hexToRgb(d.vessels.includes(vid) ? TYPE_COLOR[d.type] : "#a78bfa", 230),
      })),
    );
    const darkGaps = shown.filter((d) => d.type === "dark" && d.points);
    const z = config.focus_zone.bbox;
    overlay.current.setProps({
      layers: [
        new PathLayer({
          id: "routes",
          data: routes,
          getPath: (f: (typeof routes)[number]) => f.geometry.coordinates,
          getColor: [31, 79, 160, 120],
          getWidth: 8,
          widthUnits: "pixels",
          capRounded: true,
          jointRounded: true,
        }),
        new PathLayer({
          id: "routes-core",
          data: routes,
          getPath: (f: (typeof routes)[number]) => f.geometry.coordinates,
          getColor: [96, 140, 220, 120],
          getWidth: 1,
          widthUnits: "pixels",
        }),
        new TextLayer({
          id: "route-arrows",
          data: routes,
          characterSet: ["➤"],
          getText: () => "➤",
          getPosition: (f: (typeof routes)[number]) => f.geometry.coordinates[Math.floor(f.geometry.coordinates.length / 2)],
          getAngle: (f: (typeof routes)[number]) => 90 - f.properties.course,
          getSize: 11,
          getColor: [140, 175, 235, 170],
        }),
        new PathLayer({
          id: "focus-zone",
          data: [{ path: [[z.lon_min, z.lat_min], [z.lon_max, z.lat_min], [z.lon_max, z.lat_max], [z.lon_min, z.lat_max], [z.lon_min, z.lat_min]] as [number, number][] }],
          getPath: (d: { path: [number, number][] }) => d.path,
          getColor: [167, 139, 250, 200],
          getWidth: 1.5,
          widthUnits: "pixels",
          getDashArray: [6, 4],
          extensions: [dash],
        }),
        new ScatterplotLayer({
          id: "vessels",
          data: normal,
          getPosition: (v: Vessel) => [v.lon, v.lat],
          getFillColor: [143, 163, 196, 170],
          getRadius: 2.2,
          radiusUnits: "pixels",
          updateTriggers: { getPosition: version },
        }),
        new PathLayer({
          id: "alert-tracks",
          data: trackPaths,
          getPath: (d: { path: [number, number][] }) => d.path,
          getColor: (d: { color: [number, number, number, number] }) => d.color,
          getWidth: 2.2,
          widthUnits: "pixels",
        }),
        new PathLayer({
          id: "dark-gaps",
          data: darkGaps,
          getPath: (d: AlertDetail) => [
            [d.points!.lost[1], d.points!.lost[0]],
            [d.points!.reappear[1], d.points!.reappear[0]],
          ],
          getColor: hexToRgb("#ff5a5f", 230),
          getWidth: 2,
          widthUnits: "pixels",
          getDashArray: [4, 4],
          extensions: [dash],
        }),
        new ScatterplotLayer({
          id: "predicted",
          data: darkGaps,
          getPosition: (d: AlertDetail) => [d.points!.predicted[1], d.points!.predicted[0]],
          getRadius: 6,
          radiusUnits: "pixels",
          stroked: true,
          filled: false,
          getLineColor: hexToRgb("#4f8cff"),
          lineWidthMinPixels: 2,
        }),
        new ScatterplotLayer({
          id: "hot-halo",
          data: hot,
          getPosition: (v: Vessel) => [v.lon, v.lat],
          getFillColor: (v: Vessel) => hexToRgb(TYPE_COLOR[flagged.get(v.id)!.type], 55),
          getRadius: 22,
          radiusUnits: "pixels",
          updateTriggers: { getPosition: version, getFillColor: alerts },
        }),
        new ScatterplotLayer({
          id: "hot",
          data: hot,
          getPosition: (v: Vessel) => [v.lon, v.lat],
          getFillColor: (v: Vessel) => hexToRgb(TYPE_COLOR[flagged.get(v.id)!.type]),
          getRadius: 5,
          radiusUnits: "pixels",
          updateTriggers: { getPosition: version, getFillColor: alerts },
        }),
      ],
    });
  }, [config, vessels, version, flagged, top, details, alerts]);

  // 경보 말풍선 (상위 4건)
  useEffect(() => {
    const m = map.current;
    if (!m || !config) return;
    markers.current.forEach((x) => x.remove());
    markers.current = [];
    const z = config.focus_zone;
    const zoneLabel = document.createElement("div");
    zoneLabel.className = "text-[12px] text-violet-300/90";
    zoneLabel.textContent = z.name;
    markers.current.push(new maplibregl.Marker({ element: zoneLabel, anchor: "top-left", offset: [6, 6] })
      .setLngLat([z.bbox.lon_min, z.bbox.lat_max]).addTo(m));
    // 위치가 있는 행동 이상만, 화면에서 말풍선이 겹치면(가로 170px·세로 60px 이내) 위험도 높은 것 하나만
    const big = window.innerWidth >= 1536; // 큰 화면만 말풍선 4개·큰 글자
    const placed: { a: AlertItem; x: number; y: number }[] = [];
    for (const a of alerts) {
      if (a.type === "static_mismatch") continue;
      const { x, y } = m.project([a.lon, a.lat]);
      if (placed.some((p) => Math.abs(p.x - x) < (big ? 170 : 140) && Math.abs(p.y - y) < (big ? 60 : 48))) continue;
      placed.push({ a, x, y });
      if (placed.length >= (big ? 4 : 3)) break;
    }
    for (const { a } of placed) {
      const el = document.createElement("div");
      const c = TYPE_COLOR[a.type];
      el.style.cssText = `border:1.5px solid ${c};background:#0f1a2e;color:#e6edf7;border-radius:8px;padding:${big ? "6px 10px" : "4px 8px"};font-size:${big ? 12 : 11}px;line-height:1.35;white-space:nowrap;cursor:pointer`;
      el.innerHTML = `<div style="color:${c};font-weight:700;font-size:${big ? 13 : 11.5}px">⚠ ${a.type_name}</div><div>${a.vessels.join(" ↔ ")} · 위험도 ${a.risk}</div>`;
      el.onclick = () => a.id && (window.location.href = `/alerts/${a.id}`);
      markers.current.push(new maplibregl.Marker({ element: el, anchor: "bottom", offset: [0, -14] }).setLngLat([a.lon, a.lat]).addTo(m));
    }
  }, [alerts, config]);

  return (
    <div className="card relative overflow-hidden h-[460px] lg:h-full">
      <div ref={box} className="absolute inset-0" data-testid="live-map" />
      <div className="absolute left-3 top-3 bg-bg/90 border border-line rounded-lg px-3 py-1.5 2xl:px-4 2xl:py-2 text-sm 2xl:text-base font-semibold">실시간 항적 지도</div>
      <div className="hidden md:flex absolute right-3 top-3 max-w-[calc(100%-180px)] bg-bg/90 border border-line rounded-lg px-3 py-1.5 2xl:px-4 2xl:py-2 flex-wrap justify-end gap-x-3 gap-y-1 text-[11.5px] 2xl:text-[13px]">
        {[["정상", "#8fa3c4"], ["신호 소실", TYPE_COLOR.dark], ["접선·배회", TYPE_COLOR.loitering], ["항로 이탈", TYPE_COLOR.deviation], ["학습된 정상 항로", "#1f4fa0"]].map(([n, c]) => (
          <span key={n} className="flex items-center gap-1.5">
            <span className="w-3 h-3 rounded-sm" style={{ background: c }} />
            {n}
          </span>
        ))}
      </div>
      <div className="absolute right-3 bottom-2 text-[10px] 2xl:text-[11px] text-muted/80 hidden md:block">※ 과거 NOAA AIS를 시간순으로 재생 · 선박명은 가상 ID · 해안선 Natural Earth</div>
    </div>
  );
}
