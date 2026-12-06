import Link from "next/link";

import type { Schemas } from "@/lib/api/client";
import { graphHref, paperHref, type ListState } from "@/lib/library";

export function PaperCard({ paper, state }: { paper: Schemas["PaperListItem"]; state: ListState }) {
  return (
    <li className="group flex flex-col gap-3 rounded-[var(--radius-card)] border border-line bg-card p-5 transition-colors hover:border-line-strong">
      <h2 className="text-lg font-medium leading-snug tracking-[-0.01em] [overflow-wrap:anywhere]">
        <Link href={paperHref(paper.corpusid, state)} className="rounded-sm hover:text-accent-soft">
          {paper.title}
        </Link>
      </h2>
      <p className="font-mono text-xs text-muted">
        {paper.year ?? "no year"} · cited by {paper.n_cited_by.toLocaleString("en-US")} in the corpus
      </p>
      {paper.snippet && <p className="line-clamp-3 text-sm text-muted [overflow-wrap:anywhere]">{paper.snippet}</p>}
      <div className="mt-auto flex flex-wrap gap-x-4 gap-y-1 pt-1 text-sm">
        <Link href={paperHref(paper.corpusid, state)} className="rounded-sm text-accent hover:text-accent-soft" aria-label={`Open ${paper.title}`}>
          Open paper
        </Link>
        <Link href={graphHref(paper.corpusid)} className="rounded-sm text-muted hover:text-ink" aria-label={`Explore connections of ${paper.title}`}>
          Explore connections
        </Link>
      </div>
    </li>
  );
}
