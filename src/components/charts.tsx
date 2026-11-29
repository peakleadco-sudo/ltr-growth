"use client";

import { useState } from "react";

/* Lightweight SVG charts. Colors come from validated tokens (--chart-1, --chart-2);
   every chart has hover tooltips, a legend for >=2 series, and a table view nearby. */

type Tip = { x: number; y: number; lines: string[] } | null;

function Tooltip({ tip }: { tip: Tip }) {
  if (!tip) return null;
  return (
    <div
      className="pointer-events-none absolute z-10 rounded-md px-2 py-1 text-xs shadow"
      style={{ left: tip.x + 12, top: tip.y - 10, background: "var(--surface-2)", border: "1px solid var(--border)" }}
    >
      {tip.lines.map((l, i) => (
        <div key={i} className={i === 0 ? "font-medium" : "muted num"}>
          {l}
        </div>
      ))}
    </div>
  );
}

export type ReliabilityBin = { mean_pred: number; observed: number; n: number; observed_ci95?: number[] };

export function ReliabilityChart({ bins, title }: { bins: ReliabilityBin[]; title?: string }) {
  const [tip, setTip] = useState<Tip>(null);
  const W = 320, H = 300, P = 36;
  const sx = (v: number) => P + v * (W - P - 10);
  const sy = (v: number) => H - P - v * (H - P - 10);
  const maxN = Math.max(1, ...bins.map((b) => b.n));
  return (
    <div className="relative">
      {title && <div className="mb-1 text-sm font-medium">{title}</div>}
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full max-w-sm" role="img" aria-label="Reliability diagram">
        {[0, 0.25, 0.5, 0.75, 1].map((t) => (
          <g key={t}>
            <line x1={sx(0)} x2={sx(1)} y1={sy(t)} y2={sy(t)} stroke="var(--chart-grid)" />
            <text x={P - 6} y={sy(t) + 4} fontSize="10" textAnchor="end" fill="var(--muted)">{t * 100}%</text>
            <text x={sx(t)} y={H - P + 14} fontSize="10" textAnchor="middle" fill="var(--muted)">{t * 100}%</text>
          </g>
        ))}
        <line x1={sx(0)} y1={sy(0)} x2={sx(1)} y2={sy(1)} stroke="var(--muted)" strokeDasharray="4 4" />
        <text x={sx(0.5)} y={H - 4} fontSize="10" textAnchor="middle" fill="var(--muted)">Forecast probability</text>
        <text x={10} y={sy(0.5)} fontSize="10" textAnchor="middle" fill="var(--muted)" transform={`rotate(-90 10 ${sy(0.5)})`}>Observed frequency</text>
        {bins.map((b, i) => {
          const ci = b.observed_ci95 ?? [b.observed, b.observed];
          const r = 4 + 5 * Math.sqrt(b.n / maxN);
          return (
            <g key={i}>
              <line x1={sx(b.mean_pred)} x2={sx(b.mean_pred)} y1={sy(ci[0])} y2={sy(ci[1])} stroke="var(--chart-1)" strokeWidth={2} />
              <circle cx={sx(b.mean_pred)} cy={sy(b.observed)} r={r} fill="var(--chart-1)" stroke="var(--surface)" strokeWidth={2} />
              <circle
                cx={sx(b.mean_pred)} cy={sy(b.observed)} r={r + 8} fill="transparent"
                onMouseMove={(e) => {
                  const box = (e.currentTarget.ownerSVGElement as SVGSVGElement).getBoundingClientRect();
                  setTip({ x: e.clientX - box.left, y: e.clientY - box.top, lines: [
                    `Forecast ${(100 * b.mean_pred).toFixed(1)}%`,
                    `Observed ${(100 * b.observed).toFixed(1)}% (95% CI ${(100 * ci[0]).toFixed(0)}–${(100 * ci[1]).toFixed(0)}%)`,
                    `${b.n} games`] });
                }}
                onMouseLeave={() => setTip(null)}
              />
            </g>
          );
        })}
      </svg>
      <Tooltip tip={tip} />
      <p className="muted text-xs">Dashed line = perfect calibration. Dot size = number of games; bars = 95% interval.</p>
    </div>
  );
}

export type Series = { name: string; points: { x: number; y: number }[] };

