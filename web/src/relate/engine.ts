/* Relate's WebAssembly build (@relate/relate-wasm), used by the Explore page to query a store inside the browser tab.
 *
 * The page cannot open a .rl file directly (the browser build opens in-memory databases and browser storage), so the
 * API exports the store as a load script (provenome/snapshot.py) and this module replays it into an in-memory
 * database: the same constraints and indexes, the same nodes and relationships in the same order, so every query
 * returns what it returns on the server. The worker uses this module in the page; web/scripts/relate-wasm.mjs uses it
 * under Node to check that claim for every example and evaluation query (tests/test_browser.py). */

import init, { RelateDb } from '@relate/relate-wasm';

export type Step = { cypher: string; params?: string; nodes?: number; relationships?: number };
export type Snapshot = { store: string; file: string; bytes: number; relate: string | null; nodes: number; relationships: number; steps: Step[] };
export type Loaded = { store: string; nodes: number; relationships: number; ms: number };
export type Writes = Record<string, number>;
/** The same shape as the server's console answer (provenome/cypher.py), plus anything the query changed. */
export type Result = { rows?: Record<string, unknown>[]; columns?: string[]; total_rows?: number; ms?: number; error?: string; writes?: Writes };

type Envelope = { columns?: string[]; rows?: Record<string, unknown>[]; stats?: Record<string, number>; elapsed_ms?: number; error?: string | null };
type Wire = { kind: 'node'; labels: string[]; properties: Record<string, unknown> }
  | { kind: 'relationship'; type: string; properties: Record<string, unknown> };

let started: Promise<unknown> | null = null;

/** Compile the engine once. In the page `wasm` is the .wasm file's URL; under Node, its bytes. */
export function start(wasm: string | URL | BufferSource) {
  started ??= init({ module_or_path: wasm });
  return started;
}

function exec(db: RelateDb, cypher: string, params?: string | null): Envelope {
  return JSON.parse(db.execute(cypher, params ?? null)) as Envelope;
}

/** Replay a store's load script into a new in-memory database. */
export function load(snapshot: Snapshot, progress?: (done: number, total: number) => void): { db: RelateDb; loaded: Loaded } {
  const t0 = performance.now();
  const db = new RelateDb();
  const total = snapshot.nodes + snapshot.relationships;
  let done = 0;
  for (const step of snapshot.steps) {
    const env = exec(db, step.cypher, step.params);
    if (env.error) {
      db.free();
      throw new Error(`Loading ${snapshot.file} into this tab failed: ${env.error}`);
    }
    done += (step.nodes ?? 0) + (step.relationships ?? 0);
    if (step.nodes || step.relationships) progress?.(done, total);
  }
  return { db, loaded: { store: snapshot.store, nodes: snapshot.nodes, relationships: snapshot.relationships, ms: Math.round(performance.now() - t0) } };
}

/** A wire value in the server's shape: a node keeps its labels as _labels, a relationship its type as _type, and a
 * path becomes its nodes and relationships. */
function plain(v: unknown): unknown {
  if (Array.isArray(v)) {
    const path = v.length > 0 && v.every((x) => x && typeof x === 'object' && 'kind' in (x as object));
    if (path && v.length % 2 === 1 && (v[0] as Wire).kind === 'node') {
      return {
        nodes: v.filter((_, i) => i % 2 === 0).map(plain),
        relationships: v.filter((_, i) => i % 2 === 1).map(plain),
      };
    }
    return v.map(plain);
  }
  if (v && typeof v === 'object') {
    const w = v as Wire;
    if (w.kind === 'node' && Array.isArray(w.labels)) return { _labels: w.labels, ...plainMap(w.properties) };
    if (w.kind === 'relationship' && typeof w.type === 'string') return { _type: w.type, ...plainMap(w.properties) };
    return plainMap(v as Record<string, unknown>);
  }
  return v;
}

function plainMap(o: Record<string, unknown> = {}) {
  return Object.fromEntries(Object.entries(o).map(([k, x]) => [k, plain(x)]));
}

/** Run one query, keeping the first maxRows rows. */
export function query(db: RelateDb, cypher: string, maxRows = 500): Result {
  const env = exec(db, cypher);
  if (env.error) return { error: env.error };
  const rows = (env.rows ?? []).map((r) => plainMap(r));
  const writes = Object.fromEntries(Object.entries(env.stats ?? {}).filter(([, n]) => typeof n === 'number' && n > 0));
  return {
    rows: rows.slice(0, maxRows),
    columns: env.columns ?? (rows[0] ? Object.keys(rows[0]) : []),
    total_rows: rows.length,
    ms: Math.round((env.elapsed_ms ?? 0) * 10) / 10,
    ...(Object.keys(writes).length ? { writes } : {}),
  };
}
