// 하단 탭: 지도 · 추적 선박 · 설정
import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { MList, send, TYPE_COLOR } from "../api";
import { currentSubscription, disablePush, enablePush, pushSupported } from "../push";
import { AlertCard } from "./AlertsScreen";

export function MapScreen({ list }: { list: MList | null }) {
  const box = useRef<HTMLDivElement>(null);
  const map = useRef<maplibregl.Map | null>(null);
  const nav = useNavigate();
  useEffect(() => {
    if (!box.current) return;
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
      center: [-118.6, 33.7],
      zoom: 7,
      attributionControl: false,
    });
    map.current = m;
    return () => m.remove();
  }, []);
  useEffect(() => {
    const m = map.current;
    if (!m || !list) return;
    const ms = list.alerts.slice(0, 40).map((a) => {
      const el = document.createElement("div");
      el.style.cssText = `width:16px;height:16px;border-radius:50%;background:${TYPE_COLOR[a.type]};border:2px solid #fff;box-shadow:0 0 10px ${TYPE_COLOR[a.type]}`;
      el.onclick = () => nav(`/alerts/${a.id}`);
      return new maplibregl.Marker({ element: el }).setLngLat([a.lon, a.lat]).addTo(m);
    });
    return () => ms.forEach((x) => x.remove());
  }, [list, nav]);
  return (
    <div className="px-4 pt-3 pb-4 flex flex-col gap-3 h-full">
      <h1 className="text-[24px] font-bold">경보 지도</h1>
      <div ref={box} className="flex-1 min-h-[520px] rounded-2xl overflow-hidden border border-line" />
    </div>
  );
}

export function TrackingScreen({ list }: { list: MList | null }) {
  const nav = useNavigate();
  const items = (list?.alerts ?? []).filter((a) => ["tracking", "dispatched", "vhf"].includes(a.status));
  return (
    <div className="px-4 pt-3 pb-4 flex flex-col gap-3">
      <h1 className="text-[24px] font-bold">추적 선박</h1>
      <div className="text-muted text-sm">집중 추적·출동·VHF 호출 중인 경보</div>
      {items.length === 0 && <div className="text-muted text-sm py-8 text-center">추적 중인 선박이 없습니다.</div>}
      {items.map((a) => <AlertCard key={a.id} a={a} onClick={() => nav(`/alerts/${a.id}`)} />)}
    </div>
  );
}

export function SettingsScreen() {
  const [msg, setMsg] = useState("");
  const [subscribed, setSubscribed] = useState(false);
  const [perm, setPerm] = useState(typeof Notification !== "undefined" ? Notification.permission : "unsupported");
  useEffect(() => {
    currentSubscription().then((s) => setSubscribed(!!s)).catch(() => undefined);
  }, []);
  const toggle = async () => {
    try {
      setMsg(subscribed ? await disablePush() : await enablePush());
      setSubscribed(!!(await currentSubscription()));
      setPerm(Notification.permission);
    } catch (e) {
      setMsg(`오류: ${e}`);
    }
  };
  const test = async () => {
    const r = await send<{ sent: number; subscriptions: number; failed: number }>("/push/test", "POST");
    setMsg(`테스트 발송: 구독 ${r.subscriptions}건 중 성공 ${r.sent}건, 실패 ${r.failed}건`);
  };
  return (
    <div className="px-4 pt-3 pb-4 flex flex-col gap-4">
      <h1 className="text-[24px] font-bold">설정</h1>
      <div className="card p-4 flex flex-col gap-3">
        <div className="font-semibold">고위험 경보 푸시 알림</div>
        <div className="text-muted text-sm">위험도 85 이상(매우 높음) 경보가 발생하면 이 기기로 알림을 보냅니다.</div>
        <div className="text-sm">브라우저 지원: {pushSupported() ? "지원" : "미지원"} · 권한: {perm} · 구독: {subscribed ? "켜짐" : "꺼짐"}</div>
        <button onClick={toggle} className={`rounded-2xl py-3 font-semibold ${subscribed ? "bg-panel2 border border-line" : "bg-info text-white"}`} data-testid="push-toggle">
          {subscribed ? "알림 끄기" : "알림 받기"}
        </button>
        <button onClick={test} disabled={!subscribed} className="rounded-2xl py-3 font-semibold border border-line disabled:opacity-40" data-testid="push-test">
          테스트 알림 보내기
        </button>
        {msg && <div className="text-sm text-sky-300" data-testid="push-msg">{msg}</div>}
      </div>
    </div>
  );
}
