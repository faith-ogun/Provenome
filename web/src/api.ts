import { useCallback, useEffect, useState } from 'react';

/* Types mirror provenome/api.py. Every response also carries the Cypher it ran. */

export type Version = { name: string; n: number; date: string; size?: string; source: string; abstract?: string; tables: number };
export type Check = { id: string; kind: string; severity: 'fail' | 'warn' | 'info'; version: string; title: string; detail: string };
export type PaperSummary = {
  arxiv: string; title: string; method: string | null; comments: string; ingested: string;
  versions: number; numbers: number; changed: number; fails: number; findings: number;
};
export type Claim = { claim: { id: string; version: string; kind: string; n: number; m: number; phrase: string; text: string; points: number | null }; version: string; table: string | null; table_key: string | null; checks: Check[] };
export type Overview = {
  paper: { arxiv: string; title: string; authors: string[]; abstract: string; comments: string; categories: string[]; method: string | null; ingested: string; seconds: number };
  versions: Version[];
  counts: { numbers: number; changed: number; drafted: number; tables: number; commits_between: number; checkpoints: number; rebuilds: number; notes: number; commits: number; issues: number; reproduce: number; checks: Partial<Record<'fail' | 'warn' | 'info', number>> };
  repo: { url: string; name: string; stars?: number; license?: string; description?: string } | null;
  claims: Claim[];
  headline: { slug: string; row: string; column: string; table: string | null; flags: number; rebuilt: number } | null;
  cypher: string[];
};
export type CellValue = { version: string; value: number | null; text: string; bold?: boolean; margin?: number | null };
export type TableNumber = { table: string; slug: string; row: string; column: string; ours: boolean; changed: boolean; position: number; values: CellValue[]; drafts: CellValue[]; flags: string[]; rebuilt: number | null };
export type Table = { key: string; number: string | null; caption: string; lower_is_better: boolean | null; header: string[]; rows: number; appears: { version: string; number: string | null; caption: string; header: string[]; rows: number }[]; drafts: string[]; numbers: TableNumber[] };
export type Seed = { seed: string; minutes: number; acc: number[] };
export type Rebuild = { id: string; final: number; best: number; sd_final: number; sd_best: number; epochs: number; machine: string; date: string; by: string; source: string; settings: string; seeds: Seed[] };
export type NumberDetail = {
  number: { id: string; slug: string; table: string; row: string; column: string; ours: boolean; versions: string[]; first: number; last: number; changed: boolean; has_draft: boolean };
  table: { key: string; number: string | null; caption: string; lower_is_better: boolean | null };
  values: { version: string; date: string; value: number | null; text: string; raw: string; bold: boolean; margin: number | null }[];
  drafts: { version: string; value: number | null; text: string; raw: string; file: string }[];
  appears: { version: string; number: string | null; caption: string; file: string }[];
  checks: Check[];
  claims: { version: string; phrase: string; text: string }[];
  window: [string, string, string, string] | null;
  commits: { sha: string; short: string; date: string; message: string; author: string; files: string[]; files_touched: number }[];
  revisions: { checkpoint: string; date: string; title: string }[];
  checkpoints: { id: string; kind: string; created: string; license: string | null; revisions: number; weights: string[] }[];
  issues: { number: number; title: string; state: string; created: string; url: string; reproduce: boolean; comments: number; how: string }[];
  notes: { id: string; title: string; text: string; source: string; author: string; verified: boolean }[];
  rebuild: { rebuild: Rebuild; used: string[] } | null;
  repo: string | null;
  elsewhere: Elsewhere[];
  elsewhere_cypher: string[];
  asked: Asked[];
  asked_cypher: string[];
  cypher: string[];
};
/** The same result in another paper, from the library store. A verdict compares a report with the paper that introduced the method. */
export type Elsewhere = {
  arxiv: string; title: string; method: string | null; slug: string; table: string | null; row: string; column: string;
  versions: string[]; values: number[]; scale: number; my_scale: number;
  they_match_us: Verdict | null; they_match_version: string | null; we_match_them: Verdict | null; we_match_version: string | null;
};
export type Verdict = 'latest' | 'earlier' | 'different';
export type TimelineEvent = { kind: 'paper' | 'code' | 'checkpoint' | 'issue' | 'rebuild'; date: string; title: string; ref: string; url: string | null; detail: string };
export type Job = { id: string; arxiv: string; status: 'running' | 'done' | 'failed'; v?: number; error?: string; stages: { key: string; label: string; status: string; detail: string }[]; result?: { store: string; seconds: number } };

