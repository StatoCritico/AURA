// Server finto per le prove del visualizzatore: converte gli IFC sintetici con il codice del servizio, serve
// dist/web sotto /bim3d/ con la CSP di produzione e risponde alle API di AURA che il visualizzatore usa.
//
//   node tests/web/server_finto.mjs [porta] [altro.ifc …]      poi http://localhost:<porta>/
//
// Gli IFC in più (modelli veri, solo in locale) si passano come argomenti e non entrano nel repository.
import { execFileSync } from 'node:child_process';
import { createHash, randomUUID } from 'node:crypto';
import fs from 'node:fs';
import http from 'node:http';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const qui = path.dirname(fileURLToPath(import.meta.url));
const bim = path.resolve(qui, '../..');
// il codice del servizio sta nello stesso pacchetto; BIM_SERVER serve finché i due rami sono separati
const servizio = process.env.BIM_SERVER ?? path.join(bim, 'src/server');
const cartella = process.env.BIM_PROVE ?? path.join(os.tmpdir(), 'aura_bim_prove');
export const CSP = "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self' blob:; style-src 'self' 'unsafe-inline'; "
  + "connect-src 'self' https://tile.openstreetmap.org https://geoportale.agea.gov.it https://eugenio.statocritico.it; img-src 'self' data: blob:; font-src 'self'; frame-src 'self'; frame-ancestors 'self'; base-uri 'none'; form-action 'self'";

const carica = (nome) => import(pathToFileURL(path.join(servizio, nome)).href);
const TIPI = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.css': 'text/css', '.wasm': 'application/wasm', '.map': 'application/json' };

/** Converte in un processo a parte: la memoria della conversione non resta al server. */
export function converti(ifc) {
  const impronta = createHash('sha256').update(fs.readFileSync(ifc)).digest('hex').slice(0, 12);
  const uscita = path.join(cartella, `${path.basename(ifc, '.ifc')}-${impronta}`);
  if (!fs.existsSync(path.join(uscita, 'indice.json'))) {
    fs.mkdirSync(uscita, { recursive: true });
    execFileSync(process.execPath, [fileURLToPath(import.meta.url), '--converti', ifc, uscita], { stdio: 'inherit' });
  }
  return uscita;
}

// ---- dintorni finti: una sede, un archivio con una cella di edifici, tessere di un colore solo --------------
// CONTESTO_VERO=lat,lon prova invece le fonti vere (EuGEnio, AGEA, OpenStreetMap) attorno a quel punto.
const VERO = process.env.CONTESTO_VERO?.split(',').map(Number);
const [LAT, LON] = VERO ?? [44.405, 12.205];
const mappa3d = path.join(bim, '../frontend/src/web/mappa3d');
const metri = (e, n) => [LON + e / (111320 * Math.cos((LAT * Math.PI) / 180)), LAT + n / 110574];
const casa = (id, e, n, l, p, gronda, altro = {}) => ({ type: 'Feature',
  properties: { id, edificio: id, gronda, colmo: null, h: gronda, ...altro },
  geometry: { type: 'Polygon', coordinates: [[[e, n], [e + l, n], [e + l, n + p], [e, n + p], [e, n]].map(([x, y]) => metri(x, y))] } });
