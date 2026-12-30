import * as OBC from "@thatopen/components";
import * as FRAGS from "@thatopen/fragments";
import * as THREE from "three";
import { api, ErroreApi } from "../api";
import { chiaveClasse, nomeIfc, SPENTE_ALL_APERTURA } from "../dati/classi_it";
import type { DisegnoFinestra, Finestra, Soggetto, Vec3 } from "../dati/foglio";
import { coloriLente, leggiLente, nascostiLente, preparaLente } from "../dati/lenti";
import { type Insieme, Modello } from "../dati/modello";
import { fasciaY, riquadroDi, type Semispazio, senzaDoppioni, tagliaTriangoli } from "../dati/ritaglio";
import { Scena } from "../dati/scena";
import type { Riquadro, VersioneAperta } from "../tipi";
import { type Motore, ripulisci, urlFrammenti } from "./motore";

export type Avanzamento = (testo: string, quota?: number) => void;

/** Da dove si guarda, in coordinate dell'IFC (Z in alto). Disegno: x = destra, y = in basso. */
interface Vista {
  origine: THREE.Vector3;
  destra: THREE.Vector3;
  su: THREE.Vector3;
  /** dal modello verso chi guarda */
  verso: THREE.Vector3;
  /** il piano per l'origine taglia il modello e si disegna con la penna della sezione */
  taglia: boolean;
  /** metri che si vedono dietro il piano */
  fondo: number;
  /** quote fra cui si tiene il disegno */
  altezza: [number, number] | null;
  /** altri piani (assonometria): resta il lato della normale */
  piani: THREE.Plane[];
}
/** Un modello da cui si può disegnare: quello aperto nel 3D o uno aperto apposta e poi richiuso. */
interface Sorgente {
  modello: Modello;
  frag: FRAGS.FragmentsModel;
  /** dalle coordinate del modello a quelle dell'IFC, Z in alto */
  aIfc: THREE.Matrix4;
}
interface Pezzo {
  mesh: THREE.Mesh;
  /** colore della lente, poi «|taglio» se il pezzo è stato tagliato, «|tappo» se è la faccia del taglio */
  gruppo: string;
  box: THREE.Box3;
}

const Z_IN_ALTO = new THREE.Matrix4().set(1, 0, 0, 0, 0, 0, -1, 0, 0, 1, 0, 0, 0, 0, 0, 1);
const ATTESA_CHIUSURA = 20_000;
/** modelli tenuti aperti fuori schermo oltre a quelli della finestra in corso */
const RISERVA = 2;
const MASSIMO_CACHE = 48 * 1024 * 1024;
/** i tappi del taglio stanno un decimo di millimetro dietro il piano: non nascondono il contorno */
const SCARTO = 1e-4;

export const interrotto = (e: unknown): boolean => e instanceof DOMException && e.name === "AbortError";
const controlla = (s?: AbortSignal): void => {
  if (s?.aborted) throw new DOMException("Disegno annullato.", "AbortError");
};
/** Un giro al browser senza `requestAnimationFrame`, che si ferma quando la pagina non è in vista. */
const respiro = (): Promise<void> => new Promise((f) => {
  const c = new MessageChannel();
  c.port1.onmessage = () => {
    c.port1.close();
    f();
  };
  c.port2.postMessage(0);
});

let attive: Finestre | null = null;
/** Disegno di una finestra ricavato dal modello; vale anche fuori schermo e per versioni non aperte nel 3D. */
export function calcola(f: Finestra, avanzamento?: Avanzamento, segnale?: AbortSignal): Promise<DisegnoFinestra> {
  if (!attive) return Promise.reject(new Error("Il visualizzatore non è ancora pronto."));
  return attive.calcola(f, avanzamento, segnale);
}
/** Chiude i modelli aperti fuori schermo e vuota la memoria dei disegni. */
export const libera = async (): Promise<void> => attive?.libera();

