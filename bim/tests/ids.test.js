// Valutatore degli IDS del servizio (src/server/ids.js). tests/ids/*.json sono gli IDS come li legge common/bim/ids.py:
// li confronta con i file .ids common/tests/test_bim_ids.py.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { test } from 'node:test';
import { ModelloFrammenti, classiConvertite, convertiIfc } from '../src/server/adattatore.js';
import { eseguiIds, espressione, rispetta } from '../src/server/ids.js';
import { IFC, apri } from './aiuti.js';

const leggi = (n) => JSON.parse(fs.readFileSync(new URL(`./ids/${n}.json`, import.meta.url), 'utf8'));
const classi = classiConvertite();
const V = (valore) => ({ valore });

/** Il modello «dati» con qualche riga dell'IFC cambiata. */
async function cambiato(cambi) {
  let testo = fs.readFileSync(IFC('dati.ifc'), 'utf8');
  for (const [da, a] of cambi) { assert.ok(testo.includes(da), da); testo = testo.replaceAll(da, a); }
  const f = path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'bim-ids-')), 'x.ifc');
  fs.writeFileSync(f, testo);
  const m = await ModelloFrammenti.apri(await convertiIfc(f));
  fs.rmSync(path.dirname(f), { recursive: true });
  return m;
}
const specifica = (condizioni, altro = {}) => ({
  nome: 'x', descrizione: '', istruzioni: '', requisiti: '', versioni_ifc: [], obbligo: 'required', problemi: [],
  applicabilita: [{ tipo: 'entity', name: V('IFCWALL') }], condizioni: condizioni.map((c) => ({ cardinalita: 'required', ...c })), ...altro,
});
const una = (m, s) => { const r = eseguiIds([m], { titolo: 't', specifiche: [s] }, {}, classi); return [r.riepilogo.specifiche[0], r.esiti]; };

test('ogni condizione, con il suo esito e il motivo', async () => {
  const { modello } = await apri('dati');
  const r = eseguiIds([modello], leggi('condizioni'), { versioni: ['v-1'], file: 'condizioni.ids' }, classi);
  const S = 'superata'; const N = 'non_superata'; const E = 'non_eseguita';
  const attesi = [
    [S], [N, 'Proprietà «FireRating», valore: richiesto REI 60, trovato REI 120'], [N, 'Proprietà «FireRating», tipo di dato: richiesto IFCTEXT, trovato IFCLABEL'],
    [S], [S], [N, 'Proprietà «ThermalTransmittance», valore: richiesto ≥ 0.1 e < 0.28, trovato 0.28'], [N, 'Manca la proprietà Combustible'],
    [N, 'Manca il gruppo di proprietà Pset_DoorCommon'], [N, 'Proprietà «FireRating»: non deve esserci'],
    [N, 'Proprietà «FireRating», valore: richiesto il modello «EI [0-9]+», trovato REI 120'],
    [N, 'Proprietà «Finitura»: di un genere che IDS non considera (complessa o riferimento)'], [S], [S], [N, 'Attributo, nome: richiesto Tag, non presente'],
    [N, 'Attributo «Name», valore: richiesto lunghezza fra 3 e 6, trovato Porta 1'], [S], [N, 'Classificazione: assente'], [S],
    [N, 'Materiale, valore: richiesto Acciaio, trovato Legno', 'Materiale: assente'], [S], [N, 'Parte di: assente', 'Parte di: assente'],
    [N, 'Proprietà «FireRating», valore: richiesto REI 90, trovato REI 120'], [S], [N, 'Classe «IFCWALL», tipo predefinito: richiesto PARTITIONING, trovato SOLIDWALL'],
    [N], [S], ['non_applicabile'], [N], [E], [E], [E], [E], [E],
  ];
  assert.deepEqual(r.riepilogo.specifiche.map((s, i) => [s.esito, ...r.esiti.filter((e) => e.chiave.startsWith(`s${i}.`)).map((e) => e.motivo)]), attesi);
  // una specifica non eseguita dice sempre perché e non conta fra le superate
  for (const s of r.riepilogo.specifiche.filter((x) => x.esito === E)) assert.ok(s.nota.length > 20, s.nome);
  assert.deepEqual([r.riepilogo.superate, r.riepilogo.non_superate, r.riepilogo.non_eseguite, r.riepilogo.elementi_falliti], [10, 17, 5, 3]);
  assert.deepEqual([r.riepilogo.file, r.riepilogo.titolo, r.riepilogo.versioni], ['condizioni.ids', 'Prove di ogni condizione', ['v-1']]);
  const e = r.esiti[0];
  assert.deepEqual(e, { chiave: `s1.${e.guid}`, specifica: 'Resistenza al fuoco sbagliata', versione: 'v-1', id: 55, guid: '0ptC4ay7HORRONSjvYg4sM', classe: 'IfcWall',
    nome: 'Muro 1', superato: false, motivi: [e.motivo], motivo: 'Proprietà «FireRating», valore: richiesto REI 60, trovato REI 120' });
});

