import type { Person } from "../api";
import {
  ROUTE_SHORT_LABELS,
  type TreeLayout,
  type TreeNode,
} from "../workbench";

const NODE_WIDTH = 280;
const NODE_HEIGHT = 104;
const ROW_HEIGHT = 182;
const COLUMN_GAP = 48;
const MIN_WIDTH = 1000;
const MARGIN = 12;

/** The drawing is as wide as its widest row needs, so a small family stays large. */
function treeWidth(layout: TreeLayout): number {
  const widest = layout.nodes.reduce((counts, node) => {
    counts.set(node.generation, (counts.get(node.generation) ?? 0) + 1);
    return counts;
  }, new Map<number, number>());
  const widestRow = Math.max(1, ...widest.values());
  return Math.max(MIN_WIDTH, widestRow * (NODE_WIDTH + COLUMN_GAP));
}

function nodeOrigin(node: TreeNode, width: number) {
  const centred = node.slot * width - NODE_WIDTH / 2;
  return {
    x: Math.min(Math.max(centred, MARGIN), width - NODE_WIDTH - MARGIN),
    y: node.generation * ROW_HEIGHT + MARGIN,
  };
}

/** The edges that carry the selected relative's claim back to the source case. */
function activeEdges(layout: TreeLayout, selectedPersonId: string | null): Set<string> {
  const active = new Set<string>();
  if (selectedPersonId === null) return active;
  const parents = new Map<string, string[]>();
  for (const edge of layout.edges) {
    parents.set(edge.childId, [...(parents.get(edge.childId) ?? []), edge.parentId]);
  }
  const queue = [selectedPersonId];
  const seen = new Set<string>();
  while (queue.length > 0) {
    const child = queue.pop() as string;
    if (seen.has(child)) continue;
    seen.add(child);
    for (const parentId of parents.get(child) ?? []) {
      active.add(`${parentId}-${child}`);
      queue.push(parentId);
    }
  }
  return active;
}

function nodeLabel(node: TreeNode): string {
  if (node.isSource) return "Source case";
  if (node.route !== null) return ROUTE_SHORT_LABELS[node.route];
  return "No claim in record";
}

type Props = {
  layout: TreeLayout;
  selectedPersonId: string | null;
  onSelect: (person: Person) => void;
};

/**
 * The family, drawn from the roster's own edges.
 *
 * A node is a button: it selects the relative whose record the worklist and
 * timeline then describe. The source case is marked here because it holds the
 * report the amendment revises, and it is never a relative on the worklist.
 */
export function FamilyTree({ layout, selectedPersonId, onSelect }: Props) {
  const width = treeWidth(layout);
  const height = layout.generations * ROW_HEIGHT + MARGIN;
  const byId = new Map(layout.nodes.map((node) => [node.person.personId, node]));
  // Only a relative the preview routes carries a claim back to the source.
  // A missing node must read as no route, not as one.
  const selectedNode = layout.nodes.find(
    (node) => node.person.personId === selectedPersonId,
  );
  const selectedHasRoute =
    selectedNode !== undefined && selectedNode.route !== null;
  const carrying = selectedHasRoute
    ? activeEdges(layout, selectedPersonId)
    : new Set<string>();

  return (
    <div className="tree-scroll">
      <svg
        className="tree"
        viewBox={`0 0 ${width} ${height}`}
        role="group"
        aria-label="Family roster"
        data-testid="family-tree"
      >
        {layout.edges.map((edge) => {
          const parent = byId.get(edge.parentId);
          const child = byId.get(edge.childId);
          if (parent === undefined || child === undefined) return null;
          const from = nodeOrigin(parent, width);
          const to = nodeOrigin(child, width);
          const startX = from.x + NODE_WIDTH / 2;
          const startY = from.y + NODE_HEIGHT;
          const endX = to.x + NODE_WIDTH / 2;
          const endY = to.y;
          const middle = (startY + endY) / 2;
          const key = `${edge.parentId}-${edge.childId}`;
          return (
            <path
              key={key}
              className="tree-edge"
              data-active={carrying.has(key) ? "true" : "false"}
              d={`M ${startX} ${startY} V ${middle} H ${endX} V ${endY}`}
            />
          );
        })}
        {layout.nodes.map((node) => {
          const { x, y } = nodeOrigin(node, width);
          const selected = node.person.personId === selectedPersonId;
          return (
            <g
              key={node.person.personId}
              className="tree-node"
              data-route={node.route ?? "none"}
              data-source={node.isSource ? "true" : "false"}
              data-selected={selected ? "true" : "false"}
              role="button"
              tabIndex={0}
              aria-pressed={selected}
              aria-label={`${node.person.displayName}, ${nodeLabel(node)}`}
              onClick={() => onSelect(node.person)}
              onKeyDown={(event) => {
                if (event.key === "Enter" || event.key === " ") {
                  event.preventDefault();
                  onSelect(node.person);
                }
              }}
            >
              <rect
                className="tree-node__body"
                x={x}
                y={y}
                width={NODE_WIDTH}
                height={NODE_HEIGHT}
                rx={10}
              />
              <text className="tree-node__name" x={x + 20} y={y + 38}>
                {node.person.displayName}
              </text>
              <text className="tree-node__meta" x={x + 20} y={y + 64}>
                {nodeLabel(node)}
              </text>
              <text className="tree-node__id" x={x + 20} y={y + 86}>
                {node.person.personId}
              </text>
              {node.isSource && (
                <circle className="tree-node__source" cx={x + NODE_WIDTH - 18} cy={y + 20} r={6} />
              )}
            </g>
          );
          })}
      </svg>
    </div>
  );
}
