import { Link, useParams } from 'react-router-dom';
import { OctagonX, TriangleAlert, Info, Ruler, Braces } from 'lucide-react';
import { useApi, type Check } from '../api';
import { Severity, Tile } from '../components/kinds';

const RULES: Record<string, string> = {
  margin: 'A printed margin must equal the cell minus a cell in its row.',
  claim: 'A count in the abstract must match the table it cites.',
  bold: 'The bold cell in a row must be the best value in that row.',
  'two-values': 'One model on one task has one score within a version.',
  draft: 'A hidden draft in the source should match the printed value.',
  changed: 'A value that changes between versions should come with a reason.',
};

export function ChecksPage() {
  const { arxiv } = useParams();
  const { data, error } = useApi<{ checks: { check: Check; numbers: { slug: string; row: string; column: string; table: string | null }[]; claims: string[] }[]; cypher: string[] }>(`/api/papers/${arxiv}/checks`);
  if (error) return <p className="muted">{error}</p>;
  if (!data) return <p className="muted">Loading…</p>;
  const fails = data.checks.filter((c) => c.check.severity === 'fail').length;
  return (
    <>
      <div className="page-head">
        <span className="eyebrow">Checks</span>
        <h1>{fails ? `${fails} number${fails === 1 ? '' : 's'} fail their own arithmetic` : 'The paper’s own arithmetic holds'}</h1>
        <p>Some numbers are made from other numbers: a margin, a count of wins, a bold “best”. Provenome stores how they are made, so it can test every one, in every version.</p>
      </div>
      <section className="checks">
        {data.checks.map(({ check: c, numbers, claims }) => (
          <article key={c.id} className={`card check ${c.severity}`}>
            <div className="top">
              <Tile icon={c.severity === 'fail' ? OctagonX : c.severity === 'warn' ? TriangleAlert : Info} color={c.severity === 'fail' ? 'fail' : c.severity === 'warn' ? 'moved' : 'unverified'} size="lg" />
              <div><Severity s={c.severity} /> <span className="chip neutral">{c.version}</span><h3 style={{ marginTop: 6 }}>{c.title}</h3></div>
            </div>
            <p className="detail">{c.detail}</p>
            {claims.length > 0 && <p className="muted">Claim: “{claims[0]}”</p>}
            <p className="rule"><Ruler />{RULES[c.kind] ?? 'A rule on derived numbers.'}</p>
            {numbers.length > 0 && (
              <div className="num-links">
                {numbers.slice(0, 4).map((n) => (
                  <Link key={n.slug} to={`/papers/${arxiv}/numbers/${n.slug}`} className="reflink">{n.table ? `T${n.table} · ` : ''}{n.row} · {n.column}</Link>
                ))}
                {numbers.length > 4 && <span className="muted small">and {numbers.length - 4} more</span>}
              </div>
            )}
          </article>
        ))}
      </section>
      <section className="card card-pad">
        <div className="section-title"><h2><Braces size={20} style={{ verticalAlign: -3 }} /> The query behind this page</h2></div>
        {data.cypher.map((q, i) => <pre key={i} className="query">{q}</pre>)}
      </section>
    </>
  );
}
