// Builds mobile/www from the app's own screens in app/static, the same way the server serves them:
// the numbered files in app/static/js are joined in order into /static/app.js, and index.html
// becomes the start page. Run it with `npm run build` from the mobile folder.
import { cpSync, mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { createHash } from 'node:crypto';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const staticDir = join(here, '..', '..', 'app', 'static');
const www = join(here, '..', 'www');

rmSync(www, { recursive: true, force: true });
mkdirSync(join(www, 'static'), { recursive: true });

// Everything in app/static except the loose js folder and the page itself.
for (const name of readdirSync(staticDir)) {
  if (name === 'js' || name === 'index.html') continue;
  cpSync(join(staticDir, name), join(www, 'static', name), { recursive: true });
}

const appJs = readdirSync(join(staticDir, 'js')).filter((f) => f.endsWith('.js')).sort()
  .map((f) => readFileSync(join(staticDir, 'js', f), 'utf8')).join('');
writeFileSync(join(www, 'static', 'app.js'), appJs);

const build = createHash('sha256').update(appJs).digest('hex').slice(0, 12);
const page = readFileSync(join(staticDir, 'index.html'), 'utf8')
  .replace('<head>', `<head>\n<meta name="build" content="${build}">\n<meta name="budget-mode" content="phone">`);
writeFileSync(join(www, 'index.html'), page);
cpSync(join(staticDir, 'favicon.ico'), join(www, 'favicon.ico'));

console.log(`Built mobile/www (app.js ${appJs.length} bytes, build ${build}).`);
