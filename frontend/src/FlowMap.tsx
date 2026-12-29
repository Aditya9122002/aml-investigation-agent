import { useEffect, useRef, useState } from "react";
import { type Evidence, money } from "./api";

type Transfer = { from_account: string; to_account: string; amount_usd: number };
type Props = { evidence: Record<string, Evidence>; account: string; selected: string | null };
type Line = { id: string; total: number; marked: boolean };

const MAX_ROWS = 7;
const THICKEST = 110; // pixels, for all the money on the larger side
const pair = (t: Transfer) => `${t.from_account}>${t.to_account}`;

/** The lines on the map that belong to the evidence the reader selected. */
function markedPairs({ evidence, account, selected }: Props) {
  const item = selected ? evidence[selected] : undefined;
  if (!item) return new Set<string>();
  if (Array.isArray(item.data.counterparties)) {
    const others = (item.data.counterparties as { account_id: string }[]).map((c) => c.account_id);
    return new Set(others.flatMap((other) => [`${other}>${account}`, `${account}>${other}`]));
  }
  const ids = item.kind === "transaction" ? [selected!] : ((item.data.transactions as string[]) ?? []);
  return new Set(
    ids.filter((id) => evidence[id]).map((id) => pair(evidence[id].data as unknown as Transfer)),
  );
}

/** Draws the transfers the agent looked at: a ring when money came back, two sides otherwise. */
export function FlowMap({ evidence, account, selected }: Props) {
  const totals = new Map<string, number>();
  for (const item of Object.values(evidence)) {
    if (item.kind !== "transaction") continue;
    const t = item.data as unknown as Transfer;
    if (t.from_account === t.to_account) continue; // a payment to itself has no line to draw
    totals.set(pair(t), (totals.get(pair(t)) ?? 0) + t.amount_usd);
  }
  if (!totals.size) return null;
  const marked = markedPairs({ evidence, account, selected });
  const cycle = Object.values(evidence).find(
    (item) => item.kind === "graph" && item.data.question === "cycle" && item.data.found,
  );
  const loop = (cycle?.data.path as string[] | undefined) ?? [];
  return loop.length > 2 ? (
    <Ring totals={totals} loop={loop} marked={marked} />
  ) : (
    <TwoSides totals={totals} account={account} marked={marked} />
  );
}

function side(totals: Map<string, number>, account: string, way: "in" | "out", marked: Set<string>) {
  const lines: Line[] = [...totals.entries()]
    .map(([key, total]) => ({ key, ends: key.split(">"), total }))
    .filter(({ ends }) => ends[way === "in" ? 1 : 0] === account)
    .map(({ key, ends, total }) => ({ id: ends[way === "in" ? 0 : 1], total, marked: marked.has(key) }))
    .sort((a, b) => b.total - a.total);
  const sum = lines.reduce((total, line) => total + line.total, 0);
  if (lines.length <= MAX_ROWS) return { lines, sum };
  const rest = lines.slice(MAX_ROWS - 1);
  const more = {
    id: `${rest.length} more accounts`,
    total: rest.reduce((total, line) => total + line.total, 0),
    marked: rest.some((line) => line.marked),
  };
  return { lines: [...lines.slice(0, MAX_ROWS - 1), more], sum };
}

