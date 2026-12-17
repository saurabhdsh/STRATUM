import { useMemo } from "react";
import { ReactFlow, Background, Controls, MiniMap, type Edge, type Node } from "@xyflow/react";
import "@xyflow/react/dist/style.css";

const ORDER = ["Customer", "BusinessUnit", "BusinessFunction", "CustomerExecutive", "StrategicPriority", "BusinessTrigger", "BusinessProblem", "Opportunity",
  "CrmOpportunity", "ExistingEngagement", "Capability", "ServicePractice", "Competitor", "Evidence"];
const COLORS: Record<string, string> = { Customer: "#111827", BusinessUnit: "#1f4fd1", StrategicPriority: "#13795b", BusinessProblem: "#a15c07",
  Opportunity: "#6d3fc0", Capability: "#0f766e", ServicePractice: "#5b6474", CrmOpportunity: "#13795b", BusinessTrigger: "#b42318" };

/** Layered layout: one column per ontology class, following the canonical semantic chain left to right. */
export function GraphView({ data, onSelect, height = 560 }: { data: { nodes: any[]; edges: any[] }; onSelect?: (n: any) => void; height?: number }) {
  const { nodes, edges } = useMemo(() => {
    const cols = new Map<string, number>();
    const byClass: Record<string, any[]> = {};
    data.nodes.forEach((n) => (byClass[n.class] ??= []).push(n));
    const classes = Object.keys(byClass).sort((a, b) => (ORDER.indexOf(a) + 99 * +(ORDER.indexOf(a) < 0)) - (ORDER.indexOf(b) + 99 * +(ORDER.indexOf(b) < 0)));
    classes.forEach((c, i) => cols.set(c, i));
    const nodes: Node[] = data.nodes.map((n) => {
      const i = byClass[n.class].indexOf(n);
      return { id: n.id, position: { x: (cols.get(n.class) ?? 0) * 230, y: i * 64 }, data: { label: `${n.label}` , raw: n },
        style: { fontSize: 11, width: 200, borderColor: COLORS[n.class] ?? "#9ca3af", borderWidth: 1.5, borderStyle: n.classification === "ai_inferred" ? "dashed" : "solid" } };
    });
    const edges: Edge[] = data.edges.map((e) => ({ id: e.id, source: e.source, target: e.target, label: e.type, labelStyle: { fontSize: 9 },
      style: { strokeDasharray: e.classification === "ai_inferred" ? "4 3" : undefined } }));
    return { nodes, edges };
  }, [data]);
  return (
    <div style={{ height }} className="rounded-md border border-line" aria-label="Knowledge graph. Use the node list for keyboard access.">
      <ReactFlow nodes={nodes} edges={edges} fitView minZoom={0.1} onNodeClick={(_, n) => onSelect?.((n.data as any).raw)} proOptions={{ hideAttribution: true }}>
        <Background /><Controls /><MiniMap pannable zoomable />
      </ReactFlow>
    </div>
  );
}
