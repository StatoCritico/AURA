import assert from 'node:assert/strict';
import { test } from 'node:test';
import { web } from './ts.js';

const L = await web('dati/lenti');
const { Modello } = await web('dati/modello');
const { Scena } = await web('dati/scena');

const TERRA = { id: 1, guid: 'p1', nome: 'Terra', quota: 0 };
const PRIMO = { id: 2, guid: 'p2', nome: 'Primo', quota: 3 };
const el = (id, classe, altro = {}) => ({ id, guid: `g${id}`, classe, piano: 1, ...altro });
const ELEMENTI = [
  el(10, 'IfcWall', { tipo: 'M30', materiali: ['Laterizio', 'Intonaco'], pset: { Pset_WallCommon: { FireRating: 'REI 60', Status: ['EXISTING'] } }, quantita: { Area: 1 } }),
  el(11, 'IfcWall', { tipo: 'M10', piano: 2, pset: { Pset_WallCommon: { FireRating: 'rei 60', Status: ['NEW'] } }, quantita: { Area: 2 } }),
  el(12, 'IfcDoor', { tipo: 'P', pset: { Pset_DoorCommon: { Status: 'DEMOLISH' } }, quantita: { Area: 3 } }),
  el(13, 'IfcStair', { tipo: 'Scala', pset: { Pset_StairCommon: { FireRating: 'REI 120' } } }), // senza geometria: la hanno le rampe
  el(14, 'IfcStairFlight'), el(15, 'IfcStairFlight', { piano: 2 }),
];
/** Scena con un motore finto che ricorda che cosa si vede e con quale aspetto. */
function prepara(modelli = [{ id: 'v1', titolo: 'Arch', disciplina: 'architettonico', elementi: ELEMENTI }]) {
  const aspetto = new Map();
  const spenti = new Set();
  let chiamate = 0;
  const scena = new Scena({
    mostra: async (m, id, si) => { for (const i of id) si ? spenti.delete(`${m}/${i}`) : spenti.add(`${m}/${i}`); },
    stile: async (m, id, s) => { chiamate += id.length; for (const i of id) s ? aspetto.set(`${m}/${i}`, s) : aspetto.delete(`${m}/${i}`); },
    ridisegna: async () => {},
  });
  for (const m of modelli) {
    const albero = { id: 0, classe: 'IFCPROJECT', figli: [{ id: 13, classe: 'IFCSTAIR', figli: [{ id: 14, classe: 'X', figli: [] }, { id: 15, classe: 'X', figli: [] }] }] };
    scena.aggiungiModello(new Modello(m, { elementi: m.elementi, piani: [PRIMO, TERRA] }, albero, m.elementi.filter((e) => e.classe !== 'IfcStair').map((e) => e.id), m.mancanti ?? []));
  }
  return { scena, aspetto, spenti, stili: () => chiamate };
}
const regola = (nome, filtri, colore, altro = {}) => ({ nome, filtri, modo: 'tutti', colore, opacita: 1, ...altro });
const lente = (regole, altri = { colore: null, opacita: 1 }) => ({ formato: 1, regole, altri });
const f = (campo, op, valore) => (valore === undefined ? { campo, op } : { campo, op, valore });
const id = (scena, s, m = 'v1') => [...(s.get(m) ?? [])].map((i) => scena.modelli.get(m).elementi[i].id).sort((a, b) => a - b);
const ROSSO = '#ff0000';
const BLU = '#0000ff';

test('vince la prima regola che vale; un insieme colora le sue parti; il conto è quello di Esplora', () => {
  const { scena } = prepara();
  const rei = regola('REI 60', [f('pset.*.FireRating', '=', 'REI 60')], ROSSO);
  const muri = regola('Muri e scale', [f('classe', '=', 'IfcWall'), f('classe', '=', 'IfcStair')], BLU, { modo: 'uno' });
  const k = L.calcolaLente(scena, lente([rei, muri]));
  assert.deepEqual(k.voci.map((v) => [v.etichetta, id(scena, v.elementi), v.quanti, v.rispondono]), [['REI 60', [10, 11], 2, 2], ['Muri e scale', [14, 15], 2, 3]]);
  assert.deepEqual(L.calcolaLente(scena, lente([muri, rei])).voci.map((v) => v.quanti), [4, 0]);
  // spenta: gli elementi passano alle regole dopo; una regola da finire non vale e non rompe le altre
  assert.deepEqual(L.calcolaLente(scena, lente([{ ...rei, spenta: true }, regola('?', [f('classe', '=', '')], ROSSO), muri])).voci.map((v) => [v.regola, v.quanti]), [[1, 0], [2, 4]]);
});

