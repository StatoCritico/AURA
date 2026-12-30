// I due esecutori degli IDS sugli stessi file: quello del visualizzatore (la libreria di That Open, attraverso il suo adattatore)
// e quello del servizio. Dove la libreria è affidabile gli esiti sono uguali, chiavi e parole comprese; dove non lo è l'adattatore
// lo riconosce dal file (`limiti`) e il visualizzatore dichiara la specifica «non eseguita». Le differenze sono elencate qui.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { test } from 'node:test';
import { SingleThreadedFragmentsModel } from '@thatopen/fragments';
import { ModelloFrammenti, classiConvertite, convertiIfc } from '../src/server/adattatore.js';
import { eseguiIds } from '../src/server/ids.js';

const OBC = await import('@thatopen/components').catch(() => null); // dipendenza del solo visualizzatore
const qui = (n) => new URL(n, import.meta.url);

// la libreria funziona anche senza browser: le bastano i modelli a un solo filo; del DOM l'adattatore usa solo il controllo del file
globalThis.DOMParser ??= class { parseFromString() { return { querySelector: () => null, documentElement: { localName: 'ids' } }; } };

async function dueEsecutori(ifc, xml, json) {
  const { Ids } = await import('../src/web/adattatore/ids.ts');
  const frag = await convertiIfc(qui(ifc).pathname);
  const modello = await ModelloFrammenti.apri(frag);
  const server = eseguiIds([modello], JSON.parse(fs.readFileSync(qui(json), 'utf8')), { versioni: ['v1'] }, classiConvertite());
  const componenti = new OBC.Components();
  const m = new SingleThreadedFragmentsModel('v1', frag);
  await m.ready;
  Object.defineProperty(componenti.get(OBC.FragmentsManager), 'list', { value: new Map([['v1', m]]) });
  const ids = new Ids({ componenti });
  const browser = [];
  for (const s of ids.carica(fs.readFileSync(qui(xml), 'utf8'))) browser.push({ ...s, ...await ids.esegui(s.indice, ['v1']) });
  return { server, browser };
}
const falliti = (x) => x.elementi.filter((e) => !e.superato).map((e) => [`s${x.indice}.${e.guid || e.id}`, e.motivi.join('; ')]).sort();

for (const [ifc, xml, json] of [
  ['ifc/dati.ifc', 'ids/condizioni.ids', 'ids/condizioni.json'],
  ['web/modelli/edificio_v1.ifc', 'web/requisiti.ids', 'ids/requisiti.json'],
  ['web/modelli/edificio_v2.ifc', 'web/requisiti.ids', 'ids/requisiti.json'],
]) {
  test(`stessi esiti dove la libreria è affidabile: ${xml} su ${ifc}`, { skip: !OBC && 'libreria del visualizzatore non installata' }, async () => {
    const { server, browser } = await dueEsecutori(ifc, xml, json);
    assert.equal(browser.length, server.riepilogo.specifiche.length);
    let confrontate = 0;
    for (const x of browser) {
      const s = server.riepilogo.specifiche[x.indice];
      assert.equal(s.nome, x.nome);
      if (x.limiti.length || s.esito === 'non_eseguita') continue;
      confrontate++;
      const suoi = server.esiti.filter((e) => e.chiave.startsWith(`s${x.indice}.`)).map((e) => [e.chiave, e.motivo]).sort();
      // stesso esito, altre parole: il server dice che la proprietà c'è ma è complessa, la libreria che manca
      const senzaParole = (r) => (x.nome === 'Proprietà complessa' ? r.map(([k]) => k) : r);
      assert.deepEqual([x.applicabili, senzaParole(falliti(x))], [s.applicabili, senzaParole(suoi)], x.nome);
      const esito = !x.superata ? 'non_superata' : x.applicabili || x.vietata ? 'superata' : 'non_applicabile';
      assert.equal(esito, s.esito, x.nome);
    }
    assert.ok(confrontate >= 3, `confrontate ${confrontate}`);
  });
}

test('le differenze: che cosa direbbe la libreria dove l\'adattatore la ferma', { skip: !OBC && 'libreria del visualizzatore non installata' }, async () => {
  const { server, browser } = await dueEsecutori('ifc/dati.ifc', 'ids/condizioni.ids', 'ids/condizioni.json');
  const dice = Object.fromEntries(browser.filter((x) => x.limiti.length).map((x) => [x.nome, [x.superata && !falliti(x).length ? 'superata' : 'non_superata', server.riepilogo.specifiche[x.indice].esito]]));
  const S = 'superata'; const N = 'non_superata';
  assert.deepEqual(dice, {
    Limiti: [N, N], // le misure non si convertono in SI: con un'unità diversa l'esito sarebbe sbagliato
    'Facoltativa ma sbagliata': [S, N], // un requisito facoltativo passa sempre, anche con un valore vietato
    'Quantità in metri, modello in millimetri': [N, S], // 5000 mm non diventano 5 m
    'Classificazione giusta': [S, S], 'Classificazione assente': [S, N], // nessun controllo
    'Materiale di uno strato': [S, S], 'Materiale sbagliato': [N, N], // solo il primo elemento
    'Al piano': [S, S], 'Riempie un muro': [S, N], // nessun controllo
    'Condizione su un attributo': [N, N], // la condizione non trova nessun elemento: «ne serve almeno uno», non «REI sbagliato»
    'Attributo che la conversione toglie': [N, 'non_eseguita'],
    'Vincolo che non esiste': [S, 'non_eseguita'], // un vincolo sconosciuto si ignora
  });
});
