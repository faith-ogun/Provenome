import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { X, Route, Laptop, Braces, TriangleAlert, CircleCheck, CircleHelp, ExternalLink, OctagonX, Share2, TerminalSquare, Library, MessageSquareQuote } from 'lucide-react';
import { day, fmt, shortName, tableName, useApi, type Asked, type Elsewhere, type NumberDetail, type Version } from '../api';
import { useAsOf } from '../state';
import { KindTile, type Kind } from './kinds';
import { Lineage } from './Lineage';
import { ChartLegend, RebuildChart } from './RebuildChart';
import { GraphView } from './GraphView';

type Tab = 'story' | 'graph' | 'rebuild' | 'query';
type Step = { kind: Kind; label: string; title: string; body?: string; mono?: string; verified: boolean; href?: string; extra?: JSX.Element };

export function NumberPanel({ arxiv, slug, versions, onClose }: { arxiv: string; slug: string; versions: Version[]; onClose: () => void }) {
  const { at } = useAsOf();
  const { data: d, error } = useApi<NumberDetail>(`/api/papers/${arxiv}/numbers/${slug}`);
  const [tab, setTab] = useState<Tab>('story');
  const tabsRef = useRef<HTMLDivElement>(null);
  useEffect(() => setTab('story'), [slug]);
  // Opening a tab brings the tabs to the top of the panel, so what the tab shows is in view.
  const open = (id: Tab) => {
    setTab(id);
    const el = tabsRef.current, box = el?.closest('.inspector');
    if (el && box) box.scrollTo({ top: el.offsetTop - 8, behavior: 'smooth' });
  };
  if (error) return <aside className="card inspector"><div className="empty"><b>Could not load this number</b><p>{error}</p></div></aside>;
  if (!d) return <aside className="card inspector"><div className="empty"><p>Loading…</p></div></aside>;

  const steps = story(d, at, versions);
  const rb = d.rebuild?.rebuild;
  const fails = d.checks.filter((c) => c.severity === 'fail');
  const TABS: { id: Tab; label: string; icon: typeof Route; show: boolean }[] = [
    { id: 'story', label: 'Where it came from', icon: Route, show: true },
    { id: 'graph', label: 'Graph', icon: Share2, show: true },
    { id: 'rebuild', label: 'Rebuild', icon: Laptop, show: !!rb },
    { id: 'query', label: 'Query', icon: Braces, show: true },
  ];
  return (
    <aside className="card inspector" aria-label={`History of ${d.number.row}, ${d.number.column}`}>
      <div className="insp-head">
        <div>
          <span className="chip neutral">{tableName(d.table)} · {d.number.column}</span>
          <h2>{d.number.row}</h2>
        </div>
        <button className="btn ghost" type="button" onClick={onClose} aria-label="Close"><X /></button>
      </div>
      <div className="insp-body">
        <Lineage d={d} versions={versions} at={at} compact />
        {rb && (
          <div className="lin-card laptop row-card">
            <Laptop size={26} color="var(--orange)" />
            <div>
              <span className="who">Rebuilt on a laptop, {day(rb.date)}</span>
              <b>{fmt(Math.round(rb.final * 10) / 10)} at the last epoch · {fmt(Math.round(rb.best * 10) / 10)} at the best</b>
            </div>
          </div>
        )}
        {d.elsewhere.length > 0 && <ElsewhereCard rows={d.elsewhere} />}
        {d.asked?.length > 0 && <AskedCard rows={d.asked} arxiv={arxiv} />}
        {fails.map((c) => (
          <Link key={c.id} to={`/papers/${arxiv}/checks`} className="flag"><OctagonX />{c.title}</Link>
        ))}
        {d.checks.filter((c) => c.severity === 'warn' && c.kind !== 'changed').slice(0, 2).map((c) => (
          <Link key={c.id} to={`/papers/${arxiv}/checks`} className="flag warn"><TriangleAlert />{c.title}</Link>
        ))}

        <div className="tabs" role="tablist" ref={tabsRef}>
          {TABS.filter((x) => x.show).map(({ id, label, icon: Icon }) => (
            <button key={id} type="button" role="tab" aria-selected={tab === id} onClick={() => open(id)}><Icon />{label}</button>
          ))}
        </div>

        {tab === 'story' && (
          <div className="steps">
            {steps.map((s, i) => (
              <div className="step" key={i}>
                <KindTile kind={s.kind} size="sm" />
                <div>
                  <div className="lab">
                    <span>{s.label}</span>
                    {s.verified ? <span className="verify yes"><CircleCheck />Verified</span> : <span className="verify no"><CircleHelp />Unverified</span>}
                  </div>
                  <b>{s.href ? <a href={s.href} target="_blank" rel="noreferrer">{s.title} <ExternalLink size={14} /></a> : s.title}</b>
                  {s.body && <p>{s.body}</p>}
                  {s.mono && <code>{s.mono}</code>}
                  {s.extra}
                </div>
              </div>
            ))}
          </div>
        )}

        {tab === 'graph' && <GraphView arxiv={arxiv} slug={slug} title={d.number.row} />}

        {tab === 'rebuild' && rb && (
          <div className="stack">
            <p>{rb.settings}</p>
            <RebuildChart compact seeds={rb.seeds} refs={d.values.filter((v) => v.value != null).map((v, i, arr) => ({
              label: `${v.version} printed ${v.text || fmt(v.value)}`, value: v.value!, color: i === arr.length - 1 ? 'var(--navy)' : 'var(--faint)' }))} />
            <ChartLegend />
            <p className="muted">{rb.machine}. Source: {rb.source}.</p>
          </div>
        )}

        {tab === 'query' && (
          <div className="stack">
            <p className="muted">The Cypher this panel ran on the paper’s Relate store, in order.</p>
            {d.cypher.map((q, i) => (
              <div key={i} className="query-block">
                <pre className="query">{q}</pre>
                <Link className="btn ghost small-btn" to={`/papers/${arxiv}/explore?q=${encodeURIComponent(q)}`}><TerminalSquare />Run in Explore</Link>
              </div>
            ))}
          </div>
        )}
      </div>
    </aside>
  );
}

