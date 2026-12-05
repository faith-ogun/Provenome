import { useEffect, useMemo, useState } from 'react';
import dagre from '@dagrejs/dagre';
import type { LucideIcon } from 'lucide-react';
import {
  FileText, Layers, Table2, Hash, Quote, ShieldAlert, FolderGit2, GitCommitHorizontal, FileCode,
  MessageSquareWarning, Package, History, NotebookPen, Laptop, Circle, Target, Tag, MessageSquareQuote, Braces,
  ArrowDownToLine, ArrowDownFromLine, Play,
} from 'lucide-react';
import { Tile } from './kinds';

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

const BW = 156, BH = 58;            // a label's box
const CHAR = 9.05, LINE = 20;        // 15px JetBrains Mono: width of a character, height of a line
const PREFERRED = ['Answer', 'Number', 'Report'];  // what the page opens on, when the store has it

type Pt = { x: number; y: number };
type Pair = { key: string; source: string; target: string; rels: SchemaLink[]; total: number };
type Edge = Pair & { pts: Pt[]; loop: boolean };
type Rect = { x: number; y: number; w: number; h: number };

const fmt = (x: number) => x.toLocaleString('en-GB');
const overlaps = (a: Rect, b: Rect) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
const nodeQuery = (l: string) => `MATCH (n:${l})\nRETURN n\nLIMIT 25`;
const relQuery = (r: SchemaLink) => `MATCH (a:${r.source})-[r:${r.rel}]->(b:${r.target})\nRETURN a, r, b\nLIMIT 25`;

/** Relationships go top to bottom, so every arrow points down: the label at the tail points to the label at the head,
 *  the way Cypher writes it, (a)-[:REL]->(b). Each pair of labels gets one line, whatever the number of types. */
function layout(labels: SchemaLabel[], links: SchemaLink[]) {
  const pairs = new Map<string, Pair>();
  for (const r of links) {
    const key = `${r.source}>${r.target}`;
    const p = pairs.get(key) ?? { key, source: r.source, target: r.target, rels: [], total: 0 };
    p.rels.push(r); p.total += r.n; pairs.set(key, p);
  }
  const g = new dagre.graphlib.Graph();
  g.setGraph({ rankdir: 'TB', nodesep: 22, ranksep: 74, edgesep: 8, marginx: 6, marginy: 10 });
  g.setDefaultEdgeLabel(() => ({}));
  for (const l of labels) g.setNode(l.label, { width: BW, height: BH });
  for (const p of pairs.values()) {
    if (p.source !== p.target && g.hasNode(p.source) && g.hasNode(p.target)) {
      g.setEdge(p.source, p.target, { weight: 1 + Math.log10(p.total + 1), minlen: 1 });
    }
  }
  dagre.layout(g);
  const pos: Record<string, Pt> = {};
  for (const l of labels) { const v = g.node(l.label); pos[l.label] = { x: v.x, y: v.y }; }

  // Each line leaves from the bottom of its tail and enters the top of its head; several lines on one side are
  // spread along it in the order of where they go, so they do not cross at the box.
  const edges: Edge[] = [...pairs.values()].filter((p) => pos[p.source] && pos[p.target]).map((p) => {
    if (p.source === p.target) return { ...p, pts: [], loop: true };
    const raw = (g.edge(p.source, p.target)?.points ?? []) as Pt[];
    return { ...p, pts: raw.slice(1, -1), loop: false };
  });
  const spread = (side: 'out' | 'in') => {
    const by = new Map<string, Edge[]>();
    for (const e of edges.filter((e) => !e.loop)) {
      const at = side === 'out' ? e.source : e.target;
      by.set(at, [...(by.get(at) ?? []), e]);
    }
    for (const [at, list] of by) {
      const toward = (e: Edge) => (side === 'out' ? (e.pts[0] ?? pos[e.target]).x : (e.pts[e.pts.length - 1] ?? pos[e.source]).x);
      list.sort((a, b) => toward(a) - toward(b));
      const step = list.length > 1 ? Math.min(24, (BW - 36) / (list.length - 1)) : 0;
      list.forEach((e, i) => {
        const x = pos[at].x + (i - (list.length - 1) / 2) * step;
        if (side === 'out') e.pts = [{ x, y: pos[at].y + BH / 2 }, ...e.pts];
        else e.pts = [...e.pts, { x, y: pos[at].y - BH / 2 - 3 }];
      });
    }
  };
  spread('out'); spread('in');
  const gr = g.graph();
  // room on the right for a loop and its label
  const right = Math.max(0, ...edges.filter((e) => e.loop).map((e) =>
    pos[e.source].x + BW / 2 + 60 + (Math.max(...e.rels.map((r) => `${r.rel} ${fmt(r.n)}`.length)) * CHAR + 18) + 8));
  return { pos, edges, width: Math.ceil(Math.max(gr.width ?? 600, right)), height: Math.ceil(gr.height ?? 300) };
}

