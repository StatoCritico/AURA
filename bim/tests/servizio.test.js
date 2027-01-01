import assert from 'node:assert/strict';
import fs from 'node:fs';
import http from 'node:http';
import os from 'node:os';
import path from 'node:path';
import { Readable } from 'node:stream';
import { after, before, test } from 'node:test';
import { promisify } from 'node:util';
import { gzipSync } from 'node:zlib';
import yauzl from 'yauzl';
import yazl from 'yazl';
import { creaServizio, leggiConfigurazione } from '../src/server/servizio.js';
import { IFC, apri } from './aiuti.js';

const CHIAVE = 'chiave-di-prova';
const temporanea = fs.mkdtempSync(path.join(os.tmpdir(), 'bim-servizio-'));
const web = path.join(temporanea, 'web');
const lavori = path.join(temporanea, 'lavori');
const aperti = [];

async function avvia(cambi = {}) {
  const s = creaServizio({ ...leggiConfigurazione({}), chiave: CHIAVE, cartellaTemporanea: lavori, cartellaWeb: web, registra: () => {}, ...cambi });
  await new Promise((r) => { s.listen(0, '127.0.0.1', r); });
  aperti.push(s);
  const base = `http://127.0.0.1:${s.address().port}`;
  const posta = (p, body, intestazioni = {}) => fetch(base + p, { method: 'POST', body, headers: { 'X-API-Key': CHIAVE, ...intestazioni }, duplex: 'half' });
  return { base, posta, server: s };
}

async function leggiZip(dati) {
  const z = await promisify(yauzl.fromBuffer)(Buffer.from(dati), { lazyEntries: true });
  const file = {};
  await new Promise((risolvi, rifiuta) => {
    z.on('entry', async (v) => {
      const blocchi = [];
      for await (const b of await promisify(z.openReadStream.bind(z))(v)) blocchi.push(b);
      file[v.fileName] = Buffer.concat(blocchi);
      z.readEntry();
    }).on('end', risolvi).on('error', rifiuta);
    z.readEntry();
  });
  return file;
}

async function zip(voci) {
  const z = new yazl.ZipFile();
  for (const [nome, dati] of Object.entries(voci)) z.addBuffer(dati, nome);
  z.end();
  const blocchi = [];
  for await (const b of z.outputStream) blocchi.push(b);
  return Buffer.concat(blocchi);
}

const aspetta = async (f) => { for (let i = 0; i < 100 && !f(); i++) await new Promise((r) => { setTimeout(r, 50); }); assert.ok(f()); };

let s;
before(async () => {
  fs.mkdirSync(path.join(web, 'assets'), { recursive: true });
  fs.mkdirSync(lavori);
  fs.writeFileSync(path.join(web, 'index.html'), '<!doctype html><title>prova</title>');
  fs.writeFileSync(path.join(web, 'assets', 'app-abcdef12.js'), 'x'.repeat(5000));
  fs.writeFileSync(path.join(web, 'assets', 'web-ifc.wasm'), Buffer.from([0, 97, 115, 109]));
  fs.writeFileSync(path.join(temporanea, 'segreto.txt'), 'no');
  fs.symlinkSync(path.join(temporanea, 'segreto.txt'), path.join(web, 'collegamento.txt'));
  s = await avvia();
});
after(() => {
  for (const x of aperti) { x.esecutore.ferma(); x.closeAllConnections(); x.close(); }
  fs.rmSync(temporanea, { recursive: true, force: true });
});

test('salute e versione senza chiave', async () => {
  assert.equal((await (await fetch(`${s.base}/healthz`)).json()).stato, 'ok');
  const v = await (await fetch(`${s.base}/versione`)).json();
  assert.equal(v.componenti['@thatopen/fragments'], '3.6.2');
  assert.equal(v.componenti['@thatopen/components-front'], '3.6.2');
  assert.ok(Object.values(v.componenti).every((x) => /^\d/.test(x)), 'versioni esatte');
});

