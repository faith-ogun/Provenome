/* The page's side of the browser copy of Relate: one worker, shared by every Explore page, answering by message. */

import type { Loaded, Result } from './engine';

export type { Loaded, Result };
export type Progress = { done: number; total: number };

type Pending = { resolve: (m: Reply) => void; reject: (e: Error) => void; onProgress?: (p: Progress) => void };
type Reply = { id: number; loaded?: Loaded; result?: Result; progress?: Progress; error?: string; trap?: boolean };

export const SECONDS = 20;
let worker: Worker | null = null;
let next = 1;
const pending = new Map<number, Pending>();
const listeners = new Set<() => void>();

/** Stop the worker (a query ran too long, or the engine trapped): every store has to load again. */
function stop(reason: string) {
  worker?.terminate();
  worker = null;
  for (const p of pending.values()) p.reject(new Error(reason));
  pending.clear();
  listeners.forEach((f) => f());
}

function get(): Worker {
  if (!worker) {
    worker = new Worker(new URL('./worker.ts', import.meta.url), { type: 'module' });
    worker.onmessage = (e: MessageEvent<Reply>) => {
      const m = e.data, p = pending.get(m.id);
      if (!p) return;
      if (m.progress) { p.onProgress?.(m.progress); return; }
      pending.delete(m.id);
      if (m.error) {
        p.reject(new Error(m.error));
        if (m.trap) stop('Relate stopped in this tab; the store will load again.');
      } else p.resolve(m);
    };
    worker.onerror = (e) => stop(e.message || 'Relate could not start in this tab.');
  }
  return worker;
}

function call(msg: { op: string; store: string; cypher?: string }, onProgress?: (p: Progress) => void, seconds?: number) {
  const id = next++;
  return new Promise<Reply>((resolve, reject) => {
    pending.set(id, { resolve, reject, onProgress });
    get().postMessage({ id, ...msg });
    if (seconds) {
      setTimeout(() => {
        if (pending.has(id)) stop(`The query ran longer than ${seconds} seconds and was stopped. Match from a labelled node, filter with WHERE early, and avoid unconnected patterns.`);
      }, seconds * 1000);
    }
  });
}

/** Load a store into Relate in this tab (once; later calls return at once). */
export const loadInTab = (store: string, onProgress?: (p: Progress) => void) =>
  call({ op: 'load', store }, onProgress).then((m) => m.loaded!);

/** Run one query on the tab's copy of the store. */
export const queryInTab = (store: string, cypher: string) =>
  call({ op: 'query', store, cypher }, undefined, SECONDS).then((m) => m.result!);

/** Drop the tab's copy (after a query changed it), so the next query loads the file again. */
export const resetInTab = (store: string) => call({ op: 'reset', store }).then(() => undefined);

/** Called when the worker stops and every loaded store is gone. */
export function onStop(f: () => void) {
  listeners.add(f);
  return () => { listeners.delete(f); };
}
