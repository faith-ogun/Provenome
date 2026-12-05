import { useState } from 'react';
import { Link } from 'react-router-dom';
import {
  ArrowRightLeft, EyeOff, GitCompareArrows, Crown, ScanSearch, Braces, Plus, ArrowRight, ExternalLink, ChevronDown, Dna, Presentation, OctagonX,
  Waypoints,
} from 'lucide-react';
import { useApi } from '../api';
import { Tile } from '../components/kinds';

type Group = 'dna' | 'iclr2024-oral';
type Summary = {
  papers: number; with_two_or_more_versions: number; comparable: number; comparable_with_changes: number; numbers: number;
  changed: number; papers_with_differing_drafts: number; differing_drafts: number; papers_with_failing_checks: number;
  failing_checks: Record<string, number>; with_code: number; with_checkpoints: number;
};
type Paper = {
  arxiv: string; title: string; group: Group; versions: number; with_tables: number; numbers: number; changed: number;
  drafts: number; fails: number; comparable: boolean; repos: number; checkpoints: number; seconds: number | null;
};
type Source = { arxiv: string; title: string; method: string | null; papers: number; reports: number; latest: number; earlier: number; different: number };
type Census = {
  all: Summary; by_group: Record<Group, Summary>; papers: Paper[]; queries: Record<string, string>; in_library: string[];
  library: { results: number; sources: Source[]; pairs: { a: string; b: string; shared: number }[] };
};

const GROUP: Record<Group, { name: string; icon: typeof Dna; color: string }> = {
  'iclr2024-oral': { name: 'ICLR 2024 oral', icon: Presentation, color: 'k-code' },
  dna: { name: 'DNA model', icon: Dna, color: 'k-data' },
};
const n = (x: number) => x.toLocaleString('en-GB');
const pct = (a: number, b: number) => (b ? `${Math.round((100 * a) / b)}%` : '–');
const short = (t: string, w = 9) => { const s = t.split(' '); return s.slice(0, w).join(' ') + (s.length > w ? '…' : ''); };

