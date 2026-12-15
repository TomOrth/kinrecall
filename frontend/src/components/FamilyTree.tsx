import type { Person } from "../api";
import {
  ROUTE_SHORT_LABELS,
  type TreeLayout,
  type TreeNode,
} from "../workbench";

const WIDTH = 1000;
const NODE_WIDTH = 210;
const NODE_HEIGHT = 92;
const ROW_HEIGHT = 176;
const MARGIN = 12;

function nodeOrigin(node: TreeNode) {
  const centred = node.slot * WIDTH - NODE_WIDTH / 2;
  return {
    x: Math.min(Math.max(centred, MARGIN), WIDTH - NODE_WIDTH - MARGIN),
    y: node.generation * ROW_HEIGHT + MARGIN,
  };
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
  const height = layout.generations * ROW_HEIGHT + MARGIN;
  const byId = new Map(layout.nodes.map((node) => [node.person.personId, node]));

  return (
    <div className="tree-scroll">
      <svg
        className="tree"
          viewBox={`0 0 ${WIDTH} ${height}`}
          role="group"
          aria-label="Family roster"
          data-testid="family-tree"
        >
        {layout.edges.map((edge) => {
          const parent = byId.get(edge.parentId);
          const child = byId.get(edge.childId);
          if (parent === undefined || child === undefined) return null;
          const from = nodeOrigin(parent);
          const to = nodeOrigin(child);
          const startX = from.x + NODE_WIDTH / 2;
          const startY = from.y + NODE_HEIGHT;
          const endX = to.x + NODE_WIDTH / 2;
          const endY = to.y;
          const middle = (startY + endY) / 2;
          return (
            <path
              key={`${edge.parentId}-${edge.childId}`}
              className="tree-edge"
              d={`M ${startX} ${startY} V ${middle} H ${endX} V ${endY}`}
            />
          );
        })}
        {layout.nodes.map((node) => {
          const { x, y } = nodeOrigin(node);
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
              <text className="tree-node__name" x={x + 16} y={y + 32}>
                {node.person.displayName}
              </text>
              <text className="tree-node__meta" x={x + 16} y={y + 54}>
                {nodeLabel(node)}
              </text>
              <text className="tree-node__id" x={x + 16} y={y + 74}>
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
