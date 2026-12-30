// Verifica degli IDS 1.0 (buildingSMART) sui modelli Fragments: classe, attributo, proprietà, classificazione, materiale e
// «parte di», con obbligo, divieto e facoltà, e tutte le restrizioni (elenco, espressione regolare, limiti, lunghezza).
//
// Perché un valutatore proprio e non la classe IDSSpecifications di @thatopen/components (che resta nel visualizzatore): nella
// 3.6.1 classificazione e «parte di» non fanno nessun controllo e la specifica risulta superata, il materiale si guarda solo sul
// primo elemento, i requisiti facoltativi passano sempre, gli attributi come condizione non trovano nessun elemento e le misure
// non si convertono. Differenze ed esempi: bim/README.md e tests/ids_confronto.test.js.
//
// Regola: ciò che non si può valutare (una classe che la conversione non conserva, un'unità sconosciuta, un'espressione non
// traducibile) fa risultare la specifica «non_eseguita» con il motivo, mai «superata».
// L'IDS arriva già letto da common/bim/ids.py (leggi): qui non si interpreta XML.
import { ErroreServizio } from './errori.js';

export const MASSIMO_ESITI = 50000;

class NonValutabile extends Error {}

// --- vincoli -----------------------------------------------------------------------------------------------

const NUMERO = /^\s*[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?\s*$/;
const LIMITI = ['minInclusive', 'minExclusive', 'maxInclusive', 'maxExclusive'];
const TOLLERANZA = 1e-6; // fissata da IDS 1.0 per l'uguaglianza fra numeri con la virgola; non vale per i limiti
const NOME = '\\p{L}\\p{Nl}_:';
const CLASSI_XSD = { i: NOME, c: `${NOME}\\p{M}\\p{N}.\\-\\u00B7`, d: '\\p{Nd}', s: ' \\t\\n\\r', w: '\\p{L}\\p{M}\\p{N}\\p{S}' };
const espressioni = new Map();

/** Espressione regolare di XSD → JavaScript: tutta la stringa, ^ e $ sono caratteri qualsiasi, \i e \c, sottrazioni [a-z-[aeiou]]. */
export function espressione(xsd) {
  if (espressioni.has(xsd)) return espressioni.get(xsd);
  let i = 0;
  const fuga = (dentro) => {
    const c = xsd[++i];
    i++;
    if (c === undefined) throw new Error('finisce con \\');
    if (c === 'p' || c === 'P') {
      const fine = xsd.indexOf('}', i);
      const nome = xsd.slice(i + 1, fine);
      if (xsd[i] !== '{' || fine < 0 || nome.startsWith('Is')) throw new Error('blocco di caratteri non previsto');
      i = fine + 1;
      return `\\${c}{${nome}}`;
    }
    if (CLASSI_XSD[c]) return dentro ? CLASSI_XSD[c] : `[${CLASSI_XSD[c]}]`;
    if (CLASSI_XSD[c.toLowerCase()]) {
      if (dentro) throw new Error(`\\${c} dentro un elenco di caratteri`);
      return `[^${CLASSI_XSD[c.toLowerCase()]}]`;
    }
    if ('nrt'.includes(c)) return `\\${c}`;
    if ('\\|.?*+(){}-[]^$/'.includes(c)) return c === '-' && !dentro ? '-' : `\\${c}`;
    throw new Error(`\\${c} non esiste in XSD`);
  };
  const insieme = () => { // da «[» compresa
    let s = '['; let tolti = null;
    i++;
    if (xsd[i] === '^') { s += '^'; i++; }
    for (let primo = true; ; primo = false) {
      const c = xsd[i];
      if (c === undefined) throw new Error('manca «]»');
      if (c === ']' && !primo) { i++; break; }
      if (c === '-' && xsd[i + 1] === '[') {
        i++;
        tolti = insieme();
        if (xsd[i] !== ']') throw new Error('manca «]»');
        i++;
        break;
      }
      if (c === '\\') s += fuga(true);
      else if (c === '[') throw new Error('«[» dentro un elenco di caratteri');
      else { s += '$(){}|/'.includes(c) || (c === '^') || (c === '-' && (primo || xsd[i + 1] === ']')) ? `\\${c}` : c; i++; }
    }
    s += ']';
    return tolti ? `(?:(?!${tolti})${s})` : s;
  };
  let js = '';
  try {
    while (i < xsd.length) {
      const c = xsd[i];
      if (c === '\\') js += fuga(false);
      else if (c === '[') js += insieme();
      else if (c === '^' || c === '$') { js += `\\${c}`; i++; }
      else if (c === '.') { js += '[^\\n\\r]'; i++; }
      else if (c === '(' && xsd[i + 1] === '?') throw new Error('gruppo «(?» non previsto');
      else { js += c; i++; }
    }
    if (/[*+?}][?+]/.test(js.replace(/\\[pP]\{[^}]*\}|\\./g, 'x').replace(/\[[^\]]*\]/g, 'x'))) throw new Error('quantificatore non previsto');
    espressioni.set(xsd, new RegExp(`^(?:${js})$`, 'u'));
  } catch (e) {
    throw new NonValutabile(`l'espressione «${xsd.slice(0, 100)}» non è un'espressione regolare di XSD (${e.message.slice(0, 100)})`);
  }
  return espressioni.get(xsd);
}

