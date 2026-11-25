import { useApi } from '../api';
import { KindTile, type Kind } from './kinds';

type Edge = { label: string; id: string; name: string; rel: string };

const KIND: Record<string, Kind> = {
  Table: 'paper', Version: 'paper', Check: 'check', Claim: 'claim', Issue: 'issue', Rebuild: 'rebuild', Note: 'note',
  Checkpoint: 'checkpoint', Commit: 'code',
};
const COL: Record<string, string> = {
  paper: 'var(--k-paper)', check: 'var(--k-why)', claim: 'var(--k-claim)', issue: 'var(--k-issue)', rebuild: 'var(--k-rebuild)',
  note: 'var(--k-data)', checkpoint: 'var(--k-checkpoint)', code: 'var(--k-code)',
};

const cut = (s: string, n: number) => (s.length > n ? `${s.slice(0, n - 1)}…` : s);

/**
 * The number's neighbourhood in the Relate store, laid out in three calm columns:
 * the versions it appears in, the number and its table, and the evidence attached to it.
 * What links to it through its table (claims, issues, notes) is listed underneath.
 */
export function GraphView({ arxiv, slug, title }: { arxiv: string; slug: string; title: string }) {
  const { data } = useApi<{ near: Edge[]; via_table: Edge[]; cypher: string[] }>(`/api/papers/${arxiv}/graph?slug=${slug}`);
  if (!data) return <p className="muted">Loading…</p>;
  const versions = data.near.filter((e) => e.label === 'Version').sort((a, b) => `${a.id}${a.rel}`.localeCompare(`${b.id}${b.rel}`));
  const table = data.near.find((e) => e.label === 'Table');
  const evidence = data.near.filter((e) => e.label !== 'Version' && e.label !== 'Table').slice(0, 6);
  const via = data.via_table.filter((e) => e.label !== 'Check').slice(0, 8);
  const W = 520, rowH = 46, top = 20;
  const rows = Math.max(versions.length, evidence.length, 3);
  const H = top * 2 + rows * rowH;
  const cy = (i: number, n: number) => top + (H - top * 2) / 2 + (i - (n - 1) / 2) * rowH;
  const mid = { x: 260, y: H / 2 - 26 };
  const tab = { x: 260, y: H / 2 + 30 };
  return (
    <div className="stack">
      <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`The Relate graph around ${title}`}>
        {versions.map((_e, i) => <path key={`lv${i}`} d={`M 160 ${cy(i, versions.length)} C 200 ${cy(i, versions.length)}, 200 ${mid.y}, 196 ${mid.y}`} fill="none" stroke="var(--line-strong)" strokeWidth={1.5} />)}
        {evidence.map((_e, i) => <path key={`le${i}`} d={`M 324 ${mid.y} C 330 ${mid.y}, 330 ${cy(i, evidence.length)}, 360 ${cy(i, evidence.length)}`} fill="none" stroke="var(--line-strong)" strokeWidth={1.5} />)}
        {table && <line x1={mid.x} y1={mid.y + 18} x2={tab.x} y2={tab.y - 16} stroke="var(--line-strong)" strokeWidth={1.5} />}
        {versions.map((e, i) => (
          <Pill key={`v${i}`} x={10} y={cy(i, versions.length)} w={150} kind="paper" dashed={e.rel === 'DRAFT_IN'}
            text={`${e.id} · ${e.rel === 'DRAFT_IN' ? 'hidden draft' : 'printed'}`} tip={`${e.rel} → Version ${e.id}`} />
        ))}
        {evidence.map((e, i) => (
          <Pill key={`e${i}`} x={360} y={cy(i, evidence.length)} w={150} kind={KIND[e.label] ?? 'note'} text={cut(e.name || e.label, 19)} tip={`${e.label} · ${e.rel} · ${e.name}`} />
        ))}
        <rect x={196} y={mid.y - 18} width={128} height={36} rx={18} fill="var(--orange)" />
        <text x={mid.x} y={mid.y + 5} textAnchor="middle" fontSize={15} fontWeight={800} fill="#fff">{cut(title, 15)}</text>
        {table && <Pill x={196} y={tab.y} w={128} kind="paper" text={cut(table.name || table.id, 14)} tip={`OF → Table: ${table.name}`} />}
      </svg>
      <div className="legend">
        <span><i style={{ background: 'var(--k-paper)' }} />Versions and table</span>
        <span><i style={{ background: 'var(--k-why)' }} />Checks</span>
        <span><i style={{ background: 'var(--k-rebuild)' }} />Rebuild</span>
        <span><i style={{ background: 'var(--k-data)' }} />Notes</span>
        <span><i className="dash" style={{ borderColor: 'var(--k-paper)' }} />Hidden draft</span>
      </div>
      {via.length > 0 && (
        <div className="via">
          <b>Linked through its table</b>
          {via.map((e, i) => (
            <div key={i} className="via-row">
              <KindTile kind={KIND[e.label] ?? 'note'} size="sm" />
              <span><span className="muted small">{e.label} · {e.rel.toLowerCase()}</span><br />{cut(e.name || e.id, 90)}</span>
            </div>
          ))}
        </div>
      )}
      <p className="muted small">Every box and line is a node or relationship in the paper’s Relate store. The queries:</p>
      {data.cypher.map((q, i) => <pre key={i} className="query">{q}</pre>)}
    </div>
  );
}

function Pill({ x, y, w, kind, text, tip, dashed }: { x: number; y: number; w: number; kind: Kind; text: string; tip: string; dashed?: boolean }) {
  const c = COL[kind] ?? 'var(--faint)';
  return (
    <g>
      <title>{tip}</title>
      <rect x={x} y={y - 16} width={w} height={32} rx={10} fill="var(--surface)" stroke={c} strokeWidth={1.6} strokeDasharray={dashed ? '5 4' : undefined} />
      <circle cx={x + 14} cy={y} r={5} fill={c} />
      <text x={x + 26} y={y + 5} fontSize={14} fontWeight={600} fill="var(--ink)">{text}</text>
    </g>
  );
}
