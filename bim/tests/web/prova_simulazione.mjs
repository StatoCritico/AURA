// Simulazione dei lavori in un browser vero, come prova.mjs:
//
//   npm run build && node tests/web/prova_simulazione.mjs [cartella degli screenshot]
//
// L'API è finta (stessa forma di api/src/routers/bim_simulazione.py, provata a parte); modelli, scena e pannello sono veri.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { apriBrowser, apriPagina, apriVoce, pausa } from './browser.mjs';
import { avvia } from './server_finto.mjs';

const foto = process.argv[2] ? path.resolve(process.argv[2]) : null;
if (foto) fs.mkdirSync(foto, { recursive: true });

const ATT = [
  ['g', '1', 'Edili', '2027-03-01', '2027-04-10', null, '0'], ['dem', '1.1', 'Demolizione della copertura', '2027-03-01', '2027-03-05', '1000.00', '100'],
  ['ponte', '1.2', 'Ponteggio', '2027-03-06', '2027-03-20', '500.00', '100'], ['muri', '1.3', 'Murature', '2027-03-08', '2027-03-27', '8000.00', '20'],
  ['imp', '2', 'Impianti', '2027-03-20', '2027-04-10', '3000.00', '0'], ['coll', '3', 'Collaudo', '2027-04-12', '2027-04-12', null, '0'],
];
let mondo;
const nuovo = () => { mondo = { versione: 0, legami: new Map(), importi: true, collega: true, conflitto: false, persi: [], da_confermare: 0, richieste: [] }; };
nuovo();
const giorni = 60;
function risposta(versioni) {
  const m = mondo;
  const eco = { dal: '2027-02-28', previsto: Array.from({ length: giorni }, (_, n) => (n * 200).toFixed(2)), sal: [{ data: '2027-03-15', numero: 1, importo: '2500.00' }], avvisi: [] };
  return {
    contratto: { id: 7, codice: 'L-7', titolo: 'Lavori di prova' }, versione: m.versione, permessi: { cronoprogramma: true, importi: m.importi, collega: m.collega },
    cronoprogramma: { id: 'c', numero: 2, nome: 'Contrattuale', modificato_il: null }, oggi: '2027-03-15', dal: '2027-03-01', al: '2027-04-12',
    attivita: ATT.map(([id, codice, nome, inizio, fine, importo, avanzamento]) => ({ id, codice, nome, livello: id === 'g' ? 0 : 1, gruppo: id === 'g', padre_id: null, inizio, fine, cardine: false, avanzamento, ...(m.importi ? { importo } : {}) })),
    attivita_non_collegate: ATT.length - 1 - m.legami.size, da_confermare: m.da_confermare, persi: m.persi,
    collegamenti: [...m.legami].map(([k, x]) => ({ id: `l-${k}`, attivita_id: k, tipo: x.tipo, da_controllare: null, altri_modelli: [], modelli: versioni.filter((v) => x.elementi[v]).map((v) => {
      const e = x.elementi[v];
      const f = e.filtri?.[0]; // al server finto basta «classe =»
      return { versione: v, filtri: e.filtri ?? [], modo: 'tutti', da_regola: f ? S.indice(v).elementi.filter((y) => y.classe === f.valore).map((y) => y.guid) : [], a_mano: e.guid, errore: null, n_persi: 0, persi: [] };
    }) })), ...(m.importi ? { economia: eco } : {}),
  };
}
async function gestore(req, res, pezzi) {
  if (pezzi[0] !== 'simulazione') return false;
  const u = new URL(req.url, 'http://x');
  const dice = (dati, codice = 200) => { res.writeHead(codice, { 'Content-Type': 'application/json' }).end(JSON.stringify(dati)); return true; };
  const p = [];
  for await (const x of req) p.push(x);
  const corpo = JSON.parse(Buffer.concat(p).toString() || '{}');
  const m = mondo;
  m.richieste.push(`${req.method} ${pezzi.slice(1).join('/')}${u.search}`);
  if (pezzi[1] === 'contratti') return dice({ contratti: [{ id: 7, codice: 'L-7', titolo: 'Lavori di prova', del_modello: true, cronoprogramma: true, simulazione: m.legami.size > 0 }, { id: 8, codice: 'L-8', titolo: 'Altri', del_modello: false, cronoprogramma: true, simulazione: false }], totale: 2 });
  const versioni = (u.searchParams.get('versioni') ?? '').split(',');
  if (pezzi[2] === 'tabella') { res.writeHead(200, { 'Content-Type': 'text/csv', 'Content-Disposition': 'attachment; filename="Simulazione.csv"' }).end('a;b'); return true; }
  if (pezzi[2] === 'computi') return dice({ computi: [{ id: 'b', titolo: 'Computo di prova', misure: 12 }], altri: 0 });
  if (pezzi[2] === 'proposta') {
    const muri = S.indice(corpo.versioni[0]).elementi.filter((e) => e.classe === 'IfcWall').map((e) => e.guid);
    return dice({ computo: 'x', righe: [{ gruppo: 'Murature', attivita_id: 'muri', motivo: '', modelli: [{ versione: corpo.versioni[0], guid: muri }], elementi: muri.length, non_trovati: 1, detrazioni: 0 },
      { gruppo: 'Varie', attivita_id: null, motivo: 'Nessuna attività ha questo nome: scegli tu', modelli: [{ versione: corpo.versioni[0], guid: muri.slice(0, 1) }], elementi: 1, non_trovati: 0, detrazioni: 2 }] });
  }
  if (req.method === 'POST' && pezzi[2] === 'collega') {
    if (m.conflitto) { m.conflitto = false; m.versione++; return dice({ detail: 'La simulazione è stata modificata da un collega' }, 409); }
    assert.equal(corpo.versione, m.versione, 'manda la versione letta');
    for (const v of corpo.voci) {
      const x = m.legami.get(v.attivita_id) ?? { tipo: 'costruzione', elementi: {} };
      if (v.tipo) x.tipo = v.tipo;
      for (const e of v.elementi ?? []) {
        const y = (x.elementi[e.versione] ??= { guid: [] });
        y.guid = [...new Set([...y.guid.filter((g) => !e.togli?.includes(g)), ...(e.aggiungi ?? [])])];
        if (e.filtri) y.filtri = e.filtri;
      }
      m.legami.set(v.attivita_id, x);
    }
    m.versione++;
    return dice(risposta(corpo.versioni));
  }
  if (req.method === 'POST' && pezzi[2] === 'riallinea') { m.da_confermare = 0; m.versione++; return dice(risposta(corpo.versioni)); }
  if (req.method === 'POST' && pezzi[4] === 'sposta') { m.persi = []; m.versione++; return dice(risposta(corpo.versioni)); }
  return dice(risposta(versioni));
}

