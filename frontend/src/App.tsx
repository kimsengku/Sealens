import { BrowserRouter, Route, Routes, useParams } from "react-router-dom";
import { Layout } from "./components/Layout";
import { Dashboard } from "./pages/Dashboard";

function Placeholder({ title }: { title: string }) {
  const { id } = useParams();
  return (
    <div className="p-10 text-muted">
      {title} {id ? `#${id}` : ""} — 다음 단계에서 구현
    </div>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <Layout>
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/alerts/:id" element={<Placeholder title="이상 선박 상세 분석 (Phase 9)" />} />
          <Route path="*" element={<Placeholder title="준비 중인 메뉴" />} />
        </Routes>
      </Layout>
    </BrowserRouter>
  );
}
