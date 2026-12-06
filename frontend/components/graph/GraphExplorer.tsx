"use client";
// Graph view state: bounded fetches, history (Back/Reset), selection, kind filters, Search
// hit badges and path mode. The canvas and the connection list render the same visible graph.
import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { Chip, Panel, buttonSmall as smallButton } from "@/components/ui";
import { api } from "@/lib/api/client";
import { load } from "@/lib/api/load";
import { graphProblem, type GraphProblem } from "@/lib/graph/errors";
import {
  KINDS, KIND_LABEL, LIMITS, addPath, edgeId, expandView, nodeLabel, pushHistory, radialLayout, viewFromNeighborhood, visibleGraph,
  type GraphView, type NodeKind,
} from "@/lib/graph/model";

import { ConnectionList } from "./ConnectionList";
import { KIND_STYLE } from "./flow-parts";
import { GraphCanvas, type Selection } from "./GraphCanvas";
import { Inspector } from "./Inspector";
import { PathPanel, type PathState } from "./PathPanel";

// Each entry carries the depth it was fetched with, so Back/Reset restore both.
type Entry = { view: GraphView; label: string; hops: 1 | 2 };

const HISTORY_LIMIT = 30;
const EMPTY_PATH: PathState = { from: null, to: null, status: "idle", result: null, problem: null };

type Props = {
  seed: string; // node id, for example paper:110
  sources: string[]; // paper node ids from the Search page, best first
};

