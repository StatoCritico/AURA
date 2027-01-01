// Unico punto del servizio che parla con la libreria di That Open (@thatopen/fragments) e con web-ifc.
// Se una versione nuova cambia le API si corregge qui: il resto del servizio usa solo ciò che esporta questo file.
//
// COORDINATE. L'IFC è in metri (o altra unità) con Z in alto. web-ifc porta tutto in metri, ruota in Y in alto
// (x, y, z)ifc → (x, z, -y) e sposta il modello vicino all'origine (COORDINATE_TO_ORIGIN) di una quantità t che i
// Fragments conservano in getCoordinates(): p_frag = R·(x, z, -y)ifc + t. Qui si fa il cammino inverso:
//   q = Rᵀ·(p_frag − t)      →      (x, y, z)ifc = (q.x, −q.z, q.y)
// Così indice e clash sono in metri, Z in alto, nelle coordinate dell'IFC, e modelli diversi con lo stesso punto
// base si sovrappongono anche se ognuno è stato spostato di una quantità diversa.
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';
import * as FRAG from '@thatopen/fragments';
import * as WEBIFC from 'web-ifc';

const CARTELLA_WASM = path.dirname(createRequire(import.meta.url).resolve('web-ifc')) + path.sep;

const SPAZIALI = new Set(['IFCPROJECT', 'IFCSITE', 'IFCBUILDING', 'IFCBUILDINGSTOREY']);
const NON_ELEMENTI = new Set([...SPAZIALI, 'IFCANNOTATION', 'IFCGRID']);

/** Classi che l'importatore di serie salta e che servono a unità, quantità, classificazioni, gruppi e IDS. */
const CLASSI_IN_PIU = [
  'IFCCONVERSIONBASEDUNIT', 'IFCCONVERSIONBASEDUNITWITHOFFSET', 'IFCMEASUREWITHUNIT', 'IFCDERIVEDUNITELEMENT',
  'IFCCOMPLEXPROPERTY', 'IFCPHYSICALCOMPLEXQUANTITY', 'IFCPROPERTYREFERENCEVALUE',
  'IFCCLASSIFICATION', 'IFCCLASSIFICATIONREFERENCE',
  'IFCDOORSTYLE', 'IFCWINDOWSTYLE',
  'IFCGROUP', 'IFCSYSTEM', 'IFCDISTRIBUTIONSYSTEM', 'IFCBUILDINGSYSTEM', 'IFCBUILTSYSTEM', 'IFCZONE',
];
const RELAZIONI_IN_PIU = [
  'IFCRELASSOCIATESCLASSIFICATION', 'IFCRELASSIGNSTOGROUP', 'IFCRELVOIDSELEMENT', 'IFCRELFILLSELEMENT',
];

/** Converte un IFC su disco in Fragments. Il file si legge a blocchi, senza tenerlo intero nella memoria di Node. */
export async function convertiIfc(percorsoIfc) {
  const importatore = new FRAG.IfcImporter();
  importatore.wasm = { path: CARTELLA_WASM, absolute: true };
  importatore.parseOnce = true;
  importatore.includeMaterialProperties = true;
  for (const nome of CLASSI_IN_PIU) if (WEBIFC[nome]) importatore.classes.abstract.add(WEBIFC[nome]);
  for (const nome of RELAZIONI_IN_PIU) {
    const definizione = FRAG.ifcRelationsMap.get(WEBIFC[nome]);
    if (definizione) importatore.relations.set(WEBIFC[nome], definizione);
  }
  const fd = fs.openSync(percorsoIfc, 'r');
  try {
    return await importatore.process({
      readFromCallback: true,
      readCallback: (posizione, dimensione) => {
        const blocco = new Uint8Array(dimensione);
        const letti = fs.readSync(fd, blocco, 0, dimensione, posizione);
        return letti === dimensione ? blocco : blocco.subarray(0, letti);
      },
    });
  } finally {
    fs.closeSync(fd);
  }
}

let modelliAperti = 0;
let nomiClassi = null;
async function preparaNomi() {
  if (nomiClassi) return;
  const api = new WEBIFC.IfcAPI();
  api.SetWasmPath(CARTELLA_WASM, true);
  await api.Init();
  nomiClassi = new Map();
  nomiClassi.api = api;
}

