// Pure graph-view model for the knowledge-graph explorer (card #28.5): merging bounded API
// responses, the deterministic radial layout, visible degree, and view filters. No React or
// browser APIs, so it runs under `node --test` and every result is reproducible.
import type { Schemas } from "@/lib/api/client";

export type GNode = Schemas["KgNode"];
export type NodeKind = GNode["kind"];
export type RelType = string;
export type GEdge = Schemas["KgEdge"] & { id: string };
export type Pos = { x: number; y: number };

// Mirrors citehop/papers.py: the API caps one response at 200 nodes, 50 edges per node,
// 2 hops and 4 path links. The view as a whole stays within maxNodes / maxEdges.
export const LIMITS = { defaultNodes: 60, perNode: 12, maxNodes: 200, maxEdges: 400, maxPathLinks: 4 } as const;
export const KINDS: NodeKind[] = ["paper", "author", "concept", "venue"];
export const KIND_LABEL: Record<NodeKind, string> = { paper: "Paper", author: "Author", concept: "Concept", venue: "Venue" };
export const CITATION_RELS = new Set(["cites", "cited_by"]);

export const NODE_SIZE: Record<NodeKind, { width: number; height: number }> = {
  paper: { width: 188, height: 64 },
  author: { width: 150, height: 40 },
  concept: { width: 164, height: 40 },
  venue: { width: 176, height: 40 },
};

export type GraphView = {
  seed: string; // node id of the exploration seed
  hops: 1 | 2;
  nodes: GNode[]; // insertion order is deterministic (API order)
  edges: GEdge[];
  positions: Record<string, Pos>;
  truncated: boolean; // the API cut a response, or the view cap dropped elements
  expanded: string[]; // node ids whose neighborhood was merged in
  sql: string; // the one-hop query the API ran (read-only SQL panel)
};

export type Neighborhood = Pick<Schemas["KnowledgeGraph"], "center" | "hops" | "truncated" | "nodes" | "edges" | "sql">;
export type PathResult = Schemas["KnowledgePath"];

export const edgeId = (e: Schemas["KgEdge"]) => `${e.source}|${e.rel}|${e.target}`;
export const nodeLabel = (n: GNode) => n.label;
export const kindOf = (id: string) => id.split(":")[0] as NodeKind;

/** The corpusid of a paper node id, or null for other kinds. */
export function paperId(id: string): number | null {
  const match = /^paper:([1-9][0-9]*)$/.exec(id);
  return match ? Number(match[1]) : null;
}

/** Human wording of a kg_links relation, read as "source <phrase> target". */
export function relPhrase(rel: RelType): string {
  return { cites: "cites", cited_by: "is cited by", written_by: "is written by", wrote: "wrote", published_in: "is published in", uses: "uses", addresses: "addresses", evaluates_on: "evaluates on", proposes: "proposes" }[rel] ?? rel.replace(/_/g, " ");
}

/** A fresh view from one response, laid out radially around its center. */
export function viewFromNeighborhood(nb: Neighborhood): GraphView {
  const nodes = nb.nodes.slice(0, LIMITS.maxNodes);
  const ids = new Set(nodes.map((n) => n.id));
  const edges = nb.edges
    .filter((e) => ids.has(e.source) && ids.has(e.target))
    .slice(0, LIMITS.maxEdges)
    .map((e) => ({ ...e, id: edgeId(e) }));
  const view: GraphView = {
    seed: nb.center,
    hops: nb.hops === 2 ? 2 : 1,
    nodes,
    edges,
    positions: {},
    truncated: nb.truncated || nodes.length < nb.nodes.length || edges.length < nb.edges.length,
    expanded: [nb.center],
    sql: nb.sql,
  };
  return { ...view, positions: radialLayout(view) };
}

type Merge = { view: GraphView; added: string[]; dropped: number };

/** Undirected identity, so "a cites b" and "b cited_by a" count as one edge. */
function pairKey(e: Schemas["KgEdge"]) {
  return [e.source, e.target].sort().join("|");
}

/**
 * Adds new nodes/edges in API order while the whole view stays within the caps. Existing
 * positions never move; added nodes are placed around `anchor`.
 */
