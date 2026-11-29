"use client";
// Custom React Flow node and edge renderers for the read-only knowledge-graph explorer.
import { BaseEdge, EdgeLabelRenderer, Handle, Position, useInternalNode, type Edge, type EdgeProps, type InternalNode, type Node, type NodeProps } from "@xyflow/react";

import { KIND_LABEL, NODE_SIZE, type GNode, type NodeKind } from "@/lib/graph/model";

export type NodeData = {
  node: GNode;
  degree: number;
  tier: 0 | 1 | 2;
  isSeed: boolean;
  sourceRank: number | null; // rank in the Search results this view came from
  pathStep: number | null;
  dimmed: boolean;
  active: boolean;
};
export type FlowNode = Node<NodeData, NodeKind>;
export type EdgeData = { label: string; showLabel: boolean; onPath: boolean; dimmed: boolean; citation: boolean };
export type FlowEdge = Edge<EdgeData, "floating">;

// Edges attach to the card border, so handles are only anchors React Flow requires.
const hiddenHandle = { opacity: 0, width: 1, height: 1, minWidth: 0, minHeight: 0, border: 0, top: "50%", left: "50%", pointerEvents: "none" as const };

function Handles() {
  return (
    <>
      <Handle type="target" position={Position.Top} isConnectable={false} style={hiddenHandle} />
      <Handle type="source" position={Position.Bottom} isConnectable={false} style={hiddenHandle} />
    </>
  );
}

const TIER_BORDER = ["border", "border-2", "border-[3px]"] as const;

export const KIND_STYLE: Record<Exclude<NodeKind, "paper">, { icon: string; text: string; bg: string; border: string; ring: string }> = {
  author: { icon: "●", text: "text-author", bg: "bg-author-tint", border: "border-author/60", ring: "shadow-[0_0_0_4px_rgba(143,211,255,0.25)]" },
  concept: { icon: "◆", text: "text-amber", bg: "bg-amber-tint", border: "border-amber/60", ring: "shadow-[0_0_0_4px_rgba(233,199,128,0.25)]" },
  venue: { icon: "▲", text: "text-venue", bg: "bg-venue-tint", border: "border-venue/60", ring: "shadow-[0_0_0_4px_rgba(242,167,207,0.25)]" },
};