/** Turn the API's answer into the chain shown in "Where it came from". */
function story(d: NumberDetail, at: string | null, versions: Version[]): Step[] {
  const s: Step[] = [];
  const atIdx = versions.findIndex((v) => v.name === at);
  const visible = (v: string) => atIdx < 0 || versions.findIndex((x) => x.name === v) <= atIdx;
  for (const c of d.claims.filter((c) => visible(c.version))) {
    s.push({ kind: 'claim', label: `Supports · ${c.version} abstract`, title: `“${c.phrase}”`, body: c.text, verified: true });
  }
  const appear = d.appears.filter((a) => visible(a.version)).slice(-1)[0];
  if (appear) {
    s.push({ kind: 'paper', label: `Printed in ${appear.version}`, title: `${appear.number ? `Table ${appear.number}` : 'A table'}`,
      body: appear.caption, mono: appear.file, verified: true });
  }
  for (const dr of d.drafts.filter((x) => visible(x.version))) {
    const printed = d.values.find((v) => v.version === dr.version);
    s.push({ kind: 'draft', label: `Hidden in the ${dr.version} source`, title: `A commented-out draft reads ${dr.text || fmt(dr.value)}`,
      body: printed ? `Never printed. The printed ${dr.version} value is ${printed.text || fmt(printed.value)}.` : 'Never printed.',
      mono: dr.file, verified: true });
  }
  for (const c of d.checks.filter((c) => visible(c.version) && c.kind !== 'changed')) {
    s.push({ kind: 'check', label: `Check · ${c.version}`, title: c.title, body: c.detail, verified: true });
  }
  if (d.window && visible(d.window[2])) {
    const [a, , b] = d.window;
    s.push({ kind: 'code', label: `Between ${a} and ${b}`, verified: true,
      title: d.commits.length ? `${d.commits.length} commit${d.commits.length === 1 ? '' : 's'} to the code` : 'No commits to the code',
      body: d.commits.length ? 'Candidates for why the number moved, never proven causes.' : 'The code did not change between these versions.',
      extra: d.commits.length ? (
        <ul className="mini-list">
          {d.commits.slice(0, 6).map((c) => (
            <li key={c.sha}>
              <a href={`${d.repo}/commit/${c.sha}`} target="_blank" rel="noreferrer"><code>{c.short}</code></a>
              <span>{day(c.date)} · {c.message}</span>
            </li>
          ))}
          {d.commits.length > 6 && <li><span>and {d.commits.length - 6} more on the Timeline</span></li>}
        </ul>
      ) : undefined });
    if (d.revisions.length) {
      s.push({ kind: 'checkpoint', label: `Between ${a} and ${b}`, verified: true,
        title: `${d.revisions.length} checkpoint revision${d.revisions.length === 1 ? '' : 's'} on Hugging Face`,
        body: d.revisions.slice(0, 4).map((r) => `${r.checkpoint}, ${day(r.date)}: ${r.title}`).join('. ') });
    }
    s.push({ kind: 'why', label: 'Why it moved', title: 'Not stated by the authors', verified: false,
      body: d.drafts.length ? 'The hidden draft above is the strongest clue in the paper’s own files.' : 'The candidates above are what changed in the same window.' });
  }
  for (const n of d.notes) {
    s.push({ kind: 'note', label: n.author, title: n.title, body: n.text, mono: n.source, verified: n.verified });
  }
  for (const i of d.issues.slice(0, 4)) {
    s.push({ kind: 'issue', label: `Issue · ${day(i.created)}`, title: `#${i.number} ${i.title}`, href: i.url, verified: true,
      body: `${i.reproduce ? 'About reproducing results. ' : ''}${i.how === 'names Table' ? '' : `Linked because it ${i.how}.`} ${i.state === 'open' ? 'Still open.' : 'Closed.'}` });
  }
  if (d.checkpoints.length && !d.window) {
    const k = d.checkpoints[0];
    s.push({ kind: 'checkpoint', label: 'Checkpoints linked from the code', title: k.id, href: `https://huggingface.co/${k.id}`, verified: true,
      body: `Published ${day(k.created)}, ${k.revisions} revisions${d.checkpoints.length > 1 ? `, and ${d.checkpoints.length - 1} more checkpoints` : ''}.` });
  }
  return s;
}

