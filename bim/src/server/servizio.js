// Servizio HTTP del BIM: senza stato e senza database. Contratto in progettazione/aura_bim.md, uso in bim/README.md.
import { createHash, timingSafeEqual } from 'node:crypto';
import fs from 'node:fs';
import fsp from 'node:fs/promises';
import http from 'node:http';
import os from 'node:os';
import path from 'node:path';
import { Transform } from 'node:stream';
import { pipeline } from 'node:stream/promises';
import { fileURLToPath } from 'node:url';
import busboy from 'busboy';
import { versioneServizio, versioniComponenti } from './versioni.js';
import { ErroreServizio } from './errori.js';
import { Esecutore } from './esecutore.js';
import { serviStatico } from './statico.js';

const RADICE = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const MODELLI_MASSIMI = 20;

const intero = (env, nome, predefinito, min = 1) => {
  const v = env[nome];
  if (v === undefined || v === '') return predefinito;
  const n = Number(v);
  if (!Number.isInteger(n) || n < min) throw new Error(`${nome} non valido: «${v}» (intero, almeno ${min})`);
  return n;
};

export function leggiConfigurazione(env = process.env) {
  return {
    porta: intero(env, 'BIM_PORTA', 8080, 0),
    chiave: env.BIM_API_KEY ?? '',
    parallele: intero(env, 'BIM_PARALLELE', 1),
    memoriaMb: intero(env, 'BIM_MEMORIA_MB', 4096, 256),
    tempoMassimoS: intero(env, 'BIM_TEMPO_MAX_S', 1800),
    tempoCaricamentoS: intero(env, 'BIM_TEMPO_CARICAMENTO_S', 900),
    massimoByte: intero(env, 'BIM_MASSIMO_MB', 1024) * 1024 * 1024,
    cartellaTemporanea: env.BIM_TMP || os.tmpdir(),
    cartellaWeb: env.BIM_WEB_DIR || path.join(RADICE, 'dist', 'web'),
    registra: (livello, messaggio, dettagli = '') => {
      if (livello === 'info' && /^(warn|warning|error|critical)$/i.test(env.LOG_LEVEL ?? '')) return;
      const riga = JSON.stringify({ quando: new Date().toISOString(), livello, messaggio, ...(dettagli ? { dettagli: String(dettagli) } : {}) });
      (livello === 'errore' ? process.stderr : process.stdout).write(`${riga}\n`);
    },
  };
}

function chiaveGiusta(data, attesa) {
  const h = (s) => createHash('sha256').update(String(s)).digest();
  return timingSafeEqual(h(data ?? ''), h(attesa));
}

function limita(massimo, conto = { byte: 0 }) {
  return new Transform({
    transform(b, _c, fine) {
      conto.byte += b.length;
      if (conto.byte > massimo) fine(new ErroreServizio(413, 'File troppo grande', `massimo ${Math.round(massimo / 1048576)} MB (BIM_MASSIMO_MB)`));
      else fine(null, b);
    },
  });
}

async function corpoSuFile(req, percorso, config) {
  const conto = { byte: 0 };
  const limite = limita(config.massimoByte, conto);
  // pipeline() sulla richiesta la distruggerebbe al primo errore, e con lei la risposta che spiega il rifiuto
  const interrotta = () => { if (!req.complete) limite.destroy(new ErroreServizio(499, 'Richiesta annullata')); };
  req.on('close', interrotta).on('error', interrotta);
  req.pipe(limite);
  try {
    await pipeline(limite, fs.createWriteStream(percorso));
  } finally {
    req.unpipe(limite);
    req.off('close', interrotta);
  }
  if (!conto.byte) throw new ErroreServizio(400, 'Corpo della richiesta vuoto');
}

/** Multipart: i file ammessi vanno su disco, i campi (piccoli) in memoria. Il limite vale per la somma dei file. */
async function multiparteSuFile(req, cartella, config, fileAmmesso, massimi = MODELLI_MASSIMI) {
  let bb;
  try {
    bb = busboy({ headers: req.headers, limits: { files: massimi, fields: 10, fieldSize: 1024 * 1024, parts: massimi + 10 } });
  } catch (e) {
    throw new ErroreServizio(400, 'Serve una richiesta multipart/form-data', e.message);
  }
  const campi = {}; const file = new Set(); const scritture = [];
  const conto = { byte: 0 };
  let errore = null;
  const ferma = (e) => { errore ??= e; req.unpipe(bb); bb.destroy(); };
  bb.on('file', (nome, flusso) => {
    flusso.on('error', () => {}); // un file scartato a metà non deve far cadere il servizio
    if (!fileAmmesso(nome) || file.has(nome)) { flusso.resume(); ferma(new ErroreServizio(400, `File «${nome}» inatteso o ripetuto`)); return; }
    file.add(nome);
    scritture.push(pipeline(flusso, limita(config.massimoByte, conto), fs.createWriteStream(path.join(cartella, nome))).catch(ferma));
  });
  bb.on('field', (nome, v, info) => {
    if (info.valueTruncated) ferma(new ErroreServizio(413, `Campo «${nome}» troppo lungo`));
    else campi[nome] = v;
  });
  bb.on('filesLimit', () => ferma(new ErroreServizio(400, `Troppi file: al massimo ${MODELLI_MASSIMI} modelli`)));
  await new Promise((risolvi) => {
    bb.on('close', risolvi);
    bb.on('error', (e) => { errore ??= new ErroreServizio(400, 'Richiesta multipart non valida', e.message); risolvi(); });
    req.on('aborted', () => { ferma(new ErroreServizio(499, 'Richiesta annullata')); });
    req.pipe(bb);
  });
  await Promise.allSettled(scritture);
  if (errore) throw errore;
  return { campi, file };
}

