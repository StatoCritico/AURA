import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { after, test } from 'node:test';
import { ModelloFrammenti, attributiDi, convertiIfc } from '../src/server/adattatore.js';
import { confronta } from '../src/server/confronto.js';
import { scriviIndice } from '../src/server/indice.js';
import { controlla, leggiDati, nuovoGuid, scriviDati, scriviValore } from '../src/server/scrivi.js';
import { argomenti, leggiTesto, scorri, scriviReale, scriviTesto, testata } from '../src/server/step.js';
import { IFC } from './aiuti.js';

const cartella = fs.mkdtempSync(path.join(os.tmpdir(), 'bim-scrivi-'));
after(() => fs.rmSync(cartella, { recursive: true, force: true }));
let n = 0;
const MURO = '0ptC4ay7HORRONSjvYg4sM'; const PORTA = '31eBV14YLVHRSNJtuldl1t'; const ARMADIO = '2ESC9Tz9LIlOOC5ZMqGa5g';
const WALL = 'Pset_WallCommon';

/** dati.ifc con altre entità in fondo: Pset condivisi, proprietà condivise, testi fuori norma. */
function modello({ altre = [], cambia = (t) => t } = {}) {
  const p = path.join(cartella, `m${n++}.ifc`);
  const t = fs.readFileSync(IFC('dati.ifc'), 'latin1');
  const i = t.lastIndexOf('ENDSEC;');
  fs.writeFileSync(p, cambia(t.slice(0, i) + altre.map((x) => `${x}\n`).join('') + t.slice(i)), 'latin1');
  return p;
}
const CONDIVISO = [
  "#200=IFCPROPERTYSINGLEVALUE('Reparto',$,IFCLABEL('A'),$);", "#201=IFCPROPERTYSINGLEVALUE('Posti',$,IFCINTEGER(4),$);",
  "#202=IFCPROPERTYSET('0000000000000000000200',$,'Dati',$,(#200,#201));",
  `#203=IFCRELDEFINESBYPROPERTIES('0000000000000000000201',$,$,$,(#55,#74,#93),#202);`];
function correggi(p, modifiche) {
  const uscita = path.join(cartella, `u${n++}.ifc`);
  return { uscita, esito: scriviDati(p, uscita, { modifiche }) };
}
const leggi = (p, proprieta) => leggiDati(p, { guid: [MURO, PORTA, ARMADIO], proprieta }).elementi;
async function indice(p) {
  const m = await ModelloFrammenti.apri(await convertiIfc(p));
  const f = path.join(cartella, `i${n++}.json`);
  scriviIndice(m, f);
  return JSON.parse(fs.readFileSync(f, 'utf8'));
}
const istruzioni = (p) => { const x = new Map(); scorri(p, (b, da, a) => { const e = testata(b, da, a); if (e) x.set(e.id, b.latin1Slice(da, a)); }); return x; };
/** Le modifiche viste dalla conversione: {guid: [campi]}. */
async function differenze(prima, dopo) {
  const r = confronta(await indice(prima), await indice(dopo));
  assert.deepEqual([r.aggiunti, r.tolti], [[], []]);
  return Object.fromEntries(r.modificati.map((m) => [m.guid, m.modifiche]));
}

test('testi STEP: andata e ritorno, apici, barre, accenti, emoji, righe', () => {
  for (const t of ['', "l'aula", 'a\\b', 'perché è così', '\\X2\\ finto', 'riga 1\nriga 2', '東京', '🔥 fuoco', 'àa', "''"]) {
    const s = scriviTesto(t);
    assert.match(s, /^'[ -~]*'$/, 'solo caratteri ammessi');
    assert.equal(leggiTesto(s), t);
  }
  assert.equal(scriviTesto('è à'), "'\\X2\\00E8\\X0\\ \\X2\\00E0\\X0\\'");
  assert.equal(leggiTesto("'\\X\\E8'"), 'è');
  assert.equal(leggiTesto("'\\S\\h'"), 'è');
  assert.equal(leggiTesto("'citt\xc3\xa0'"), 'città', 'UTF-8 in chiaro');
  assert.equal(leggiTesto("'citt\xe0'"), 'città', 'latin1 in chiaro');
});

