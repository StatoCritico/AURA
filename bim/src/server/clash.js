// Clash detection sulle geometrie dei Fragments: rigido, a distanza, duplicati; anche solo su elementi o coppie già scelti.
import { createHash } from 'node:crypto';
import { ErroreServizio } from './errori.js';
import { cercaPiano, misuraGeometria } from './indice.js';
import { AlberoScatole, comune } from './scatole.js';
import { Solido, compenetrazione, distanza, scostamento } from './solidi.js';

const TIPI = ['rigido', 'distanza', 'duplicati'];
/** Classi senza materia: entrano nel controllo solo se il filtro le nomina. */
const SENZA_MATERIA = new Set(['ifcspace', 'ifcopeningelement', 'ifcopeningstandardcase', 'ifcvirtualelement',
  'ifcspatialzone', 'ifcvoidingfeature', 'ifcexternalspatialelement']);
const TRIANGOLI_IN_MEMORIA = 2_000_000;

const numero = (v, predefinito, min, max, nome) => {
  if (v === undefined || v === null || v === '') return predefinito;
  const n = Number(v);
  if (!Number.isFinite(n) || n < min || n > max) throw new ErroreServizio(400, `Parametro ${nome} non valido`, `ammesso da ${min} a ${max}`);
  return n;
};

const elenco = (v, nome) => {
  if (v === undefined || v === null) return null;
  if (!Array.isArray(v) || v.some((x) => typeof x !== 'string')) throw new ErroreServizio(400, `Parametro ${nome} non valido`, 'serve un elenco di testi');
  return v.length ? v : null;
};

export function leggiParametri(p, quantiModelli) {
  if (!p || typeof p !== 'object' || Array.isArray(p)) throw new ErroreServizio(400, 'Parametri del clash mancanti o non validi');
  const tipo = p.tipo ?? 'rigido';
  if (!TIPI.includes(tipo)) throw new ErroreServizio(400, 'Tipo di controllo sconosciuto', `ammessi: ${TIPI.join(', ')}`);
  const gruppo = (g, nome) => {
    if (g === undefined || g === null) return null;
    const modelli = g.modelli ?? Array.from({ length: quantiModelli }, (_, i) => i);
    if (!Array.isArray(modelli) || !modelli.length || modelli.some((i) => !Number.isInteger(i) || i < 0 || i >= quantiModelli)) {
      throw new ErroreServizio(400, `Gruppo ${nome}: modelli non validi`, `ricevuti ${quantiModelli} modelli (indici da 0)`);
    }
    const f = g.filtro ?? {};
    return {
      modelli: [...new Set(modelli)].sort((x, y) => x - y),
      classi: elenco(f.classi, `gruppi.${nome}.filtro.classi`), escluse: elenco(f.classi_escluse, `gruppi.${nome}.filtro.classi_escluse`),
      guid: elenco(f.guid, `gruppi.${nome}.filtro.guid`),
    };
  };
  const a = gruppo(p.gruppi?.a ?? {}, 'a');
  const distanzaMm = numero(p.distanza_mm, 0, 0, 100000, 'distanza_mm');
  if (tipo === 'distanza' && !distanzaMm) throw new ErroreServizio(400, 'Per il controllo a distanza serve distanza_mm maggiore di zero');
  return {
    tipo, a, b: gruppo(p.gruppi?.b, 'b') ?? a,
    tolleranza: numero(p.tolleranza_mm, tipo === 'duplicati' ? 5 : 10, 0, 10000, 'tolleranza_mm') / 1000,
    distanza: distanzaMm / 1000, massimo: Math.floor(numero(p.massimo, 5000, 1, 50000, 'massimo')),
    escludiStesso: p.escludi_stesso_elemento !== false,
  };
}

/** Impronta stabile della coppia: non dipende dall'ordine né dalla versione del modello. */
export function chiaveCoppia(guidA, guidB) {
  return createHash('sha256').update([guidA, guidB].sort().join('|')).digest('hex').slice(0, 32);
}

/**
 * Elementi già scelti da chi chiama (file `elementi`, per id: i filtri per proprietà possono prenderne centinaia di migliaia):
 *   a, b      per ogni modello gli id del gruppo, o null se il modello non è nel gruppo; un gruppo assente resta ai suoi filtri
 *   cambiati  per ogni modello gli id cambiati: si provano solo le coppie con almeno uno di questi
 *   coppie    [[modello, id, modello, id], …]: si provano solo queste (l'esito dice quale con `coppia`)
 */
