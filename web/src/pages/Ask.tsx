import { useState, type FormEvent } from 'react';
import { Link, useParams } from 'react-router-dom';
import { getJSON, useApi, type ReadNumber } from '../api';
import { Sparkles, ArrowRight, Braces, KeyRound, LoaderCircle, History, ChevronDown, Hash, Waypoints } from 'lucide-react';
import type { ReactNode } from 'react';

type Answer = { answer?: string; error?: string; queries: string[]; model?: string; asked?: string; read?: ReadNumber[] };
type AskJob = { id: string; status: 'running' | 'done' | 'failed'; v: number; result?: Answer; error?: string };
type Saved = { question: string; answer: string; queries: string[]; model: string | null; asked: string; local: boolean; read?: ReadNumber[] };

const SUGGESTED = [
  'Which numbers changed between the first and last version, and by how much?',
  'Which claims in the abstract does the paper’s own table contradict?',
  'What changed in the code between the versions, and which of those changes could touch the scoring?',
  'Which issues report trouble reproducing a table, and are they answered?',
  'Is there a draft value hidden in the LaTeX source that differs from the printed one?',
];

export function AskPage() {
  const { arxiv } = useParams();
  const route = useApi<{ route: string | null; name: string }>('/api/model');
  const saved = useApi<{ answers: Saved[] }>(`/api/papers/${arxiv}/answers`);
  const [q, setQ] = useState('');
  const [busy, setBusy] = useState(false);
  const [a, setA] = useState<Answer | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const go = async (question: string) => {
    if (!question.trim()) { setErr('Type a question first.'); return; }
    setQ(question); setA(null); setErr(null);
    // With no model here, a question answered before shows that answer, with the Cypher it ran.
    const before = saved.data?.answers.find((x) => x.question === question);
    if (route.data && !route.data.route && before) { setA({ ...before, model: before.model ?? undefined }); return; }
    setBusy(true);
    try {
      // The answer is worked out in the background and followed in steps of up to 25 seconds, so a long answer
      // never meets a proxy's time limit (Firebase Hosting cuts requests at 60 seconds).
      const r = await fetch(`/api/papers/${arxiv}/asks`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ question }) });
      if (!r.ok) { setErr((await r.json().catch(() => null))?.detail ?? `${r.status} ${r.statusText}`); return; }
      let job: AskJob = await r.json();
      let misses = 0;
      while (job.status === 'running') {
        try {
          job = await getJSON<AskJob>(`/api/asks/${job.id}?since=${job.v}&wait=25`);
          misses = 0;
        } catch (e) {
          if (++misses > 5) throw e;
          await new Promise((ok) => setTimeout(ok, 2000));
        }
      }
      setA(job.status === 'done' && job.result ? job.result : { error: job.error ?? 'The answer failed.', queries: [] });
      saved.reload();
    } catch (e) {
      setErr(String((e as Error).message));
    } finally {
      setBusy(false);
    }
  };
  const submit = (e: FormEvent) => { e.preventDefault(); go(q); };
  return (
    <>
      <div className="page-head">
        <span className="eyebrow">Ask</span>
        <h1>Ask this paper anything</h1>
        <p>A language model answers by querying the paper’s Relate store with read-only Cypher. Every query it ran is shown under the answer, so you can check it, with the numbers those queries read. Each answer is kept in <Link to="/ledger">the ledger</Link>, a Relate store of every answer, its queries and the numbers they read.</p>
        {route.data && <p className="small muted">{route.data.route ? `Answering with ${route.data.name}.` : 'No model is set up, so Ask is off. Everything else works without one.'}</p>}
      </div>
      <form className="addbox ask" onSubmit={submit}>
        <label htmlFor="ask-input" className="sr-only">Your question</label>
        <Sparkles size={20} />
        <input id="ask-input" value={q} placeholder="Ask about any number, version, commit or issue" onChange={(e) => { setQ(e.target.value); setErr(null); }} />
        <button className="btn primary" type="submit" disabled={busy}>{busy ? <LoaderCircle className="spin" /> : <ArrowRight />}Ask</button>
        {err && <p className="form-error" role="alert">{err}</p>}
      </form>
      <div className="filters">
        {SUGGESTED.map((s) => <button key={s} type="button" className="filter" onClick={() => go(s)} disabled={busy}>{s}</button>)}
      </div>
      {busy && <section className="card card-pad"><p className="muted"><LoaderCircle className="spin" size={18} style={{ verticalAlign: -3 }} /> Querying the store. This can take up to a minute.</p></section>}
      {a?.error && (
        <section className="card card-pad answer-card">
          <div className="section-title"><h2><KeyRound size={20} style={{ verticalAlign: -3 }} /> The model could not answer</h2></div>
          <p>{a.error}</p>
          <p className="muted">Everything else in Provenome works without a model. To ask in your own words, put a Gemini key in <code>.env</code> (copy <code>.env.example</code>): <code>GEMINI_API_KEY</code> from Google AI Studio, or <code>PROVENOME_GCP_PROJECT</code> for your Google Cloud project, then run <code>./run.sh</code> again.</p>
        </section>
      )}
      {a?.answer && (
        <section className="card card-pad answer-card">
          <Folded long={a.answer.length > 900}><div className="answer-text"><Formatted text={a.answer} /></div></Folded>
          <p className="muted small">{a.queries.length} quer{a.queries.length === 1 ? 'y' : 'ies'} on the store · {a.model}{a.asked ? ` · answered ${a.asked}` : ''}</p>
          {a.read && a.read.length > 0 && <ReadNumbers read={a.read} />}
        </section>
      )}
      {a && a.queries.length > 0 && <section className="card card-pad"><Queries queries={a.queries} /></section>}
      {saved.data && saved.data.answers.length > 0 && (
        <section className="card card-pad stack">
          <div className="section-title"><h2><History size={20} style={{ verticalAlign: -3 }} /> Answered before</h2>
            <span className="chip neutral">{saved.data.answers.length}</span></div>
          {saved.data.answers.map((x, i) => <SavedAnswer key={i} x={x} />)}
        </section>
      )}
    </>
  );
}

