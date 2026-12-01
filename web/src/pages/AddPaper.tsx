import { useEffect, useState, type FormEvent } from 'react';
import { useNavigate, useSearchParams, Link } from 'react-router-dom';
import { Search, CircleCheck, LoaderCircle, Circle, CircleSlash, OctagonX, ArrowRight } from 'lucide-react';
import { addPaper, getJSON, type Job } from '../api';

export function AddPaperBox({ autoFocus }: { autoFocus?: boolean }) {
  const [text, setText] = useState('');
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const nav = useNavigate();
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!text.trim()) { setErr('Paste an arXiv id or link first, for example 2306.15794.'); return; }
    setBusy(true);
    try {
      const job = await addPaper(text.trim());
      nav(`/add?job=${job.id}`);
    } catch (x) {
      setErr(String((x as Error).message));
    } finally {
      setBusy(false);
    }
  };
  return (
    <form className="addbox" onSubmit={submit}>
      <label htmlFor="arxiv-input" className="sr-only">arXiv id or link</label>
      <Search size={20} />
      <input id="arxiv-input" value={text} autoFocus={autoFocus} placeholder="arXiv id or link, e.g. 2306.15794"
        onChange={(e) => { setText(e.target.value); setErr(null); }} />
      <button className="btn primary" type="submit" disabled={busy}>Add paper<ArrowRight /></button>
      {err && <p className="form-error" role="alert">{err}</p>}
    </form>
  );
}

const ICON = { done: CircleCheck, running: LoaderCircle, waiting: Circle, skipped: CircleSlash, failed: OctagonX } as const;

export function AddPaperPage() {
  const [sp] = useSearchParams();
  const id = sp.get('job');
  const start = sp.get('arxiv');
  const [job, setJob] = useState<Job | null>(null);
  const nav = useNavigate();
  // A link such as /add?arxiv=2306.15794 (the Census page's "Add") starts reading that paper at once.
  useEffect(() => {
    if (!start || id) return;
    addPaper(start).then((j) => nav(`/add?job=${j.id}`, { replace: true })).catch(() => undefined);
  }, [start, id]);
  useEffect(() => {
    if (!id) return;
    let stop = false;
    // Each poll waits until a stage moves (up to 25 seconds), so the page updates at once and, on Cloud Run, an
    // open request keeps the server's CPU on for the reading going on in the background.
    let since = -1;
    const tick = async () => {
      try {
        const j = await getJSON<Job>(`/api/jobs/${id}?since=${since}&wait=25`);
        if (stop) return;
        setJob(j);
        since = j.v ?? since;
        if (j.status === 'running') setTimeout(tick, 50);
      } catch { if (!stop) setTimeout(tick, 1500); }
    };
    tick();
    return () => { stop = true; };
  }, [id]);
  useEffect(() => {
    if (job?.status === 'done') {
      const t = setTimeout(() => nav(`/papers/${job.arxiv}`), 1400);
      return () => clearTimeout(t);
    }
  }, [job?.status]);

  if (!id) {
    return (
      <>
        <div className="page-head">
          <span className="eyebrow">Add a paper</span>
          <h1>Which paper should Provenome read?</h1>
          <p>Any arXiv paper works. Papers with several versions and public code show the most. Reading one takes from a few seconds to a few minutes, mostly spent downloading.</p>
        </div>
        <section className="card card-pad"><AddPaperBox autoFocus /></section>
      </>
    );
  }
  return (
    <>
      <div className="page-head">
        <span className="eyebrow">Adding arXiv {job?.arxiv ?? ''}</span>
        <h1>{job?.status === 'done' ? 'Done. Opening the paper…' : job?.status === 'failed' ? 'That did not work' : 'Reading the paper'}</h1>
        {job?.error && <p className="form-error">{job.error}</p>}
      </div>
      <section className="card stages">
        {job?.stages.map((st) => {
          const Icon = ICON[st.status as keyof typeof ICON] ?? Circle;
          return (
            <div key={st.key} className={`stage-row ${st.status}`}>
              <Icon size={22} className={st.status === 'running' ? 'spin' : ''} />
              <div><b>{st.label}</b>{st.detail && <span>{st.detail}</span>}</div>
            </div>
          );
        })}
      </section>
      {job?.status === 'done' && <Link className="btn primary" to={`/papers/${job.arxiv}`}>Open the paper<ArrowRight /></Link>}
    </>
  );
}
