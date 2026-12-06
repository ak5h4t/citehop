import type { Metadata } from "next";
import Link from "next/link";

import { GraphExplorer } from "@/components/graph/GraphExplorer";
import { EmptyState, PageHeader, buttonSecondary, inputClass } from "@/components/ui";
import { api, type Schemas } from "@/lib/api/client";
import { load, type Loaded } from "@/lib/api/load";
import { corpusId, graphHref } from "@/lib/library";
import { parseGraphSearchContext, searchHref } from "@/lib/search";

export const metadata: Metadata = { title: "Graph" };

const NODE = /^(paper|author|concept|venue):[1-9][0-9]{0,15}$/;
const first = (value: string | string[] | undefined) => (Array.isArray(value) ? value[0] : value);

export default async function GraphPage({ searchParams }: PageProps<"/graph">) {
  const params = await searchParams;
  const raw = first(params.node)?.trim();
  const legacy = corpusId(first(params.paper));
  const seed = raw && NODE.test(raw) ? raw : legacy !== null ? `paper:${legacy}` : null;
  const context = parseGraphSearchContext(params);
  const title = first(params.title)?.trim().slice(0, 200) || undefined;
  const picks = seed ? null : await load(() => api.GET("/api/v1/papers", { params: { query: { title, page_size: 12 } } }));

  return (
    <>
      <PageHeader eyebrow="Graph" title="Knowledge graph">
        <p>Papers, their citations, authors, venues and quoted concepts, read from MariaDB through the kg_links view. A link between two papers is not evidence that they agree.</p>
      </PageHeader>
      {context && (
        <nav aria-label="Search context" className="mb-6 flex flex-col gap-3 rounded-[var(--radius-card)] border border-line bg-panel p-4 sm:flex-row sm:items-center sm:justify-between">
          <p className="text-sm text-muted [overflow-wrap:anywhere]">
            From the search <strong className="font-medium text-ink">“{context.search.q}”</strong>
            {context.sources.length > 0 && <> · {context.sources.length} {context.sources.length === 1 ? "hit" : "hits"} badged</>}
          </p>
          <Link href={searchHref(context.search)} className={buttonSecondary}>← Back to search results</Link>
        </nav>
      )}
      {seed ? (
        <GraphExplorer key={seed} seed={seed} sources={(context?.sources ?? []).map((id) => `paper:${id}`)} />
      ) : (
        <SeedPicker title={title} picks={picks} />
      )}
    </>
  );
}

function SeedPicker({ title, picks }: { title?: string; picks: Loaded<Schemas["PaperPage"]> | null }) {
  return (
    <EmptyState icon="◇" title="Choose a paper to start from">
      <p className="mb-4">The graph opens on one paper: what it cites, who cites it, its authors, venue and concepts.</p>
      <form action="/graph" className="mb-4 flex flex-wrap gap-2">
        <label htmlFor="seed-title" className="sr-only">Paper title</label>
        <input id="seed-title" name="title" defaultValue={title} placeholder="Filter by title, e.g. translation" className={`${inputClass} max-w-xs`} />
        <button type="submit" className={buttonSecondary}>Filter</button>
      </form>
      {picks?.ok ? (
        picks.data.items.length ? (
          <ul className="flex flex-wrap gap-2">
            {picks.data.items.map((p) => (
              <li key={p.corpusid}><Link href={graphHref(p.corpusid)} className="inline-flex min-h-9 items-center rounded-[var(--radius-control)] border border-accent/30 bg-accent-tint px-3 py-1.5 text-sm text-accent-soft transition hover:border-accent hover:text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent">{p.title}</Link></li>
            ))}
          </ul>
        ) : (
          <p>No paper title contains “{title}”.</p>
        )
      ) : (
        <p role="alert" className="text-danger">Papers could not be loaded from the API.</p>
      )}
    </EmptyState>
  );
}
