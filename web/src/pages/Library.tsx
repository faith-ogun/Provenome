import { Link } from 'react-router-dom';
import { ArrowRight, ArrowLeftRight, ShieldAlert, Layers } from 'lucide-react';
import { useApi, day, venue, type PaperSummary } from '../api';
import { AddPaperBox } from './AddPaper';

export function LibraryPage() {
  const { data, error } = useApi<{ papers: PaperSummary[] }>('/api/papers');
  return (
    <>
      <section className="card welcome">
        <div>
          <span className="eyebrow">Provenome</span>
          <h1>Every number in a paper has a history</h1>
          <p>Paste an arXiv paper. Provenome reads every version’s LaTeX source, its code, its issues and its checkpoints, and shows how each number in its tables came to be, what changed it, and what does not add up.</p>
          <AddPaperBox />
        </div>
        <img src="/brand/mark.png" alt="" className="welcome-art" />
      </section>

      <div className="section-title"><h2>Library</h2><span className="muted">{data ? `${data.papers.length} papers` : ''}</span></div>
      {error && <p className="muted">The API is not running. Start it with <code>python -m provenome serve</code>.</p>}
      <section className="paper-grid">
        {data?.papers.map((p) => (
          <Link key={p.arxiv} to={`/papers/${p.arxiv}`} className="card paper-card">
            <span className="eyebrow">arXiv {p.arxiv}{venue(p.comments) ? ` · ${venue(p.comments)}` : ''}</span>
            <b>{p.title}</b>
            <div className="paper-stats">
              <span><Layers size={16} />{p.versions} versions</span>
              <span className={p.changed ? 'warn' : ''}><ArrowLeftRight size={16} />{p.changed} numbers changed</span>
              <span className={p.fails ? 'fail' : ''}><ShieldAlert size={16} />{p.fails} checks fail</span>
            </div>
            <span className="go">Open <ArrowRight size={16} /><span className="muted small">added {day(p.ingested)}</span></span>
          </Link>
        ))}
      </section>
    </>
  );
}
