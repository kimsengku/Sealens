import { useEffect, useState } from "react";
import { getJSON, MapConfig } from "./api";

let cache: MapConfig | null = null;

export function useMapConfig(): MapConfig | null {
  const [cfg, setCfg] = useState<MapConfig | null>(cache);
  useEffect(() => {
    if (cache) return;
    getJSON<MapConfig>("/map/config")
      .then((c) => {
        cache = c;
        setCfg(c);
      })
      .catch(() => undefined);
  }, []);
  return cfg;
}