function TwoSides({ totals, account, marked }: { totals: Map<string, number>; account: string; marked: Set<string> }) {
  const box = useRef<HTMLElement>(null);
  const [width, setWidth] = useState(520);
  useEffect(() => {
    const watch = new ResizeObserver(([entry]) => setWidth(Math.max(280, entry.contentRect.width)));
    watch.observe(box.current!);
    return () => watch.disconnect();
  }, []);

  const [paidIn, paidOut] = [side(totals, account, "in", marked), side(totals, account, "out", marked)];
  const drawn = [...totals.keys()].filter((key) => key.split(">").includes(account)).length;
  // One scale for both sides, so a thicker right side really means more money left than came in.
  const scale = THICKEST / Math.max(paidIn.sum, paidOut.sum);
  const thickness = (line: Line) => Math.max(1.5, line.total * scale);
  const rowHeight = (line: Line) => Math.max(41, thickness(line) + 16);
  const tall = (lines: Line[]) => lines.reduce((total, line) => total + rowHeight(line), 0);
  const height = Math.max(tall(paidIn.lines), tall(paidOut.lines), 130);
  // The account sits in the middle, or at the edge when money moved only one way.
  const x = !paidOut.lines.length ? width - 5 : !paidIn.lines.length ? 5 : width / 2;
  const middle = { x, y: height / 2 };
  const barHeight = Math.max(paidIn.sum, paidOut.sum) * scale + 10;
  const label = 118;

  function ribbons(lines: Line[], sum: number, way: "in" | "out") {
    let offset = middle.y - (sum * scale) / 2;
    let row = (height - tall(lines)) / 2;
    return lines.map((line) => {
      const thick = thickness(line);
      const near = offset + thick / 2;
      offset += thick;
      const far = row + rowHeight(line) / 2;
      row += rowHeight(line);
      const [x1, y1, x2, y2] =
        way === "in" ? [label, far, middle.x - 5, near] : [middle.x + 5, near, width - label, far];
      const [bend, half] = [(x1 + x2) / 2, thick / 2];
      const path =
        `M${x1} ${y1 - half}C${bend} ${y1 - half} ${bend} ${y2 - half} ${x2} ${y2 - half}` +
        `V${y2 + half}C${bend} ${y2 + half} ${bend} ${y1 + half} ${x1} ${y1 + half}Z`;
      const textX = way === "in" ? 0 : width;
      return (
        <g key={line.id} className={line.marked ? "ribbon marked" : "ribbon"}>
          <title>
            {way === "in" ? `${line.id} paid in ${money(line.total)}` : `${line.id} was paid ${money(line.total)}`}
          </title>
          <path className="marker" d={path} />
          <path className="money" d={path} />
          <text x={textX} y={far - 3} textAnchor={way === "in" ? "start" : "end"}>
            {line.id}
          </text>
          <text className="amount" x={textX} y={far + 13} textAnchor={way === "in" ? "start" : "end"}>
            {money(line.total)}
          </text>
        </g>
      );
    });
  }

  return (
    <figure className="flow" ref={box}>
      <div className="flow-heads">
        <span>
          Paid in <b>{paidIn.lines.length ? money(paidIn.sum) : "none seen"}</b>
        </span>
        <span>
          Paid out <b>{paidOut.lines.length ? money(paidOut.sum) : "none seen"}</b>
        </span>
      </div>
      <svg width={width} height={height} role="img" aria-label={`Money paid into and out of ${account}`}>
        {ribbons(paidIn.lines, paidIn.sum, "in")}
        {ribbons(paidOut.lines, paidOut.sum, "out")}
        <rect className="subject" x={middle.x - 5} y={middle.y - barHeight / 2} width="10" height={barHeight} rx="2" />
      </svg>
      <figcaption>
        The solid bar is {account}. Thicker lines are larger amounts. Only transfers the agent looked at
        are drawn
        {totals.size > drawn &&
          `, and ${totals.size - drawn} between other accounts ${totals.size - drawn === 1 ? "is" : "are"} left out`}
        .
      </figcaption>
    </figure>
  );
}

const SIZE = { width: 520, height: 330 };

function Ring({ totals, loop, marked }: { totals: Map<string, number>; loop: string[]; marked: Set<string> }) {
  const stops = [...new Set(loop)];
  const steps = loop.slice(1).map((to, i) => ({ from: loop[i], to }));
  const place = new Map(
    stops.map((id, i) => {
      const angle = (i / stops.length) * 2 * Math.PI - Math.PI / 2;
      return [id, { x: SIZE.width / 2 + Math.cos(angle) * 165, y: SIZE.height / 2 + Math.sin(angle) * 112 }];
    }),
  );
  return (
    <figure className="flow">
      <svg className="ring" viewBox={`0 0 ${SIZE.width} ${SIZE.height}`} role="img" aria-label="Money that came back to where it started">
        <defs>
          <marker id="tip" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="11" markerHeight="11" markerUnits="userSpaceOnUse" orient="auto">
            <path className="tip" d="M0 0 8 4 0 8z" />
          </marker>
        </defs>
        {steps.map(({ from, to }, i) => {
          const [a, b] = [place.get(from)!, place.get(to)!];
          const length = Math.hypot(b.x - a.x, b.y - a.y);
          const [ux, uy] = [(b.x - a.x) / length, (b.y - a.y) / length];
          // With only two accounts, the way there and the way back would cover each other.
          const shift = stops.length === 2 ? 12 : 0;
          const ends = {
            x1: a.x + ux * 18 - uy * shift,
            y1: a.y + uy * 18 + ux * shift,
            x2: b.x - ux * 20 - uy * shift,
            y2: b.y - uy * 20 + ux * shift,
          };
          const total = totals.get(`${from}>${to}`);
          const away = 14 + 20 * Math.abs(uy); // a label beside an upright line needs more room
          return (
            <g key={i} className={marked.has(`${from}>${to}`) ? "ribbon marked" : "ribbon"}>
              <title>{`${from} paid ${to}${total ? ` ${money(total)}` : ""}`}</title>
              <line className="marker" {...ends} />
              <line className="money" {...ends} markerEnd="url(#tip)" />
              {total !== undefined && (
                <text className="amount" x={(ends.x1 + ends.x2) / 2 - uy * away} y={(ends.y1 + ends.y2) / 2 + ux * away + 4} textAnchor="middle">
                  {money(total)}
                </text>
              )}
            </g>
          );
        })}
        {stops.map((id, i) => {
          const p = place.get(id)!;
          return (
            <g key={id}>
              <circle className={i === 0 ? "subject" : "stop"} cx={p.x} cy={p.y} r={i === 0 ? 11 : 8} />
              <text x={p.x} y={p.y + (p.y > SIZE.height / 2 + 1 ? 30 : -20)} textAnchor="middle">
                {id}
              </text>
            </g>
          );
        })}
      </svg>
      <figcaption>
        The money left {loop[0]} and came back. This drawing has only the loop, not the other transfers
        the agent looked at.
      </figcaption>
    </figure>
  );
}
