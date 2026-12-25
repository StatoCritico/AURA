// Il visualizzatore costruito da vite (dist/web), servito sotto /bim3d/.
import fs from 'node:fs';
import path from 'node:path';
import { pipeline } from 'node:stream';
import { createGzip } from 'node:zlib';

const TIPI = {
  '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.mjs': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8', '.json': 'application/json; charset=utf-8', '.map': 'application/json; charset=utf-8',
  '.wasm': 'application/wasm', '.svg': 'image/svg+xml', '.png': 'image/png', '.jpg': 'image/jpeg', '.webp': 'image/webp',
  '.ico': 'image/x-icon', '.woff': 'font/woff', '.woff2': 'font/woff2', '.ttf': 'font/ttf', '.txt': 'text/plain; charset=utf-8',
  '.hdr': 'application/octet-stream', '.exr': 'application/octet-stream', '.frag': 'application/octet-stream',
};
const COMPRIMIBILI = new Set(['.html', '.js', '.mjs', '.css', '.json', '.map', '.wasm', '.svg', '.ttf', '.txt']);

export async function serviStatico(req, res, radice, relativo) {
  const manca = (codice, testo) => { res.writeHead(codice, { 'Content-Type': 'text/plain; charset=utf-8', 'Cache-Control': 'no-store' }).end(testo); };
  let nome;
  try { nome = decodeURIComponent(relativo); } catch { return manca(400, 'Indirizzo non valido'); }
  if (nome === '' || nome.endsWith('/')) nome += 'index.html';
  const percorso = path.resolve(radice, nome);
  if (nome.includes('\0') || !percorso.startsWith(path.resolve(radice) + path.sep)) return manca(404, 'Non trovato');
  let info;
  try {
    // il file vero, dopo gli eventuali collegamenti, deve restare nella cartella
    const vero = await fs.promises.realpath(percorso);
    if (!vero.startsWith((await fs.promises.realpath(radice)) + path.sep)) return manca(404, 'Non trovato');
    info = await fs.promises.stat(vero);
  } catch { info = null; }
  if (!info?.isFile()) {
    return manca(404, fs.existsSync(path.join(radice, 'index.html')) ? 'Non trovato' : 'Visualizzatore non costruito in questa installazione del servizio BIM');
  }
  const est = path.extname(percorso).toLowerCase();
  const etag = `W/"${info.size.toString(16)}-${Math.floor(info.mtimeMs).toString(16)}"`;
  const intestazioni = {
    'Content-Type': TIPI[est] ?? 'application/octet-stream', ETag: etag, Vary: 'Accept-Encoding',
    'Cache-Control': /(^|\/)assets\/.*-[\w-]{8,}\.\w+$/.test(nome) ? 'public, max-age=31536000, immutable' : 'no-cache',
  };
  if (req.headers['if-none-match'] === etag) return void res.writeHead(304, intestazioni).end();
  const gzip = COMPRIMIBILI.has(est) && info.size > 1024 && /\bgzip\b/.test(req.headers['accept-encoding'] ?? '');
  if (gzip) intestazioni['Content-Encoding'] = 'gzip'; else intestazioni['Content-Length'] = info.size;
  res.writeHead(200, intestazioni);
  if (req.method === 'HEAD') return void res.end();
  const flussi = [fs.createReadStream(percorso), ...(gzip ? [createGzip({ level: 5 })] : []), res];
  pipeline(flussi, () => {});
}
