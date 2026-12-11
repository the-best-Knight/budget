// Runs the phone's request handler (web/phone.js) the way the iPhone app does, but in Node:
// Pyodide from node_modules, the files from www/ and a budget file kept in memory.
// Run `npm run build` first, then `npm test`.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { loadPyodide } from 'pyodide';
import '../web/phone.js';

const www = join(dirname(fileURLToPath(import.meta.url)), '..', 'www');
const { createServer } = globalThis.BudgetPhone;

function memoryStorage(start = null) {
  const s = { bytes: start, saves: 0 };
  s.load = async () => s.bytes;
  s.save = async (b) => { s.bytes = new Uint8Array(b); s.saves++; };
  return s;
}
function server(storage) {
  return createServer({
    loadPyodide, indexURL: join(www, 'pyodide') + '/', storage,
    asset: async (p) => new Uint8Array(readFileSync(join(www, p))),
    wheel: (name) => join(www, 'pyodide', 'wheels', name),
  });
}
async function call(srv, method, path, body) {
  const r = await srv.request(method, path, body === undefined ? undefined : JSON.stringify(body));
  return { status: r.status, headers: r.headers, json: r.text ? JSON.parse(r.text) : null };
}

test('www is built', () => {
  assert.ok(existsSync(join(www, 'py', 'manifest.json')), 'run npm run build first');
});

test('a new phone gets a budget, keeps changes and opens them again', async () => {
  const storage = memoryStorage();
  const phone = server(storage);
  await phone.ready;
  assert.equal(storage.saves, 1, 'the new budget file is saved right away');
  const head = new TextDecoder().decode(storage.bytes.slice(0, 15));
  assert.equal(head, 'SQLite format 3', 'the saved file is a whole SQLite database');

  const manifest = JSON.parse(readFileSync(join(www, 'py', 'manifest.json'), 'utf8'));
  const page = readFileSync(join(www, 'index.html'), 'utf8');
  const session = await call(phone, 'GET', '/api/session');
  assert.equal(session.status, 200);
  assert.equal(session.json.user.username, 'me', 'signed in as the phone’s one person');
  assert.equal(session.json.setup_needed, false);
  // The screens hide sign-in, passwords, people, email and backups on a phone.
  assert.equal(session.json.mode, 'phone');
  assert.equal(session.json.email_reset, false);
  assert.equal(session.json.user.is_admin, false);
  assert.equal(session.json.user.server_admin, false);
  assert.equal(session.json.user.role, 'admin', 'the one person can still change everything');
  assert.equal(session.json.build, manifest.build, 'the Python code and the page agree on the build');
  assert.ok(page.includes(`<meta name="build" content="${manifest.build}">`));
  assert.equal(session.headers['x-build'], manifest.build);

  const state = await call(phone, 'GET', '/api/state');
  assert.equal(state.status, 200);
  const checking = state.json.accounts.find((a) => a.kind === 'checking');
  assert.ok(checking, 'a new budget starts with a checking account');

  const saves = storage.saves;
  const added = await call(phone, 'POST', '/api/transactions',
    { account_id: checking.id, date: state.json.today, description: 'Kroger', amount: 1234 });
  assert.equal(added.status, 201);
  assert.ok(storage.saves > saves, 'a change is saved');

  const quiet = storage.saves;
  await call(phone, 'GET', '/api/session');
  assert.equal(storage.saves, quiet, 'a request that changes nothing doesn’t write the file again');

  const again = server(memoryStorage(storage.bytes));   // the app closed and opened again
  const later = await call(again, 'GET', '/api/state');
  const kroger = later.json.transactions.filter((t) => t.description === 'Kroger');
  assert.equal(kroger.length, 1, 'the purchase is still there');
  assert.equal(kroger[0].amount, 1234);
});

test('the server’s own answers come through for mistakes too', async () => {
  const phone = server(memoryStorage());
  const missing = await call(phone, 'GET', '/api/no-such-thing');
  assert.ok(missing.status >= 400 && missing.status < 500, `not found, got ${missing.status}`);
  const bad = await call(phone, 'POST', '/api/transactions', { description: 'no amount' });
  assert.equal(bad.status, 422);
  assert.ok(Array.isArray(bad.json.detail));
});

test('requests run one at a time, in order', async () => {
  const phone = server(memoryStorage());
  const state = await call(phone, 'GET', '/api/state');
  const acct = state.json.accounts[0].id;
  const adds = [1, 2, 3, 4, 5].map((n) => call(phone, 'POST', '/api/transactions',
    { account_id: acct, date: state.json.today, description: `Store ${n}`, amount: n * 100 }));
  const ids = (await Promise.all(adds)).map((r) => r.json.id);
  assert.deepEqual(ids, [...ids].sort((a, b) => a - b));
});

test('on the iPhone the budget file is swapped in whole, even where a rename won’t replace a file', async () => {
  const files = new Map();
  const cap = {   // a stand-in for Capacitor's Filesystem plugin, strict about renames
    nativePromise: async (plugin, method, o) => {
      assert.equal(plugin, 'Filesystem');
      assert.equal(o.directory, 'LIBRARY');
      if (method === 'readFile') { if (!files.has(o.path)) throw new Error('missing'); return { data: files.get(o.path) }; }
      if (method === 'writeFile') { files.set(o.path, o.data); return {}; }
      if (method === 'deleteFile') { files.delete(o.path); return {}; }
      if (method === 'rename') {
        if (files.has(o.to)) throw new Error('exists');
        files.set(o.to, files.get(o.from)); files.delete(o.from); return {};
      }
      throw new Error(method);
    },
  };
  const store = globalThis.BudgetPhone.nativeStorage(cap);
  assert.equal(await store.load(), null);
  await store.save(new Uint8Array([1, 2, 3]));
  await store.save(new Uint8Array([4, 5, 6, 7]));
  assert.deepEqual([...files.keys()], ['budget.db']);
  assert.deepEqual([...(await store.load())], [4, 5, 6, 7]);
  files.set('budget.db.new', files.get('budget.db')); files.delete('budget.db');   // cut off mid-swap
  assert.deepEqual([...(await store.load())], [4, 5, 6, 7]);
});
