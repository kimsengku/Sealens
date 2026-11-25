// Natural Earth 10m 육지(world-atlas, 공개 데이터)를 감시 해역에 맞게 잘라 public/land.geojson 으로 저장.
// 실행: npm run land  (= node scripts/build-land.mjs <lon_min> <lat_min> <lon_max> <lat_max>)
import { readFileSync, writeFileSync } from "node:fs";
import { feature } from "topojson-client";
import bboxClip from "@turf/bbox-clip";

const [w, s, e, n] = process.argv.slice(2).map(Number);
const topo = JSON.parse(readFileSync(new URL("../node_modules/world-atlas/land-10m.json", import.meta.url)));
const land = feature(topo, topo.objects.land);
// 잘라낸 뒤 비어 있는 고리·다각형은 제거 (빈 다각형이 있으면 MapLibre가 오류를 냄)
const ringOk = (r) => Array.isArray(r) && r.length >= 4;
const polys = [];
for (const f of land.type === "FeatureCollection" ? land.features : [land]) {
  const g = bboxClip(f, [w, s, e, n]).geometry;
  const parts = g.type === "Polygon" ? [g.coordinates] : g.coordinates;
  for (const p of parts) {
    const rings = p.filter(ringOk);
    if (rings.length) polys.push(rings);
  }
}
const out = {
  type: "FeatureCollection",
  features: [{ type: "Feature", properties: {}, geometry: { type: "MultiPolygon", coordinates: polys } }],
};
writeFileSync(new URL("../public/land.geojson", import.meta.url), JSON.stringify(out));
console.log(`land.geojson: ${polys.length} polygons, ${JSON.stringify(out).length} bytes`);