/** «IFCBEAM» → «IfcBeam» (la grafia dello schema IFC, uguale a quella dell'ontologia). */
function nomeClasse(maiuscolo) {
  if (!maiuscolo) return null;
  let nome = nomiClassi.get(maiuscolo);
  if (!nome) {
    const codice = WEBIFC[maiuscolo];
    nome = (typeof codice === 'number' && nomiClassi.api.GetNameFromTypeCode(codice)) || maiuscolo;
    nomiClassi.set(maiuscolo, nome);
  }
  return nome;
}

/** Classi (maiuscole) che la conversione conserva e classi e tipi che esistono nell'IFC: servono a dire quando un IDS non si può controllare. */
export function classiConvertite() {
  const { elements, abstract } = new FRAG.IfcImporter().classes;
  return {
    conservate: new Set([...[...elements, ...abstract].map((c) => FRAG.ifcCategoryMap[c]), ...CLASSI_IN_PIU]),
    esistenti: new Set(Object.keys(WEBIFC).filter((k) => /^IFC[A-Z0-9]+$/.test(k) && typeof WEBIFC[k] === 'number')),
  };
}

/** Un modello Fragments aperto in sola lettura. */
export class ModelloFrammenti {
  static async apri(dati) {
    await preparaNomi();
    const m = new ModelloFrammenti();
    // l'identificativo deve essere diverso per ogni modello: la libreria tiene le geometrie in una cache comune per nome
    m._m = new FRAG.SingleThreadedFragmentsModel(`modello-${++modelliAperti}`, dati);
    await m._m.ready;
    m._categorie = new Map();
    const elementari = new Set([...new FRAG.IfcImporter().classes.elements].map((c) => FRAG.ifcCategoryMap[c]));
    m._elementi = [];
    const conGeometria = new Set(m._m.getItemsIdsWithGeometry());
    m._conGeometria = conGeometria;
    for (const [categoria, ids] of Object.entries(m._m.getItemsOfCategories([/./]))) {
      for (const id of ids) {
        m._categorie.set(id, categoria);
        if (!NON_ELEMENTI.has(categoria) && (conGeometria.has(id) || elementari.has(categoria))) m._elementi.push(id);
      }
    }
    m._elementi.sort((a, b) => a - b);
    m._relazioni = m._m.getRelations();
    m._guid = new Map();
    const conGuid = [...m._categorie.keys()];
    m._m.getGuidsByLocalIds(conGuid).forEach((g, i) => { if (g) m._guid.set(conGuid[i], g); });
    const [x, y, z, xx, xy, xz, yx, yy, yz] = m._m.getCoordinates();
    m._t = [x, y, z];
    m._r = [[xx, xy, xz], [yx, yy, yz],
      [xy * yz - xz * yy, xz * yx - xx * yz, xx * yy - xy * yx]]; // colonne X, Y, Z di R
    return m;
  }

  get schema() { return this._m.getMetadata()?.schema ?? null; }

  /** Map id → categoria (maiuscola) di tutto ciò che il modello contiene, anche proprietà e materiali. */
  get categorie() { return this._categorie; }

  get metadati() { return this._m.getMetadata() ?? {}; }

  /** Id (localId) degli elementi: prodotti, spazi e assiemi, anche senza geometria; mai progetto, sito, edificio, piano. */
  get elementi() { return this._elementi; }

  haGeometria(id) { return this._conGeometria.has(id); }

  guid(id) { return this._guid.get(id) ?? null; }

  /** Categoria come nei Fragments (maiuscola). */
  categoria(id) { return this._categorie.get(id) ?? null; }

  classe(id) { return nomeClasse(this.categoria(id)); }

  idDiCategoria(...categorie) {
    const cercate = new Set(categorie);
    return [...this._categorie].filter(([, c]) => cercate.has(c)).map(([id]) => id).sort((a, b) => a - b);
  }

  /** Id collegati dalla relazione (o attributo con riferimenti) `nome`. */
  collegati(id, nome) { return this._relazioni.get(id)?.data?.[nome] ?? []; }