/** The same result in other papers of the library, each compared with the paper that introduced the method. */
function ElsewhereCard({ rows }: { rows: Elsewhere[] }) {
  return (
    <div className="lin-card elsewhere">
      <div className="else-head"><Library size={22} color="var(--k-data)" /><b>Also in {rows.length === 1 ? 'one other paper' : `${rows.length} other papers`}</b></div>
      {rows.map((r) => {
        const last = r.values[r.values.length - 1];
        const mine = (last * r.scale) / r.my_scale;
        const [tone, text] = verdictText(r);
        return (
          <Link key={r.arxiv + r.slug} to={`/papers/${r.arxiv}/numbers/${r.slug}`} className="else-row">
            <span className="else-paper">{shortName({ method: r.method, title: r.title })}<span className="muted small"> · {r.table ? `Table ${r.table}` : 'a table'}</span></span>
            <span className="else-val">{fmt(last)}{r.scale !== r.my_scale && <span className="muted small"> ({fmt(Math.round(mine * 100) / 100)})</span>}</span>
            <span className={`chip ${tone}`}>{text}</span>
          </Link>
        );
      })}
    </div>
  );
}

/** Answers from Ask whose queries read this number: the ledger store links each answer to what it read. */
function AskedCard({ rows, arxiv }: { rows: Asked[]; arxiv: string }) {
  return (
    <div className="lin-card elsewhere">
      <div className="else-head"><MessageSquareQuote size={22} color="var(--k-claim)" /><b>Read by {rows.length === 1 ? 'one answer' : `${rows.length} answers`} from Ask</b></div>
      {rows.slice(0, 5).map((r, i) => (
        <Link key={i} to={`/papers/${r.arxiv}/ask`} className="else-row asked-row">
          <span className="else-paper">{r.question}</span>
          <span className="muted small">{r.arxiv !== arxiv && r.paper ? `Asked of ${r.paper} · ` : ''}{r.model} · {day(r.asked)}{r.saved ? '' : ' · asked on this machine'}</span>
        </Link>
      ))}
      {rows.length > 5 && <Link to="/ledger" className="muted small more-link">and {rows.length - 5} more in the ledger</Link>}
    </div>
  );
}

function verdictText(r: Elsewhere): [string, string] {
  if (r.they_match_us === 'latest') return ['ok', 'Quotes this paper’s latest value'];
  if (r.they_match_us === 'earlier') return ['moved', `Quotes this paper’s ${r.they_match_version}, since changed`];
  if (r.they_match_us === 'different') return ['neutral', 'A value of its own'];
  if (r.we_match_them === 'latest') return ['ok', 'Matches its source’s latest value'];
  if (r.we_match_them === 'earlier') return ['moved', `Matches its source’s ${r.we_match_version}, since changed`];
  if (r.we_match_them === 'different') return ['neutral', 'Differs from its source'];
  return ['neutral', 'The same result'];
}
