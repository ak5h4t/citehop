"use client";
// Keyboard- and screen-reader-friendly equivalent of the canvas: every visible node and
// the selected node's connections, with each relation spelled out.
import { KINDS, KIND_LABEL, nodeLabel, relPhrase, viewDegree, type GEdge, type GNode } from "@/lib/graph/model";

import { KIND_STYLE } from "./flow-parts";
import type { Selection } from "./GraphCanvas";

type Props = {
  nodes: GNode[];
  edges: GEdge[];
  seed: string;
  selection: Selection;
  sourceRanks: Map<string, number>;
  onSelect: (selection: Selection) => void;
};

const icon = (n: GNode) => (n.kind === "paper" ? <span aria-hidden className="mr-1.5 text-accent">▤</span> : <span aria-hidden className={`mr-1.5 ${KIND_STYLE[n.kind].text}`}>{KIND_STYLE[n.kind].icon}</span>);

export function ConnectionList({ nodes, edges, seed, selection, sourceRanks, onSelect }: Props) {
  const degree = viewDegree(edges);
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const ordered = [...nodes].sort((a, b) =>
    a.id === seed ? -1 : b.id === seed ? 1 : a.kind !== b.kind ? KINDS.indexOf(a.kind) - KINDS.indexOf(b.kind) : nodeLabel(a).localeCompare(nodeLabel(b), "en"),
  );
  const selectedId = selection?.kind === "node" ? selection.id : null;
  const selected = selectedId ? byId.get(selectedId) : undefined;
  // Group the selected node's edges by how they read from its side.
  const groups = new Map<string, string[]>();
  for (const e of edges) {
    if (e.source === selectedId) groups.set(relPhrase(e.rel), [...(groups.get(relPhrase(e.rel)) ?? []), e.target]);
    else if (e.target === selectedId) groups.set(`(${relPhrase(e.rel)} this)`, [...(groups.get(`(${relPhrase(e.rel)} this)`) ?? []), e.source]);
  }

  return (
    <div className="grid gap-4 rounded-[var(--radius-card)] border border-line bg-panel p-4 md:grid-cols-2">
      <section aria-labelledby="graph-list-nodes">
        <h3 id="graph-list-nodes" className="mb-2 text-sm font-medium">Nodes in this view ({nodes.length})</h3>
        <ul className="flex max-h-[560px] flex-col gap-0.5 overflow-y-auto pr-1">
          {ordered.map((n) => {
            const rank = sourceRanks.get(n.id);
            return (
              <li key={n.id}>
                <button
                  type="button"
                  aria-current={n.id === selectedId ? "true" : undefined}
                  onClick={() => onSelect({ kind: "node", id: n.id })}
                  className={`flex w-full items-start justify-between gap-2 rounded-md px-2 py-1.5 text-left text-sm hover:bg-card ${n.id === selectedId ? "bg-accent-tint text-accent-soft" : "text-ink"}`}
                >
                  <span className="[overflow-wrap:anywhere]">
                    {icon(n)}
                    <span className="sr-only">{KIND_LABEL[n.kind]}: </span>
                    {nodeLabel(n)}
                    {n.id === seed && <span className="ml-1.5 text-xs text-accent">(seed)</span>}
                    {rank !== undefined && <span className="ml-1.5 text-xs text-source">(hit #{rank})</span>}
                  </span>
                  <span className="shrink-0 font-mono text-xs text-muted">{degree.get(n.id) ?? 0}<span className="sr-only"> connections in this view</span></span>
                </button>
              </li>
            );
          })}
        </ul>
      </section>
      <section aria-labelledby="graph-list-connections" aria-live="polite">
        <h3 id="graph-list-connections" className="mb-2 text-sm font-medium [overflow-wrap:anywhere]">
          {selected ? <>Connections of {nodeLabel(selected)}</> : "Connections"}
        </h3>
        {selected ? (
          groups.size ? (
            <div className="flex flex-col gap-3">
              {[...groups.entries()].map(([phrase, ids]) => (
                <div key={phrase}>
                  <h4 className="mb-1 text-xs font-medium uppercase tracking-wide text-muted">{phrase} ({ids.length})</h4>
                  <ul className="flex flex-col gap-1">
                    {ids.map((id) => {
                      const n = byId.get(id);
                      return n && (
                        <li key={`${phrase}-${id}`}>
                          <button type="button" onClick={() => onSelect({ kind: "node", id })} className="text-left text-sm text-accent hover:text-accent-soft [overflow-wrap:anywhere]">
                            {icon(n)}{nodeLabel(n)}
                          </button>
                        </li>
                      );
                    })}
                  </ul>
                </div>
              ))}
            </div>
          ) : (
            <p className="text-sm text-muted">No connections in this view.</p>
          )
        ) : (
          <p className="text-sm text-muted">Choose a node to list its citations, authors, concepts and venue.</p>
        )}
      </section>
    </div>
  );
}