test('chiave: mancante, sbagliata, non configurata', async () => {
  for (const h of [{}, { 'X-API-Key': 'altra' }, { 'X-API-Key': `${CHIAVE}x` }]) {
    const r = await fetch(`${s.base}/api/converti`, { method: 'POST', body: 'x', headers: h });
    assert.equal(r.status, 401);
    assert.ok((await r.json()).errore);
  }
  const chiuso = await avvia({ chiave: '' });
  for (const k of ['', CHIAVE]) {
    assert.equal((await fetch(`${chiuso.base}/api/converti`, { method: 'POST', body: 'x', headers: { 'X-API-Key': k } })).status, 503);
  }
  assert.equal((await s.posta('/api/altro', 'x')).status, 404);
  assert.equal((await fetch(`${s.base}/api/converti`, { headers: { 'X-API-Key': CHIAVE } })).status, 405);
});

test('converti: IFC grezzo e ifczip', async () => {
  const r = await s.posta('/api/converti', fs.readFileSync(IFC('clash.ifc')));
  assert.equal(r.status, 200);
  assert.equal(r.headers.get('content-type'), 'application/zip');
  const f = await leggiZip(await r.arrayBuffer());
  assert.deepEqual(Object.keys(f).sort(), ['esito.json', 'indice.json', 'modello.frag']);
  const esito = JSON.parse(f['esito.json']);
  assert.equal(esito.statistiche.elementi, 19);
  assert.equal(esito.schema, 'IFC4');
  assert.match(esito.sha256, /^[0-9a-f]{64}$/);
  assert.equal(JSON.parse(f['indice.json']).elementi.length, 19);

  const z = await s.posta('/api/converti', fs.readFileSync(IFC('piedi.ifczip')));
  assert.equal(z.status, 200);
  assert.equal(JSON.parse((await leggiZip(await z.arrayBuffer()))['esito.json']).nome_in_archivio, 'piedi.ifc');
  assert.deepEqual(fs.readdirSync(lavori), [], 'cartelle temporanee cancellate');
});

test('converti: file rifiutati con un messaggio', async () => {
  const ifc = fs.readFileSync(IFC('piedi.ifc'));
  const casi = [
    [Buffer.from('ciao'), 422, /non è un IFC/], ['', 400, /vuoto/],
    [Buffer.from('<?xml version="1.0"?><ifcXML/>'), 422, /ifcXML/],
    [Buffer.from('ISO-10303-21;\nHEADER;\nrotto'), 422, /non si può convertire/],
    [await zip({ 'a.txt': Buffer.from('x') }), 422, /non contiene/], [await zip({ 'a.ifc': ifc, 'b.ifc': ifc }), 422, /più di un IFC/],
    [Buffer.concat([Buffer.from([0x50, 0x4b, 3, 4]), Buffer.alloc(100)]), 422, /rovinato/],
  ];
  for (const [corpo, codice, messaggio] of casi) {
    const r = await s.posta('/api/converti', corpo);
    const j = await r.json();
    assert.equal(r.status, codice, JSON.stringify(j));
    assert.match(j.errore, messaggio);
  }
});

test('ifczip bomba: fermato per dimensione e per compressione anomala', async () => {
  const bomba = await zip({ 'a.ifc': Buffer.alloc(40 * 1024 * 1024) });
  assert.ok(bomba.length < 100 * 1024);
  const r = await s.posta('/api/converti', bomba);
  assert.deepEqual([r.status, (await r.json()).errore], [422, 'Archivio .ifczip rifiutato: compressione anomala']);
  const piccolo = await avvia({ massimoByte: 1024 * 1024 });
  assert.equal((await piccolo.posta('/api/converti', bomba)).status, 413);
});

test('corpo troppo grande: con e senza Content-Length', async () => {
  const x = await avvia({ massimoByte: 100000 });
  assert.equal((await x.posta('/api/converti', Buffer.alloc(2 * 1024 * 1024))).status, 413);
  const flusso = Readable.toWeb(Readable.from((function* () { for (let i = 0; i < 40; i++) yield Buffer.alloc(10000); })()));
  const inizio = Date.now();
  assert.equal((await x.posta('/api/converti', flusso)).status, 413);
  assert.ok(Date.now() - inizio < 5000, 'il rifiuto arriva subito dopo il corpo');
});