const intero = (tipo) => /^IFC(INTEGER|COUNTMEASURE|DIMENSIONCOUNT|INTEGERCOUNTRATEMEASURE|POSITIVEINTEGER|DAY|MONTH|YEAR)/.test(tipo ?? '');

/** Il testo dell'IDS è uguale al valore del modello, con il tipo del valore? */
function uguale(testo, v, tipo) {
  if (typeof v === 'boolean') return v ? testo === 'true' || testo === '1' : testo === 'false' || testo === '0';
  if (typeof v === 'number') {
    if (!NUMERO.test(testo)) return false;
    const n = Number(testo);
    if (intero(tipo)) return n === v && /^\s*[+-]?\d+\s*$/.test(testo); // «42.0» non è un intero
    return Math.abs(v - n) <= (Math.abs(n) * TOLLERANZA + TOLLERANZA) * (1 + 1e-9); // estremi compresi, nonostante gli arrotondamenti
  }
  return testo === String(v);
}

/** Il valore del modello rispetta il vincolo dell'IDS? */
export function rispetta(vincolo, v, tipo = null) {
  if ('valore' in vincolo) return uguale(vincolo.valore, v, tipo);
  if (vincolo.enumeration && !vincolo.enumeration.some((x) => uguale(x, v, tipo))) return false;
  if (vincolo.pattern) {
    const modelli = vincolo.pattern.map(espressione);
    if (typeof v !== 'string' || !modelli.some((r) => r.test(v))) return false; // come lo standard: mai su numeri e booleani
  }
  for (const k of LIMITI) {
    if (!(k in vincolo)) continue;
    let a = v; let b = vincolo[k];
    if (typeof v === 'number' && NUMERO.test(b)) b = Number(b);
    else if (typeof v !== 'string' || !/^(date|time)/.test(vincolo.base ?? '')) return false; // date e ore ISO: in ordine di testo
    if (k === 'minInclusive' ? !(a >= b) : k === 'minExclusive' ? !(a > b) : k === 'maxInclusive' ? !(a <= b) : !(a < b)) return false;
  }
  const lungo = [...String(v)].length;
  return !((vincolo.length !== undefined && lungo !== vincolo.length) || (vincolo.minLength !== undefined && lungo < vincolo.minLength)
    || (vincolo.maxLength !== undefined && lungo > vincolo.maxLength));
}

/** I testi che un vincolo nomina uno per uno (null se è un'espressione regolare o altro). */
const nominati = (v) => (v && 'valore' in v ? [v.valore] : v?.enumeration ?? null);

/** Il vincolo in parole: le stesse di bim/src/web/adattatore/ids.ts. */
export function richiesto(v) {
  if (!v) return '';
  if ('valore' in v) return v.valore;
  const parti = [];
  if (v.enumeration) parti.push(`uno fra ${v.enumeration.join(', ')}`);
  if (v.pattern) parti.push(`il modello «${v.pattern.join('» oppure «')}»`);
  const segni = { minInclusive: '≥', minExclusive: '>', maxInclusive: '≤', maxExclusive: '<' };
  for (const k of LIMITI) if (k in v) parti.push(`${segni[k]} ${v[k]}`);
  if (v.length !== undefined) parti.push(`lunghezza ${v.length}`);
  else if (v.minLength !== undefined || v.maxLength !== undefined) parti.push(`lunghezza fra ${v.minLength ?? 0} e ${v.maxLength ?? '∞'}`);
  return parti.join(' e ');
}
const trovato = (v) => (v === undefined || v === null || v === '' ? 'non presente'
  : `trovato ${(Array.isArray(v) ? v : [v]).slice(0, 10).map((x) => (typeof x === 'number' ? Number(x.toPrecision(12)) : x)).join(', ')}`);
const atteso = (vincolo, v) => `${vincolo ? `richiesto ${richiesto(vincolo)}, ` : ''}${trovato(v)}`;

// --- il modello visto da un IDS -------------------------------------------------------------------------------