function SavedAnswer({ x }: { x: Saved }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="saved">
      <button type="button" className="disclose" aria-expanded={open} onClick={() => setOpen(!open)}>
        <span className="saved-q"><b>{x.question}</b>
          <span className="muted small">{x.model ?? 'model'} · {x.asked} · {x.queries.length} quer{x.queries.length === 1 ? 'y' : 'ies'}{x.local ? ' · asked on this machine' : ''}</span></span>
        <ChevronDown className={open ? 'open' : ''} />
      </button>
      {open && (
        <div className="stack saved-body">
          <Folded long={x.answer.length > 900}><div className="answer-text"><Formatted text={x.answer} /></div></Folded>
          {x.read && x.read.length > 0 && <ReadNumbers read={x.read} />}
          {x.queries.length > 0 && <Queries queries={x.queries} />}
        </div>
      )}
    </div>
  );
}

/** The numbers an answer's queries read, each linked to its history; numbers that changed between versions are marked. */
function ReadNumbers({ read }: { read: ReadNumber[] }) {
  const [all, setAll] = useState(false);
  const changed = read.filter((r) => r.changed).length;
  const shown = all ? read : [...read.filter((r) => r.changed), ...read.filter((r) => !r.changed)].slice(0, 12);
  return (
    <div className="read-numbers">
      <p className="small"><Hash size={16} style={{ verticalAlign: -3 }} /> <b>Its queries read {read.length} number{read.length === 1 ? '' : 's'}</b>
        {changed > 0 && <span className="muted">, {changed} of which changed between versions</span>}
        <span className="muted"> · <Link to="/ledger"><Waypoints size={15} style={{ verticalAlign: -2 }} /> in the ledger</Link></span></p>
      <div className="read-chips">
        {shown.map((r) => (
          <Link key={r.arxiv + r.id} to={`/papers/${r.arxiv}/numbers/${r.slug}`} className={`read-chip${r.changed ? ' moved' : ''}`}>
            <span className="muted">{r.table ? `Table ${r.table}` : 'Table'}</span> {r.row} <span className="muted">·</span> {r.column}
          </Link>
        ))}
        {read.length > shown.length && <button type="button" className="read-chip more" onClick={() => setAll(true)}>All {read.length}</button>}
      </div>
    </div>
  );
}

/** Bold, inline code and bullet lists from the model's Markdown, built as React nodes (no raw HTML). */
function inline(text: string) {
  return text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).filter(Boolean).map((part, i) =>
    part.startsWith('**') ? <b key={i}>{part.slice(2, -2)}</b> : part.startsWith('`') ? <code key={i}>{part.slice(1, -1)}</code> : part);
}