/** «sopra» sta al posto del modello; gli altri attorno */
export const EDIFICI = [casa('sopra', -4, -3, 8, 6, 6), casa('nord', -10, 40, 20, 10, 9), casa('est', 60, -5, 12, 12, 7), casa('sud', -8, -60, 30, 9, 4)];
const cellaDi = (x) => Math.floor(x / 0.01 + 1e-9);
const ARCHIVIO = '/edifici3d/prova/';
function dintorni(p, porta) {
  if (p === '/edifici3d/archivi.json') return { archivi: [{ base: ARCHIVIO, nome: 'Prova', attribuzione: 'Edifici di prova', riquadro: [LON - 0.05, LAT - 0.05, LON + 0.05, LAT + 0.05] }] };
  if (p === `${ARCHIVIO}indice.json`) return { cella: 0.01, nomi_celle: [`${cellaDi(LON)}_${cellaDi(LAT)}`] };
  if (p === `${ARCHIVIO}contesto/${cellaDi(LON)}_${cellaDi(LAT)}.json`) return { type: 'FeatureCollection', features: EDIFICI };
  if (p === '/api/v1/patrimonio/mappa/tetti') return { tetti: {}, modificabile: false };
  if (p === '/api/v1/patrimonio/mappa/config') {
    const fonte = (id, nome, attribuzione, url, altro) => ({ id, nome, attribuzione, zoom_max: 18, ...(VERO ? { diretta: { url } } : {}), ...altro });
    return { edifici3d: VERO ? 'https://eugenio.statocritico.it' : `http://localhost:${porta}`, fonti: [
      fonte('mappa', 'Mappa', '© contributori OpenStreetMap (ODbL)', 'https://tile.openstreetmap.org/{z}/{x}/{y}.png'),
      fonte('ortofoto', 'Ortofoto AGEA', 'AGEA, ortofoto RGB {anni} (CC BY 4.0)',
        'https://geoportale.agea.gov.it/image/rest/services/AgEA/Ortofoto_AgEA_{anno}/ImageServer/tile/{z}/{y}/{x}', { anni: [2024, 2023, 2022] })] };
  }
  return null;
}
const TESSERA = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAIAAAD91JpzAAAAEUlEQVR4nGOo6Imq6IligFAAJs4FeWiQqrQAAAAASUVORK5CYII=', 'base64');

const testo = (v) => (v === true ? 'vero' : v === false ? 'falso' : String(v));
/** Ricerca come common/bim/esplora.py, ridotta a ciò che serve alle prove. */
function valori(e, campo, piani) {
  if (campo === 'piano') return [piani.get(e.piano)?.nome];
  if (campo === 'materiale') return e.materiali;
  if (campo.startsWith('quantita.')) return [e.quantita?.[campo.slice(9)]];
  if (campo.startsWith('pset.')) {
    for (const [p, v] of Object.entries(e.pset ?? {})) if (campo.slice(5).startsWith(`${p}.`)) return [v[campo.slice(6 + p.length)]];
    return [];
  }
  return [e[campo]];
}
function prova(e, f, piani) {
  const v = valori(e, f.campo, piani).filter((x) => x !== undefined && x !== null && x !== '');
  const n = Number(f.valore);
  const uguale = (x) => testo(x).toLowerCase() === String(f.valore).toLowerCase();
  switch (f.op) {
    case 'esiste': return v.length > 0;
    case 'manca': return !v.length;
    case '=': return v.some(uguale);
    case '!=': return !v.some(uguale);
    case 'contiene': return v.some((x) => testo(x).toLowerCase().includes(String(f.valore).toLowerCase()));
    case '>': return v.some((x) => x > n);
    case '>=': return v.some((x) => x >= n);
    case '<': return v.some((x) => x < n);
    default: return v.some((x) => x <= n);
  }
}

