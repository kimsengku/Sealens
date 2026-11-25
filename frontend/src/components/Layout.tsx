import { NavLink, useLocation } from "react-router-dom";
import { ReactNode } from "react";

const MENU = [
  { to: "/", label: "관제", match: undefined as string | undefined },
  { to: "/analysis", label: "분석", match: "/alerts" },
  { to: "/history", label: "이력" },
  { to: "/stats", label: "통계" },
  { to: "/settings", label: "설정" },
];

export function Layout({ children }: { children: ReactNode }) {
  const loc = useLocation();
  return (
    <div className="flex min-h-screen lg:h-screen lg:overflow-hidden">
      <aside className="w-[72px] shrink-0 border-r border-line bg-bg flex flex-col items-center py-4 gap-3">
        <div className="w-11 h-11 rounded-xl bg-gradient-to-br from-sky-500 to-teal-400 grid place-items-center font-bold text-white text-sm mb-4">
          SL
        </div>
        {MENU.map((m) => (
          <NavLink
            key={m.to}
            to={m.to}
            end={m.to === "/"}
            className={({ isActive: a }) => { const isActive = a || (!!m.match && loc.pathname.startsWith(m.match)); return (
              `w-14 py-2.5 rounded-xl text-center text-[13px] ${isActive ? "bg-panel2 text-sky-300" : "text-muted hover:text-ink"}`); }
            }
          >
            {m.label}
          </NavLink>
        ))}
      </aside>
      <main className="flex-1 min-w-0 lg:overflow-y-auto">{children}</main>
    </div>
  );
}