export async function getJSON<T>(path: string): Promise<T> {
  const r = await fetch(path);
  if (!r.ok) throw new Error((await r.json().catch(() => null))?.detail ?? `${r.status} ${r.statusText}`);
  return r.json();
}

export async function addPaper(arxiv: string, force = false): Promise<Job> {
  const r = await fetch('/api/papers', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ arxiv, force }) });
  if (!r.ok) throw new Error((await r.json().catch(() => null))?.detail ?? 'Could not add that paper');
  return r.json();
}

/** Fetch on mount and whenever the path changes. */
export function useApi<T>(path: string | null) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    if (!path) return;
    let live = true;
    setError(null);
    getJSON<T>(path).then((d) => live && setData(d)).catch((e) => live && setError(String(e.message ?? e)));
    return () => { live = false; };
  }, [path, tick]);
  const reload = useCallback(() => setTick((t) => t + 1), []);
  return { data, error, loading: !data && !error, reload };
}

export const fmt = (x: number | null | undefined) => (x == null ? '–' : String(Math.round(x * 1000) / 1000));
export const signed = (x: number) => (x > 0 ? '+' : x < 0 ? '−' : '') + String(Math.round(Math.abs(x) * 1000) / 1000);
export const day = (iso: string | null | undefined) => (iso ? new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' }) : '');
export const tableName = (t: { number: string | null; caption: string }) => (t.number ? `Table ${t.number}` : 'Table');
export const shortCaption = (c: string, words = 7) => {
  const w = c.replace(/\s+/g, ' ').trim().split(' ');
  return w.slice(0, words).join(' ') + (w.length > words ? '…' : '');
};

/** "NeurIPS 2023 (Spotlight)" from an arXiv comments field, or "" when it names no venue. */
export const venue = (comments: string | null | undefined) => {
  const m = (comments ?? '').match(/\b(NeurIPS|ICML|ICLR|ACL|EMNLP|NAACL|CVPR|ICCV|ECCV|AAAI|IJCAI|KDD|COLM|TMLR|JMLR|AISTATS|UAI|MICCAI|ISMB|RECOMB|Nature|Science|Cell)\b[^.,;]*?(?:19|20)\d\d(?:\s*\((?:Spotlight|Oral|Main|Findings)\))?/i);
  return m ? m[0].replace(/^(Published|Accepted) (at|to|in) /i, '') : '';
};
/** A short name for a paper: its method, else the part of the title before a colon, else the first words. */
export const shortName = (p: { method?: string | null; title: string }) => {
  const head = p.title.includes(':') ? p.title.split(':')[0] : p.title.split(' ').slice(0, 4).join(' ');
  // A method name is the better label only when it is a distinctive coined word, like "DHVT" or "HyenaDNA".
  return p.method && (/[A-Z].*[A-Z]/.test(p.method) || head === p.method) ? p.method : head;
};
/** A draft value that disagrees with what was printed in the same version. */
export const draftDiffers = (n: { values: CellValue[]; drafts: CellValue[] }) =>
  n.drafts.some((d) => { const p = n.values.find((v) => v.version === d.version); return d.value != null && p?.value != null && Math.abs(p.value - d.value) > 0.05; });

/** An answer from Ask whose queries read a number (from the ledger store). */
export type Asked = { question: string; asked: string; model: string; saved: boolean; arxiv: string; paper: string | null; queries: number };

/** A number an answer's queries read, linked to its page. */
export type ReadNumber = { arxiv: string; id: string; slug: string; table: string | null; row: string; column: string; changed: boolean };
