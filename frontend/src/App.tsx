import { useEffect, useState } from "react";

type Health = { status: string; db: { ok: boolean; postgis?: string; error?: string } };

export default function App() {
  const [health, setHealth] = useState<Health | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetch("/api/health")
      .then((r) => r.json())
      .then(setHealth)
      .catch((e) => setError(String(e)));
  }, []);

  return (
    <main style={{ padding: 24 }}>
      <h1>SeaLens 해상 이상행위 관제 대시보드</h1>
      <p style={{ color: "var(--muted)" }}>Phase 1 뼈대 화면 — 백엔드 연결 상태 확인용</p>
      <section style={{ background: "var(--panel)", padding: 16, borderRadius: 12, maxWidth: 420 }}>
        {error && <p style={{ color: "var(--danger)" }}>백엔드 연결 실패: {error}</p>}
        {!error && !health && <p>확인 중…</p>}
        {health && (
          <ul data-testid="health">
            <li>API: {health.status}</li>
            <li>DB: {health.db.ok ? `연결됨 (PostGIS ${health.db.postgis})` : `연결 안 됨 (${health.db.error})`}</li>
          </ul>
        )}
      </section>
    </main>
  );
}