const TOLTI_DALLA_CONVERSIONE = new Set(['Representation', 'ObjectPlacement', 'CompositionType', 'OwnerHistory']);
const QUOTE = new Set(['Elevation', 'RefElevation', 'RefLatitude', 'RefLongitude']); // la conversione le riscrive
const INSIEMI = ['IFCPROPERTYSET', 'IFCELEMENTQUANTITY'];
const SEMPLICI = {
  IFCPROPERTYSINGLEVALUE: [['NominalValue', 'Unit']], IFCPROPERTYLISTVALUE: [['ListValues', 'Unit']],
  IFCPROPERTYENUMERATEDVALUE: [['EnumerationValues', null]],
  IFCPROPERTYBOUNDEDVALUE: [['UpperBoundValue', 'Unit'], ['LowerBoundValue', 'Unit'], ['SetPointValue', 'Unit']],
  IFCPROPERTYTABLEVALUE: [['DefiningValues', 'DefiningUnit'], ['DefinedValues', 'DefinedUnit']],
};
const QUANTITA = {
  IFCQUANTITYLENGTH: ['LengthValue', 'IFCLENGTHMEASURE'], IFCQUANTITYAREA: ['AreaValue', 'IFCAREAMEASURE'],
  IFCQUANTITYVOLUME: ['VolumeValue', 'IFCVOLUMEMEASURE'], IFCQUANTITYWEIGHT: ['WeightValue', 'IFCMASSMEASURE'],
  IFCQUANTITYTIME: ['TimeValue', 'IFCTIMEMEASURE'], IFCQUANTITYCOUNT: ['CountValue', 'IFCCOUNTMEASURE'],
  IFCQUANTITYNUMBER: ['NumberValue', 'IFCNUMERICMEASURE'],
};
const ALTRE_PROPRIETA = ['IFCCOMPLEXPROPERTY', 'IFCPHYSICALCOMPLEXQUANTITY', 'IFCPROPERTYREFERENCEVALUE'];
const FIGLI_MATERIALE = ['MaterialLayers', 'MaterialProfiles', 'MaterialConstituents', 'Materials', 'Material'];
const PREFISSI = {
  EXA: 1e18, PETA: 1e15, TERA: 1e12, GIGA: 1e9, MEGA: 1e6, KILO: 1e3, HECTO: 1e2, DECA: 1e1,
  DECI: 1e-1, CENTI: 1e-2, MILLI: 1e-3, MICRO: 1e-6, NANO: 1e-9, PICO: 1e-12, FEMTO: 1e-15, ATTO: 1e-18,
};
const POTENZE = { SQUARE_METRE: 2, CUBIC_METRE: 3 };
const SENZA_UNITA = /^IFC(RATIO|NORMALISEDRATIO|POSITIVERATIO|COUNT|NUMERIC|DESCRIPTIVE|MONETARY|PARAMETERVALUE|CONTEXTDEPENDENT|PH|SOUNDPOWERLEVEL|SOUNDPRESSURELEVEL|COMPOUNDPLANEANGLE)/;
const NON_OGGETTI = /^IFC(PROPERTY|QUANTITY|MATERIAL|CLASSIFICATION|ELEMENTQUANTITY|COMPLEXPROPERTY|PHYSICAL|SIUNIT|.*UNIT(WITHOFFSET|ELEMENT|ASSIGNMENT)?$|MEASUREWITHUNIT)/;

const vuoto = (v) => v === undefined || v === null || v === '' || (typeof v === 'string' && !v.trim()) || (Array.isArray(v) && !v.length);

class Modello {
  constructor(m) {
    this.m = m;
    this.schema = String(m.schema ?? '').toUpperCase();
    this.dati = new Map();
    this.insiemi = null;
    this.unitaProgetto = null;
  }

  prepara(ids) {
    const mancano = ids.filter((id) => !this.dati.has(id));
    if (!mancano.length) return;
    const letti = this.m.attributi(mancano);
    for (const id of mancano) this.dati.set(id, letti.get(id) ?? {});
  }

  attributi(id) {
    if (!this.dati.has(id)) this.prepara([id]);
    return this.dati.get(id);
  }

  /** Il tipo (IfcWallType…) di un elemento. */
  tipo(id) { return this.m.collegati(id, 'IsDefinedBy').find((t) => /(TYPE|STYLE)$/.test(this.m.categoria(t) ?? '')); }

  /** Oggetti a cui un IDS può riferirsi: elementi, spazi, piani, tipi, gruppi. Non proprietà, materiali, unità. */
  get oggetti() {
    this._oggetti ??= [...this.m.categorie].filter(([, c]) => !NON_OGGETTI.test(c)).map(([id]) => id).sort((a, b) => a - b);
    return this._oggetti;
  }

  /** Di materiali, quantità e altre risorse la conversione non conserva i collegamenti. */
  soloOggetti(id, cosa) {
    if (NON_OGGETTI.test(this.m.categoria(id))) throw new NonValutabile(`${cosa} di ${this.m.classe(id)} non si conservano nel modello convertito`);
  }

  tipoPredefinito(id) {
    const t = this.tipo(id);
    for (const [x, campo] of [[t, 'ElementType'], [id, 'ObjectType']]) {
      if (x === undefined) continue;
      const d = this.attributi(x);
      const p = d.PredefinedType;
      const proprio = d[campo] ?? d.ProcessType ?? d.ResourceType ?? d.ElementType;
      if (p === 'USERDEFINED' || (x === t && !p && proprio)) return { valore: proprio ?? null, dellUtente: true };
      if (p && p !== 'NOTDEFINED') return { valore: p, dellUtente: false };
      if (x === id) return { valore: p ?? null, dellUtente: false };
    }
    return { valore: null, dellUtente: false };
  }

