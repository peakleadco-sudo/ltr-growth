import { tryEngine } from "@/lib/engine";
import { Simulator } from "@/components/simulator";
import { ErrorBox, PageHeader, SportTabs } from "@/components/ui";

export async function View({ searchParams, mode }: { searchParams: Promise<{ sport?: string }>; mode: "matchup" | "scenario" }) {
  const sport = ((await searchParams).sport ?? "NFL").toUpperCase();
  const [teams, opts] = await Promise.all([
    tryEngine<{ id: string; name: string }[]>(`/teams?sport=${sport}`),
    mode === "scenario" ? tryEngine<{ overridable: Record<string, { min: number; max: number }> }>(`/simulate/options?sport=${sport}`) : Promise.resolve({ data: undefined, error: undefined }),
  ]);
  const base = mode === "matchup" ? "/matchup" : "/simulate";
  return (
    <>
      <PageHeader
        title={mode === "matchup" ? "Matchup Analyzer" : "Simulation Center"}
        subtitle={mode === "matchup"
          ? "Pick any two teams: full statistical comparison, every model's probability and a Monte Carlo outcome distribution, using point-in-time data as of today."
          : "Test hypothetical scenarios (rest, injuries, QB changes, weather, travel). The real deployed models and simulator re-run on your inputs."}>
        <SportTabs current={sport} base={base} />
      </PageHeader>
      {teams.error ? <ErrorBox error={teams.error} /> : (
        <Simulator key={sport} sport={sport} teams={teams.data!} mode={mode} overridable={opts.data?.overridable} />
      )}
    </>
  );
}