  /** Map id → {attributo: valore}; `$tipi` ha il tipo IFC di ogni valore. Le relazioni si leggono con collegati(). */
  attributi(ids) {
    const esito = new Map();
    for (let i = 0; i < ids.length; i += 5000) {
      const blocco = this._m.getItemsData(ids.slice(i, i + 5000), {
        attributesDefault: true, relationsDefault: { attributes: false, relations: false },
      });
      for (const dati of blocco) {
        const id = dati._localId?.value;
        if (id === undefined || id === null) continue;
        const riga = {};
        const tipi = {};
        for (const [k, v] of Object.entries(dati)) {
          if (k.startsWith('_') || Array.isArray(v) || !v || typeof v !== 'object') continue;
          riga[k] = v.value;
          tipi[k] = v.type ?? null;
        }
        Object.defineProperty(riga, '$tipi', { value: tipi, enumerable: false });
        esito.set(id, riga);
      }
    }
    return esito;
  }

  /** Albero spaziale semplificato: {id, figli:[…]} (i nodi di sola categoria dei Fragments si tolgono). */
  albero() {
    const visita = (nodo) => {
      const figli = [];
      for (const f of nodo.children ?? []) {
        const v = visita(f);
        if (v.id === null) figli.push(...v.figli); else figli.push(v);
      }
      return { id: nodo.localId ?? null, figli };
    };
    const radice = this._m.getSpatialStructure();
    return radice ? visita(radice).figli : [];
  }

  /**
   * Geometrie in metri, Z in alto, coordinate dell'IFC: Map id → [{posizioni: Float64Array, indici}].
   * Una voce per ogni solido dell'elemento.
   */
  geometrie(ids) {
    const esito = new Map();
    const richiesti = ids.filter((id) => this._conGeometria.has(id));
    if (!richiesti.length) return esito;
    const [X, Y, Z] = this._r;
    for (const parti of this._m.getItemsGeometry(richiesti)) {
      for (const parte of parti) {
        const { positions: p, indices, transform, localId } = parte;
        if (!p?.length || !indices?.length) continue;
        const e = transform.elements;
        const q = new Float64Array(p.length);
        for (let i = 0; i < p.length; i += 3) {
          const dx = e[0] * p[i] + e[4] * p[i + 1] + e[8] * p[i + 2] + e[12] - this._t[0];
          const dy = e[1] * p[i] + e[5] * p[i + 1] + e[9] * p[i + 2] + e[13] - this._t[1];
          const dz = e[2] * p[i] + e[6] * p[i + 1] + e[10] * p[i + 2] + e[14] - this._t[2];
          q[i] = X[0] * dx + X[1] * dy + X[2] * dz;
          q[i + 1] = -(Z[0] * dx + Z[1] * dy + Z[2] * dz);
          q[i + 2] = Y[0] * dx + Y[1] * dy + Y[2] * dz;
        }
        if (!esito.has(localId)) esito.set(localId, []);
        esito.get(localId).push({ posizioni: q, indici: indices });
      }
    }
    return esito;
  }

  /** Volume dichiarato dalla libreria (usato nelle prove). */
  volume(id) { return this._m.getItemsVolume([id]); }

  chiudi() { this._m.dispose(); }
}

const costruttori = new Map();
const posti = new Map();
/** Nome dello schema di web-ifc («IFC2X3», «IFC4», «IFC4X3») per quello scritto nel file; null se non è gestito. */
export function schemaNoto(nome) {
  const cercato = String(nome ?? '').toUpperCase();
  return (WEBIFC.SchemaNames ?? []).find((nomi) => nomi?.includes(cercato))?.[0] ?? null;
}
/** Posto degli attributi di una classe (maiuscola) nell'istruzione STEP: {GlobalId: 0, OwnerHistory: 1, Name: 2, …}; null se la classe non c'è. */
export function attributiDi(schema, classe) {
  const chiave = `${schema}/${classe}`;
  if (posti.has(chiave)) return posti.get(chiave);
  if (!costruttori.has(schema)) {
    costruttori.set(schema, new Map(Object.entries(WEBIFC[schema] ?? {}).filter(([, v]) => typeof v === 'function').map(([k, v]) => [k.toUpperCase(), v])));
  }
  const C = costruttori.get(schema).get(classe);
  let trovati = null;
  if (C) {
    // il costruttore riceve gli attributi nell'ordine dello schema: con dei segnaposto si legge dove va ognuno
    const segni = Array.from({ length: 60 }, (_, i) => `§${i}`);
    trovati = Object.fromEntries(Object.entries(new C(...segni)).filter(([, v]) => typeof v === 'string' && v.startsWith('§')).map(([k, v]) => [k, Number(v.slice(1))]));
  }
  posti.set(chiave, trovati);
  return trovati;
}
