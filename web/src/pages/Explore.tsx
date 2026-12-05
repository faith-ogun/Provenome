import { useEffect, useRef, useState } from 'react';
import { useParams, useSearchParams } from 'react-router-dom';
import type { LucideIcon } from 'lucide-react';
import {
  Play, Network, TerminalSquare, ListTree, Code2, ArrowRightLeft, EyeOff, ShieldAlert, GitCommitHorizontal,
  Quote, Layers, Share2, FlaskConical, Check, CircleAlert, Lock, Server, AppWindow, Cpu, PencilLine, RotateCcw,
} from 'lucide-react';
import { useApi } from '../api';
import { loadInTab, queryInTab, resetInTab, onStop, type Loaded } from '../relate/tab';
import { SchemaView, look, type SchemaLabel, type SchemaLink } from '../components/SchemaView';
import { Tile } from '../components/kinds';

type Example = { title: string; kind: string; source: 'example' | 'evaluation'; cypher: string; answer?: unknown };
type Schema = {
  file: string; bytes: number; nodes: number; relationships: number;
  labels: SchemaLabel[]; links: SchemaLink[]; examples: Example[]; cypher: string[];
};
type Where = 'server' | 'tab';
type Result = { rows?: Record<string, unknown>[]; columns?: string[]; total_rows?: number; ms?: number; error?: string; writes?: Record<string, number>; where?: Where };
type TabState = { status: 'idle' | 'loading' | 'ready' | 'failed'; done?: number; total?: number; loaded?: Loaded; error?: string };

const WHERE_KEY = 'provenome.explore.where';
const savedWhere = (): Where => { try { return localStorage.getItem(WHERE_KEY) === 'tab' ? 'tab' : 'server'; } catch { return 'server'; } };

const EX_LOOK: Record<string, { icon: LucideIcon; color: string }> = {
  changed: { icon: ArrowRightLeft, color: 'moved' },
  draft: { icon: EyeOff, color: 'k-scoring' },
  check: { icon: ShieldAlert, color: 'k-why' },
  code: { icon: GitCommitHorizontal, color: 'k-code' },
  claim: { icon: Quote, color: 'k-claim' },
  paper: { icon: Layers, color: 'k-paper' },
  graph: { icon: Share2, color: 'orange' },
  eval: { icon: FlaskConical, color: 'k-data' },
};

const n = (x: number) => x.toLocaleString('en-GB');
const size = (b: number) => (b >= 1e6 ? `${(b / 1e6).toFixed(1)} MB` : `${Math.round(b / 1e3)} KB`);

