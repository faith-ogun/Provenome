import { Link } from 'react-router-dom';
import { GitCompareArrows, Braces, TerminalSquare, CircleCheck, History, Equal, Crown, ArrowRight } from 'lucide-react';
import { fmt, shortName, useApi, type Verdict } from '../api';
import { Tile } from '../components/kinds';

type Report = {
  arxiv: string; title: string; method: string | null; slug: string; table: string | null; row: string; column: string;
  versions: string[]; values: number[]; scale: number; home: boolean; verdict: Verdict | null; version: string | null;
};
type Library = { papers: number; results: { key: string; papers: number; reports: Report[] }[]; verdicts: Partial<Record<Verdict, number>>; cypher: string[] };

const VERDICT: Record<Verdict, { tone: string; text: (r: Report, home?: Report) => string }> = {
  latest: { tone: 'ok', text: (_r, h) => `Matches ${h ? shortName(h) : 'the source'}’s latest version` },
  earlier: { tone: 'moved', text: (r, h) => `Matches ${h ? shortName(h) : 'the source'}’s ${r.version}, which a later version changed` },
  different: { tone: 'neutral', text: () => 'A value of its own' },
};

export function AcrossPage() {
  const { data, error } = useApi<Library>('/api/library');
  if (error) return <p className="muted">{error}</p>;
  if (!data) return <p className="muted">Loading…</p>;
  const n = data.results.length;
  const v = data.verdicts;
  const compared = (v.latest ?? 0) + (v.earlier ?? 0) + (v.different ?? 0);
  return (
    <>
      <div className="page-head">
        <span className="eyebrow">Across papers</span>
        <h1>{n ? `${n} result${n === 1 ? '' : 's'} appear${n === 1 ? 's' : ''} in more than one paper` : 'No result appears in two papers yet'}</h1>
        <p>
          The library store links a result wherever a paper reports it: the same dataset and the same method, matched by name.
          When a paper reports a method that another paper in the library introduced, its value is compared with every version of that paper.
        </p>
      </div>

      <section className="stats">
        <Stat icon={GitCompareArrows} color="orange" value={n} label={`results reported in two or more of the ${data.papers} papers`} />
        <Stat icon={CircleCheck} color="ok" value={v.latest ?? 0} label="match the source’s latest version" />
        <Stat icon={History} color="moved" value={v.earlier ?? 0} label="match a value the source later changed" />
        <Stat icon={Equal} color="unverified" value={v.different ?? 0} label={`of ${compared} differ from every version of the source`} />
      </section>

      <div className="across-list">
        {data.results.map((x) => {
          const home = x.reports.find((r) => r.home);
          const head = home ?? x.reports[0];
          return (
            <article key={x.key} className="card across">
              <header>
                <h3>{head.row} <span className="muted">·</span> {head.column}</h3>
                <span className="chip neutral">{x.papers} papers</span>
              </header>
              <div className="across-rows">
                {x.reports.map((r) => (
                  <Link key={r.arxiv} to={`/papers/${r.arxiv}/numbers/${r.slug}`} className="across-row">
                    <span className="a-paper">
                      {r.home && <Crown size={16} color="var(--orange)" aria-label="Introduced the method" />}
                      {shortName(r)}<span className="muted small"> · {r.table ? `Table ${r.table}` : 'a table'}</span>
                    </span>
                    <span className="a-values">
                      {runs(r).map((run, i, all) => (
                        <span key={i} className={i < all.length - 1 ? 'was' : ''}>
                          {i > 0 && <ArrowRight size={14} />}<span className="muted small">{run.versions.join(', ')}</span> {fmt(run.value)}
                        </span>
                      ))}
                      {r.scale !== 1 && <span className="muted small">(×{r.scale} to compare)</span>}
                    </span>
                    <span>
                      {r.home ? <span className="chip brand">Introduced the method</span>
                        : r.verdict ? <span className={`chip ${VERDICT[r.verdict].tone}`}>{VERDICT[r.verdict].text(r, home)}</span>
                        : <span className="chip neutral">Both papers report it</span>}
                    </span>
                  </Link>
                ))}
              </div>
            </article>
          );
        })}
      </div>

      <section className="card card-pad stack">
        <div className="section-title">
          <h2><Braces size={20} style={{ verticalAlign: -3 }} /> The query behind this page</h2>
          <Link to="/across/explore" className="btn"><TerminalSquare />Explore the library store</Link>
        </div>
        {data.cypher.map((q, i) => <pre key={i} className="query">{q}</pre>)}
      </section>
    </>
  );
}

function Stat({ icon, color, value, label }: { icon: typeof Crown; color: string; value: number; label: string }) {
  return (
    <div className="card stat still">
      <Tile icon={icon} color={color} />
      <span className="big">{value.toLocaleString('en-GB')}</span>
      <p>{label}</p>
    </div>
  );
}

/** Consecutive versions that printed the same value, as one run: "v1, v2 0.904". */
function runs(r: Report) {
  const out: { versions: string[]; value: number }[] = [];
  r.values.forEach((value, i) => {
    const last = out[out.length - 1];
    if (last && last.value === value) last.versions.push(r.versions[i]);
    else out.push({ versions: [r.versions[i]], value });
  });
  return out;
}
