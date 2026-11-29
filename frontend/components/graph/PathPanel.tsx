"use client";
// Two-node path mode over GET /api/v1/graph/{node}/path (at most 4 kg_links hops).
import { Panel, buttonSmall } from "@/components/ui";
import type { GraphProblem } from "@/lib/graph/errors";
import { KIND_LABEL, LIMITS, nodeLabel, relPhrase, type GraphView, type PathResult as Path } from "@/lib/graph/model";

import type { Selection } from "./GraphCanvas";

export type PathState = {
  from: string | null;
  to: string | null;
  status: "idle" | "loading" | "done" | "error";
  result: Path | null;
  problem: GraphProblem | null;
};

type Props = {
  path: PathState;
  view: GraphView;
  blocked: boolean;
  onChange: (next: Partial<Pick<PathState, "from" | "to">>) => void;
  onRun: () => void;
  onClear: () => void;
  onSelect: (selection: Selection) => void;
};

export function PathPanel({ path, view, blocked, onChange, onRun, onClear, onSelect }: Props) {
  const choices = [...view.nodes].sort((a, b) => a.kind.localeCompare(b.kind) || nodeLabel(a).localeCompare(nodeLabel(b), "en"));
  const ready = path.from !== null && path.to !== null && path.from !== path.to;
  const picker = (end: "from" | "to", label: string) => (
    <label className="flex flex-col gap-1 text-xs text-muted">
      {label}
      <select
        aria-label={`Path ${label.toLowerCase()} node`}
        className="w-full rounded-[var(--radius-control)] border border-line bg-page px-2 py-1.5 text-sm text-ink"
        value={path[end] ?? ""}
        onChange={(e) => onChange({ [end]: e.target.value || null })}
      >
        <option value="">Choose a node in view...</option>
        {choices.map((n) => <option key={n.id} value={n.id}>{KIND_LABEL[n.kind]}: {nodeLabel(n)}</option>)}
        {/* Keep an end chosen earlier even if Back removed it from the view. */}
        {path[end] !== null && !choices.some((n) => n.id === path[end]) && <option value={path[end]!}>{path[end]}</option>}
      </select>
    </label>
  );

  return (
    <Panel className="!p-5">
      <h2 className="mb-1 font-mono text-[11px] uppercase tracking-[0.18em] text-accent">Path between two nodes</h2>
      <p className="mb-3 text-xs text-muted">
        Shortest chain over citations, authors, concepts and venues, at most {LIMITS.maxPathLinks} links. A link in either direction counts.
      </p>
      <div className="flex flex-col gap-2">
        {picker("from", "Start")}
        {picker("to", "End")}
        <div className="flex flex-wrap gap-2">
          <button type="button" className={buttonSmall} disabled={!ready || blocked} onClick={onRun}>
            {path.status === "loading" ? "Finding path..." : "Find path"}
          </button>
          {(path.from !== null || path.to !== null || path.result) && <button type="button" className={buttonSmall} onClick={onClear}>Clear path</button>}
        </div>
      </div>
      <div aria-live="polite" className="mt-3">
        {path.status === "error" && path.problem && <p role="alert" className="text-sm text-danger">{path.problem.title}: {path.problem.message}</p>}
        {path.status === "done" && path.result && <PathResult result={path.result} view={view} onSelect={onSelect} />}
      </div>
    </Panel>
  );
}

function PathResult({ result, view, onSelect }: { result: Path; view: GraphView; onSelect: Props["onSelect"] }) {
  if (!result.found) {
    return (
      <div className="rounded-[var(--radius-control)] border border-line bg-page p-3 text-sm">
        <p className="font-medium">No path within {result.max_depth} links</p>
        <p className="mt-1 text-muted">The search follows at most 50 links per node, so this does not mean the two are unrelated.</p>
      </div>
    );
  }
  const missing = result.nodes.filter((n) => !view.nodes.some((v) => v.id === n.id)).length;
  return (
    <div className="rounded-[var(--radius-control)] border border-accent/40 bg-page p-3 text-sm">
      <p className="mb-2 font-medium">{result.edges.length} {result.edges.length === 1 ? "link" : "links"}</p>
      <ol className="flex flex-col gap-1">
        {result.nodes.map((n, i) => {
          const edge = result.edges[i];
          return (
            <li key={n.id}>
              <button type="button" className="text-left text-accent hover:text-accent-soft [overflow-wrap:anywhere]" onClick={() => onSelect({ kind: "node", id: n.id })}>
                <span className="mr-1 font-mono text-xs text-muted">{i + 1}.</span>
                <span className="text-muted">{KIND_LABEL[n.kind]}: </span>{n.label}
              </button>
              {edge && <p className="ml-5 font-mono text-[11px] text-muted">↓ {relPhrase(edge.rel)}</p>}
            </li>
          );
        })}
      </ol>
      {missing > 0 && <p className="mt-2 text-xs text-amber">{missing} path {missing === 1 ? "node" : "nodes"} could not be added: the view is at its {LIMITS.maxNodes}-node cap.</p>}
    </div>
  );
}