test('espressioni regolari di XSD', () => {
  const casi = [
    ['[A-Z]{2}\\d+', 'AB12', 'xAB12'], ['a.c', 'abc', 'a\nc'], ['DT(01|02)', 'DT02', 'DT03'], ['^a$', '^a$', 'a'], ['\\i\\c*', 'nome.1', '1nome'],
    ['[a-z-[aeiou]]+', 'bcd', 'bad'], ['[^0-9]+', 'à-è', 'a1'], ['A\\-1', 'A-1', 'A1'], ['[a\\-b]+', 'a-b', 'c'], ['[-a]+', '-a', 'b'], ['\\p{Lu}+', 'ÀB', 'àb'],
    ['(.*[^A-Za-z0-9])?PMP[0-9]*([^A-Za-z0-9].*)?', 'X-PMP01-2', 'XPMPA'], ['a/b', 'a/b', 'ab'], ['a|b', 'b', 'ab'],
  ];
  for (const [r, si, no] of casi) assert.deepEqual([espressione(r).test(si), espressione(r).test(no)], [true, false], r);
  for (const r of ['(?:a)', 'a*?', '[a', '\\q', '(a', '\\p{IsBasicLatin}', 'a\\']) assert.throws(() => espressione(r), /espressione/, r);
});

test('confronto dei valori: tipi, tolleranza, limiti, lunghezze', () => {
  const casi = [
    [V('42'), 42, 'IFCREAL', true], [V('42.0'), 42, 'IFCREAL', true], [V('4.2e1'), 42, 'IFCREAL', true], [V('42,0'), 42, 'IFCREAL', false], [V('42'), 42.00001, 'IFCREAL', true],
    [V('42'), 42.0001, 'IFCREAL', false], [V('42.0'), 42, 'IFCINTEGER', false], [V('42'), '42', 'IFCLABEL', true], [V('042'), '42', 'IFCLABEL', false],
    [V('true'), true, 'IFCBOOLEAN', true], [V('TRUE'), true, 'IFCBOOLEAN', false], [V('0'), false, 'IFCBOOLEAN', true],
    [{ base: 'double', minInclusive: '0', maxExclusive: '1' }, 0, 'IFCREAL', true], [{ base: 'double', minInclusive: '0', maxExclusive: '1' }, 1, 'IFCREAL', false],
    [{ base: 'double', minExclusive: '0' }, 1e-9, 'IFCREAL', true], [{ base: 'double', minInclusive: '0' }, '5', 'IFCLABEL', false],
    [{ base: 'date', minInclusive: '2026-01-01' }, '2026-12-25', 'IFCDATE', true], [{ base: 'date', maxInclusive: '2026-01-01' }, '2026-12-25', 'IFCDATE', false],
    [{ base: 'string', length: 2 }, 'è😀', 'IFCLABEL', true], [{ base: 'string', enumeration: ['a', 'b'], maxLength: 1 }, 'c', 'IFCLABEL', false],
    [{ base: 'string', pattern: ['a+', 'b+'] }, 'bb', 'IFCLABEL', true], [{ base: 'string', pattern: ['.*'] }, 5, 'IFCREAL', false],
  ];
  for (const [v, x, tipo, atteso] of casi) assert.equal(rispetta(v, x, tipo), atteso, `${JSON.stringify(v)} ${x} ${tipo}`);
});