/** One store's Explore page: a paper's (/papers/:arxiv/explore) or the library store's (/across/explore). */
export function ExplorePage({ store }: { store?: string }) {
  const params0 = useParams();
  const arxiv = store ?? params0.arxiv;
  const [params] = useSearchParams();
  const { data, error } = useApi<Schema>(`/api/papers/${arxiv}/schema`);
  const [query, setQuery] = useState('');
  const [result, setResult] = useState<Result | null>(null);
  const [running, setRunning] = useState(false);
  const [picked, setPicked] = useState<string | null>(null);
  const [where, setWhere] = useState<Where>(savedWhere);
  const [tab, setTab] = useState<TabState>({ status: 'idle' });
  const consoleRef = useRef<HTMLElement>(null);

  // A new store, or the worker stopped: the tab's copy has to load again.
  useEffect(() => setTab({ status: 'idle' }), [arxiv]);
  useEffect(() => onStop(() => setTab((t) => (t.status === 'failed' ? t : { status: 'idle' }))), []);

  const inTab = async (q: string): Promise<Result> => {
    if (!arxiv) return { error: 'No store' };
    try {
      const loaded = await loadInTab(arxiv, (p) => setTab({ status: 'loading', ...p }));
      setTab({ status: 'ready', loaded });
    } catch (e) {
      const error = e instanceof Error ? e.message : String(e);
      setTab({ status: 'failed', error });
      return { error };
    }
    return queryInTab(arxiv, q);
  };

  const onServer = async (q: string): Promise<Result> => {
    const r = await fetch(`/api/papers/${arxiv}/query`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ cypher: q }) });
    return r.ok ? r.json() : { error: (await r.json().catch(() => null))?.detail ?? `${r.status} ${r.statusText}` };
  };

  const run = async (q: string, w: Where = where) => {
    if (!q.trim()) return;
    setRunning(true);
    try {
      setResult({ ...(await (w === 'tab' ? inTab(q) : onServer(q))), where: w });
    } catch (e) {
      setResult({ error: e instanceof Error ? e.message : String(e), where: w });
    } finally {
      setRunning(false);
    }
  };

  const choose = (w: Where) => {
    setWhere(w);
    try { localStorage.setItem(WHERE_KEY, w); } catch { /* the choice just is not remembered */ }
    run(query, w);
  };

  // Drop the tab's changed copy and load the file again (the query in the box is not run again: it was the write).
  const reload = async () => {
    if (!arxiv) return;
    setResult(null);
    await resetInTab(arxiv);
    setTab({ status: 'idle' });
    try {
      setTab({ status: 'ready', loaded: await loadInTab(arxiv, (p) => setTab({ status: 'loading', ...p })) });
    } catch (e) {
      setTab({ status: 'failed', error: e instanceof Error ? e.message : String(e) });
    }
  };

  const load = (q: string, title: string | null, scroll = false) => {
    setQuery(q);
    setPicked(title);
    run(q);
    if (scroll) consoleRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };

  // Open with the query from the address (?q=...) or the first example.
  useEffect(() => {
    if (!data) return;
    const q = params.get('q');
    if (q) setTimeout(() => load(q, null, true), 50);
    else if (data.examples[0]) load(data.examples[0].cypher, data.examples[0].title);
  }, [data]);

  if (error) return <p className="muted">{error}</p>;
  if (!data) return <p className="muted">Loading…</p>;
  const examples = data.examples.filter((e) => e.source === 'example');
  const evals = data.examples.filter((e) => e.source === 'evaluation');
  const pick = (e: Example) => load(e.cypher, e.title);

  return (
    <>
      <div className="page-head">
        <span className="eyebrow">Explore</span>
        <h1>{store === 'ledger' ? ledgerHeading(data.labels) : <>{n(data.nodes)} nodes and {n(data.relationships)} relationships in one file</>}</h1>
        <p>
          {store === 'census'
            ? <><code className="path">{data.file}</code> ({size(data.bytes)}) is the census’s library store: every table of the 93 papers in the census, and the same result linked wherever two of them report it. The 93 paper stores behind it are rebuilt with <code className="path">census/run.py</code>.</>
            : store === 'library'
            ? <><code className="path">{data.file}</code> ({size(data.bytes)}) is the library’s Relate store, rebuilt from every paper’s store when the server starts and when a paper is added. It links the same result across papers.</>
            : store === 'ledger'
            ? <><code className="path">{data.file}</code> ({size(data.bytes)}) is the ledger: every answer Ask has given, each query it ran, and the numbers those queries read, with their values in every version. It is rebuilt from <code className="path">store/answers/</code> when the server starts and after every answer, so when a paper posts a version that changes a number, the answers that relied on it can be found.</>
            : <><code className="path">{data.file}</code> ({size(data.bytes)}) is this paper’s Relate store, committed with the code. Every page here reads it with Cypher.</>}
          {' '}Click a box or a relationship to query it, or write your own below.
        </p>
      </div>

      <section className="card card-pad">
        <div className="section-title">
          <h2><Network size={20} style={{ verticalAlign: -3 }} /> What the graph holds</h2>
          <span className="chip neutral">{data.labels.length} labels · {new Set(data.links.map((l) => l.rel)).size} relationship types</span>
        </div>
        <div className="schema-scroll">
          <SchemaView labels={data.labels} links={data.links} onPick={(q) => load(q, null, true)} />
        </div>
      </section>

      <section className="card card-pad console" ref={consoleRef}>
        <div className="section-title">
          <h2><TerminalSquare size={20} style={{ verticalAlign: -3 }} /> Query it</h2>
          <div className="where-bar">
            <WhereStatus where={where} tab={tab} />
            <div className="seg" role="group" aria-label="Where the query runs">
              <button type="button" aria-pressed={where === 'server'} onClick={() => choose('server')}><Server />Server <span className="sub">Python</span></button>
              <button type="button" aria-pressed={where === 'tab'} onClick={() => choose('tab')}><AppWindow />This tab <span className="sub">WebAssembly</span></button>
            </div>
          </div>
        </div>
        <div className="console-grid">
          <nav className="examples" aria-label="Example queries">
            <b className="ex-head">Examples</b>
            {examples.map((e) => <ExampleButton key={e.title} e={e} active={picked === e.title} onClick={() => pick(e)} />)}
            {evals.length > 0 && <b className="ex-head">From the evaluation, with the expected answer</b>}
            {evals.map((e) => <ExampleButton key={e.title} e={e} active={picked === e.title} onClick={() => pick(e)} />)}
          </nav>
          <div className="stack">
            <div className="editor">
              <textarea
                aria-label="Cypher query"
                spellCheck={false}
                value={query}
                rows={Math.min(14, Math.max(5, query.split('\n').length + 1))}
                onChange={(e) => { setQuery(e.target.value); setPicked(null); }}
                onKeyDown={(e) => { if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) { e.preventDefault(); run(query); } }}
              />
              <div className="editor-bar">
                <span className="muted small">⌘ Enter or Ctrl Enter runs it</span>
                <button type="button" className="btn primary" onClick={() => run(query)} disabled={running}><Play />{running ? 'Running…' : 'Run'}</button>
              </div>
            </div>
            <ResultView result={result} expected={data.examples.find((e) => e.title === picked)?.answer} onReload={reload} />
          </div>
        </div>
      </section>

      <div className="two-col">
        <section className="card card-pad">
          <div className="section-title"><h2><ListTree size={20} style={{ verticalAlign: -3 }} /> Every relationship</h2></div>
          <div className="rel-list">
            {data.links.map((l) => {
              const a = look(l.source), b = look(l.target);
              return (
                <button key={`${l.source}${l.rel}${l.target}`} type="button" className="rel-row"
                  onClick={() => load(`MATCH (a:${l.source})-[r:${l.rel}]->(b:${l.target})\nRETURN a, r, b\nLIMIT 25`, null, true)}>
                  <span className="rel-end"><a.icon style={{ color: `var(--${a.color})` }} />{l.source}</span>
                  <code>{l.rel}</code>
                  <span className="rel-end"><b.icon style={{ color: `var(--${b.color})` }} />{l.target}</span>
                  <span className="rel-n">{n(l.n)}</span>
                </button>
              );
            })}
          </div>
        </section>
        {where === 'tab' ? (
          <section className="card card-pad stack">
            <div className="section-title"><h2><Code2 size={20} style={{ verticalAlign: -3 }} /> The same query in a web page</h2></div>
            <p className="muted">With <code>npm install @relate/relate-wasm@1.5.0</code>. The browser build holds a graph in memory, so the page loads the store from its load script, <code className="path">/api/papers/{arxiv}/snapshot</code>, made from <code className="path">{data.file}</code>:</p>
            <pre className="query">{`import init, { RelateDb } from "@relate/relate-wasm";

await init();
const db = new RelateDb();
const snapshot = await (await fetch("/api/papers/${arxiv}/snapshot")).json();
for (const step of snapshot.steps) db.execute(step.cypher, step.params ?? null);

const query = \`
${query.trim()}
\`;
const { rows } = JSON.parse(db.execute(query, null));`}</pre>
          </section>
        ) : (
          <section className="card card-pad stack">
            <div className="section-title"><h2><Code2 size={20} style={{ verticalAlign: -3 }} /> The same query in Python</h2></div>
            <p className="muted">From the repository’s root, with <code>pip install relate-db==1.5.0</code>:</p>
            <pre className="query">{`import relate

conn = relate.connect("${data.file}", read_only=True)
query = """
${query.trim()}
"""
for row in conn.execute(query):
    print(dict(row))`}</pre>
          </section>
        )}
      </div>
    </>
  );
}

