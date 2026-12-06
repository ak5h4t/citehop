"use client";
// React Flow surface. Positions come from the deterministic layout in lib/graph/model;
// nothing here moves, creates, or deletes nodes or edges.
import { Background, BackgroundVariant, Controls, MarkerType, MiniMap, Panel, ReactFlow, ReactFlowProvider, useReactFlow } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { useEffect, useMemo, useState } from "react";

import { CITATION_RELS, KIND_LABEL, NODE_SIZE, degreeTier, neighborhoodOf, relPhrase, viewDegree, type GEdge, type GNode, type NodeKind, type Pos } from "@/lib/graph/model";

import { edgeTypes, nodeTypes, type FlowEdge, type FlowNode } from "./flow-parts";

export type Selection = { kind: "node"; id: string } | { kind: "edge"; id: string } | null;

type Props = {
  nodes: GNode[];
  edges: GEdge[];
  positions: Record<string, Pos>;
  seed: string;
  selection: Selection;
  sourceRanks: Map<string, number>;
  pathNodes: string[];
  pathEdges: Set<string>;
  fitKey: string; // changes when the view should be refitted (new seed, reset, back)
  onSelect: (selection: Selection) => void;
};

export function GraphCanvas(props: Props) {
  return (
    <ReactFlowProvider>
      <Canvas {...props} />
    </ReactFlowProvider>
  );
}

// Same values as the theme tokens in app/globals.css (React Flow needs literal colours).
const ACCENT = "#8b7cff";
const LINE = "#4b5677";
const KIND_COLOR: Record<NodeKind, string> = { paper: "#2e3756", author: "#3dd6c6", concept: "#ffb547", venue: "#bdb4ff" };
const MAX_LABELS = 12;

function useDesktop() {
  const [desktop, setDesktop] = useState(false);
  useEffect(() => {
    const query = window.matchMedia("(min-width: 768px)");
    const update = () => setDesktop(query.matches);
    update();
    query.addEventListener("change", update);
    return () => query.removeEventListener("change", update);
  }, []);
  return desktop;
}