export function leggiSelezione(s, quantiModelli) {
  if (s === undefined || s === null) return null;
  const no = (d) => { throw new ErroreServizio(400, 'Elenco degli elementi non valido', d); };
  if (typeof s !== 'object' || Array.isArray(s)) no('serve un oggetto');
  const perModello = (v, nome) => {
    if (v === undefined || v === null) return null;
    if (!Array.isArray(v) || v.length !== quantiModelli) no(`${nome}: serve un elenco per ognuno dei ${quantiModelli} modelli`);
    return v.map((x) => {
      if (x === null) return null;
      if (!Array.isArray(x) || x.some((i) => !Number.isInteger(i))) no(`${nome}: gli id sono numeri interi`);
      return new Set(x);
    });
  };
  let coppie = null;
  if (s.coppie) {
    if (!Array.isArray(s.coppie)) no('coppie: serve un elenco');
    coppie = new Map();
    s.coppie.forEach((c, i) => {
      if (!Array.isArray(c) || c.length !== 4 || c.some((x) => !Number.isInteger(x)) || [c[0], c[2]].some((m) => m < 0 || m >= quantiModelli)) no('coppie: [modello, id, modello, id]');
      const k = chiaveCoppiaId(...c);
      if (!coppie.has(k)) coppie.set(k, []);
      coppie.get(k).push(i);
    });
  }
  const a = perModello(s.a, 'a');
  return { a, b: perModello(s.b, 'b'), cambiati: perModello(s.cambiati, 'cambiati'), coppie };
}
const chiaveCoppiaId = (m1, i1, m2, i2) => (m1 - m2 || i1 - i2) <= 0 ? `${m1}:${i1}|${m2}:${i2}` : `${m2}:${i2}|${m1}:${i1}`;

const senzaStandard = (c) => c.toLowerCase().replace(/(standardcase|elementedcase)$/, '');

function scegli(modelli, gruppo, giaScelti) {
  if (giaScelti) return giaScelti.flatMap((ids, im) => (ids ? [...ids].filter((id) => modelli[im].haGeometria(id)).sort((x, y) => x - y).map((id) => ({ modello: im, id })) : []));
  const classi = gruppo.classi && new Set(gruppo.classi.map(senzaStandard));
  const escluse = new Set((gruppo.escluse ?? []).map(senzaStandard));
  const guid = gruppo.guid && new Set(gruppo.guid);
  const scelti = [];
  for (const im of gruppo.modelli) {
    const m = modelli[im];
    for (const id of m.elementi) {
      if (!m.haGeometria(id)) continue;
      const c = senzaStandard(m.classe(id));
      if (classi ? !classi.has(c) : SENZA_MATERIA.has(c)) continue;
      if (escluse.has(c) || (guid && !guid.has(m.guid(id)))) continue;
      scelti.push({ modello: im, id });
    }
  }
  return scelti;
}

/** Vero se uno dei due è l'assieme (o l'elemento diviso in parti) che contiene l'altro. */
function stessaComposizione(m, x, y) {
  const antenati = (id) => {
    const visti = new Set([id]);
    const pila = [id];
    while (pila.length) {
      const q = pila.pop();
      for (const s of [...m.collegati(q, 'Decomposes'), ...m.collegati(q, 'Nests')]) if (!visti.has(s)) { visti.add(s); pila.push(s); }
    }
    return visti;
  };
  return antenati(x).has(y) || antenati(y).has(x);
}

