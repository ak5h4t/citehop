import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { LoadError } from "@/components/library/LoadError";
import { Chip, Eyebrow, MetaRow, Panel, buttonPrimary, buttonSecondary } from "@/components/ui";
import { api, type Schemas } from "@/lib/api/client";
import { load } from "@/lib/api/load";
import { corpusId, graphHref, libraryHref, paperHref, parseBack } from "@/lib/library";

export async function generateMetadata({ params }: PageProps<"/library/[id]">): Promise<Metadata> {
  const id = corpusId((await params).id);
  if (id === null) return { title: "Paper" };
  const result = await load(() => api.GET("/api/v1/paper/{corpusid}", { params: { path: { corpusid: id } } }));
  return { title: result.ok ? result.data.title : "Paper" };
}

export default async function PaperPage({ params, searchParams }: PageProps<"/library/[id]">) {
  const id = corpusId((await params).id);
  if (id === null) notFound();
  const back = parseBack((await searchParams).back);
  const result = await load(() => api.GET("/api/v1/paper/{corpusid}", { params: { path: { corpusid: id } } }));
  if (!result.ok && result.status === 404) notFound();

  return (
    <>
      <nav className="mb-6"><Link href={libraryHref(back)} className="text-sm text-muted hover:text-ink">← Back to Library</Link></nav>
      {result.ok ? <Detail paper={result.data} /> : <LoadError {...result} retryHref={paperHref(id)} subject="This paper" />}
    </>
  );
}

function Detail({ paper }: { paper: Schemas["PaperDetail"] }) {
  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_340px]">
      <article className="flex min-w-0 flex-col gap-6">
        <header>
          <Eyebrow>Paper</Eyebrow>
          <h1 className="mt-2 text-3xl font-medium leading-tight tracking-[-0.02em] [overflow-wrap:anywhere]">{paper.title}</h1>
          <p className="mt-2 text-muted">{paper.authors.length ? paper.authors.map((a) => a.name).join(", ") : "Authors not recorded"}</p>
          <div className="mt-4 flex flex-wrap gap-2">
            <Link href={graphHref(paper.corpusid)} className={buttonPrimary}>Explore connections</Link>
            <a href={paper.source_url} target="_blank" rel="noopener noreferrer" className={buttonSecondary}>
              Semantic Scholar<span aria-hidden>↗</span><span className="sr-only">(opens in a new tab)</span>
            </a>
          </div>
        </header>
        <Panel>
          <h2 className="mb-2 text-[17px] font-medium">Abstract</h2>
          {paper.abstract ? <p className="whitespace-pre-line leading-relaxed text-ink/90 [overflow-wrap:anywhere]">{paper.abstract}</p> : <p className="text-muted">No abstract is stored for this paper.</p>}
        </Panel>
        <Panel>
          <h2 className="mb-1 text-[17px] font-medium">Concepts</h2>
          <p className="mb-3 text-sm text-muted">Each concept quotes the abstract exactly. Concepts without a matching quote were rejected.</p>
          {paper.concepts.length ? (
            <ul className="flex flex-col gap-2">
              {paper.concepts.map((c) => (
                <li key={`${c.id}-${c.relation}`} className="flex flex-wrap items-baseline gap-2 text-sm">
                  <Chip>{c.kind}</Chip>
                  <Link href={`/graph?node=concept:${c.id}`} className="font-medium text-accent hover:text-accent-soft">{c.name}</Link>
                  <span className="text-muted">{c.relation.replace("_", " ")} · in {c.df} {c.df === 1 ? "paper" : "papers"} · “{c.evidence}”</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted">No concepts are stored for this paper.</p>
          )}
        </Panel>
        <div className="grid gap-6 md:grid-cols-2">
          <RefList title={`References (${paper.n_references})`} empty="It cites no paper in the corpus." items={paper.references} />
          <RefList title={`Cited by (${paper.n_cited_by})`} empty="No paper in the corpus cites it." items={paper.cited_by} />
        </div>
      </article>
      <aside>
        <Panel>
          <h2 className="mb-2 text-[17px] font-medium">Record</h2>
          <dl>
            <MetaRow label="Corpus ID"><span className="font-mono">{paper.corpusid}</span></MetaRow>
            <MetaRow label="Year">{paper.year ?? "Not recorded"}</MetaRow>
            <MetaRow label="Venue">{paper.venue ?? "Not recorded"}</MetaRow>
            <MetaRow label="Cited by (in corpus)"><span className="font-mono">{paper.n_cited_by}</span></MetaRow>
            <MetaRow label="References (in corpus)"><span className="font-mono">{paper.n_references}</span></MetaRow>
          </dl>
          <div className="mt-3 flex flex-wrap gap-1.5">
            {paper.authors.map((a) => <Link key={a.id} href={`/graph?node=author:${a.id}`} className="text-sm text-accent hover:text-accent-soft">{a.name}</Link>)}
          </div>
        </Panel>
      </aside>
    </div>
  );
}

function RefList({ title, empty, items }: { title: string; empty: string; items: Schemas["PaperRef"][] }) {
  return (
    <Panel>
      <h2 className="mb-1 text-[17px] font-medium">{title}</h2>
      <p className="mb-3 text-xs text-muted">Most cited first, at most 10.</p>
      {items.length ? (
        <ul className="flex flex-col gap-2">
          {items.map((r) => (
            <li key={r.corpusid} className="text-sm">
              <Link href={paperHref(r.corpusid)} className="text-accent hover:text-accent-soft [overflow-wrap:anywhere]">{r.title}</Link>
              <span className="ml-1 font-mono text-xs text-muted">{r.year ?? ""} · {r.n_cited_by} cited</span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-muted">{empty}</p>
      )}
    </Panel>
  );
}
