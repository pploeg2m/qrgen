// Runs template_designer.html's own script in node with a stubbed page and
// calls its real save code. The tests use it to get what the designer writes:
// the paper file and the two PDFs.
//
//   node designer_headless.js <template_designer.html> <settings.json | -> <outdir>
//
// <settings.json> is loaded as "Load settings" would load it (it may be
// partial); "-" keeps the defaults. STORED=<file> in the environment is what
// the browser's store holds when the designer starts.
const fs = require('fs'), vm = require('vm'), path = require('path');
const [html, settingsIn, outDir] = process.argv.slice(2);
let src = fs.readFileSync(html, 'utf8').match(/<script>([\s\S]*)<\/script>/)[1];

// The UI code sits in the else-branch of "if (typeof document === 'undefined')".
// Lift it to the top level so its functions can be called from here.
const open = /if \(typeof document === 'undefined'\) \{[\s\S]*?\n\} else \{\n/;
if (!open.test(src)) throw new Error('headless branch not found');
src = src.replace(open, '');
const last = src.lastIndexOf('}');
src = src.slice(0, last) + src.slice(last + 1);

const stub = () => new Proxy(function () {}, {
  get: (t, k) => k === Symbol.toPrimitive ? () => '' : k === 'length' ? 0 : k === 'then' ? undefined : stub(),
  apply: () => stub(), set: () => true, construct: () => stub() });
const stored = process.env.STORED ? fs.readFileSync(process.env.STORED, 'utf8') : null;
const ctx = { document: stub(), window: stub(), navigator: stub(),
  localStorage: { getItem: () => stored, setItem() {} },
  URL, Blob, console, setTimeout, alert() {}, confirm: () => true, atob, btoa, Uint8Array, TextEncoder, Image: stub() };
vm.createContext(ctx);
let initError = null;
try { vm.runInContext(src, ctx); } catch (e) { initError = e.message; }

const res = vm.runInContext(`(function (raw) {
  const fromStore = { paper: S.cli.paper, cli: { ...S.cli } };
  if (raw) S = adopt(JSON.parse(raw));
  const out = { name: SETTINGS_FILE, json: settingsJson(), cliPaper: S.cli.paper, fromStore };
  for (const side of ['front', 'back']) out[side] = { name: S[side].file, data: pdfFor(side) };
  return out;
})`, ctx)(settingsIn && settingsIn !== '-' ? fs.readFileSync(settingsIn, 'utf8') : null);

fs.mkdirSync(outDir, { recursive: true });
fs.writeFileSync(path.join(outDir, res.name), res.json);
for (const side of ['front', 'back']) {
  const d = res[side].data;
  fs.writeFileSync(path.join(outDir, res[side].name), typeof d === 'string' ? Buffer.from(d, 'latin1') : Buffer.from(d.buffer || d));
}
console.log(JSON.stringify({ initError, savedAs: res.name, cliPaper: res.cliPaper, cliPaperFromStore: res.fromStore.paper, cliFromStore: res.fromStore.cli,
  front: res.front.name, back: res.back.name, bytes: res.json.length }));
