// Live corpus counts, read from the API on this request. Never mixed with saved runs.
import type { ReactNode } from "react";

import { LoadError } from "@/components/library/LoadError";
import type { Schemas } from "@/lib/api/client";
import type { Loaded } from "@/lib/api/load";
import { formatCount, percent, shortHash } from "@/lib/dashboard";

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
  const configs = c.embedding_configs;
  // Coverage of the configuration that covers most chunks; any others are listed under it.
  const primary = [...configs].sort((a, b) => b.chunks - a.chunks)[0];

  return (
    <dl className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      <StatCard label="Articles" value={formatCount(c.articles)}>
        {formatCount(c.smoke_articles)} in the smoke subset
      </StatCard>
      <StatCard label="Chunks" value={formatCount(c.chunks)}>
        Stored passages across every configuration
      </StatCard>
      <StatCard
        label="Embedding coverage"
        value={c.chunks === 0 ? "No chunks" : primary ? percent(primary.chunks, c.chunks) : "0%"}
      >
        {c.chunks === 0
          ? "Nothing has been chunked or embedded yet."
          : primary
            ? <>
                {formatCount(primary.chunks)} of {formatCount(c.chunks)} chunks embedded · {formatCount(primary.articles_covered)} of{" "}
                {formatCount(c.articles)} articles · config {shortHash(primary.embedding_config)}
                {configs.length > 1 && <> · {configs.length - 1} more {configs.length === 2 ? "configuration" : "configurations"} stored</>}
              </>
            : "No chunk has an embedding configuration."}
      </StatCard>
      <StatCard label="Loaded article links" value={formatCount(c.article_links)}>
        {formatCount(c.distinct_categories)} categories · {formatCount(c.category_memberships)} memberships
      </StatCard>
    </dl>
  );
}