function ExampleButton({ e, active, onClick }: { e: Example; active: boolean; onClick: () => void }) {
  const l = EX_LOOK[e.kind] ?? EX_LOOK.graph;
  return (
    <button type="button" className={`ex${active ? ' active' : ''}`} onClick={onClick} aria-pressed={active}>
      <Tile icon={l.icon} color={l.color} size="sm" />
      <span>{e.title}{e.answer !== undefined && <span className="ex-answer">Expected: {Array.isArray(e.answer) ? e.answer.join(', ') : String(e.answer)}</span>}</span>
    </button>
  );
}

/** Which engine answers, and what the tab's copy holds. */
function WhereStatus({ where, tab }: { where: Where; tab: TabState }) {
  if (where === 'server') return <span className="chip ok"><Lock />Read-only connection</span>;
  if (tab.status === 'failed') return <span className="chip fail"><CircleAlert />Could not load</span>;
  if (tab.status === 'ready' && tab.loaded) {
    const t = tab.loaded.ms < 1000 ? `${tab.loaded.ms} ms` : `${(tab.loaded.ms / 1000).toFixed(1)} s`;
    return <span className="chip brand" title={`${n(tab.loaded.nodes)} nodes and ${n(tab.loaded.relationships)} relationships in Relate 1.5.0 (WebAssembly)`}><Cpu />Loaded into this tab in {t}</span>;
  }
  if (tab.status === 'loading' && tab.total) {
    return <span className="chip brand"><Cpu />Loading into this tab: {Math.round(((tab.done ?? 0) / tab.total) * 100)}%</span>;
  }
  return <span className="chip brand"><Cpu />Relate 1.5.0 in this tab</span>;
}

