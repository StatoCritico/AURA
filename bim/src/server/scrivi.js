// Lettura e correzione dei dati di un IFC senza riscriverlo: il testo STEP si copia com'è e si cambiano solo gli attributi e le proprietà
// chiesti (progettazione/aura_bim_correzioni_piante.md). Geometria, GUID, relazioni, unità e intestazione restano gli stessi byte.
//
// Regole: mai toccare un elemento non chiesto. Un Pset condiviso con altri elementi, o che è del tipo, si separa: gli elementi chiesti ne
// ricevono una copia propria. Una proprietà che viene dal tipo diventa una proprietà dell'elemento con lo stesso Pset, che prevale sul tipo.
import { createHash, randomBytes } from 'node:crypto';
import fs from 'node:fs';
import { attributiDi, schemaNoto } from './adattatore.js';
import { ErroreServizio } from './errori.js';
import { Lettore, Posizioni, argomenti, leggiTesto, riferimenti, scorri, scriviReale, scriviTesto, testata } from './step.js';

export const ATTRIBUTI = ['Name', 'Description', 'ObjectType', 'Tag', 'LongName'];
const LUNGHEZZA = { IFCLABEL: 255, IFCIDENTIFIER: 255 };
const PROPRIETA = 'IFCPROPERTYSINGLEVALUE'; const INSIEME = 'IFCPROPERTYSET';
const DEFINISCE = 'IFCRELDEFINESBYPROPERTIES'; const TIPO = 'IFCRELDEFINESBYTYPE';
const MASSIMO_ELEMENTI = 200_000; const MASSIMO_PROPRIETA = 200;
const CLASSE_VALIDA = /^IFC[A-Z0-9]{2,60}$/;

const no = (messaggio, dettagli = null) => new ErroreServizio(422, messaggio, dettagli);
const riferimento = (t) => (/^#\d+$/.test(t) ? Number(t.slice(1)) : null);

/** Scorre il file una volta: dove sta ogni entità, gli elementi cercati per GUID, le relazioni che portano proprietà e tipi. */
function esplora(percorso, cercati) {
  const x = { posizioni: new Posizioni(), elementi: new Map(), ripetuti: new Set(), relazioni: [], schema: null, sezioniDati: 0, fineDati: -1, senzaTesta: true };
  let inDati = false;
  scorri(percorso, (b, da, a, dove) => {
    const e = testata(b, da, a);
    if (!e) {
      const t = b.latin1Slice(da, Math.min(a, da + 300)).toUpperCase();
      if (x.senzaTesta) { if (!t.startsWith('ISO-10303-21')) throw no('Il file non è un IFC in formato STEP', 'manca l’intestazione ISO-10303-21'); x.senzaTesta = false; }
      if (/^DATA\s*[;(]/.test(t)) { x.sezioniDati++; inDati = true; }
      else if (/^ENDSEC\s*;/.test(t)) { if (inDati) x.fineDati = dove; inDati = false; }
      else if (t.startsWith('FILE_SCHEMA')) x.schema = /'([^']*)'/.exec(t)?.[1] ?? null;
      return;
    }
    if (!inDati) throw no('Il file IFC ha entità fuori dalla sezione dei dati');
    x.posizioni.aggiungi(e.id, dove);
    if (e.classe === DEFINISCE || e.classe === TIPO) { x.relazioni.push({ id: e.id, classe: e.classe }); return; }
    // GUID: 22 caratteri fra apici, subito dopo la parentesi
    let g = e.apre + 1;
    while (b[g] === 32 || b[g] === 10 || b[g] === 13 || b[g] === 9) g++;
    if (b[g] !== 39 || b[g + 23] !== 39) return;
    const guid = b.latin1Slice(g + 1, g + 23);
    if (!cercati.has(guid)) return;
    const posti = attributiDi(x.schemaNoto ??= schemaNoto(x.schema), e.classe);
    if (!posti || !('ObjectType' in posti)) return; // un Pset, una relazione o un tipo con lo stesso GUID di un elemento
    if (x.elementi.has(guid)) x.ripetuti.add(guid);
    else x.elementi.set(guid, { id: e.id, classe: e.classe, posti });
  });
  x.schemaNoto ??= schemaNoto(x.schema);
  if (!x.schemaNoto) throw no('Schema IFC non gestito', x.schema ? `«${x.schema}»: servono IFC2X3, IFC4 o IFC4X3` : 'manca FILE_SCHEMA');
  if (x.sezioniDati !== 1 || x.fineDati < 0) throw no('Il file IFC non ha una sola sezione dei dati, chiusa');
  const doppio = x.posizioni.chiudi();
  if (doppio !== null) throw no('Il file IFC è rovinato: due entità hanno lo stesso numero', `#${doppio}`);
  return x;
}