const S = await avvia(0, [], gestore);
const [V1] = S.versioni;
const browser = await apriBrowser();
const solo = process.env.SOLO ? new RegExp(process.env.SOLO) : null;
let riuscite = 0;
const fallite = [];
const di = (classe) => S.indice(V1.id).elementi.filter((e) => e.classe === classe && e.box);

async function prova(nome, f, opzioni) {
  if (solo && !solo.test(nome)) return;
  nuovo();
  const p = await apriPagina(browser, S.porta, opzioni);
  const { cornice, pagina } = p;
  const aspetta = (g, ...a) => cornice.waitForFunction(g, { timeout: 20_000, polling: 100 }, ...a);
  Object.assign(p, {
    aspetta,
    scatta: async (n) => { if (foto) await pagina.screenshot({ path: path.join(foto, `${n}.png`) }); },
    apri: async (altro = {}) => { await p.manda({ tipo: 'apri', versioni: [V1], permesso: 'usa', tema: 'chiaro', ...altro }); await p.attendi('caricato'); await pausa(1000); },
    testo: (s) => cornice.$eval(s, (e) => e.innerText),
    premi: async (t, dove = 'body') => (await aspetta((x, d) => {
      const l = [...document.querySelectorAll(`${d} button`)].filter((b) => b.offsetParent && !b.disabled);
      return l.find((b) => b.innerText.trim() === x) ?? l.find((b) => b.getAttribute('aria-label') === x);
    }, t, dove)).click(),
    scegli: async (elementi) => { await p.manda({ tipo: 'evidenzia', elementi: elementi.map((e) => ({ versione: V1.id, guid: e.guid })), zoom: false }); await pausa(400); },
    dettaglio: async (id) => { await cornice.$eval(`[data-attivita="${id}"] .voce`, (b) => b.click()); await aspetta((x) => document.querySelector(`[data-attivita="${x}"] .sim-dettaglio`), id); },
    data: async (d) => { await cornice.$eval('.sim-barra input[type=date]', (e, x) => { e.value = x; e.dispatchEvent(new Event('change')); }, d); await pausa(500); },
    legenda: (n = 'Elementi per stato') => cornice.$$eval(`[aria-label="${n}"] li`, (l) => Object.fromEntries(l.map((r) => [r.querySelector('.legenda-nome').firstChild.textContent, Number(r.querySelector('.conta').innerText)]))),
    immagine: async () => { await p.dimentica('viewpoint'); await p.manda({ tipo: 'viewpoint?' }); return p.attendi('viewpoint'); },
    fermo: () => aspetta(() => !document.querySelector('.sinistra progress')),
  });
  try {
    await f(p);
    assert.deepEqual(p.errori.filter((e) => !/GPU stall|GL_CLOSE_PATH|ERR_ABORTED|409 \(/.test(e)), [], 'errori in console');
    assert.deepEqual(p.esterne, [], 'richieste a siti esterni');
    riuscite++;
    console.log(`ok   ${nome}`);
  } catch (e) {
    fallite.push(nome);
    console.log(`NO   ${nome}\n${e.stack}\n${p.errori.join('\n')}`);
    await pagina.screenshot({ path: path.join(foto ?? '/tmp', `errore_simulazione_${fallite.length}.png`) }).catch(() => {});
  }
  await pagina.close();
}
const legame = (tipo, elementi) => ({ tipo, elementi: { [V1.id]: { guid: elementi.map((e) => e.guid) } } });
const pronto = () => { mondo.versione = 1; mondo.legami = new Map([['dem', legame('demolizione', di('IfcRoof'))], ['ponte', legame('provvisorio', di('IfcColumn'))], ['muri', legame('costruzione', di('IfcWall'))]]); };

await prova('collegare: dalla scelta, con una regola, dal computo, conflitto', async (p) => {
  await p.apri();
  await apriVoce(p.cornice, 'simulazione');
  await p.fermo();
  assert.equal(await p.cornice.$eval('.sinistra select', (s) => s.value), '7', 'il contratto del modello si sceglie da solo');
  assert.match(await p.testo('.sinistra'), /Attività \(5\)/);
  await p.dettaglio('dem');
  await p.scegli(di('IfcRoof'));
  await p.premi('Aggiungi la scelta (1)');
  await p.aspetta(() => /demoliz|costruz/.test(document.querySelector('[data-attivita="dem"] .nota')?.innerText));
  await p.cornice.select('[data-attivita="dem"] .campo select', 'demolizione');
  await p.aspetta(() => /demolizione · 1 elemento/.test(document.querySelector('[data-attivita="dem"] .nota')?.innerText));
  await p.dettaglio('imp');
  await p.cornice.$eval('[data-attivita="imp"] summary', (s) => s.click());
  await p.cornice.$eval('[data-attivita="imp"] .filtro input', (i) => { i.value = 'IfcWindow'; i.dispatchEvent(new Event('input')); });
  await p.scatta('50_collegare');
  await p.premi('Salva la regola', '[data-attivita="imp"]');
  await p.aspetta(() => /5 elementi/.test(document.querySelector('[data-attivita="imp"] .nota')?.innerText));
  await p.premi('Proponi dal computo');
  await p.aspetta(() => document.querySelectorAll('dialog select').length >= 4);
  assert.match(await p.testo('dialog'), /1 non più nel modello/);
  await p.scatta('51_dal_computo');
  await p.premi('Collega', 'dialog');
  await p.aspetta(() => !document.querySelector('dialog') && /12 elementi/.test(document.querySelector('[data-attivita="muri"] .nota')?.innerText));
  assert.equal(mondo.legami.get('muri').elementi[V1.id].guid.length, 12);
  mondo.conflitto = true;
  await p.dettaglio('ponte');
  await p.scegli(di('IfcColumn'));
  await p.premi('Aggiungi la scelta (4)');
  await p.aspetta(() => /modificata da un collega/.test(document.querySelector('.avvisi')?.innerText));
  await p.fermo();
  await p.premi('Aggiungi la scelta (4)');
  await p.aspetta(() => /4 elementi/.test(document.querySelector('[data-attivita="ponte"] .nota')?.innerText));
});

await prova('scorrere le date: nascosti, colori, demoliti, importi, uscita', async (p) => {
  pronto();
  await p.apri();
  const prima = (await p.immagine()).immagine;
  await apriVoce(p.cornice, 'simulazione');
  await p.premi('Avvia la simulazione');
  await p.aspetta(() => document.querySelector('.sim-barra')?.offsetParent);
  await p.data('2027-02-28');
  let l = await p.legenda();
  const senza = l['Senza attività'];
  assert.deepEqual([l['Esistente, da demolire'], l['Non ancora iniziato']], [1, 16]);
  assert.ok(senza > 10, 'finestre, solai e rampe contati');
  await p.scatta('52_vigilia');
  await p.data('2027-03-05');
  assert.equal((await p.legenda())['In demolizione'], 1);
  await p.data('2027-03-10');
  l = await p.legenda();
  assert.deepEqual([l['Demolito o rimosso'], l['Opera provvisoria presente'], l['In corso']], [1, 4, 12]);
  await p.scatta('53_in_corso');
  assert.match(await p.testo('.sim-importi'), /Previsto 2\.000,00 €\s+SAL registrati nessuno/);
  await p.data('2027-03-15');
  assert.match(await p.testo('.sim-importi'), /2\.500,00 € \(n\. 1 del 15\/03\/2027\)/);
  // la segnalazione presa durante la simulazione non riaccende gli elementi nascosti
  const v = await p.immagine();
  const tetto = di('IfcRoof')[0].guid;
  assert.ok(!v.bcf.components.coloring.some((c) => c.components.some((x) => x.ifc_guid === tetto)));
  await p.data('2027-04-13');
  l = await p.legenda();
  assert.deepEqual([l.Finito, l['Demolito o rimosso'], l['Senza attività']], [12, 5, senza]);
  await p.premi('Esci', '.sim-barra');
  await pausa(800);
  assert.equal(await p.cornice.$eval('.sim-barra', (e) => e.hidden), true);
  assert.equal((await p.immagine()).immagine, prima, 'uscendo il modello torna com\'era');
});

await prova('confronto, trasparenti, riproduzione, scaricamenti', async (p) => {
  pronto();
  await p.apri();
  await apriVoce(p.cornice, 'simulazione');
  await p.premi('Avvia la simulazione');
  assert.equal(await p.cornice.$eval('.sim-barra input[type=date]', (e) => e.value), '2027-03-15', 'si parte da oggi');
  const interruttore = (t) => p.cornice.evaluate((x) => [...document.querySelectorAll('.sinistra .interruttore')].find((e) => e.innerText.includes(x)).querySelector('input').click(), t);
  await interruttore('Confronta');
  await pausa(600);
  assert.deepEqual(await p.legenda('Elementi per confronto'), { 'Attività indietro': 12, 'Attività avanti': 4, 'Attività in linea': 1 });
  assert.match(await p.testo('.sinistra'), /avanzamento è dell'attività intera, non del singolo elemento/);
  await p.scatta('54_confronto');
  await p.data('2027-03-20');
  assert.match(await p.testo('.sinistra'), /La data è futura/);
  await interruttore('Confronta');
  await interruttore('Trasparenti');
  await p.data('2027-03-02');
  await p.scatta('55_trasparenti');
  await p.cornice.select('.sim-barra select[aria-label="Velocità"]', '5');
  await p.premi('Riproduci', '.sim-barra');
  await p.aspetta(() => document.querySelector('.sim-barra input[type=date]').value > '2027-03-15');
  await p.premi('Ferma', '.sim-barra');
  const a = await p.cornice.$eval('.sim-barra input[type=date]', (e) => e.value);
  await pausa(700);
  assert.equal(await p.cornice.$eval('.sim-barra input[type=date]', (e) => e.value), a, 'fermata davvero');
  await p.premi('Riproduci', '.sim-barra');
  await p.aspetta(() => document.querySelector('.sim-barra input[type=date]').value === '2027-04-13' && document.querySelector('.sim-barra button[aria-label="Riproduci"]'));
  // scaricamenti: si guarda il file senza lasciarlo su disco
  await p.cornice.evaluate(() => {
    window.scaricati = [];
    window.pezzi = [];
    const crea = URL.createObjectURL;
    URL.createObjectURL = (b) => { window.pezzi.push(b); return crea.call(URL, b); };
    const clic = HTMLAnchorElement.prototype.click;
    HTMLAnchorElement.prototype.click = function () { if (this.download) window.scaricati.push([this.download, this.href]); else clic.call(this); };
  });
  await p.data('2027-03-10');
  await p.premi('Immagine', '.sinistra');
  await p.aspetta(() => window.scaricati.length === 1);
  const [nome, dati] = await p.cornice.evaluate(async () => [window.scaricati[0][0], Array.from(new Uint8Array(await window.pezzi[0].arrayBuffer()))]);
  assert.equal(nome, 'simulazione_L-7_2027-03-10.png');
  assert.deepEqual(dati.slice(1, 4), [80, 78, 71]);
  if (foto) fs.writeFileSync(path.join(foto, '56_immagine.png'), Buffer.from(dati));
  await p.cornice.select('select[aria-label="Scarica l\'elenco degli elementi"]', 'csv');
  await p.aspetta(() => window.scaricati.length === 2);
  assert.ok(mondo.richieste.some((r) => /tabella\?.*giorno=2027-03-10&elenco=elementi&formato=csv/.test(r)));
});

await prova('una lente prende il posto; senza importi; sola lettura; cronoprogramma cambiato', async (p) => {
  pronto();
  Object.assign(mondo, { importi: false, collega: false, da_confermare: 1, persi: [{ id: 'x', codice: '9', nome: 'Pavimenti', tipo: 'costruzione', motivo: 'Non è più nel cronoprogramma', scelti: 3, regole: 1 }] });
  await p.apri({ permesso: 'mostra' });
  await apriVoce(p.cornice, 'simulazione');
  await p.premi('Avvia la simulazione');
  const t = await p.testo('.sinistra');
  assert.match(t, /1 attività ritrovata/);
  assert.match(t, /9 Pavimenti/);
  assert.doesNotMatch(t, /Vanno bene|Proponi dal computo|Immagine|Scarica|€/);
  assert.equal(await p.testo('.sim-importi'), '');
  await p.dettaglio('muri');
  assert.equal(await p.cornice.$('[data-scelta]'), null);
  await p.data('2027-03-10');
  await apriVoce(p.cornice, 'Colora');
  await p.cornice.select('.sinistra label select', 'classe');
  await p.aspetta(() => document.querySelector('.sim-barra').hidden);
  await pausa(500);
  const s = await p.immagine();
  assert.ok(s.bcf.components.coloring.length > 3, 'restano i colori scelti dopo');
});

await prova('telefono: 360 px', async (p) => {
  pronto();
  await p.apri();
  await apriVoce(p.cornice, 'simulazione');
  await p.premi('Avvia la simulazione');
  await p.data('2027-03-10');
  await p.scatta('57_telefono');
  const fuori = await p.cornice.evaluate(() => [...document.querySelectorAll('.sim-barra *, .sinistra .pannello-corpo > *')].filter((e) => { const r = e.getBoundingClientRect(); return r.width && !e.closest('.scorri') && (r.right > innerWidth + 1 || r.left < -1); }).map((e) => e.className || e.tagName));
  assert.deepEqual(fuori, []);
}, { larga: 360, alta: 740 });

await browser.close();
S.server.close();
console.log(`${riuscite} prove riuscite, ${fallite.length} non riuscite${fallite.length ? `: ${fallite.join('; ')}` : ''}`);
process.exit(fallite.length ? 1 : 0);
