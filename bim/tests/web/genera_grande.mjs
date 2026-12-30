// Un IFC sintetico con molti elementi, per le prove di prestazione (non sta nel repository: si genera).
//
//   node tests/web/genera_grande.mjs <uscita.ifc> [quanti=24000]
//
// Dodici piani, quattro classi, un gruppo di proprietà per elemento (stato, resistenza al fuoco, zona).
import fs from 'node:fs';

const [, , uscita, n = '24000'] = process.argv;
const quanti = Number(n);
const PIANI = 12;
const CIFRE = '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$';
let g = 0;
const guid = () => {
  let x = ++g;
  let r = '';
  for (let i = 0; i < 21; i++, x = Math.floor(x / 64)) r = CIFRE[x % 64] + r;
  return `'0${r}'`;
};
let k = 0;
const f = fs.openSync(uscita, 'w');
let testo = "ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION((''),'2;1');\nFILE_NAME('grande.ifc','2026-12-25T00:00:00',(''),(''),'','','');\nFILE_SCHEMA(('IFC4'));\nENDSEC;\nDATA;\n";
const riga = (t) => {
  testo += `#${++k}=${t};\n`;
  if (testo.length > 1e6) { fs.writeSync(f, testo); testo = ''; }
  return `#${k}`;
};
const r = (x) => (Number.isInteger(x) ? `${x}.` : String(x));
const punto = (...p) => riga(`IFCCARTESIANPOINT((${p.map(r).join(',')}))`);
const origine = punto(0, 0, 0);
const assi = riga(`IFCAXIS2PLACEMENT3D(${origine},$,$)`);
const contesto = riga(`IFCGEOMETRICREPRESENTATIONCONTEXT($,'Model',3,1.E-05,${assi},$)`);
const metro = riga('IFCSIUNIT(*,.LENGTHUNIT.,$,.METRE.)');
const unita = riga(`IFCUNITASSIGNMENT((${metro}))`);
const progetto = riga(`IFCPROJECT(${guid()},$,'Modello grande',$,$,$,$,(${contesto}),${unita})`);
const base = riga(`IFCLOCALPLACEMENT($,${assi})`);
const edificio = riga(`IFCBUILDING(${guid()},$,'Edificio',$,$,${base},$,$,.ELEMENT.,$,$,$)`);
riga(`IFCRELAGGREGATES(${guid()},$,$,$,${progetto},(${edificio}))`);
const piani = Array.from({ length: PIANI }, (_, i) => riga(`IFCBUILDINGSTOREY(${guid()},$,'Piano ${i}',$,$,${base},$,$,.ELEMENT.,${r(i * 4)})`));
riga(`IFCRELAGGREGATES(${guid()},$,$,$,${edificio},(${piani.join(',')}))`);
const alto = riga('IFCDIRECTION((0.,0.,1.))');
const forme = [[0.8, 0.2, 3], [0.6, 0.1, 2.1], [0.9, 0.9, 0.3], [0.1, 0.9, 0.1]].map(([x, y, z]) => {
  const p = riga(`IFCRECTANGLEPROFILEDEF(.AREA.,$,$,${r(x)},${r(y)})`);
  const s = riga(`IFCEXTRUDEDAREASOLID(${p},${assi},${alto},${r(z)})`);
  const q = riga(`IFCSHAPEREPRESENTATION(${contesto},'Body','SweptSolid',(${s}))`);
  return riga(`IFCPRODUCTDEFINITIONSHAPE($,$,(${q}))`);
});
const CLASSI = [(t) => `IFCWALL(${t},$)`, (t) => `IFCDOOR(${t},$,$,$,$,$)`, (t) => `IFCSLAB(${t},$)`, (t) => `IFCPIPESEGMENT(${t},$)`];
const PSET = ['Pset_WallCommon', 'Pset_DoorCommon', 'Pset_SlabCommon', 'Pset_PipeSegmentTypeCommon'];
const testoP = (nome, v) => riga(`IFCPROPERTYSINGLEVALUE('${nome}',$,IFCLABEL('${v}'),$)`);
const zone = Array.from({ length: 30 }, (_, i) => testoP('Zona', `Z${String(i + 1).padStart(2, '0')}`));
const stati = ['EXISTING', 'NEW', 'DEMOLISH'].map((s) => testoP('Status', s));
const fuoco = [60, 90, 120].map((x) => testoP('FireRating', `REI ${x}`));
const dentro = piani.map(() => []);
const lato = Math.ceil(Math.sqrt(quanti / PIANI));
for (let i = 0; i < quanti; i++) {
  const p = i % PIANI;
  const j = Math.floor(i / PIANI);
  const c = j % 4;
  const dove = riga(`IFCAXIS2PLACEMENT3D(${punto(j % lato, Math.floor(j / lato), p * 4)},$,$)`);
  const e = riga(CLASSI[c](`${guid()},$,'E${i}',$,'Tipo ${j % 8}',${riga(`IFCLOCALPLACEMENT(${base},${dove})`)},${forme[c]},'C${i}'`));
  dentro[p].push(e);
  const prop = [zone[i % 30], stati[i % 3], ...(i % 5 ? [fuoco[i % 3]] : [])];
  riga(`IFCRELDEFINESBYPROPERTIES(${guid()},$,$,$,(${e}),${riga(`IFCPROPERTYSET(${guid()},$,'${PSET[c]}',$,(${prop.join(',')}))`)})`);
}
dentro.forEach((l, i) => riga(`IFCRELCONTAINEDINSPATIALSTRUCTURE(${guid()},$,$,$,(${l.join(',')}),${piani[i]})`));
fs.writeSync(f, `${testo}ENDSEC;\nEND-ISO-10303-21;\n`);
fs.closeSync(f);
console.log(`${uscita}: ${quanti} elementi, ${(fs.statSync(uscita).size / 1e6).toFixed(1)} MB`);
