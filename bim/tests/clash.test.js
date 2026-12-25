import assert from 'node:assert/strict';
import { test } from 'node:test';
import { chiaveCoppia, eseguiClash } from '../src/server/clash.js';
import { AlberoScatole, sovrapposti } from '../src/server/scatole.js';
import { apri } from './aiuti.js';

const coppie = (r) => Object.fromEntries(r.esiti.map((e) => [[e.a.nome, e.b.nome].sort().join(' | '), e]));
const vicino = (a, b, d = 0.3) => assert.ok(Math.abs(a - b) <= d, `${a} invece di ${b}`);

test('rigido: profondità note, contatti e locali esclusi', async () => {
  const { modello } = await apri('clash');
  const r = eseguiClash([modello], { tipo: 'rigido', tolleranza_mm: 10 });
  const c = coppie(r);
  assert.deepEqual(Object.keys(c).sort(), [
    'Blocco | Cubo interno', 'Lastra | Lastra copia', 'Parte 0 | Parte 1', 'Piatto 8 mm | Trave ruotata', 'Trave X | Trave Y',
  ]);
  const travi = c['Trave X | Trave Y'];
  vicino(travi.distanza_mm, -300); // due travi larghe 30 cm
  assert.deepEqual(travi.box, [2, 0, 3, 2.3, 0.3, 3.5]); // 0,3 × 0,3 × 0,5 = 0,045 m³
  const [x, y, z] = travi.punto;
  assert.ok(x > 2 && x < 2.3 && y > 0 && y < 0.3 && z > 3 && z < 3.5, 'il punto sta nel volume comune');
  vicino(c['Blocco | Cubo interno'].distanza_mm, -600); // tutto dentro: 40 cm di parete più i 20 del cubo
  vicino(c['Piatto 8 mm | Trave ruotata'].distanza_mm, -154);
  vicino(c['Parte 0 | Parte 1'].distanza_mm, -50);
  assert.equal(r.riepilogo.incerte, 0, 'anche il pilastro nella tasca del solaio è deciso');
  assert.equal(r.riepilogo.troncato, false);
});

test('rigido: la tolleranza separa i 5 mm del solaio', async () => {
  const { modello } = await apri('clash');
  const nome = 'Muro sotto | Solaio 5 mm';
  vicino(coppie(eseguiClash([modello], { tolleranza_mm: 4 }))[nome].distanza_mm, -5);
  assert.equal(coppie(eseguiClash([modello], { tolleranza_mm: 5.1 }))[nome], undefined);
  for (const e of eseguiClash([modello], { tolleranza_mm: 0 }).esiti) assert.ok(e.distanza_mm <= -4.9, `${e.a.nome} e ${e.b.nome} si toccano soltanto`);
});

test('distanza: 50 mm noti, zero se compenetrati, locali solo se nominati', async () => {
  const { modello } = await apri('clash');
  const colonne = { a: { filtro: { classi: ['IfcColumn'] } } };
  const r = eseguiClash([modello], { tipo: 'distanza', distanza_mm: 51, gruppi: colonne });
  assert.equal(r.esiti.length, 1);
  vicino(r.esiti[0].distanza_mm, 50, 0.1);
  vicino(r.esiti[0].punto[0], 20.425, 1e-3);
  assert.equal(eseguiClash([modello], { tipo: 'distanza', distanza_mm: 49, gruppi: colonne }).esiti.length, 0);
  const interno = coppie(eseguiClash([modello], { tipo: 'distanza', distanza_mm: 10, gruppi: { a: { filtro: { classi: ['ifcbuildingelementproxy'] } } } }));
  assert.equal(interno['Blocco | Cubo interno'].distanza_mm, 0);
  const contatto = eseguiClash([modello], { tipo: 'distanza', distanza_mm: 10, gruppi: { a: { filtro: { classi: ['IfcWall'] } } } });
  assert.deepEqual(contatto.esiti.map((e) => [e.distanza_mm, e.punto]), [[0, [44, 0.15, 1.5]]]); // muri a filo
  const locali = eseguiClash([modello], { gruppi: { a: { filtro: { classi: ['IfcSpace'] } }, b: { filtro: { classi: ['IfcColumn'] } } } });
  assert.deepEqual(locali.esiti.map((e) => e.a.nome), ['101', '101']);
});