test('gli altri elementi: colore loro, grigi, trasparenti, nascosti', async () => {
  const { scena, aspetto, spenti } = prepara();
  const muri = [regola('Muri', [f('classe', '=', 'IfcWall')], ROSSO, { opacita: 0.5 })];
  const prova = async (altri) => {
    L.applicaLente(scena, { dati: lente(muri, altri), titolo: 'x', id: null });
    await scena.applica();
    return [aspetto.get('v1/10'), aspetto.get('v1/12') ?? null, spenti.has('v1/12')];
  };
  const muro = { colore: ROSSO, opacita: 0.5 };
  assert.deepEqual(await prova(L.TRATTAMENTI.proprio.altri), [muro, null, false]);
  assert.deepEqual(await prova(L.TRATTAMENTI.grigio.altri), [muro, { colore: '#c9ccd1', opacita: 1 }, false]);
  assert.deepEqual(await prova(L.TRATTAMENTI.trasparenti.altri), [muro, { colore: null, opacita: 0.12 }, false]);
  assert.equal((await prova(L.TRATTAMENTI.nascosti.altri))[2], true);
  assert.deepEqual(scena.contaVisibili(), { visibili: 2, totale: 5 });
  scena.colora(null);
  await scena.applica();
  assert.deepEqual([aspetto.size, spenti.size], [0, 0], 'spenta la lente torna tutto com\'era');
  // opacità zero in una regola: quegli elementi spariscono
  L.applicaLente(scena, lente([regola('Muri', [f('classe', '=', 'IfcWall')], ROSSO, { opacita: 0 })]));
  await scena.applica();
  assert.deepEqual([...spenti].sort(), ['v1/10', 'v1/11']);
});

test('primo piano sopra una lente: tornando alla vista normale la lente c\'è ancora', async () => {
  const { scena, aspetto } = prepara();
  L.applicaLente(scena, { id: 'a', titolo: 'A', dati: lente([regola('Muri', [f('classe', '=', 'IfcWall')], ROSSO)], { colore: null, opacita: 0 }) });
  scena.mostraInPrimoPiano([{ etichetta: 'x', colore: BLU, elementi: new Map([['v1', new Set([2])]]), quanti: 1 }]);
  assert.equal(scena.visibile(scena.modelli.get('v1'), 2), true, 'il primo piano si vede anche se la lente lo nasconde');
  assert.equal(scena.colorazioneScelta.lente.id, 'a');
  scena.vistaNormale();
  await scena.applica();
  assert.equal(scena.colorazione.lente.id, 'a');
  assert.equal(aspetto.get('v1/10').colore, ROSSO);
  assert.equal(scena.visibile(scena.modelli.get('v1'), 2), false);
});

test('coloriLente e nascostiLente non toccano la scena (tavole)', () => {
  const { scena } = prepara();
  const d = lente([regola('Muri', [f('classe', '=', 'IfcWall')], ROSSO), regola('Porte', [f('classe', '=', 'IfcDoor')], ROSSO), regola('Primo', [f('piano', '=', 'Primo')], BLU, { opacita: 0 })],
    { colore: '#cccccc', opacita: 1 });
  const c = L.coloriLente(scena, d);
  assert.deepEqual([...c.keys()], [ROSSO, '#cccccc']);
  assert.deepEqual([id(scena, c.get(ROSSO)), id(scena, c.get('#cccccc'))], [[10, 11, 12], [14]]);
  assert.deepEqual(id(scena, L.nascostiLente(scena, d)), [15]);
  assert.equal(scena.colorazione, null);
  assert.deepEqual([...L.coloriLente(scena, lente([], { colore: null, opacita: 0 })).keys()], []);
  assert.equal(id(scena, L.nascostiLente(scena, lente([], { colore: null, opacita: 0 }))).length, 5);
});

test('ciò che non è nell\'indice non risponde a nessuna regola, come in Esplora', () => {
  const m = { id: 'v1', titolo: 'A', disciplina: 'altro', elementi: ELEMENTI, mancanti: [{ id: 99, guid: '', classe: 'IfcWall' }] };
  const { scena } = prepara([m]);
  assert.equal(L.calcolaLente(scena, lente([regola('Muri', [f('classe', '=', 'IfcWall')], ROSSO)])).voci[0].rispondono, 2);
});

