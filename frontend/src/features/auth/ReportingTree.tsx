/**
 * Login-panel illustration: a reporting tree drawn as a precise line diagram.
 * The highlighted path is the reporting line that scopes what a person may see
 * (self → manager → department head), which is how PeopleOS authorizes access.
 * Lines draw in once on load; disabled under prefers-reduced-motion.
 */
const W = 360;
const H = 300;
type Node = { id: string; x: number; y: number; on?: boolean };
const nodes: Node[] = [
  { id: "ceo", x: 180, y: 28, on: true },
  { id: "h1", x: 70, y: 112 },
  { id: "h2", x: 180, y: 112, on: true },
  { id: "h3", x: 290, y: 112 },
  { id: "m1", x: 140, y: 196, on: true },
  { id: "m2", x: 220, y: 196 },
  { id: "a1", x: 34, y: 196 },
  { id: "a2", x: 106, y: 196 },
  { id: "b1", x: 262, y: 196 },
  { id: "b2", x: 318, y: 196 },
  { id: "e1", x: 104, y: 272, on: true },
  { id: "e2", x: 140, y: 272 },
  { id: "e3", x: 176, y: 272 },
  { id: "f1", x: 220, y: 272 },
  { id: "f2", x: 256, y: 272 },
];
const edges: [string, string, boolean?][] = [
  ["ceo", "h1"], ["ceo", "h2", true], ["ceo", "h3"],
  ["h1", "a1"], ["h1", "a2"], ["h2", "m1", true], ["h2", "m2"], ["h3", "b1"], ["h3", "b2"],
  ["m1", "e1", true], ["m1", "e2"], ["m1", "e3"], ["m2", "f1"], ["m2", "f2"],
];
const byId = Object.fromEntries(nodes.map((n) => [n.id, n]));

function elbow(a: Node, b: Node) {
  const midY = (a.y + b.y) / 2;
  return `M${a.x} ${a.y + 7} V${midY} H${b.x} V${b.y - 7}`;
}

export function ReportingTree() {
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="w-full max-w-[380px]" role="img" aria-label="Diagram of a reporting tree with one reporting line highlighted">
      {edges.map(([from, to, on], i) => {
        const d = elbow(byId[from]!, byId[to]!);
        return (
          <path
            key={`${from}-${to}`}
            d={d}
            fill="none"
            stroke={on ? "var(--color-accent-on-rail)" : "var(--color-rail-line)"}
            strokeWidth={on ? 2 : 1.25}
            strokeDasharray={400}
            strokeDashoffset={400}
            style={{ animation: `draw 900ms var(--ease-out) ${on ? 500 + i * 60 : i * 40}ms forwards` }}
          />
        );
      })}
      {nodes.map((n) => (
        <circle
          key={n.id}
          cx={n.x}
          cy={n.y}
          r={n.on ? 7 : 5.5}
          fill={n.on ? "var(--color-accent-on-rail)" : "var(--color-rail)"}
          stroke={n.on ? "var(--color-rail)" : "var(--color-rail-ink)"}
          strokeOpacity={n.on ? 1 : 0.55}
          strokeWidth={n.on ? 3 : 1.25}
        />
      ))}
    </svg>
  );
}
