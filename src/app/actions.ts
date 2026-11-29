"use server";

import { revalidatePath } from "next/cache";
import { requireSession } from "@/lib/auth";
import { engine } from "@/lib/engine";

export type ActionResult<T = unknown> = { ok: boolean; data?: T; error?: string };

async function guarded<T>(fn: () => Promise<T>): Promise<ActionResult<T>> {
  try {
    await requireSession();
    return { ok: true, data: await fn() };
  } catch (e) {
    return { ok: false, error: (e as Error).message };
  }
}

export async function runForecast(gameId: string) {
  const r = await guarded(() => engine(`/forecast/${encodeURIComponent(gameId)}`, { method: "POST", timeoutMs: 300_000 }));
  revalidatePath("/");
  revalidatePath(`/games/${gameId}`);
  return r;
}

export type SimInput = {
  sport: string; home: string; away: string; neutral: boolean; overrides?: Record<string, number>; n_sims?: number; seed?: number;
};

export async function runSimulation(input: SimInput) {
  return guarded(() => engine("/simulate", { method: "POST", body: input, timeoutMs: 300_000 }));
}

export async function testIntegrations() {
  const r = await guarded(() => engine("/integrations/test", { method: "POST", timeoutMs: 300_000 }));
  revalidatePath("/integrations");
  return r;
}

const ALLOWED_JOBS = new Set(["refresh_data", "hourly_news", "morning", "stage_check", "post_event", "weekly_report", "monthly_retrain_check"]);

export async function startJob(name: string, sport: string) {
  if (!ALLOWED_JOBS.has(name)) return { ok: false, error: "unknown job" };
  const r = await guarded(() => engine(`/jobs/${name}?sport=${encodeURIComponent(sport)}`, { method: "POST" }));
  revalidatePath("/integrations");
  return r;
}

export async function rollbackModel(versionId: string) {
  const r = await guarded(() => engine(`/models/rollback/${encodeURIComponent(versionId)}`, { method: "POST" }));
  revalidatePath("/models");
  return r;
}

export async function searchPlayers(sport: string, q: string) {
  return guarded(() => engine<{ player_id: string; name: string; team_id: string; games: number; last_season: number }[]>(
    `/players/search?sport=${encodeURIComponent(sport)}&q=${encodeURIComponent(q)}`));
}
