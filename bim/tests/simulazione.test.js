import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { web } from './ts.js';

const S = await web('dati/simulazione');
const { Modello } = await web('dati/modello');
const { Scena } = await web('dati/scena');
const CASI = JSON.parse(readFileSync(new URL('./dati/simulazione_casi.json', import.meta.url), 'utf8'));

test('stati e confronti: gli stessi casi di common/bim/simulazione.py', () => {
  for (const c of CASI.stati) for (const [g, atteso] of Object.entries(c.casi)) {
    assert.equal(S.stato(c.attivita, g), atteso, `${c.nome} al ${g}`);
    assert.equal(S.stato([...c.attivita].reverse(), g), atteso, `${c.nome} al ${g}, ordine inverso`);
  }
  for (const c of CASI.confronti) for (const [g, [previsto, esito]] of Object.entries(c.casi)) {
    assert.equal(S.previsto(c, g), previsto === null ? null : Number(previsto), g);
    assert.equal(S.confronto(c, g, c.oggi), esito, g);
  }
  assert.equal(S.confronto({ inizio: '2027-01-01', fine: '2027-01-02' }, '2027-01-01', '2027-02-01'), null, 'avanzamento che non si può vedere');
});

test('date e passi', () => {
  assert.equal(S.avanza('2027-02-28', 'giorno'), '2027-03-01');
  assert.equal(S.avanza('2027-12-30', 'settimana'), '2028-01-06');
  assert.equal(S.avanza('2027-01-31', 'mese'), '2027-02-28');
  assert.equal(S.avanza('2028-01-31', 'mese'), '2028-02-29');
  assert.equal(S.avanza('2027-12-15', 'mese'), '2028-01-15');
  assert.equal(S.avanza('2027-03-31', 'mese', -1), '2027-02-28');
  assert.equal(S.avanza('2027-01-15', 'mese', -1), '2026-12-15');
  assert.equal(S.giorniFra('2027-03-27', '2027-03-29'), 2, 'il cambio dell\'ora non conta');
  assert.deepEqual(['2027-02-29', '2027-02-28', '', '27-1-1'].map(S.dataValida), [false, true, false, false]);
});

const el = (id, classe, altro = {}) => ({ id, guid: `g${id}`, classe, piano: 1, ...altro });
const ELEMENTI = [el(1, 'IfcWall'), el(2, 'IfcWall'), el(3, 'IfcSlab'), el(4, 'IfcSpace'), el(5, 'IfcStair'), el(6, 'IfcStairFlight'), el(7, 'IfcBeam')];
const ALBERO = { id: 100, classe: 'IfcProject', figli: [{ id: 5, classe: 'IfcStair', figli: [{ id: 6, classe: 'IfcStairFlight', figli: [] }] }] };
const modello = () => new Modello({ id: 'v', titolo: 'M' }, { schema: 'IFC4', piani: [], elementi: ELEMENTI }, ALBERO, [1, 2, 3, 4, 6, 7], []);
const a = (id, inizio, fine, altro = {}) => ({ id, codice: id, nome: id, livello: 0, gruppo: false, padre_id: null, inizio, fine, cardine: false, avanzamento: '0', ...altro });
const c = (attivita_id, tipo, a_mano, da_regola = []) => ({ id: `c${attivita_id}`, attivita_id, tipo, da_controllare: null, altri_modelli: [],
  modelli: [{ versione: 'v', filtri: [], modo: 'tutti', da_regola, a_mano, errore: null, n_persi: 0, persi: [] }] });
const DATI = {
  oggi: '2027-04-30', dal: '2027-03-01', al: '2027-03-20', economia: { dal: '2027-02-28', previsto: ['0.00', '10.00', '30.00'], sal: [{ data: '2027-03-02', numero: 1, importo: '5.00' }, { data: '2027-05-01', numero: 2, importo: '9.00' }] },
  attivita: [a('G', '2027-03-01', '2027-03-20', { gruppo: true }), a('dem', '2027-03-01', '2027-03-05'), a('muri', '2027-03-06', '2027-03-10', { avanzamento: '100' }), a('scala', '2027-03-06', '2027-03-20'), a('vuota', '2027-03-01', '2027-03-02'), a('prove', '2027-03-20', '2027-03-20')],
  collegamenti: [c('dem', 'demolizione', ['g3']), c('muri', 'costruzione', ['g2', 'mai visto'], ['g1', 'g2']), c('scala', 'costruzione', ['g5']), c('prove', 'solo_tempo', ['g7'])],
};
const nomi = (m, stato) => [...(m.get(stato)?.get('v') ?? [])].map((i) => ELEMENTI[i].id).sort();