/** A long answer shows its first part; the rest opens on request. */
function Folded({ long, children }: { long: boolean; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  if (!long) return <>{children}</>;
  return (
    <div className={`folded${open ? ' open' : ''}`}>
      <div className="folded-body">{children}</div>
      <button type="button" className="btn ghost small-btn fold-btn" aria-expanded={open} onClick={() => setOpen(!open)}>
        <ChevronDown className={open ? 'open' : ''} size={18} />{open ? 'Show less' : 'Show the whole answer'}
      </button>
    </div>
  );
}

/** The Cypher behind an answer: one line saying how many queries, opening to the queries themselves. */
function Queries({ queries }: { queries: string[] }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="queries">
      <button type="button" className="disclose" aria-expanded={open} onClick={() => setOpen(!open)}>
        <span className="queries-head"><Braces size={20} /><b>The {queries.length} Cypher quer{queries.length === 1 ? 'y' : 'ies'} it ran</b>
          <span className="muted small">read-only, on the paper's Relate store</span></span>
        <ChevronDown className={open ? 'open' : ''} />
      </button>
      {open && <div className="stack queries-body">{queries.map((x, i) => <pre key={i} className="query">{x}</pre>)}</div>}
    </div>
  );
}

/* A change the model wrote as "Enhancer 55.0 in v1, 58.0 in v2 (+3.0)" becomes a chip: the old value struck through, the
   new one in bold, and the difference. A line made only of such changes is drawn as a row of chips instead of prose. */
const CHANGE = /([A-Za-z0-9][^;:\n*]*?)(?::\s*|\s+)(-?\d+(?:\.\d+)?)\s+in\s+(v\d+),\s*(-?\d+(?:\.\d+)?)\s+in\s+(v\d+)(?:\s*\(([+−-]?\d+(?:\.\d+)?)\))?/g;
type Change = { label: string; a: string; va: string; b: string; vb: string; d: string };

function changes(line: string): { head: string; items: Change[] } | null {
  const items: Change[] = [];
  let first = -1;
  let rest = line;
  for (const m of line.matchAll(CHANGE)) {
    if (first < 0) first = m.index ?? 0;
    const dec = Math.max((m[2].split('.')[1] ?? '').length, (m[4].split('.')[1] ?? '').length);
    const diff = Number(m[4]) - Number(m[2]);
    const d = m[6] ? m[6].replace('−', '-') : `${diff >= 0 ? '+' : ''}${diff.toFixed(dec)}`;
    items.push({ label: m[1].replace(/^(and|or)\s+/i, '').trim(), a: m[2], va: m[3], b: m[4], vb: m[5], d });
    rest = rest.replace(m[0], '');
  }
  if (!items.length) return null;
  const head = line.slice(0, first);
  // only when little else is left: separators, a heading before the first change, a closing note in brackets
  const leftover = rest.slice(head.length).replace(/[;,.\s]|\band\b/g, '');
  return leftover.length <= 12 ? { head, items } : null;
}

function Chips({ items }: { items: Change[] }) {
  return (
    <div className="diffs">
      {items.map((c, i) => {
        const up = !c.d.startsWith('-');
        return (
          <span className="diff" key={i} title={`${c.label}: ${c.a} in ${c.va}, ${c.b} in ${c.vb}`}>
            <span className="lab">{c.label}</span>
            <s>{c.a}</s><span className="arrow" aria-hidden="true">→</span><b>{c.b}</b>
            <span className={`d ${up ? 'up' : 'down'}`}>{c.d}</span>
          </span>
        );
      })}
    </div>
  );
}

function Formatted({ text }: { text: string }) {
  const blocks: JSX.Element[] = [];
  let items: string[] = [];
  let run: Change[] = [];
  const flushRun = () => { if (run.length) { blocks.push(<Chips key={blocks.length} items={run} />); run = []; } };
  const flush = () => { if (items.length) { blocks.push(<ul key={blocks.length}>{items.map((t, i) => <li key={i}>{inline(t)}</li>)}</ul>); items = []; } };
  for (const line of text.split('\n')) {
    const m = line.match(/^\s*[-*•]\s+(.*)$/);
    const body = m ? m[1] : line;
    const ch = body.trim() ? changes(body) : null;
    if (ch) {
      flush();
      if (ch.head.trim()) { flushRun(); blocks.push(<p key={blocks.length} className="diff-head">{inline(ch.head.trim().replace(/:(\*\*)?$/, '$1'))}</p>); }
      run.push(...ch.items);
      if (ch.head.trim()) flushRun();
      continue;
    }
    flushRun();
    if (m) { items.push(m[1]); continue; }
    flush();
    if (line.trim()) blocks.push(<p key={blocks.length}>{inline(line.replace(/^#+\s*/, ''))}</p>);
  }
  flushRun();
  flush();
  return <>{blocks}</>;
}