test('numeri e valori STEP con il loro tipo', () => {
  assert.deepEqual([2, 0.28, 1e-7, 1.5e22, -0, -3].map(scriviReale), ['2.', '0.28', '1.E-7', '1.5E22', '0.', '-3.']);
  assert.equal(scriviValore(3, 'IFCINTEGER'), 'IFCINTEGER(3)');
  assert.equal(scriviValore(true, 'IFCLOGICAL'), 'IFCLOGICAL(.T.)');
  for (const [v, t] of [['x', 'IFCREAL'], [1, 'IFCLABEL'], [true, 'IFCLABEL'], [1.5, 'IFCINTEGER'], [NaN, 'IFCREAL'], ['x'.repeat(256), 'IFCLABEL'], ['x', 'IFCLABEL);#1=X('], [1, undefined]]) {
    assert.throws(() => scriviValore(v, t), (e) => e.codice === 422, `${v} ${t}`);
  }
});

test('argomenti: testi con virgole e parentesi, commenti, elenchi annidati', () => {
  const t = "#1=IFCX('a,(b''',$ , (#2,(#3,#4)),/* , ( */ .T.,());";
  const { valori } = argomenti(t, t.indexOf('('));
  assert.deepEqual(valori.map(([a, b]) => t.slice(a, b)), ["'a,(b'''", '$', '(#2,(#3,#4))', '/* , ( */ .T.', '()']);
  assert.deepEqual(argomenti('X()', 1).valori, []);
});

