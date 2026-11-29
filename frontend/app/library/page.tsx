import type { Metadata } from "next";
import Link from "next/link";

import { FilterBar } from "@/components/library/FilterBar";
import { LoadError } from "@/components/library/LoadError";
import { Pagination } from "@/components/library/Pagination";
import { PaperCard } from "@/components/library/PaperCard";
import { EmptyState, PageHeader, buttonSecondary } from "@/components/ui";
import { api, type Schemas } from "@/lib/api/client";
import { load } from "@/lib/api/load";
import { PAGE_SIZE, libraryHref, pageCount, parseListState, type ListState } from "@/lib/library";

export const metadata: Metadata = { title: "Library" };

export default async function LibraryPage({ searchParams }: PageProps<"/library">) {
  const state = parseListState(await searchParams);
  const result = await load(() =>
    api.GET("/api/v1/papers", { params: { query: { title: state.title, page: state.page, page_size: PAGE_SIZE } } }),
  );
  return (
    <>
      <PageHeader eyebrow="Library" title="Browse the papers">
        <p>The 64,183 LitSearch papers stored in MariaDB, most cited first. Each paper shows its abstract, authors, venue, quoted concepts and citations.</p>
      </PageHeader>
      <FilterBar state={state} />
      <div className="mt-6">
        {result.ok ? <Results state={state} page={result.data} /> : <LoadError {...result} retryHref={libraryHref(state)} />}
      </div>
    </>
  );
}

function Results({ state, page }: { state: ListState; page: Schemas["PaperPage"] }) {
  const pages = pageCount(page.total, page.page_size);
  if (page.total === 0) {
    return (
      <EmptyState
        icon="⌕"
        title={state.title ? "No paper title matches" : "No papers are loaded"}
        action={state.title ? <Link href="/library" className={buttonSecondary}>Clear filter</Link> : undefined}
      >
        {state.title ? <p>Title matching is a case-insensitive substring.</p> : <p>Run <code>make load-corpus</code>, then reload this page.</p>}
      </EmptyState>
    );
  }
  if (page.items.length === 0) {
    return (
      <EmptyState icon="◇" title={`Page ${state.page} is past the end`} action={<Link href={libraryHref({ ...state, page: pages })} className={buttonSecondary}>Go to page {pages}</Link>}>
        <p>{page.total} {page.total === 1 ? "paper matches" : "papers match"}, across {pages} {pages === 1 ? "page" : "pages"}.</p>
      </EmptyState>
    );
  }
  const start = (page.page - 1) * page.page_size + 1;
  const end = start + page.items.length - 1;
  return (
    <>
      <p className="mb-4 text-sm text-muted" aria-live="polite">
        Showing {start} to {end} of {page.total.toLocaleString("en-US")} {page.total === 1 ? "paper" : "papers"}
        {state.title && <> with “{state.title}” in the title</>}
      </p>
      <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {page.items.map((paper) => <PaperCard key={paper.corpusid} paper={paper} state={state} />)}
      </ul>
      <Pagination page={page.page} pages={pages} label="Library pages" href={(n) => libraryHref({ ...state, page: n })} />
    </>
  );
}