  // --- unità ---
  /** {a, b}: valore SI = a·v + b; null se l'unità non si sa convertire. */
  fattore(id, giri = 0) {
    const d = this.attributi(id);
    const c = this.m.categoria(id);
    if (giri > 5) return null;
    if (c === 'IFCSIUNIT') {
      if (d.Name === 'DEGREE_CELSIUS') return { a: 1, b: 273.15 };
      return { a: (d.Name === 'GRAM' ? 1e-3 : 1) * (d.Prefix ? PREFISSI[d.Prefix] ?? NaN : 1) ** (POTENZE[d.Name] ?? 1), b: 0 };
    }
    if (c === 'IFCCONVERSIONBASEDUNIT' || c === 'IFCCONVERSIONBASEDUNITWITHOFFSET') {
      const misura = this.m.collegati(id, 'ConversionFactor')[0];
      const componente = misura === undefined ? undefined : this.m.collegati(misura, 'UnitComponent')[0];
      const f = componente === undefined ? null : this.fattore(componente, giri + 1);
      const v = misura === undefined ? NaN : Number(this.attributi(misura).ValueComponent);
      if (!f || !Number.isFinite(v)) return null;
      return { a: f.a * v, b: f.b + (Number(d.ConversionOffset) || 0) * f.a * v };
    }
    if (c === 'IFCDERIVEDUNIT') {
      let a = 1;
      const parti = this.m.collegati(id, 'Elements');
      for (const e of parti) {
        const u = this.m.collegati(e, 'Unit')[0];
        const f = u === undefined ? null : this.fattore(u, giri + 1);
        const esponente = Number(this.attributi(e).Exponent);
        if (!f || !Number.isFinite(esponente)) return null;
        a *= f.a ** esponente; // in un'unità composta i gradi Celsius valgono come differenza
      }
      return parti.length ? { a, b: 0 } : null;
    }
    return null;
  }

  unita(misura) {
    if (!this.unitaProgetto) {
      this.unitaProgetto = new Map();
      const progetto = this.m.idDiCategoria('IFCPROJECT')[0];
      const insieme = progetto === undefined ? undefined : this.m.collegati(progetto, 'UnitsInContext')[0];
      for (const u of insieme === undefined ? [] : this.m.collegati(insieme, 'Units')) {
        const t = this.attributi(u).UnitType;
        if (t) this.unitaProgetto.set(t, u);
        else if (this.m.categoria(u) === null) this.unitaPerse = true; // di un genere che la conversione non conserva
      }
    }
    const nome = misura.replace(/^IFC/, '').replace(/MEASURE$/, '').replace(/^(POSITIVE|NONNEGATIVE)(?=LENGTH|PLANEANGLE)/, '');
    return this.unitaProgetto.get(`${nome === 'THERMALCONDUCTIVITY' ? 'THERMALCONDUCTANCE' : nome}UNIT`);
  }

  /** Un valore numerico nell'unità SI che IDS usa per la sua misura. */
  inSi(v, tipo, unitaPropria) {
    if (typeof v !== 'number' || !/MEASURE$/.test(tipo ?? '')) return v;
    const id = unitaPropria ?? (SENZA_UNITA.test(tipo) ? undefined : this.unita(tipo));
    if (id === undefined && this.unitaPerse && !SENZA_UNITA.test(tipo)) throw new NonValutabile(`l'unità di misura dei valori ${tipo} del modello non si conserva nella conversione`);
    if (id === undefined) return v; // nessuna unità nel progetto: il valore è già nell'unità di base
    const f = this.fattore(id);
    if (!f || !Number.isFinite(f.a)) throw new NonValutabile(`l'unità di misura dei valori ${tipo} del modello non si sa convertire`);
    return f.a * v + f.b;
  }

  // --- proprietà ---
  /** nome del gruppo → nome della proprietà → proprietà, con quelle del tipo se l'elemento non le ridefinisce. */
  gruppi(id) {
    if (!this.insiemi) {
      this.insiemi = new Map();
      const cat = this.m.idDiCategoria(...INSIEMI, ...Object.keys(SEMPLICI), ...Object.keys(QUANTITA), ...ALTRE_PROPRIETA);
      this.prepara(cat);
      for (const s of this.m.idDiCategoria(...INSIEMI)) {
        const voci = new Map();
        for (const p of this.m.collegati(s, this.m.categoria(s) === 'IFCPROPERTYSET' ? 'HasProperties' : 'Quantities')) {
          const nome = this.attributi(p).Name;
          if (nome) voci.set(nome, p);
        }
        this.insiemi.set(s, { nome: this.attributi(s).Name ?? '', voci });
      }
    }
    const fuori = new Map();
    const t = this.tipo(id);
    const sorgenti = [...(t === undefined ? [] : this.m.collegati(t, 'HasPropertySets')), ...this.m.collegati(id, 'HasPropertySets'),
      ...this.m.collegati(id, 'IsDefinedBy')];
    for (const s of sorgenti) {
      const x = this.insiemi.get(s);
      if (!x) continue;
      if (!fuori.has(x.nome)) fuori.set(x.nome, new Map());
      for (const [k, p] of x.voci) fuori.get(x.nome).set(k, p);
    }
    return fuori;
  }

  /** L'elemento ha gruppi che nel modello convertito non ci sono? */
  gruppiPersi(id) {
    const t = this.tipo(id);
    return [...this.m.collegati(id, 'IsDefinedBy'), ...this.m.collegati(id, 'HasPropertySets'), ...(t === undefined ? [] : this.m.collegati(t, 'HasPropertySets'))]
      .some((x) => this.m.categoria(x) === null);
  }

