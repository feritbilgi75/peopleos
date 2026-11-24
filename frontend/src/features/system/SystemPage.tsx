import { useQuery } from "@tanstack/react-query";
import { api, type Metrics } from "@/services/api";
import { PageHeader, Panel } from "@/components/ui/Page";
import { ErrorState, Skeleton } from "@/components/ui/States";
import { StatusPill } from "@/components/ui/StatusPill";

/** Approximate a percentile from histogram buckets (upper bound of the bucket). */
function percentile(hist: number[], buckets: (number | string)[], p: number): string {
  const total = hist.reduce((a, b) => a + b, 0);
  if (!total) return "—";
  let seen = 0;
  for (let i = 0; i < hist.length; i++) {
    seen += hist[i]!;
    if (seen / total >= p) return buckets[i] === "+Inf" ? `> ${buckets[i - 1]} ms` : `≤ ${buckets[i]} ms`;
  }
  return "—";
}

function Routes({ m }: { m: Metrics }) {
  const rows = Object.entries(m.routes).sort((a, b) => b[1].requests - a[1].requests);
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left">
        <caption className="sr-only">Requests per route since the server process started</caption>
        <thead>
          <tr className="border-b border-line t-small text-muted">
            <th scope="col" className="py-2 pr-4 font-[560]">Route</th>
            <th scope="col" className="py-2 pr-4 text-right font-[560]">Requests</th>
            <th scope="col" className="py-2 pr-4 text-right font-[560]">5xx</th>
            <th scope="col" className="py-2 pr-4 text-right font-[560]">p50</th>
            <th scope="col" className="py-2 text-right font-[560]">p95</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(([route, r]) => (
            <tr key={route} className="border-b border-line last:border-0 t-small">
              <td className="py-2 pr-4"><code>{route}</code></td>
              <td className="py-2 pr-4 text-right tabular">{r.requests}</td>
              <td className={`py-2 pr-4 text-right tabular ${r.server_errors ? "text-danger" : ""}`}>{r.server_errors}</td>
              <td className="py-2 pr-4 text-right tabular">{percentile(r.latency_histogram, m.buckets_ms, 0.5)}</td>
              <td className="py-2 text-right tabular">{percentile(r.latency_histogram, m.buckets_ms, 0.95)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function SystemPage() {
  const ready = useQuery({ queryKey: ["ready"], queryFn: api.ready, refetchInterval: 15_000, retry: false });
  const metrics = useQuery({ queryKey: ["metrics"], queryFn: api.metrics, refetchInterval: 15_000 });
  return (
    <div className="flex flex-col gap-8">
      <PageHeader title="System health" description="Readiness of this server process and request metrics since it started. Refreshes every 15 seconds." />
      <Panel title="Readiness">
        {ready.isPending ? (
          <Skeleton className="h-6 w-40" />
        ) : ready.isError ? (
          <StatusPill tone="danger">Not ready: database unreachable</StatusPill>
        ) : (
          <div className="flex flex-wrap gap-2">
            {Object.entries(ready.data.checks).map(([k, v]) => (
              <StatusPill key={k} tone={v === "ok" ? "success" : "danger"}>{`${k}: ${v}`}</StatusPill>
            ))}
          </div>
        )}
      </Panel>
      <Panel title="Requests by route" description="In-process counters for one replica. Production exports these to a metrics backend (see deployment view).">
        {metrics.isPending && <Skeleton className="h-40 w-full" />}
        {metrics.isError && <ErrorState error={metrics.error} onRetry={() => metrics.refetch()} />}
        {metrics.data && <Routes m={metrics.data} />}
      </Panel>
    </div>
  );
}
