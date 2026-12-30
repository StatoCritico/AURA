// Le parti di nginx che contano per l'insieme di prova: file dell'app, /api e /bim3d/ con le intestazioni e i limiti letti da
// frontend/nginx-locale.conf (se cambia la configurazione vera, cambia anche qui).
//   PORTA, API, BIM, WEB (cartella build/web)
import fs from 'node:fs';
import http from 'node:http';
import path from 'node:path';

const { PORTA = '8500', API = 'http://127.0.0.1:8501', BIM = 'http://127.0.0.1:8502', WEB } = process.env;
const conf = fs.readFileSync(new URL('../../../../frontend/nginx-locale.conf', import.meta.url), 'utf8');
const bimCsp = /default "(default-src[^"]+)"/.exec(conf)[1];
const blocco = (inizio) => {
  const i = conf.indexOf(inizio);
  if (i < 0) throw new Error(`Blocco non trovato in nginx-locale.conf: ${inizio}`);
  return conf.slice(i, conf.indexOf('\n    }', i));
};
const intestazioni = (testo) => Object.fromEntries([...testo.matchAll(/add_header (\S+) (?:"([^"]*)"|(\S+)) always;/g)]
  .map(([, n, a, b]) => [n, a ?? (b === '$bim_csp' ? bimCsp : b)]));
const sito = intestazioni(conf.slice(conf.indexOf('# Intestazioni di sicurezza'), conf.indexOf('gzip on;')));
const statici = { 'Cache-Control': 'no-cache', 'X-Content-Type-Options': 'nosniff' };
const api = intestazioni(blocco('location /api/ {'));
const bim = intestazioni(blocco('location ^~ /bim3d/ {'));
const cornici = ['/editor/', '/mappa3d/'].map((p) => [p, intestazioni(blocco(`location ^~ ${p} {`))]);
const massimo = Number(/client_max_body_size (\d+)m;/.exec(blocco('location /api/ {'))[1]) * 1048576;
const TIPI = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.mjs': 'text/javascript', '.css': 'text/css', '.json': 'application/json',
  '.wasm': 'application/wasm', '.svg': 'image/svg+xml', '.png': 'image/png', '.ttf': 'font/ttf', '.otf': 'font/otf' };

function inoltra(req, res, verso, aggiunte, togli = []) {
  const testate = { ...req.headers, 'x-forwarded-for': '127.0.0.1', 'x-forwarded-proto': 'http' };
  for (const t of togli) delete testate[t];
  const r = http.request(verso + req.url, { method: req.method, headers: testate }, (a) => {
    const nomi = new Set(Object.keys(aggiunte).map((n) => n.toLowerCase()));
    // nginx aggiunge le sue intestazioni a quelle dell'API; per /bim3d/ nasconde prima quelle del servizio
    const sue = Object.fromEntries(Object.entries(a.headers).filter(([n]) => !(togli.length && nomi.has(n))));
    for (const [n, v] of Object.entries(aggiunte)) sue[n.toLowerCase()] = sue[n.toLowerCase()] ? [].concat(sue[n.toLowerCase()], v) : v;
    res.writeHead(a.statusCode, sue);
    a.pipe(res);
  });
  r.setTimeout(180_000, () => r.destroy(new Error('tempo scaduto')));
  r.on('error', () => { if (!res.headersSent) res.writeHead(502, aggiunte); res.end('Il servizio non risponde.\n'); });
  res.on('close', () => r.destroy());
  req.pipe(r);
}

http.createServer((req, res) => {
  const p = decodeURIComponent(new URL(req.url, 'http://x').pathname);
  if (p.startsWith('/api/')) {
    if (Number(req.headers['content-length'] ?? 0) > massimo) { res.writeHead(413, api); res.end('413'); return; }
    inoltra(req, res, API, api);
  } else if (p.startsWith('/bim3d/')) {
    if (!['GET', 'HEAD'].includes(req.method)) { res.writeHead(405, bim); res.end('Metodo non ammesso.\n'); return; }
    inoltra(req, res, BIM, bim, ['cookie', 'authorization']);
  } else if (p === '/config.json') {
    res.writeHead(200, { ...statici, 'Content-Type': 'application/json' });
    res.end(JSON.stringify({ API_URL: '', LOG_LEVEL: 'INFO', SORGENTE_URL: '', LOGO: false }));
  } else {
    const file = path.join(WEB, path.normalize(p));
    const cornice = cornici.find(([c]) => p.startsWith(c));
    const vero = file.startsWith(path.resolve(WEB)) && fs.existsSync(file) && fs.statSync(file).isFile();
    if (cornice && !vero) { res.writeHead(404); res.end(); return; }
    const f = vero ? file : path.join(WEB, 'index.html');
    const est = path.extname(f);
    res.writeHead(200, { 'Content-Type': TIPI[est] ?? 'application/octet-stream', 'Content-Length': fs.statSync(f).size,
      ...(cornice ? cornice[1] : p === '/' || !vero ? { ...sito, 'Cache-Control': 'no-cache' } : statici) });
    fs.createReadStream(f).pipe(res);
  }
}).listen(Number(PORTA), '127.0.0.1', () => console.log(`AURA di prova: http://localhost:${PORTA}/`));
