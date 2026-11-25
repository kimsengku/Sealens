import { BrowserRouter, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { Dashboard } from "./pages/Dashboard";
import { AlertDetail, AnalysisIndex } from "./pages/AlertDetail";
import { History } from "./pages/History";
import { Settings } from "./pages/Settings";
import { Stats } from "./pages/Stats";

function Placeholder() {
  return <div className="p-10 text-muted">준비 중인 메뉴입니다. (관제·분석 화면을 이용해 주세요)</div>;
}

export default function App() {
  return (
    <BrowserRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <Layout>
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/analysis" element={<AnalysisIndex />} />
          <Route path="/alerts/:id" element={<AlertDetail />} />
          <Route path="/history" element={<History />} />
          <Route path="/stats" element={<Stats />} />
          <Route path="/settings" element={<Settings />} />
          <Route path="*" element={<Placeholder />} />
        </Routes>
      </Layout>
    </BrowserRouter>
  );
}
