// Supabase Edge Function: engine-dispatch
//
// Called by the dashboard after it inserts a row into `engine_requests`.
// 1. Verifies the caller is a signed-in user (their JWT).
// 2. Confirms the request exists, is queued, and belongs to that user (RLS does this).
// 3. Starts the GitHub Actions workflow "engine-on-demand.yml", which processes the queue.
//
// Secrets (Supabase -> Edge Functions -> Secrets):
//   GH_DISPATCH_TOKEN  fine-grained GitHub token, this repository only, permission "Actions: Read and write"
//   GH_REPO            e.g. "your-name/ltr-growth"
//   GH_REF             branch with the workflows, e.g. "main"
// SUPABASE_URL and SUPABASE_ANON_KEY are provided automatically.

import { createClient } from "npm:@supabase/supabase-js@2.45.4";

const cors = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, x-client-info, apikey, content-type",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
};

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { ...cors, "Content-Type": "application/json" } });
}

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return new Response("ok", { headers: cors });
  if (req.method !== "POST") return json({ error: "POST only" }, 405);

  const auth = req.headers.get("Authorization") ?? "";
  if (!auth.startsWith("Bearer ")) return json({ error: "not signed in" }, 401);

  const supabase = createClient(Deno.env.get("SUPABASE_URL")!, Deno.env.get("SUPABASE_ANON_KEY")!, {
    global: { headers: { Authorization: auth } },
  });
  const { data: userData, error: userErr } = await supabase.auth.getUser();
  if (userErr || !userData?.user) return json({ error: "not signed in" }, 401);

  let requestId = "";
  try {
    const body = await req.json();
    requestId = String(body?.request_id ?? "");
  } catch {
    return json({ error: "invalid JSON body" }, 400);
  }
  if (!/^[0-9a-f-]{36}$/i.test(requestId)) return json({ error: "request_id must be a UUID" }, 400);

  // RLS guarantees users can only see their own requests.
  const { data: row, error: rowErr } = await supabase
    .from("engine_requests").select("id,status").eq("id", requestId).maybeSingle();
  if (rowErr) return json({ error: rowErr.message }, 500);
  if (!row) return json({ error: "request not found" }, 404);
  if (row.status !== "queued") return json({ ok: true, note: `request already ${row.status}` });

  const repo = Deno.env.get("GH_REPO");
  const token = Deno.env.get("GH_DISPATCH_TOKEN");
  const ref = Deno.env.get("GH_REF") ?? "main";
  if (!repo || !token) return json({ error: "GH_REPO / GH_DISPATCH_TOKEN secrets are not set" }, 500);

  const gh = await fetch(`https://api.github.com/repos/${repo}/actions/workflows/engine-on-demand.yml/dispatches`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28",
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ ref, inputs: { request_id: requestId } }),
  });
  if (gh.status !== 204) {
    return json({ error: `GitHub dispatch failed (${gh.status}): ${(await gh.text()).slice(0, 300)}` }, 502);
  }
  return json({ ok: true, request_id: requestId, note: "queued; results usually appear in 2-4 minutes" });
});
