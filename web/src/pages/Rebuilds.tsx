import { Link, useParams } from 'react-router-dom';
import { ArrowRight, Laptop } from 'lucide-react';
import { useApi, fmt, tableName, type NumberDetail, type Table } from '../api';
import { ChartLegend, RebuildChart } from '../components/RebuildChart';

export function RebuildsPage() {
  const { arxiv } = useParams();
  const { data } = useApi<{ tables: Table[] }>(`/api/papers/${arxiv}/tables`);
  const rebuilt = data?.tables.flatMap((t) => t.numbers).filter((n) => n.rebuilt != null) ?? [];
  return (
    <>
      <div className="page-head">
        <span className="eyebrow">Rebuilds</span>
        <h1>{rebuilt.length ? `${rebuilt.length} number${rebuilt.length === 1 ? '' : 's'}, rebuilt from public parts` : 'No rebuilds yet'}</h1>
        <p>A rebuild retrains the model from the authors’ public checkpoint, data and code, and sets the result beside the published value. Rebuilds need the model’s compute, so they are attached by a reviewer, never guessed.</p>
      </div>
      {data && !rebuilt.length && (
        <section className="card empty"><img src="/brand/mark.png" alt="" /><b>Nothing rebuilt for this paper</b><p>Attach a rebuild in <code>store/attachments/{arxiv}.json</code> and add the paper again.</p></section>
      )}
      {rebuilt.map((n) => <RebuildCard key={n.slug} arxiv={arxiv!} slug={n.slug} />)}
    </>
  );
}

function RebuildCard({ arxiv, slug }: { arxiv: string; slug: string }) {
  const { data: d } = useApi<NumberDetail>(`/api/papers/${arxiv}/numbers/${slug}`);
  const rb = d?.rebuild?.rebuild;
  if (!d || !rb) return null;
  const printed = d.values.filter((v) => v.value != null);
  const minutes = rb.seeds.map((s) => s.minutes);
  return (
    <section className="card rebuild">
      <div className="stack">
        <div className="head">
          <span className="eyebrow">{tableName(d.table)} · {d.number.column}</span>
          <h2>{d.number.row}</h2>
        </div>
        <RebuildChart seeds={rb.seeds} refs={printed.map((v, i) => ({ label: `${v.version} printed ${v.text}`, value: v.value!, color: i === printed.length - 1 ? 'var(--navy)' : 'var(--faint)' }))} />
        <ChartLegend />
      </div>
      <div className="stack">
        <div className="rb-stats">
          {printed.map((v) => <div className="rb-stat" key={v.version}><div className="k">{v.version} printed</div><div className="v">{v.text}</div></div>)}
          <div className="rb-stat hi"><div className="k">Laptop, last epoch</div><div className="v">{fmt(Math.round(rb.final * 10) / 10)} <small>± {rb.sd_final}</small></div></div>
          <div className="rb-stat hi"><div className="k">Laptop, best epoch</div><div className="v">{fmt(Math.round(rb.best * 10) / 10)} <small>± {rb.sd_best}</small></div></div>
        </div>
        <p><Laptop size={18} style={{ verticalAlign: -3 }} /> {rb.machine}, {rb.seeds.length} seeds, {Math.round(Math.min(...minutes))} to {Math.round(Math.max(...minutes))} minutes each.</p>
        <p className="muted">{rb.settings}</p>
        <p className="muted small">Uses {d.rebuild!.used.join(', ')}. Source: {rb.source}.</p>
        <Link to={`/papers/${arxiv}/numbers/${slug}`} className="btn primary" style={{ alignSelf: 'flex-start' }}>Open the number<ArrowRight /></Link>
      </div>
    </section>
  );
}
