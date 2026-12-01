import { useMemo, useState } from 'react';
import type { LucideIcon } from 'lucide-react';
import {
  FileText, Layers, Table2, Hash, Quote, ShieldAlert, FolderGit2, GitCommitHorizontal, FileCode,
  MessageSquareWarning, Package, History, NotebookPen, Laptop, Circle, Target, Tag, MessageSquareQuote, Braces,
} from 'lucide-react';

export type SchemaLabel = { label: string; n: number; properties: string[] };
export type SchemaLink = { source: string; rel: string; target: string; n: number };

/* One look per label, from the evidence kinds used across the site. */
export const LABEL_LOOK: Record<string, { icon: LucideIcon; color: string }> = {
  Paper: { icon: FileText, color: 'k-paper' },
  Version: { icon: Layers, color: 'k-paper' },
  Table: { icon: Table2, color: 'k-paper' },
  Number: { icon: Hash, color: 'orange' },
  Claim: { icon: Quote, color: 'k-claim' },
  Check: { icon: ShieldAlert, color: 'k-why' },
  Repo: { icon: FolderGit2, color: 'k-code' },
  Commit: { icon: GitCommitHorizontal, color: 'k-code' },
  File: { icon: FileCode, color: 'k-code' },
  Issue: { icon: MessageSquareWarning, color: 'k-issue' },
  Checkpoint: { icon: Package, color: 'k-checkpoint' },
  Revision: { icon: History, color: 'k-checkpoint' },
  Note: { icon: NotebookPen, color: 'k-data' },
  Rebuild: { icon: Laptop, color: 'k-rebuild' },
  Result: { icon: Target, color: 'orange' },
  Report: { icon: Hash, color: 'k-data' },
  Name: { icon: Tag, color: 'k-claim' },
  Answer: { icon: MessageSquareQuote, color: 'k-claim' },
  Query: { icon: Braces, color: 'k-code' },
};
export const look = (label: string) => LABEL_LOOK[label] ?? { icon: Circle, color: 'faint' };

/* Fixed places: the paper's side across the top, the code's side along the bottom, reviewer material between. */
const PLACE: Record<string, [number, number]> = {
  Paper: [110, 100], Version: [390, 100], Claim: [670, 100], Check: [950, 100],
  Table: [390, 290], Number: [670, 290], Rebuild: [950, 290],
  Note: [575, 378],
  Repo: [110, 460], Issue: [390, 460], Commit: [670, 460], Checkpoint: [950, 460],
  File: [720, 548], Revision: [950, 548],
  // the library store
  Result: [550, 290], Report: [550, 100], Name: [950, 290],
  // the ledger store
  Answer: [110, 290], Query: [390, 290],
};
const SPARE: [number, number][] = [[110, 290], [110, 548], [390, 548]];
/* Edges that would cross a box if drawn straight bend around it. */
const BEND: Record<string, [number, number]> = {
  'Check>Version': [670, -40],
  'Commit>Repo': [390, 600],
  'Checkpoint>Repo': [480, 660],
};
const W = 1100, H = 600, BW = 168, BH = 56;

type Box = { x: number; y: number; w: number; h: number };
const overlaps = (a: Box, b: Box) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;

