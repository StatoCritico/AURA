// Indice degli elementi di un modello (indice.json del contratto), letto dai Fragments attraverso l'adattatore.
import fs from 'node:fs';

const PREFISSI = {
  EXA: 1e18, PETA: 1e15, TERA: 1e12, GIGA: 1e9, MEGA: 1e6, KILO: 1e3, HECTO: 1e2, DECA: 1e1,
  DECI: 1e-1, CENTI: 1e-2, MILLI: 1e-3, MICRO: 1e-6, NANO: 1e-9, PICO: 1e-12, FEMTO: 1e-15, ATTO: 1e-18,
};
const POTENZE = { SQUARE_METRE: 2, CUBIC_METRE: 3 };
const VALORI_QUANTITA = {
  IFCQUANTITYLENGTH: ['LengthValue', 'LENGTHUNIT'], IFCQUANTITYAREA: ['AreaValue', 'AREAUNIT'],
  IFCQUANTITYVOLUME: ['VolumeValue', 'VOLUMEUNIT'], IFCQUANTITYWEIGHT: ['WeightValue', 'MASSUNIT'],
  IFCQUANTITYTIME: ['TimeValue', 'TIMEUNIT'], IFCQUANTITYCOUNT: ['CountValue', null],
  IFCQUANTITYNUMBER: ['NumberValue', null],
};
const PROPRIETA = ['IFCPROPERTYSINGLEVALUE', 'IFCPROPERTYLISTVALUE', 'IFCPROPERTYBOUNDEDVALUE',
  'IFCPROPERTYENUMERATEDVALUE', 'IFCPROPERTYTABLEVALUE', 'IFCCOMPLEXPROPERTY', 'IFCPROPERTYREFERENCEVALUE'];
const MATERIALI = ['IFCMATERIAL', 'IFCMATERIALLIST', 'IFCMATERIALCONSTITUENT', 'IFCMATERIALCONSTITUENTSET',
  'IFCMATERIALLAYER', 'IFCMATERIALLAYERSET', 'IFCMATERIALLAYERSETUSAGE', 'IFCMATERIALPROFILE',
  'IFCMATERIALPROFILESET', 'IFCMATERIALPROFILESETUSAGE'];
const FIGLI_MATERIALE = ['ForLayerSet', 'MaterialLayers', 'ForProfileSet', 'MaterialProfiles', 'MaterialConstituents',
  'Materials', 'Material'];

/** Toglie il rumore dei numeri in virgola mobile (12 cifre significative). */
const pulito = (n) => (Number.isFinite(n) ? Number(n.toPrecision(12)) : null);
const metri = (n) => Math.round(n * 1e5) / 1e5 || 0; // niente -0
const testo = (v) => (v === undefined || v === null || v === '' ? null : String(v));

/** Valore IFC → JSON. I booleani e i logici diventano true/false/null (sconosciuto). */
function valore(v, tipo) {
  if (v === undefined || v === null) return null;
  if (Array.isArray(v)) return v.map((x) => valore(x, tipo));
  if (tipo === 'IFCBOOLEAN' || tipo === 'IFCLOGICAL') {
    if (v === true || v === 'T' || v === '.T.' || v === 1) return true;
    if (v === false || v === 'F' || v === '.F.' || v === 0) return false;
    return null;
  }
  return typeof v === 'number' ? pulito(v) : v;
}

/** Unità del progetto per tipo; `$fattore(id)` dà il fattore SI di un'unità qualsiasi, null se non si riconosce. */
function leggiUnita(m) {
  const progetto = m.idDiCategoria('IFCPROJECT')[0];
  const insieme = m.collegati(progetto, 'UnitsInContext')[0];
  const ids = insieme === undefined ? [] : m.collegati(insieme, 'Units');
  const altri = m.idDiCategoria('IFCSIUNIT', 'IFCCONVERSIONBASEDUNIT', 'IFCCONVERSIONBASEDUNITWITHOFFSET', 'IFCMEASUREWITHUNIT');
  const dati = m.attributi([...new Set([...ids, ...altri])]);
  const fattore = (id, giri = 0) => {
    const d = dati.get(id);
    if (!d || giri > 4) return null;
    if (m.categoria(id) === 'IFCSIUNIT') {
      const base = d.Name === 'GRAM' ? 1e-3 : 1; // l'unità base della massa è il chilogrammo
      return base * (PREFISSI[d.Prefix] ?? 1) ** (POTENZE[d.Name] ?? 1);
    }
    const misura = m.collegati(id, 'ConversionFactor')[0];
    const componente = m.collegati(misura, 'UnitComponent')[0];
    const f = fattore(componente, giri + 1);
    const v = Number(dati.get(misura)?.ValueComponent);
    return f === null || !Number.isFinite(v) ? null : f * v;
  };
  const unita = {};
  for (const id of ids) {
    const d = dati.get(id);
    if (!d?.UnitType) continue;
    unita[d.UnitType] = {
      nome: [d.Prefix, d.Name].filter(Boolean).join('_') || null, fattore_si: pulito(fattore(id) ?? NaN),
    };
  }
  Object.defineProperty(unita, '$fattore', { value: (id) => fattore(id), enumerable: false });
  return unita;
}