test('limiti: parallelismo, tempo, memoria, connessione chiusa', async () => {
  const x = await avvia({ parallele: 1 });
  const lento = http.request(`${x.base}/api/converti`, { method: 'POST', headers: { 'X-API-Key': CHIAVE, 'Content-Length': 1000 } });
  lento.on('error', () => {});
  lento.write('ISO');
  await aspetta(() => x.server.esecutore.inCorso === 1);
  const r = await x.posta('/api/converti', fs.readFileSync(IFC('piedi.ifc')));
  assert.equal(r.status, 429);
  assert.ok(r.headers.get('retry-after'));
  lento.destroy(); // il posto si libera anche se il client sparisce
  await aspetta(() => x.server.esecutore.inCorso === 0);
  assert.equal((await x.posta('/api/converti', fs.readFileSync(IFC('piedi.ifc')))).status, 200);

  // client che chiude a conversione avviata: il figlio muore
  const interrotto = http.request(`${x.base}/api/converti`, { method: 'POST', headers: { 'X-API-Key': CHIAVE } });
  interrotto.on('error', () => {});
  interrotto.end(fs.readFileSync(IFC('clash.ifc')));
  await aspetta(() => x.server.esecutore.figli.size === 1);
  interrotto.destroy();
  await aspetta(() => x.server.esecutore.figli.size === 0 && x.server.esecutore.inCorso === 0);

  const breve = await avvia({ tempoMassimoS: 0.05 });
  assert.equal((await breve.posta('/api/converti', fs.readFileSync(IFC('clash.ifc')))).status, 504);
  const stretto = await avvia({ memoriaMb: 45 });
  const m = await stretto.posta('/api/converti', fs.readFileSync(IFC('clash.ifc')));
  assert.equal(m.status, 413);
  assert.match((await m.json()).errore, /memoria/);
  assert.deepEqual(fs.readdirSync(lavori), []);
});

test('clash via HTTP', async () => {
  const f = new FormData();
  f.set('m0', new Blob([(await apri('clash')).frag]), 'a.frag');
  f.set('m1', new Blob([(await apri('impianto')).frag]), 'b.frag');
  f.set('parametri', JSON.stringify({ tipo: 'rigido', tolleranza_mm: 10, gruppi: { a: { modelli: [0] }, b: { modelli: [1] } } }));
  const r = await s.posta('/api/clash', f);
  const j = await r.json();
  assert.equal(r.status, 200, JSON.stringify(j));
  assert.deepEqual([j.riepilogo.trovati, j.esiti[0].b.nome], [1, 'Tubo']);

  const errori = [
    [{ m0: 'non un frag', parametri: '{}' }, 422], [{ m0: 'x' }, 400], [{ m1: 'x', parametri: '{}' }, 400],
    [{ altro: 'x', parametri: '{}' }, 400], [{ m0: 'x', parametri: '{"tipo":"boh"}' }, 400],
  ];
  for (const [campi, codice] of errori) {
    const g = new FormData();
    for (const [k, v] of Object.entries(campi)) g.set(k, k === 'parametri' ? v : new Blob([v]));
    assert.equal((await s.posta('/api/clash', g)).status, codice, JSON.stringify(campi));
  }
  assert.equal((await s.posta('/api/clash', 'x')).status, 400);
});

test('IDS via HTTP', async () => {
  const ids = fs.readFileSync(new URL('./ids/condizioni.json', import.meta.url));
  const f = new FormData();
  f.set('m0', new Blob([(await apri('dati')).frag]), 'a.frag');
  f.set('ids', new Blob([ids]));
  f.set('parametri', JSON.stringify({ versioni: ['v'], file: 'a.ids' }));
  const r = await s.posta('/api/ids', f);
  const j = await r.json();
  assert.equal(r.status, 200, JSON.stringify(j));
  assert.deepEqual([j.riepilogo.specifiche.length, j.riepilogo.superate, j.esiti[0].versione], [33, 10, 'v']);
  const errori = [[{ m0: 'x', ids: '{}' }, 422], [{ m0: 'x' }, 400], [{ ids: '{}' }, 400], [{ m1: 'x', ids: '{}' }, 400], [{ m0: 'x', ids: 'no' }, 422], [{ m0: 'x', ids: '{}', parametri: 'no' }, 400]];
  for (const [campi, codice] of errori) {
    const g = new FormData();
    for (const [k, v] of Object.entries(campi)) g.set(k, k === 'parametri' ? v : new Blob([v]));
    assert.equal((await s.posta('/api/ids', g)).status, codice, JSON.stringify(campi));
  }
});

