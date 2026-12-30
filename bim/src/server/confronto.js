// Confronto fra due versioni dello stesso modello, dai due indici.
import { ErroreServizio } from './errori.js';

const CAMPI = ['classe', 'tipo', 'tipo_predefinito', 'nome', 'nome_lungo', 'descrizione', 'codice'];
const SPOSTAMENTO = 1e-3; // un millimetro

const uguali = (a, b) => {
  if (a === b) return true;
  if (typeof a === 'number' && typeof b === 'number') return Math.abs(a - b) <= 1e-9 * Math.max(1, Math.abs(a), Math.abs(b));
  if (a && b && typeof a === 'object' && typeof b === 'object') {
    const ka = Object.keys(a); const kb = Object.keys(b);
    return Array.isArray(a) === Array.isArray(b) && ka.length === kb.length && ka.every((k) => Object.hasOwn(b, k) && uguali(a[k], b[k]));
  }
  return (a ?? null) === (b ?? null);
};

function modifiche(p, d, pianiP, pianiD) {
  const fuori = [];
  const nota = (campo, prima, dopo) => { if (!uguali(prima ?? null, dopo ?? null)) fuori.push({ campo, prima: prima ?? null, dopo: dopo ?? null }); };
  for (const c of CAMPI) nota(c, p[c], d[c]);
  // gli id dei piani cambiano da un'esportazione all'altra: conta il nome
  nota('piano', pianiP.get(p.piano)?.nome, pianiD.get(d.piano)?.nome);
  nota('materiali', [...(p.materiali ?? [])].sort(), [...(d.materiali ?? [])].sort());
  nota('classificazioni', p.classificazioni ?? [], d.classificazioni ?? []);
  const insiemi = new Set([...Object.keys(p.pset ?? {}), ...Object.keys(d.pset ?? {})]);
  for (const s of [...insiemi].sort()) {
    const a = p.pset?.[s] ?? {}; const b = d.pset?.[s] ?? {};
    for (const k of [...new Set([...Object.keys(a), ...Object.keys(b)])].sort()) nota(`pset.${s}.${k}`, a[k], b[k]);
  }
  const q = new Set([...Object.keys(p.quantita ?? {}), ...Object.keys(d.quantita ?? {})]);
  for (const k of [...q].sort()) nota(`quantita.${k}`, p.quantita?.[k], d.quantita?.[k]);
  if (Boolean(p.box) !== Boolean(d.box) || p.box?.some((v, i) => Math.abs(v - d.box[i]) > SPOSTAMENTO)) fuori.push({ campo: 'box', prima: p.box ?? null, dopo: d.box ?? null });
  const giaVista = () => fuori.some((x) => x.campo === 'box' || x.campo.startsWith('geometria.'));
  for (const k of ['volume', 'area']) {
    // stessa scatola ma forma diversa (un foro in più): si vede da volume e area della geometria
    const a = p.geometria?.[k]; const b = d.geometria?.[k];
    if (a !== undefined && b !== undefined && Math.abs(a - b) > 1e-3 * Math.max(a, b, 1e-3)) fuori.push({ campo: `geometria.${k}`, prima: a, dopo: b });
  }
  if (!giaVista() && giratoDentro(p, d)) fuori.push({ campo: 'geometria.disposizione', prima: p.geometria.centro, dopo: d.geometria.centro });
  return fuori;
}

/** Stesso box, stessa area e stesso volume, ma girato o specchiato (un controvento inclinata dall'altra parte). */
function giratoDentro(p, d) {
  const [a, b] = [p.geometria, d.geometria];
  if (!a?.momenti || !b?.momenti || !p.box || !d.box) return false;
  if (a.centro.some((v, i) => Math.abs(v - b.centro[i]) > SPOSTAMENTO)) return true;
  // spostare la superficie di un millimetro cambia i momenti di circa un millimetro per la grandezza dell'elemento
  const grande = Math.hypot(p.box[3] - p.box[0], p.box[4] - p.box[1], p.box[5] - p.box[2]);
  return a.momenti.some((v, i) => Math.abs(v - b.momenti[i]) > 2 * SPOSTAMENTO * Math.max(grande, 0.01));
}

const scheda = (e, piani) => ({ id: e.id, guid: e.guid, classe: e.classe, nome: e.nome ?? null, piano: piani.get(e.piano)?.nome ?? null });

export function confronta(prima, dopo) {
  for (const [nome, x] of [['prima', prima], ['dopo', dopo]]) {
    if (!x || !Array.isArray(x.elementi)) throw new ErroreServizio(422, `L'indice «${nome}» non è valido`, 'manca «elementi»');
  }
  const avvisi = [];
  const mappa = (x, nome) => {
    const m = new Map(); let senza = 0; let doppi = 0;
    for (const e of x.elementi) {
      if (!e.guid) senza++; else if (m.has(e.guid)) doppi++; else m.set(e.guid, e);
    }
    if (senza) avvisi.push(`${nome}: ${senza} elementi senza GUID, non confrontati`);
    if (doppi) avvisi.push(`${nome}: ${doppi} elementi con GUID ripetuto, confrontato solo il primo`);
    return m;
  };
  const [mp, md] = [mappa(prima, 'prima'), mappa(dopo, 'dopo')];
  const [pp, pd] = [prima, dopo].map((x) => new Map((x.piani ?? []).map((p) => [p.id, p])));
  const vecchi = [[mp, 'prima'], [md, 'dopo']].filter(([m]) => [...m.values()].some((e) => e.geometria && !e.geometria.momenti)).map(([, n]) => n);
  if (vecchi.length) {
    avvisi.push(`${vecchi.join(' e ')}: indice di una conversione precedente, senza la disposizione delle forme. Gli elementi girati o specchiati `
      + 'dentro lo stesso ingombro non si riconoscono: premere «Riconverti» sulla versione');
  }
  const ordine = (a, b) => (a.guid < b.guid ? -1 : a.guid > b.guid ? 1 : 0);
  const aggiunti = [...md.values()].filter((e) => !mp.has(e.guid)).map((e) => scheda(e, pd)).sort(ordine);
  const tolti = [...mp.values()].filter((e) => !md.has(e.guid)).map((e) => scheda(e, pp)).sort(ordine);
  const modificati = []; let invariati = 0;
  for (const [guid, e] of mp) {
    const f = md.get(guid);
    if (!f) continue;
    const m = modifiche(e, f, pp, pd);
    if (m.length) modificati.push({ ...scheda(f, pd), id_prima: e.id, modifiche: m }); else invariati++;
  }
  modificati.sort(ordine);
  return {
    riepilogo: { prima: mp.size, dopo: md.size, aggiunti: aggiunti.length, tolti: tolti.length, modificati: modificati.length, invariati, avvisi },
    aggiunti, tolti, modificati,
  };
}