/** Proprietà e quantità dei property set: Map id del set → {nome, valori:{…}} con i complessi appiattiti («A.B»). */
function leggiInsiemi(m, unita) {
  const proprieta = m.attributi(m.idDiCategoria(...PROPRIETA));
  const nomi = m.attributi(m.idDiCategoria('IFCPROPERTYSET', 'IFCELEMENTQUANTITY'));
  const quantita = m.attributi(m.idDiCategoria(...Object.keys(VALORI_QUANTITA), 'IFCPHYSICALCOMPLEXQUANTITY'));
  const enumerati = (d, k) => valore(d[k], d.$tipi[k]);
  const metti = (fuori, id, prefisso, giri) => {
    const d = proprieta.get(id);
    if (!d || giri > 5) return;
    const nome = prefisso + (d.Name ?? '');
    switch (m.categoria(id)) {
      case 'IFCPROPERTYSINGLEVALUE': fuori[nome] = enumerati(d, 'NominalValue'); break;
      case 'IFCPROPERTYLISTVALUE': fuori[nome] = enumerati(d, 'ListValues'); break;
      case 'IFCPROPERTYENUMERATEDVALUE': fuori[nome] = enumerati(d, 'EnumerationValues'); break;
      case 'IFCPROPERTYBOUNDEDVALUE':
        fuori[nome] = {
          min: enumerati(d, 'LowerBoundValue'), max: enumerati(d, 'UpperBoundValue'), valore: enumerati(d, 'SetPointValue'),
        };
        break;
      case 'IFCPROPERTYTABLEVALUE':
        fuori[nome] = { definiti: enumerati(d, 'DefiningValues'), valori: enumerati(d, 'DefinedValues') };
        break;
      case 'IFCCOMPLEXPROPERTY':
        for (const f of m.collegati(id, 'HasProperties')) metti(fuori, f, `${nome}.`, giri + 1);
        break;
      default: fuori[nome] = testo(d.UsageName);
    }
  };
  const insolite = []; // quantità tolte perché con un'unità propria che non si sa leggere
  const mettiQ = (fuori, id, prefisso, giri) => {
    const d = quantita.get(id);
    if (!d || giri > 5) return;
    const nome = prefisso + (d.Name ?? '');
    const categoria = m.categoria(id);
    if (categoria === 'IFCPHYSICALCOMPLEXQUANTITY') {
      for (const f of m.collegati(id, 'HasQuantities')) mettiQ(fuori, f, `${nome}.`, giri + 1);
      return;
    }
    const [campo, unitaDi] = VALORI_QUANTITA[categoria];
    const v = Number(d[campo]);
    if (d[campo] === undefined || d[campo] === null || !Number.isFinite(v)) return;
    // la quantità può avere un'unità propria: vale quella e non quella del progetto
    const [propria] = m.collegati(id, 'Unit');
    const f = propria === undefined ? (unitaDi && unita[unitaDi]?.fattore_si) || 1 : unita.$fattore(propria);
    if (f === null) { // unità non riconosciuta (derivata, monetaria): meglio nessuna quantità che una sbagliata
      insolite.push(nome);
      return;
    }
    fuori[nome] = pulito(v * f);
  };
  const pset = new Map();
  for (const id of m.idDiCategoria('IFCPROPERTYSET')) {
    const valori = {};
    for (const p of m.collegati(id, 'HasProperties')) metti(valori, p, '', 0);
    pset.set(id, { nome: nomi.get(id)?.Name ?? 'Senza nome', valori });
  }
  const qto = new Map();
  for (const id of m.idDiCategoria('IFCELEMENTQUANTITY')) {
    const valori = {};
    for (const q of m.collegati(id, 'Quantities')) mettiQ(valori, q, '', 0);
    qto.set(id, { nome: nomi.get(id)?.Name ?? 'Senza nome', valori });
  }
  return { pset, qto, insolite: [...new Set(insolite)].sort() };
}

