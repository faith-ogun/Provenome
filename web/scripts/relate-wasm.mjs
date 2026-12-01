// Run queries on a store inside Relate's WebAssembly build, under Node, the way the Explore page does in the tab.
//
//   python -m provenome.snapshot store/2306.15794.rl > /tmp/s.json
//   echo '["MATCH (n:Number) RETURN count(n) AS n"]' | node web/scripts/relate-wasm.mjs /tmp/s.json
//
// Prints {loaded, results}, one result per query in the server's shape. tests/test_browser.py uses it to check that
// every example and evaluation query returns the same rows in the browser as on the server.

import fs from 'node:fs';
import { createRequire } from 'node:module';
import { start, load, query } from '../src/relate/engine.ts';

const require = createRequire(import.meta.url);
const wasm = fs.readFileSync(require.resolve('@relate/relate-wasm/relate_bg.wasm'));
await start(wasm);
const snapshot = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const queries = JSON.parse(fs.readFileSync(0, 'utf8'));
const { db, loaded } = load(snapshot);
const results = queries.map((q) => query(db, q, 1_000_000));
process.stdout.write(JSON.stringify({ loaded, results }));
