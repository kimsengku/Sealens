// 실시간 재생 상태: WebSocket(위치·경보) + 주기적 KPI 조회. 재생이 멈춰 있으면 자동으로 시작.
import { useEffect, useRef, useState } from "react";
import { AlertItem, getJSON, LiveStats, postJSON, ReplayStatus, Vessel, wsUrl } from "./api";

export interface LiveState {
  connected: boolean;
  status: ReplayStatus | null;
  vessels: Map<string, Vessel>;
  alerts: AlertItem[];
  stats: LiveStats | null;
  version: number; // 위치가 바뀔 때마다 증가 (지도 다시 그리기용)
}

export function useLive(autoStart = true): LiveState {
  const vessels = useRef(new Map<string, Vessel>());
  const [version, setVersion] = useState(0);
  const [connected, setConnected] = useState(false);
  const [status, setStatus] = useState<ReplayStatus | null>(null);
  const [alerts, setAlerts] = useState<AlertItem[]>([]);
  const [stats, setStats] = useState<LiveStats | null>(null);

  const refreshStats = () => getJSON<LiveStats>("/stats/live").then(setStats).catch(() => undefined);

  useEffect(() => {
    let ws: WebSocket | null = null;
    let closed = false;
    let retry: number | undefined;

    const upsertAlert = (a: AlertItem) =>
      setAlerts((prev) => [a, ...prev.filter((x) => x.id !== a.id)].sort((x, y) => y.risk - x.risk).slice(0, 100));

    const connect = () => {
      ws = new WebSocket(wsUrl());
      ws.onopen = () => setConnected(true);
      ws.onclose = () => {
        setConnected(false);
        if (!closed) retry = window.setTimeout(connect, 2000);
      };
      ws.onmessage = (ev) => {
        const m = JSON.parse(ev.data);
        if (m.type === "snapshot") {
          vessels.current = new Map((m.vessels as Vessel[]).map((v) => [v.id, v]));
          setAlerts(m.alerts as AlertItem[]);
          setStatus(m.status);
          setVersion((x) => x + 1);
          refreshStats();
        } else if (m.type === "positions") {
          for (const v of m.vessels as Vessel[]) vessels.current.set(v.id, v);
          setStatus((s) => (s ? { ...s, clock: m.clock } : s));
          setVersion((x) => x + 1);
        } else if (m.type === "alert") {
          upsertAlert(m.alert as AlertItem);
          refreshStats();
        } else if (m.type === "status") {
          setStatus(m);
        }
      };
    };
    connect();

    (async () => {
      try {
        const st = await getJSON<ReplayStatus>("/replay/status");
        setStatus(st);
        if (autoStart && !st.running && !st.loading) await postJSON("/replay/start", { if_not_running: true });
        else {
          const live = await getJSON<AlertItem[]>("/alerts?source=live&limit=100");
          setAlerts(live);
        }
      } catch {
        /* 백엔드 준비 전이면 WebSocket 재연결이 처리 */
      }
      refreshStats();
    })();
    const timer = window.setInterval(refreshStats, 10_000);
    return () => {
      closed = true;
      window.clearInterval(timer);
      window.clearTimeout(retry);
      ws?.close();
    };
  }, [autoStart]);

  return { connected, status, vessels: vessels.current, alerts, stats, version };
}