export function PaperNodeView({ data }: NodeProps<FlowNode>) {
  const node = data.node;
  const ring = data.active
    ? "border-accent shadow-[0_0_0_4px_rgba(198,242,123,0.25)]"
    : data.pathStep !== null
      ? "border-accent"
      : data.isSeed
        ? "border-accent/80"
        : data.sourceRank !== null
          ? "border-source"
          : "border-line-strong";
  return (
    <div
      className={`relative flex h-full w-full cursor-pointer flex-col justify-center gap-0.5 rounded-xl bg-card px-3 py-1.5 transition-opacity ${TIER_BORDER[data.tier]} ${ring} ${data.dimmed ? "opacity-25" : ""}`}
      style={{ width: NODE_SIZE.paper.width, height: NODE_SIZE.paper.height }}
      title={`${node.label} · ${data.degree} connections in this view`}
    >
      <Handles />
      <div className="absolute -top-2.5 left-2 flex gap-1">
        {data.isSeed && <Badge tone="accent">Seed</Badge>}
        {data.sourceRank !== null && <Badge tone="source">Hit #{data.sourceRank}</Badge>}
        {data.pathStep !== null && <Badge tone="accent">Path {data.pathStep}</Badge>}
      </div>
      <p className="flex items-start gap-1.5 text-[12.5px] font-medium leading-tight text-ink">
        <span aria-hidden className="mt-px text-accent">▤</span>
        <span className="line-clamp-2 [overflow-wrap:anywhere]">{node.label}</span>
      </p>
      <p className="pl-[18px] font-mono text-[10px] text-muted">
        {node.detail ?? "no year"} · {node.weight ?? 0} cited · {data.degree} in view
      </p>
    </div>
  );
}

export function EntityNodeView({ data }: NodeProps<FlowNode>) {
  const node = data.node;
  if (node.kind === "paper") return null;
  const style = KIND_STYLE[node.kind];
  return (
    <div
      className={`relative flex h-full w-full cursor-pointer items-center gap-1.5 rounded-full px-3 transition-opacity ${style.bg} ${style.text} ${TIER_BORDER[data.tier]} ${
        data.active ? `${style.border.replace("/60", "")} ${style.ring}` : data.pathStep !== null || data.isSeed ? style.border.replace("/60", "") : style.border
      } ${data.dimmed ? "opacity-25" : ""}`}
      style={{ width: NODE_SIZE[node.kind].width, height: NODE_SIZE[node.kind].height }}
      title={`${KIND_LABEL[node.kind]}: ${node.label}${node.kind === "concept" && node.detail ? ` (${node.detail}, ${node.weight ?? 0} papers)` : ""} · ${data.degree} connections in this view`}
    >
      <Handles />
      {(data.isSeed || data.pathStep !== null) && (
        <div className="absolute -top-2.5 left-2 flex gap-1">
          {data.isSeed && <Badge tone="accent">Seed</Badge>}
          {data.pathStep !== null && <Badge tone="accent">Path {data.pathStep}</Badge>}
        </div>
      )}
      <span aria-hidden className="text-[11px]">{style.icon}</span>
      <span className="truncate text-[11.5px]">{node.label}</span>
    </div>
  );
}

function Badge({ tone, children }: { tone: "accent" | "source"; children: React.ReactNode }) {
  const tones = { accent: "bg-accent text-page", source: "bg-source text-page" };
  return <span className={`rounded px-1.5 py-px font-mono text-[9.5px] font-semibold uppercase tracking-wide ${tones[tone]}`}>{children}</span>;
}

export const nodeTypes = { paper: PaperNodeView, author: EntityNodeView, concept: EntityNodeView, venue: EntityNodeView };

// --- floating edge: straight line between card borders, arrow at the target ---------------

function borderPoint(from: InternalNode, to: InternalNode) {
  const w = (from.measured.width ?? 0) / 2;
  const h = (from.measured.height ?? 0) / 2;
  const cx = from.internals.positionAbsolute.x + w;
  const cy = from.internals.positionAbsolute.y + h;
  const tx = to.internals.positionAbsolute.x + (to.measured.width ?? 0) / 2;
  const ty = to.internals.positionAbsolute.y + (to.measured.height ?? 0) / 2;
  const dx = tx - cx;
  const dy = ty - cy;
  if (dx === 0 && dy === 0) return { x: cx, y: cy };
  const scale = 1 / Math.max(Math.abs(dx) / (w + 4), Math.abs(dy) / (h + 4));
  return { x: cx + dx * scale, y: cy + dy * scale };
}

export function FloatingEdge({ id, source, target, markerEnd, style, data }: EdgeProps<FlowEdge>) {
  const from = useInternalNode(source);
  const to = useInternalNode(target);
  if (!from || !to || !data) return null;
  const s = borderPoint(from, to);
  const t = borderPoint(to, from);
  const path = `M ${s.x},${s.y} L ${t.x},${t.y}`;
  const labelX = (s.x + t.x) / 2;
  const labelY = (s.y + t.y) / 2;
  // Keep the label upright; the arrow in it always points at the target.
  const angle = (Math.atan2(t.y - s.y, t.x - s.x) * 180) / Math.PI;
  const flipped = angle > 90 || angle < -90;
  const text = flipped ? `← ${data.label}` : `${data.label} →`;
  return (
    <>
      <BaseEdge id={id} path={path} markerEnd={markerEnd} style={style} className={data.onPath ? "citehop-path-edge" : undefined} />
      {data.showLabel && (
        <EdgeLabelRenderer>
          <div
            className={`nodrag nopan pointer-events-none absolute rounded border px-1.5 py-px font-mono text-[10px] ${
              data.citation ? "border-accent/40 bg-page text-accent-soft" : "border-amber/40 bg-page text-amber"
            }`}
            style={{ transform: `translate(-50%, -50%) translate(${labelX}px, ${labelY}px) rotate(${flipped ? angle + 180 : angle}deg)` }}
          >
            {text}
          </div>
        </EdgeLabelRenderer>
      )}
    </>
  );
}

export const edgeTypes = { floating: FloatingEdge };
