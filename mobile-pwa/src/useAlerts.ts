// 경보 목록: 15초마다 조회 + WebSocket 새 경보 즉시 반영
import { useCallback, useEffect, useState } from "react";
import { getJSON, MList, setOffset, wsUrl } from "./api";

export interface LiveAlert {
  id: number;
  risk: number;
  type: string;
  vessels: string[];
  summary: string;
}

export function useAlerts() {
  const [list, setList] = useState<MList | null>(null);
  const [latest, setLatest] = useState<LiveAlert | null>(null);
  const refresh = useCallback(() => getJSON<MList>("/mobile/alerts?limit=60").then(setList).catch(() => undefined), []);

  useEffect(() => {
    getJSON<{ utc_offset_hours: number }>("/map/config").then((c) => setOffset(c.utc_offset_hours)).catch(() => undefined);
    refresh();
    const timer = window.setInterval(refresh, 15_000);
    let ws: WebSocket | null = null;
    let stop = false;
    const connect = () => {
      ws = new WebSocket(wsUrl());
      ws.onmessage = (ev) => {
        const m = JSON.parse(ev.data);
        if (m.type === "alert") {
          if (m.alert.risk >= 85) setLatest(m.alert);
          refresh();
        }
      };
      ws.onclose = () => !stop && window.setTimeout(connect, 3000);
    };
    connect();
    return () => {
      stop = true;
      window.clearInterval(timer);
      ws?.close();
    };
  }, [refresh]);

  return { list, latest, refresh };
}
