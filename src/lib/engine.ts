import "server-only";
import { connection } from "next/server";

/**
 * Server-only client for the Python engine. ENGINE_API_KEY never reaches the browser:
 * this module can only be imported from Server Components / Server Functions.
 */
const ENGINE_URL = process.env.ENGINE_URL ?? "http://localhost:8000";

export class EngineError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
  }
}

export async function engine<T = unknown>(
  path: string,
  init: { method?: "GET" | "POST"; body?: unknown; timeoutMs?: number } = {},
): Promise<T> {
  await connection(); // engine data is always read at request time, never baked into the build
  const key = process.env.ENGINE_API_KEY;
  if (!key) throw new EngineError("ENGINE_API_KEY is not set on the web server", 500);
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), init.timeoutMs ?? 120_000);
  try {
    const res = await fetch(`${ENGINE_URL}${path}`, {
      method: init.method ?? "GET",
      headers: { "X-API-Key": key, "Content-Type": "application/json" },
      body: init.body === undefined ? undefined : JSON.stringify(init.body),
      signal: ctrl.signal,
      cache: "no-store",
    });
    if (!res.ok) {
      let detail = res.statusText;
      try {
        const j = await res.json();
        detail = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail ?? j);
      } catch {}
      throw new EngineError(detail, res.status);
    }
    return (await res.json()) as T;
  } catch (e) {
    if (e instanceof EngineError) throw e;
    throw new EngineError(
      `Engine unreachable at ${ENGINE_URL}: ${(e as Error).message}`,
      503,
    );
  } finally {
    clearTimeout(timer);
  }
}

export async function tryEngine<T>(path: string): Promise<{ data?: T; error?: string }> {
  try {
    return { data: await engine<T>(path) };
  } catch (e) {
    return { error: (e as Error).message };
  }
}