/** [gestore](req, res, pezzi): risposte in più per le prove di una parte sola; true se ha risposto. */
export async function avvia(porta = 8790, altri = [], gestore = null) {
  const versioni = new Map();
  const aggiungi = (id, titolo, disciplina, ifc) => versioni.set(id, { id, titolo, disciplina, cartella: converti(ifc) });
  const m = (n) => path.join(qui, 'modelli', `${n}.ifc`);
  aggiungi('00000000-0000-4000-8000-000000000001', 'Edificio di prova v1', 'architettonico', m('edificio_v1'));
  aggiungi('00000000-0000-4000-8000-000000000002', 'Edificio di prova v2', 'architettonico', m('edificio_v2'));
  aggiungi('00000000-0000-4000-8000-000000000003', 'Impianti di prova', 'idrico', m('impianti'));
  aggiungi('00000000-0000-4000-8000-000000000004', 'Coordinate geografiche', 'altro', m('lontano'));
  altri.forEach((f, i) => aggiungi(`00000000-0000-4000-8000-0000000001${String(i).padStart(2, '0')}`, path.basename(f, '.ifc'), 'strutturale', f));
  const indici = new Map();
  const indice = (id) => {
    if (!indici.has(id)) indici.set(id, JSON.parse(fs.readFileSync(path.join(versioni.get(id).cartella, 'indice.json'), 'utf8')));
    return indici.get(id);
  };
  const [V1, V2, IMP] = [...versioni.keys()];

  // esiti veri, calcolati con il codice del servizio
  const { ModelloFrammenti } = await carica('adattatore.js');
  const { eseguiClash } = await carica('clash.js');
  const { confronta } = await carica('confronto.js');
  const apri = (id) => ModelloFrammenti.apri(new Uint8Array(fs.readFileSync(path.join(versioni.get(id).cartella, 'modello.frag'))));
  const clash = eseguiClash([await apri(V1), await apri(IMP)], {
    gruppi: { a: { modelli: [0], filtro: {} }, b: { modelli: [1], filtro: {} } }, tipo: 'rigido', tolleranza_mm: 1, massimo: 5000,
  });
  const { riepilogo, ...cambi } = confronta(indice(V1), indice(V2));
  const stato = {
    viste: [], ricerche: [], lenti: [],
    verifiche: [
      { id: 'clash-1', tipo: 'clash', titolo: 'Impianti contro edificio', stato: 'pronto', versioni: [V1, IMP], riepilogo: { ...clash.riepilogo, incerte: 2 }, esiti: clash.esiti, creato_il: '2026-12-24T08:00:00Z' },
      { id: 'confronto-1', tipo: 'confronto', titolo: 'Edificio: v1 e v2', stato: 'pronto', versioni: [V1, V2], riepilogo,
        esiti: Object.entries({ aggiunti: 'aggiunto', tolti: 'tolto', modificati: 'modificato' }).flatMap(([k, tipo]) => cambi[k].map(({ modifiche, ...x }) => ({ chiave: `${tipo}.${x.guid}`, tipo, versione: tipo === 'tolto' ? V1 : V2, stato: 'nuovo', ...x, campi: modifiche }))), creato_il: '2026-12-24T08:10:00Z' },
    ],
    serie: [{ id: 'serie-1', codice: 'PE', titolo: 'Architettonico', sede_id: 1 }], tavole: [], segnalazioni: [], orologio: 1, guasto: false,
    cartigli: [{ id: 'aura', nome: 'Cartiglio di AURA', dati: { id: 'aura', nome: 'Cartiglio di AURA', larga: 120, alta: 30, linee: [], testi: [], logo: null, revisioni: null,
      campi: [{ chiave: 'titolo', etichetta: 'Titolo', x: 118, y: 20, larga: 110, alto: 3 }, { chiave: 'progettista', etichetta: 'Progettista', x: 118, y: 5, larga: 50, alto: 2.2 }] } }],
    richieste: [], violazioni: [],
    // GET /bim/contesto: sede senza coordinate con `sede: null`
    sede: { id: 1, nome: 'Sede di prova', lat: LAT, lon: LON }, posizione: null,
  };

  const json = (res, dati, codice = 200) => res.writeHead(codice, { 'Content-Type': 'application/json; charset=utf-8' }).end(JSON.stringify(dati));
  const corpo = async (req) => {
    const p = [];
    for await (const x of req) p.push(x);
    return JSON.parse(Buffer.concat(p).toString() || '{}');
  };
  const server = http.createServer(async (req, res) => {
    const u = new URL(req.url, 'http://x');
    const p = u.pathname;
    res.setHeader('Content-Security-Policy', CSP);
    res.setHeader('X-Content-Type-Options', 'nosniff');
    try {
      if (p === '/') return res.writeHead(200, { 'Content-Type': TIPI['.html'] }).end(PAGINA);
      if (p === '/ospite.js') return res.writeHead(200, { 'Content-Type': TIPI['.js'] }).end(OSPITE);
      if (p === '/favicon.ico') return res.writeHead(204).end();
      if (p.startsWith('/bim3d/')) {
        const f = path.resolve(bim, 'dist/web', p.slice(7) || 'index.html');
        if (!f.startsWith(path.resolve(bim, 'dist/web') + path.sep) || !fs.existsSync(f)) return res.writeHead(404).end('Non trovato');
        return res.writeHead(200, { 'Content-Type': TIPI[path.extname(f)] ?? 'application/octet-stream' }).end(fs.readFileSync(f));
      }
      if (p.startsWith('/mappa3d/')) {
        const f = path.resolve(mappa3d, p.slice(9));
        if (!f.startsWith(mappa3d + path.sep) || !fs.existsSync(f)) return res.writeHead(404).end('Non trovato');
        return res.writeHead(200, { 'Content-Type': TIPI[path.extname(f)] ?? 'application/octet-stream' }).end(fs.readFileSync(f));
      }
      if (p.startsWith('/api/v1/patrimonio/mappa/tessere/')) {
        // come AGEA: 2024 vuota (PNG piccolo), 2023 c'è; quella finta resta un PNG piccolo, quindi si dà come JPEG
        const vuota = u.searchParams.get('anno') === '2024';
        return res.writeHead(200, { 'Content-Type': vuota ? 'image/png' : 'image/jpeg' }).end(TESSERA);
      }
      const attorno = dintorni(p, server.address().port);
      if (attorno) return json(res, attorno);
      if (!p.startsWith('/api/v1/bim')) return res.writeHead(404).end('Non trovato');
      const pezzi = p.slice(12).split('/').filter(Boolean);
      stato.richieste.push(`${req.method} ${p}`);
      if (!/(^|; )sessione=prova/.test(req.headers.cookie ?? '')) return json(res, { detail: 'Non autenticato' }, 401);
      if (gestore && await gestore(req, res, pezzi)) return;
      const [voce, id, cosa] = pezzi;
      if (voce === 'versioni') {
        const v = versioni.get(id);
        if (!v) return json(res, { detail: 'Versione non trovata' }, 404);
        const f = path.join(v.cartella, cosa === 'frag' ? 'modello.frag' : 'indice.json');
        return res.writeHead(200, { 'Content-Type': cosa === 'frag' ? 'application/octet-stream' : 'application/json', 'Content-Length': fs.statSync(f).size }).end(fs.readFileSync(f));
      }
      // archivio degli IDS: l'XML, come lo serve AURA, e la messa in coda sul server
      if (voce === 'ids' && !id) return json(res, [{ id: 'ids-1', titolo: 'Requisiti di prova', numero: 3, specifiche: 4 }, { id: 'ids-2', titolo: 'Tutte le condizioni', numero: 1, specifiche: 33 }]);
      if (voce === 'ids' && cosa === 'xml') return res.writeHead(200, { 'Content-Type': 'text/plain; charset=utf-8' }).end(fs.readFileSync(path.join(qui, id === 'ids-1' ? 'requisiti.ids' : '../ids/condizioni.ids')));
      if (voce === 'ids' && id === 'esegui') { stato.idsSulServer = await corpo(req); return json(res, { verifiche: ['v-ids'] }, 202); }
      // spazio carta: tavole, cartigli, lenti e segnalazioni come nel contratto
      if (voce === 'tavole') {
        const [, a, b, c] = pezzi;
        const breve = ({ foglio, ...t }) => t;
        const intera = (t) => ({ ...t, contorno: { cartiglio: stato.cartigli[0].dati, valori: { titolo: t.titolo, numero: t.numero }, revisioni: [] } });
        if (a === 'cartigli') return json(res, stato.cartigli);
        if (a === 'serie') {
          if (!b && req.method === 'GET') return json(res, stato.serie);
          if (!b) { const s = { id: randomUUID(), codice: null, ...(await corpo(req)) }; stato.serie.push(s); return json(res, s, 201); }
          if (c === 'tavole' && req.method === 'GET') return json(res, stato.tavole.filter((t) => t.serie_id === b).map(breve));
          const d = await corpo(req);
          const t = { id: randomUUID(), serie_id: b, numero: `A-${101 + stato.tavole.length}`, aggiornato_il: String(++stato.orologio),
            foglio: { formato: 1, carta: { nome: 'A3', larga: 420, alta: 297, margini: { sinistra: 20, destra: 10, alto: 10, basso: 10 } }, cartiglio: null, campi: {}, finestre: [], annotazioni: [] }, ...d };
          stato.tavole.push(t);
          return json(res, intera(t), 201);
        }
        const t = stato.tavole.find((x) => x.id === a);
        if (!t) return json(res, { detail: 'Tavola non trovata' }, 404);
        if (req.method === 'PATCH') {
          const { aggiornato_il, ...d } = await corpo(req);
          if (stato.guasto) return json(res, { detail: 'Archivio non raggiungibile' }, 503);
          if (aggiornato_il !== t.aggiornato_il) return json(res, { detail: 'La tavola è stata modificata da un altro' }, 409);
          Object.assign(t, d, { aggiornato_il: String(++stato.orologio) });
        }
        return json(res, intera(t));
      }
      if (voce === 'segnalazioni') {
        if (req.method === 'GET') return json(res, stato.segnalazioni.filter((s) => s.tavola?.tavola_id === u.searchParams.get('tavola_id')));
        const s = { id: randomUUID(), numero: stato.segnalazioni.length + 1, stato: 'Aperta', ...(await corpo(req)) };
        stato.segnalazioni.push(s);
        return json(res, s, 201);
      }
      if (voce === 'verifiche' && cosa === 'gruppi') { // il raggruppamento vero è common/bim/raggruppa.py
        const per = new Map();
        for (const e of stato.verifiche.find((x) => x.id === id).esiti) per.set(e.a.guid, [...(per.get(e.a.guid) ?? []), e]);
        return json(res, { criterio: u.searchParams.get('criterio'), gruppi: [...per.values()].sort((a, b) => b.length - a.length).map((x) => ({
          id: x[0].a.guid, titolo: `${x[0].a.classe} ${x[0].a.nome}`, elemento: x[0].a, conteggio: x.length, chiavi: x.map((e) => e.chiave), peggiore_mm: Math.min(...x.map((e) => e.distanza_mm)) })) });
      }
      if (voce === 'elementi' && cosa === 'storia') {
        // le forme di api/src/routers/bim_flussi.py; il contenuto è inventato (lo provano i test dell'API)
        const v = (numero, nota) => ({ id: `v${numero}`, numero, creato_il: `2026-12-0${numero}T09:00:00`, creato_da: 'tecnico', nota });
        const vecchie = u.searchParams.has('prima_di');
        const r = (versione, esito, da_versione, campi = [], altro = {}) => ({ versione, esito, da_versione, campi, elemento: null, ...altro });
        return json(res, { guid: decodeURIComponent(id), modello: { id: 'm', titolo: 'Edificio di prova' }, trovato: true, altre_prima_di: vecchie ? null : 3,
          righe: vecchie ? [r(v(2), 'aggiunto', 1), r(v(1), 'assente', null)] : [
            r(v(5, 'Spostati i tramezzi'), 'modificato', 3, [{ campo: 'nome', prima: 'Muro', dopo: 'Muro nuovo' }, { campo: 'box', prima: [0], dopo: [1] },
              { campo: 'pset.Pset_WallCommon.IsExternal', prima: true, dopo: false }]),
            r(v(4), 'non_letta', 3, [], { motivo: 'La versione non è stata convertita' }), r(v(3), 'invariato', 2)] });
      }
      if (voce === 'viste' || voce === 'ricerche' || voce === 'verifiche' || voce === 'lenti') {
        if (id && !stato[voce].some((x) => x.id === id)) return json(res, { detail: 'Non trovato' }, 404);
        if (req.method === 'PATCH') return json(res, Object.assign(stato[voce].find((x) => x.id === id), await corpo(req)));
        // il worker finto: una ricerca di interferenze finisce al terzo sguardo, con gli esiti veri di V1 e IMP
        if (req.method === 'GET' && voce === 'verifiche' && !id) {
          for (const x of stato.verifiche) {
            if (x.stato !== 'in_coda' || (x.sguardi = (x.sguardi ?? 0) + 1) < 3) continue;
            Object.assign(x, { stato: 'pronto', riepilogo: clash.riepilogo, esiti: clash.esiti });
          }
        }
        if (req.method === 'GET') return json(res, id ? stato[voce].find((x) => x.id === id) ?? { detail: 'Non trovato' } : stato[voce].map(({ esiti, ...x }) => x));
        if (req.method === 'DELETE') { stato[voce] = stato[voce].filter((x) => x.id !== id); return res.writeHead(204).end(); }
        const nuovo = { id: randomUUID(), creato_il: new Date().toISOString(), mia: true, ...(await corpo(req)) };
        if (nuovo.tipo === 'clash') nuovo.stato = 'in_coda';
        stato[voce].push(nuovo);
        return json(res, nuovo, 201);
      }
      if (voce === 'contesto') {
        return json(res, { sede: stato.sede, salvabile: true, avviso: null,
          posizione: stato.sede && (stato.posizione ? { origine: 'salvata', ...stato.posizione } : { origine: 'sede', rotazione: 0 }) });
      }
      if (voce === 'posizione') {
        const { versioni: _, ...x } = req.method === 'PUT' ? await corpo(req) : {};
        stato.posizione = req.method === 'PUT' ? x : null;
        return res.writeHead(204).end();
      }
      if (voce === 'esplora') {
        const r = await corpo(req);
        const trovati = [];
        for (const v of r.versioni) {
          const x = indice(v);
          const piani = new Map(x.piani.map((q) => [q.id, q]));
          for (const e of x.elementi) {
            const esiti = r.filtri.map((f) => prova(e, f, piani));
            if (esiti.length && !(r.modo === 'uno' ? esiti.some(Boolean) : esiti.every(Boolean))) continue;
            trovati.push([v, e, piani]);
          }
        }
        const colonne = [...new Set(['classe', 'nome', 'tipo', 'codice', 'piano', 'materiale', ...r.filtri.map((f) => f.campo)])];
        const riga = ([v, e, q]) => ({ versione: v, id: e.id, guid: e.guid, ...Object.fromEntries(colonne.map((c) => [c, valori(e, c, q).filter((x) => x != null).join(', ') || null])) });
        if (id === 'esporta') {
          const t = [colonne.join(';'), ...trovati.map((x) => colonne.map((c) => riga(x)[c] ?? '').join(';'))].join('\r\n');
          return res.writeHead(200, { 'Content-Type': 'text/csv', 'Content-Disposition': `attachment; filename="ricerca.${u.searchParams.get('formato')}"` }).end(t);
        }
        const gruppi = new Map();
        if (r.raggruppa) for (const [, e, q] of trovati) for (const k of valori(e, r.raggruppa, q).length ? valori(e, r.raggruppa, q) : [null]) {
          const g = gruppi.get(k) ?? { valore: k ?? null, conteggio: 0, quantita: {} };
          g.conteggio++;
          for (const [a, b] of Object.entries(e.quantita)) g.quantita[a] = (g.quantita[a] ?? 0) + b;
          gruppi.set(k, g);
        }
        const da = ((r.pagina ?? 1) - 1) * (r.per_pagina ?? 100);
        return json(res, { totale: trovati.length, righe: trovati.slice(da, da + (r.per_pagina ?? 100)).map(riga), gruppi: [...gruppi.values()], colonne,
          ...(r.con_guid ? { elementi: trovati.map(([v, e]) => ({ versione: v, guid: e.guid })) } : {}) });
      }
      if (voce === 'lenti' || voce === 'nuvole') return json(res, []);
      return json(res, { detail: 'Non trovato' }, 404);
    } catch (e) {
      console.error(e);
      json(res, { detail: String(e.message) }, 500);
    }
  });
  await new Promise((r) => { server.listen(porta, '127.0.0.1', r); });
  return { server, stato, versioni: [...versioni.values()].map(({ id, titolo, disciplina }) => ({ id, titolo, disciplina })), indice, porta: server.address().port };
}

