// Serie di tavole dall'inizio alla fine con l'API vera e un browser vero: generazione, stampa a pezzi, emissione, archivio, 200 tavole.
//
//   npm run build && node tests/web/prova_tavole.mjs [cartella dei risultati]
//
// Servono puppeteer-core (come prova.mjs) e un Python con le dipendenze dell'API (PYTHON=…/venv/bin/python). QUANTE=200 cambia la prova
// grande (0 la salta); PORTA usa un server già avviato (api/tests/servi_bim_tavole.py).
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { apriBrowser, apriPagina, pausa } from './browser.mjs';

const qui = path.dirname(fileURLToPath(import.meta.url));
const bim = path.resolve(qui, '../..');
const uscita = path.resolve(process.argv[2] ?? path.join(os.tmpdir(), 'aura_tavole'));
fs.mkdirSync(uscita, { recursive: true });
let porta = Number(process.env.PORTA) || 0;
let server = null;
if (!porta) {
  porta = 8872;
  const { converti } = await import('./server_finto.mjs');
  const modelli = fs.mkdtempSync(path.join(os.tmpdir(), 'aura_modelli_'));
  for (const n of ['edificio_v1', 'impianti']) fs.symlinkSync(converti(path.join(qui, 'modelli', `${n}.ifc`)), path.join(modelli, `${n}-x`));
  server = spawn(process.env.PYTHON ?? 'python3', ['-W', 'ignore', 'servi_bim_tavole.py', String(porta), path.join(bim, 'dist/web'), modelli],
    { cwd: path.resolve(bim, '../api/tests'), stdio: ['ignore', 'inherit', 'ignore'] });
  for (let i = 0; i < 90; i++) if (await fetch(`http://localhost:${porta}/`).then((r) => r.ok, () => false)) break; else await pausa(1000);
}
const browser = await apriBrowser();
const p = await apriPagina(browser, porta);
/** chiamata all'API con la sessione della pagina */
const api = (percorso, metodo = 'GET', dati) => p.pagina.evaluate(async (u, m, d) => {
  const r = await fetch(`/api/v1/bim${u}`, { method: m, ...(d === undefined ? {} : { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(d) }) });
  const t = await r.text();
  if (!r.ok) throw new Error(`${m} ${u}: ${r.status} ${t}`);
  return t ? JSON.parse(t) : null;
}, percorso, metodo, dati);
const scarica = async (percorso, nome) => {
  const b = await p.pagina.evaluate(async (u) => {
    const r = await fetch(`/api/v1/bim${u}`);
    if (!r.ok) throw new Error(`${u}: ${r.status}`);
    const x = new Uint8Array(await r.arrayBuffer());
    let t = '';
    for (let i = 0; i < x.length; i += 32768) t += String.fromCharCode(...x.subarray(i, i + 32768));
    return btoa(t);
  }, percorso);
  fs.writeFileSync(path.join(uscita, nome), Buffer.from(b, 'base64'));
};
/** aspetta la fine di una stampa o di una generazione */
const fine = async (tipo, ms = 1_800_000) => {
  await p.pagina.waitForFunction((t) => window.messaggi.some((m) => m.tipo === t && !['disegno', 'tavola'].includes(m.fase)), { timeout: ms, polling: 200 }, tipo);
  return p.pagina.evaluate((t) => {
    const x = window.messaggi.filter((m) => m.tipo === t);
    window.messaggi = window.messaggi.filter((m) => m.tipo !== t);
    return x;
  }, tipo);
};
const unisci = async (id, incompleta = false) => {
  let s = await api(`/tavole/stampe/${id}/componi`, 'POST', { incompleta });
  while (s.stato === 'in_corso') { await pausa(300); s = await api(`/tavole/stampe/${id}`); }
  assert.equal(s.stato, 'pronta', s.errore);
  return s;
};

