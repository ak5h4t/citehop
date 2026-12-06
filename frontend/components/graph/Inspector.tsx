"use client";
// Evidence inspector: for a paper, its stored abstract, venue, authors and quoted concepts
// from MariaDB; for other nodes, what they are and their papers in view; for an edge, the
// kg_links row it comes from.
import Link from "next/link";
import { useEffect, useState } from "react";

import { Chip, MetaRow, Panel, buttonSmall } from "@/components/ui";
import { api, type Schemas } from "@/lib/api/client";
import { load, type Loaded } from "@/lib/api/load";
import { KIND_LABEL, nodeLabel, paperId, relPhrase, type GEdge, type GNode, type GraphView } from "@/lib/graph/model";

import type { Selection } from "./GraphCanvas";

type Props = {
  node: GNode | undefined;
  edge: GEdge | undefined;
  view: GraphView;
  sourceRanks: Map<string, number>;
  blocked: boolean;
  atCap: boolean;
  expanded: boolean;
  pathFrom: string | null;
  pathTo: string | null;
  onExpand: (nodeId: string) => void;
  onExplore: (nodeId: string, label: string) => void;
  onSelect: (selection: Selection) => void;
  onPathEnd: (end: "from" | "to", nodeId: string) => void;
};

const NO_LINK_EVIDENCE = "A citation, a shared author or a shared concept is not evidence that two papers agree.";

export function Inspector(props: Props) {
  const { node, edge } = props;
  return (
    <Panel className="!p-5">
      <h2 className="mb-3 font-mono text-[11px] uppercase tracking-[0.18em] text-accent">Inspector</h2>
      {node ? (
        <NodeInspector {...props} node={node} />
      ) : edge ? (
        <EdgeInspector edge={edge} view={props.view} onSelect={props.onSelect} />
      ) : (
        <p className="text-sm text-muted">Select a node or an edge on the canvas, or use the connection list, to see its source data here.</p>
      )}
    </Panel>
  );
}

const detailCache = new Map<number, Loaded<Schemas["PaperDetail"]>>();

function usePaperDetail(corpusid: number | null) {
  const [state, setState] = useState<{ id: number; result: Loaded<Schemas["PaperDetail"]> } | null>(null);
  const cached = corpusid === null ? undefined : detailCache.get(corpusid);
  useEffect(() => {
    if (corpusid === null || detailCache.has(corpusid)) return;
    let live = true;
    load(() => api.GET("/api/v1/paper/{corpusid}", { params: { path: { corpusid } } })).then((result) => {
      if (result.ok) detailCache.set(corpusid, result);
      if (live) setState({ id: corpusid, result });
    });
    return () => {
      live = false;
    };
  }, [corpusid]);
  return cached ?? (state && state.id === corpusid ? state.result : null);
}