export function GraphExplorer({ seed, sources }: Props) {
  const [history, setHistory] = useState<Entry[]>([]);
  const [selection, setSelection] = useState<Selection>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [problem, setProblem] = useState<GraphProblem | null>(null);
  const [mode, setMode] = useState<"canvas" | "list">("canvas");
  const [shownKinds, setShownKinds] = useState<Set<NodeKind>>(() => new Set(KINDS));
  const [fitTick, setFitTick] = useState(0);
  const [path, setPath] = useState<PathState>(EMPTY_PATH);
  const request = useRef(0);
  const pathRequest = useRef(0);

  const current = history.at(-1) ?? null;
  const view = current?.view ?? null;
  const hops = current?.hops ?? 1;
  const blocked = (problem?.blocksTraversal ?? false) || path.status === "loading";
  const shown = useMemo(() => (view ? visibleGraph(view, shownKinds) : null), [view, shownKinds]);

  const push = useCallback((entry: Entry, refit: boolean) => {
    setHistory((h) => pushHistory(h, entry, HISTORY_LIMIT));
    if (refit) setFitTick((t) => t + 1);
  }, []);

  const fetchGraph = useCallback((node: string, depth: 1 | 2) =>
    load(() => api.GET("/api/v1/graph/{node}", { params: { path: { node }, query: { hops: depth, max_nodes: LIMITS.defaultNodes, per_node: LIMITS.perNode } } })), []);

  /** Start a new exploration from `node` (initial load, Explore from here, depth change). */
  const explore = useCallback(async (node: string, depth: 1 | 2, label: string, replace = false) => {
    const token = ++request.current;
    setBusy(`Loading the neighborhood of ${label}...`);
    const result = await fetchGraph(node, depth);
    if (token !== request.current) return; // a newer action superseded this one
    setBusy(null);
    if (!result.ok) {
      setProblem(graphProblem(result.status, result.error));
      return;
    }
    setProblem(null);
    const entry = { view: viewFromNeighborhood(result.data), label, hops: depth };
    if (replace) {
      setHistory([entry]);
      setFitTick((t) => t + 1);
    } else push(entry, true);
    setSelection(null);
    const url = new URL(window.location.href);
    url.searchParams.set("node", node);
    url.searchParams.delete("paper");
    window.history.replaceState(window.history.state, "", url);
  }, [fetchGraph, push]);

  const started = useRef(false);
  useEffect(() => {
    if (started.current) return; // Strict Mode mounts twice; load the seed once
    started.current = true;
    void explore(seed, 1, "the seed", true);
  }, [explore, seed]);

  const expand = useCallback(async (nodeId: string) => {
    if (!view) return;
    const node = view.nodes.find((n) => n.id === nodeId);
    if (!node) return;
    const token = ++request.current;
    setBusy(`Expanding ${node.label}...`);
    const result = await fetchGraph(nodeId, 1);
    if (token !== request.current) return;
    setBusy(null);
    if (!result.ok) {
      setProblem(graphProblem(result.status, result.error));
      return;
    }
    const merged = expandView(view, nodeId, result.data);
    setProblem(null);
    push({ view: merged.view, label: `Expanded ${node.label} (+${merged.added.length})`, hops }, false);
  }, [view, hops, fetchGraph, push]);

  const runPath = useCallback(async (from: string, to: string) => {
    if (!view || busy) return;
    const token = ++pathRequest.current;
    setPath((p) => ({ ...p, from, to, status: "loading", result: null, problem: null }));
    const result = await load(() => api.GET("/api/v1/graph/{node}/path", { params: { path: { node: from }, query: { target: to } } }));
    if (token !== pathRequest.current) return;
    if (!result.ok) {
      const issue = graphProblem(result.status, result.error);
      setPath((p) => ({ ...p, status: "error", problem: issue }));
      if (issue.blocksTraversal) setProblem(issue);
      return;
    }
    setPath((p) => ({ ...p, status: "done", result: result.data }));
    if (!result.data.found) return;
    const merged = addPath(view, result.data);
    if (merged.added.length || merged.dropped || merged.view.edges.length !== view.edges.length) {
      const names = result.data.nodes;
      push({ view: merged.view, label: `Path ${names[0]?.label} → ${names.at(-1)?.label}`, hops }, false);
    }
  }, [view, hops, busy, push]);

  // --- navigation -------------------------------------------------------------------------

  const back = () => {
    request.current++; // drop any in-flight result
    pathRequest.current++; // a late path result would merge into the view Back removed
    setBusy(null);
    setPath((p) => (p.status === "loading" ? { ...p, status: "idle" } : p));
    setHistory((h) => (h.length > 1 ? h.slice(0, -1) : h));
    setFitTick((t) => t + 1);
  };
  const reset = () => {
    request.current++;
    pathRequest.current++;
    setBusy(null);
    setHistory((h) => h.slice(0, 1)); // the pinned seed view and its depth
    setSelection(null);
    setPath(EMPTY_PATH);
    setFitTick((t) => t + 1);
  };
  const resetLayout = () => {
    if (!view) return;
    push({ view: { ...view, positions: radialLayout(view) }, label: "Reset layout", hops }, true);
  };
  const toggleKind = (kind: NodeKind) =>
    setShownKinds((s) => {
      const next = new Set(s);
      if (next.has(kind)) next.delete(kind);
      else next.add(kind);
      return next;
    });

  // --- derived highlight state ------------------------------------------------------------

  const sourceRanks = useMemo(() => new Map(sources.map((id, i) => [id, i + 1])), [sources]);
  const pathNodes = useMemo(() => (path.result?.found ? path.result.nodes.map((n) => n.id) : []), [path.result]);
  const pathEdges = useMemo(() => {
    if (!path.result?.found || !view) return new Set<string>();
    // A path step may be stored the other way round in the view (cites vs cited_by).
    const pairs = new Set(path.result.edges.map((e) => [e.source, e.target].sort().join("|")));
    return new Set(view.edges.filter((e) => pairs.has([e.source, e.target].sort().join("|"))).map(edgeId));
  }, [path.result, view]);

  const selectedNode = selection?.kind === "node" ? view?.nodes.find((n) => n.id === selection.id) : undefined;
  const selectedEdge = selection?.kind === "edge" ? view?.edges.find((e) => e.id === selection.id) : undefined;
  const atCap = (view?.nodes.length ?? 0) >= LIMITS.maxNodes;

  // --- render -----------------------------------------------------------------------------

  if (!view || !shown) {
    return problem ? <ProblemBanner problem={problem} onRetry={() => explore(seed, hops, "the seed", true)} /> : (
      <div role="status" className="grid h-[420px] place-items-center rounded-[var(--radius-card)] border border-line bg-panel text-muted">
        {busy ?? "Loading the graph..."}
      </div>
    );
  }

  const seedNode = view.nodes.find((n) => n.id === view.seed);

  return (
    <div className="flex flex-col gap-4">
      {/* Toolbar: every control is a visible button or input, usable without hover. */}
      <div className="flex flex-wrap items-center gap-2 rounded-[var(--radius-card)] border border-line bg-panel p-3">
        <button type="button" className={smallButton} onClick={back} disabled={history.length < 2} aria-label={history.length > 1 ? `Back: undo "${current?.label}"` : "Back"}>
          ← Back
        </button>
        <button type="button" className={smallButton} onClick={reset} disabled={history.length < 2 && !path.result}>Reset</button>
        <button type="button" className={smallButton} onClick={resetLayout}>Reset layout</button>
        <span className="mx-1 hidden h-5 w-px bg-line sm:block" aria-hidden />
        <label className="flex items-center gap-1.5 text-sm text-muted">
          Depth
          <select
            className="rounded-[var(--radius-control)] border border-line bg-page px-2 py-1 text-sm text-ink"
            value={hops}
            disabled={blocked || busy !== null}
            onChange={(e) => seedNode && explore(view.seed, e.target.value === "2" ? 2 : 1, seedNode.label)}
          >
            <option value="1">1 hop</option>
            <option value="2">2 hops</option>
          </select>
        </label>
        <fieldset className="flex flex-wrap items-center gap-3 text-sm text-muted">
          <legend className="sr-only">Node kinds to show</legend>
          {KINDS.filter((k) => k !== "paper").map((kind) => (
            <label key={kind} className="flex items-center gap-1.5">
              <input type="checkbox" className="accent-[var(--color-accent)]" checked={shownKinds.has(kind)} onChange={() => toggleKind(kind)} />
              <span className={KIND_STYLE[kind].text} aria-hidden>{KIND_STYLE[kind].icon}</span>
              {KIND_LABEL[kind]}s
            </label>
          ))}
        </fieldset>
        <div className="ml-auto flex rounded-[var(--radius-control)] border border-line p-0.5" role="group" aria-label="Display">
          {(["canvas", "list"] as const).map((m) => (
            <button key={m} type="button" aria-pressed={mode === m} onClick={() => setMode(m)}
              className={`rounded-[7px] px-3 py-1 text-sm ${mode === m ? "bg-accent-tint text-accent-soft" : "text-muted hover:text-ink"}`}>
              {m === "canvas" ? "Canvas" : "Connection list"}
            </button>
          ))}
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm text-muted" aria-live="polite">
        <span>
          Seed <strong className="font-medium text-ink [overflow-wrap:anywhere]">{seedNode ? nodeLabel(seedNode) : view.seed}</strong> · depth {view.hops} ·{" "}
          <span className="font-mono">{shown.nodes.length} nodes · {shown.edges.length} edges</span>
          {shown.hidden > 0 && <> · {shown.hidden} hidden by the kind filter</>}
        </span>
        {busy && <span role="status" className="text-accent-soft">{busy}</span>}
      </div>

      {view.truncated && (
        <p className="rounded-[var(--radius-control)] border border-amber/40 bg-amber-tint px-3 py-2 text-sm text-amber">
          <strong className="font-semibold">Showing a limited neighborhood.</strong> Each node shows at most {LIMITS.perNode} of its links (most cited first) and the view holds at most {LIMITS.maxNodes} nodes, so degree counts describe this view only.
          {atCap && " The view is full: go Back or Reset before expanding further."}
        </p>
      )}
      {view.edges.length === 0 && (
        <p className="rounded-[var(--radius-control)] border border-line bg-panel px-3 py-2 text-sm text-muted">
          This node has no citations, authors, concepts or venue in the database.
        </p>
      )}
      {problem && <ProblemBanner problem={problem} onRetry={() => setProblem(null)} retryLabel="Dismiss" />}

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_360px]">
        <div className="min-w-0">
          {mode === "canvas" ? (
            <div className="h-[62vh] min-h-[380px] overflow-hidden rounded-[var(--radius-card)] border border-line lg:h-[680px]">
              <GraphCanvas
                nodes={shown.nodes}
                edges={shown.edges}
                positions={view.positions}
                seed={view.seed}
                selection={selection}
                sourceRanks={sourceRanks}
                pathNodes={pathNodes}
                pathEdges={pathEdges}
                fitKey={`${fitTick}`}
                onSelect={setSelection}
              />
            </div>
          ) : (
            <ConnectionList nodes={shown.nodes} edges={shown.edges} seed={view.seed} selection={selection} sourceRanks={sourceRanks} onSelect={setSelection} />
          )}
          <Legend />
          <SqlPanel sql={view.sql} />
        </div>

        <aside className="flex min-w-0 flex-col gap-4" aria-label="Graph details">
          <Inspector
            node={selectedNode}
            edge={selectedEdge}
            view={view}
            sourceRanks={sourceRanks}
            blocked={blocked || busy !== null}
            atCap={atCap}
            expanded={selectedNode ? view.expanded.includes(selectedNode.id) : false}
            pathFrom={path.from}
            pathTo={path.to}
            onExpand={expand}
            onExplore={(nodeId, label) => explore(nodeId, hops, label)}
            onSelect={setSelection}
            onPathEnd={(end, nodeId) => setPath((p) => ({ ...p, [end]: nodeId, status: "idle", result: null, problem: null }))}
          />
          <PathPanel
            path={path}
            view={view}
            blocked={blocked || busy !== null}
            onChange={(next) => setPath((p) => ({ ...p, ...next, status: "idle", result: null, problem: null }))}
            onRun={() => path.from !== null && path.to !== null && runPath(path.from, path.to)}
            onClear={() => setPath(EMPTY_PATH)}
            onSelect={setSelection}
          />
        </aside>
      </div>
    </div>
  );
}

