import { Link, useParams } from 'react-router-dom';
import { ArrowRight, ArrowLeftRight, ShieldAlert, GitCommitHorizontal, MessageSquareWarning, FileText, GitBranch, EyeOff } from 'lucide-react';
import { useApi, day, tableName, venue, type NumberDetail, type Overview as OverviewT, type TimelineEvent } from '../api';
import { useAsOf } from '../state';
import { Lineage } from '../components/Lineage';
import { KindTile, Tile } from '../components/kinds';

export function OverviewPage() {
  const { arxiv } = useParams();
  const { at } = useAsOf();
  const { data: o, error } = useApi<OverviewT>(`/api/papers/${arxiv}`);
  const head = useApi<NumberDetail>(o?.headline ? `/api/papers/${arxiv}/numbers/${o.headline.slug}` : null);
  const tl = useApi<{ events: TimelineEvent[] }>(`/api/papers/${arxiv}/timeline`);
  if (error) return <p className="muted">{error}</p>;
  if (!o) return <p className="muted">Loading…</p>;
  const c = o.counts;
  const first = o.versions[0], last = o.versions[o.versions.length - 1];
  const stats = [
    { big: c.changed, text: `numbers changed across ${o.versions.length} versions`, to: `numbers?show=changed`, icon: ArrowLeftRight, color: 'moved', go: 'See them' },
    { big: c.checks.fail ?? 0, text: 'checks fail on the paper’s own numbers', sub: c.checks.warn ? `and ${c.checks.warn} worth a look` : '', to: 'checks', icon: ShieldAlert, color: 'fail', go: 'See the checks' },
    { big: c.commits_between, text: `commits to the code between ${first.name} and ${last.name}`, to: 'timeline', icon: GitCommitHorizontal, color: 'unverified', go: 'See the timeline' },
    { big: c.reproduce, text: 'issues from people trying to reproduce it', to: 'timeline', icon: MessageSquareWarning, color: 'ok', go: 'See the issues' },
  ];
  // One of each kind of event, so the list tells the story: versions, the first checkpoint, issues about reproducing, rebuilds.
  const ev = tl.data?.events ?? [];
  const key = [
    ...ev.filter((e) => e.kind === 'paper'),
    ...ev.filter((e) => e.kind === 'checkpoint').slice(0, 1),
    ...ev.filter((e) => e.kind === 'issue' && e.detail.startsWith('About')).slice(0, 3),
    ...ev.filter((e) => e.kind === 'rebuild').slice(0, 2),
  ].sort((a, b) => (a.date ?? '').localeCompare(b.date ?? ''));
  const claimsByTable = new Map<string, typeof o.claims>();
  o.claims.forEach((cl) => {
    const k = cl.table_key ?? cl.claim.phrase;
    claimsByTable.set(k, [...(claimsByTable.get(k) ?? []), cl]);
  });

  return (
    <>
      <section className="card hero">
        <div>
          <span className="eyebrow">{venue(o.paper.comments) || o.paper.categories.join(' · ')}</span>
          <h1>{o.paper.title}</h1>
          <p className="authors">{o.paper.authors.slice(0, 3).join(', ')}{o.paper.authors.length > 3 ? ` and ${o.paper.authors.length - 3} others` : ''}</p>
          <p className="summary">
            {o.versions.length} version{o.versions.length === 1 ? '' : 's'} on arXiv, {day(first.date)}{o.versions.length > 1 ? ` to ${day(last.date)}` : ''}.
            {' '}{c.tables} tables and {c.numbers} numbers read from the LaTeX source{c.drafted ? `, ${c.drafted} of them with a hidden draft value` : ''}.
          </p>
          <div className="links">
            <a className="btn" href={`https://arxiv.org/abs/${o.paper.arxiv}`} target="_blank" rel="noreferrer"><FileText />arXiv {o.paper.arxiv}</a>
            {o.repo && <a className="btn" href={o.repo.url} target="_blank" rel="noreferrer"><GitBranch />{o.repo.name}</a>}
          </div>
        </div>
        <div className="hero-art"><img src="/brand/mark.png" alt="The Provenome gnome, checking a results sheet" /></div>
      </section>

      <section className="stats" aria-label="At a glance">
        {stats.map((s) => (
          <Link key={s.text} to={s.to} className="card stat">
            <Tile icon={s.icon} color={s.color} />
            <span className="big">{s.big}</span>
            <p>{s.text}{s.sub ? <><br /><span className="small">{s.sub}</span></> : null}</p>
            <span className="go">{s.go}<ArrowRight /></span>
          </Link>
        ))}
      </section>

      {o.headline && head.data && (
        <section className="card story">
          <div className="story-head">
            <div>
              <span className="eyebrow">The number with the most to tell</span>
              <h2>{o.headline.row} · {o.headline.column}, {tableName({ number: o.headline.table, caption: '' })}</h2>
              <p>
                {head.data.drafts.length ? <><EyeOff size={16} style={{ verticalAlign: -2 }} /> The LaTeX source hides a draft value. </> : null}
                {head.data.checks.filter((x) => x.severity === 'fail').map((x) => x.title).join('. ')}
              </p>
            </div>
            <Link to={`numbers/${o.headline.slug}`} className="btn primary">Open its history<ArrowRight /></Link>
          </div>
          <Lineage d={head.data} versions={o.versions} at={at} />
        </section>
      )}

      <div className="two-col">
        <section className="card card-pad">
          <div className="section-title"><h2>What happened, in order</h2><Link to="timeline" className="btn ghost">Full timeline<ArrowRight /></Link></div>
          <div className="mini-time">
            {key.map((e, i) => (
              <div className="mini-row" key={i}>
                <span className="d">{day(e.date)}</span>
                <KindTile kind={e.kind} size="sm" />
                <div><b>{e.title}</b><span>{e.detail}</span></div>
              </div>
            ))}
          </div>
        </section>

        <section className="card card-pad">
          <div className="section-title"><h2>What the abstract claims</h2></div>
          {o.claims.length === 0 && <p className="muted">No claim in the abstract can be tested against a table.</p>}
          <div className="stack">
            {[...claimsByTable.entries()].map(([k, cls]) => (
              <div key={k} className="lin-card claim-card">
                <span className="who"><KindTile kind="claim" size="sm" />{cls[0].table ? `Cites Table ${cls[0].table}` : 'Claim'}</span>
                {cls.map((cl) => {
                  const fail = cl.checks.some((x) => x.severity === 'fail');
                  const stale = cl.version !== last.name && cls.some((x) => x.version === last.name);
                  return (
                    <div key={cl.claim.id} className="claim-line">
                      <span className={`chip ${fail ? 'fail' : stale ? 'neutral' : 'brand'}`}>{cl.version}</span>
                      <span className={stale ? 'struck' : ''}>“{cl.claim.phrase}”</span>
                      {fail && <span className="chip fail">its table disagrees</span>}
                    </div>
                  );
                })}
              </div>
            ))}
          </div>
        </section>
      </div>
    </>
  );
}