test('scorri: istruzioni a cavallo dei blocchi, «;» nei testi e nei commenti', () => {
  const p = path.join(cartella, 'grande.ifc');
  const lungo = 'x;'.repeat(3 * 1024 * 1024);
  fs.writeFileSync(p, `ISO-10303-21;\nDATA;/* ; */\n#1=IFCA('${lungo}');\n${Array.from({ length: 300000 }, (_, i) => `#${i + 2}=IFCB('it''s; ok',${i});`).join('\n')}\nENDSEC;\n`);
  let quante = 0; let fine = 0;
  scorri(p, (b, da, a) => { const e = testata(b, da, a); if (e) { quante++; assert.equal(e.id, quante); } fine = a - da; });
  assert.equal(quante, 300001);
  assert.equal(fine, 'ENDSEC;'.length);
});

test('posto degli attributi nei tre schemi', () => {
  for (const s of ['IFC2X3', 'IFC4', 'IFC4X3']) {
    const a = attributiDi(s, 'IFCDOOR');
    assert.deepEqual([a.GlobalId, a.Name, a.Description, a.ObjectType, a.Tag], [0, 2, 3, 4, 7], s);
    assert.equal(attributiDi(s, 'IFCSPACE').LongName, 7);
    assert.equal(attributiDi(s, 'IFCSPACE').Tag, undefined);
    assert.equal(attributiDi(s, 'IFCWALLTYPE').HasPropertySets, 5);
  }
  assert.equal(attributiDi('IFC4', 'IFCNONESISTE'), null);
});

test('leggi: valori, tipi, provenienza e motivi per cui non si cambia', () => {
  const p = modello({ altre: CONDIVISO });
  const r = leggiDati(p, { guid: [MURO, PORTA, 'AAAAAAAAAAAAAAAAAAAAAA'], proprieta: [[WALL, 'IsExternal'], [WALL, 'Reference'], [WALL, 'Status'], [WALL, 'Finitura.Interna'], ['Dati', 'Posti'], ['Nuovo', 'X'], [WALL, 'ThermalTransmittance']] });
  assert.equal(r.schema, 'IFC4');
  assert.deepEqual(r.mancanti, ['AAAAAAAAAAAAAAAAAAAAAA']);
  const m = r.elementi[MURO];
  assert.deepEqual(m.attributi, { Name: 'Muro 1', Description: null, ObjectType: null, Tag: 'M-001' });
  assert.deepEqual(m.proprieta[0], { v: true, t: 'IFCBOOLEAN', o: 'elemento' }, 'l’elemento prevale sul tipo');
  assert.deepEqual(m.proprieta[1], { v: 'TIPO', t: 'IFCLABEL', o: 'tipo' });
  assert.match(m.proprieta[2].x, /valore solo/);
  assert.match(m.proprieta[3].x, /composta/);
  assert.deepEqual(m.proprieta[4], { v: 4, t: 'IFCINTEGER', o: 'elemento', c: true });
  assert.deepEqual(m.proprieta[5], { v: null, t: null, o: null });
  assert.equal(m.proprieta[6].v, 0.28);
});

test('attributi e proprietà di un elemento solo: cambiano quelli e nient’altro', async () => {
  const p = modello();
  const { uscita, esito } = correggi(p, [{ guid: MURO, attributi: { Name: 'Parete d’ingresso è 1', Description: "l'atrio", Tag: null },
    proprieta: [{ pset: WALL, nome: 'IsExternal', valore: false }, { pset: WALL, nome: 'ThermalTransmittance', valore: 3 }] }]);
  assert.equal(esito.entita_nuove, 0);
  assert.equal(esito.entita_dopo, esito.entita_prima);
  const [a, b] = [istruzioni(p), istruzioni(uscita)];
  assert.deepEqual([...b].filter(([i, t]) => a.get(i) !== t).map(([i]) => i), [55, 99, 101]);
  assert.equal(b.get(101), "#101=IFCPROPERTYSINGLEVALUE('ThermalTransmittance',$,IFCTHERMALTRANSMITTANCEMEASURE(3.),$);", 'il tipo di dato resta');
  assert.match(b.get(55), /'M-001'|,\$,\$\);$/);
  const d = await differenze(p, uscita);
  assert.deepEqual(Object.keys(d), [MURO]);
  assert.deepEqual(d[MURO].map((x) => x.campo).sort(), ['codice', 'descrizione', 'nome', `pset.${WALL}.IsExternal`, `pset.${WALL}.ThermalTransmittance`].sort());
  assert.equal(d[MURO].find((x) => x.campo === 'nome').dopo, 'Parete d’ingresso è 1');
  const testa = (f) => fs.readFileSync(f, 'latin1').split('DATA;')[0];
  assert.equal(testa(p), testa(uscita));
});

test('proprietà del tipo: diventa dell’elemento, il tipo non cambia', async () => {
  // due muri dello stesso tipo: se si toccasse il tipo cambierebbe anche l'altro
  const p = modello({ altre: ["#210=IFCWALL('0000000000000000000210',$,'Muro 2',$,$,#53,#54,'M-002',$);"], cambia: (t) => t.replace("'tipo muro',$,(#55)", "'tipo muro',$,(#55,#210)") });
  const { uscita, esito } = correggi(p, [{ guid: MURO, proprieta: [{ pset: WALL, nome: 'Reference', valore: 'M30' }] },
    { guid: '0000000000000000000210', proprieta: [{ pset: WALL, nome: 'IsExternal', valore: true }] }]);
  assert.equal(esito.pset_nuovi, 1, 'il secondo muro non aveva Pset propri');
  const [a, b] = [istruzioni(p), istruzioni(uscita)];
  for (const i of [94, 95, 96, 97, 98]) assert.equal(a.get(i), b.get(i));
  const r = leggiDati(uscita, { guid: [MURO, '0000000000000000000210'], proprieta: [[WALL, 'Reference'], [WALL, 'IsExternal']] }).elementi;
  assert.deepEqual(r[MURO].proprieta[0], { v: 'M30', t: 'IFCLABEL', o: 'elemento' });
  assert.deepEqual(r['0000000000000000000210'].proprieta.map((x) => [x.v, x.o]), [['TIPO', 'tipo'], [true, 'elemento']]);
  assert.throws(() => correggi(p, [{ guid: MURO, proprieta: [{ pset: WALL, nome: 'Reference', valore: null }] }]), /viene dal tipo/);
});

