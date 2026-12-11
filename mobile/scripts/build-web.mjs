// Builds mobile/www, everything the iPhone app shows and runs, from the server's own code.
// Run it with `npm run build` from the mobile folder.
//
//   www/index.html, www/static/  the app's screens from app/static, the same way the server serves
//                                them: the numbered files in app/static/js joined in order into app.js
//   www/static/phone.js          answers the screens' /api requests on the phone (mobile/web/phone.js)
//   www/py/                      the server's Python code (app/) and mobile/py/phone.py, run on the phone
//   www/pyodide/                 Pyodide, Python built for the browser, and the Python packages the
//                                server's code needs (mobile/py/wheels.json, downloaded once and checked)
import { cpSync, existsSync, mkdirSync, readdirSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const mobile = join(here, '..');
const appDir = join(mobile, '..', 'app');
const staticDir = join(appDir, 'static');
const www = join(mobile, 'www');
const sha256 = (data) => createHash('sha256').update(data).digest('hex');

rmSync(www, { recursive: true, force: true });
mkdirSync(join(www, 'static'), { recursive: true });

// ---- the screens ----
for (const name of readdirSync(staticDir)) {   // everything but the loose js folder and the page itself
  if (name === 'js' || name === 'index.html') continue;
  cpSync(join(staticDir, name), join(www, 'static', name), { recursive: true });
}
const jsFiles = readdirSync(join(staticDir, 'js')).filter((f) => f.endsWith('.js')).sort();
const appJs = jsFiles.map((f) => readFileSync(join(staticDir, 'js', f), 'utf8')).join('');
writeFileSync(join(www, 'static', 'app.js'), appJs);
cpSync(join(mobile, 'web', 'phone.js'), join(www, 'static', 'phone.js'));

// The same fingerprint the server works out (BUILD in app/core.py). The page and the Python code
// on the phone must agree on it, or the page thinks it's an old copy and reloads.
const indexHtml = readFileSync(join(staticDir, 'index.html'));
const build = createHash('sha256').update(indexHtml).update(appJs, 'utf8')
  .update(readFileSync(join(staticDir, 'app.css'))).update(readFileSync(join(staticDir, 'look.js')))
  .digest('hex').slice(0, 12);
const page = indexHtml.toString('utf8').replace('<head>', `<head>\n<meta name="build" content="${build}">\n`
  + '<meta name="budget-mode" content="phone">\n<script src="/static/phone.js"></script>');
writeFileSync(join(www, 'index.html'), page);
cpSync(join(staticDir, 'favicon.ico'), join(www, 'favicon.ico'));

// ---- the server's Python code ----
const pyFiles = readdirSync(appDir).filter((f) => f.endsWith('.py')).sort().map((f) => `app/${f}`);
// app/core.py reads these when it starts, to build the page and its fingerprint
pyFiles.push('app/static/index.html', 'app/static/app.css', 'app/static/look.js', ...jsFiles.map((f) => `app/static/js/${f}`));
for (const f of pyFiles) {
  mkdirSync(dirname(join(www, 'py', f)), { recursive: true });
  cpSync(join(mobile, '..', f), join(www, 'py', f));
}
cpSync(join(mobile, 'py', 'phone.py'), join(www, 'py', 'phone.py'));
pyFiles.push('phone.py');

// ---- Pyodide and the Python packages ----
const pyodideDir = join(mobile, 'node_modules', 'pyodide');
const wanted = JSON.parse(readFileSync(join(mobile, 'py', 'wheels.json'), 'utf8'));
const installed = JSON.parse(readFileSync(join(pyodideDir, 'package.json'), 'utf8')).version;
if (installed !== wanted.pyodide) throw new Error(`wheels.json is for Pyodide ${wanted.pyodide}, but ${installed} is installed. Run npm ci.`);
mkdirSync(join(www, 'pyodide', 'wheels'), { recursive: true });
for (const f of ['pyodide.mjs', 'pyodide.asm.mjs', 'pyodide.asm.wasm', 'python_stdlib.zip', 'pyodide-lock.json']) {
  cpSync(join(pyodideDir, f), join(www, 'pyodide', f));
}
const cache = join(mobile, '.cache', 'wheels');
mkdirSync(cache, { recursive: true });
for (const w of wanted.wheels) {
  const kept = join(cache, w.file);
  if (!existsSync(kept) || sha256(readFileSync(kept)) !== w.sha256) {
    console.log(`Downloading ${w.file}`);
    const res = await fetch(w.url);
    if (!res.ok) throw new Error(`Couldn't download ${w.file} (HTTP ${res.status}).`);
    const data = Buffer.from(await res.arrayBuffer());
    if (sha256(data) !== w.sha256) throw new Error(`${w.file} didn't match its SHA-256 in wheels.json. Not using it.`);
    writeFileSync(kept + '.part', data);
    renameSync(kept + '.part', kept);
  }
  cpSync(kept, join(www, 'pyodide', 'wheels', w.file));
}

writeFileSync(join(www, 'py', 'manifest.json'), JSON.stringify({ build, files: pyFiles, wheels: wanted.wheels.map((w) => w.file) }, null, 1));
console.log(`Built mobile/www (app.js ${appJs.length} bytes, build ${build}, ${pyFiles.length} Python files, ${wanted.wheels.length} packages).`);
