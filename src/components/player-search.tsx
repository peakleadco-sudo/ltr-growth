"use client";

import { useState, useTransition } from "react";
import Link from "next/link";
import { searchPlayers } from "@/app/actions";
import { teamCode } from "./ui";

export function PlayerSearch({ sport }: { sport: string }) {
  const [q, setQ] = useState("");
  const [rows, setRows] = useState<{ player_id: string; name: string; team_id: string; games: number; last_season: number }[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const [pending, start] = useTransition();
  return (
    <div className="card">
      <form className="flex gap-2" onSubmit={(e) => {
        e.preventDefault();
        start(async () => {
          const r = await searchPlayers(sport, q);
          if (r.ok) { setRows(r.data ?? []); setErr(null); } else setErr(r.error ?? "failed");
        });
      }}>
        <input className="input flex-1" placeholder={`Search ${sport} players by name`} value={q} onChange={(e) => setQ(e.target.value)} minLength={2} />
        <button className="btn" disabled={pending || q.length < 2}>{pending ? "Searching…" : "Search"}</button>
      </form>
      {err && <p className="mt-2 text-sm" style={{ color: "var(--bad)" }}>{err}</p>}
      {rows.length > 0 && (
        <table className="table mt-3"><thead><tr><th>Player</th><th>Team</th><th>Games</th><th>Last season</th></tr></thead><tbody>
          {rows.map((r) => (
            <tr key={r.player_id}><td><Link className="hover:underline" href={`/players?sport=${sport}&id=${encodeURIComponent(r.player_id)}`}>{r.name}</Link></td>
              <td>{teamCode(r.team_id)}</td><td className="num">{r.games}</td><td className="num">{r.last_season}</td></tr>
          ))}
        </tbody></table>
      )}
    </div>
  );
}