const PAGINA = `<!doctype html><html lang="it"><meta charset="utf-8"><title>Ospite di prova</title>
<style>html,body{margin:0;height:100%}iframe{border:0;width:100%;height:100%;display:block}</style>
<iframe id="v" src="/bim3d/index.html" title="Visualizzatore"></iframe><script src="/ospite.js"></script></html>`;
// fa la parte dell'app Flutter: conserva i messaggi e apre i modelli dell'indirizzo (?v=1,3&modo=…&tema=…&permesso=…)
const OSPITE = `document.cookie = 'sessione=prova; path=/; SameSite=Lax';
window.messaggi = [];
window.manda = (m) => document.getElementById('v').contentWindow.postMessage(m, location.origin);
window.addEventListener('message', (e) => { if (e.origin === location.origin) window.messaggi.push(e.data); });`;

if (process.argv[2] === '--converti') {
  const [, , , ifc, uscita] = process.argv;
  const { convertiIfc, ModelloFrammenti } = await carica('adattatore.js');
  const { scriviIndice } = await carica('indice.js');
  const frag = await convertiIfc(ifc);
  fs.writeFileSync(path.join(uscita, 'modello.frag'), frag);
  scriviIndice(await ModelloFrammenti.apri(frag), path.join(uscita, 'indice.tmp'));
  fs.renameSync(path.join(uscita, 'indice.tmp'), path.join(uscita, 'indice.json'));
  process.exit(0);
} else if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const { porta, versioni } = await avvia(Number(process.argv[2]) || 8790, process.argv.slice(3).map((f) => path.resolve(f)));
  console.log(`http://localhost:${porta}/`);
  for (const v of versioni) console.log(v.id, v.titolo);
}