export function creaServizio(config = leggiConfigurazione()) {
  const esecutore = new Esecutore(config);

  /** Risposta JSON. Se il corpo non è stato letto tutto lo si scarta prima: molti client leggono la risposta solo dopo l'invio. */
  async function rispondi(req, res, codice, corpo, intestazioni = {}) {
    if (res.headersSent || res.destroyed) return;
    let completo = req.complete;
    if (!completo && !req.destroyed && req.headers.expect === undefined && !['GET', 'HEAD'].includes(req.method)) {
      await new Promise((risolvi) => {
        const t = setTimeout(risolvi, 20000);
        const fine = () => { clearTimeout(t); risolvi(); };
        req.once('end', fine).once('close', fine).once('error', fine);
        req.resume();
      });
      completo = req.complete;
    }
    if (res.destroyed) return;
    const testo = JSON.stringify(corpo);
    res.writeHead(codice, {
      'Content-Type': 'application/json; charset=utf-8', 'Content-Length': Buffer.byteLength(testo), 'Cache-Control': 'no-store',
      ...(completo ? {} : { Connection: 'close' }), ...intestazioni,
    });
    res.end(req.method === 'HEAD' ? undefined : testo);
  }

  async function lavora(req, res, prepara) {
    const libera = esecutore.prendiPosto();
    let cartella = null;
    let risultato = null;
    const annullo = new AbortController();
    const suChiusura = () => { if (!res.writableFinished) annullo.abort(); };
    res.on('close', suChiusura);
    try {
      const dichiarati = Number(req.headers['content-length']);
      if (dichiarati > config.massimoByte + 1024 * 1024) throw new ErroreServizio(413, 'File troppo grande', `massimo ${Math.round(config.massimoByte / 1048576)} MB (BIM_MASSIMO_MB)`);
      cartella = await fsp.mkdtemp(path.join(config.cartellaTemporanea, 'bim-'));
      if (/100-continue/i.test(req.headers.expect ?? '')) res.writeContinue();
      const lavoro = await prepara(cartella);
      const esito = await esecutore.esegui(cartella, { ...lavoro, massimoByte: config.massimoByte }, annullo.signal);
      risultato = { file: await fsp.open(esito.percorso), tipo: esito.tipo };
    } finally {
      res.off('close', suChiusura);
      // posto e cartella si liberano prima di rispondere: chi riceve il risultato può mandare subito il lavoro dopo
      // (il file resta leggibile finché è aperto)
      if (cartella) await fsp.rm(cartella, { recursive: true, force: true }).catch((e) => config.registra('errore', 'cartella temporanea non cancellata', e.message));
      libera();
    }
    const { size } = await risultato.file.stat();
    res.writeHead(200, { 'Content-Type': risultato.tipo, 'Content-Length': size, 'Cache-Control': 'no-store' });
    await pipeline(risultato.file.createReadStream(), res); // chiude anche il file
  }

  const api = {
    '/api/converti': (req, res) => lavora(req, res, async (cartella) => {
      if (/^multipart\//i.test(req.headers['content-type'] ?? '')) throw new ErroreServizio(415, 'Il corpo deve essere il file IFC grezzo, non multipart');
      await corpoSuFile(req, path.join(cartella, 'corpo'), config);
      return { tipo: 'converti' };
    }),
    '/api/clash': (req, res) => lavora(req, res, async (cartella) => {
      const { campi, file } = await multiparteSuFile(req, cartella, config, (n) => /^m\d{1,2}$/.test(n) || n === 'elementi', MODELLI_MASSIMI + 1);
      const quanti = file.size - Number(file.has('elementi')); // «elementi»: ids già scelti, un file perché possono essere tanti
      if (quanti > MODELLI_MASSIMI) throw new ErroreServizio(400, `Troppi file: al massimo ${MODELLI_MASSIMI} modelli`);
      const modelli = Array.from({ length: quanti }, (_, i) => `m${i}`);
      if (!modelli.length || modelli.some((n) => !file.has(n))) throw new ErroreServizio(400, 'Servono i modelli come file m0, m1, … senza salti');
      let parametri;
      try { parametri = JSON.parse(campi.parametri); } catch { throw new ErroreServizio(400, 'Il campo «parametri» manca o non è JSON'); }
      return { tipo: 'clash', modelli, parametri, elementi: file.has('elementi') };
    }),
    '/api/ids': (req, res) => lavora(req, res, async (cartella) => {
      const { campi, file } = await multiparteSuFile(req, cartella, config, (n) => n === 'ids' || /^m\d{1,2}$/.test(n), MODELLI_MASSIMI + 1);
      const modelli = Array.from({ length: file.size - (file.has('ids') ? 1 : 0) }, (_, i) => `m${i}`);
      if (!file.has('ids') || !modelli.length || modelli.some((n) => !file.has(n))) throw new ErroreServizio(400, 'Servono il file «ids» e i modelli m0, m1, … senza salti');
      let parametri;
      try { parametri = JSON.parse(campi.parametri ?? '{}'); } catch { throw new ErroreServizio(400, 'Il campo «parametri» non è JSON'); }
      return { tipo: 'ids', modelli, parametri };
    }),
    '/api/scrivi': (req, res) => lavora(req, res, async (cartella) => {
      const { file } = await multiparteSuFile(req, cartella, config, (n) => n === 'ifc' || n === 'richiesta', 2);
      if (file.size !== 2) throw new ErroreServizio(400, 'Servono i file «ifc» e «richiesta»');
      return { tipo: 'scrivi' };
    }),
    '/api/confronta': (req, res) => lavora(req, res, async (cartella) => {
      const { file } = await multiparteSuFile(req, cartella, config, (n) => n === 'prima' || n === 'dopo');
      if (file.size !== 2) throw new ErroreServizio(400, 'Servono i due indici come file «prima» e «dopo»');
      return { tipo: 'confronta' };
    }),
  };

  async function gestisci(req, res) {
    const inizio = performance.now();
    res.setHeader('X-Content-Type-Options', 'nosniff');
    const percorso = (req.url ?? '/').split('?', 1)[0];
    try {
      if (percorso === '/api' || percorso.startsWith('/api/')) {
        res.on('close', () => config.registra('info', `${req.method} ${percorso} ${res.headersSent ? res.statusCode : 499} ${Math.round(performance.now() - inizio)} ms`));
        // senza chiave configurata le API restano chiuse, non aperte a tutti
        if (!config.chiave) throw new ErroreServizio(503, 'Servizio BIM non configurato: manca BIM_API_KEY');
        if (!chiaveGiusta(req.headers['x-api-key'], config.chiave)) throw new ErroreServizio(401, 'Chiave del servizio BIM mancante o sbagliata');
        const f = Object.hasOwn(api, percorso) ? api[percorso] : null;
        if (!f) throw new ErroreServizio(404, 'Indirizzo sconosciuto');
        if (req.method !== 'POST') { res.setHeader('Allow', 'POST'); throw new ErroreServizio(405, 'Metodo non ammesso'); }
        await f(req, res);
        return;
      }
      if (req.method !== 'GET' && req.method !== 'HEAD') { res.setHeader('Allow', 'GET, HEAD'); throw new ErroreServizio(405, 'Metodo non ammesso'); }
      if (percorso === '/healthz') return void await rispondi(req, res, 200, { stato: 'ok', chiave: Boolean(config.chiave), in_corso: esecutore.inCorso, parallele: config.parallele });
      if (percorso === '/versione') return void await rispondi(req, res, 200, { servizio: versioneServizio(), componenti: versioniComponenti(), node: process.versions.node });
      if (percorso === '/bim3d') { res.writeHead(308, { Location: 'bim3d/' }).end(); return; }
      if (percorso.startsWith('/bim3d/')) {
        res.setHeader('Content-Security-Policy', "frame-ancestors 'self'");
        await serviStatico(req, res, config.cartellaWeb, percorso.slice('/bim3d/'.length));
        return;
      }
      throw new ErroreServizio(404, 'Indirizzo sconosciuto');
    } catch (e) {
      if (res.headersSent) { res.destroy(); return; }
      if (e instanceof ErroreServizio) {
        if (e.codice === 499) { res.destroy(); return; }
        await rispondi(req, res, e.codice, { errore: e.message, dettagli: e.dettagli }, e.codice === 429 ? { 'Retry-After': '15' } : {});
      } else if (e?.code === 'ENOSPC') {
        config.registra('errore', 'spazio temporaneo esaurito', e.message);
        await rispondi(req, res, 507, { errore: 'Spazio temporaneo esaurito sul servizio BIM', dettagli: null });
      } else if (e?.code === 'ERR_STREAM_PREMATURE_CLOSE' || e?.code === 'ECONNRESET') {
        res.destroy();
      } else {
        config.registra('errore', `${req.method} ${percorso}`, e?.stack ?? e);
        await rispondi(req, res, 500, { errore: 'Errore interno del servizio BIM', dettagli: null });
      }
    }
  }

  const gestore = (req, res) => { gestisci(req, res).catch((e) => { config.registra('errore', 'risposta fallita', e?.stack ?? e); res.destroy(); }); };
  const server = http.createServer({ requestTimeout: config.tempoCaricamentoS * 1000, headersTimeout: 30000 }, gestore);
  server.on('checkContinue', gestore); // con Expect: 100-continue un rifiuto arriva prima dell'invio del file
  server.timeout = 0;
  server.esecutore = esecutore;
  return server;
}