let esito = 1;
try {
  const sedi = await api('/sedi?con_modelli=1');
  const modelli = (await Promise.all(sedi.map((s) => api(`/modelli?sede_id=${s.id}`)))).flat();
  const m = modelli.find((x) => x.titolo === 'edificio_v1');
  const v = m.versioni[0].id;
  const { piani, riquadro } = await api(`/tavole/piani?versioni=${v}`);
  console.log('piani', piani, riquadro.map((x) => Math.round(x * 100) / 100));
  const serie = await api('/tavole/serie', 'POST', { titolo: 'Architettonico', codice: 'PE-A', sede_id: m.sede_id, disciplina: 'architettonico', campi: { progettista: 'Studio di prova' } });

  // ---- generazione automatica
  const [x1, y1, z1, x2, y2] = riquadro;
  const soggetti = [
    ...piani.map((q) => ({ soggetto: { tipo: 'pianta', piano: q.nome, quota: q.quota, taglio: 1.2, profondita: 1.25 } })),
    ...['fronte', 'retro', 'sinistra', 'destra'].map((lato) => ({ soggetto: { tipo: 'prospetto', lato } })),
    { soggetto: { tipo: 'sezione', nome: 'A-A', da: [x1 - 1, (y1 + y2) / 2, z1], a: [x2 + 1, (y1 + y2) / 2, z1], profondita: 30, altezza: null } },
  ];
  let t0 = Date.now();
  await p.manda({ tipo: 'genera', richiesta: { serie: serie.id, versioni: [v], soggetti, formato: 'A3', scala: 100, dividi: false, numero: 'A-101' } });
  let g = (await fine('generazione')).at(-1);
  console.log(`generazione ${Date.now() - t0} ms`, g.fase, g.errore ?? '', g.create.map((x) => `${x.numero} ${x.titolo}`), g.problemi);
  assert.equal(g.fase, 'finita');
  assert.equal(g.create.length + g.problemi.length, soggetti.length);
  // una scala troppo grande: prima lo dice, poi divide
  const terra = soggetti[0];
  await p.manda({ tipo: 'genera', richiesta: { serie: serie.id, versioni: [v], soggetti: [terra], formato: 'A4', scala: 20, dividi: false } });
  g = (await fine('generazione')).at(-1);
  assert.match(g.problemi[0].testo, /occupa .* mm e in A4/);
  await p.manda({ tipo: 'genera', richiesta: { serie: serie.id, versioni: [v], soggetti: [terra], formato: 'A3', scala: 20, dividi: true } });
  g = (await fine('generazione')).at(-1);
  console.log('diviso', g.errore ?? '', g.create.map((x) => `${x.numero} ${x.titolo}`));
  assert.match(g.create[0].titolo, /quadro d'unione/);

  // ---- stampa dello stato attuale
  let tavole = await api(`/tavole/serie/${serie.id}/tavole`);
  assert.ok(tavole.every((t) => t.ha_miniatura));
  t0 = Date.now();
  let s = await api('/tavole/stampe', 'POST', { tavole: tavole.map((t) => t.id), opzioni: { titolo: 'Serie architettonica', non_approvata: true } });
  await p.manda({ tipo: 'stampa', tavole: s.tavole.map((t) => t.tavola_id), opzioni: { stampa: s.id } });
  let r = await fine('stampa');
  console.log(`stampa di ${tavole.length} tavole ${Date.now() - t0} ms`, r.at(-1), r.filter((x) => x.errore));
  assert.equal(r.at(-1).riuscite, tavole.length);
  s = await unisci(s.id);
  assert.equal(s.file[0].pagine, tavole.length + 1);
  await scarica(`/tavole/stampe/${s.id}/file/0`, 'attuale.pdf');

  // ---- una tavola con un modello che non c'è più si segna e si va avanti
  const rotta = await api(`/tavole/${tavole[0].id}/duplica`, 'POST', { titolo: 'Senza modello' });
  await api(`/tavole/${rotta.id}`, 'PATCH', { aggiornato_il: rotta.aggiornato_il, foglio: { ...rotta.foglio, finestre: rotta.foglio.finestre.map((f) => ({ ...f, versioni: [] })) } });
  s = await api('/tavole/stampe', 'POST', { tavole: [tavole[0].id, rotta.id], opzioni: { uscita: 'zip', formato: 'A4', colori: 'nero' } });
  await p.manda({ tipo: 'stampa', tavole: [], opzioni: { stampa: s.id } });
  r = await fine('stampa');
  assert.equal(r.at(-1).riuscite, 1);
  assert.match(r.find((x) => x.errore).errore, /non ha un modello/);
  await assert.rejects(unisci(s.id), /Mancano 1 tavole su 2/);
  s = await unisci(s.id, true);
  assert.match(s.file[0].nome, /INCOMPLETO\.zip$/);
  await scarica(`/tavole/stampe/${s.id}/file/0`, 'incompleto.zip');
  await api(`/tavole/${rotta.id}`, 'DELETE');

  // ---- emissione, poi stampa dei PDF in archivio, ridotti
  for (const descrizione of ['Prima emissione', 'Aggiornamento']) {
    s = await api('/tavole/stampe', 'POST', { tavole: tavole.slice(0, 3).map((t) => t.id), scopo: 'emissione', revisione: { descrizione } });
    await p.manda({ tipo: 'stampa', tavole: [], opzioni: { stampa: s.id } });
    r = await fine('stampa');
    assert.equal(r.at(-1).riuscite, 3, JSON.stringify(r.at(-1)));
    const e = await api('/tavole/revisioni', 'POST', { stampa_id: s.id });
    assert.equal(e.length, 3);
    if (descrizione === 'Aggiornamento') assert.deepEqual(e.map((x) => x.indice), ['01', '01', '01']);
    const t = await api(`/tavole/${tavole[0].id}`); // cambia la tavola: la revisione dopo sarà diversa
    if (descrizione === 'Prima emissione') await api(`/tavole/${t.id}`, 'PATCH', { aggiornato_il: t.aggiornato_il, foglio: { ...t.foglio, annotazioni: [...t.foglio.annotazioni,
      { id: 'nuv', tipo: 'nuvola', x: 60, y: 60, larga: 50, alta: 30, revisione: '01' }] } });
  }
  const rev = await api(`/tavole/${tavole[0].id}/revisioni`);
  await scarica(`/tavole/revisioni/confronto?prima=${rev[1].id}&dopo=${rev[0].id}`, 'confronto.png');
  await scarica(`/tavole/revisioni/${rev[0].id}/pdf`, 'revisione.pdf');
  s = await api('/tavole/stampe', 'POST', { tavole: tavole.slice(0, 3).map((t) => t.id), sorgente: 'emessa', opzioni: { formato: 'A4', titolo: 'Emesse in A4' } });
  s = await unisci(s.id);
  await scarica(`/tavole/stampe/${s.id}/file/0`, 'emesse_a4.pdf');

  // ---- annulla
  s = await api('/tavole/stampe', 'POST', { tavole: tavole.map((t) => t.id) });
  await p.manda({ tipo: 'stampa', tavole: [], opzioni: { stampa: s.id } });
  await pausa(300);
  await p.manda({ tipo: 'annulla' });
  assert.equal((await fine('stampa')).at(-1).fase, 'annullata');

  // ---- quante servono
  const quante = Number(process.env.QUANTE ?? 200);
  if (quante) {
    const tante = [];
    for (let i = 0; tante.length < quante; i++) {
      const c = await api(`/tavole/serie/${serie.id}/duplica`, 'POST', { titolo: `Serie ${i + 1}`, sede_id: sedi[i % sedi.length].id });
      tante.push(...(await api(`/tavole/serie/${c.id}/tavole`)).map((t) => t.id));
    }
    s = await api('/tavole/stampe', 'POST', { tavole: tante.slice(0, quante), opzioni: { titolo: `${quante} tavole` } });
    const cdp = await p.pagina.createCDPSession();
    await cdp.send('HeapProfiler.collectGarbage');
    let massima = 0;
    const occhio = setInterval(async () => { massima = Math.max(massima, (await p.pagina.metrics().catch(() => ({ JSHeapUsedSize: 0 }))).JSHeapUsedSize); }, 1000);
    const prima = (await p.pagina.metrics()).JSHeapUsedSize;
    t0 = Date.now();
    await p.manda({ tipo: 'stampa', tavole: [], opzioni: { stampa: s.id } });
    r = await fine('stampa');
    clearInterval(occhio);
    const secondi = (Date.now() - t0) / 1000;
    assert.equal(r.at(-1).riuscite, quante, JSON.stringify(r.find((x) => x.errore)));
    await cdp.send('HeapProfiler.collectGarbage');
    const dopo = (await p.pagina.metrics()).JSHeapUsedSize;
    t0 = Date.now();
    s = await unisci(s.id);
    const mb = (b) => Math.round(b / 1048576);
    console.log(`${quante} tavole: disegno e invio ${secondi.toFixed(1)} s, unione ${((Date.now() - t0) / 1000).toFixed(1)} s, ${mb(s.file[0].dimensione)} MB; memoria JS prima ${mb(prima)}, massima ${mb(massima)}, dopo ${mb(dopo)} MB`);
    await scarica(`/tavole/stampe/${s.id}/file/0`, 'tante.pdf');
  }
  assert.deepEqual(p.errori.filter((e) => !/GPU stall|GL_CLOSE_PATH|ERR_ABORTED|409|422/.test(e)), []);
  assert.deepEqual(p.esterne, []);
  console.log(`Riuscite tutte. Risultati in ${uscita}`);
  esito = 0;
} catch (e) {
  console.error(e, p.errori.slice(0, 10));
  await p.pagina.screenshot({ path: path.join(uscita, 'errore.png') }).catch(() => {});
} finally {
  await browser.close();
  server?.kill();
}
process.exit(esito);
