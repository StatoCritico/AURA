// Processo figlio di un solo lavoro: legge <cartella>/lavoro.json, scrive il risultato nella stessa cartella ed esce.
// Se finisce la memoria o il tempo muore lui, non il servizio.
import { createHash } from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { gunzipSync } from 'node:zlib';
import { ErroreServizio } from './errori.js';

const cartella = process.argv[2];
const file = (n) => path.join(cartella, n);
const lavoro = JSON.parse(fs.readFileSync(file('lavoro.json'), 'utf8'));
const secondi = (da) => Math.round(performance.now() - da) / 1000;
const piccoMb = () => Math.round(process.resourceUsage().maxRSS / 1024);

async function impronta(percorso) {
  const h = createHash('sha256');
  for await (const b of fs.createReadStream(percorso)) h.update(b);
  return h.digest('hex');
}

async function converti() {
  const { eZip, controllaIfc, creaZip, estraiIfc } = await import('./archivi.js');
  const { convertiIfc, ModelloFrammenti } = await import('./adattatore.js');
  const { versioneServizio, versioniComponenti } = await import('./versioni.js');
  const { scriviIndice } = await import('./indice.js');
  const tempi = {};
  let t = performance.now();
  let ifc = file('corpo');
  let nomeInterno = null;
  if (eZip(ifc)) {
    nomeInterno = await estraiIfc(ifc, file('estratto.ifc'), lavoro.massimoByte);
    ifc = file('estratto.ifc');
    tempi.estrazione = secondi(t);
  }
  controllaIfc(ifc);
  const ingresso = { dimensione: fs.statSync(ifc).size, sha256: await impronta(ifc), nome_in_archivio: nomeInterno };

  // la libreria segnala su console gli elementi che salta: finiscono fra gli avvisi, senza ripetizioni infinite
  const avvisi = []; let altri = 0;
  const annota = (...a) => {
    const riga = a.map((x) => (x instanceof Error ? x.message : String(x))).join(' ').slice(0, 300);
    if (avvisi.length < 50) avvisi.push(riga); else altri++;
  };
  console.log = annota; console.warn = annota; console.error = annota; console.info = () => {}; console.debug = () => {};

  t = performance.now();
  let frag;
  try {
    frag = await convertiIfc(ifc);
  } catch (e) {
    if (e instanceof RangeError || /memory|allocat/i.test(e.message ?? '')) throw new ErroreServizio(413, 'Modello troppo grande per la memoria assegnata alla conversione', e.message);
    throw new ErroreServizio(422, 'L’IFC non si può convertire', String(e.message ?? e).slice(0, 500));
  }
  fs.writeFileSync(file('modello.frag'), frag);
  tempi.conversione = secondi(t);

  t = performance.now();
  const m = await ModelloFrammenti.apri(frag);
  const statistiche = scriviIndice(m, file('indice.json'));
  tempi.indice = secondi(t);
  if (altri) avvisi.push(`… e altri ${altri} avvisi`);
  if (!statistiche.elementi) avvisi.push('Il modello non contiene elementi');
  else if (!statistiche.con_geometria) avvisi.push('Nessun elemento ha una geometria');
  if (statistiche.senza_guid) avvisi.push(`${statistiche.senza_guid} elementi senza GUID`);

  const esito = {
    schema: m.schema, ...ingresso, dimensione_frag: frag.length, statistiche, avvisi, secondi: tempi, memoria_picco_mb: piccoMb(),
    componenti: versioniComponenti(), servizio: versioneServizio(), convertito_il: new Date().toISOString(),
  };
  fs.writeFileSync(file('esito.json'), JSON.stringify(esito, null, 1));
  await creaZip(file('risultato.zip'), [
    { percorso: file('modello.frag'), nome: 'modello.frag', comprimi: false }, // già compresso
    { percorso: file('indice.json'), nome: 'indice.json', comprimi: true },
    { percorso: file('esito.json'), nome: 'esito.json', comprimi: true },
  ]);
  return { risultato: 'risultato.zip', tipo: 'application/zip' };
}

async function clash() {
  const { ModelloFrammenti } = await import('./adattatore.js');
  const { eseguiClash, leggiParametri, leggiSelezione } = await import('./clash.js');
  leggiParametri(lavoro.parametri, lavoro.modelli.length); // prima di aprire i modelli
  let selezione = null;
  if (lavoro.elementi) {
    try { selezione = JSON.parse(fs.readFileSync(file('elementi'), 'utf8')); } catch (e) { throw new ErroreServizio(400, 'Il file «elementi» non è JSON', e.message.slice(0, 200)); }
    leggiSelezione(selezione, lavoro.modelli.length);
  }
  const modelli = [];
  for (const [i, n] of lavoro.modelli.entries()) {
    try {
      modelli.push(await ModelloFrammenti.apri(new Uint8Array(fs.readFileSync(file(n)))));
    } catch (e) {
      throw new ErroreServizio(422, `Il modello m${i} non è un file Fragments valido`, String(e?.message ?? e).slice(0, 300));
    }
  }
  console.warn = () => {}; // three-mesh-bvh avvisa a ogni coppia di triangoli complanari
  const esito = eseguiClash(modelli, lavoro.parametri, selezione);
  esito.riepilogo.memoria_picco_mb = piccoMb();
  fs.writeFileSync(file('risultato.json'), JSON.stringify(esito));
  return { risultato: 'risultato.json', tipo: 'application/json; charset=utf-8' };
}