test('unità del modello, valori vuoti, gruppi predefiniti', async () => {
  const lunghezza = { tipo: 'property', propertySet: V('Pset_WallCommon'), baseName: V('FireRating'), dataType: 'IFCLENGTHMEASURE', value: V('0.3') };
  const trecento = await cambiato([["IFCLABEL('REI 120')", 'IFCLENGTHMEASURE(300.)']]);
  assert.equal(una(trecento, specifica([lunghezza]))[0].esito, 'superata'); // 300 mm
  assert.equal(una(trecento, specifica([{ ...lunghezza, value: V('300') }]))[1][0].motivo, 'Proprietà «FireRating», valore: richiesto 300, trovato 0.3');
  // unità che non si sa convertire: né superata né non superata
  const ignota = await cambiato([["IFCLABEL('REI 120')", 'IFCLENGTHMEASURE(300.)'], ['#1=IFCSIUNIT(*,.LENGTHUNIT.,.MILLI.,.METRE.)', "#1=IFCCONTEXTDEPENDENTUNIT($,.LENGTHUNIT.,'spanne')"]]);
  const [s] = una(ignota, specifica([lunghezza]));
  assert.deepEqual([s.esito, /unità di misura/.test(s.nota)], ['non_eseguita', true], JSON.stringify(s));
  // proprietà scritta senza valore: non è compilata, e una facoltativa vuota va bene
  const vuota = await cambiato([["IFCLABEL('REI 120')", '$']]);
  const presenza = { tipo: 'property', propertySet: V('Pset_WallCommon'), baseName: V('FireRating') };
  assert.equal(una(vuota, specifica([presenza]))[1][0].motivo, 'Proprietà «FireRating», valore: non presente');
  assert.equal(una(vuota, specifica([{ ...presenza, cardinalita: 'optional', value: V('x') }]))[0].esito, 'superata');
  // con un requisito fallito e uno non controllabile vale quello fallito, e la nota lo dice
  const [misto] = una(vuota, specifica([presenza, { tipo: 'attribute', name: V('OwnerHistory') }]));
  assert.equal(misto.esito, 'non_superata');
  assert.match(misto.nota, /non si è potuta controllare.*OwnerHistory/);
});

test('più modelli insieme, schema diverso, esiti troncati', async () => {
  const [a, b] = [(await apri('dati')).modello, (await apri('impianto')).modello];
  const tag = specifica([{ tipo: 'attribute', name: V('Tag') }], { applicabilita: [{ tipo: 'entity', name: { base: 'string', pattern: ['IFC(WALL|DOOR|PIPESEGMENT)'] } }] });
  const r = eseguiIds([a, b], { titolo: '', specifiche: [tag, { ...tag, versioni_ifc: ['IFC2X3', 'IFC4'] }] }, { versioni: ['A', 'B'], file: 'f.ids', massimo: 2 }, classi);
  assert.deepEqual(r.riepilogo.specifiche.map((s) => [s.applicabili, s.falliti]), [[4, 3], [4, 3]]);
  assert.deepEqual([r.esiti.length, r.riepilogo.troncato, r.riepilogo.elementi_falliti, r.riepilogo.titolo], [2, true, 3, 'f.ids']);
  assert.deepEqual(r.esiti.map((e) => e.versione), ['A', 'B']);
  assert.throws(() => eseguiIds([a], { specifiche: [] }, {}, classi), (e) => e.codice === 422);
  assert.throws(() => eseguiIds([a], { specifiche: [tag] }, { versioni: ['A', 'B'] }, classi), (e) => e.codice === 422);
  // classe, attributo e gruppo ricavati dal modello per i piani
  const piani = una(a, specifica([{ tipo: 'attribute', name: V('Description') }], { applicabilita: [{ tipo: 'entity', name: V('IFCBUILDINGSTOREY') }] }))[1];
  assert.deepEqual(piani.map((e) => [e.classe, e.nome]), [['IfcBuildingStorey', 'Piano terra'], ['IfcBuildingStorey', 'Piano primo']]);
});