/**
 * Area, volume, triangoli e box di un elemento. Il volume somma i solidi come sono (niente unioni). Con `forma` anche il
 * baricentro della superficie e i suoi momenti [xx, yy, zz, xy, xz, yz] (m²): non dipendono da come è divisa in triangoli e
 * cambiano se l'elemento si gira o si specchia dentro lo stesso box.
 */
export function misuraGeometria(parti, { forma = false } = {}) {
  const box = [Infinity, Infinity, Infinity, -Infinity, -Infinity, -Infinity];
  let area = 0; let volume = 0; let triangoli = 0;
  const [rx, ry, rz] = parti[0]?.posizioni ?? [0, 0, 0];
  const primi = [0, 0, 0]; const secondi = [0, 0, 0, 0, 0, 0];
  for (const { posizioni: p, indici } of parti) {
    const [ox, oy, oz] = p; // vicino al solido: niente cancellazioni con coordinate grandi
    let v6 = 0;
    for (let i = 0; i + 2 < indici.length; i += 3) {
      const a = indici[i] * 3; const b = indici[i + 1] * 3; const c = indici[i + 2] * 3;
      for (const j of [a, b, c]) {
        for (let k = 0; k < 3; k++) {
          const x = p[j + k];
          if (x < box[k]) box[k] = x;
          if (x > box[k + 3]) box[k + 3] = x;
        }
      }
      const ax = p[a] - ox; const ay = p[a + 1] - oy; const az = p[a + 2] - oz;
      const bx = p[b] - ox; const by = p[b + 1] - oy; const bz = p[b + 2] - oz;
      const cx = p[c] - ox; const cy = p[c + 1] - oy; const cz = p[c + 2] - oz;
      const ux = bx - ax; const uy = by - ay; const uz = bz - az;
      const wx = cx - ax; const wy = cy - ay; const wz = cz - az;
      const lato = Math.hypot(uy * wz - uz * wy, uz * wx - ux * wz, ux * wy - uy * wx) / 2;
      area += lato;
      if (forma) {
        const [dx, dy, dz] = [ox - rx, oy - ry, oz - rz];
        const x = [ax + dx, bx + dx, cx + dx]; const y = [ay + dy, by + dy, cy + dy]; const z = [az + dz, bz + dz, cz + dz];
        const somme = [x, y, z].map((v) => v[0] + v[1] + v[2]);
        for (let k = 0; k < 3; k++) primi[k] += lato * somme[k] / 3;
        [[x, x, 0, 0], [y, y, 1, 1], [z, z, 2, 2], [x, y, 0, 1], [x, z, 0, 2], [y, z, 1, 2]].forEach(([p1, p2, k1, k2], k) => {
          secondi[k] += lato / 12 * (p1[0] * p2[0] + p1[1] * p2[1] + p1[2] * p2[2] + somme[k1] * somme[k2]);
        });
      }
      v6 += ax * (by * cz - bz * cy) + ay * (bz * cx - bx * cz) + az * (bx * cy - by * cx);
      triangoli++;
    }
    volume += Math.abs(v6) / 6;
  }
  if (!triangoli) return null;
  if (!forma || !area) return { box, area, volume, triangoli };
  const c = primi.map((v) => v / area);
  const momenti = [[0, 0], [1, 1], [2, 2], [0, 1], [0, 2], [1, 2]].map(([i, j], k) => secondi[k] / area - c[i] * c[j]);
  return { box, area, volume, triangoli, centro: [c[0] + rx, c[1] + ry, c[2] + rz], momenti };
}

/** Funzione id elemento → id del piano che lo contiene, risalendo assiemi, aperture e strutture spaziali (null se non c'è). */
export function cercaPiano(m) {
  const idPiani = new Set(m.idDiCategoria('IFCBUILDINGSTOREY'));
  return (id) => {
    let livello = [id];
    const visti = new Set(livello);
    for (let giro = 0; giro < 20 && livello.length; giro++) {
      const sopra = [];
      for (const x of livello) {
        if (idPiani.has(x)) return x;
        for (const r of ['ContainedInStructure', 'Decomposes', 'Nests', 'FillsVoids', 'VoidsElements', 'ReferencedInStructures']) {
          for (const y of m.collegati(x, r)) if (!visti.has(y)) { visti.add(y); sopra.push(y); }
        }
      }
      livello = sopra;
    }
    return null;
  };
}

