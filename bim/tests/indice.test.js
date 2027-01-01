import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { test } from 'node:test';
import { ModelloFrammenti, convertiIfc } from '../src/server/adattatore.js';
import { scriviIndice } from '../src/server/indice.js';
import { apri, IFC, perNome } from './aiuti.js';

const circa = (a, b, d = 2e-4) => a.length === b.length && a.every((x, i) => Math.abs(x - b[i]) <= d);

test('coordinate: metri, Z in alto, come nell’IFC', async () => {
  const { indice, modello } = await apri('clash');
  assert.deepEqual(perNome(indice, 'Trave X').box, [0, 0, 3, 4, 0.3, 3.5]);
  assert.deepEqual(perNome(indice, 'Trave Y').box, [2, -2, 3, 2.3, 2, 3.5]);
  // ruotata di 30° attorno a (60, 0): estremi calcolati a mano
  const [c, s] = [Math.cos(Math.PI / 6), 0.5];
  assert.ok(circa(perNome(indice, 'Trave ruotata').box, [60 - 0.3 * s, 0, 3, 60 + 4 * c, 4 * s + 0.3 * c, 3.5]));
  assert.ok(Math.abs(modello.volume(perNome(indice, 'Trave X').id) - 0.6) < 1e-6);
  assert.ok(Math.abs(perNome(indice, 'Solaio con tasca').geometria.volume - 3.96) < 1e-5);
});

test('coordinate cartografiche: nessuna cifra persa', async () => {
  const { indice } = await apri('lontano');
  assert.deepEqual(perNome(indice, 'Trave X').box, [700000, 4900000, 28, 700004, 4900000.3, 28.5]);
  assert.deepEqual(indice.piani.map((p) => p.quota), [25, 28.5]);
});

test('più modelli aperti insieme non si scambiano le geometrie', async () => {
  await apri('clash');
  const { indice } = await apri('impianto');
  assert.deepEqual(perNome(indice, 'Tubo').box, [0.95, -1, 3.2, 1.05, 1, 3.3]);
  assert.deepEqual(perNome(indice, 'Tubo lontano').box, [100, 100, 10, 101, 100.1, 10.1]);
});

test('proprietà, quantità, tipo, materiali, classificazione, piano', async () => {
  const { indice, statistiche } = await apri('dati');
  assert.equal(indice.schema, 'IFC4');
  assert.equal(indice.progetto.nome, 'Progetto di prova');
  assert.deepEqual(indice.unita.LENGTHUNIT, { nome: 'MILLI_METRE', fattore_si: 0.001 });
  assert.deepEqual(indice.piani.map((p) => [p.nome, p.quota]), [['Piano terra', 0], ['Piano primo', 3.5]]);
  const muro = perNome(indice, 'Muro 1');
  assert.equal(muro.classe, 'IfcWall');
  assert.equal(muro.guid.length, 22);
  assert.equal(muro.tipo, 'Muro 30 cm');
  assert.equal(muro.tipo_predefinito, 'SOLIDWALL');
  assert.equal(muro.codice, 'M-001');
  assert.equal(muro.piano, indice.piani[1].id);
  assert.deepEqual(muro.materiali, ['Calcestruzzo', 'Lana di roccia']);
  assert.deepEqual(muro.classificazioni, [{ sistema: 'Uniclass 2015', codice: 'EF_25_10', nome: 'Walls' }]);
  assert.deepEqual(muro.pset, {
    Pset_WallCommon: {
      Reference: 'TIPO', // solo sul tipo
      IsExternal: true, // sul tipo è false: vale l'elemento
      FireRating: 'REI 120', ThermalTransmittance: 0.28, Status: ['NEW'],
      Temperatura: { min: 5, max: 30, valore: null }, Colori: ['bianco', 'grigio'], 'Finitura.Interna': 'intonaco à è',
    },
  });
  // lunghezza scritta in millimetri → metri
  assert.deepEqual(muro.quantita, { Length: 5, NetSideArea: 13.11, NetVolume: 4.5, GrossWeight: 9000, Pezzi: 3 });
  assert.deepEqual([statistiche.elementi, statistiche.con_geometria, statistiche.classi.IfcDoor], [3, 3, 1]);
});

test('albero spaziale e assiemi', async () => {
  const { indice } = await apri('clash');
  const { spaziale } = indice;
  assert.equal(spaziale.classe, 'IfcProject');
  const piani = spaziale.figli[0].figli[0].figli;
  assert.deepEqual(piani.map((p) => p.nome), ['Piano terra', 'Piano primo']);
  const assieme = piani[1].figli.find((f) => f.classe === 'IfcElementAssembly');
  assert.equal(assieme.elementi.length, 2);
  const parte = perNome(indice, 'Parte 0');
  assert.equal(parte.piano, piani[1].id, 'la parte prende il piano dal suo assieme');
  assert.equal(perNome(indice, 'Assieme').box, null);
  assert.equal(perNome(indice, '101').nome_lungo, 'Locale tecnico');
});

test('IFC2X3 in piedi', async () => {
  const { indice } = await apri('piedi');
  assert.equal(indice.schema, 'IFC2X3');
  const t = perNome(indice, 'Trave in piedi');
  assert.ok(circa(t.box, [1, 2, 3, 5, 2.3, 3.5]));
  assert.ok(Math.abs(t.quantita.Length - 4) < 1e-9);
  assert.equal(indice.piani[1].quota, 3.5);
});

test('quantità con un’unità propria: vale quella, non quella del progetto', async () => {
  // lunghezza in metri in un progetto in millimetri, area in centimetri quadrati, volume con un’unità derivata che non si sa leggere
  const cartella = fs.mkdtempSync(path.join(os.tmpdir(), 'bim-unita-'));
  const file = path.join(cartella, 'unita.ifc');
  const ifc = fs.readFileSync(IFC('dati.ifc'), 'utf8')
    .replace("IFCQUANTITYLENGTH('Length',$,$,5000.,$)", "IFCQUANTITYLENGTH('Length',$,#9001,5.,$)")
    .replace("IFCQUANTITYAREA('NetSideArea',$,$,13.11,$)", "IFCQUANTITYAREA('NetSideArea',$,#9002,131100.,$)")
    .replace("IFCQUANTITYVOLUME('NetVolume',$,$,4.5,$)", "IFCQUANTITYVOLUME('NetVolume',$,#9003,4.5,$)")
    .replace(/ENDSEC;\s*END-ISO/, `#9001=IFCSIUNIT(*,.LENGTHUNIT.,$,.METRE.);
#9002=IFCSIUNIT(*,.AREAUNIT.,.CENTI.,.SQUARE_METRE.);
#9003=IFCDERIVEDUNIT((#9004),.USERDEFINED.,'x');
#9004=IFCDERIVEDUNITELEMENT(#9001,3);
ENDSEC;
END-ISO`);
  fs.writeFileSync(file, ifc);
  const modello = await ModelloFrammenti.apri(await convertiIfc(file));
  scriviIndice(modello, path.join(cartella, 'indice.json'));
  const indice = JSON.parse(fs.readFileSync(path.join(cartella, 'indice.json'), 'utf8'));
  fs.rmSync(cartella, { recursive: true });
  const q = perNome(indice, 'Muro 1').quantita;
  assert.equal(q.Length, 5);
  assert.equal(q.NetSideArea, 13.11);
  assert.equal(q.NetVolume, undefined);
  assert.deepEqual(indice.quantita_unita_ignota, ['NetVolume']);
});