function NodeInspector({ node, view, sourceRanks, blocked, atCap, expanded, pathFrom, pathTo, onExpand, onExplore, onSelect, onPathEnd }: Props & { node: GNode }) {
  const corpusid = paperId(node.id);
  const detail = usePaperDetail(corpusid);
  const rank = sourceRanks.get(node.id);
  const isSeed = node.id === view.seed;
  const expandReason = blocked ? "Traversal is unavailable right now" : atCap ? "The view is at its node cap" : expanded ? "Already expanded" : null;
  const papersInView = view.edges
    .filter((e) => e.source === node.id || e.target === node.id)
    .map((e) => view.nodes.find((n) => n.id === (e.source === node.id ? e.target : e.source)))
    .filter((n): n is GNode => n !== undefined && n.kind === "paper");

  return (
    <div className="flex flex-col gap-4">
      <div>
        <div className="mb-1 flex flex-wrap gap-1.5">
          <Chip tone={node.kind === "paper" ? "accent" : "category"}>{KIND_LABEL[node.kind]}</Chip>
          {isSeed && <Chip tone="accent">Seed</Chip>}
          {rank !== undefined && <span className="inline-flex items-center rounded-[var(--radius-chip)] border border-source/40 px-2 py-0.5 text-xs text-source">Search hit #{rank}</span>}
        </div>
        <h3 className="text-lg font-medium leading-snug [overflow-wrap:anywhere]">{node.label}</h3>
      </div>
      <div className="flex flex-wrap gap-2">
        <button type="button" className={buttonSmall} disabled={expandReason !== null} onClick={() => onExpand(node.id)} title={expandReason ?? undefined}>
          {expanded ? "Expanded" : "Expand neighborhood"}
        </button>
        {!isSeed && <button type="button" className={buttonSmall} disabled={blocked} onClick={() => onExplore(node.id, node.label)}>Explore from here</button>}
        {corpusid !== null && <Link href={`/library/${corpusid}`} className={buttonSmall}>Open paper</Link>}
      </div>
      {expandReason && !expanded && <p className="-mt-2 text-xs text-muted">{expandReason}.</p>}
      <div className="flex flex-wrap gap-2">
        <button type="button" className={buttonSmall} aria-pressed={pathFrom === node.id} onClick={() => onPathEnd("from", node.id)}>
          {pathFrom === node.id ? "✓ Path start" : "Set as path start"}
        </button>
        <button type="button" className={buttonSmall} aria-pressed={pathTo === node.id} onClick={() => onPathEnd("to", node.id)}>
          {pathTo === node.id ? "✓ Path end" : "Set as path end"}
        </button>
      </div>
      <dl>
        <MetaRow label="Node"><span className="font-mono">{node.id}</span></MetaRow>
        {node.kind === "paper" && <MetaRow label="Year">{node.detail ?? "Not recorded"}</MetaRow>}
        {node.kind === "paper" && <MetaRow label="Cited by (in corpus)"><span className="font-mono">{node.weight ?? 0}</span></MetaRow>}
        {node.kind === "concept" && <MetaRow label="Concept kind">{node.detail}</MetaRow>}
        {node.kind === "concept" && <MetaRow label="Papers with it"><span className="font-mono">{node.weight ?? 0}</span></MetaRow>}
        {corpusid !== null && (
          <MetaRow label="Source">
            <a href={`https://api.semanticscholar.org/CorpusID:${corpusid}`} target="_blank" rel="noopener noreferrer" className="text-accent hover:text-accent-soft">
              Semantic Scholar ↗<span className="sr-only"> (opens in a new tab)</span>
            </a>
          </MetaRow>
        )}
      </dl>
      {corpusid !== null && <PaperFacts detail={detail} />}
      {node.kind !== "paper" && (
        <div>
          <p className="mb-1.5 text-xs text-muted">{papersInView.length} {papersInView.length === 1 ? "paper" : "papers"} linked in this view</p>
          <ul className="flex flex-col gap-1">
            {papersInView.slice(0, 12).map((p) => (
              <li key={p.id}><button type="button" className="text-left text-sm text-accent hover:text-accent-soft [overflow-wrap:anywhere]" onClick={() => onSelect({ kind: "node", id: p.id })}>{p.label}</button></li>
            ))}
          </ul>
        </div>
      )}
      <p className="text-xs text-muted">{NO_LINK_EVIDENCE}</p>
    </div>
  );
}

function PaperFacts({ detail }: { detail: Loaded<Schemas["PaperDetail"]> | null }) {
  if (detail === null) return <p role="status" className="text-sm text-muted">Loading the stored abstract...</p>;
  if (!detail.ok) return <p role="alert" className="text-sm text-danger">{detail.error?.message ?? "Paper details could not be loaded from MariaDB."}</p>;
  const d = detail.data;
  return (
    <>
      <dl>
        <MetaRow label="Venue">{d.venue ?? "Not recorded"}</MetaRow>
        <MetaRow label="Authors">{d.authors.length ? d.authors.map((a) => a.name).join(", ") : "Not recorded"}</MetaRow>
      </dl>
      {d.abstract ? (
        <figure className="rounded-[var(--radius-control)] border border-line bg-page p-3">
          <figcaption className="mb-1.5 font-mono text-[11px] text-muted">Abstract (MariaDB)</figcaption>
          <p className="line-clamp-[8] whitespace-pre-line text-sm text-ink/90 [overflow-wrap:anywhere]">{d.abstract}</p>
        </figure>
      ) : (
        <p className="text-sm text-muted">No abstract is stored for this paper.</p>
      )}
      {d.concepts.length > 0 && (
        <div>
          <p className="mb-1.5 text-xs text-muted">Concepts, each with its exact quote from the abstract</p>
          <ul className="flex flex-col gap-1 text-sm">
            {d.concepts.slice(0, 8).map((c) => (
              <li key={`${c.id}-${c.relation}`}><Chip>{c.kind}</Chip> <span className="text-ink">{c.name}</span> <span className="text-muted">“{c.evidence}”</span></li>
            ))}
          </ul>
        </div>
      )}
    </>
  );
}

function EdgeInspector({ edge, view, onSelect }: { edge: GEdge; view: GraphView; onSelect: Props["onSelect"] }) {
  const source = view.nodes.find((n) => n.id === edge.source);
  const target = view.nodes.find((n) => n.id === edge.target);
  const end = (n: GNode | undefined, id: string) => (
    <button type="button" className="text-left text-accent hover:text-accent-soft [overflow-wrap:anywhere]" onClick={() => onSelect({ kind: "node", id })}>{n ? nodeLabel(n) : id}</button>
  );
  return (
    <div className="flex flex-col gap-3">
      <Chip tone={edge.rel === "cites" || edge.rel === "cited_by" ? "accent" : "category"}>{edge.rel}</Chip>
      <p className="text-sm leading-relaxed">
        {end(source, edge.source)} <span className="text-muted">{relPhrase(edge.rel)}</span> {end(target, edge.target)}
      </p>
      <p className="text-sm text-muted">One row of the kg_links view: citations from LitSearch, authors and venues from Semantic Scholar, concepts from the quote-checked extraction.</p>
      <dl>
        <MetaRow label="Relation"><span className="font-mono">{edge.rel}</span></MetaRow>
        <MetaRow label="Row"><span className="font-mono [overflow-wrap:anywhere]">({edge.source}, {edge.target}, {edge.rel})</span></MetaRow>
      </dl>
      <p className="text-xs text-muted">{NO_LINK_EVIDENCE}</p>
    </div>
  );
}
