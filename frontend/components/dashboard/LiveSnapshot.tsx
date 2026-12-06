// Live corpus counts, read from the API on this request. Never mixed with saved runs.
import type { ReactNode } from "react";

import { LoadError } from "@/components/library/LoadError";
import type { Schemas } from "@/lib/api/client";
import type { Loaded } from "@/lib/api/load";
import { formatCount, percent } from "@/lib/dashboard";

function StatCard({ label, value, children }: { label: string; value: ReactNode; children?: ReactNode }) {
  return (
    <div className="flex min-w-0 flex-col gap-1 rounded-[var(--radius-card)] border border-line bg-card p-5">
      <dt className="text-sm text-muted">{label}</dt>
      <dd className="m-0 font-mono text-3xl font-medium tracking-[-0.03em] text-ink">{value}</dd>
      {children && <dd className="m-0 text-xs text-muted [overflow-wrap:anywhere]">{children}</dd>}
    </div>
  );
}

export function CorpusCards({ stats, retryHref }: { stats: Loaded<Schemas["Stats"]>; retryHref: string }) {
  if (!stats.ok) return <LoadError {...stats} subject="Live corpus counts" retryHref={retryHref} />;
  const c = stats.data.corpus;
  return (
    <dl className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      <StatCard label="Papers" value={formatCount(c.papers)}>
        {formatCount(c.papers_with_abstract)} with an abstract · <span className="font-mono">{c.corpus_version}</span>
      </StatCard>
      <StatCard label="Meaning search coverage" value={c.papers === 0 ? "No papers" : percent(c.vectors, c.papers)}>
        {formatCount(c.vectors)} of {formatCount(c.papers)} papers have a BGE vector
      </StatCard>
      <StatCard label="Citations" value={formatCount(c.citations)}>
        Links between papers inside the corpus
      </StatCard>
      <StatCard label="Knowledge graph" value={formatCount(c.authors + c.venues + c.concepts)}>
        {formatCount(c.authors)} authors · {formatCount(c.venues)} venues · {formatCount(c.concepts)} concepts ({formatCount(c.paper_concepts)} quoted links)
      </StatCard>
      <StatCard label="Questions" value={formatCount(c.dev_questions + c.test_questions)}>
        {formatCount(c.dev_questions)} dev · {formatCount(c.test_questions)} test (the test split is never shown in the UI)
      </StatCard>
    </dl>
  );
}
