import { BaseEdge, EdgeLabelRenderer, getSmoothStepPath, type EdgeProps } from "@xyflow/react";
import { edgeSymbol, type EdgeSymbol, type RelationFlowEdge } from "./er-layout";
import type { ReactNode } from "react";
import styles from "./relation-edge.module.css";

const TONES = {
  normal: { suffix: "", color: "var(--muted)", width: 1.5 },
  highlighted: { suffix: "-active", color: "var(--accent)", width: 2.5 }
};

const MARKERS: Record<EdgeSymbol, { width: number; refX: number; draw: (color: string) => ReactNode }> = {
  one: { width: 16, refX: 14, draw: (color) => <path d="M9 2V14M13 2V14" stroke={color} fill="none" /> },
  "zero-or-one": {
    width: 20,
    refX: 18,
    draw: (color) => (
      <>
        <circle cx="5" cy="8" r="3.5" fill="var(--surface)" stroke={color} />
        <path d="M14 2V14" stroke={color} fill="none" />
      </>
    )
  },
  many: { width: 16, refX: 15, draw: (color) => <path d="M15 8L2 2M15 8L2 14M15 8H2" stroke={color} fill="none" /> }
};

export function RelationEdge({
  id,
  sourceX,
  sourceY,
  targetX,
  targetY,
  sourcePosition,
  targetPosition,
  data
}: EdgeProps<RelationFlowEdge>) {
  const [path, labelX, labelY] = getSmoothStepPath({
    sourceX,
    sourceY,
    targetX,
    targetY,
    sourcePosition,
    targetPosition
  });
  if (!data) return null;
  const { relation, emphasis } = data;
  const tone = emphasis === "highlighted" ? TONES.highlighted : TONES.normal;
  const marker = (cardinality: string) => `url(#er-${edgeSymbol(cardinality)}${tone.suffix})`;
  const dimmedClass = emphasis === "dimmed" ? styles.dimmed : "";

  return (
    <>
      <BaseEdge
        id={id}
        path={path}
        className={dimmedClass}
        markerStart={marker(relation.source_cardinality)}
        markerEnd={marker(relation.target_cardinality)}
        style={{ stroke: tone.color, strokeWidth: tone.width }}
      />
      <EdgeLabelRenderer>
        <div
          className={`${styles.label} ${dimmedClass}`}
          style={{ transform: `translate(-50%, -50%) translate(${labelX}px, ${labelY}px)` }}
        >
          {relation.label}
        </div>
      </EdgeLabelRenderer>
    </>
  );
}

export function EdgeMarkers() {
  return (
    <svg width="0" height="0" aria-hidden="true">
      <defs>
        {Object.values(TONES).flatMap((tone) =>
          Object.entries(MARKERS).map(([symbol, { width, refX, draw }]) => (
            <marker
              key={`${symbol}${tone.suffix}`}
              id={`er-${symbol}${tone.suffix}`}
              markerUnits="userSpaceOnUse"
              markerWidth={width}
              markerHeight="16"
              refX={refX}
              refY="8"
              orient="auto-start-reverse"
            >
              {draw(tone.color)}
            </marker>
          ))
        )}
      </defs>
    </svg>
  );
}