function mergeInto(view: GraphView, nodes: GNode[], edges: Schemas["KgEdge"][], anchor: string | ((id: string, positions: Record<string, Pos>) => string)): Merge {
  const have = new Set(view.nodes.map((n) => n.id));
  const fresh = nodes.filter((n) => !have.has(n.id));
  const room = Math.max(0, LIMITS.maxNodes - view.nodes.length);
  const added = fresh.slice(0, room);
  const ids = new Set([...have, ...added.map((n) => n.id)]);
  const pairs = new Set(view.edges.map(pairKey));
  const newEdges: GEdge[] = [];
  for (const e of edges) {
    if (!ids.has(e.source) || !ids.has(e.target) || pairs.has(pairKey(e))) continue;
    pairs.add(pairKey(e));
    newEdges.push({ ...e, id: edgeId(e) });
  }
  const edgeRoom = Math.max(0, LIMITS.maxEdges - view.edges.length);
  const keptEdges = newEdges.slice(0, edgeRoom);
  const dropped = fresh.length - added.length + newEdges.length - keptEdges.length;

  const next: GraphView = { ...view, nodes: [...view.nodes, ...added], edges: [...view.edges, ...keptEdges] };
  const positions = { ...view.positions };
  for (const node of added) {
    const parent = typeof anchor === "string" ? anchor : anchor(node.id, positions);
    positions[node.id] = placeNear(node, parent, next, positions);
  }
  return { view: { ...next, positions, truncated: view.truncated || dropped > 0 }, added: added.map((n) => n.id), dropped };
}

/** Merge a neighborhood fetched for `parent` (expansion). */
export function expandView(view: GraphView, parent: string, nb: Neighborhood): Merge {
  const merged = mergeInto(view, nb.nodes, nb.edges, parent);
  const expanded = view.expanded.includes(parent) ? view.expanded : [...view.expanded, parent];
  return { ...merged, view: { ...merged.view, truncated: merged.view.truncated || nb.truncated, expanded } };
}

/** Merge a path's nodes and edges; each missing node is placed next to its predecessor. */
export function addPath(view: GraphView, path: PathResult): Merge {
  const order = path.nodes.map((n) => n.id);
  const anchor = (id: string, positions: Record<string, Pos>) => {
    const i = order.indexOf(id);
    for (let j = i - 1; j >= 0; j--) if (order[j] in positions) return order[j];
    return order.slice(i + 1).find((other) => other in positions) ?? view.seed;
  };
  return mergeInto(view, path.nodes, path.edges, anchor);
}

/** Append to a bounded history, always keeping the first entry (the seed view Reset returns to). */
export function pushHistory<T>(history: T[], entry: T, limit: number): T[] {
  const next = [...history, entry];
  return next.length <= limit ? next : [next[0], ...next.slice(next.length - (limit - 1))];
}

// --- view filters and degree --------------------------------------------------------------

/** Nodes of the shown kinds (the seed always stays) and the edges between them. */
export function visibleGraph(view: GraphView, shownKinds: ReadonlySet<NodeKind>) {
  const nodes = view.nodes.filter((n) => n.id === view.seed || shownKinds.has(n.kind));
  const ids = new Set(nodes.map((n) => n.id));
  const edges = view.edges.filter((e) => ids.has(e.source) && ids.has(e.target));
  return { nodes, edges, hidden: view.nodes.length - nodes.length };
}

/** Edges touching each node among the given (visible) edges: "connections in this view". */
export function viewDegree(edges: GEdge[]): Map<string, number> {
  const degree = new Map<string, number>();
  for (const e of edges) {
    degree.set(e.source, (degree.get(e.source) ?? 0) + 1);
    degree.set(e.target, (degree.get(e.target) ?? 0) + 1);
  }
  return degree;
}

export function degreeTier(degree: number): 0 | 1 | 2 {
  return degree >= 8 ? 2 : degree >= 3 ? 1 : 0;
}

/** Ids of a node and everything one visible edge away. */
export function neighborhoodOf(id: string, edges: GEdge[]): Set<string> {
  const out = new Set([id]);
  for (const e of edges) {
    if (e.source === id) out.add(e.target);
    if (e.target === id) out.add(e.source);
  }
  return out;
}

// --- deterministic layout -----------------------------------------------------------------

// Rings are ellipses (wider than tall) because the cards are; ASPECT keeps left/right
// neighbors on adjacent rings from overlapping. SPACING is the minimum gap along a ring.
const ASPECT = 1.9;
const FIRST_RING = 210;
const RING_STEP = 100;
const SPACING = 112;
const MARGIN = 14;

const sizeOf = (n: GNode) => NODE_SIZE[n.kind];

function overlaps(a: Pos, sa: { width: number; height: number }, b: Pos, sb: { width: number; height: number }) {
  return Math.abs(a.x - b.x) * 2 < sa.width + sb.width + 2 * MARGIN && Math.abs(a.y - b.y) * 2 < sa.height + sb.height + 2 * MARGIN;
}

