import { useState, type FormEvent } from 'react';
import { useParams } from 'react-router-dom';
import { useApi } from '../api';
import { Sparkles, ArrowRight, Braces, KeyRound, LoaderCircle } from 'lucide-react';

type Answer = { answer?: string; error?: string; queries: string[]; model?: string };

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
  const [q, setQ] = useState('');
  const [busy, setBusy] = useState(false);
  const [a, setA] = useState<Answer | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const go = async (question: string) => {
    if (!question.trim()) { setErr('Type a question first.'); return; }
    setQ(question); setBusy(true); setA(null); setErr(null);
    try {
      const r = await fetch(`/api/papers/${arxiv}/ask`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ question }) });
      setA(await r.json());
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
        <p>A language model answers by querying the paper’s Relate store with read-only Cypher. Every query it ran is shown under the answer, so you can check it.</p>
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
          <p className="muted">Everything else in Provenome works without a model. To ask in your own words, set <code>PROVENOME_GCP_PROJECT</code> (Gemini on Google Cloud) or <code>ANTHROPIC_API_KEY</code> (Claude) before running <code>./run.sh</code>.</p>
        </section>
      )}
      {a?.answer && (
        <section className="card card-pad answer-card">
          <div className="answer-text"><Formatted text={a.answer} /></div>
          <p className="muted small">{a.queries.length} quer{a.queries.length === 1 ? 'y' : 'ies'} on the store · {a.model}</p>
        </section>
      )}
      {a && a.queries.length > 0 && (
        <section className="card card-pad">
          <div className="section-title"><h2><Braces size={20} style={{ verticalAlign: -3 }} /> The Cypher the model ran</h2></div>
          <div className="stack">{a.queries.map((x, i) => <pre key={i} className="query">{x}</pre>)}</div>
        </section>
      )}
    </>
  );
}

/** Bold, inline code and bullet lists from the model's Markdown, built as React nodes (no raw HTML). */
function inline(text: string) {
  return text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).filter(Boolean).map((part, i) =>
    part.startsWith('**') ? <b key={i}>{part.slice(2, -2)}</b> : part.startsWith('`') ? <code key={i}>{part.slice(1, -1)}</code> : part);
}

function Formatted({ text }: { text: string }) {
  const blocks: JSX.Element[] = [];
  let items: string[] = [];
  const flush = () => { if (items.length) { blocks.push(<ul key={blocks.length}>{items.map((t, i) => <li key={i}>{inline(t)}</li>)}</ul>); items = []; } };
  for (const line of text.split('\n')) {
    const m = line.match(/^\s*[-*•]\s+(.*)$/);
    if (m) { items.push(m[1]); continue; }
    flush();
    if (line.trim()) blocks.push(<p key={blocks.length}>{inline(line.replace(/^#+\s*/, ''))}</p>);
  }
  flush();
  return <>{blocks}</>;
}