/** A smooth line through the points that leaves and arrives vertically. */
function path(pts: Pt[]) {
  let d = `M ${pts[0].x} ${pts[0].y}`;
  for (let i = 1; i < pts.length; i++) {
    const a = pts[i - 1], b = pts[i], m = (a.y + b.y) / 2;
    d += ` C ${a.x} ${m}, ${b.x} ${m}, ${b.x} ${b.y}`;
  }
  return d;
}
function along(pts: Pt[], seg: number, t: number): Pt {
  const a = pts[seg], b = pts[seg + 1], m = (a.y + b.y) / 2, u = 1 - t;
  return {
    x: u ** 3 * a.x + 3 * u * u * t * a.x + 3 * u * t * t * b.x + t ** 3 * b.x,
    y: u ** 3 * a.y + 3 * u * u * t * m + 3 * u * t * t * m + t ** 3 * b.y,
  };
}
const loopPath = (c: Pt) => {
  const x = c.x + BW / 2;
  return `M ${x} ${c.y - 12} C ${x + 56} ${c.y - 40}, ${x + 56} ${c.y + 40}, ${x + 3} ${c.y + 12}`;
};

export function SchemaView({ labels, links, onPick }: {
  labels: SchemaLabel[]; links: SchemaLink[]; onPick: (cypher: string) => void;
}) {
  const { pos, edges, width, height } = useMemo(() => layout(labels, links), [labels, links]);
  const opening = useMemo(() => {
    const degree = (l: string) => edges.filter((e) => e.source === l || e.target === l).length;
    return PREFERRED.find((p) => pos[p]) ?? [...labels].sort((a, b) => degree(b.label) - degree(a.label))[0]?.label ?? null;
  }, [labels, edges, pos]);
  const [selected, setSelected] = useState<string | null>(opening);
  const [hover, setHover] = useState<string | null>(null);
  const [hoverEdge, setHoverEdge] = useState<string | null>(null);
  useEffect(() => setSelected(opening), [opening]);
  const focus = hover ?? selected;

  const role = (e: Edge) => (e.source === focus ? 'out' : e.target === focus ? 'in' : null);
  const near = (l: string) => l === focus || edges.some((e) => role(e) && (e.source === l || e.target === l));

  // Labels only on the focused label's lines, placed where they cover no box and no other label.
  const tags = useMemo(() => {
    const boxes: Rect[] = Object.values(pos).map((p) => ({ x: p.x - BW / 2 - 8, y: p.y - BH / 2 - 8, w: BW + 16, h: BH + 16 }));
    const placed: Rect[] = [];
    return edges.filter((e) => e.source === focus || e.target === focus).map((e) => {
      const lines = e.rels.map((r) => `${r.rel} ${fmt(r.n)}`);
      const w = Math.max(...lines.map((s) => s.length)) * CHAR + 18, h = lines.length * LINE + 8;
      let at: Pt;
      if (e.loop) {
        at = { x: pos[e.source].x + BW / 2 + 60 + w / 2, y: pos[e.source].y };
      } else {
        // the stretch of the line nearest its middle, then a little either way if that spot is taken
        const mid = (e.pts[0].y + e.pts[e.pts.length - 1].y) / 2;
        let seg = 0;
        for (let i = 0; i < e.pts.length - 1; i++) {
          if (Math.abs((e.pts[i].y + e.pts[i + 1].y) / 2 - mid) < Math.abs((e.pts[seg].y + e.pts[seg + 1].y) / 2 - mid)) seg = i;
        }
        at = along(e.pts, seg, 0.5);
        for (const t of [0.5, 0.4, 0.6, 0.3, 0.7, 0.2, 0.8]) {
          const c = along(e.pts, seg, t), r = { x: c.x - w / 2, y: c.y - h / 2, w, h };
          if (!boxes.some((b) => overlaps(b, r)) && !placed.some((b) => overlaps(b, r))) { at = c; break; }
        }
      }
      placed.push({ x: at.x - w / 2, y: at.y - h / 2, w, h });
      return { e, lines, w, h, at };
    });
  }, [edges, pos, focus]);

  const chosen = labels.find((l) => l.label === selected);
  return (
    <div className="schema-wrap">
      <div className="schema-scroll" style={{ flex: `1 1 ${width}px`, maxWidth: width }}>
        <svg className="schema" viewBox={`0 0 ${width} ${height}`} style={{ minWidth: Math.min(width, 720) }} role="img"
          aria-label="The labels in this store and the relationships between them. Every arrow points from the label that holds the relationship to the label it points to.">
          <defs>
            {(['rest', 'out', 'in'] as const).map((k) => (
              <marker key={k} id={`arrow-${k}`} viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth={k === 'rest' ? 9 : 11}
                markerHeight={k === 'rest' ? 9 : 11} markerUnits="userSpaceOnUse" orient="auto">
                <path d="M 0 0 L 10 5 L 0 10 z" fill={k === 'out' ? 'var(--orange)' : k === 'in' ? 'var(--navy)' : 'var(--line-strong)'} />
              </marker>
            ))}
          </defs>
          {/* quiet lines first, so the focused ones draw on top */}
          {[...edges].sort((a, b) => Number(!!role(a)) - Number(!!role(b))).map((e) => {
            const r = role(e), hot = hoverEdge === e.key;
            return (
              <path key={e.key} d={e.loop ? loopPath(pos[e.source]) : path(e.pts)} fill="none"
                stroke={r === 'out' ? 'var(--orange)' : r === 'in' ? 'var(--navy)' : 'var(--line-strong)'}
                strokeWidth={(r ? 2 : 1.3) + (hot ? 1.5 : 0)} opacity={r || !focus ? 1 : 0.55}
                markerEnd={`url(#arrow-${r ?? 'rest'})`} />
            );
          })}
          {labels.map((l) => {
            const p = pos[l.label];
            if (!p) return null;
            const { icon: Icon, color } = look(l.label);
            const on = l.label === focus, isSel = l.label === selected;
            return (
              <g key={l.label} className="schema-node" tabIndex={0} role="button" aria-pressed={isSel}
                aria-label={`${l.label}, ${fmt(l.n)} nodes`} opacity={near(l.label) ? 1 : 0.45}
                onMouseEnter={() => setHover(l.label)} onMouseLeave={() => setHover(null)}
                onClick={() => setSelected(l.label)}
                onKeyDown={(ev) => { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); setSelected(l.label); } }}>
                <rect x={p.x - BW / 2} y={p.y - BH / 2} width={BW} height={BH} rx={14}
                  fill={isSel ? `var(--${color}-soft, var(--page))` : 'var(--surface)'}
                  stroke={`var(--${color})`} strokeWidth={on ? 2.6 : 1.4} />
                <rect x={p.x - BW / 2 + 10} y={p.y - 17} width={34} height={34} rx={10}
                  fill={isSel ? 'var(--surface)' : `var(--${color}-soft, var(--page))`} />
                <Icon x={p.x - BW / 2 + 18} y={p.y - 9} width={18} height={18} color={`var(--${color})`} strokeWidth={2.2} />
                <text x={p.x - BW / 2 + 54} y={p.y - 3} fontSize={17} fontWeight={800} fill="var(--ink)">{l.label}</text>
                <text x={p.x - BW / 2 + 54} y={p.y + 17} fontSize={15} fill="var(--muted)">{fmt(l.n)}</text>
              </g>
            );
          })}
          {tags.map(({ e, lines, w, h, at }) => {
            const r = role(e);
            return (
              <g key={`t${e.key}`} className="schema-rel" onClick={() => onPick(relQuery(e.rels[0]))}
                onMouseEnter={() => setHoverEdge(e.key)} onMouseLeave={() => setHoverEdge(null)}>
                <title>{e.rels.map((x) => `(:${x.source})-[:${x.rel}]->(:${x.target}): ${fmt(x.n)}`).join('\n')}</title>
                <rect x={at.x - w / 2} y={at.y - h / 2} width={w} height={h} rx={8} fill="var(--surface)"
                  stroke={r === 'out' ? 'var(--orange)' : 'var(--navy)'} strokeWidth={1.2} />
                {lines.map((s, i) => (
                  <text key={s} x={at.x} y={at.y - h / 2 + 19 + i * LINE} textAnchor="middle" fontSize={15}
                    fontFamily="var(--mono)" fill={r === 'out' ? 'var(--orange-ink)' : 'var(--navy)'}>{s}</text>
                ))}
              </g>
            );
          })}
        </svg>
      </div>
      <div className="schema-chips" role="group" aria-label="Pick a label">
        {labels.map((l) => {
          const { icon: Icon, color } = look(l.label);
          return (
            <button key={l.label} type="button" aria-pressed={l.label === selected} onClick={() => setSelected(l.label)}>
              <Icon size={16} color={`var(--${color})`} /> {l.label} <span>{fmt(l.n)}</span>
            </button>
          );
        })}
      </div>
      {chosen && (
        <Inspector label={chosen} edges={edges} onPick={onPick} onHoverEdge={setHoverEdge} />
      )}
    </div>
  );
}