export function SchemaView({ labels, links, onPick }: {
  labels: SchemaLabel[]; links: SchemaLink[]; onPick: (cypher: string) => void;
}) {
  const [hover, setHover] = useState<string | null>(null);

  const layout = useMemo(() => {
    const pos: Record<string, [number, number]> = {};
    let spare = 0;
    for (const l of labels) pos[l.label] = PLACE[l.label] ?? SPARE[spare++ % SPARE.length];
    // Group relationships by direction between two labels: one line, one label per relationship type.
    const groups = new Map<string, SchemaLink[]>();
    for (const k of links) {
      if (!pos[k.source] || !pos[k.target]) continue;
      const key = `${k.source}>${k.target}`;
      groups.set(key, [...(groups.get(key) ?? []), k]);
    }
    const boxes: Box[] = Object.values(pos).map(([x, y]) => ({ x: x - BW / 2, y: y - BH / 2, w: BW, h: BH }));
    const placed: Box[] = [];
    const edges = [...groups.entries()].map(([key, rels]) => {
      const [sx, sy] = pos[rels[0].source], [tx, ty] = pos[rels[0].target];
      const lines0 = rels.map((r) => `${r.rel} ${r.n.toLocaleString('en-GB')}`);
      if (rels[0].source === rels[0].target) {
        // A relationship from a label to itself loops out of the box's right side.
        const w = Math.max(...lines0.map((s) => s.length)) * 9.2 + 18, h = lines0.length * 21 + 6;
        const spot: [number, number] = [sx + BW / 2 + 70 + w / 2, sy];
        placed.push({ x: spot[0] - w / 2, y: spot[1] - h / 2, w, h });
        const total = rels.reduce((a, r) => a + r.n, 0);
        return { key, rels, lines: lines0, w, h, spot, width: 1.4 + Math.log10(total + 1) * 1.1,
          d: `M ${sx + BW / 2} ${sy - 14} C ${sx + BW / 2 + 80} ${sy - 70}, ${sx + BW / 2 + 80} ${sy + 70}, ${sx + BW / 2 + 4} ${sy + 14}` };
      }
      const c = BEND[key] ?? [(sx + tx) / 2, (sy + ty) / 2];
      const at = (t: number): [number, number] => [
        (1 - t) ** 2 * sx + 2 * (1 - t) * t * c[0] + t ** 2 * tx,
        (1 - t) ** 2 * sy + 2 * (1 - t) * t * c[1] + t ** 2 * ty,
      ];
      // The label goes at the middle of the line unless it would cover a box or another label.
      const lines = rels.map((r) => `${r.rel} ${r.n.toLocaleString('en-GB')}`);
      const w = Math.max(...lines.map((s) => s.length)) * 9.2 + 18, h = lines.length * 21 + 6;
      let spot = at(0.5);
      for (const t of [0.5, 0.38, 0.62, 0.3, 0.7, 0.44, 0.56]) {
        const [x, y] = at(t);
        const b = { x: x - w / 2, y: y - h / 2, w, h };
        if (!boxes.some((o) => overlaps(o, b)) && !placed.some((o) => overlaps(o, b))) { spot = [x, y]; break; }
      }
      placed.push({ x: spot[0] - w / 2, y: spot[1] - h / 2, w, h });
      // Stop the line at the edge of the target box so the arrowhead shows.
      const [ex, ey] = at(0.98), dx = tx - ex, dy = ty - ey;
      const k = Math.min(Math.abs((BW / 2 + 4) / (dx || 1e-9)), Math.abs((BH / 2 + 4) / (dy || 1e-9)));
      const end: [number, number] = [tx - dx * k, ty - dy * k];
      const total = rels.reduce((a, r) => a + r.n, 0);
      return { key, rels, lines, w, h, spot, d: `M ${sx} ${sy} Q ${c[0]} ${c[1]} ${end[0]} ${end[1]}`, width: 1.4 + Math.log10(total + 1) * 1.1 };
    });
    return { pos, edges };
  }, [labels, links]);

  const lit = (key: string) => !hover || key.split('>').includes(hover);
  // As tall as the boxes in use, so a small store (the library's) has no empty band underneath.
  const height = Math.min(H, Math.max(...Object.values(layout.pos).map((p) => p[1])) + 80);

  return (
    <svg className="schema" viewBox={`0 0 ${W} ${height}`} role="img" aria-label="The labels in this store and the relationships between them, with counts">
      <defs>
        <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="11" markerHeight="11" markerUnits="userSpaceOnUse" orient="auto-start-reverse">
          <path d="M 0 0 L 10 5 L 0 10 z" fill="var(--line-strong)" />
        </marker>
        <marker id="arrow-lit" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="11" markerHeight="11" markerUnits="userSpaceOnUse" orient="auto-start-reverse">
          <path d="M 0 0 L 10 5 L 0 10 z" fill="var(--orange)" />
        </marker>
      </defs>
      {layout.edges.map((e) => (
        <path key={e.key} d={e.d} fill="none" stroke={hover && lit(e.key) ? 'var(--orange)' : 'var(--line-strong)'}
          strokeWidth={e.width} opacity={lit(e.key) ? 1 : 0.25} markerEnd={`url(#${hover && lit(e.key) ? 'arrow-lit' : 'arrow'})`} />
      ))}
      {layout.edges.map((e) => (
        <g key={`l${e.key}`} className="schema-rel" opacity={lit(e.key) ? 1 : 0.25}
          onClick={() => onPick(`MATCH (a:${e.rels[0].source})-[r:${e.rels[0].rel}]->(b:${e.rels[0].target})\nRETURN a, r, b\nLIMIT 25`)}>
          <title>{e.rels.map((r) => `(:${r.source})-[:${r.rel}]->(:${r.target}): ${r.n.toLocaleString('en-GB')}`).join('\n')}</title>
          <rect x={e.spot[0] - e.w / 2} y={e.spot[1] - e.h / 2} width={e.w} height={e.h} rx={8} fill="var(--surface)" stroke="var(--line)" />
          {e.lines.map((s, i) => (
            <text key={s} x={e.spot[0]} y={e.spot[1] - e.h / 2 + 19 + i * 21} textAnchor="middle" fontSize={15} fontFamily="var(--mono)" fill="var(--muted)">{s}</text>
          ))}
        </g>
      ))}
      {labels.map((l) => {
        const [x, y] = layout.pos[l.label];
        const { icon: Icon, color } = look(l.label);
        return (
          <g key={l.label} className="schema-node" onMouseEnter={() => setHover(l.label)} onMouseLeave={() => setHover(null)}
            onClick={() => onPick(`MATCH (n:${l.label})\nRETURN n\nLIMIT 25`)} opacity={!hover || hover === l.label || layout.edges.some((e) => lit(e.key) && e.key.split('>').includes(l.label)) ? 1 : 0.35}>
            <title>{`${l.label}: ${l.n.toLocaleString('en-GB')} nodes\n${l.properties.join(', ')}`}</title>
            <rect x={x - BW / 2} y={y - BH / 2} width={BW} height={BH} rx={14} fill="var(--surface)" stroke={`var(--${color})`} strokeWidth={hover === l.label ? 2.6 : 1.6} />
            <rect x={x - BW / 2 + 10} y={y - 17} width={34} height={34} rx={10} fill={`var(--${color}-soft, var(--page))`} />
            <Icon x={x - BW / 2 + 18} y={y - 9} width={18} height={18} color={`var(--${color})`} strokeWidth={2.2} />
            <text x={x - BW / 2 + 54} y={y - 3} fontSize={16} fontWeight={800} fill="var(--ink)">{l.label}</text>
            <text x={x - BW / 2 + 54} y={y + 16} fontSize={15} fill="var(--muted)">{l.n.toLocaleString('en-GB')}</text>
          </g>
        );
      })}
    </svg>
  );
}