test('Pset condiviso: chi non è chiesto non cambia', async () => {
  const p = modello({ altre: CONDIVISO });
  const { uscita, esito } = correggi(p, [{ guid: PORTA, proprieta: [{ pset: 'Dati', nome: 'Reparto', valore: 'B' }] }]);
  assert.equal(esito.pset_separati, 1);
  assert.equal(esito.entita_nuove, 3, 'proprietà, Pset e relazione');
  const r = leggi(uscita, [['Dati', 'Reparto'], ['Dati', 'Posti']]);
  assert.deepEqual([MURO, PORTA, ARMADIO].map((g) => r[g].proprieta.map((x) => x.v)), [['A', 4], ['B', 4], ['A', 4]]);
  const d = await differenze(p, uscita);
  assert.deepEqual(Object.fromEntries(Object.entries(d).map(([g, m]) => [g, m.map((x) => x.campo)])), { [PORTA]: ['pset.Dati.Reparto'] });
});

test('Pset condiviso: tutti uguali sul posto, gruppi diversi separati, tutti diversi', () => {
  const p = modello({ altre: CONDIVISO });
  const uno = (v) => ({ proprieta: [{ pset: 'Dati', nome: 'Reparto', valore: v }] });
  let x = correggi(p, [MURO, PORTA, ARMADIO].map((guid) => ({ guid, ...uno('C') })));
  assert.equal(x.esito.entita_nuove, 0);
  assert.deepEqual(Object.values(leggi(x.uscita, [['Dati', 'Reparto']])).map((e) => e.proprieta[0].v), ['C', 'C', 'C']);
  x = correggi(p, [{ guid: MURO, ...uno('1') }, { guid: PORTA, ...uno('2') }, { guid: ARMADIO, ...uno('2') }]);
  let r = leggi(x.uscita, [['Dati', 'Reparto'], ['Dati', 'Posti']]);
  assert.deepEqual([MURO, PORTA, ARMADIO].map((g) => r[g].proprieta.map((y) => y.v)), [['1', 4], ['2', 4], ['2', 4]]);
  x = correggi(p, [{ guid: MURO, ...uno('1') }, { guid: PORTA, ...uno('2') }, { guid: ARMADIO, ...uno(null) }]);
  r = leggi(x.uscita, [['Dati', 'Reparto'], ['Dati', 'Posti']]);
  assert.deepEqual([MURO, PORTA, ARMADIO].map((g) => r[g].proprieta.map((y) => y.v)), [['1', 4], ['2', 4], [null, 4]]);
});

test('proprietà usata da due Pset, relazioni diverse sullo stesso Pset, Pset usato anche dal tipo', () => {
  const p = modello({ altre: [
    "#200=IFCPROPERTYSINGLEVALUE('Reparto',$,IFCLABEL('A'),$);",
    "#202=IFCPROPERTYSET('0000000000000000000200',$,'Dati',$,(#200));", "#204=IFCPROPERTYSET('0000000000000000000204',$,'Dati',$,(#200));",
    "#203=IFCRELDEFINESBYPROPERTIES('0000000000000000000201',$,$,$,(#74),#202);", "#205=IFCRELDEFINESBYPROPERTIES('0000000000000000000205',$,$,$,(#93),#204);",
    "#206=IFCRELDEFINESBYPROPERTIES('0000000000000000000206',$,$,$,(#74),#96);", "#207=IFCRELDEFINESBYPROPERTIES('0000000000000000000207',$,$,$,(#93),#96);"] });
  const { uscita } = correggi(p, [{ guid: PORTA, proprieta: [{ pset: 'Dati', nome: 'Reparto', valore: 'B' }, { pset: WALL, nome: 'Reference', valore: 'P' }] }]);
  const r = leggi(uscita, [['Dati', 'Reparto'], [WALL, 'Reference']]);
  assert.deepEqual([MURO, PORTA, ARMADIO].map((g) => r[g].proprieta.map((y) => y.v)), [[null, 'TIPO'], ['B', 'P'], ['A', 'TIPO']]);
  assert.equal(istruzioni(uscita).get(206).includes('#96'), false, 'la relazione della porta punta alla sua copia');
  assert.equal(istruzioni(uscita).get(96), istruzioni(p).get(96));
});

