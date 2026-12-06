// The one M7 test run (results/main_table.csv): four metrics with paired bootstrap intervals
// against config C, and SQL latency. Read from the API; nothing is recomputed here.
import { LoadError } from "@/components/library/LoadError";
import { Note, Panel } from "@/components/ui";
import type { Schemas } from "@/lib/api/client";
import type { Loaded } from "@/lib/api/load";
import { formatDelta, formatMs, formatUtc, intervalVerdict } from "@/lib/dashboard";

type Results = Schemas["TestResults"];
type Metric = Schemas["MetricResult"];

const METRICS: [keyof Pick<Schemas["ConfigResult"], "recall_at_5" | "recall_at_20" | "ndcg_at_10" | "mrr">, string][] = [
  ["recall_at_5", "Recall@5"],
  ["recall_at_20", "Recall@20"],
  ["ndcg_at_10", "nDCG@10"],
  ["mrr", "MRR"],
];
const th = "px-3 py-2.5 text-left text-xs font-medium uppercase tracking-[0.08em] text-muted";
const td = "px-3 py-2.5 align-top font-mono text-[13px] whitespace-nowrap";
const VERDICT_CLASS = { above: "text-teal", below: "text-danger", unclear: "text-muted" } as const;
const VERDICT_TEXT = { above: "clearly above C", below: "clearly below C", unclear: "interval includes 0" } as const;

function MetricCell({ metric, baseline }: { metric: Metric; baseline: boolean }) {
  if (baseline) return <><span className="text-ink">{metric.value.toFixed(3)}</span><span className="block text-[11px] text-muted">baseline</span></>;
  const verdict = intervalVerdict(metric.low, metric.high);
  return (
    <>
      <span className="text-ink">{metric.value.toFixed(3)}</span>
      <span className={`block text-[11px] ${VERDICT_CLASS[verdict]}`} title={VERDICT_TEXT[verdict]}>
        {formatDelta(metric.vs_baseline)} [{formatDelta(metric.low)}, {formatDelta(metric.high)}]
        <span className="sr-only">, {VERDICT_TEXT[verdict]}</span>
      </span>
    </>
  );
}

export function TestResults({ results, retryHref }: { results: Loaded<Results>; retryHref: string }) {
  if (!results.ok) return <LoadError {...results} subject="Test results" retryHref={retryHref} />;
  const r = results.data;
  return (
    <Panel>
      <p className="mb-4 text-sm text-muted">
        One run on the {r.split} split: {r.questions ?? "?"} questions ({r.specific ?? "?"} specific for Recall@5, {r.broad ?? "?"} broad
        for Recall@20). Weights were frozen on the dev split before it ran. Under each value: the difference to config {r.baseline} and its
        95 % interval ({r.bootstrap}). <span className="text-teal">Teal</span> and <span className="text-danger">red</span> mark
        intervals that exclude 0. Latency is the retrieval call (SQL plus any fusion in Python), without embedding the question, p50 / p95.
      </p>
      <div className="relative overflow-x-auto rounded-[var(--radius-control)] border border-line">
        <table className="w-full border-collapse text-sm">
          <caption className="sr-only">Test split results for run {r.run_id}</caption>
          <thead>
            <tr>
              <th scope="col" className={th}>Config</th>
              {METRICS.map(([, label]) => <th key={label} scope="col" className={th}>{label}</th>)}
              <th scope="col" className={th}>Latency</th>
            </tr>
          </thead>
          <tbody>
            {r.rows.map((row) => (
              <tr key={row.config} className="border-t border-line">
                <th scope="row" className="min-w-[14rem] px-3 py-2.5 text-left align-top font-medium">
                  <span className="font-mono">{row.config}</span> <span className="font-normal text-muted">{row.about}</span>
                  {row.weights && (
                    <span className="block font-mono text-[11px] font-normal text-muted">
                      a {row.weights.a} · b {row.weights.b} · c {row.weights.c}
                    </span>
                  )}
                </th>
                {METRICS.map(([key, label]) => (
                  <td key={label} className={td}><MetricCell metric={row[key]} baseline={row.config === r.baseline} /></td>
                ))}
                <td className={td}>{formatMs(row.p50_ms)} / {formatMs(row.p95_ms)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Note>
        Run <span className="font-mono">{r.run_id}</span>{r.finished_at ? `, finished ${formatUtc(r.finished_at)}` : ""}. Limits and the
        dev numbers are in docs/RESULTS.md. The test questions themselves are never shown in the UI.
      </Note>
    </Panel>
  );
}