test('fotogrammi: chi si vede, con quale colore, e i conteggi', async () => {
  const m = modello();
  const s = new S.Simulatore(DATI, [m]);
  assert.deepEqual([...s.quanti], [['dem', 1], ['muri', 2], ['scala', 1]], 'la scala porta la sua rampa');
  assert.deepEqual(s.senzaElementi().map((x) => x.attivita.id), ['vuota'], 'gruppi e attività di solo tempo non mancano');
  const visto = [];
  const scena = new Scena({ mostra: async (_, ids, v) => { visto.push([v, ids]); }, stile: async () => {}, ridisegna: async () => {} });
  scena.aggiungiModello(m);
  await scena.applica();
  const vede = (giorno, o = {}) => {
    const f = s.fotogramma(giorno, { trasparenti: false, confronto: false, ...o });
    scena.colora(f.colorazione);
    return { f, visibili: ELEMENTI.filter((e, i) => scena.visibile(m, i)).map((e) => e.id) };
  };
  let x = vede('2027-02-28');
  assert.deepEqual(x.visibili, [3, 7], 'il solaio da demolire c\'è già; muri e scala no; il locale resta spento');
  assert.deepEqual(nomi(x.f.stati, 'senza_attivita'), [7]);
  assert.deepEqual(nomi(x.f.stati, 'esistente'), [3]);
  x = vede('2027-03-03');
  assert.equal(x.f.colorazione.voci.find((v) => v.etichetta === 'In demolizione').quanti, 1);
  x = vede('2027-03-06');
  assert.deepEqual(x.visibili, [1, 2, 6, 7], 'demolito e sparito, muri e scala in corso');
  assert.equal(s.fotogramma('2027-03-07', { trasparenti: false, confronto: false }), x.f, 'niente cambia: stesso fotogramma');
  x = vede('2027-03-21');
  assert.deepEqual(x.f.colorazione.voci.filter((v) => v.opacita !== 0).map((v) => v.etichetta), ['Senza attività'], 'i finiti tornano ai colori del modello');
  x = vede('2027-02-28', { trasparenti: true });
  assert.deepEqual(x.visibili, [1, 2, 3, 6, 7]);
  assert.ok(x.f.colorazione.voci.find((v) => v.etichetta === 'Non ancora iniziato').opacita < 0.2);
  x = vede('2027-03-08', { confronto: true });
  assert.deepEqual([nomi(x.f.esiti, 'avanti'), nomi(x.f.esiti, 'indietro')], [[1, 2], [3, 6]]);
  assert.deepEqual(x.visibili, [1, 2, 6, 7], 'il demolito resta nascosto anche nel confronto');
  assert.deepEqual(vede('2027-02-28', { confronto: true }).visibili, [1, 2, 3, 7], 'un\'attività avanti prima del tempo si vede');
  assert.equal(s.fotogramma('2027-05-01', { trasparenti: false, confronto: true }).esiti.size, 0, 'nel futuro niente confronto');
  assert.deepEqual(s.elemento('v', 5, '2027-03-07').attivita.map((y) => y.id), ['scala']);
  assert.equal(s.elemento('v', 3, '2027-03-07'), null);
});

test('importi: si leggono, non si calcolano', () => {
  const e = DATI.economia;
  assert.deepEqual(['2020-01-01', '2027-02-28', '2027-03-01', '2027-03-02', '2030-01-01'].map((g) => S.previstoEuro(e, g)), ['0.00', '0.00', '10.00', '30.00', '30.00']);
  assert.deepEqual(['2027-03-01', '2027-03-02', '2027-05-01'].map((g) => S.salAllaData(e, g)?.numero), [undefined, 1, 2]);
  assert.equal(S.previstoEuro(undefined, '2027-03-01'), null);
  assert.deepEqual(S.periodo(DATI), { dal: '2027-02-28', al: '2027-05-01' });
  assert.equal(S.periodo({ ...DATI, dal: null }), null);
});