test('una regola per ogni valore', () => {
  const { scena } = prepara();
  const nomi = (campo) => L.proponiRegole(scena, campo).regole.map((r) => r.nome);
  assert.deepEqual(L.proponiRegole(scena, 'pset.Pset_WallCommon.FireRating').regole.map((r) => [r.nome, r.filtri]), [['REI 60', [f('pset.Pset_WallCommon.FireRating', '=', 'REI 60')]]], 'maiuscole e minuscole insieme');
  assert.deepEqual(nomi('classe'), ['Rampa di scala', 'Muro', 'Porta', 'Scala']);
  assert.deepEqual(nomi('disciplina'), ['Architettonico']);
  assert.deepEqual(nomi('pset.X.y'), []);
  // molti valori diversi: 24 regole e una per il resto; grandezze: cinque fasce che non perdono nessuno
  const tanti = Array.from({ length: 100 }, (_, i) => el(i + 100, 'IfcBeam', { nome: `T${i}`, quantita: { Area: i / 7 } }));
  const { scena: s2 } = prepara([{ id: 'v1', titolo: 'A', disciplina: 'altro', elementi: tanti }]);
  const p = L.proponiRegole(s2, 'nome');
  assert.deepEqual([p.regole.length, p.esclusi, new Set(p.regole.map((r) => r.colore)).size], [25, 76, 25]);
  const fasce = L.lentePer(s2, 'quantita.Area');
  assert.equal(fasce.fasce, true);
  const conti = L.calcolaLente(s2, fasce.dati).voci.map((v) => v.quanti);
  assert.deepEqual([conti.length, conti.reduce((a, b) => a + b)], [5, 100]);
  L.controllaDati(p.regole.length && fasce.dati);
});

test('lenti pronte: valide, con la loro ragione quando non si possono usare', () => {
  const { scena } = prepara();
  for (const p of L.PRONTE) {
    assert.deepEqual(L.controllaDati(p.crea(scena)), p.crea(scena), p.id);
    assert.equal(p.manca(scena), null, p.id);
  }
  const conta = (idl) => Object.fromEntries(L.calcolaLente(scena, L.lentePronta(scena, idl)).voci.map((v) => [v.etichetta, v.quanti]));
  assert.deepEqual(conta('pronta:piano'), { Terra: 3, Primo: 2 });
  assert.deepEqual(conta('pronta:disciplina'), { Architettonico: 5 });
  assert.deepEqual(conta('pronta:fase'), { Esistente: 1, Demolito: 1, Nuovo: 1, Temporaneo: 0 });
  assert.deepEqual(conta('pronta:mancanti:pset.*.FireRating'), { 'Senza «FireRating»': 3, 'Con «FireRating»': 2 });
  assert.equal(L.lentePronta(scena, 'pronta:mancanti:tipo').titolo, 'Dati mancanti: Tipo');
  assert.equal(L.lentePronta(scena, 'pronta:boh'), null);
  const { scena: senza } = prepara([{ id: 'v1', titolo: 'A', disciplina: 'altro', elementi: [el(1, 'IfcWall')] }]);
  assert.match(L.PRONTE.find((p) => p.id === 'pronta:fase').manca(senza), /Status/);
});