/** Il file aperto, con le entità lette quando servono e tenute in memoria. */
class Documento {
  #memoria = new Map();
  constructor(percorso, cercati) {
    this.percorso = percorso;
    Object.assign(this, esplora(percorso, cercati));
    this.lettore = new Lettore(percorso);
    this.#collega();
  }

  /** {id, dove, testo, classe, valori: [testo…], posti: [[da, a]…], chiude} di un'entità; null se non c'è. */
  entita(id, tieni = true) {
    if (this.#memoria.has(id)) return this.#memoria.get(id);
    const dove = this.posizioni.di(id);
    if (dove < 0) return null;
    const testo = this.lettore.istruzione(dove);
    const b = Buffer.from(testo, 'latin1');
    const t = testata(b, 0, b.length);
    const { valori: posti, chiude } = t.classe ? argomenti(testo, t.apre) : { valori: [], chiude: -1 };
    const e = { id, dove, testo, classe: t.classe, posti, chiude, valori: posti.map(([da, a]) => testo.slice(da, a)) };
    if (tieni) this.#memoria.set(id, e);
    return e;
  }

  #collega() {
    /** pset → [relazione], elemento → [pset], elemento → tipo; una relazione è {id, oggetti: Set, insiemi: [id]} */
    this.relazioniDi = new Map(); this.insiemiDi = new Map(); this.tipoDi = new Map();
    const nostri = new Set([...this.elementi.values()].map((e) => e.id));
    for (const e of nostri) this.insiemiDi.set(e, []);
    const tutte = [];
    for (const r of this.relazioni) {
      const e = this.entita(r.id, false);
      const oggetti = riferimenti(e.valori[4] ?? '');
      if (r.classe === TIPO) {
        const tipo = riferimento(e.valori[5] ?? '');
        for (const o of oggetti) if (nostri.has(o)) this.tipoDi.set(o, tipo);
        continue;
      }
      tutte.push({ id: r.id, oggetti, insiemi: riferimenti(e.valori[5] ?? '') });
    }
    this.relazioni = null;
    // servono solo le relazioni dei Pset che riguardano gli elementi cercati, ma di quelli tutte
    const toccati = new Set();
    for (const r of tutte) if (r.oggetti.some((o) => nostri.has(o))) for (const p of r.insiemi) toccati.add(p);
    for (const r of tutte) {
      if (!r.insiemi.some((p) => toccati.has(p))) continue;
      const rel = { id: r.id, oggetti: new Set(r.oggetti), insiemi: r.insiemi };
      for (const p of r.insiemi) {
        if (!this.relazioniDi.has(p)) this.relazioniDi.set(p, []);
        this.relazioniDi.get(p).push(rel);
        for (const o of rel.oggetti) if (nostri.has(o)) this.insiemiDi.get(o).push(p);
      }
    }
  }