/** @param {import('./adattatore.js').ModelloFrammenti[]} modelli */
export function eseguiClash(modelli, grezzi, selezione = null) {
  const inizio = performance.now();
  const par = leggiParametri(grezzi, modelli.length);
  const sel = leggiSelezione(selezione, modelli.length);
  const cambiato = (e) => Boolean(sel.cambiati[e.modello]?.has(e.id));
  const chiaveEl = (e) => `${e.modello}:${e.id}`;
  const elementi = new Map();
  const [ga, gb] = [scegli(modelli, par.a, sel?.a), scegli(modelli, par.b, sel?.b ?? (grezzi.gruppi?.b ? null : sel?.a))].map((lista) => lista.map((e) => {
    const k = chiaveEl(e);
    if (!elementi.has(k)) elementi.set(k, e);
    return elementi.get(k);
  }));

  // riquadri (e misure, per i duplicati), a blocchi: le geometrie non restano in memoria
  modelli.forEach((m, im) => {
    const ids = [...elementi.values()].filter((e) => e.modello === im).map((e) => e.id);
    for (let i = 0; i < ids.length; i += 1000) {
      for (const [id, parti] of m.geometrie(ids.slice(i, i + 1000))) {
        const g = misuraGeometria(parti);
        if (g) Object.assign(elementi.get(`${im}:${id}`), g);
      }
    }
  });
  const a = ga.filter((e) => e.box); const b = gb.filter((e) => e.box);
  const inA = new Set(a); const inB = new Set(b);

  // fase larga
  const margine = par.tipo === 'rigido' ? par.tolleranza : par.tipo === 'distanza' ? -par.distanza : -par.tolleranza - 1e-6;
  const albero = new AlberoScatole(b.map((e) => e.box));
  const minore = (x, y) => x.modello - y.modello || x.id - y.id;
  const coppie = [];
  // superfici sottili: con tolleranza zero (o quasi) un riquadro senza spessore non «sovrappone» mai → margine appena negativo
  const margineLargo = par.tipo === 'rigido' && par.tolleranza < 1e-6 ? -1e-6 : margine;
  for (const x of a) {
    for (const j of albero.cerca(x.box, margineLargo)) {
      const y = b[j];
      if (sel?.coppie && !sel.coppie.has(chiaveCoppiaId(x.modello, x.id, y.modello, y.id))) continue;
      if (sel?.cambiati && !cambiato(x) && !cambiato(y)) continue;
      if (x === y || (inA.has(y) && inB.has(x) && minore(x, y) > 0)) continue; // la coppia rovesciata c'è già
      if (par.tipo === 'duplicati') {
        if (x.box.some((v, k) => Math.abs(v - y.box[k]) > par.tolleranza + 1e-6)) continue;
      } else if (par.escludiStesso) {
        const mx = modelli[x.modello];
        const guid = mx.guid(x.id);
        if (x.modello !== y.modello ? guid && guid === modelli[y.modello].guid(y.id) : stessaComposizione(mx, x.id, y.id)) continue;
      }
      coppie.push([x, y]);
    }
  }
  coppie.sort(([x1, y1], [x2, y2]) => minore(x1, x2) || minore(y1, y2));

  // solidi con BVH, tenuti finché ci stanno (le coppie sono ordinate: il primo elemento si riusa subito)
  const origine = [Infinity, Infinity, Infinity];
  for (const e of a) for (let k = 0; k < 3; k++) origine[k] = Math.min(origine[k], Math.floor(e.box[k]));
  const pronti = new Map();
  let inMemoria = 0;
  const solidi = (e) => {
    const k = chiaveEl(e);
    let s = pronti.get(k);
    if (s) { pronti.delete(k); pronti.set(k, s); return s; }
    s = (modelli[e.modello].geometrie([e.id]).get(e.id) ?? []).map((p) => new Solido(p, origine));
    pronti.set(k, s);
    inMemoria += e.triangoli;
    for (const [vk, vs] of pronti) {
      if (inMemoria <= TRIANGOLI_IN_MEMORIA || pronti.size <= 2) break;
      if (vk === k) continue;
      pronti.delete(vk);
      for (const x of vs) { inMemoria -= x.triangoli; x.libera(); }
    }
    return s;
  };

  // fase stretta
  const grezziTrovati = [];
  let provate = 0; let incerte = 0; let troncato = false; const coppieIncerte = [];
  for (const [x, y] of coppie) {
    if (grezziTrovati.length >= par.massimo) { troncato = true; break; }
    provate++;
    let trovato = null;
    const sx = solidi(x); const sy = solidi(y);
    if (par.tipo === 'duplicati') {
      const s = scostamento(sx, sy, par.tolleranza);
      if (s !== null) trovato = { mm: s * 1000, punto: null };
    } else {
      let dubbio = false;
      for (const p of sx) {
        for (const q of sy) {
          if (par.tipo === 'rigido') {
            const c = compenetrazione(p, q, par.tolleranza);
            if (c?.incerta) dubbio = true;
            else if (c && (!trovato || -c.profondita * 1000 < trovato.mm)) trovato = { mm: -c.profondita * 1000, punto: c.punto, approssimata: c.approssimata };
          } else if (!trovato || trovato.mm > 0) {
            const d = distanza(p, q, par.distanza - 1e-5);
            if (d && (!trovato || d.distanza * 1000 < trovato.mm)) trovato = { mm: d.distanza * 1000, punto: d.punto };
          }
        }
      }
      if (!trovato && dubbio) {
        incerte++;
        coppieIncerte.push(...(sel?.coppie?.get(chiaveCoppiaId(x.modello, x.id, y.modello, y.id)) ?? []));
      }
    }
    if (trovato) grezziTrovati.push({ x, y, ...trovato });
  }

  const piani = modelli.map((m) => {
    const dati = grezziTrovati.length ? m.attributi(m.idDiCategoria('IFCBUILDINGSTOREY')) : new Map();
    const cerca = cercaPiano(m);
    return (id) => { const p = cerca(id); return p === null ? null : dati.get(p)?.Name || dati.get(p)?.LongName || `Piano ${p}`; };
  });
  const nomi = modelli.map((m, im) => m.attributi([...new Set(grezziTrovati.flatMap(({ x, y }) => [x, y]).filter((e) => e.modello === im).map((e) => e.id))]));
  const scheda = (e) => {
    const m = modelli[e.modello];
    const d = nomi[e.modello].get(e.id) ?? {};
    return { modello: e.modello, id: e.id, guid: m.guid(e.id), classe: m.classe(e.id), nome: d.Name ?? d.LongName ?? null, piano: piani[e.modello](e.id) };
  };
  const viste = new Map();
  const mm4 = (n) => Math.round(n * 1e4) / 1e4 || 0; // niente -0
  const esiti = grezziTrovati.flatMap(({ x, y, mm, punto, approssimata }) => {
    const [sa, sb] = [scheda(x), scheda(y)];
    const base = chiaveCoppia(sa.guid ?? `${x.modello}:${x.id}`, sb.guid ?? `${y.modello}:${y.id}`);
    const volte = (viste.get(base) ?? 0) + 1; // GUID ripetuti nello stesso modello: la chiave resta unica
    viste.set(base, volte);
    const box = comune(x.box, y.box);
    const centro = punto ? [punto.x + origine[0], punto.y + origine[1], punto.z + origine[2]]
      : [(box[0] + box[3]) / 2, (box[1] + box[4]) / 2, (box[2] + box[5]) / 2];
    const quali = sel?.coppie?.get(chiaveCoppiaId(x.modello, x.id, y.modello, y.id)) ?? [undefined];
    return quali.map((coppia) => ({
      chiave: volte > 1 ? `${base}-${volte}` : base, a: sa, b: sb, tipo: par.tipo, distanza_mm: Math.round(mm * 10) / 10 || 0,
      punto: centro.map(mm4), box: box.map(mm4), ...(approssimata ? { approssimata: true } : {}),
      ...(coppia === undefined ? {} : { coppia }),
    }));
  }).sort((p, q) => p.distanza_mm - q.distanza_mm || (p.chiave < q.chiave ? -1 : p.chiave > q.chiave ? 1 : 0));

  const avvisi = [];
  const cambiati = sel?.cambiati ? [...elementi.values()].filter((e) => e.box && cambiato(e)).length : null;
  if (cambiati === 0) avvisi.push('Nessun elemento dei due gruppi è cambiato: non c’era niente da riprovare');
  if (!a.length) avvisi.push('Il gruppo A non contiene elementi con geometria: controllo non eseguito');
  if (!b.length) avvisi.push('Il gruppo B non contiene elementi con geometria: controllo non eseguito');
  if (incerte) avvisi.push(`${incerte} coppie a contatto su superfici curve o complesse: esaminate per campioni, nessuna compenetrazione oltre la tolleranza trovata`);
  if (troncato) avvisi.push(`Elenco fermato ai primi ${par.massimo} esiti: restano coppie non provate`);
  return {
    riepilogo: {
      tipo: par.tipo, elementi_a: a.length, elementi_b: b.length, coppie_candidate: coppie.length, coppie_provate: provate,
      trovati: esiti.length, incerte, troncato, ...(cambiati === null ? {} : { elementi_cambiati: cambiati }), ...(sel?.coppie ? { coppie_incerte: coppieIncerte } : {}), secondi: Math.round(performance.now() - inizio) / 1000, avvisi,
    },
    esiti,
  };
}