function Canvas({ nodes, edges, positions, seed, selection, sourceRanks, pathNodes, pathEdges, fitKey, onSelect }: Props) {
  const { fitView } = useReactFlow();
  const desktop = useDesktop();
  const [hoverEdge, setHoverEdge] = useState<string | null>(null);
  const kinds = useMemo(() => new Map(nodes.map((n) => [n.id, n.kind])), [nodes]);

  const flowNodes = useMemo<FlowNode[]>(() => {
    const degree = viewDegree(edges);
    const selectedNode = selection?.kind === "node" ? selection.id : null;
    const selectedEdge = selection?.kind === "edge" ? edges.find((e) => e.id === selection.id) : undefined;
    const focus = selectedNode ? neighborhoodOf(selectedNode, edges) : selectedEdge ? new Set([selectedEdge.source, selectedEdge.target]) : null;
    return nodes.map((node) => {
      const size = NODE_SIZE[node.kind];
      const pos = positions[node.id] ?? { x: 0, y: 0 };
      const d = degree.get(node.id) ?? 0;
      const step = pathNodes.indexOf(node.id);
      return {
        id: node.id,
        type: node.kind,
        position: { x: pos.x - size.width / 2, y: pos.y - size.height / 2 },
        width: size.width,
        height: size.height,
        draggable: false,
        connectable: false,
        selectable: false,
        ariaLabel: `${KIND_LABEL[node.kind]} ${node.label}`,
        data: {
          node,
          degree: d,
          tier: degreeTier(d),
          isSeed: node.id === seed,
          sourceRank: sourceRanks.get(node.id) ?? null,
          pathStep: step >= 0 ? step : null,
          dimmed: focus !== null && !focus.has(node.id),
          active: node.id === selectedNode,
        },
      };
    });
  }, [nodes, edges, positions, seed, selection, sourceRanks, pathNodes]);

  const flowEdges = useMemo<FlowEdge[]>(() => {
    const selectedNode = selection?.kind === "node" ? selection.id : null;
    const selectedEdge = selection?.kind === "edge" ? selection.id : null;
    // Label every edge of the selected node only while that stays readable.
    const labelTouching = selectedNode !== null && edges.filter((e) => e.source === selectedNode || e.target === selectedNode).length <= MAX_LABELS;
    return edges.map((edge) => {
      const touches = selectedNode !== null && (edge.source === selectedNode || edge.target === selectedNode);
      const onPath = pathEdges.has(edge.id);
      const citation = CITATION_RELS.has(edge.rel);
      const emphasized = touches || onPath || edge.id === selectedEdge || edge.id === hoverEdge;
      const dimmed = (selectedNode !== null || selectedEdge !== null) && !emphasized;
      const other = kinds.get(edge.target) === "paper" ? kinds.get(edge.source) : kinds.get(edge.target);
      const color = onPath || emphasized ? ACCENT : citation ? LINE : KIND_COLOR[other ?? "paper"];
      return {
        id: edge.id,
        source: edge.source,
        target: edge.target,
        type: "floating",
        selectable: false,
        focusable: false,
        zIndex: emphasized ? 1 : 0,
        markerEnd: { type: MarkerType.ArrowClosed, color, width: 16, height: 16 },
        style: {
          stroke: color,
          strokeWidth: onPath ? 3 : emphasized ? 2 : 1.2,
          strokeDasharray: citation || onPath ? undefined : "4 4",
          opacity: dimmed ? 0.12 : !citation && !emphasized ? 0.55 : 0.85,
        },
        data: {
          label: relPhrase(edge.rel),
          showLabel: onPath || edge.id === selectedEdge || edge.id === hoverEdge || (touches && labelTouching),
          onPath,
          dimmed,
          citation,
        },
      };
    });
  }, [edges, selection, pathEdges, hoverEdge, kinds]);

  // Refit only on a new exploration, reset, or back; expansion keeps the viewport still.
  useEffect(() => {
    const frame = requestAnimationFrame(() => fitView({ padding: 0.15, duration: 0, maxZoom: 1.2 }));
    return () => cancelAnimationFrame(frame);
  }, [fitKey, fitView]);

  return (
    <ReactFlow
      nodes={flowNodes}
      edges={flowEdges}
      nodeTypes={nodeTypes}
      edgeTypes={edgeTypes}
      onNodeClick={(_, node) => onSelect({ kind: "node", id: node.id })}
      onEdgeClick={(_, edge) => onSelect({ kind: "edge", id: edge.id })}
      onEdgeMouseEnter={(_, edge) => setHoverEdge(edge.id)}
      onEdgeMouseLeave={() => setHoverEdge(null)}
      onPaneClick={() => onSelect(null)}
      nodesDraggable={false}
      nodesConnectable={false}
      nodesFocusable={false}
      edgesFocusable={false}
      edgesReconnectable={false}
      elementsSelectable={false}
      deleteKeyCode={null}
      selectionKeyCode={null}
      multiSelectionKeyCode={null}
      minZoom={0.1}
      maxZoom={2}
      fitView
      fitViewOptions={{ padding: 0.15, maxZoom: 1.2 }}
      proOptions={{ hideAttribution: false }}
      colorMode="dark"
      style={{ background: "var(--color-page)" }}
      aria-label="Knowledge graph canvas"
    >
      <Background variant={BackgroundVariant.Dots} gap={24} size={1} color="#232b3f" />
      <Controls showInteractive={false} position="bottom-left" aria-label="Zoom and fit controls" />
      {desktop && (
        <MiniMap
          pannable
          zoomable
          position="bottom-right"
          ariaLabel="Graph overview"
          bgColor="#0e1220"
          maskColor="rgba(16,18,16,0.7)"
          nodeColor={(n) => ((n as FlowNode).data.isSeed ? ACCENT : KIND_COLOR[(n as FlowNode).data.node.kind])}
          nodeStrokeWidth={0}
        />
      )}
      <Panel position="top-left" className="!m-2 rounded-md border border-line bg-page/85 px-2 py-1 font-mono text-[11px] text-muted">
        {nodes.length} nodes · {edges.length} edges
      </Panel>
    </ReactFlow>
  );
}
