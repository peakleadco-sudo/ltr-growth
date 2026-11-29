"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Activity,
  BarChart3,
  Boxes,
  CalendarDays,
  FlaskConical,
  History,
  PlugZap,
  Swords,
  User,
} from "lucide-react";

const items = [
  { href: "/", label: "Daily Overview", icon: CalendarDays },
  { href: "/matchup", label: "Matchup Analyzer", icon: Swords },
  { href: "/players", label: "Player Analytics", icon: User },
  { href: "/history", label: "Prediction History", icon: History },
  { href: "/performance", label: "Performance", icon: BarChart3 },
  { href: "/simulate", label: "Simulation Center", icon: FlaskConical },
  { href: "/models", label: "Models", icon: Boxes },
  { href: "/integrations", label: "Integrations", icon: PlugZap },
];

export function Nav() {
  const path = usePathname();
  if (path === "/login") return null;
  return (
    <aside
      className="border-b md:w-56 md:shrink-0 md:border-r md:border-b-0"
      style={{ borderColor: "var(--border)", background: "var(--surface)" }}
    >
      <div className="flex items-center gap-2 px-4 py-4">
        <Activity size={18} style={{ color: "var(--accent)" }} />
        <span className="font-semibold">Sports Intelligence</span>
      </div>
      <nav className="flex gap-1 overflow-x-auto px-2 pb-3 md:flex-col md:overflow-visible">
        {items.map(({ href, label, icon: Icon }) => {
          const active = href === "/" ? path === "/" : path.startsWith(href);
          return (
            <Link
              key={href}
              href={href}
              className="flex shrink-0 items-center gap-2 rounded-md px-3 py-2 text-sm"
              style={{
                background: active ? "var(--surface-2)" : "transparent",
                color: active ? "var(--foreground)" : "var(--muted)",
              }}
            >
              <Icon size={16} />
              {label}
            </Link>
          );
        })}
      </nav>
      <p className="muted hidden px-4 pb-4 text-xs md:block">
        Research &amp; simulation only. Probabilities are estimates, never guarantees. No wagering.
      </p>
    </aside>
  );
}
