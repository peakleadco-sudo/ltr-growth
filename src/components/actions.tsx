"use client";

import { useState, useTransition } from "react";
import { useRouter } from "next/navigation";
import { rollbackModel, runForecast, startJob, testIntegrations } from "@/app/actions";

function useAction() {
  const [pending, start] = useTransition();
  const [msg, setMsg] = useState<string | null>(null);
  const router = useRouter();
  const run = (fn: () => Promise<{ ok: boolean; error?: string; data?: unknown }>, okMsg: (d: unknown) => string) =>
    start(async () => {
      const r = await fn();
      setMsg(r.ok ? okMsg(r.data) : `Error: ${r.error}`);
      router.refresh();
    });
  return { pending, msg, run };
}

export function RunForecastButton({ gameId, label = "Run forecast" }: { gameId: string; label?: string }) {
  const { pending, msg, run } = useAction();
  return (
    <div className="text-right">
      <button className="btn-ghost whitespace-nowrap" disabled={pending}
        onClick={() => run(() => runForecast(gameId), (d) => {
          const s = (d as { status?: string })?.status;
          return s === "published" ? "Forecast stored" : `Result: ${s}`;
        })}>
        {pending ? "Running…" : label}
      </button>
      {msg && <div className="muted mt-1 text-xs">{msg}</div>}
    </div>
  );
}

export function TestIntegrationsButton() {
  const { pending, msg, run } = useAction();
  return (
    <div>
      <button className="btn" disabled={pending} onClick={() => run(() => testIntegrations(), () => "Connections re-tested")}>
        {pending ? "Testing…" : "Test all connections"}
      </button>
      {msg && <span className="muted ml-2 text-xs">{msg}</span>}
    </div>
  );
}

export function JobButton({ name, sport, label }: { name: string; sport: string; label: string }) {
  const { pending, msg, run } = useAction();
  return (
    <span>
      <button className="btn-ghost" disabled={pending} onClick={() => run(() => startJob(name, sport), () => "started")}>
        {pending ? "…" : label}
      </button>
      {msg && <span className="muted ml-1 text-xs">{msg}</span>}
    </span>
  );
}

export function RollbackButton({ versionId }: { versionId: string }) {
  const { pending, msg, run } = useAction();
  return (
    <span>
      <button className="btn-ghost text-xs" disabled={pending}
        onClick={() => { if (confirm(`Make ${versionId} the active champion?`)) run(() => rollbackModel(versionId), () => "activated"); }}>
        {pending ? "…" : "Activate"}
      </button>
      {msg && <span className="muted ml-1 text-xs">{msg}</span>}
    </span>
  );
}
