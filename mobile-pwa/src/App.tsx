// SeaLens 모바일 알림 앱 (목업 3)
import { BrowserRouter, NavLink, Route, Routes, useLocation } from "react-router-dom";
import { useAlerts } from "./useAlerts";
import { AlertsScreen } from "./screens/AlertsScreen";
import { DetailScreen } from "./screens/DetailScreen";
import { MapScreen, SettingsScreen, TrackingScreen } from "./screens/OtherScreens";

const TABS = [
  { to: "/", label: "경보" },
  { to: "/map", label: "지도" },
  { to: "/tracking", label: "추적 선박" },
  { to: "/settings", label: "설정" },
];

function TabBar() {
  const loc = useLocation();
  return (
    <nav className="shrink-0 border-t border-line bg-bg grid grid-cols-4 pb-[env(safe-area-inset-bottom)]">
      {TABS.map((t) => {
        const on = t.to === "/" ? loc.pathname === "/" || loc.pathname.startsWith("/alerts") : loc.pathname.startsWith(t.to);
        return (
          <NavLink key={t.to} to={t.to} className={`py-4 text-center text-[15px] flex items-center justify-center gap-1.5 ${on ? "text-sky-300 font-semibold" : "text-muted"}`}>
            {on && <span className="w-2.5 h-2.5 rounded-full bg-info" />}
            {t.label}
          </NavLink>
        );
      })}
    </nav>
  );
}

function Shell() {
  const { list, latest } = useAlerts();
  return (
    <div className="h-full max-w-[440px] mx-auto flex flex-col bg-bg">
      <div className="flex-1 overflow-y-auto">
        <Routes>
          <Route path="/" element={<AlertsScreen list={list} latest={latest} />} />
          <Route path="/alerts/:id" element={<DetailScreen />} />
          <Route path="/map" element={<MapScreen list={list} />} />
          <Route path="/tracking" element={<TrackingScreen list={list} />} />
          <Route path="/settings" element={<SettingsScreen />} />
        </Routes>
      </div>
      <TabBar />
    </div>
  );
}

export default function App() {
  return (
    <BrowserRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <Shell />
    </BrowserRouter>
  );
}