export function LineChart({ series, yLabel, decimals = 3 }: {
  series: Series[]; yLabel: string; decimals?: number;
}) {
  const format = (v: number) => v.toFixed(decimals);
  const [hx, setHx] = useState<number | null>(null);
  const [tip, setTip] = useState<Tip>(null);
  const colors = ["var(--chart-1)", "var(--chart-2)"];
  const all = series.flatMap((s) => s.points);
  if (!all.length) return null;
  const xs = [...new Set(all.map((p) => p.x))].sort((a, b) => a - b);
  let lo = Math.min(...all.map((p) => p.y)), hi = Math.max(...all.map((p) => p.y));
  const pad = (hi - lo) * 0.1 || 0.01;
  lo -= pad; hi += pad;
  const W = 640, H = 240, PL = 48, PR = 90, PT = 10, PB = 28;
  const sx = (x: number) => PL + ((x - xs[0]) / Math.max(1, xs[xs.length - 1] - xs[0])) * (W - PL - PR);
  const sy = (y: number) => PT + (1 - (y - lo) / (hi - lo)) * (H - PT - PB);
  const ticks = Array.from({ length: 4 }, (_, i) => lo + ((i + 0.5) * (hi - lo)) / 4);
  return (
    <div className="relative">
      {series.length > 1 && (
        <div className="mb-2 flex flex-wrap gap-3 text-xs">
          {series.map((s, i) => (
            <span key={s.name} className="flex items-center gap-1">
              <span className="inline-block h-0.5 w-4" style={{ background: colors[i % 2], height: 2 }} />
              {s.name}
            </span>
          ))}
        </div>
      )}
      <svg
        viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label={yLabel}
        onMouseMove={(e) => {
          const box = e.currentTarget.getBoundingClientRect();
          const px = ((e.clientX - box.left) / box.width) * W;
          const nearest = xs.reduce((a, b) => (Math.abs(sx(b) - px) < Math.abs(sx(a) - px) ? b : a), xs[0]);
          setHx(nearest);
          setTip({ x: e.clientX - box.left, y: e.clientY - box.top, lines: [String(nearest), ...series.map((s) => {
            const p = s.points.find((q) => q.x === nearest);
            return `${s.name}: ${p ? format(p.y) : "—"}`;
          })] });
        }}
        onMouseLeave={() => { setHx(null); setTip(null); }}
      >
        {ticks.map((t) => (
          <g key={t}>
            <line x1={PL} x2={W - PR} y1={sy(t)} y2={sy(t)} stroke="var(--chart-grid)" />
            <text x={PL - 6} y={sy(t) + 4} fontSize="10" textAnchor="end" fill="var(--muted)">{format(t)}</text>
          </g>
        ))}
        {xs.map((x) => (
          <text key={x} x={sx(x)} y={H - 8} fontSize="10" textAnchor="middle" fill="var(--muted)">{x}</text>
        ))}
        {hx !== null && <line x1={sx(hx)} x2={sx(hx)} y1={PT} y2={H - PB} stroke="var(--muted)" strokeDasharray="3 3" />}
        {series.map((s, i) => {
          const pts = [...s.points].sort((a, b) => a.x - b.x);
          const d = pts.map((p, j) => `${j ? "L" : "M"}${sx(p.x)},${sy(p.y)}`).join(" ");
          const last = pts[pts.length - 1];
          return (
            <g key={s.name}>
              <path d={d} fill="none" stroke={colors[i % 2]} strokeWidth={2} />
              {pts.map((p) => (
                <circle key={p.x} cx={sx(p.x)} cy={sy(p.y)} r={hx === p.x ? 5 : 3} fill={colors[i % 2]} stroke="var(--surface)" strokeWidth={2} />
              ))}
              <text x={sx(last.x) + 8} y={sy(last.y) + 4} fontSize="10" fill="var(--foreground)">{s.name}</text>
            </g>
          );
        })}
      </svg>
      <Tooltip tip={tip} />
    </div>
  );
}

export function DistributionBars({ data, xLabel, highlightZero = true }: {
  data: { x: number; p: number }[]; xLabel: string; highlightZero?: boolean;
}) {
  const [tip, setTip] = useState<Tip>(null);
  if (!data.length) return null;
  const W = 640, H = 200, P = 28;
  const xs = data.map((d) => d.x);
  const lo = Math.min(...xs), hi = Math.max(...xs);
  const maxP = Math.max(...data.map((d) => d.p));
  const bw = Math.max(2, (W - 2 * P) / (hi - lo + 1) - 2);
  const sx = (x: number) => P + ((x - lo) / Math.max(1, hi - lo)) * (W - 2 * P - bw);
  return (
    <div className="relative">
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label={xLabel}>
        <line x1={P} x2={W - P} y1={H - P} y2={H - P} stroke="var(--chart-grid)" />
        {data.map((d) => {
          const h = (d.p / maxP) * (H - 2 * P);
          return (
            <rect
              key={d.x} x={sx(d.x)} y={H - P - h} width={bw} height={h} rx={2}
              fill={highlightZero && d.x < 0 ? "var(--chart-2)" : "var(--chart-1)"}
              onMouseMove={(e) => {
                const box = (e.currentTarget.ownerSVGElement as SVGSVGElement).getBoundingClientRect();
                setTip({ x: e.clientX - box.left, y: e.clientY - box.top, lines: [`${xLabel} ${d.x > 0 ? "+" : ""}${d.x}`, `${(100 * d.p).toFixed(2)}% of simulations`] });
              }}
              onMouseLeave={() => setTip(null)}
            />
          );
        })}
        {[lo, 0, hi].filter((v, i, a) => a.indexOf(v) === i && v >= lo && v <= hi).map((v) => (
          <text key={v} x={sx(v) + bw / 2} y={H - 10} fontSize="10" textAnchor="middle" fill="var(--muted)">{v}</text>
        ))}
      </svg>
      <Tooltip tip={tip} />
    </div>
  );
}

export function ProbBar({ home, away, homeLabel, awayLabel, tie = 0 }: {
  home: number; away: number; homeLabel: string; awayLabel: string; tie?: number;
}) {
  return (
    <div>
      <div className="flex justify-between text-xs">
        <span>{awayLabel} <b className="num">{(100 * away).toFixed(1)}%</b></span>
        {tie > 0.001 && <span className="muted num">tie {(100 * tie).toFixed(1)}%</span>}
        <span><b className="num">{(100 * home).toFixed(1)}%</b> {homeLabel}</span>
      </div>
      <div className="mt-1 flex h-2.5 gap-0.5 overflow-hidden rounded-full">
        <div style={{ width: `${100 * away}%`, background: "var(--chart-2)" }} />
        {tie > 0.001 && <div style={{ width: `${100 * tie}%`, background: "var(--muted)" }} />}
        <div style={{ width: `${100 * home}%`, background: "var(--chart-1)" }} />
      </div>
    </div>
  );
}