test('esiti delle verifiche: l\'ultima finita di ogni modello, e si dice dove manca', async (t) => {
  const { scena } = prepara([{ id: 'v1', titolo: 'A', disciplina: 'altro', elementi: ELEMENTI }, { id: 'v2', titolo: 'B', disciplina: 'altro', elementi: ELEMENTI }]);
  const verifiche = [
    { id: 'i1', tipo: 'ids', titolo: 'Vecchia', stato: 'pronto', versioni: ['v1'], creato_il: '2026-01-01T00:00:00', esiti: [{ versione: 'v1', guid: 'g12', superato: false }] },
    { id: 'i2', tipo: 'ids', titolo: 'Nuova', stato: 'pronto', versioni: ['v1'], creato_il: '2026-02-01T00:00:00', esiti: [{ versione: 'v1', guid: 'g10', superato: false }] },
    { id: 'i3', tipo: 'ids', titolo: 'In coda', stato: 'in_coda', versioni: ['v1'], creato_il: '2026-03-01T00:00:00', esiti: [] },
    { id: 'c1', tipo: 'clash', titolo: 'Clash', stato: 'pronto', versioni: ['v1', 'v2'], creato_il: '2026-01-01T00:00:00',
      esiti: [{ stato: 'nuovo', a: { modello: 0, guid: 'g10' }, b: { versione: 'v2', guid: 'g12' } }, { stato: 'risolto', a: { modello: 0, guid: 'g10' }, b: { modello: 1, guid: 'g11' } }] },
  ];
  const chieste = [];
  t.mock.method(globalThis, 'fetch', async (u) => {
    chieste.push(u);
    const uno = /\/verifiche\/(\w+)$/.exec(u);
    return Response.json(uno ? verifiche.find((v) => v.id === uno[1]) : verifiche.map(({ esiti, ...v }) => v));
  });
  await L.preparaLente(scena, L.lentePronta(scena, 'pronta:piano'));
  assert.equal(chieste.length, 0, 'una lente che non ne ha bisogno non chiede niente');
  const ids = await L.leggiLente(scena, 'pronta:ids');
  assert.deepEqual(L.calcolaLente(scena, ids).voci.map((v) => id(scena, v.elementi)), [[10], []]);
  const { fonti, senza } = L.esitiLetti(scena, 'verifica.ids');
  assert.deepEqual([fonti.map((x) => x.titolo), senza], [['Nuova'], ['v2']]);
  const n = chieste.length;
  await L.preparaLente(scena, ids);
  assert.equal(chieste.length, n, 'già letti');
  const k = L.calcolaLente(scena, await L.leggiLente(scena, 'pronta:interferenze'));
  assert.deepEqual(k.voci.map((v) => [id(scena, v.elementi, 'v1'), id(scena, v.elementi, 'v2')]), [[[10], [12]], [[], []], [[], [11]], [[], []]], 'chi ha un\'interferenza nuova e una risolta è nuovo');
});

test('file: andata e ritorno, e file sbagliati', () => {
  const d = lente([regola('Muri', [f('classe', '=', 'IfcWall'), f('tipo', 'manca')], ROSSO, { spenta: true })], { colore: '#cccccc', opacita: 0.5 });
  assert.deepEqual(L.leggiFile(L.scriviFile({ titolo: 'X', dati: d })), { titolo: 'X', descrizione: null, dati: d });
  assert.equal(L.leggiFile(JSON.stringify(d), 'mia lente.json').titolo, 'mia lente');
  for (const [t, m] of [['{', /JSON/], ['null', /lente/], ['[]', /lente/], ['{"dati":{"formato":2,"regole":[]}}', /nuova/], [JSON.stringify(lente([])), /nessuna regola/],
    [JSON.stringify(lente([{ ...d.regole[0], colore: 'red' }])), /colore/], [JSON.stringify(lente([{ ...d.regole[0], filtri: [f('boh', 'esiste')] }])), /sconosciuto/]]) assert.throws(() => L.leggiFile(t), m, t);
});

test('ventimila elementi e trenta regole in meno di un secondo', async () => {
  const classi = ['IfcWall', 'IfcDoor', 'IfcSlab', 'IfcPipeSegment'];
  const molti = Array.from({ length: 24_000 }, (_, i) => el(i + 100, classi[i % 4], { tipo: `T${i % 40}`, piano: 1 + (i % 2), pset: { Pset_A: { a: i % 7, b: 'x' }, Pset_B: { c: `v${i % 30}` } } }));
  const { scena, stili } = prepara([{ id: 'v1', titolo: 'A', disciplina: 'altro', elementi: molti }]);
  await scena.applica();
  const t = performance.now();
  const { dati } = L.lentePer(scena, 'pset.Pset_B.c');
  L.applicaLente(scena, dati);
  await scena.applica();
  const ms = performance.now() - t;
  assert.equal(scena.colorazione.voci.reduce((n, v) => n + v.quanti, 0), 24_000);
  assert.ok(ms < 1000, `${ms} ms`);
  // cambiare un colore tocca solo gli elementi di quella regola
  const prima = stili();
  dati.regole[0].colore = '#123456';
  L.applicaLente(scena, dati);
  await scena.applica();
  assert.equal(stili() - prima, 800);
});