async function ids() {
  const { ModelloFrammenti, classiConvertite } = await import('./adattatore.js');
  const { eseguiIds } = await import('./ids.js');
  let specifiche;
  try { specifiche = JSON.parse(fs.readFileSync(file('ids'), 'utf8')); } catch (e) {
    throw new ErroreServizio(422, 'L’IDS non è leggibile', e.message.slice(0, 200));
  }
  const modelli = [];
  for (const [i, n] of lavoro.modelli.entries()) {
    try {
      modelli.push(await ModelloFrammenti.apri(new Uint8Array(fs.readFileSync(file(n)))));
    } catch (e) {
      throw new ErroreServizio(422, `Il modello m${i} non è un file Fragments valido`, String(e?.message ?? e).slice(0, 300));
    }
  }
  const esito = eseguiIds(modelli, specifiche, lavoro.parametri, classiConvertite());
  fs.writeFileSync(file('risultato.json'), JSON.stringify(esito));
  return { risultato: 'risultato.json', tipo: 'application/json; charset=utf-8' };
}

async function confronto() {
  const { confronta } = await import('./confronto.js');
  const leggi = (n) => {
    try {
      let b = fs.readFileSync(file(n));
      if (b[0] === 0x1f && b[1] === 0x8b) b = gunzipSync(b, { maxOutputLength: lavoro.massimoByte });
      return JSON.parse(b.toString('utf8'));
    } catch (e) {
      throw new ErroreServizio(422, `L'indice «${n}» non è leggibile`, e.message.slice(0, 200));
    }
  };
  fs.writeFileSync(file('risultato.json'), JSON.stringify(confronta(leggi('prima'), leggi('dopo'))));
  return { risultato: 'risultato.json', tipo: 'application/json; charset=utf-8' };
}

/** Legge o corregge i dati di un IFC senza riscriverlo (scrivi.js). */
async function scrivi() {
  const { controllaIfc, creaZip } = await import('./archivi.js');
  const { leggiDati, scriviDati } = await import('./scrivi.js');
  const t = performance.now();
  let richiesta;
  try { richiesta = JSON.parse(fs.readFileSync(file('richiesta'), 'utf8')); } catch (e) { throw new ErroreServizio(400, 'Il file «richiesta» non è JSON', e.message.slice(0, 200)); }
  controllaIfc(file('ifc'));
  try {
    if (richiesta?.modo === 'leggi') {
      fs.writeFileSync(file('risultato.json'), JSON.stringify(leggiDati(file('ifc'), richiesta)));
      return { risultato: 'risultato.json', tipo: 'application/json; charset=utf-8' };
    }
    if (richiesta?.modo !== 'scrivi') throw new ErroreServizio(400, 'Il campo «modo» è «leggi» o «scrivi»');
    const esito = scriviDati(file('ifc'), file('corretto.ifc'), richiesta);
    fs.writeFileSync(file('esito.json'), JSON.stringify({ ...esito, secondi: secondi(t), memoria_picco_mb: piccoMb() }));
  } catch (e) {
    if (e instanceof ErroreServizio) throw e;
    if (e instanceof RangeError) throw new ErroreServizio(413, 'Modello troppo grande per la memoria assegnata alla correzione', e.message);
    if (e?.code) throw e; // disco pieno e simili
    throw new ErroreServizio(422, 'L’IFC non si può correggere', String(e?.message ?? e).slice(0, 500));
  }
  await creaZip(file('risultato.zip'), [
    { percorso: file('corretto.ifc'), nome: 'corretto.ifc', comprimi: true },
    { percorso: file('esito.json'), nome: 'esito.json', comprimi: true },
  ]);
  return { risultato: 'risultato.zip', tipo: 'application/zip' };
}

let fine;
try {
  fine = await { converti, scrivi, clash, ids, confronta: confronto }[lavoro.tipo]();
} catch (e) {
  const atteso = e instanceof ErroreServizio;
  if (!atteso) process.stderr.write(`${e?.stack ?? e}\n`);
  fine = atteso ? { codice: e.codice, errore: e.message, dettagli: e.dettagli }
    : e?.code === 'ENOSPC' ? { codice: 507, errore: 'Spazio temporaneo esaurito sul servizio BIM', dettagli: null }
      : { codice: 500, errore: 'Errore interno del servizio BIM', dettagli: String(e?.message ?? e).slice(0, 300) };
}
fs.writeFileSync(file('fine.json'), JSON.stringify(fine));
process.exit(0);
