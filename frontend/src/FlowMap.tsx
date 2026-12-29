import { type Evidence, money } from "./api";

type Transfer = { from_account: string; to_account: string; amount_usd: number };
const SIZE = { width: 640, height: 380 };
const MAX_ACCOUNTS = 12;

/** Draws the transfers the agent looked at. The account under investigation is in the middle. */
export function FlowMap({ evidence, account }: { evidence: Record<string, Evidence>; account: string }) {
  const transfers = Object.values(evidence)
    .filter((item) => item.kind === "transaction")
    .map((item) => item.data as unknown as Transfer);
  const cycle = Object.values(evidence).find(
    (item) => item.kind === "graph" && item.data.question === "cycle" && item.data.found,
  );
  const loop = (cycle?.data.path as string[] | undefined) ?? [];
  const loopSteps = new Set(loop.slice(1).map((to, i) => `${loop[i]}>${to}`));

  const totals = new Map<string, number>();
  for (const t of transfers) {
    if (t.from_account === t.to_account) continue; // a payment to itself has no line to draw
    const key = `${t.from_account}>${t.to_account}`;
    totals.set(key, (totals.get(key) ?? 0) + t.amount_usd);
  }
  const ranked = [...totals.entries()].sort(
    (a, b) => Number(loopSteps.has(b[0])) - Number(loopSteps.has(a[0])) || b[1] - a[1],
  );
  const others: string[] = [];
  for (const [key] of ranked) {
    for (const id of key.split(">")) {
      if (id !== account && !others.includes(id) && others.length < MAX_ACCOUNTS) others.push(id);
    }
  }
  if (!others.length) return null;

  const place = new Map<string, { x: number; y: number }>([
    [account, { x: SIZE.width / 2, y: SIZE.height / 2 }],
  ]);
  others.forEach((id, i) => {
    const angle = (i / others.length) * 2 * Math.PI - Math.PI / 2;
    place.set(id, {
      x: SIZE.width / 2 + Math.cos(angle) * 230,
      y: SIZE.height / 2 + Math.sin(angle) * 145,
    });
  });
  const visible = ranked.filter(([key]) => key.split(">").every((id) => place.has(id)));

  return (
    <figure className="flow">
      <svg viewBox={`0 0 ${SIZE.width} ${SIZE.height}`} role="img" aria-label="Map of transfers between accounts">
        <defs>
          {["line", "loop"].map((kind) => (
            <marker key={kind} id={`tip-${kind}`} viewBox="0 0 8 8" refX="7" refY="4" markerWidth="11" markerHeight="11" markerUnits="userSpaceOnUse" orient="auto-start-reverse">
              <path d="M0 0 8 4 0 8z" className={`tip-${kind}`} />
            </marker>
          ))}
        </defs>
        {visible.map(([key, total]) => {
          const [from, to] = key.split(">");
          const a = place.get(from)!;
          const b = place.get(to)!;
          const length = Math.hypot(b.x - a.x, b.y - a.y);
          const [ux, uy] = [(b.x - a.x) / length, (b.y - a.y) / length];
          const start = from === account ? 26 : 12;
          const end = to === account ? 30 : 16;
          // Two-way traffic is drawn as two lines side by side.
          const shift = totals.has(`${to}>${from}`) ? 5 : 0;
          const kind = loopSteps.has(key) ? "loop" : "line";
          return (
            <line
              key={key}
              className={kind}
              x1={a.x + ux * start - uy * shift}
              y1={a.y + uy * start + ux * shift}
              x2={b.x - ux * end - uy * shift}
              y2={b.y - uy * end + ux * shift}
              markerEnd={`url(#tip-${kind})`}
            >
              <title>{`${from} sent ${money(total)} to ${to}`}</title>
            </line>
          );
        })}
        {others.map((id) => {
          const p = place.get(id)!;
          const below = p.y >= SIZE.height / 2;
          return (
            <g key={id} className={loop.includes(id) ? "node in-loop" : "node"}>
              <circle cx={p.x} cy={p.y} r="8" />
              <text x={p.x} y={p.y + (below ? 24 : -15)}>{id}</text>
            </g>
          );
        })}
        <g className="node subject">
          <circle cx={SIZE.width / 2} cy={SIZE.height / 2} r="22" />
        </g>
      </svg>
      <figcaption>
        The large circle is {account}. Arrows show which way the money moved. This map has only the
        transfers the agent collected as evidence, so the account may have made more.
        {loop.length > 0 && " The orange lines form a loop back to the start."}
      </figcaption>
    </figure>
  );
}