test('duplicati', async () => {
  const { modello } = await apri('clash');
  const r = eseguiClash([modello], { tipo: 'duplicati' });
  assert.deepEqual(Object.keys(coppie(r)), ['Lastra | Lastra copia']);
  assert.equal(r.esiti[0].distanza_mm, 0);
  // lo stesso modello caricato due volte: ogni elemento è doppio, anche con lo stesso GUID
  const doppio = eseguiClash([modello, modello], { tipo: 'duplicati', gruppi: { a: { modelli: [0] }, b: { modelli: [1] } } });
  assert.equal(doppio.esiti.length, doppio.riepilogo.elementi_a + 2);
  assert.equal(new Set(doppio.esiti.map((e) => e.chiave)).size, doppio.esiti.length, 'chiavi uniche');
});

test('due modelli con origine interna diversa si sovrappongono nel punto giusto', async () => {
  const [a, b] = [(await apri('clash')).modello, (await apri('impianto')).modello];
  const gruppi = { a: { modelli: [0] }, b: { modelli: [1] } };
  const r = eseguiClash([a, b], { gruppi });
  assert.equal(r.esiti.length, 1);
  assert.deepEqual([r.esiti[0].a.nome, r.esiti[0].b.nome, r.esiti[0].b.modello], ['Trave X', 'Tubo', 1]);
  assert.deepEqual(r.esiti[0].box, [0.95, 0, 3.2, 1.05, 0.3, 3.3]);
  const inverso = eseguiClash([b, a], { gruppi });
  assert.equal(inverso.esiti[0].chiave, r.esiti[0].chiave, 'la chiave non dipende dall’ordine');
});

test('stesso elemento in due modelli escluso, salvo richiesta contraria', async () => {
  const { modello } = await apri('lontano');
  const gruppi = { a: { modelli: [0] }, b: { modelli: [1] } };
  const nomi = (r) => r.esiti.map((e) => `${e.a.nome}/${e.b.nome}`).sort();
  assert.deepEqual(nomi(eseguiClash([modello, modello], { gruppi })), ['Trave X/Trave Y', 'Trave Y/Trave X']);
  assert.equal(eseguiClash([modello, modello], { gruppi, escludi_stesso_elemento: false }).esiti.length, 4);
});

test('esiti ripetibili, massimo e parametri sbagliati', async () => {
  const { modello } = await apri('clash');
  const senzaTempo = (r) => { delete r.riepilogo.secondi; return JSON.stringify(r); };
  assert.equal(senzaTempo(eseguiClash([modello], {})), senzaTempo(eseguiClash([modello], {})));
  const r = eseguiClash([modello], { massimo: 2 });
  assert.deepEqual([r.esiti.length, r.riepilogo.troncato], [2, true]);
  for (const p of [null, { tipo: 'x' }, { tipo: 'distanza' }, { tolleranza_mm: -1 }, { gruppi: { a: { modelli: [3] } } }, { gruppi: { a: { filtro: { classi: 'IfcWall' } } } }]) {
    assert.throws(() => eseguiClash([modello], p), (e) => e.codice === 400);
  }
  const vuoto = eseguiClash([modello], { gruppi: { a: { filtro: { classi: ['IfcPump'] } } } });
  assert.match(vuoto.riepilogo.avvisi[0], /non eseguito/);
  assert.equal(chiaveCoppia('a', 'b'), chiaveCoppia('b', 'a'));
});

test('fase larga: stesso risultato del confronto di tutte le coppie', () => {
  let seme = 7;
  const caso = () => { seme = (seme * 1103515245 + 12345) % 2147483648; return seme / 2147483648; };
  const scatole = Array.from({ length: 600 }, () => {
    const p = [caso() * 30, caso() * 30, caso() * 5];
    return [...p, p[0] + caso() * 3, p[1] + caso() * 3, p[2] + caso()];
  });
  const albero = new AlberoScatole(scatole);
  for (const margine of [0.01, 0, -0.2]) {
    for (const s of scatole.slice(0, 60)) {
      const attesi = scatole.flatMap((q, i) => (sovrapposti(q, s, margine) ? [i] : []));
      assert.deepEqual(albero.cerca(s, margine).sort((x, y) => x - y), attesi);
    }
  }
});