test('proprietà e Pset nuovi, con tipo dichiarato, e il file resta leggibile', async () => {
  const p = modello({ cambia: (t) => t.replaceAll('\n', '\r\n') });
  const { uscita, esito } = correggi(p, [
    { guid: PORTA, proprieta: [{ pset: 'AURA_Gestione', nome: 'Data prova', valore: '2026-12-31', tipo: 'IFCDATE' }, { pset: 'AURA_Gestione', nome: 'Città', valore: 'Forlì', tipo: 'IFCLABEL' }] },
    { guid: MURO, proprieta: [{ pset: WALL, nome: 'Costo', valore: 12.5, tipo: 'IFCREAL' }] }]);
  assert.deepEqual([esito.pset_nuovi, esito.entita_nuove], [1, 5]);
  assert.ok(!/[^\r]\n/.test(fs.readFileSync(uscita, 'latin1')), 'a capo come nel file');
  const d = await differenze(p, uscita);
  assert.deepEqual(d[PORTA], [{ campo: 'pset.AURA_Gestione.Città', prima: null, dopo: 'Forlì' }, { campo: 'pset.AURA_Gestione.Data prova', prima: null, dopo: '2026-12-31' }]);
  assert.deepEqual(d[MURO], [{ campo: `pset.${WALL}.Costo`, prima: null, dopo: 12.5 }]);
  const guid = [...istruzioni(uscita).values()].map((t) => /^#\d+=IFC(?:REL|PROPERTYSET|WALL|DOOR)\w*\('([^']{22})'/.exec(t)?.[1]).filter(Boolean);
  // il Pset del tipo e quello del muro hanno lo stesso GUID già nel file di partenza
  assert.equal(new Set(guid).size, guid.length - 1, 'GUID nuovi diversi');
  assert.throws(() => correggi(p, [{ guid: PORTA, proprieta: [{ pset: 'X', nome: 'Y', valore: 'z' }] }]), /Tipo di dato/);
});

test('si rifiuta tutto se una modifica non si può fare', () => {
  const p = modello({ altre: ["#210=IFCWALL('0000000000000000000210',$,'Muro 2',$,'proprio',#53,#54,'M-002',.USERDEFINED.);", `#211=IFCDOOR('${ARMADIO}',$,'Doppia',$,$,#72,#73,$,2100.,$,$,$,$);`,
    "#212=IFCPROPERTYSINGLEVALUE('R',$,IFCLABEL('A'),$);", "#213=IFCPROPERTYSET('0000000000000000000213',$,'G',$,(#212));",
    "#214=IFCRELDEFINESBYPROPERTIES('0000000000000000000214',$,$,$,(#74),IFCPROPERTYSETDEFINITIONSET((#213)));"] });
  const casi = [
    [{ guid: 'AAAAAAAAAAAAAAAAAAAAAA', attributi: { Name: 'x' } }, /non è nel file/], [{ guid: ARMADIO, attributi: { Name: 'x' } }, /stesso GUID/],
    [{ guid: '0000000000000000000210', attributi: { ObjectType: null } }, /USERDEFINED/], [{ guid: MURO, attributi: { LongName: 'x' } }, /non ha l’attributo/],
    [{ guid: MURO, proprieta: [{ pset: WALL, nome: 'Status', valore: 'OLD' }] }, /valore solo/], [{ guid: MURO, proprieta: [{ pset: WALL, nome: 'IsExternal', valore: 'forse' }] }, /testo non va bene/],
    [{ guid: MURO, attributi: { Name: 'x'.repeat(256) } }, /troppo lungo/], [{ guid: MURO, attributi: { GlobalId: 'x' } }, /non modificabile/]];
  for (const [m, atteso] of casi) assert.throws(() => correggi(p, [m]), atteso);
  assert.deepEqual(correggi(p, [{ guid: PORTA, proprieta: [{ pset: 'G', nome: 'R', valore: 'B' }] }]).esito.entita_nuove, 0, 'un gruppo con un Pset solo si gestisce');
});

test('IFC2X3 in piedi con OwnerHistory: le entità nuove hanno la storia dell’elemento', () => {
  const p = IFC('piedi.ifc');
  const t = fs.readFileSync(p, 'latin1');
  assert.match(t, /IFC2X3/);
  const [, , guid, storia] = /#(\d+)=IFC(?:BEAM|COLUMN|WALL\w*|SLAB|BUILDINGELEMENTPROXY)\('([^']{22})',(#\d+)/.exec(t);
  const { uscita } = correggi(p, [{ guid, attributi: { Description: 'nuova' }, proprieta: [{ pset: 'Dati', nome: 'Nota', valore: 'sì', tipo: 'IFCTEXT' }] }]);
  const nuove = fs.readFileSync(uscita, 'latin1');
  assert.match(nuove, new RegExp(`IFCPROPERTYSET\\('[^']{22}',${storia},'Dati'`));
  assert.match(nuove, new RegExp(`IFCRELDEFINESBYPROPERTIES\\('[^']{22}',${storia},`));
});

test('il controllo finale scarta un file con una differenza non chiesta', () => {
  const p = modello(); const q = path.join(cartella, 'rovinato.ifc');
  fs.writeFileSync(q, fs.readFileSync(p, 'latin1').replace('5000.,0.', '5001.,0.'), 'latin1');
  assert.throws(() => controlla(p, q, new Set(), 128), /non chieste/);
  assert.deepEqual(controlla(p, p, new Set(), 128), { prima: 128, dopo: 128 });
});

test('file non validi', () => {
  const p = path.join(cartella, 'brutto.ifc');
  const prova = (t, atteso) => { fs.writeFileSync(p, t); assert.throws(() => leggiDati(p, { guid: [MURO] }), atteso); };
  prova('ciao;', /STEP/);
  prova("ISO-10303-21;HEADER;FILE_SCHEMA(('AP214'));ENDSEC;DATA;ENDSEC;", /Schema IFC/);
  prova("ISO-10303-21;HEADER;FILE_SCHEMA(('IFC4'));ENDSEC;DATA;#1=IFCX();#1=IFCX();ENDSEC;", /stesso numero/);
  prova("ISO-10303-21;HEADER;FILE_SCHEMA(('IFC4'));ENDSEC;DATA;#1=IFCX();", /sezione dei dati/);
  assert.match(nuovoGuid(), /^[0-3][0-9A-Za-z_$]{21}$/);
});

test('un gruppo di più Pset in una relazione sola non si tocca e si dice', () => {
  const p = modello({ altre: ["#212=IFCPROPERTYSINGLEVALUE('R',$,IFCLABEL('A'),$);", "#213=IFCPROPERTYSET('0000000000000000000213',$,'G',$,(#212));", "#215=IFCPROPERTYSET('0000000000000000000215',$,'H',$,(#212));",
    "#214=IFCRELDEFINESBYPROPERTIES('0000000000000000000214',$,$,$,(#74),IFCPROPERTYSETDEFINITIONSET((#213,#215)));"] });
  assert.match(leggi(p, [['G', 'R']])[PORTA].proprieta[0].x, /gruppo di Pset/);
  assert.match(leggi(p, [['G', 'Altra']])[PORTA].proprieta[0].x, /gruppo di Pset/);
  assert.throws(() => correggi(p, [{ guid: PORTA, proprieta: [{ pset: 'G', nome: 'R', valore: 'B' }] }]), /gruppo di Pset/);
});
