// Prova di adattatore/finestre.ts in Chrome: misure note, sezioni, modelli non aperti, 30 finestre di seguito con la memoria.
//   VITE_PROVA=1 npx vite build && node tests/web/calcolo_finestre.mjs [modello grande.ifc]     (dopo, rifare la build senza VITE_PROVA)
import assert from 'node:assert/strict';
import { apriBrowser, apriPagina, pausa } from './browser.mjs';
import { avvia } from './server_finto.mjs';

const S = await avvia(0, process.argv.slice(2));
const [V1, , IMP, LON, GRANDE] = S.versioni;
const b = await apriBrowser();
const p = await apriPagina(b, S.porta);
const calcola = (f) => p.cornice.evaluate(async (z) => {
  const t = performance.now();
  try {
    const d = await window.provaFinestre.calcola(z);
    return { ms: Math.round(performance.now() - t), riquadro: d.riquadro, origine: d.origine, sezione: d.sezione.length / 4, proiezione: d.proiezione.length / 4, nascoste: d.nascoste.length / 4,
      linee: d.sezione.length < 4000 ? [...d.sezione] : [], proiettate: d.proiezione.length < 8000 ? [...d.proiezione] : [] };
  } catch (e) { return { errore: e.stack }; }
}, f);
/** un numero sbagliato qui è una tavola sbagliata: si controlla contro le misure dell'indice */
const giusto = (r, atteso) => atteso.forEach((v, i) => assert.ok(Math.abs(r.riquadro[i] - v) < 1e-3, `${r.riquadro} ≠ ${atteso}`));
const base = { id: 'x', x: 0, y: 0, larga: 200, alta: 150, scala: 100, ruota: 0, centro: null, titolo: '', mostra_titolo: true, cornice: true, bloccata: false, nascoste: false, classi_spente: [], lente: null, quote: [] };
const pianta = (quota, taglio = 1.2) => ({ tipo: 'pianta', piano: '', quota, taglio, profondita: taglio + 0.05 });
await p.manda({ tipo: 'apri', versioni: [], permesso: 'usa' });
await p.attendi('caricato');
for (const [nome, versioni, soggetto] of [
  ['pianta', [V1.id], pianta(0)], ['fronte', [V1.id], { tipo: 'prospetto', lato: 'fronte' }], ['destra', [V1.id], { tipo: 'prospetto', lato: 'destra' }],
  ['sezione', [V1.id], { tipo: 'sezione', nome: 'A', da: [-1, 3, 0], a: [20, 3, 0], profondita: 50, altezza: null }],
  ['sezione obliqua', [V1.id], { tipo: 'sezione', nome: 'B', da: [0, 0, 0], a: [8, 5, 0], profondita: 50, altezza: [0, 2] }],
  ['assonometria', [V1.id, IMP.id], { tipo: 'assonometria', direzione: [-1, 1, -0.8], sezioni: [] }],
  ['lontano', [LON.id], pianta(25)],
]) {
  const r = await calcola({ ...base, versioni, soggetto, nascoste: true });
  console.log(nome, JSON.stringify({ ...r, linee: r.linee?.length, proiettate: r.proiettate?.length }));
  assert.ok(!r.errore, r.errore);
  if (nome === 'pianta') giusto(r, [0, -8, 12, 0]);
  if (nome === 'lontano') giusto(r, [0, -5.4, 20.4, 0]);
  if (nome === 'sezione obliqua') assert.ok(r.riquadro[1] >= -2 && r.riquadro[3] <= 0, 'fra le quote chieste');
}
console.log('indice', JSON.stringify(S.indice(V1.id).piani), S.indice(V1.id).elementi.slice(0, 6).map((e) => `${e.classe} ${e.nome} ${e.box}`));
console.log('lontano', S.indice(LON.id).elementi.map((e) => `${e.classe} ${e.box}`));
const dev = await p.pagina.createCDPSession();
const memoria = async () => {
  await dev.send('HeapProfiler.collectGarbage');
  return Math.round((await p.cornice.evaluate(() => performance.memory.usedJSHeapSize)) / 1048576);
};
console.log('memoria prima', await memoria(), 'MB');
const t = Date.now();
for (let i = 0; i < 30; i++) {
  const v = (GRANDE ?? V1).id;
  const r = await calcola({ ...base, versioni: [v], soggetto: { tipo: 'sezione', nome: String(i), da: [-100, (GRANDE ? 2 : 0.2) * i + 1, 0], a: [100, (GRANDE ? 2 : 0.2) * i + 2, 0], profondita: 100, altezza: null }, classi_spente: GRANDE ? [] : ['IFCNIENTE' + i] });
  assert.ok(!r.errore, r.errore);
  if (i % 5 === 4) console.log(i + 1, r.errore ?? r.ms + ' ms', r.proiezione, await memoria(), 'MB');
}
console.log('30 sezioni', Date.now() - t, 'ms');
await p.cornice.evaluate(() => window.provaFinestre.libera());
console.log('memoria dopo libera()', await memoria(), 'MB');
console.log(p.errori);
await pausa(100);
await b.close();
S.server.close();
