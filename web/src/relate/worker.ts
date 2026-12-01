/* The browser copy of Relate runs here, off the page's thread, so loading a store or a slow query never freezes it. */

import wasmUrl from '@relate/relate-wasm/relate_bg.wasm?url';
import { isWasmTrap } from '@relate/relate-wasm/trap.js';
import { start, load, query, type Loaded, type Snapshot } from './engine';

type Open = Awaited<ReturnType<typeof load>>;
type In = { id: number; op: 'load' | 'query' | 'reset'; store: string; cypher?: string };

const stores = new Map<string, Promise<Open>>();
const post = (m: object) => (self as unknown as Worker).postMessage(m);

function open(store: string, id: number): Promise<Open> {
  let p = stores.get(store);
  if (!p) {
    p = (async () => {
      await start(wasmUrl);
      const r = await fetch(`/api/papers/${encodeURIComponent(store)}/snapshot`);
      if (!r.ok) throw new Error((await r.json().catch(() => null))?.detail ?? `${r.status} ${r.statusText}`);
      const snapshot = (await r.json()) as Snapshot;
      post({ id, progress: { done: 0, total: snapshot.nodes + snapshot.relationships } });
      return load(snapshot, (done, total) => post({ id, progress: { done, total } }));
    })();
    stores.set(store, p);
    p.catch(() => stores.delete(store));
  }
  return p;
}

self.onmessage = async (e: MessageEvent<In>) => {
  const { id, op, store, cypher } = e.data;
  try {
    if (op === 'reset') {
      const p = stores.get(store);
      stores.delete(store);
      if (p) (await p.catch(() => null))?.db.free();
      post({ id });
      return;
    }
    const { db, loaded } = await open(store, id);
    post(op === 'load' ? { id, loaded } : { id, loaded, result: query(db, cypher ?? '') });
  } catch (err) {
    post({ id, error: err instanceof Error ? err.message : String(err), trap: isWasmTrap(err) });
  }
};

export type { Loaded };
