import { useMemo } from 'react';
import { useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { Table2, Rows3, ArrowLeftRight, TriangleAlert, EyeOff, Laptop } from 'lucide-react';
import { useApi, fmt, shortCaption, tableName, draftDiffers, type Overview, type Table, type TableNumber } from '../api';
import { useAsOf } from '../state';
import { NumberPanel } from '../components/NumberPanel';

type Show = 'all' | 'changed' | 'flagged' | 'drafts';

export function NumbersPage() {
  const { arxiv, slug } = useParams();
  const [sp, setSp] = useSearchParams();
  const nav = useNavigate();
  const { at, versions } = useAsOf();
  const ov = useApi<Overview>(`/api/papers/${arxiv}`);
  const { data, error } = useApi<{ tables: Table[] }>(`/api/papers/${arxiv}/tables`);
  const tables = data?.tables ?? [];
  const selected = tables.flatMap((t) => t.numbers).find((n) => n.slug === slug);
  const show = (sp.get('show') as Show) || 'all';
  const tkey = sp.get('table') || selected?.table || tables.find((t) => t.numbers.some((n) => n.changed))?.key || tables[0]?.key;
  const table = tables.find((t) => t.key === tkey);
  const set = (patch: Record<string, string>) => { const n = new URLSearchParams(sp); Object.entries(patch).forEach(([k, v]) => n.set(k, v)); setSp(n); };
  const open = (n: TableNumber) => nav(`/papers/${arxiv}/numbers/${n.slug}?${new URLSearchParams({ ...Object.fromEntries(sp), table: n.table })}`);
  const tests: Record<Show, (n: TableNumber) => boolean> = {
    all: () => true, changed: (n) => n.changed, flagged: (n) => n.flags.some((f) => f === 'fail' || f === 'warn'), drafts: (n) => draftDiffers(n) || (n.values.length === 0 && n.drafts.length > 0),
  };

  if (error) return <p className="muted">{error}</p>;
  return (
    <>
      <div className="page-head">
        <span className="eyebrow">Numbers</span>
        <h1>Every table, every version</h1>
        <p>Each cell is a number with a history. Changed cells show their earlier value; click any cell to see where it came from.</p>
      </div>

      <div className="table-chips" role="group" aria-label="Table">
        {tables.map((t) => {
          const ch = t.numbers.filter((n) => n.changed).length;
          return (
            <button key={t.key} type="button" className="tchip" aria-pressed={t.key === tkey} onClick={() => set({ table: t.key })}>
              <Table2 size={18} />
              <span><b>{t.appears.length ? tableName(t) : 'Hidden table'}</b><span>{shortCaption(t.caption || 'never printed', 5)}</span></span>
              {ch > 0 && <span className="chip moved">{ch} changed</span>}
              {!t.appears.length && <span className="chip unverified">never printed</span>}
            </button>
          );
        })}
      </div>

      <div className="filters" role="group" aria-label="Highlight">
        {([['all', 'All numbers', Rows3], ['changed', 'Changed', ArrowLeftRight], ['flagged', 'Flagged by a check', TriangleAlert], ['drafts', 'Hidden drafts', EyeOff]] as const).map(([k, label, Icon]) => (
          <button key={k} type="button" className="filter" aria-pressed={show === k} onClick={() => set({ show: k })}>
            <Icon />{label}<span className="n">{table ? table.numbers.filter(tests[k]).length : ''}</span>
          </button>
        ))}
      </div>

      <div className={`workspace${selected ? '' : ' closed'}`}>
        {table ? <Grid table={table} at={at} versions={versions} selected={slug} highlight={tests[show]} dim={show !== 'all'} onOpen={open} /> : <p className="muted">Loading…</p>}
        {selected && ov.data && (
          <NumberPanel arxiv={arxiv!} slug={selected.slug} versions={ov.data.versions}
            onClose={() => nav(`/papers/${arxiv}/numbers?${sp.toString()}`)} />
        )}
      </div>
    </>
  );
}

function Grid({ table, at, versions, selected, highlight, dim, onOpen }: {
  table: Table; at: string | null; versions: string[]; selected?: string; highlight: (n: TableNumber) => boolean; dim: boolean; onOpen: (n: TableNumber) => void;
}) {
  const { rows, cols, cell } = useMemo(() => {
    const rows: string[] = [], cols: string[] = [];
    const cell = new Map<string, TableNumber>();
    for (const n of [...table.numbers].sort((a, b) => a.position - b.position)) {
      if (!rows.includes(n.row)) rows.push(n.row);
      if (!cols.includes(n.column)) cols.push(n.column);
      cell.set(`${n.row}\u0000${n.column}`, n);
    }
    return { rows, cols, cell };
  }, [table]);
  const atIdx = versions.indexOf(at ?? '');
  const appear = [...table.appears].sort((a, b) => versions.indexOf(a.version) - versions.indexOf(b.version))
    .filter((a) => versions.indexOf(a.version) <= atIdx || atIdx < 0).slice(-1)[0];
  const hidden = table.appears.length === 0;
  const ours = new Set(table.numbers.filter((n) => n.ours).map((n) => n.column));
  return (
    <section className="card tablecard">
      <div className="cap">
        <span className="tile" style={{ background: 'var(--navy-soft)', color: 'var(--navy)' }}><Table2 /></span>
        <div><b>{hidden ? 'A table that was never printed' : `${tableName(table)}${at ? ` as printed in ${at}` : ''}`}</b><span>{hidden ? `Commented out in the LaTeX source. ${table.caption}` : appear?.caption ?? table.caption}</span></div>
      </div>
      <div className="grid-scroll">
        <table className="ngrid">
          <thead>
            <tr><th className="rowhead" />{cols.map((c) => <th key={c} className={ours.has(c) ? 'ours' : ''}>{c.split(' / ').map((p, i) => <span key={i}>{p}</span>)}</th>)}</tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r}>
                <th className="rowhead">{r}</th>
                {cols.map((c) => {
                  const n = cell.get(`${r}\u0000${c}`);
                  if (!n) return <td key={c} />;
                  const vi = n.values.filter((v) => atIdx < 0 || versions.indexOf(v.version) <= atIdx);
                  const now = hidden ? (n.drafts.slice(-1)[0] ?? null) : vi.find((v) => v.version === at) ?? null;
                  const before = vi.filter((v) => v.version !== at && v.value != null).slice(-1)[0];
                  const moved = now?.value != null && before?.value != null && Math.abs(now.value - before.value) > 1e-9;
                  const hit = highlight(n);
                  const fail = n.flags.includes('fail');
                  return (
                    <td key={c} className={`ncell${hidden ? ' draftval' : ''}${selected === n.slug ? ' sel' : ''}${dim && !hit ? ' dim' : ''}${moved ? ' moved' : ''}${fail ? ' fail' : ''}${ours.has(c) ? ' ours' : ''}`}
                      tabIndex={0} onClick={() => onOpen(n)} onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onOpen(n); } }}
                      aria-label={`${r}, ${c}: ${now?.text ?? 'not printed'}`}>
                      {now ? <b className={now.bold ? 'bold' : ''}>{now.text || fmt(now.value)}</b> : <span className="absent">–</span>}
                      {moved && <s>{before.text || fmt(before.value)}</s>}
                      <span className="marks">
                        {draftDiffers(n) && <EyeOff size={14} aria-label="a hidden draft disagrees" />}
                        {n.rebuilt != null && <Laptop size={14} aria-label="rebuilt" />}
                        {fail && <TriangleAlert size={14} aria-label="a check fails" />}
                      </span>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