test('confronto via HTTP, anche con indici compressi', async () => {
  const f = new FormData();
  f.set('prima', new Blob([gzipSync(JSON.stringify((await apri('dati')).indice))]));
  f.set('dopo', new Blob([JSON.stringify((await apri('dati_v2')).indice)]));
  const j = await (await s.posta('/api/confronta', f)).json();
  assert.deepEqual([j.riepilogo.aggiunti, j.riepilogo.tolti, j.riepilogo.modificati], [1, 1, 1]);
});

test('visualizzatore statico', async () => {
  const pagina = await fetch(`${s.base}/bim3d/`);
  assert.equal(pagina.status, 200);
  assert.match(pagina.headers.get('content-type'), /text\/html/);
  assert.equal(pagina.headers.get('content-security-policy'), "frame-ancestors 'self'");
  assert.equal(pagina.headers.get('cache-control'), 'no-cache');
  const script = await fetch(`${s.base}/bim3d/assets/app-abcdef12.js?x=1`);
  assert.equal((await script.text()).length, 5000);
  assert.equal(script.headers.get('content-encoding'), 'gzip');
  assert.match(script.headers.get('cache-control'), /immutable/);
  assert.equal((await fetch(`${s.base}/bim3d/assets/app-abcdef12.js`, { headers: { 'If-None-Match': script.headers.get('etag') } })).status, 304);
  assert.equal((await fetch(`${s.base}/bim3d/assets/web-ifc.wasm`)).headers.get('content-type'), 'application/wasm');
  for (const p of ['/bim3d/..%2fsegreto.txt', '/bim3d/%2e%2e/segreto.txt', '/bim3d/collegamento.txt', '/bim3d/manca.js', '/bim3d/a%00b']) {
    assert.equal((await fetch(s.base + p)).status, 404, p);
  }
  const senza = await avvia({ cartellaWeb: path.join(temporanea, 'manca') });
  const r = await fetch(`${senza.base}/bim3d/`);
  assert.equal(r.status, 404);
  assert.match(await r.text(), /non costruito/);
  assert.equal((await fetch(`${senza.base}/healthz`)).status, 200);
});

test('scrivi: legge i dati, corregge e restituisce l’IFC nuovo', async () => {
  const MURO = '0ptC4ay7HORRONSjvYg4sM';
  const manda = (richiesta, ifc = fs.readFileSync(IFC('dati.ifc'))) => {
    const f = new FormData();
    if (ifc) f.set('ifc', new Blob([ifc]));
    f.set('richiesta', new Blob([typeof richiesta === 'string' ? richiesta : JSON.stringify(richiesta)]));
    return s.posta('/api/scrivi', f);
  };
  const letto = await (await manda({ modo: 'leggi', guid: [MURO], proprieta: [['Pset_WallCommon', 'FireRating']] })).json();
  assert.equal(letto.elementi[MURO].proprieta[0].v, 'REI 120');
  const r = await manda({ modo: 'scrivi', modifiche: [{ guid: MURO, attributi: { Name: 'Nuovo' } }] });
  assert.equal(r.status, 200);
  const z = await leggiZip(await r.arrayBuffer());
  assert.deepEqual(Object.keys(z).sort(), ['corretto.ifc', 'esito.json']);
  assert.match(z['corretto.ifc'].toString('latin1'), /'Nuovo',\$,\$,#53,#54,'M-001'/);
  assert.equal(JSON.parse(z['esito.json']).attributi, 1);
  for (const [a, stato] of [[['{'], 400], [[{ modo: 'altro' }], 400], [[{ modo: 'leggi', guid: [] }], 400], [[{ modo: 'leggi', guid: [MURO] }, 'non è un IFC'], 422],
    [[{ modo: 'scrivi', modifiche: [{ guid: MURO, attributi: { LongName: 'x' } }] }], 422], [[{ modo: 'leggi', guid: [MURO] }, null], 400]]) {
    const x = await manda(...a);
    assert.equal(x.status, stato, JSON.stringify(a).slice(0, 80));
    assert.ok((await x.json()).errore);
  }
  assert.deepEqual(fs.readdirSync(lavori), [], 'niente resti');
});