export function CensusPage() {
  const { data, error } = useApi<Census>('/api/census');
  const [all, setAll] = useState(false);
  if (error) return <p className="muted">{error}</p>;
  if (!data) return <p className="muted">Loading…</p>;
  const a = data.all;
  const lib = new Set(data.in_library);
  const changed = data.papers.filter((p) => p.comparable && p.changed).sort((x, y) => y.changed - x.changed);
  const max = Math.max(...changed.map((p) => p.changed), 1);
  const hyena = data.library.sources.find((s) => s.arxiv === '2306.15794');
  const minutes = Math.round(data.papers.reduce((s, p) => s + (p.seconds ?? 0), 0) / 60);

  return (
    <>
      <div className="page-head">
        <span className="eyebrow">Census · {data.all.papers} papers</span>
        <h1>{a.comparable_with_changes} of {a.comparable} papers updated their numbers between arXiv versions</h1>
        <p>
          Provenome read every ICLR 2024 oral paper with an arXiv copy and {data.by_group.dna.papers} DNA language models, the benchmarks that
          compare them and the architectures they build on: {n(a.numbers)} numbers in {minutes} minutes, with no paper failing.
          Updates are often for good reasons; arXiv’s comment line describes none of these, so a reader has to compare versions to find them.
        </p>
      </div>

      <section className="stats">
        <Stat icon={ArrowRightLeft} color="moved" value={n(a.changed)} label={`printed numbers updated between versions, in ${a.comparable_with_changes} papers`} />
        <Stat icon={EyeOff} color="k-scoring" value={n(a.differing_drafts)} label={`numbers in ${a.papers_with_differing_drafts} papers’ LaTeX drafts disagree with what was printed`} />
        <Stat icon={GitCompareArrows} color="orange" value={n(data.library.results)} label="results reported in two or more of the papers" />
        {hyena && <Stat icon={Crown} color="k-claim" value={`${hyena.latest} of ${hyena.reports}`} label={`values ${hyena.papers} other papers report for HyenaDNA match its printed values; most are their own measurements`} />}
      </section>

      <div className="two-col">
        <section className="card card-pad stack">
          <div className="section-title"><h2>Changed between versions</h2></div>
          <p className="muted">Papers with LaTeX tables in two or more arXiv versions, so every number can be compared.</p>
          {(['iclr2024-oral', 'dna'] as Group[]).map((g) => {
            const s = data.by_group[g];
            return <Meter key={g} icon={GROUP[g].icon} color={GROUP[g].color} name={g === 'dna' ? 'DNA language models' : 'ICLR 2024 orals'} a={s.comparable_with_changes} b={s.comparable} />;
          })}
          <Meter icon={ScanSearch} color="k-paper" name="All papers" a={a.comparable_with_changes} b={a.comparable} />
          <p className="muted small">
            {a.with_two_or_more_versions} of {a.papers} papers have two or more versions; {a.papers - a.comparable} could not be compared
            (one version, or a version with no LaTeX tables). {a.papers_with_failing_checks} fail a check on their own arithmetic.
          </p>
        </section>

        <section className="card card-pad stack">
          <div className="section-title">
            <h2>The same result across papers</h2>
            <span style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              <Link to="/census/explore" className="btn"><Waypoints />Explore the census graph</Link>
              <Link to="/across" className="btn"><GitCompareArrows />Across papers</Link>
            </span>
          </div>
          <p className="muted">When a paper reports a method another paper here introduced, its value is compared with every version of that paper.</p>
          <div className="grid-scroll">
            <table className="qgrid">
              <thead><tr><th scope="col">Method</th><th scope="col">Other papers</th><th scope="col">Values</th><th scope="col">Match its paper</th></tr></thead>
              <tbody>
                {data.library.sources.map((s) => (
                  <tr key={s.arxiv}>
                    <td><b>{s.method ?? short(s.title, 4)}</b></td>
                    <td className="mono">{s.papers}</td><td className="mono">{s.reports}</td>
                    <td className="mono">{s.latest + s.earlier}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <b className="small">Pairs that share the most results</b>
          <ul className="pairs">
            {data.library.pairs.slice(0, 5).map((p, i) => (
              <li key={i}><span>{short(p.a, 4)} <span className="muted">and</span> {short(p.b, 4)}</span><span className="mono">{p.shared}</span></li>
            ))}
          </ul>
        </section>
      </div>

      <section className="card card-pad stack">
        <div className="section-title">
          <h2>The {changed.length} papers that changed numbers</h2>
          <span className="chip neutral">most first</span>
        </div>
        <div className="bars" role="list">
          {changed.map((p) => <PaperBar key={p.arxiv} p={p} max={max} inLibrary={lib.has(p.arxiv)} />)}
        </div>
      </section>

      <section className="card card-pad stack">
        <button type="button" className="disclose" aria-expanded={all} onClick={() => setAll(!all)}>
          <h2>All {data.papers.length} papers</h2><ChevronDown className={all ? 'open' : ''} />
        </button>
        {all && (
          <div className="grid-scroll">
            <table className="qgrid">
              <thead><tr>
                <th scope="col">Paper</th><th scope="col">Group</th><th scope="col">Versions</th><th scope="col">Numbers</th>
                <th scope="col">Changed</th><th scope="col">Drafts</th><th scope="col">Checks fail</th><th scope="col">Code</th><th scope="col" />
              </tr></thead>
              <tbody>
                {[...data.papers].sort((x, y) => x.title.localeCompare(y.title)).map((p) => (
                  <tr key={p.arxiv}>
                    <td><a href={`https://arxiv.org/abs/${p.arxiv}`} target="_blank" rel="noreferrer">{short(p.title, 10)}</a></td>
                    <td><span className="chip neutral">{GROUP[p.group]?.name ?? p.group}</span></td>
                    <td className="mono">{p.versions}</td><td className="mono">{n(p.numbers)}</td>
                    <td className="mono">{p.comparable ? p.changed : <span className="faint">–</span>}</td>
                    <td className="mono">{p.drafts || ''}</td><td className="mono">{p.fails || ''}</td>
                    <td>{p.repos ? 'yes' : ''}</td>
                    <td><LibraryLink arxiv={p.arxiv} inLibrary={lib.has(p.arxiv)} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="card card-pad stack">
        <div className="section-title"><h2><Braces size={20} style={{ verticalAlign: -3 }} /> How each count was made</h2></div>
        <p className="muted">Every count is one of these Cypher queries, run on each paper’s Relate store by <code>census/report.py</code>.</p>
        {Object.entries(data.queries).map(([k, q]) => (
          <div key={k} className="stack" style={{ gap: 6 }}>
            <b className="small">{k}</b>
            <pre className="query">{q.split('\n').map((l) => l.trim()).join('\n')}</pre>
          </div>
        ))}
      </section>
    </>
  );
}

function Stat({ icon, color, value, label }: { icon: typeof Dna; color: string; value: string; label: string }) {
  return (
    <div className="card stat still">
      <Tile icon={icon} color={color} />
      <span className="big">{value}</span>
      <p>{label}</p>
    </div>
  );
}

/** One group's share of papers that changed a number: the count written out, and a thin meter. */
function Meter({ icon, color, name, a, b }: { icon: typeof Dna; color: string; name: string; a: number; b: number }) {
  return (
    <div className="meter" title={`${name}: ${a} of ${b} papers (${pct(a, b)})`}>
      <Tile icon={icon} color={color} size="sm" />
      <div className="meter-body">
        <div className="meter-text"><b>{name}</b><span><b>{a}</b> of {b} · {pct(a, b)}</span></div>
        <div className="meter-track" aria-hidden="true"><span style={{ width: pct(a, b) }} /></div>
      </div>
    </div>
  );
}

function PaperBar({ p, max, inLibrary }: { p: Paper; max: number; inLibrary: boolean }) {
  const g = GROUP[p.group];
  return (
    <div className="bar-row" role="listitem">
      <div className="bar-paper">
        <a href={`https://arxiv.org/abs/${p.arxiv}`} target="_blank" rel="noreferrer">{short(p.title, 11)}<ExternalLink size={13} /></a>
        <span className="bar-meta">
          {g && <span className="chip neutral"><g.icon />{g.name}</span>}
          <span className="chip neutral">{p.versions} versions</span>
          {p.drafts > 0 && <span className="chip unverified"><EyeOff />{p.drafts} in drafts</span>}
          {p.fails > 0 && <span className="chip fail"><OctagonX />{p.fails} check{p.fails === 1 ? '' : 's'} fail</span>}
        </span>
      </div>
      <div className="bar-track" title={`${p.changed} of ${n(p.numbers)} printed numbers changed across ${p.versions} versions`}>
        <span style={{ width: `${Math.max(1.5, (100 * p.changed) / max)}%` }} />
        <b>{p.changed}</b>
      </div>
      <LibraryLink arxiv={p.arxiv} inLibrary={inLibrary} />
    </div>
  );
}

function LibraryLink({ arxiv, inLibrary }: { arxiv: string; inLibrary: boolean }) {
  return inLibrary
    ? <Link to={`/papers/${arxiv}`} className="btn ghost small-btn">Open<ArrowRight /></Link>
    : <Link to={`/add?arxiv=${arxiv}`} className="btn ghost small-btn"><Plus />Add</Link>;
}