  /** I valori di una proprietà con il loro tipo; null se è di un genere che IDS non considera (complessa, riferimento). */
  valori(p, converti) {
    const c = this.m.categoria(p);
    const d = this.attributi(p);
    const campi = SEMPLICI[c] ?? (QUANTITA[c] ? [[QUANTITA[c][0], 'Unit']] : null);
    if (!campi) return null;
    const fuori = [];
    for (const [campo, unita] of campi) {
      if (vuoto(d[campo])) continue;
      const tipo = QUANTITA[c] ? QUANTITA[c][1] : d.$tipi?.[campo] ?? null;
      const propria = unita ? this.m.collegati(p, unita)[0] : undefined;
      for (const grezzo of Array.isArray(d[campo]) ? d[campo] : [d[campo]]) {
        const v = tipo === 'IFCBOOLEAN' || tipo === 'IFCLOGICAL' ? logico(grezzo) : grezzo;
        if (!vuoto(v)) fuori.push({ v, tipo, si: () => (converti ? this.inSi(v, tipo, propria) : v) });
      }
    }
    return fuori;
  }

  // --- materiali e classificazioni ---
  materiali(id) {
    const suoi = (x) => (x === undefined ? [] : this.m.collegati(x, 'HasAssociations').filter((y) => /^IFCMATERIAL/.test(this.m.categoria(y) ?? '')));
    const propri = suoi(id);
    const radici = (propri.length ? propri : suoi(this.tipo(id)))
      .flatMap((x) => (/USAGE$/.test(this.m.categoria(x)) ? [...this.m.collegati(x, 'ForLayerSet'), ...this.m.collegati(x, 'ForProfileSet')] : [x]));
    if (!radici.length) return null;
    const nomi = new Set();
    const visita = (x, giri) => {
      const d = this.attributi(x);
      for (const k of ['Name', 'LayerSetName', 'Category']) if (!vuoto(d[k])) nomi.add(String(d[k]));
      if (giri < 6) for (const r of FIGLI_MATERIALE) for (const y of this.m.collegati(x, r)) visita(y, giri + 1);
    };
    for (const r of radici) visita(r, 0);
    return [...nomi];
  }

  /** [{sistema, codici}]: i codici comprendono quelli delle voci superiori; quelle del tipo solo se l'elemento non usa già quel sistema. */
  classificazioni(id) {
    const di = (x) => (x === undefined ? [] : this.m.collegati(x, 'ClassificationRefForObjects')).map((r) => {
      const codici = [];
      let su = r;
      for (let i = 0; i < 20 && this.m.categoria(su) === 'IFCCLASSIFICATIONREFERENCE'; i++) {
        const d = this.attributi(su);
        const c = d.Identification ?? d.ItemReference;
        if (!vuoto(c)) codici.push(String(c));
        su = this.m.collegati(su, 'ReferencedSource')[0];
      }
      return { sistema: this.m.categoria(su) === 'IFCCLASSIFICATION' ? this.attributi(su).Name ?? null : null, codici };
    });
    const proprie = di(id);
    const usati = new Set(proprie.map((x) => x.sistema));
    return [...proprie, ...di(this.tipo(id)).filter((x) => !usati.has(x.sistema))];
  }

  // --- insiemi ---
  /** Gli insiemi di cui l'elemento fa parte con [relazione], dal più vicino. */
  sopra(id, relazione) {
    const c = (x, r) => this.m.collegati(x, r);
    const catena = (relazioni) => {
      const fuori = []; const visti = new Set([id]);
      for (let livello = [id], giri = 0; livello.length && giri < 50; giri++) {
        livello = livello.flatMap((x) => relazioni.flatMap((r) => c(x, r))).filter((x) => !visti.has(x) && visti.add(x));
        fuori.push(...livello);
      }
      return fuori;
    };
    switch (relazione) {
      case 'IFCRELAGGREGATES': return catena(['Decomposes']);
      case 'IFCRELNESTS': return catena(['Nests']);
      case 'IFCRELASSIGNSTOGROUP': return c(id, 'HasAssignments').filter((x) => /(GROUP|SYSTEM|ZONE|CIRCUIT)$/.test(this.m.categoria(x) ?? ''));
      case 'IFCRELVOIDSELEMENT IFCRELFILLSELEMENT': return [...c(id, 'VoidsElements'), ...c(id, 'FillsVoids').flatMap((x) => c(x, 'VoidsElements'))];
      case 'IFCRELCONTAINEDINSPATIALSTRUCTURE': {
        // un componente sta dove sta il suo insieme
        for (const x of [id, ...catena(['Decomposes', 'Nests', 'FillsVoids', 'VoidsElements'])]) {
          const dove = c(x, 'ContainedInStructure');
          if (dove.length) return dove;
        }
        return [];
      }
      default: return catena(['Decomposes', 'Nests', 'ContainedInStructure', 'FillsVoids', 'VoidsElements', 'HasAssignments']);
    }
  }

  /** Come nell'indice e nel visualizzatore. */
  scheda(id) {
    const d = this.attributi(id);
    const t = this.tipo(id);
    const testo = (v) => (vuoto(v) ? null : String(v));
    const nome = testo(d.Name) ?? testo(d.LongName) ?? testo(d.Tag) ?? (t === undefined ? null : testo(this.attributi(t).Name)) ?? testo(d.ObjectType) ?? `#${id}`;
    return { guid: this.m.guid(id) ?? '', classe: this.m.classe(id) ?? '', nome };
  }
}