/** Scrive indice.json un elemento alla volta (i modelli grandi non stanno in una sola stringa). Restituisce le statistiche. */
export function scriviIndice(m, percorso) {
  const unita = leggiUnita(m);
  const { pset, qto, insolite } = leggiInsiemi(m, unita);
  const materiali = m.attributi(m.idDiCategoria(...MATERIALI));
  const classificazioni = m.attributi(m.idDiCategoria('IFCCLASSIFICATIONREFERENCE', 'IFCCLASSIFICATION'));

  const idSpaziali = m.idDiCategoria('IFCPROJECT', 'IFCSITE', 'IFCBUILDING', 'IFCBUILDINGSTOREY');
  const datiSpaziali = m.attributi(idSpaziali);
  const idPiani = new Set(m.idDiCategoria('IFCBUILDINGSTOREY'));
  const piani = [...idPiani].map((id) => {
    const d = datiSpaziali.get(id) ?? {};
    // l'importatore ha già sostituito Elevation con la quota assoluta del posizionamento del piano, in metri
    const quota = Number(d.Elevation);
    return {
      id, guid: m.guid(id), nome: testo(d.Name) ?? testo(d.LongName) ?? `Piano ${id}`,
      quota: d.Elevation === undefined || d.Elevation === null || !Number.isFinite(quota) ? null : metri(quota),
    };
  }).sort((a, b) => (a.quota ?? Infinity) - (b.quota ?? Infinity) || a.id - b.id);

  const tipi = new Set();
  for (const id of m.elementi) {
    for (const t of m.collegati(id, 'IsDefinedBy')) if (/(TYPE|STYLE)$/.test(m.categoria(t) ?? '')) tipi.add(t);
  }
  const datiTipi = m.attributi([...tipi]);

  const pianoDi = cercaPiano(m);
  const nomiMateriali = (ids, fuori = new Set(), giri = 0) => {
    for (const id of ids) {
      if (!materiali.has(id) || giri > 6) continue;
      if (m.categoria(id) === 'IFCMATERIAL') { const n = testo(materiali.get(id).Name); if (n) fuori.add(n); continue; }
      for (const r of FIGLI_MATERIALE) nomiMateriali(m.collegati(id, r), fuori, giri + 1);
    }
    return fuori;
  };
  const classificazioniDi = (id) => {
    const fuori = [];
    for (const r of m.collegati(id, 'ClassificationRefForObjects')) {
      const d = classificazioni.get(r);
      if (!d) continue;
      let su = r;
      for (let i = 0; i < 10 && m.categoria(su) === 'IFCCLASSIFICATIONREFERENCE'; i++) su = m.collegati(su, 'ReferencedSource')[0];
      const eSistema = m.categoria(r) === 'IFCCLASSIFICATION';
      fuori.push({
        sistema: testo(classificazioni.get(su)?.Name),
        codice: eSistema ? null : testo(d.Identification ?? d.ItemReference), nome: eSistema ? null : testo(d.Name),
      });
    }
    return fuori;
  };
  const raccogli = (sorgenti) => {
    const perSet = {}; const quantita = {}; const daSet = {};
    // l'elemento viene per ultimo e prevale sul tipo, come vuole l'IFC
    for (const id of sorgenti) {
      if (pset.has(id)) {
        const { nome, valori } = pset.get(id);
        perSet[nome] = { ...perSet[nome], ...valori };
      } else if (qto.has(id)) {
        const { nome, valori } = qto.get(id);
        for (const [k, v] of Object.entries(valori)) {
          // stesso nome in due insiemi diversi: il secondo si tiene come «Insieme.nome»
          if (k in quantita && daSet[k] !== nome) quantita[`${nome}.${k}`] = v;
          else { quantita[k] = v; daSet[k] = nome; }
        }
      }
    }
    return { perSet, quantita };
  };

  const fd = fs.openSync(percorso, 'w');
  let coda = [];
  let lunghezza = 0;
  const scrivi = (s, subito = false) => {
    coda.push(s); lunghezza += s.length;
    if (subito || lunghezza > 1 << 20) { fs.writeSync(fd, coda.join('')); coda = []; lunghezza = 0; }
  };
  const statistiche = { elementi: 0, con_geometria: 0, triangoli: 0, classi: {}, box: null, senza_guid: 0 };
  const righeAlbero = new Map();
  try {
    const progetto = idSpaziali.find((id) => m.categoria(id) === 'IFCPROJECT');
    const dp = datiSpaziali.get(progetto) ?? {};
    const crs = m.metadati.crs ?? null;
    scrivi(`{"schema":${JSON.stringify(m.schema)},"progetto":${JSON.stringify({
      id: progetto ?? null, guid: progetto === undefined ? null : m.guid(progetto), nome: testo(dp.Name),
      nome_lungo: testo(dp.LongName), descrizione: testo(dp.Description), fase: testo(dp.Phase), crs,
    })},"unita":${JSON.stringify(unita)},"quantita_unita_ignota":${JSON.stringify(insolite)},"piani":${JSON.stringify(piani)},"elementi":[`);

    for (let i = 0; i < m.elementi.length; i += 1000) {
      const ids = m.elementi.slice(i, i + 1000);
      const dati = m.attributi(ids);
      const geometrie = m.geometrie(ids);
      for (const id of ids) {
        const d = dati.get(id) ?? {};
        const definito = m.collegati(id, 'IsDefinedBy');
        const tipoId = definito.find((t) => datiTipi.has(t));
        const dt = datiTipi.get(tipoId);
        const { perSet, quantita } = raccogli([
          ...(tipoId === undefined ? [] : m.collegati(tipoId, 'HasPropertySets')), ...definito]);
        let mat = nomiMateriali(m.collegati(id, 'HasAssociations'));
        if (!mat.size && tipoId !== undefined) mat = nomiMateriali(m.collegati(tipoId, 'HasAssociations'));
        let cls = classificazioniDi(id);
        if (!cls.length && tipoId !== undefined) cls = classificazioniDi(tipoId);
        const g = geometrie.has(id) ? misuraGeometria(geometrie.get(id), { forma: true }) : null;
        const predefinito = [d.PredefinedType, dt?.PredefinedType].find((x) => x && x !== 'NOTDEFINED');
        const classe = m.classe(id);
        const riga = {
          id, guid: m.guid(id), classe, tipo: testo(dt?.Name) ?? testo(d.ObjectType),
          tipo_predefinito: predefinito === 'USERDEFINED' ? testo(d.ObjectType ?? dt?.ElementType) ?? predefinito : predefinito ?? null,
          nome: testo(d.Name) ?? testo(d.LongName), codice: testo(d.Tag), piano: pianoDi(id), materiali: [...mat],
          classificazioni: cls, pset: perSet, quantita, box: g ? g.box.map(metri) : null,
          geometria: g ? {
            area: pulito(Number(g.area.toPrecision(7))), volume: pulito(Number(g.volume.toPrecision(7))), triangoli: g.triangoli,
            ...(g.centro ? { centro: g.centro.map(metri), momenti: g.momenti.map((x) => Number(x.toPrecision(6)) || 0) } : {}),
          } : null,
        };
        if (d.LongName && d.Name) riga.nome_lungo = testo(d.LongName);
        if (d.Description) riga.descrizione = testo(d.Description);
        scrivi((statistiche.elementi ? ',\n' : '\n') + JSON.stringify(riga));
        righeAlbero.set(id, { classe, nome: riga.nome });
        statistiche.elementi++;
        statistiche.classi[classe] = (statistiche.classi[classe] ?? 0) + 1;
        if (!riga.guid) statistiche.senza_guid++;
        if (g) {
          statistiche.con_geometria++;
          statistiche.triangoli += g.triangoli;
          statistiche.box ??= [Infinity, Infinity, Infinity, -Infinity, -Infinity, -Infinity];
          for (let k = 0; k < 3; k++) {
            statistiche.box[k] = Math.min(statistiche.box[k], riga.box[k]);
            statistiche.box[k + 3] = Math.max(statistiche.box[k + 3], riga.box[k + 3]);
          }
        }
      }
    }
    // albero: nodi con figli per intero, elementi senza figli come soli id (il resto è in «elementi»)
    const ramo = ({ id, figli }) => {
      const nodi = figli.filter((f) => f.figli.length || !righeAlbero.has(f.id));
      const foglie = figli.filter((f) => !f.figli.length && righeAlbero.has(f.id)).map((f) => f.id);
      const d = datiSpaziali.get(id);
      return {
        id, guid: m.guid(id), classe: m.classe(id), nome: righeAlbero.get(id)?.nome ?? testo(d?.Name) ?? testo(d?.LongName),
        figli: nodi.map(ramo), elementi: foglie,
      };
    };
    const albero = m.albero().map(ramo);
    scrivi(`\n],"spaziale":${JSON.stringify(albero.length === 1 ? albero[0] : albero)}}\n`, true);
    statistiche.piani = piani.length;
    return statistiche;
  } finally {
    fs.closeSync(fd);
  }
}