  /** {id, nome, proprieta: Map nome → [entità], composte: Set di nomi} di un Pset; null per quantità e insiemi predefiniti. */
  insieme(id) {
    const e = this.entita(id);
    if (!e || e.classe !== INSIEME) return null;
    if (!e.insieme) {
      const proprieta = new Map(); const composte = new Set();
      for (const p of riferimenti(e.valori[4] ?? '')) {
        const x = this.entita(p);
        if (!x) continue;
        const nome = /^'/.test(x.valori[0] ?? '') ? leggiTesto(x.valori[0]) : '';
        if (!proprieta.has(nome)) proprieta.set(nome, []);
        proprieta.get(nome).push(x);
        if (x.classe === 'IFCCOMPLEXPROPERTY') composte.add(nome);
      }
      e.insieme = { id, nome: /^'/.test(e.valori[2] ?? '') ? leggiTesto(e.valori[2]) : '', proprieta, composte };
    }
    return e.insieme;
  }

  insiemi(elemento) { return [...new Set(this.insiemiDi.get(elemento) ?? [])].map((p) => this.insieme(p)).filter(Boolean); }

  insiemiDelTipo(elemento) {
    const t = this.tipoDi.has(elemento) ? this.entita(this.tipoDi.get(elemento)) : null;
    if (!t) return [];
    const posto = attributiDi(this.schemaNoto, t.classe)?.HasPropertySets;
    return posto === undefined ? [] : riferimenti(t.valori[posto] ?? '').map((p) => this.insieme(p)).filter(Boolean);
  }

  chiudi() { this.lettore.chiudi(); }
}

/** {v, t} di un valore «IFCLABEL('x')»; t null se vuoto. */
function valore(grezzo) {
  if (!grezzo || grezzo === '$' || grezzo === '*') return { v: null, t: null };
  const m = /^([A-Za-z0-9_]+)\s*\(([\s\S]*)\)$/.exec(grezzo);
  if (!m) return { v: null, t: null, x: 'il valore non è scritto con il suo tipo' };
  const t = m[1].toUpperCase(); const d = m[2].trim();
  if (d === '$') return { v: null, t };
  if (d.startsWith("'")) return { v: leggiTesto(d), t };
  if (d.startsWith('.')) return { v: d === '.T.' ? true : d === '.F.' ? false : 'sconosciuto', t };
  const n = Number(d);
  return Number.isFinite(n) ? { v: n, t } : { v: null, t, x: 'il tipo del valore non si modifica da qui' };
}

/** Com'è adesso una proprietà di un elemento: {v, t, o: 'elemento'|'tipo'|null, c: condivisa con altri, x: perché non si può cambiare}. */
function stato(doc, elemento, pset, nome) {
  const leggi = (insiemi) => {
    const pieni = insiemi.filter((s) => s.nome === pset);
    const trovate = pieni.flatMap((s) => (s.proprieta.get(nome) ?? []).map((p) => ({ s, p })));
    const composta = [...pieni].some((s) => [...s.composte].some((c) => nome.startsWith(`${c}.`)));
    return { pieni, trovate, composta };
  };
  const mio = leggi(doc.insiemi(elemento)); const suo = leggi(doc.insiemiDelTipo(elemento));
  for (const [dove, da] of [['elemento', mio], ['tipo', suo]]) {
    if (da.trovate.length) {
      const { p } = da.trovate.at(-1);
      if (p.classe !== PROPRIETA) return { v: null, t: null, o: dove, x: 'non è una proprietà con un valore solo' };
      const r = { ...valore(p.valori[2]), o: dove };
      if (dove === 'elemento') {
        if (da.trovate.length > 1) r.x = 'è scritta due volte nell’elemento';
        const s = da.trovate.at(-1).s.id;
        if (doc.relazioniDi.get(s)?.some((y) => y.insiemi.length > 1 && y.oggetti.has(elemento))) r.x = 'il suo Pset è in un gruppo di Pset, che non si separa';
        else if (condiviso(doc, s, elemento)) r.c = true;
      } else if (inGruppo(doc, mio.pieni[0])) r.x = 'il suo Pset è in un gruppo di Pset, che non si separa';
      return r;
    }
    if (da.composta) return { v: null, t: null, o: dove, x: 'è dentro una proprietà composta' };
  }
  const r = { v: null, t: null, o: null };
  if (inGruppo(doc, mio.pieni[0])) r.x = 'il suo Pset è in un gruppo di Pset, che non si separa';
  return r;
}
const inGruppo = (doc, insieme) => !!insieme && (doc.relazioniDi.get(insieme.id) ?? []).some((r) => r.insiemi.length > 1);
const condiviso = (doc, pset, elemento) => (doc.relazioniDi.get(pset) ?? []).some((r) => r.oggetti.size > 1 || !r.oggetti.has(elemento));

function elencoGuid(guid) {
  if (!Array.isArray(guid) || !guid.length || guid.length > MASSIMO_ELEMENTI || guid.some((g) => typeof g !== 'string')) {
    throw new ErroreServizio(400, `Serve l’elenco dei GUID, da 1 a ${MASSIMO_ELEMENTI}`);
  }
  return new Set(guid);
}

/** I dati di adesso degli elementi: attributi e proprietà chieste, con il tipo di dato e la provenienza. */
export function leggiDati(percorso, { guid, proprieta = [] }) {
  const cercati = elencoGuid(guid);
  if (!Array.isArray(proprieta) || proprieta.length > MASSIMO_PROPRIETA || proprieta.some((p) => !Array.isArray(p) || p.length !== 2 || p.some((x) => typeof x !== 'string' || !x))) {
    throw new ErroreServizio(400, `Le proprietà sono coppie [Pset, nome], al massimo ${MASSIMO_PROPRIETA}`);
  }
  const doc = new Documento(percorso, cercati);
  try {
    const elementi = {};
    for (const [g, e] of doc.elementi) {
      if (doc.ripetuti.has(g)) continue;
      const x = doc.entita(e.id, false);
      const attributi = {};
      for (const a of ATTRIBUTI) if (a in e.posti) { const v = x.valori[e.posti[a]]; attributi[a] = v?.startsWith("'") ? leggiTesto(v) : null; }
      elementi[g] = { classe: e.classe, attributi, proprieta: proprieta.map(([p, n]) => stato(doc, e.id, p, n)) };
    }
    return { schema: doc.schemaNoto, elementi, ripetuti: [...doc.ripetuti], mancanti: [...cercati].filter((g) => !doc.elementi.has(g)) };
  } finally { doc.chiudi(); }
}

const LETTERE = '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$';
/** Un GlobalId nuovo: 128 bit in 22 caratteri, come vuole l'IFC. */
export function nuovoGuid() {
  const b = randomBytes(16);
  b[6] = (b[6] & 0x0f) | 0x40; b[8] = (b[8] & 0x3f) | 0x80;
  let n = BigInt(`0x${b.toString('hex')}`); let t = '';
  for (let i = 0; i < 22; i++) { t = LETTERE[Number(n & 63n)] + t; n >>= 6n; }
  return t;
}

const TESTI = /^IFC(LABEL|TEXT|IDENTIFIER|DESCRIPTIVEMEASURE|DATE|DATETIME|TIME|DURATION|URIREFERENCE)$/;
/** Il valore STEP con il suo tipo: «IFCREAL(2.)». */
export function scriviValore(v, tipo) {
  if (v === null) return '$';
  if (!CLASSE_VALIDA.test(tipo ?? '')) throw no('Tipo di dato non valido', String(tipo));
  if (typeof v === 'boolean') {
    if (tipo !== 'IFCBOOLEAN' && tipo !== 'IFCLOGICAL') throw no('Un valore vero/falso non va bene per questa proprietà', tipo);
    return `${tipo}(${v ? '.T.' : '.F.'})`;
  }
  if (tipo === 'IFCLOGICAL' && v === 'sconosciuto') return 'IFCLOGICAL(.U.)';
  if (typeof v === 'string') {
    if (!TESTI.test(tipo)) throw no('Un testo non va bene per questa proprietà', tipo);
    if (LUNGHEZZA[tipo] && [...v].length > LUNGHEZZA[tipo]) throw no(`Testo troppo lungo: ${tipo} ammette ${LUNGHEZZA[tipo]} caratteri`, v.slice(0, 60));
    return `${tipo}(${scriviTesto(v)})`;
  }
  if (typeof v !== 'number' || !Number.isFinite(v) || TESTI.test(tipo) || ['IFCBOOLEAN', 'IFCLOGICAL'].includes(tipo)) throw no('Un numero non va bene per questa proprietà', tipo);
  if (['IFCINTEGER', 'IFCPOSITIVEINTEGER', 'IFCTIMESTAMP', 'IFCDIMENSIONCOUNT'].includes(tipo)) {
    if (!Number.isSafeInteger(v)) throw no('Serve un numero intero', String(v));
    return `${tipo}(${v})`;
  }
  return `${tipo}(${scriviReale(v)})`;
}

/** Le modifiche del file: entità riscritte e nuove. */
class Penna {
  constructor(doc) { this.doc = doc; this.cambi = new Map(); this.nuove = []; this.prossimo = doc.posizioni.massimo + 1; }