function logico(v) {
  if (v === true || v === 'T' || v === '.T.' || v === 1) return true;
  if (v === false || v === 'F' || v === '.F.' || v === 0) return false;
  return null;
}

// --- condizioni ---------------------------------------------------------------------------------------------------
// Ogni controllo restituisce {presente, ok, motivo}: «presente» serve ai requisiti facoltativi, il motivo spiega ciò che non va.

const CONTROLLI = {
  entity(M, id, f) {
    const c = M.m.categoria(id);
    let ok = rispetta(f.name, c);
    let motivo = `Classe, nome: ${atteso(f.name, c)}`;
    if (!ok && M.schema.startsWith('IFC2X3')) { // nell'IFC2X3 la classe vera di un IfcFlowTerminal la dice il suo tipo
      const t = M.tipo(id);
      ok = t !== undefined && rispetta(f.name, M.m.categoria(t).replace(/(TYPE|STYLE)$/, ''));
    }
    if (ok && f.predefinedType) {
      const p = M.tipoPredefinito(id);
      ok = nominati(f.predefinedType)?.[0] === 'USERDEFINED' ? p.dellUtente && !vuoto(p.valore) : !vuoto(p.valore) && rispetta(f.predefinedType, p.valore);
      motivo = `Classe «${richiesto(f.name)}», tipo predefinito: ${atteso(f.predefinedType, p.valore)}`;
    }
    return { presente: true, ok, motivo };
  },

  attribute(M, id, f) {
    const d = M.attributi(id);
    const valori = new Map(Object.entries(d));
    if (M.m.guid(id)) valori.set('GlobalId', M.m.guid(id));
    const suoi = [...valori].filter(([k, v]) => rispetta(f.name, k) && !vuoto(v) && !(d.$tipi?.[k] === 'IFCLOGICAL' && logico(v) === null));
    const nome = richiesto(f.name);
    // un testo vuoto è un attributo scritto male, non un attributo assente
    if (!suoi.length) return { presente: [...valori].some(([k, v]) => v === '' && rispetta(f.name, k)), ok: false, motivo: `Attributo, nome: ${atteso(f.name, null)}` };
    if (!f.value) return { presente: true, ok: true, motivo: '' };
    const male = suoi.find(([k, v]) => Array.isArray(v) || !rispetta(f.value, /^IFC(BOOLEAN|LOGICAL)$/.test(d.$tipi?.[k]) ? logico(v) : v, d.$tipi?.[k]));
    return { presente: true, ok: !male, motivo: male ? `Attributo «${nome}», valore: ${atteso(f.value, male[1])}` : '' };
  },

  property(M, id, f) {
    M.soloOggetti(id, 'le proprietà');
    const gruppi = [...M.gruppi(id)].filter(([nome]) => rispetta(f.propertySet, nome));
    const nome = richiesto(f.baseName);
    if (!gruppi.length && M.gruppiPersi(id)) throw new NonValutabile('un elemento ha gruppi di proprietà predefiniti (come IfcDoorLiningProperties) che la conversione non conserva');
    if (!gruppi.length) return { presente: false, ok: false, motivo: `Manca il gruppo di proprietà ${richiesto(f.propertySet)}` };
    let presente = false;
    for (const [, voci] of gruppi) {
      const sue = [...voci].filter(([k]) => rispetta(f.baseName, k));
      if (!sue.length) return { presente, ok: false, motivo: `Manca la proprietà ${nome}` };
      let conValore = 0;
      for (const [k, p] of sue) {
        const valori = M.valori(p, Boolean(f.value));
        if (!valori) return { presente: true, ok: false, motivo: `Proprietà «${k}»: di un genere che IDS non considera (complessa o riferimento)` };
        if (!valori.length) continue;
        conValore++;
        presente = true;
        const delTipo = f.dataType ? valori.filter((x) => x.tipo === f.dataType) : valori;
        if (!delTipo.length) return { presente, ok: false, motivo: `Proprietà «${nome}», tipo di dato: richiesto ${f.dataType}, ${trovato(valori[0].tipo)}` };
        if (f.value) {
          const si = delTipo.map((x) => [x.si(), x.tipo]);
          if (!si.some(([v, t]) => rispetta(f.value, v, t))) return { presente, ok: false, motivo: `Proprietà «${nome}», valore: ${atteso(f.value, si.map(([v]) => v))}` };
        }
      }
      if (!conValore) return { presente, ok: false, motivo: `Proprietà «${nome}», valore: non presente` };
    }
    return { presente: true, ok: true, motivo: '' };
  },

  classification(M, id, f) {
    M.soloOggetti(id, 'le classificazioni');
    const tutte = M.classificazioni(id);
    const delSistema = tutte.filter((x) => x.sistema !== null && rispetta(f.system, x.sistema));
    if (!tutte.length) return { presente: false, ok: false, motivo: 'Classificazione: assente' };
    if (!delSistema.length) return { presente: true, ok: false, motivo: `Classificazione, sistema: ${atteso(f.system, tutte.map((x) => x.sistema ?? 'senza sistema'))}` };
    const ok = !f.value || delSistema.some((x) => x.codici.some((c) => rispetta(f.value, c)));
    return { presente: true, ok, motivo: ok ? '' : `Classificazione «${richiesto(f.system)}», valore: ${atteso(f.value, delSistema.flatMap((x) => x.codici.slice(0, 1)))}` };
  },

  material(M, id, f) {
    M.soloOggetti(id, 'i materiali');
    const nomi = M.materiali(id);
    if (!nomi) return { presente: false, ok: false, motivo: 'Materiale: assente' };
    const ok = !f.value || nomi.some((n) => rispetta(f.value, n));
    return { presente: true, ok, motivo: ok ? '' : `Materiale, valore: ${atteso(f.value, nomi)}` };
  },

  partOf(M, id, f) {
    const sopra = M.sopra(id, f.relazione ?? '');
    if (!sopra.length) return { presente: false, ok: false, motivo: 'Parte di: assente' };
    const ok = sopra.some((x) => CONTROLLI.entity(M, x, f).ok);
    return { presente: true, ok, motivo: ok ? '' : `Parte di, classe: ${atteso(f.name, sopra.map((x) => M.m.categoria(x)))}` };
  },
};
const CHI = { entity: 'Classe', attribute: 'Attributo', property: 'Proprietà', classification: 'Classificazione', material: 'Materiale', partOf: 'Parte di' };
const nomeFaccetta = (f) => richiesto({ property: f.baseName, classification: f.system, material: f.value }[f.tipo] ?? f.name);

