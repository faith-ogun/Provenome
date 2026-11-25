import { Fragment, useState } from 'react';
import { useParams } from 'react-router-dom';
import { ExternalLink, GitCompareArrows, Rows3 } from 'lucide-react';
import { useApi, day, type TimelineEvent } from '../api';
import { KindTile, kindInfo } from '../components/kinds';

const KINDS = ['paper', 'code', 'checkpoint', 'issue', 'rebuild'] as const;

export function TimelinePage() {
  const { arxiv } = useParams();
  const { data, error } = useApi<{ events: TimelineEvent[]; versions: { name: string; date: string }[] }>(`/api/papers/${arxiv}/timeline`);
  const [kind, setKind] = useState<(typeof KINDS)[number] | 'all'>('all');
  if (error) return <p className="muted">{error}</p>;
  if (!data) return <p className="muted">Loading…</p>;
  const list = data.events.filter((e) => kind === 'all' || e.kind === kind);
  const vs = data.versions;
  const betweenCount = (a: string, b: string) => data.events.filter((e) => e.kind === 'code' && e.date > a && e.date < b).length;
  return (
    <>
      <div className="page-head">
        <span className="eyebrow">Timeline</span>
        <h1>What happened to this paper, and when</h1>
        <p>Paper versions, commits to the code, checkpoints, issues about its results, and rebuilds, on one line. Anything between two versions is a candidate for why a number moved, never a proven cause.</p>
      </div>
      <div className="filters" role="group" aria-label="Show">
        <button type="button" className="filter" aria-pressed={kind === 'all'} onClick={() => setKind('all')}><Rows3 />Everything<span className="n">{data.events.length}</span></button>
        {KINDS.map((k) => {
          const { icon: Icon, name } = kindInfo(k);
          const n = data.events.filter((e) => e.kind === k).length;
          return n ? <button key={k} type="button" className="filter" aria-pressed={kind === k} onClick={() => setKind(k)}><Icon />{name}s<span className="n">{n}</span></button> : null;
        })}
      </div>
      <section className="tl" aria-label="Timeline">
        {list.map((e, i) => {
          const vi = e.kind === 'paper' ? vs.findIndex((v) => v.name === e.ref) : -1;
          const next = vi >= 0 ? vs[vi + 1] : undefined;
          return (
            <Fragment key={i}>
              <div className="tl-item">
                <span className="when">{day(e.date)}</span>
                <span className="rail"><KindTile kind={e.kind} /></span>
                <div className="card tl-card">
                  <div className="top"><b>{e.title}</b></div>
                  {e.detail && <p>{e.detail}</p>}
                  {e.ref && (
                    <div className="meta">
                      {e.url ? <a className="reflink" href={e.url} target="_blank" rel="noreferrer">{e.ref}<ExternalLink /></a> : <span className="reflink">{e.ref}</span>}
                    </div>
                  )}
                </div>
              </div>
              {next && (kind === 'all' || kind === 'code') && (
                <div className="tl-band"><GitCompareArrows />Between {e.ref} and {next.name}: {betweenCount(e.date, next.date)} commits to the code, none linked to a number by the authors.</div>
              )}
            </Fragment>
          );
        })}
      </section>
    </>
  );
}
