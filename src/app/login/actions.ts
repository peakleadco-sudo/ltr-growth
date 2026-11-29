"use server";

import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { createSessionToken, SESSION_COOKIE, sessionMaxAge } from "@/lib/session";

const attempts = new Map<string, { n: number; t: number }>();

function constantTimeEqual(a: string, b: string): boolean {
  const len = Math.max(a.length, b.length);
  let diff = a.length ^ b.length;
  for (let i = 0; i < len; i++) diff |= (a.charCodeAt(i) || 0) ^ (b.charCodeAt(i) || 0);
  return diff === 0;
}

export async function login(_: unknown, formData: FormData): Promise<{ error?: string }> {
  const expected = process.env.DASHBOARD_PASSWORD;
  if (!expected || expected.length < 12) {
    return { error: "DASHBOARD_PASSWORD (12+ characters) is not configured on the server." };
  }
  // simple brute-force brake (per server instance)
  const now = Date.now();
  const a = attempts.get("global") ?? { n: 0, t: now };
  if (now - a.t > 15 * 60_000) Object.assign(a, { n: 0, t: now });
  if (a.n >= 10) return { error: "Too many attempts. Try again in 15 minutes." };
  const password = String(formData.get("password") ?? "");
  if (!constantTimeEqual(password, expected)) {
    a.n += 1;
    attempts.set("global", a);
    return { error: "Incorrect password." };
  }
  attempts.delete("global");
  const jar = await cookies();
  jar.set(SESSION_COOKIE, await createSessionToken(), {
    httpOnly: true,
    sameSite: "strict",
    secure: process.env.NODE_ENV === "production",
    maxAge: sessionMaxAge,
    path: "/",
  });
  const next = String(formData.get("next") ?? "/");
  redirect(next.startsWith("/") && !next.startsWith("//") ? next : "/");
}

export async function logout(): Promise<void> {
  const jar = await cookies();
  jar.delete(SESSION_COOKIE);
  redirect("/login");
}