/** Lo stesso controllo con il suo obbligo: null se va bene, altrimenti il motivo. */
function requisito(M, id, f) {
  const r = CONTROLLI[f.tipo](M, id, f);
  if (f.cardinalita === 'prohibited') return r.ok ? `${CHI[f.tipo]}${nomeFaccetta(f) ? ` «${nomeFaccetta(f)}»` : ''}: non deve esserci` : null;
  if (f.cardinalita === 'optional' && !r.presente) return null;
  return r.ok ? null : r.motivo;
}

// --- ciò che non si può valutare ---------------------------------------------------------------------------------------

function controllaClassi(vincolo, conservate, esistenti) {
  const nomi = nominati(vincolo) ?? [];
  const perse = nomi.filter((n) => esistenti.has(n) && !conservate.has(n));
  if (perse.length) throw new NonValutabile(`la conversione del modello non conserva gli elementi ${perse.join(', ')}`);
  if (nomi.length && !nomi.some((n) => esistenti.has(n))) throw new NonValutabile(`la classe ${nomi.join(', ')} non esiste in IFC (negli IDS si scrive in maiuscolo)`);
}

/** Lancia NonValutabile se la condizione, così com'è scritta, non si può controllare su questi modelli. */
function controllabile(f, applicabilita, classi) {
  for (const v of Object.values(f)) if (v?.pattern) v.pattern.forEach(espressione);
  const presenti = Object.values(f).includes(null);
  if (presenti || !CONTROLLI[f.tipo]) throw new NonValutabile('una condizione non è leggibile');
  if (f.tipo === 'attribute') {
    const nomi = nominati(f.name) ?? [];
    const tolto = nomi.find((n) => TOLTI_DALLA_CONVERSIONE.has(n) || QUOTE.has(n));
    if (tolto) throw new NonValutabile(`l'attributo ${tolto} non si conserva com'è nel modello convertito`);
  }
  if (f.tipo === 'partOf' || (f.tipo === 'entity' && applicabilita)) controllaClassi(f.name, classi.conservate, classi.esistenti);
  if (f.tipo === 'partOf' && f.relazione === undefined) throw new NonValutabile('manca la relazione di «parte di»');
}

export const schemaUguale = (ids, schema) => {
  const a = ids.toUpperCase();
  if (a.startsWith('IFC4X3')) return schema.startsWith('IFC4X3');
  if (a === 'IFC4') return schema === 'IFC4' || schema.startsWith('IFC4_') || schema.startsWith('IFC4X1') || schema.startsWith('IFC4X2');
  return schema.startsWith(a);
};

function applicabili(M, faccette) {
  // prima le classi, che restringono di più
  const ordine = [...faccette].sort((a, b) => (a.tipo === 'entity' ? 0 : 1) - (b.tipo === 'entity' ? 0 : 1));
  // una classe nominata si cerca ovunque, anche fra materiali e quantità; senza classe valgono solo gli oggetti
  let ids = ordine[0].tipo === 'entity' ? [...M.m.categorie.keys()] : M.oggetti;
  for (const f of ordine) {
    if (f.tipo !== 'entity' || f.predefinedType) M.prepara(ids);
    ids = ids.filter((id) => CONTROLLI[f.tipo](M, id, f).ok);
  }
  return ids.sort((a, b) => a - b);
}

/**
 * @param {ModelloFrammenti[]} aperti modelli nell'ordine di parametri.versioni
 * @param {{titolo:string, specifiche:object[]}} ids forma di common/bim/ids.py
 * @param {{versioni?:string[], file?:string, massimo?:number}} parametri
 * @param {{conservate:Set<string>, esistenti:Set<string>}} classi quelle che la conversione conserva e quelle dell'IFC
 * @returns {{riepilogo: RiepilogoIds, esiti: EsitoIds[]}} la forma di bim/src/web/tipi.ts
 */
