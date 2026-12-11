/* Budget on the phone.
 *
 * The page asks /api/... for everything, the same as it asks the server. On the phone there's no
 * server, so this script answers those requests itself: it starts Pyodide (Python built for the
 * browser), loads the server's own Python code into it and hands each request to that code.
 * The money math is the same code the server runs, not a copy.
 *
 * The budget is one SQLite file. It's read from the phone's storage when the app opens and saved
 * back after any request that changed it.
 */
(function () {
  'use strict';

  var DB_PATH = '/data/budget.db';

  function toBase64(bytes) {
    var s = '';
    for (var i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
    return btoa(s);
  }
  function fromBase64(b64) {
    var s = atob(b64), out = new Uint8Array(s.length);
    for (var i = 0; i < s.length; i++) out[i] = s.charCodeAt(i);
    return out;
  }
  function same(a, b) {
    if (!a || !b || a.length !== b.length) return false;
    for (var i = 0; i < a.length; i++) if (a[i] !== b[i]) return false;
    return true;
  }

  /* Where the budget file is kept. In the iPhone app: the app's own Library folder, through
   * Capacitor's Filesystem plugin (iOS encrypts it while the phone is locked). In a desktop
   * browser, for testing: IndexedDB. */
  function nativeStorage(cap) {
    var dir = 'LIBRARY', name = 'budget.db', next = 'budget.db.new';
    function read(path) {
      return cap.nativePromise('Filesystem', 'readFile', { path: path, directory: dir })
        .then(function (r) { return fromBase64(r.data); }, function () { return null; });
    }
    return {
      load: function () {
        return read(name).then(function (bytes) { return bytes || read(next); });   // a save cut off halfway leaves .new
      },
      save: function (bytes) {
        // Write the new copy beside the old one, then swap it in, so the budget is never half written.
        function swap() { return cap.nativePromise('Filesystem', 'rename', { from: next, to: name, directory: dir, toDirectory: dir }); }
        return cap.nativePromise('Filesystem', 'writeFile', { path: next, directory: dir, data: toBase64(bytes) })
          .then(function () {
            return swap().catch(function () {   // where a rename won't replace a file: remove the old one first
              return cap.nativePromise('Filesystem', 'deleteFile', { path: name, directory: dir }).then(swap);
            });
          });
      }
    };
  }
  function browserStorage(idb) {
    function store(mode, fn) {
      return new Promise(function (resolve, reject) {
        var open = idb.open('budget-phone', 1);
        open.onupgradeneeded = function () { open.result.createObjectStore('files'); };
        open.onerror = function () { reject(open.error); };
        open.onsuccess = function () {
          var tx = open.result.transaction('files', mode), req = fn(tx.objectStore('files'));
          tx.oncomplete = function () { resolve(req.result); };
          tx.onerror = function () { reject(tx.error); };
        };
      });
    }
    return {
      load: function () { return store('readonly', function (s) { return s.get('budget.db'); }).then(function (b) { return b || null; }); },
      save: function (bytes) { return store('readwrite', function (s) { return s.put(bytes, 'budget.db'); }); }
    };
  }

  /* opts: loadPyodide, indexURL, asset(path) -> Promise<Uint8Array>, wheel(name) -> url or path,
   *       storage {load, save} */
  function createServer(opts) {
    var py = null, request = null, saved = null, queue = Promise.resolve();

    var ready = (async function () {
      var manifest = JSON.parse(new TextDecoder().decode(await opts.asset('py/manifest.json')));
      py = await opts.loadPyodide({ indexURL: opts.indexURL });
      await py.loadPackage(manifest.wheels.map(opts.wheel), { messageCallback: function () {} });
      for (var i = 0; i < manifest.files.length; i++) {
        var f = manifest.files[i], target = '/src/' + f;
        py.FS.mkdirTree(target.slice(0, target.lastIndexOf('/')));
        py.FS.writeFile(target, await opts.asset('py/' + f));
      }
      py.FS.mkdirTree('/data');
      saved = await opts.storage.load();
      if (saved) py.FS.writeFile(DB_PATH, saved);
      await py.runPythonAsync('import sys\nsys.path.insert(0, "/src")\nimport phone\nphone.start()');
      request = py.globals.get('phone').request;
      await keep();   // a brand new budget, or one just upgraded to a newer layout
    })();

    async function keep() {
      var now = py.FS.readFile(DB_PATH);
      if (same(now, saved)) return;
      await opts.storage.save(now);
      saved = now;
    }

    function handle(method, path, body) {
      var run = queue.then(async function () {
        await ready;
        var out = JSON.parse(await request(method, path, typeof body === 'string' ? body : undefined));
        await keep();
        return { status: out[0], headers: out[1], text: out[2] };
      });
      queue = run.catch(function () {});
      return run;
    }
    return { ready: ready, request: handle };
  }

  var root = typeof globalThis !== 'undefined' ? globalThis : window;
  root.BudgetPhone = { createServer: createServer, nativeStorage: nativeStorage, browserStorage: browserStorage };

  // In the app's page: answer /api requests here instead of over the network.
  if (typeof document === 'undefined') return;
  var mode = document.querySelector('meta[name="budget-mode"]');
  if (!mode || mode.content !== 'phone') return;

  var base = new URL('/', location.href).href;
  var cap = root.Capacitor;
  var server = createServer({
    loadPyodide: function (o) { return import(base + 'pyodide/pyodide.mjs').then(function (m) { return m.loadPyodide(o); }); },
    indexURL: base + 'pyodide/',
    asset: function (path) {
      return fetch(base + path).then(function (r) {
        if (!r.ok) throw new Error('Missing ' + path);
        return r.arrayBuffer();
      }).then(function (b) { return new Uint8Array(b); });
    },
    wheel: function (name) { return base + 'pyodide/wheels/' + name; },
    storage: cap && cap.isNativePlatform && cap.isNativePlatform() ? nativeStorage(cap) : browserStorage(root.indexedDB)
  });

  // Starting Python takes a few seconds. Say so, instead of showing an empty page.
  document.addEventListener('DOMContentLoaded', function () {
    var note = document.createElement('div');
    note.setAttribute('role', 'status');
    note.textContent = 'Opening your budget\u2026';
    note.style.cssText = 'position:fixed;inset:0;display:flex;align-items:center;justify-content:center;'
      + 'font:17px -apple-system,system-ui,sans-serif;background:Canvas;color:CanvasText;z-index:2147483647';
    document.body.appendChild(note);
    server.ready.then(function () {}, function () {}).then(function () { note.remove(); });
  });

  var realFetch = root.fetch.bind(root);
  root.fetch = function (input, init) {
    var url = new URL(typeof input === 'string' ? input : input.url, location.href);
    if (url.origin !== location.origin || url.pathname.indexOf('/api/') !== 0) return realFetch(input, init);
    var method = (init && init.method) || (typeof input === 'string' ? 'GET' : input.method);
    return server.request(method, url.pathname + url.search, init && init.body).then(function (r) {
      var empty = r.status === 204 || r.status === 304;
      return new Response(empty ? null : r.text, { status: r.status, headers: r.headers });
    }, function (e) {
      console.error(e);
      var msg = 'The budget couldn’t open on this phone (' + (e && e.message ? e.message.split('\n').pop() : e) + ').';
      return new Response(JSON.stringify({ detail: msg }), { status: 503, headers: { 'Content-Type': 'application/json' } });
    });
  };
})();