  /** Cambia un valore dell'istruzione, lasciando il resto com'è. */
  metti(id, posto, testo) {
    if (!this.cambi.has(id)) this.cambi.set(id, new Map());
    this.cambi.get(id).set(posto, testo);
  }

  valore(id, posto) { return this.cambi.get(id)?.get(posto) ?? this.doc.entita(id).valori[posto]; }

  crea(classe, valori) {
    const id = this.prossimo++;
    this.nuove.push(`#${id}=${classe}(${valori.join(',')});`);
    return id;
  }

  testo(id) {
    const e = this.doc.entita(id);
    let t = e.testo;
    for (const [posto, nuovo] of [...this.cambi.get(id)].sort((a, b) => b[0] - a[0])) {
      const [da, a] = e.posti[posto];
      t = t.slice(0, da) + nuovo + t.slice(a);
    }
    return t;
  }
}

const elenco = (ids) => `(${[...ids].map((i) => `#${i}`).join(',')})`;

// la parte più grande del file, che non può citare proprietà
const GEOMETRIA = /^IFC(CARTESIAN|DIRECTION|POLY|FACE|CLOSEDSHELL|OPENSHELL|INDEXED|TRIANGULATED|AXIS|LOCALPLACEMENT|SHAPE|STYLED|EXTRUDED|ORIENTEDEDGE|EDGE|VERTEX|ADVANCEDFACE)/;
/** Chi usa i Pset e le proprietà che si stanno per cambiare: Map id → [{id, classe}]. */
function chiUsa(percorso, cercati) {
  const usi = new Map([...cercati].map((i) => [i, []]));
  scorri(percorso, (b, da, a) => {
    const e = testata(b, da, a);
    if (!e || GEOMETRIA.test(e.classe)) return;
    for (const i of new Set(riferimenti(b.latin1Slice(e.apre, a)))) if (usi.has(i)) usi.get(i).push({ id: e.id, classe: e.classe });
  });
  return usi;
}
// relazioni che parlano del Pset senza darlo a un elemento: non contano come un altro proprietario
const NON_PROPRIETARI = /^IFCREL(DEFINESBYTEMPLATE|DECLARES|ASSOCIATES[A-Z]*)$/;

function leggiModifiche(modifiche) {
  if (!Array.isArray(modifiche) || !modifiche.length || modifiche.length > MASSIMO_ELEMENTI) throw new ErroreServizio(400, 'Servono le modifiche, una per elemento');
  const visti = new Set();
  for (const m of modifiche) {
    if (typeof m?.guid !== 'string' || visti.has(m.guid)) throw new ErroreServizio(400, 'Modifiche non valide', 'GUID mancante o ripetuto');
    visti.add(m.guid);
    for (const [a, v] of Object.entries(m.attributi ?? {})) {
      if (!ATTRIBUTI.includes(a) || !(v === null || typeof v === 'string')) throw new ErroreServizio(400, 'Attributo non modificabile', a);
    }
    for (const p of m.proprieta ?? []) {
      if (typeof p?.pset !== 'string' || !p.pset || typeof p.nome !== 'string' || !p.nome || !(p.valore === null || ['string', 'number', 'boolean'].includes(typeof p.valore))) {
        throw new ErroreServizio(400, 'Proprietà non valida', JSON.stringify(p)?.slice(0, 200));
      }
    }
  }
  return visti;
}

/** Scrive in [uscita] l'IFC con le [modifiche]: [{guid, attributi: {Name: 'x'|null}, proprieta: [{pset, nome, valore, tipo}]}]. O tutte o nessuna. */
export function scriviDati(percorso, uscita, { modifiche }) {
  const doc = new Documento(percorso, leggiModifiche(modifiche));
  try {
    const penna = new Penna(doc);
    const conti = { elementi: 0, attributi: 0, proprieta: 0, pset_separati: 0, pset_nuovi: 0 };
    /** pset → firma delle modifiche → {cambi, elementi} */
    const lavori = new Map(); const nuovi = [];
    for (const m of modifiche) {
      const e = doc.elementi.get(m.guid);
      if (!e) throw no('Un elemento da correggere non è nel file', m.guid);
      if (doc.ripetuti.has(m.guid)) throw no('Due elementi del file hanno lo stesso GUID: non si sa quale correggere', m.guid);
      const x = doc.entita(e.id);
      for (const [a, v] of Object.entries(m.attributi ?? {})) {
        if (!(a in e.posti)) throw no(`${e.classe} non ha l’attributo ${a}`, m.guid);
        if (v !== null && a !== 'Description' && [...v].length > 255) throw no(`${a} troppo lungo: al massimo 255 caratteri`, m.guid);
        if (v === null && a === 'ObjectType' && x.valori[e.posti.PredefinedType] === '.USERDEFINED.') throw no('ObjectType non si può svuotare: il tipo predefinito è USERDEFINED', m.guid);
        penna.metti(e.id, e.posti[a], v === null ? '$' : scriviTesto(v));
        conti.attributi++;
      }
      const perPset = new Map(); const daCreare = new Map();
      for (const p of m.proprieta ?? []) {
        const s = stato(doc, e.id, p.pset, p.nome);
        if (s.x) throw no(`La proprietà ${p.pset}.${p.nome} non si può cambiare: ${s.x}`, m.guid);
        if (p.valore === null && s.o !== 'elemento') throw no(`La proprietà ${p.pset}.${p.nome} non si può svuotare: ${s.o ? 'viene dal tipo' : 'l’elemento non ce l’ha'}`, m.guid);
        const testo = scriviValore(p.valore, s.t ?? p.tipo);
        const insiemi = doc.insiemi(e.id).filter((y) => y.nome === p.pset);
        const dove = s.o === 'elemento' ? insiemi.find((y) => y.proprieta.has(p.nome)) : insiemi[0];
        const mappa = dove ? perPset : daCreare;
        const k = dove ? dove.id : p.pset;
        if (!mappa.has(k)) mappa.set(k, new Map());
        if (mappa.get(k).has(p.nome)) throw new ErroreServizio(400, 'La stessa proprietà è chiesta due volte', m.guid);
        mappa.get(k).set(p.nome, testo);
        conti.proprieta++;
      }
      for (const [pset, cambi] of perPset) {
        if (!lavori.has(pset)) lavori.set(pset, new Map());
        const firma = JSON.stringify([...cambi].sort((a, b) => (a[0] < b[0] ? -1 : 1)));
        if (!lavori.get(pset).has(firma)) lavori.get(pset).set(firma, { cambi, elementi: new Set() });
        lavori.get(pset).get(firma).elementi.add(e.id);
      }
      for (const [pset, cambi] of daCreare) nuovi.push({ elemento: e.id, pset, cambi, storia: x.valori[1] });
      conti.elementi++;
    }
    applica(doc, penna, lavori, conti);
    for (const n of nuovi) {
      const proprieta = [...n.cambi].map(([nome, v]) => penna.crea(PROPRIETA, [scriviTesto(nome), '$', v, '$']));
      const pset = penna.crea(INSIEME, [`'${nuovoGuid()}'`, n.storia, scriviTesto(n.pset), '$', elenco(proprieta)]);
      penna.crea(DEFINISCE, [`'${nuovoGuid()}'`, n.storia, '$', '$', elenco([n.elemento]), `#${pset}`]);
      conti.pset_nuovi++;
    }
    copia(percorso, uscita, doc, penna);
    const prova = controlla(percorso, uscita, new Set(penna.cambi.keys()), doc.posizioni.massimo);
    return { schema: doc.schemaNoto, ...conti, entita_prima: prova.prima, entita_dopo: prova.dopo, entita_cambiate: penna.cambi.size, entita_nuove: penna.nuove.length };
  } finally { doc.chiudi(); }
}

function applica(doc, penna, lavori, conti) {
  if (!lavori.size) return;
  const cercati = new Set(lavori.keys());
  for (const [p, gruppi] of lavori) for (const { cambi } of gruppi.values()) for (const n of cambi.keys()) for (const x of doc.insieme(p).proprieta.get(n) ?? []) cercati.add(x.id);
  const usi = chiUsa(doc.percorso, cercati);
  for (const [id, gruppi] of lavori) {
    const insieme = doc.insieme(id); const e = doc.entita(id);
    const relazioni = doc.relazioniDi.get(id);
    const nostri = new Set([...gruppi.values()].flatMap((g) => [...g.elementi]));
    const nomi = new Set(relazioni.map((r) => r.id));
    const altrui = usi.get(id).some((u) => !nomi.has(u.id) && !NON_PROPRIETARI.test(u.classe)) || relazioni.some((r) => [...r.oggetti].some((o) => !nostri.has(o)));
    let sulPosto = !altrui; // nessun altro lo usa: il primo gruppo tiene il Pset com'è, gli altri si separano
    for (const { cambi, elementi } of gruppi.values()) {
      const vecchi = riferimenti(e.valori[4]);
      const proprieta = [...vecchi];
      const inOrigine = sulPosto; sulPosto = false;
      for (const [nome, testo] of cambi) {
        const [p] = insieme.proprieta.get(nome) ?? [];
        if (!p) { proprieta.push(penna.crea(PROPRIETA, [scriviTesto(nome), '$', testo, '$'])); continue; }
        // si cambia sul posto solo se il Pset resta di questi elementi soltanto e nessun altro usa la stessa proprietà
        if (inOrigine && gruppi.size === 1 && usi.get(p.id).length === 1) { penna.metti(p.id, 2, testo); continue; }
        proprieta[proprieta.indexOf(p.id)] = penna.crea(PROPRIETA, p.valori.map((v, i) => (i === 2 ? testo : v)));
      }
      if (inOrigine) {
        if (proprieta.some((x, i) => x !== vecchi[i])) penna.metti(id, 4, elenco(proprieta));
        continue;
      }
      const copiato = penna.crea(INSIEME, e.valori.map((v, i) => (i === 0 ? `'${nuovoGuid()}'` : i === 4 ? elenco(proprieta) : v)));
      conti.pset_separati++;
      const daLegare = [];
      for (const r of relazioni) {
        const dentro = [...r.oggetti].filter((o) => elementi.has(o));
        if (!dentro.length) continue;
        if (dentro.length === r.oggetti.size && !r.spostata) { penna.metti(r.id, 5, `#${copiato}`); r.spostata = true; continue; }
        for (const o of dentro) { r.oggetti.delete(o); daLegare.push(o); }
        penna.metti(r.id, 4, elenco(r.oggetti));
      }
      if (daLegare.length) {
        const r = doc.entita(relazioni[0].id);
        penna.crea(DEFINISCE, r.valori.map((v, i) => (i === 0 ? `'${nuovoGuid()}'` : i === 4 ? elenco(new Set(daLegare)) : i === 5 ? `#${copiato}` : v)));
      }
    }
  }
}

function copia(percorso, uscita, doc, penna) {
  const cambi = [...penna.cambi.keys()].map((id) => { const e = doc.entita(id); return { da: e.dove, a: e.dove + e.testo.length, testo: penna.testo(id) }; });
  if (penna.nuove.length) {
    // a capo come nel file
    const prima = Buffer.alloc(2);
    const fd = fs.openSync(percorso, 'r');
    try { fs.readSync(fd, prima, 0, 2, Math.max(0, doc.fineDati - 2)); } finally { fs.closeSync(fd); }
    const riga = prima[0] === 13 ? '\r\n' : '\n';
    cambi.push({ da: doc.fineDati, a: doc.fineDati, testo: (prima[1] === 10 ? '' : riga) + penna.nuove.map((n) => n + riga).join('') });
  }
  cambi.sort((x, y) => x.da - y.da);
  const da = fs.openSync(percorso, 'r'); const a = fs.openSync(uscita, 'w');
  try {
    const b = Buffer.allocUnsafe(4 * 1024 * 1024);
    let posizione = 0;
    const fino = (dove) => {
      while (posizione < dove) {
        const letti = fs.readSync(da, b, 0, Math.min(b.length, dove - posizione), posizione);
        if (!letti) break;
        for (let s = 0; s < letti;) s += fs.writeSync(a, b, s, letti - s);
        posizione += letti;
      }
    };
    for (const c of cambi) { fino(c.da); fs.writeSync(a, c.testo, null, 'latin1'); posizione = c.a; }
    fino(fs.fstatSync(da).size);
    fs.fsyncSync(a);
  } finally { fs.closeSync(da); fs.closeSync(a); }
}

/** Rilegge i due file: tutto ciò che non si doveva toccare deve avere gli stessi byte, intestazione compresa. */
export function controlla(prima, dopo, cambiate, massimo) {
  const riassunto = (percorso) => {
    const h = createHash('sha256'); let quante = 0; let nuove = 0; const viste = new Set();
    scorri(percorso, (b, da, a) => {
      const e = testata(b, da, a);
      if (e) {
        quante++;
        if (e.id > massimo) { nuove++; return; }
        if (cambiate.has(e.id)) { viste.add(e.id); h.update(`#${e.id}=${e.classe}`); return; }
      }
      h.update(b.subarray(da, a));
    });
    return { quante, nuove, impronta: h.digest('hex'), viste: viste.size };
  };
  const [p, d] = [riassunto(prima), riassunto(dopo)];
  if (p.impronta !== d.impronta || p.nuove || p.viste !== cambiate.size || d.viste !== cambiate.size || d.quante !== p.quante + d.nuove) {
    throw new Error('il file scritto ha differenze non chieste: scartato');
  }
  return { prima: p.quante, dopo: d.quante };
}