export function eseguiIds(aperti, ids, parametri = {}, classi) {
  const inizio = performance.now();
  if (!Array.isArray(ids?.specifiche) || !ids.specifiche.length) throw new ErroreServizio(422, 'L’IDS non ha specifiche');
  const versioni = parametri.versioni ?? aperti.map((_, i) => String(i));
  if (!Array.isArray(versioni) || versioni.length !== aperti.length) throw new ErroreServizio(422, '«versioni» deve avere un nome per ogni modello');
  const massimo = Math.min(Number(parametri.massimo) || MASSIMO_ESITI, MASSIMO_ESITI);
  const modelli = aperti.map((m) => new Modello(m));
  const specifiche = []; const esiti = []; const falliti = new Set();
  let troncato = false;

  for (const [indice, s] of ids.specifiche.entries()) {
    const r = { nome: s.nome, descrizione: s.descrizione || s.istruzioni || '', requisiti: s.requisiti ?? '', esito: 'non_eseguita', applicabili: 0, superati: 0, falliti: 0 };
    specifiche.push(r);
    if (s.problemi?.length) { r.nota = `Non eseguita: ${s.problemi.join('; ')}.`; continue; }
    const adatti = [...modelli.entries()].filter(([, M]) => !M.schema || !s.versioni_ifc?.length || s.versioni_ifc.some((v) => schemaUguale(v, M.schema)));
    if (!adatti.length) { r.nota = `Vale per ${s.versioni_ifc.join(', ')}: i modelli aperti hanno uno schema diverso.`; continue; }
    const note = [];
    if (adatti.length < modelli.length) note.push(`${modelli.length - adatti.length === 1 ? 'Un modello ha' : `${modelli.length - adatti.length} modelli hanno`} uno schema diverso e non ${modelli.length - adatti.length === 1 ? 'è stato controllato' : 'sono stati controllati'}.`);
    const nonValutati = new Set();
    try {
      for (const f of s.applicabilita) controllabile(f, true, classi);
      const vietata = s.obbligo === 'prohibited';
      const condizioni = vietata ? [] : s.condizioni.filter((f) => {
        try { controllabile(f, false, classi); return true; } catch (e) { if (!(e instanceof NonValutabile)) throw e; nonValutati.add(e.message); return false; }
      });
      for (const [n, M] of adatti) {
        const trovati = applicabili(M, s.applicabilita);
        r.applicabili += trovati.length;
        if (!condizioni.length) continue;
        M.prepara(trovati);
        for (const id of trovati) {
          const motivi = [];
          for (const f of condizioni) {
            try { const m = requisito(M, id, f); if (m) motivi.push(m); } catch (e) { if (!(e instanceof NonValutabile)) throw e; nonValutati.add(e.message); }
          }
          if (!motivi.length) continue;
          r.falliti++;
          falliti.add(`${n}/${id}`);
          if (esiti.length >= massimo) { troncato = true; continue; }
          const chi = M.scheda(id);
          esiti.push({ chiave: `s${indice}.${chi.guid || id}`, specifica: s.nome, versione: versioni[n], id, ...chi, superato: false, motivi, motivo: motivi.join('; ') });
        }
      }
      r.superati = vietata ? 0 : r.applicabili - r.falliti;
      if (r.falliti) r.esito = 'non_superata';
      else if (vietata && r.applicabili) { r.esito = 'non_superata'; note.push('Sono presenti elementi che la specifica vieta.'); }
      else if (s.obbligo === 'required' && !r.applicabili) { r.esito = 'non_superata'; note.push('La specifica richiede almeno un elemento, ma nel modello non ce n\'è.'); }
      else if (!r.applicabili && !nonValutati.size) r.esito = vietata ? 'superata' : 'non_applicabile';
      else if (!r.applicabili) r.esito = 'non_applicabile';
      else if (!nonValutati.size) r.esito = 'superata';
      else r.superati = 0; // non si può dire
      if (nonValutati.size && r.applicabili) note.push(`${r.falliti ? 'Una parte dei requisiti non si è potuta controllare' : 'Non eseguita'}: ${[...nonValutati].join('; ')}.`);
    } catch (e) {
      if (!(e instanceof NonValutabile)) throw e;
      Object.assign(r, { esito: 'non_eseguita', applicabili: 0, superati: 0, falliti: 0 });
      note.push(`Non eseguita: ${e.message}.`);
    }
    if (note.length) r.nota = note.join(' ');
  }
  const conta = (x) => specifiche.filter((s) => s.esito === x).length;
  return {
    riepilogo: {
      file: parametri.file ?? '', titolo: ids.titolo || parametri.file || '', versioni, specifiche, superate: conta('superata'), non_superate: conta('non_superata'),
      non_eseguite: conta('non_eseguita'), elementi_falliti: falliti.size, ...(troncato ? { troncato: true } : {}), secondi: Math.round(performance.now() - inizio) / 1000,
    },
    esiti,
  };
}
