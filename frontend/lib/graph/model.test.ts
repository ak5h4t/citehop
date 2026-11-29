// node --test: deterministic layout, bounded merges, and degree for the graph explorer.
import assert from "node:assert/strict";
import { test } from "node:test";

import { graphProblem } from "./errors.ts";
import {
  LIMITS, NODE_SIZE, addPath, expandView, kindOf, neighborhoodOf, paperId, pushHistory, relPhrase,
  viewDegree, viewFromNeighborhood, visibleGraph, type GNode, type GraphView, type Neighborhood,
} from "./model.ts";

const paper = (n: number, depth = 1): GNode => ({ id: `paper:${n}`, kind: "paper", label: `Paper ${n}`, detail: "2020", weight: n, depth });
const author = (n: number): GNode => ({ id: `author:${n}`, kind: "author", label: `Author ${n}`, detail: null, weight: null, depth: 1 });
const concept = (n: number): GNode => ({ id: `concept:${n}`, kind: "concept", label: `Concept ${n}`, detail: "method", weight: 3, depth: 1 });
const cites = (a: number, b: number) => ({ source: `paper:${a}`, target: `paper:${b}`, rel: "cites" });

function nb(center: string, nodes: GNode[], edges: Neighborhood["edges"], extra: Partial<Neighborhood> = {}): Neighborhood {
  return { center, hops: 1, truncated: false, nodes, edges, sql: "SELECT 1", ...extra };
}

/** 100 papers, 200 citations: a ring and chords, so it is dense and cyclic. */
function dense(): Neighborhood {
  const nodes = Array.from({ length: 100 }, (_, i) => paper(i + 1, i === 0 ? 0 : i < 40 ? 1 : 2));
  const edges = [];
  for (let i = 1; i <= 100; i++) edges.push(cites(i, (i % 100) + 1));
  for (let i = 1; i <= 100; i++) edges.push(cites(i, ((i + 36) % 100) + 1));
  return nb("paper:1", nodes, edges, { hops: 2 });
}

function assertNoOverlap(view: GraphView) {
  const boxes = view.nodes.map((n) => ({ id: n.id, ...view.positions[n.id], ...NODE_SIZE[n.kind] }));
  for (let i = 0; i < boxes.length; i++) {
    for (let j = i + 1; j < boxes.length; j++) {
      const a = boxes[i], b = boxes[j];
      const apart = Math.abs(a.x - b.x) * 2 >= a.width + b.width || Math.abs(a.y - b.y) * 2 >= a.height + b.height;
      assert.ok(apart, `${a.id} overlaps ${b.id}`);
    }
  }
}

test("dense cyclic graph lays out without overlaps, deterministically", () => {
  const view = viewFromNeighborhood(dense());
  assert.equal(view.nodes.length, 100);
  assert.deepEqual(view.positions["paper:1"], { x: 0, y: 0 });
  assertNoOverlap(view);
  assert.deepEqual(viewFromNeighborhood(dense()).positions, view.positions);
});

test("mixed kinds lay out without overlaps and keep the SQL", () => {
  const view = viewFromNeighborhood(nb("paper:1", [paper(1, 0), paper(2), author(7), concept(9)], [
    cites(1, 2), { source: "paper:1", target: "author:7", rel: "written_by" }, { source: "paper:1", target: "concept:9", rel: "uses" },
  ]));
  assertNoOverlap(view);
  assert.equal(view.sql, "SELECT 1");
  assert.equal(view.edges.length, 3);
});

test("expansion keeps old positions, places new nodes, and skips reverse duplicates", () => {
  const first = viewFromNeighborhood(nb("paper:1", [paper(1, 0), paper(2)], [cites(1, 2)]));
  const { view, added } = expandView(first, "paper:2", nb("paper:2", [paper(2, 0), paper(1), paper(3)], [
    { source: "paper:2", target: "paper:1", rel: "cited_by" }, cites(2, 3),
  ]));
  assert.deepEqual(added, ["paper:3"]);
  assert.deepEqual(view.positions["paper:1"], first.positions["paper:1"]);
  assert.deepEqual(view.positions["paper:2"], first.positions["paper:2"]);
  assert.equal(view.edges.length, 2, "cites 1->2 and cited_by 2->1 are one edge");
  assert.deepEqual(view.expanded, ["paper:1", "paper:2"]);
  assertNoOverlap(view);
});

test("the view cap drops extra nodes and marks the view truncated", () => {
  const base = viewFromNeighborhood(nb("paper:1", Array.from({ length: LIMITS.maxNodes }, (_, i) => paper(i + 1)), []));
  const { view, dropped } = expandView(base, "paper:1", nb("paper:1", [paper(999)], [cites(1, 999)]));
  assert.equal(view.nodes.length, LIMITS.maxNodes);
  assert.ok(dropped > 0 && view.truncated);
});

test("a path adds its missing nodes next to their predecessor", () => {
  const base = viewFromNeighborhood(nb("paper:1", [paper(1, 0), paper(2)], [cites(1, 2)]));
  const { view, added } = addPath(base, {
    found: true, max_depth: 4, nodes: [paper(1), paper(2), author(5)],
    edges: [cites(1, 2), { source: "paper:2", target: "author:5", rel: "written_by" }],
  });
  assert.deepEqual(added, ["author:5"]);
  assertNoOverlap(view);
});

test("kind filter keeps the seed and drops edges to hidden nodes", () => {
  const view = viewFromNeighborhood(nb("author:7", [author(7), paper(1), concept(9)], [
    { source: "author:7", target: "paper:1", rel: "wrote" }, { source: "paper:1", target: "concept:9", rel: "uses" },
  ]));
  const shown = visibleGraph(view, new Set(["paper"]));
  assert.deepEqual(shown.nodes.map((n) => n.id), ["author:7", "paper:1"]);
  assert.equal(shown.edges.length, 1);
  assert.equal(shown.hidden, 1);
});

test("degree, neighborhood, history, ids and wording", () => {
  const view = viewFromNeighborhood(nb("paper:1", [paper(1, 0), paper(2), paper(3)], [cites(1, 2), cites(1, 3)]));
  assert.equal(viewDegree(view.edges).get("paper:1"), 2);
  assert.deepEqual([...neighborhoodOf("paper:2", view.edges)].sort(), ["paper:1", "paper:2"]);
  assert.deepEqual(pushHistory([1, 2, 3], 4, 3), [1, 3, 4]);
  assert.equal(paperId("paper:12"), 12);
  assert.equal(paperId("author:12"), null);
  assert.equal(kindOf("venue:3"), "venue");
  assert.equal(relPhrase("cited_by"), "is cited by");
  assert.equal(relPhrase("evaluates_on"), "evaluates on");
});

test("graph problems explain failures without leaking details", () => {
  assert.equal(graphProblem(null, null).kind, "unreachable");
  assert.equal(graphProblem(404, { error: "not_found", message: "x" }).kind, "not_found");
  assert.equal(graphProblem(503, { error: "mariadb_unavailable", message: "x" }).blocksTraversal, true);
  assert.equal(graphProblem(422, { error: "invalid_request", message: "hops" }).message, "hops");
});