/** The one-hop query behind every fetch, read-only: shown, never editable or sent back. */
function SqlPanel({ sql }: { sql: string }) {
  return (
    <details className="mt-4 rounded-[var(--radius-card)] border border-line bg-panel">
      <summary className="cursor-pointer px-4 py-3 text-sm text-ink">SQL behind this view (read-only)</summary>
      <Panel className="!rounded-none !border-0 !border-t !border-line">
        <p className="mb-2 text-xs text-muted">Each hop runs this query once for the whole frontier. Ids are bound as JSON arrays; the result is exactly the kg_links rows of those nodes.</p>
        <pre className="max-h-[420px] overflow-auto whitespace-pre rounded-[var(--radius-control)] bg-page p-3 font-mono text-[11.5px] leading-relaxed text-ink/90">{sql}</pre>
      </Panel>
    </details>
  );
}

function ProblemBanner({ problem, onRetry, retryLabel = "Retry" }: { problem: GraphProblem; onRetry: () => void; retryLabel?: string }) {
  return (
    <div role="alert" className="flex flex-col gap-2 rounded-[var(--radius-card)] border border-danger/40 bg-danger-tint p-4">
      <p className="font-medium text-ink">{problem.title}</p>
      <p className="text-sm text-ink/85">{problem.message}</p>
      <div className="flex flex-wrap gap-2">
        <button type="button" className={smallButton} onClick={onRetry}>{retryLabel}</button>
        <Link href="/" className={smallButton}>Go to Search</Link>
        <Link href="/library" className={smallButton}>Go to Library</Link>
      </div>
    </div>
  );
}

function Legend() {
  return (
    <ul className="mt-3 flex flex-wrap gap-x-5 gap-y-2 text-xs text-muted" aria-label="Legend">
      <li className="flex items-center gap-1.5"><span aria-hidden className="h-0.5 w-6 bg-[#4b5677]" />→ citation (arrow points at the cited paper)</li>
      <li className="flex items-center gap-1.5"><span aria-hidden className="w-6 border-t border-dashed border-amber" />author, concept or venue link</li>
      {KINDS.filter((k) => k !== "paper").map((k) => (
        <li key={k} className={`flex items-center gap-1.5 ${KIND_STYLE[k].text}`}><span aria-hidden>{KIND_STYLE[k].icon}</span>{KIND_LABEL[k]}</li>
      ))}
      <li className="flex items-center gap-1.5"><Chip tone="accent">Seed</Chip></li>
      <li className="flex items-center gap-1.5"><span className="rounded bg-source px-1.5 font-mono text-[10px] font-semibold text-page">HIT #n</span> rank on the Search page</li>
      <li>Thicker borders = more connections in this view (not global importance)</li>
    </ul>
  );
}
