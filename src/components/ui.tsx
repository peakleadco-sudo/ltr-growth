import type { ReactNode } from "react";

export const pct = (x?: number | null, d = 1) =>
  x === null || x === undefined || Number.isNaN(x) ? "—" : `${(100 * x).toFixed(d)}%`;
export const num = (x?: number | null, d = 1) =>
  x === null || x === undefined || Number.isNaN(x) ? "—" : x.toFixed(d);
export const signed = (x?: number | null, d = 1) =>
  x === null || x === undefined || Number.isNaN(x) ? "—" : `${x > 0 ? "+" : ""}${x.toFixed(d)}`;
export const teamCode = (id?: string | null) => (id ? id.split("-").slice(1).join("-") : "—");

export function fmtTime(iso?: string | null) {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleString("en-US", {
    timeZone: "UTC",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }) + " UTC";
}

export function ago(iso?: string | null) {
  if (!iso) return "never";
  const t = new Date(iso).getTime();
  if (Number.isNaN(t)) return "never";
  const h = (Date.now() - t) / 3.6e6;
  if (h < 1) return `${Math.max(0, Math.round(h * 60))} min ago`;
  if (h < 48) return `${h.toFixed(1)} h ago`;
  return `${(h / 24).toFixed(1)} days ago`;
}

export function PageHeader({ title, subtitle, children }: { title: string; subtitle?: ReactNode; children?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-xl font-semibold">{title}</h1>
        {subtitle && <p className="muted mt-1 text-sm">{subtitle}</p>}
      </div>
      {children}
    </div>
  );
}

export function Stat({ label, value, hint }: { label: string; value: ReactNode; hint?: ReactNode }) {
  return (
    <div className="card">
      <div className="muted text-xs">{label}</div>
      <div className="num mt-1 text-2xl font-semibold">{value}</div>
      {hint && <div className="muted mt-1 text-xs">{hint}</div>}
    </div>
  );
}

const tones = {
  good: "var(--good)",
  warn: "var(--warn)",
  bad: "var(--bad)",
  info: "var(--accent)",
  muted: "var(--muted)",
} as const;

export function Badge({ tone = "muted", children }: { tone?: keyof typeof tones; children: ReactNode }) {
  return (
    <span
      className="inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium"
      style={{ color: tones[tone], border: `1px solid ${tones[tone]}` }}
    >
      {children}
    </span>
  );
}

export function statusTone(s?: string | null): keyof typeof tones {
  if (!s) return "muted";
  if (["operational", "ok", "published", "champion"].includes(s)) return "good";
  if (["failing", "failed", "error", "fail", "INSUFFICIENT VERIFIED DATA", "insufficient_data"].includes(s)) return "bad";
  if (["not_configured", "warning", "challenger", "untested"].includes(s)) return "warn";
  return "muted";
}

export function ErrorBox({ error }: { error: string }) {
  return (
    <div className="card" style={{ borderColor: "var(--bad)" }}>
      <p className="text-sm font-medium" style={{ color: "var(--bad)" }}>
        Data unavailable
      </p>
      <p className="muted mt-1 text-sm">{error}</p>
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="muted py-6 text-center text-sm">{children}</p>;
}

export function Skeleton({ rows = 4 }: { rows?: number }) {
  return (
    <div className="card space-y-2">
      {Array.from({ length: rows }).map((_, i) => (
        <div key={i} className="h-4 animate-pulse rounded" style={{ background: "var(--surface-2)" }} />
      ))}
    </div>
  );
}

export function SportTabs({ current, base, extra = "" }: { current: string; base: string; extra?: string }) {
  return (
    <div className="flex gap-1">
      {["NFL", "NBA"].map((s) => (
        <a
          key={s}
          href={`${base}?sport=${s}${extra}`}
          className="rounded-md px-3 py-1.5 text-sm"
          style={{
            background: s === current ? "var(--accent)" : "var(--surface-2)",
            color: s === current ? "#fff" : "var(--foreground)",
          }}
        >
          {s}
        </a>
      ))}
    </div>
  );
}