/** Ciò che cambia il disegno: posizione, misure, scala, titolo e quote non contano. */
export function chiaveDisegno(f: Finestra): string {
  return JSON.stringify([f.soggetto, [...f.versioni].sort(), [...f.classi_spente].sort(), [...(f.classi_accese ?? [])].sort(), f.lente]);
}

export class Finestre {
  #fuori = new Map<string, Sorgente>();
  #officina: FRAGS.FragmentsModels | null = null;
  #coda: Promise<unknown> = Promise.resolve();
  #cache = new Map<string, { nascoste: boolean; disegno: DisegnoFinestra; byte: number }>();
  #chiudi: ReturnType<typeof setTimeout> | undefined;

  constructor(private readonly motore: Motore, private readonly scena: Scena, private readonly versioni: () => VersioneAperta[]) {
    attive = this;
  }

  /** Il disegno se c'è già, senza calcolare. */
  pronto(f: Finestra): DisegnoFinestra | null {
    const c = this.#cache.get(chiaveDisegno(f));
    return c && (c.nascoste || !f.nascoste) ? c.disegno : null;
  }
  /** I disegni si fanno uno per volta: la libreria e la memoria reggono male più proiezioni insieme. */
  calcola(f: Finestra, avanzamento?: Avanzamento, segnale?: AbortSignal): Promise<DisegnoFinestra> {
    return this.#inCoda(async () => {
      controlla(segnale);
      const chiave = chiaveDisegno(f);
      const gia = this.pronto(f);
      if (gia) {
        const c = this.#cache.get(chiave)!;
        this.#cache.delete(chiave); // in fondo: è l'ultimo usato
        this.#cache.set(chiave, c);
        return gia;
      }
      const d = await this.#disegna(f, avanzamento, segnale);
      const byte = [d.sezione, d.proiezione, d.nascoste, ...(d.colorati?.values() ?? [])].reduce((n, x) => n + x.byteLength, 0);
      this.#cache.delete(chiave);
      this.#cache.set(chiave, { nascoste: f.nascoste, disegno: d, byte });
      let tutto = 0;
      for (const c of this.#cache.values()) tutto += c.byte;
      for (const [k, c] of this.#cache) {
        if (tutto <= MASSIMO_CACHE || k === chiave) break;
        this.#cache.delete(k);
        tutto -= c.byte;
      }
      return d;
    });
  }
  /** Modelli delle versioni (aprendo quelli che mancano): piani, classi, elementi. */
  modelli(versioni: string[], avanzamento?: Avanzamento, segnale?: AbortSignal): Promise<Modello[]> {
    return this.#inCoda(async () => (await this.#sorgenti(versioni, avanzamento, segnale)).map((s) => s.modello));
  }
  /** Le lenti sono cambiate: i disegni colorati si rifanno. */
  dimenticaLenti(): void {
    for (const k of [...this.#cache.keys()]) if (!k.endsWith(",null]")) this.#cache.delete(k);
  }
  async libera(): Promise<void> {
    await this.#inCoda(async () => {
      this.#cache.clear();
      await this.#svuota();
    });
  }
  /** Per le prove: che cosa è rimasto in memoria. */
  get peso(): { modelli: number; disegni: number } {
    return { modelli: this.#fuori.size, disegni: this.#cache.size };
  }

  #inCoda<T>(f: () => Promise<T>): Promise<T> {
    clearTimeout(this.#chiudi);
    const p = this.#coda.then(f);
    this.#coda = p.catch(() => undefined).then(() => {
      clearTimeout(this.#chiudi);
      if (this.#fuori.size) this.#chiudi = setTimeout(() => void this.#inCoda(() => this.#svuota()), ATTESA_CHIUSURA);
    });
    return p;
  }
  async #svuota(): Promise<void> {
    const o = this.#officina;
    this.#officina = null;
    this.#fuori.clear();
    await o?.dispose();
  }

  // ---- modelli --------------------------------------------------------------------------------
  async #sorgenti(versioni: string[], avanzamento?: Avanzamento, segnale?: AbortSignal): Promise<Sorgente[]> {
    const r: Sorgente[] = [];
    const servono = new Set(versioni);
    for (const id of servono) {
      controlla(segnale);
      const aperto = this.scena.modelli.get(id);
      const frag = this.motore.frammenti.list.get(id);
      if (aperto && frag) {
        frag.object.updateWorldMatrix(true, false);
        const aIfc = Z_IN_ALTO.clone().multiply(this.motore.frammenti.baseCoordinationMatrix.clone().invert())
          .multiply(frag.object.matrixWorld);
        r.push({ modello: aperto, frag, aIfc });
        continue;
      }
      const s = this.#fuori.get(id) ?? (await this.#apri(id, avanzamento, segnale));
      this.#fuori.delete(id);
      this.#fuori.set(id, s);
      r.push(s);
    }
    const altri = [...this.#fuori.keys()].filter((id) => !servono.has(id));
    while (altri.length > RISERVA) {
      const id = altri.shift()!;
      this.#fuori.delete(id);
      await this.#officina?.disposeModel(id);
    }
    return r;
  }
  async #apri(id: string, avanzamento?: Avanzamento, segnale?: AbortSignal): Promise<Sorgente> {
    avanzamento?.("Apro il modello…");
    const stop = segnale ?? new AbortController().signal;
    const [dati, indice] = await Promise.all([
      api.frag(id, (l, t) => avanzamento?.("Apro il modello…", t ? l / t : undefined), stop), api.indice(id, stop),
    ]).catch((e) => {
      controlla(segnale);
      throw e;
    });
    // un'istanza a parte: il 3D, la sua origine e la sua memoria non cambiano
    if (!this.#officina) {
      this.#officina = new FRAGS.FragmentsModels(urlFrammenti(), { maxWorkers: 2 });
      this.#officina.settings.autoCoordinate = false;
    }
    const frag = await this.#officina.load(dati, { modelId: id, camera: new THREE.OrthographicCamera() });
    const [geometria, albero, coordina] = await Promise.all([
      frag.getItemsIdsWithGeometry(), frag.getSpatialStructure().catch(() => null), frag.getCoordinationMatrix(),
    ]);
    const noti = new Set(indice.elementi.map((e) => e.id));
    const mancano = geometria.filter((x) => !noti.has(x));
    const classi = new Map<number, string>();
    if (mancano.length) {
      for (const [classe, ids] of Object.entries(await frag.getItemsOfCategories([/.*/]))) for (const x of ids) classi.set(x, classe);
    }
    const v = this.versioni().find((x) => x.id === id) ?? { id, titolo: "" };
    return {
      modello: new Modello(v, indice, albero ? ripulisci(albero) : null, geometria,
        mancano.map((x) => ({ id: x, guid: "", classe: nomeIfc(classi.get(x) ?? "") }))),
      frag, aIfc: Z_IN_ALTO.clone().multiply(coordina.clone().invert()),
    };
  }

  // ---- disegno --------------------------------------------------------------------------------
  async #disegna(f: Finestra, avanzamento?: Avanzamento, segnale?: AbortSignal): Promise<DisegnoFinestra> {
    if (f.soggetto.tipo === "vuota") {
      return { sezione: new Float32Array(), proiezione: new Float32Array(), nascoste: new Float32Array(), riquadro: [0, 0, 1, 1] };
    }
    if (!f.versioni.length) throw new Error("La finestra non ha modelli: sceglili nelle sue proprietà.");
    const sorgenti = await this.#sorgenti(f.versioni, avanzamento, segnale);
    const v = vistaDi(f.soggetto, riquadroModelli(sorgenti.map((s) => s.modello)));
    const inDisegno = new THREE.Matrix4().makeBasis(v.destra, v.verso, v.su.clone().negate()).transpose()
      .multiply(new THREE.Matrix4().makeTranslation(-v.origine.x, -v.origine.y, -v.origine.z));
    const colori = f.lente ? await this.#colori(f.lente, sorgenti) : null;
    const spente = new Set(f.classi_spente.map(chiaveClasse));
    const accese = new Set((f.classi_accese ?? []).map(chiaveClasse));
    for (const c of SPENTE_ALL_APERTURA) if (!accese.has(c)) spente.add(c);

    // i piani nelle coordinate del disegno (x destra, y verso chi guarda, z in basso)
    const piani: Semispazio[] = v.piani.map((p) => {
      const q = p.clone().applyMatrix4(inDisegno);
      return { n: q.normal.toArray(), c: q.constant };
    });
    const principale: Semispazio | null = v.taglia ? { n: [0, -1, 0], c: 0 } : null;
    if (principale) piani.push(principale);

    const pezzi: Pezzo[] = [];
    const tagliati = new Map<string, number[]>();
    const materiale = new THREE.MeshBasicMaterial({ side: THREE.DoubleSide });
    const forme = new Set<THREE.BufferGeometry>();
    let trovati = 0;
    try {
      for (const s of sorgenti) {
        const colore = colori?.get(s.modello.id);
        const ids = visibili(s.modello, spente).filter((id) => colore?.get(id) !== NASCOSTO);
        trovati += ids.length;
        if (!ids.length) continue;
        const m = inDisegno.clone().multiply(s.aIfc);
        avanzamento?.("Leggo la geometria…");
        // a gruppi: la memoria di picco resta bassa e si può annullare in fretta
        for (let i = 0; i < ids.length; i += 2000) {
          controlla(segnale);
          const dati = await s.frag.getItemsGeometry(ids.slice(i, i + 2000));
          raccogli(dati, m, piani, v.fondo, (id) => colore?.get(id) ?? "", materiale, pezzi);
        }
        for (const p of piani) {
          await this.#tappi(s, ids, m, p, piani, p === principale ? { colore, tagliati } : null, materiale, pezzi, segnale);
        }
      }
      for (const p of pezzi) forme.add(p.mesh.geometry);
      if (!trovati) throw new Error("Nessun elemento da disegnare: tutte le classi sono spente.");

      let inVista = pezzi;
      if (!f.nascoste && pezzi.length > 400) {
        const visti = this.#inVista(pezzi);
        inVista = pezzi.filter((_p, i) => visti.has(i));
      }
      const { vis, dietro } = await this.#proietta(inVista, f.nascoste, avanzamento, segnale);
      const { altezza } = v;
      const pulisci = (x: number[] | undefined) => {
        const s = senzaDoppioni(x ?? []);
        return altezza ? fasciaY(s, -altezza[1], -altezza[0]) : s;
      };
      const d: DisegnoFinestra = {
        sezione: pulisci(tagliati.get("")), proiezione: pulisci(vis.get("")), nascoste: pulisci(dietro), riquadro: [0, 0, 1, 1],
        origine: v.origine.toArray() as Vec3,
      };
      if (colori) {
        d.colorati = new Map();
        d.colorati_sezione = new Map();
        for (const c of new Set([...vis.keys(), ...tagliati.keys()])) {
          if (!c) continue;
          d.colorati.set(c, pulisci((vis.get(c) ?? []).concat(tagliati.get(c) ?? [])));
          const t = pulisci(tagliati.get(c));
          if (t.length) d.colorati_sezione.set(c, t);
        }
      }
      const q = riquadroDi(d.sezione, d.proiezione, ...(d.colorati?.values() ?? []));
      if (!q) throw new Error("Qui non c'è nulla da disegnare: controlla la quota o la posizione del taglio.");
      d.riquadro = q;
      return d;
    } finally {
      for (const g of forme) g.dispose();
      materiale.dispose();
    }
  }

  /** Facce piene del taglio: nascondono l'interno degli elementi tagliati. Il contorno del piano principale va in `tagliati`. */
  async #tappi(s: Sorgente, ids: number[], m: THREE.Matrix4, p: Semispazio, piani: Semispazio[],
    contorno: { colore: Map<number, string> | undefined; tagliati: Map<string, number[]> } | null,
    materiale: THREE.Material, pezzi: Pezzo[], segnale?: AbortSignal): Promise<void> {
    const piano = new THREE.Plane(new THREE.Vector3(...p.n), p.c).applyMatrix4(m.clone().invert());
    const gruppi = new Map<string, number[]>();
    if (contorno?.colore?.size) {
      for (const id of ids) {
        const c = contorno.colore.get(id) ?? "";
        const g = gruppi.get(c);
        if (g) g.push(id);
        else gruppi.set(c, [id]);
      }
    } else gruppi.set("", ids);
    for (const [c, scelti] of gruppi) {
      controlla(segnale);
      const x = await s.frag.getSection(piano.clone(), scelti);
      const usati = Math.min(x.buffer.length, x.index * 3);
      if (usati < 6) continue;
      const v = new THREE.Vector3();
      const punti = new Float64Array(usati);
      for (let i = 0; i < usati; i += 3) punti.set(v.set(x.buffer[i], x.buffer[i + 1], x.buffer[i + 2]).applyMatrix4(m).toArray(), i);
      if (contorno) {
        const l = contorno.tagliati.get(c) ?? [];
        for (let i = 0; i + 5 < usati; i += 6) l.push(punti[i], punti[i + 2], punti[i + 3], punti[i + 5]);
        contorno.tagliati.set(c, l);
      }
      let t: number[] = [];
      for (const i of x.fillsIndices) for (let j = 0; j < 3; j++) t.push((punti[i * 3 + j] ?? 0) + p.n[j] * SCARTO);
      for (const q of piani) if (q !== p) t = tagliaTriangoli(t, q);
      if (t.length) pezzi.push(pezzo(t, materiale, "|tappo"));
    }
  }

  /** Quali pezzi hanno almeno un punto in vista: gli altri non si proiettano. Un disegno solo, con la scheda grafica. */
  #inVista(pezzi: Pezzo[]): Set<number> {
    const visti = new Set<number>();
    const b = new THREE.Box3();
    for (const p of pezzi) b.union(p.box);
    const m = b.getSize(new THREE.Vector3());
    const r = this.motore.mondo.renderer!.three;
    const passo = Math.max(m.x, m.z, 0.01) / Math.min(4096, r.capabilities.maxTextureSize);
    const l = Math.max(1, Math.ceil(m.x / passo)), a = Math.max(1, Math.ceil(m.z / passo));
    const tela = new THREE.WebGLRenderTarget(l, a);
    const camera = new THREE.OrthographicCamera(-m.x / 2, m.x / 2, m.z / 2, -m.z / 2, 0, m.y + 2);
    camera.position.set((b.min.x + b.max.x) / 2, b.max.y + 1, (b.min.z + b.max.z) / 2);
    camera.rotation.x = -Math.PI / 2;
    const scena = new THREE.Scene();
    const materiali = pezzi.map((p, i) => {
      const s = new THREE.ShaderMaterial({
        side: THREE.DoubleSide, blending: THREE.NoBlending,
        uniforms: { id: { value: new THREE.Vector3((i & 255) / 255, ((i >> 8) & 255) / 255, ((i >> 16) & 255) / 255) } },
        vertexShader: "void main(){gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}",
        fragmentShader: "uniform vec3 id;void main(){gl_FragColor=vec4(id,1.);}",
      });
      const o = new THREE.Mesh(p.mesh.geometry, s);
      o.matrixAutoUpdate = false;
      o.matrix.copy(p.mesh.matrixWorld);
      o.frustumCulled = false;
      scena.add(o);
      // i pezzi sottili come un punto si perderebbero nel disegno: si tengono sempre
      if (Math.min(p.box.max.x - p.box.min.x, p.box.max.z - p.box.min.z) < 2 * passo) visti.add(i);
      return s;
    });
    const prima = { tela: r.getRenderTarget(), colore: r.getClearColor(new THREE.Color()), alfa: r.getClearAlpha(), auto: r.autoClear };
    const letti = new Uint8Array(l * a * 4);
    try {
      r.autoClear = true;
      r.setRenderTarget(tela);
      r.setClearColor(0, 0);
      r.render(scena, camera);
      r.readRenderTargetPixels(tela, 0, 0, l, a, letti);
    } finally {
      r.setRenderTarget(prima.tela);
      r.setClearColor(prima.colore, prima.alfa);
      r.autoClear = prima.auto;
      for (const x of materiali) x.dispose();
      tela.dispose();
    }
    let disegnato = false;
    for (let i = 0; i < letti.length; i += 4) {
      if (!letti[i + 3]) continue;
      disegnato = true;
      visti.add(letti[i] | (letti[i + 1] << 8) | (letti[i + 2] << 16));
    }
    // se la scheda non ha disegnato niente si proietta tutto: più lento ma giusto
    return disegnato ? visti : new Set(pezzi.keys());
  }

  async #proietta(pezzi: Pezzo[], nascoste: boolean, avanzamento?: Avanzamento, segnale?: AbortSignal,
  ): Promise<{ vis: Map<string, number[]>; dietro: number[] }> {
    const generatore = this.motore.componenti.get(OBC.EdgeProjector).generator as Generatore;
    const gruppo = new THREE.Group();
    const di = new Map<THREE.Object3D, string>();
    for (const p of pezzi) {
      gruppo.add(p.mesh);
      di.set(p.mesh, p.gruppo);
    }
    const prima = { angolo: generatore.angleThreshold, gpu: generatore.useWebGPU, intersezioni: generatore.includeIntersectionEdges };
    let r: Raccolta;
    try {
      generatore.angleThreshold = 40;
      generatore.useWebGPU = false; // senza scheda adatta ripiega su WebGL2 e sbaglia senza dirlo
      generatore.includeIntersectionEdges = false;
      const lavoro = generatore.generate(gruppo, {
        groupFn: (m) => di.get(m) ?? "",
        onProgress: (_t, q) => avanzamento?.("Proiezione degli spigoli…", q),
      });
      let x = lavoro.next();
      while (!x.done) {
        await respiro();
        controlla(segnale);
        x = lavoro.next();
      }
      r = x.value;
    } finally {
      generatore.angleThreshold = prima.angolo;
      generatore.useWebGPU = prima.gpu;
      generatore.includeIntersectionEdges = prima.intersezioni;
      gruppo.clear();
    }
    const nomi = new Map(Object.entries(r.getGroupKeys()).map(([k, i]) => [Number(i), k.split("|")]));
    const vis = new Map<string, number[]>();
    const dietro: number[] = [];
    const leggi = (linee: Float32Array[], gruppi: number[], dove: (c: string) => number[]) => {
      linee.forEach((l, i) => {
        const [c, modo] = nomi.get(gruppi[i]) ?? [""];
        if (modo === "tappo") return;
        // il contorno del taglio c'è già, con la penna della sezione
        if (modo === "taglio" && l[1] > -SCARTO && l[4] > -SCARTO && Math.abs(l[1]) < SCARTO && Math.abs(l[4]) < SCARTO) return;
        dove(c).push(l[0], l[2], l[3], l[5]);
      });
    };
    leggi(r.visibleEdges, r.visibleGroupIndices, (c) => {
      let x = vis.get(c);
      if (!x) vis.set(c, (x = []));
      return x;
    });
    if (nascoste) leggi(r.hiddenEdges, r.hiddenGroupIndices, () => dietro);
    return { vis, dietro };
  }

  // ---- lenti ----------------------------------------------------------------------------------
  /** Colore di ogni elemento secondo la lente (dati/lenti.ts). */
  async #colori(lente: string, sorgenti: Sorgente[]): Promise<Map<string, Map<number, string>>> {
    const niente = async () => undefined;
    const finta = new Scena({ mostra: niente, stile: niente, ridisegna: niente });
    for (const s of sorgenti) finta.aggiungiModello(s.modello);
    // anche le lenti pronte; quella di un collega non condivisa risponde 404
    const dati = await leggiLente(finta, lente).catch((e) => {
      if (e instanceof ErroreApi && e.stato === 404) throw new Error("La lente di questa finestra non c'è più o non è condivisa: scegline un'altra.");
      throw e;
    });
    await preparaLente(finta, dati);
    const r = new Map<string, Map<number, string>>();
    const metti = (insieme: Insieme, colore: string | null) => {
      for (const [id, x] of insieme) {
        const m = finta.modelli.get(id);
        if (!m) continue;
        let c = r.get(id);
        if (!c) r.set(id, (c = new Map()));
        for (const i of m.disegnabili(x)) c.set(m.elementi[i].id, colore ?? NASCOSTO);
      }
    };
    for (const [colore, insieme] of coloriLente(finta, dati)) metti(insieme, colore.toLowerCase());
    metti(nascostiLente(finta, dati), null);
    return r;
  }
}
const NASCOSTO = "nascosto";