/** Center positions (React Flow positions are top-left; the canvas converts). */
export function radialLayout(view: Pick<GraphView, "seed" | "nodes" | "edges">): Record<string, Pos> {
  const byId = new Map(view.nodes.map((n) => [n.id, n]));
  const adjacent = new Map<string, string[]>();
  for (const e of view.edges) {
    adjacent.set(e.source, [...(adjacent.get(e.source) ?? []), e.target]);
    adjacent.set(e.target, [...(adjacent.get(e.target) ?? []), e.source]);
  }
  // BFS depth from the seed over visible edges; parents give each node an angular home.
  const depth = new Map<string, number>([[view.seed, 0]]);
  const parent = new Map<string, string>();
  const queue = [view.seed];
  while (queue.length) {
    const id = queue.shift()!;
    const next = [...(adjacent.get(id) ?? [])].sort();
    for (const other of next) {
      if (depth.has(other) || !byId.has(other)) continue;
      depth.set(other, depth.get(id)! + 1);
      parent.set(other, id);
      queue.push(other);
    }
  }
  const unreachable = Math.max(0, ...depth.values()) + 1;
  const rings = new Map<number, GNode[]>();
  for (const n of view.nodes) {
    if (n.id === view.seed) continue;
    const d = depth.get(n.id) ?? unreachable;
    rings.set(d, [...(rings.get(d) ?? []), n]);
  }

  const positions: Record<string, Pos> = {};
  const angle = new Map<string, number>();
  const placed: { pos: Pos; size: { width: number; height: number } }[] = [];
  const put = (n: GNode, pos: Pos) => {
    const size = sizeOf(n);
    while (placed.some((p) => overlaps(pos, size, p.pos, p.size))) {
      const r = Math.hypot(pos.x / ASPECT, pos.y) || 1; // push outward along the same ray
      pos = { x: (pos.x * (r + 24)) / r, y: (pos.y * (r + 24)) / r };
    }
    positions[n.id] = pos;
    placed.push({ pos, size });
  };
  if (byId.has(view.seed)) {
    put(byId.get(view.seed)!, { x: 0, y: 0 });
    angle.set(view.seed, -Math.PI / 2);
  }

  let radius = FIRST_RING - RING_STEP;
  for (const d of [...rings.keys()].sort((a, b) => a - b)) {
    // Kinds in KINDS order (papers first); deeper rings follow their parent's angle.
    const members = rings.get(d)!.sort((a, b) => {
      const pa = angle.get(parent.get(a.id) ?? "") ?? 0;
      const pb = angle.get(parent.get(b.id) ?? "") ?? 0;
      if (d > 1 && pa !== pb) return pa - pb;
      if (a.kind !== b.kind) return KINDS.indexOf(a.kind) - KINDS.indexOf(b.kind);
      return nodeLabel(a).localeCompare(nodeLabel(b), "en") || a.id.localeCompare(b.id);
    });
    let i = 0;
    let ring = 0;
    while (i < members.length) {
      radius += RING_STEP;
      const capacity = Math.max(6, Math.floor((2 * Math.PI * radius) / SPACING));
      const batch = members.slice(i, i + capacity);
      const offset = ring % 2 ? Math.PI / batch.length : 0;
      batch.forEach((n, k) => {
        const a = -Math.PI / 2 + offset + (2 * Math.PI * k) / batch.length;
        angle.set(n.id, a);
        put(n, { x: Math.round(Math.cos(a) * radius * ASPECT), y: Math.round(Math.sin(a) * radius) });
      });
      i += batch.length;
      ring += 1;
    }
  }
  return positions;
}

/**
 * First free slot around `parentId`, facing away from the view's center. Slots are tried
 * in a fixed order on growing rings, so the same graph always yields the same placement.
 */
export function placeNear(node: GNode, parentId: string, view: Pick<GraphView, "nodes">, positions: Record<string, Pos>): Pos {
  const sizes = new Map(view.nodes.map((n) => [n.id, sizeOf(n)]));
  const origin = positions[parentId] ?? { x: 0, y: 0 };
  const others = Object.entries(positions);
  const cx = others.reduce((s, [, p]) => s + p.x, 0) / (others.length || 1);
  const cy = others.reduce((s, [, p]) => s + p.y, 0) / (others.length || 1);
  const away = origin.x === cx && origin.y === cy ? -Math.PI / 2 : Math.atan2(origin.y - cy, (origin.x - cx) / ASPECT);
  const size = sizeOf(node);
  for (let ring = 0; ; ring++) {
    const radius = 150 + ring * 80;
    const slots = Math.max(6, Math.floor((2 * Math.PI * radius) / SPACING));
    for (let k = 0; k < slots; k++) {
      const step = Math.ceil(k / 2) * (k % 2 ? 1 : -1); // 0, +1, -1, +2, -2, ...
      const a = away + (2 * Math.PI * step) / slots;
      const pos = { x: Math.round(origin.x + Math.cos(a) * radius * ASPECT), y: Math.round(origin.y + Math.sin(a) * radius) };
      if (!others.some(([id, p]) => overlaps(pos, size, p, sizes.get(id) ?? NODE_SIZE.paper))) return pos;
    }
  }
}