/** The selected label: what points to it, what it points to, and a query for each. */
function Inspector({ label, edges, onPick, onHoverEdge }: {
  label: SchemaLabel; edges: Edge[]; onPick: (q: string) => void; onHoverEdge: (k: string | null) => void;
}) {
  const { icon, color } = look(label.label);
  const inbound = edges.filter((e) => e.target === label.label).flatMap((e) => e.rels.map((r) => ({ e, r })));
  const outbound = edges.filter((e) => e.source === label.label).flatMap((e) => e.rels.map((r) => ({ e, r })));
  const byCount = (a: { r: SchemaLink }, b: { r: SchemaLink }) => b.r.n - a.r.n;
  const Row = ({ e, r, dir }: { e: Edge; r: SchemaLink; dir: 'in' | 'out' }) => {
    const other = dir === 'in' ? r.source : r.target;
    const o = look(other);
    return (
      <li>
        <button type="button" className={`sp-row ${dir}`} onClick={() => onPick(relQuery(r))}
          onMouseEnter={() => onHoverEdge(e.key)} onMouseLeave={() => onHoverEdge(null)} onFocus={() => onHoverEdge(e.key)}
          onBlur={() => onHoverEdge(null)} title={`(:${r.source})-[:${r.rel}]->(:${r.target}): run it`}>
          {dir === 'in' && <span className="sp-other"><o.icon size={16} color={`var(--${o.color})`} />{other}</span>}
          <code className="sp-type">{dir === 'in' ? `${r.rel} →` : `→ ${r.rel}`}</code>
          {dir === 'out' && <span className="sp-other"><o.icon size={16} color={`var(--${o.color})`} />{other}</span>}
          <span className="sp-n">{fmt(r.n)}</span>
        </button>
      </li>
    );
  };
  return (
    <aside className="schema-panel" aria-label={`${label.label}: its relationships`}>
      <div className="schema-panel-head">
        <Tile icon={icon} color={color} />
        <div>
          <b>{label.label}</b>
          <span>{fmt(label.n)} {label.n === 1 ? 'node' : 'nodes'}</span>
        </div>
        <button type="button" className="btn" onClick={() => onPick(nodeQuery(label.label))}>
          <Play size={15} /> Show {Math.min(25, label.n)}
        </button>
      </div>
      {label.properties.length > 0 && (
        <p className="schema-props">{label.properties.map((p) => <code key={p}>{p}</code>)}</p>
      )}
      <div className="sp-lists">
        <div className="sp-list in">
          <h3><ArrowDownToLine size={17} /> Points to {label.label}</h3>
          {inbound.length ? <ul>{inbound.sort(byCount).map(({ e, r }) => <Row key={r.source + r.rel} e={e} r={r} dir="in" />)}</ul>
            : <p className="sp-none">Nothing points to it.</p>}
        </div>
        <div className="sp-list out">
          <h3><ArrowDownFromLine size={17} /> {label.label} points to</h3>
          {outbound.length ? <ul>{outbound.sort(byCount).map(({ e, r }) => <Row key={r.rel + r.target} e={e} r={r} dir="out" />)}</ul>
            : <p className="sp-none">It points to nothing.</p>}
        </div>
      </div>
    </aside>
  );
}