/** Le parti del generatore della libreria che si usano qui. */
interface Raccolta {
  visibleEdges: Float32Array[];
  hiddenEdges: Float32Array[];
  visibleGroupIndices: number[];
  hiddenGroupIndices: number[];
  getGroupKeys(): Record<string, number>;
}
interface Generatore {
  angleThreshold: number;
  useWebGPU: boolean;
  includeIntersectionEdges: boolean;
  generate(g: THREE.Object3D, o: {
    groupFn: (m: THREE.Object3D) => string; onProgress: (testo: string, quota?: number) => void;
  }): Generator<void, Raccolta>;
}

/** Prende le geometrie che cadono nel campo visivo; quelle a cavallo di un piano si tagliano. */
function raccogli(dati: FRAGS.MeshData[][], m: THREE.Matrix4, piani: Semispazio[], fondo: number, colore: (id: number) => string,
  materiale: THREE.Material, pezzi: Pezzo[]): void {
  const forme = new Map<number, THREE.BufferGeometry>();
  for (const elemento of dati) {
    for (const g of elemento) {
      if (!g.positions || !g.indices || !g.transform) continue;
      const a = m.clone().multiply(g.transform);
      let forma = g.representationId === undefined ? undefined : forme.get(g.representationId);
      if (!forma) {
        forma = new THREE.BufferGeometry();
        forma.setAttribute("position", new THREE.BufferAttribute(new Float32Array(g.positions), 3));
        forma.setIndex(new THREE.BufferAttribute(new Uint32Array(g.indices), 1));
        forma.computeBoundingBox();
        if (g.representationId !== undefined) forme.set(g.representationId, forma);
      }
      const box = forma.boundingBox!.clone().applyMatrix4(a);
      if (box.isEmpty() || box.max.y < -fondo) continue;
      let fuori = false;
      const attraversati = piani.filter((p) => {
        const [min, max] = distanze(box, p);
        if (max <= 1e-6) fuori = true;
        return min < -1e-6;
      });
      if (fuori) continue;
      const c = g.localId === undefined ? "" : colore(g.localId);
      if (!attraversati.length) {
        const mesh = new THREE.Mesh(forma, materiale);
        mesh.applyMatrix4(a);
        // la scomposizione in posizione, giro e scala perde le deformazioni: si usa la matrice com'è
        mesh.matrixAutoUpdate = false;
        mesh.matrix.copy(a);
        mesh.updateMatrixWorld(true);
        pezzi.push({ mesh, gruppo: c, box });
        continue;
      }
      let t: number[] = [];
      const p = forma.attributes.position.array, ind = forma.index!.array, e = a.elements;
      for (let i = 0; i < ind.length; i++) {
        const k = ind[i] * 3;
        const x = p[k], y = p[k + 1], z = p[k + 2];
        t.push(e[0] * x + e[4] * y + e[8] * z + e[12], e[1] * x + e[5] * y + e[9] * z + e[13], e[2] * x + e[6] * y + e[10] * z + e[14]);
      }
      for (const q of attraversati) t = tagliaTriangoli(t, q);
      if (t.length) pezzi.push(pezzo(t, materiale, `${c}|taglio`));
    }
  }
}
function pezzo(t: number[], materiale: THREE.Material, gruppo: string): Pezzo {
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(new Float32Array(t), 3));
  g.computeBoundingBox();
  const mesh = new THREE.Mesh(g, materiale);
  mesh.updateMatrixWorld(true);
  return { mesh, gruppo, box: g.boundingBox! };
}
function distanze(b: THREE.Box3, p: Semispazio): [number, number] {
  let min = p.c, max = p.c;
  for (const [n, k] of [[p.n[0], "x"], [p.n[1], "y"], [p.n[2], "z"]] as const) {
    min += n * (n > 0 ? b.min[k] : b.max[k]);
    max += n * (n > 0 ? b.max[k] : b.min[k]);
  }
  return [min, max];
}