const WRITES: Record<string, [string, string]> = {
  nodes_created: ['node created', 'nodes created'], nodes_deleted: ['node deleted', 'nodes deleted'],
  relationships_created: ['relationship created', 'relationships created'], relationships_deleted: ['relationship deleted', 'relationships deleted'],
  properties_set: ['property set', 'properties set'], labels_added: ['label added', 'labels added'], labels_removed: ['label removed', 'labels removed'],
};
const describeWrites = (w: Record<string, number>) =>
  Object.entries(w).map(([k, v]) => `${n(v)} ${(WRITES[k] ?? [k.replace(/_/g, ' '), k.replace(/_/g, ' ')])[v === 1 ? 0 : 1]}`).join(', ');

function ResultView({ result, expected, onReload }: { result: Result | null; expected?: unknown; onReload: () => void }) {
  if (!result) return null;
  if (result.error) {
    return <div className="q-error"><CircleAlert /><pre>{result.error}</pre></div>;
  }
  const rows = result.rows ?? [], cols = result.columns ?? [];
  return (
    <div className="stack">
      <div className="q-meta">
        <span className="chip neutral">{result.total_rows === rows.length ? `${n(rows.length)} row${rows.length === 1 ? '' : 's'}` : `First ${n(rows.length)} of ${n(result.total_rows ?? 0)} rows`}</span>
        <span className="chip neutral">{result.where === 'tab' ? <Cpu /> : <Server />}{result.ms} ms {result.where === 'tab' ? 'in this tab' : 'on the server'}</span>
        {result.writes && <span className="chip moved"><PencilLine />{describeWrites(result.writes)} in this tab’s copy</span>}
        {result.writes && <button type="button" className="btn ghost small-btn" onClick={onReload}><RotateCcw />Load the file again</button>}
        {expected !== undefined && <span className="chip ok"><Check />Expected answer: {Array.isArray(expected) ? expected.join(', ') : String(expected)}</span>}
      </div>
      {rows.length === 0 ? <p className="muted">No rows.</p> : (
        <div className="grid-scroll">
          <table className="qgrid">
            <thead><tr>{cols.map((c) => <th key={c} scope="col">{c}</th>)}</tr></thead>
            <tbody>
              {rows.map((r, i) => <tr key={i}>{cols.map((c) => <td key={c} className={short(r[c]) ? 'nowrap' : undefined}><Value v={r[c]} /></td>)}</tr>)}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

/** A short single value (a name, a date, a number) is kept on one line rather than broken mid-word. */
const short = (v: unknown) => (typeof v === 'string' || typeof v === 'number') && String(v).length <= 16;

const MAIN = ['row', 'name', 'title', 'phrase', 'caption', 'path', 'short', 'id', 'number', 'url'];

function Value({ v }: { v: unknown }) {
  if (v === null || v === undefined) return <span className="faint">–</span>;
  if (typeof v === 'number') return <span className="mono">{String(Math.round(v * 10000) / 10000)}</span>;
  if (typeof v === 'boolean') return <span className="mono">{String(v)}</span>;
  if (typeof v === 'string') return <>{v}</>;
  if (Array.isArray(v)) return <>{v.map((x, i) => <span key={i}>{i > 0 && ', '}<Value v={x} /></span>)}</>;
  const o = v as Record<string, unknown>;
  if (Array.isArray(o._labels) || typeof o._type === 'string') {
    const label = Array.isArray(o._labels) ? String(o._labels[0]) : String(o._type);
    const key = MAIN.find((k) => o[k] != null && o[k] !== '');
    const rest = Object.fromEntries(Object.entries(o).filter(([k]) => !k.startsWith('_')));
    const lk = look(label);
    return (
      <span className="qnode" title={JSON.stringify(rest, null, 2)}>
        <span className={`qnode-label${o._type ? ' rel' : ''}`} style={{ color: `var(--${lk.color})` }}>{o._type ? `:${label}` : label}</span>
        {key ? String(o[key]).slice(0, 90) : Object.keys(rest).length ? `${Object.keys(rest).length} properties` : ''}
      </span>
    );
  }
  if (Array.isArray(o.nodes)) return <span className="mono small">path of {(o.nodes as unknown[]).length} nodes</span>;
  return <span className="mono small">{JSON.stringify(o)}</span>;
}

/** The ledger's heading: what it holds, in its own words. */
function ledgerHeading(labels: { label: string; n: number }[]) {
  const c = (l: string) => labels.find((x) => x.label === l)?.n ?? 0;
  return `${c('Answer').toLocaleString('en-GB')} answers, ${c('Query').toLocaleString('en-GB')} queries and the ${c('Number').toLocaleString('en-GB')} numbers they read`;
}
