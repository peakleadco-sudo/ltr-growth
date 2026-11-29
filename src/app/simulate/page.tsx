import { Suspense } from "react";
import { View } from "@/components/matchup-view";
import { Skeleton } from "@/components/ui";

export default function Page({ searchParams }: { searchParams: Promise<{ sport?: string }> }) {
  return (
    <Suspense fallback={<Skeleton />}>
      <View searchParams={searchParams} mode="scenario" />
    </Suspense>
  );
}