/** Elementi con geometria delle classi accese; spegnendo un insieme (scala, facciata) si spengono le sue parti. */
function visibili(m: Modello, spente: Set<string>): number[] {
  const r: number[] = [];
  m.elementi.forEach((e, i) => {
    if (!m.geometria[i] || spente.has(chiaveClasse(e.classe))) return;
    if (m.insiemiDi.get(i)?.some((k) => spente.has(chiaveClasse(m.elementi[k].classe)))) return;
    r.push(e.id);
  });
  return r;
}

export function riquadroModelli(modelli: Modello[]): Riquadro | null {
  const r: Riquadro = [Infinity, Infinity, Infinity, -Infinity, -Infinity, -Infinity];
  for (const m of modelli) {
    for (let i = 0; i < m.elementi.length; i++) {
      const b = m.elementi[i].box;
      if (!b || !m.geometria[i]) continue;
      for (let j = 0; j < 3; j++) {
        r[j] = Math.min(r[j], b[j]);
        r[j + 3] = Math.max(r[j + 3], b[j + 3]);
      }
    }
  }
  return Number.isFinite(r[0]) ? r : null;
}

function vistaDi(s: Exclude<Soggetto, { tipo: "vuota" }>, b: Riquadro | null): Vista {
  // con coordinate geografiche si misura da un punto tondo vicino al modello: i numeri restano piccoli e precisi
  const tondo = (i: 0 | 1) => {
    const c = b ? (b[i] + b[i + 3]) / 2 : 0;
    return Math.abs(c) < 5000 ? 0 : Math.round(c / 1000) * 1000;
  };
  const [ox, oy] = [tondo(0), tondo(1)];
  const V = (x: number, y: number, z: number) => new THREE.Vector3(x, y, z);
  const base = { taglia: false, fondo: Infinity, altezza: null, piani: [] as THREE.Plane[] };
  switch (s.tipo) {
    case "pianta":
      return { ...base, origine: V(ox, oy, s.quota + s.taglio), destra: V(1, 0, 0), su: V(0, 1, 0), verso: V(0, 0, 1),
        taglia: true, fondo: Math.max(0.01, s.profondita) };
    case "prospetto": {
      const verso = { fronte: V(0, -1, 0), retro: V(0, 1, 0), sinistra: V(-1, 0, 0), destra: V(1, 0, 0) }[s.lato];
      return { ...base, origine: V(ox, oy, 0), destra: V(0, 0, 1).cross(verso), su: V(0, 0, 1), verso };
    }
    case "sezione": {
      const destra = V(s.a[0] - s.da[0], s.a[1] - s.da[1], 0);
      if (destra.length() < 0.01) throw new Error("La linea della sezione è troppo corta.");
      destra.normalize();
      return { ...base, origine: V(s.da[0], s.da[1], 0), destra, su: V(0, 0, 1), verso: destra.clone().cross(V(0, 0, 1)),
        taglia: true, fondo: Math.max(0.01, s.profondita), altezza: s.altezza };
    }
    default: {
      const verso = V(...s.direzione).normalize().negate();
      const destra = V(0, 0, 1).cross(verso);
      if (destra.length() < 1e-6) destra.set(1, 0, 0);
      destra.normalize();
      return { ...base, origine: V(ox, oy, 0), destra, su: verso.clone().cross(destra).normalize(), verso,
        piani: s.sezioni.filter((x) => x.attiva).map((x) =>
          new THREE.Plane().setFromNormalAndCoplanarPoint(V(...x.normale).normalize(), V(...x.punto))) };
    }
  }
}
