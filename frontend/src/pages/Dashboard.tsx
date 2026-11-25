import { useEffect, useState } from "react";
import { getJSON, MapConfig } from "../api";
import { useLive } from "../useLive";
import { Header } from "../components/Header";
import { KpiCards } from "../components/KpiCards";
import { LiveMap } from "../components/LiveMap";
import { AlertList } from "../components/AlertList";
import { HourlyChart, TypeBars } from "../components/Charts";

export function Dashboard() {
  const live = useLive(true);
  const [config, setConfig] = useState<MapConfig | null>(null);
  useEffect(() => {
    getJSON<MapConfig>("/map/config").then(setConfig).catch(() => undefined);
  }, []);
  const offset = config?.utc_offset_hours ?? 0;
  return (
    <div className="page">
      <Header
        title="SeaLens 해상 이상행위 관제 대시보드"
        subtitle={config?.region_name ?? ""}
        status={live.status}
        connected={live.connected}
        offset={offset}
        tz={config?.time_zone_label ?? "UTC"}
      />
      <KpiCards stats={live.stats} activeVessels={live.status?.running ? live.status.active_vessels : null} />
      <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,1fr)_clamp(300px,27vw,440px)] gap-3 2xl:gap-4 flex-1 min-h-0">
        <LiveMap config={config} vessels={live.vessels} version={live.version} alerts={live.alerts} />
        <AlertList alerts={live.alerts} />
      </div>
      <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,1fr)_clamp(300px,27vw,440px)] gap-3 2xl:gap-4 lg:h-[clamp(172px,22vh,230px)]">
        <HourlyChart stats={live.stats} />
        <TypeBars stats={live.stats} />
      </div>
    </div>
  );
}
