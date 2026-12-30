/**
 * Nuvole di punti sopra il modello. I punti arrivano a blocchi dall'API, già divisi in ottanti con i livelli di dettaglio
 * (common/bim/nuvole_prepara.py): si caricano e si disegnano solo quelli che servono all'inquadratura, entro un massimo che si
 * adatta alla macchina. Finché non se ne accende una qui non c'è niente: nessun ascoltatore, nessun oggetto nella scena.
 *
 * Non si usa il PointCloudLoader di That Open: legge il formato Potree (18 byte al punto) con un pacchetto in più (potree-core),
 * con le sue richieste di rete e senza l'allineamento e la scelta dei punti che servono qui.
 *
 * Coordinate: ogni nodo ha posizioni intere a 18 bit nel suo cubo; la matrice nodo → nuvola → IFC → scena si compone in doppia
 * precisione, così anche con coordinate geografiche alla scheda grafica arrivano solo numeri piccoli.
 */
import * as OBC from "@thatopen/components";
import * as OBF from "@thatopen/components-front";
import * as FRAGS from "@thatopen/fragments";
import * as THREE from "three";
import type { Allineamento, Terna } from "../dati/allinea";
import { daIfc, type Motore, versoIfc } from "./motore";

export interface IndiceNuvola {
  formato: number;
  origine: Terna;
  lato: number;
  passo_mm: number;
  punti: number;
  griglia: number;
  colore: boolean;
  intensita: boolean;
  /** min e max nelle coordinate del file */
  riquadro: [number, number, number, number, number, number];
  /** livello, x, y, z, primo byte, punti */
  nodi: [number, number, number, number, number, number][];
}
export interface FonteNuvole {
  indice(id: string, impronta: string): Promise<IndiceNuvola>;
  blocco(id: string, impronta: string, da: number, a: number, stop: AbortSignal): Promise<ArrayBuffer>;
}
export type ColoreNuvola = "veri" | "intensita" | "quota" | "unita";
const MODI: Record<ColoreNuvola, number> = { veri: 0, intensita: 1, quota: 2, unita: 3 };
export const TINTE = ["#e4572e", "#2e86ab", "#76b041", "#a23b72", "#f0a202"];
/** dal basso all'alto; gli stessi nella legenda del pannello */
export const SCALA_QUOTA = ["#30308f", "#1f8fd0", "#35b779", "#f4d03f", "#d7301f"];

export interface PuntoToccato {
  /** null: il punto è del modello */
  nuvola: string | null;
  scena: THREE.Vector3;
  /** coordinate del file, prima dell'allineamento */
  file: Terna | null;
}
export interface MisuraPunti {
  distanza: number;
  inPianta: number;
  dislivello: number;
  togli(): void;
}

const BYTE = 12;
const QUANTI = 2 ** 18;
const INSIEME = 5; // richieste contemporanee
const MINIMO = 100_000;

interface Nodo {
  chiave: string;
  livello: number;
  da: number;
  punti: number;
  figli: Nodo[];
  /** cubo nelle coordinate della nuvola (metri dall'origine) */
  cubo: THREE.Box3;
  oggetto: THREE.Points | null;
  usato: number;
  errori: number;
}
interface Aperta {
  id: string;
  impronta: string;
  indice: IndiceNuvola;
  radice: Nodo;
  gruppo: THREE.Group;
  materiale: THREE.ShaderMaterial;
  allineamento: Allineamento | null;
  stop: AbortController;
  visibili: Set<Nodo>;
}

const VERTICI = /* glsl */ `
attribute vec4 punto; // x, y, z, intensità
attribute vec4 tinta; // r, g, b, bit bassi della posizione
uniform float misura, passo, vista, pixel;
uniform int modo;
uniform vec3 unita;
uniform vec2 quote;
varying vec3 vColore;
#include <clipping_planes_pars_vertex>
vec3 scala(float t) {
  vec3 c[5];
  ${SCALA_QUOTA.map((c, i) => `c[${i}] = vec3(${rgb(c).join(", ")});`).join(" ")}
  t = clamp(t, 0.0, 1.0) * 4.0;
  if (t < 1.0) return mix(c[0], c[1], t);
  if (t < 2.0) return mix(c[1], c[2], t - 1.0);
  if (t < 3.0) return mix(c[2], c[3], t - 2.0);
  return mix(c[3], c[4], t - 3.0);
}
void main() {
  float r = floor(tinta.a * 255.0 + 0.5);
  vec3 q = punto.xyz * 4.0 + vec3(mod(r, 4.0), mod(floor(r / 4.0), 4.0), floor(r / 16.0));
  vec4 mvPosition = modelViewMatrix * vec4(q, 1.0);
  #include <clipping_planes_vertex>
  gl_Position = projectionMatrix * mvPosition;
  // da vicino il punto cresce fino a coprire la distanza dal successivo: le superfici restano piene
  float vicino = passo * vista * (projectionMatrix[3][3] == 1.0 ? 1.0 : 1.0 / max(0.05, -mvPosition.z));
  gl_PointSize = min(max(misura, vicino) * pixel, 48.0 * pixel);
  if (modo == 0) vColore = tinta.rgb;
  else if (modo == 1) vColore = vec3(0.08 + 0.92 * punto.w / 65535.0);
  else if (modo == 2) vColore = scala(((modelMatrix * vec4(q, 1.0)).y - quote.x) / max(0.01, quote.y - quote.x));
  else vColore = unita * (0.55 + 0.45 * dot(tinta.rgb, vec3(0.3, 0.6, 0.1)));
}`;
const FRAMMENTI = /* glsl */ `
uniform float opacita;
varying vec3 vColore;
#include <clipping_planes_pars_fragment>
void main() {
  #include <clipping_planes_fragment>
  vec2 d = gl_PointCoord - 0.5;
  if (dot(d, d) > 0.25) discard;
  // trasparenza a retino: non dipende dall'ordine dei punti
  if (opacita < 1.0) {
    vec2 p = mod(floor(gl_FragCoord.xy), 4.0);
    float a = mod(p.x, 2.0) * 2.0 + mod(p.x + p.y, 2.0);
    vec2 h = floor(p / 2.0);
    float b = h.x * 2.0 + mod(h.x + h.y, 2.0);
    if ((a * 4.0 + b + 0.5) / 16.0 > opacita) discard;
  }
  gl_FragColor = vec4(vColore, 1.0);
}`;

function rgb(c: string): string[] {
  return [1, 3, 5].map((i) => (parseInt(c.slice(i, i + 2), 16) / 255).toFixed(4));
}

export class Nuvole {
  readonly aperte = new Map<string, Aperta>();
  suCambio: (() => void) | null = null;
  readonly misure: MisuraPunti[] = [];
  aspetto = { misura: 2, opacita: 1, colore: "veri" as ColoreNuvola, davanti: false };
  /** punti a video: null = automatico */
  massimo: number | null = null;

  #auto: number;
  #coda: { a: Aperta; n: Nodo; peso: number }[] = [];
  #inCorso = new Set<Nodo>();
  #giro = 0;
  #attesa: ReturnType<typeof setTimeout> | null = null;
  #ultimo = 0;
  #disegnati = 0;
  #cade = false; // l'ultimo caricamento è fallito: si dice nel pannello
  #tempi: number[] = [];
  #ultimoQuadro = 0;
  #smonta: (() => void)[] = [];
  #segni: { togli(): void }[] = [];

  constructor(private readonly motore: Motore, private readonly fonte: FonteNuvole) {
    const potente = (navigator.hardwareConcurrency ?? 4) >= 6 && !matchMedia("(pointer: coarse)").matches;
    // senza scheda grafica (macchine virtuali, desktop remoto) disegna il processore
    const gl = motore.mondo.renderer!.three.getContext();
    const scheda = String(gl.getParameter(gl.getExtension("WEBGL_debug_renderer_info")?.UNMASKED_RENDERER_WEBGL ?? gl.RENDERER));
    this.#auto = /swiftshader|llvmpipe|basic render|software/i.test(scheda) ? 300_000 : potente ? 3_000_000 : 1_000_000;
  }

  // ---- accendi e spegni --------------------------------------------------------------------------
  async accendi(id: string, impronta: string, allineamento: Allineamento | null): Promise<void> {
    const prima = this.aperte.get(id);
    if (prima?.impronta === impronta) return this.allinea(id, allineamento);
    const indice = await this.fonte.indice(id, impronta);
    if (indice.formato !== 1) throw new Error("Il rilievo è stato preparato da una versione diversa di AURA: usare «Prepara di nuovo».");
    if (this.aperte.has(id)) this.spegni(id);
    const nodi = new Map<string, Nodo>();
    for (const [livello, x, y, z, da, punti] of [...indice.nodi].sort((a, b) => a[0] - b[0])) {
      const lato = indice.lato / 2 ** livello;
      const min = new THREE.Vector3(x, y, z).multiplyScalar(lato);
      const n: Nodo = {
        chiave: `${livello}/${x}/${y}/${z}`, livello, da, punti, figli: [], oggetto: null, usato: 0, errori: 0,
        cubo: new THREE.Box3(min, min.clone().addScalar(lato)),
      };
      nodi.set(n.chiave, n);
      if (livello) nodi.get(`${livello - 1}/${x >> 1}/${y >> 1}/${z >> 1}`)?.figli.push(n);
    }
    const radice = nodi.get("0/0/0/0");
    if (!radice) throw new Error("L'indice del rilievo non è leggibile: usare «Prepara di nuovo».");
    const tinta = TINTE[this.aperte.size % TINTE.length];
    const a: Aperta = {
      id, impronta, indice, radice, allineamento, gruppo: new THREE.Group(), materiale: this.#materiale(tinta), stop: new AbortController(), visibili: new Set(),
    };
    a.gruppo.matrixAutoUpdate = false;
    this.aperte.set(id, a);
    this.motore.mondo.scene.three.add(a.gruppo);
    if (this.aperte.size === 1) this.#ascolta();
    this.#base();
    this.#vesti();
    this.aggiorna();
  }
  spegni(id: string): void {
    const a = this.aperte.get(id);
    if (!a) return;
    a.stop.abort();
    this.aperte.delete(id);
    a.gruppo.removeFromParent();
    const pila = [a.radice];
    for (let n = pila.pop(); n; n = pila.pop()) {
      n.oggetto?.geometry.dispose();
      n.oggetto = null;
      pila.push(...n.figli);
    }
    a.materiale.dispose();
    this.#coda = this.#coda.filter((x) => x.a !== a);
    if (!this.aperte.size) this.#ferma();
    this.motore.sveglia();
    this.suCambio?.();
  }
  allinea(id: string, allineamento: Allineamento | null): void {
    const a = this.aperte.get(id);
    if (!a) return;
    a.allineamento = allineamento;
    this.#componi(a);
    this.#vesti();
    this.aggiorna();
  }

  #ascolta(): void {
    const c = this.motore.mondo.camera.controls;
    const muove = () => {
      this.#cronometra();
      this.aggiorna();
    };
    const cambia = () => this.aggiorna();
    c.addEventListener("update", muove);
    c.addEventListener("rest", cambia);
    addEventListener("resize", cambia);
    this.motore.riquadroAltro = () => this.riquadro();
    this.#smonta.push(() => {
      c.removeEventListener("update", muove);
      c.removeEventListener("rest", cambia);
      removeEventListener("resize", cambia);
      this.motore.riquadroAltro = null;
    });
  }
  #ferma(): void {
    for (const f of this.#smonta.splice(0)) f();
    if (this.#attesa) clearTimeout(this.#attesa);
    this.#attesa = null;
    this.#coda = [];
    this.#disegnati = 0;
    this.togliMisure();
    this.togliSegni();
    const f = this.motore.frammenti;
    if (!f.list.size) f.baseCoordinationMatrix = new THREE.Matrix4();
  }

  // ---- posizione ---------------------------------------------------------------------------------
  /**
   * Senza modelli aperti non c'è lo spostamento vicino all'origine che la libreria calcola con il primo modello: lo si mette
   * qui, sul centro della nuvola. Quando un modello arriva (o se ne va) la libreria cambia la sua matrice e si ricompone tutto.
   */
  #base(): void {
    const f = this.motore.frammenti;
    if (!f.list.size && !f.baseCoordinationModel && f.baseCoordinationMatrix.equals(new THREE.Matrix4())) {
      const a = this.aperte.values().next().value;
      if (a) {
        const r = a.indice.riquadro;
        const c = daIfc([0, 1, 2].map((k) => Math.round((r[k] + r[k + 3]) / 2))).negate();
        f.baseCoordinationMatrix = new THREE.Matrix4().makeTranslation(c.x, c.y, c.z);
      }
    }
    for (const a of this.aperte.values()) this.#componi(a);
  }
  #composta: THREE.Matrix4 | null = null;
  #componi(a: Aperta): void {
    const t = (v: readonly number[]) => new THREE.Matrix4().makeTranslation(v[0], v[1], v[2]);
    const o = a.indice.origine;
    this.#composta = this.motore.frammenti.baseCoordinationMatrix;
    const m = this.#composta.clone().multiply(new THREE.Matrix4().set(1, 0, 0, 0, 0, 0, 1, 0, 0, -1, 0, 0, 0, 0, 0, 1));
    const l = a.allineamento;
    if (l) {
      m.multiply(t([l.perno[0] + l.traslazione[0], l.perno[1] + l.traslazione[1], l.traslazione[2]]))
        .multiply(new THREE.Matrix4().makeRotationZ((l.rotazione * Math.PI) / 180)).multiply(t([o[0] - l.perno[0], o[1] - l.perno[1], o[2]]));
    } else m.multiply(t(o));
    a.gruppo.matrix.copy(m);
    a.gruppo.updateMatrixWorld(true);
  }
  /** Ingombro nella scena, della nuvola [id] o di tutte. */
  riquadro(id?: string): THREE.Box3 {
    const b = new THREE.Box3();
    for (const a of this.aperte.values()) {
      if (id && a.id !== id) continue;
      const r = a.indice.riquadro;
      const [x, y, z] = a.indice.origine;
      b.union(new THREE.Box3(new THREE.Vector3(r[0] - x, r[1] - y, r[2] - z), new THREE.Vector3(r[3] - x, r[4] - y, r[5] - z)).applyMatrix4(a.gruppo.matrix));
    }
    return b;
  }
  /** Centro in pianta nelle coordinate del file, arrotondato: attorno a questo punto gira la rotazione scritta a mano. */
  perno(id: string): Terna {
    const r = this.aperte.get(id)!.indice.riquadro;
    return [Math.round((r[0] + r[3]) / 2), Math.round((r[1] + r[4]) / 2), 0];
  }

  // ---- aspetto -----------------------------------------------------------------------------------
  #materiale(tinta: string): THREE.ShaderMaterial {
    return new THREE.ShaderMaterial({
      vertexShader: VERTICI, fragmentShader: FRAMMENTI, clipping: true,
      uniforms: {
        misura: { value: 2 }, passo: { value: 0 }, vista: { value: 1 }, pixel: { value: 1 }, modo: { value: 0 }, opacita: { value: 1 },
        unita: { value: new THREE.Vector3(...rgb(tinta).map(Number)) }, quote: { value: new THREE.Vector2(0, 1) },
      },
    });
  }
  colori(): { veri: boolean; intensita: boolean } {
    const l = [...this.aperte.values()];
    return { veri: l.some((a) => a.indice.colore), intensita: l.some((a) => a.indice.intensita) };
  }
  tinta(id: string): string {
    const u = this.aperte.get(id)?.materiale.uniforms.unita.value as THREE.Vector3 | undefined;
    return u ? `#${[u.x, u.y, u.z].map((v) => Math.round(v * 255).toString(16).padStart(2, "0")).join("")}` : "";
  }
  /** Quote dell'IFC agli estremi dei colori «quota». */
  quote(): [number, number] | null {
    const b = this.riquadro();
    return b.isEmpty() ? null : [this.motore.puntoIfc(b.min)[2], this.motore.puntoIfc(b.max)[2]];
  }
  veste(p: Partial<Nuvole["aspetto"]>): void {
    Object.assign(this.aspetto, p);
    this.#vesti();
    this.aggiorna();
  }
  #vesti(): void {
    const b = this.riquadro();
    for (const a of this.aperte.values()) {
      const u = a.materiale.uniforms;
      // una nuvola senza quel dato si vede comunque, nella sua tinta
      const c = this.aspetto.colore;
      u.modo.value = MODI[(c === "veri" && !a.indice.colore) || (c === "intensita" && !a.indice.intensita) ? "unita" : c];
      u.misura.value = this.aspetto.misura;
      u.passo.value = Math.max(0.001, a.indice.passo_mm / 1000) * 1.2;
      u.opacita.value = this.aspetto.opacita;
      (u.quote.value as THREE.Vector2).set(b.min.y, b.max.y);
      a.materiale.depthTest = !this.aspetto.davanti;
      a.gruppo.renderOrder = this.aspetto.davanti ? 10 : 0;
      for (const o of a.gruppo.children) o.renderOrder = a.gruppo.renderOrder;
    }
    this.motore.sveglia();
  }

  // ---- che cosa disegnare ------------------------------------------------------------------------
  get limite(): number {
    return this.massimo ?? this.#auto;
  }
  stato(): { disegnati: number; attesi: number; errore: boolean } {
    return { disegnati: this.#disegnati, attesi: this.#coda.length + this.#inCorso.size, errore: this.#cade };
  }
  /** Rifà la scelta dei nodi, al massimo dieci volte al secondo. */
  aggiorna(): void {
    if (this.#attesa || !this.aperte.size) return;
    this.#attesa = setTimeout(() => {
      this.#attesa = null;
      this.#ultimo = performance.now();
      this.#scegli();
    }, Math.max(0, 100 - (performance.now() - this.#ultimo)));
  }
  /** Con l'automatico il massimo segue i fotogrammi mentre la camera si muove. */
  #cronometra(): void {
    const ora = performance.now();
    const d = ora - this.#ultimoQuadro;
    this.#ultimoQuadro = ora;
    if (this.massimo !== null || d > 5000 || d < 4) return;
    this.#tempi.push(d);
    // si decide dopo un secondo di movimento, sul fotogramma di mezzo: una pausa in mezzo non conta
    if (this.#tempi.length < 4 || this.#tempi.reduce((s, x) => s + x, 0) < 1000) return;
    const t = this.#tempi.sort((x, y) => x - y)[this.#tempi.length >> 1];
    this.#tempi = [];
    if (t > 50) this.#auto = Math.max(MINIMO, Math.min(this.#auto, this.#disegnati || this.#auto) * Math.max(0.25, Math.min(0.75, 40 / t)));
    else if (t < 24 && this.#disegnati > this.#auto * 0.8) this.#auto = Math.min(8_000_000, this.#auto * 1.25);
  }
  #scegli(): void {
    const { camera, renderer } = this.motore.mondo;
    if (this.#composta !== this.motore.frammenti.baseCoordinationMatrix) {
      this.#base();
      this.#vesti();
    }
    const cam = camera.three;
    cam.updateMatrixWorld();
    const giro = ++this.#giro;
    const alta = Math.max(1, this.motore.contenitore.clientHeight);
    const prospettiva = cam instanceof THREE.PerspectiveCamera;
    // pixel per metro a un metro di distanza (prospettiva) o ovunque (ortografica)
    const vista = (alta / 2) * cam.projectionMatrix.elements[5];
    const occhio = cam.getWorldPosition(new THREE.Vector3());
    const piani = renderer!.clippingPlanes;
    const candidati: { a: Aperta; n: Nodo; peso: number }[] = [];
    const spazi = new Map<Aperta, { tronco: THREE.Frustum; tagli: THREE.Plane[]; occhio: THREE.Vector3 }>();
    const pesa = (a: Aperta, n: Nodo): void => {
      const s = spazi.get(a)!;
      if (!s.tronco.intersectsBox(n.cubo) || s.tagli.some((p) => fuori(p, n.cubo))) return;
      const lato = a.indice.lato / 2 ** n.livello;
      const d = prospettiva ? Math.max(lato * 0.1, n.cubo.distanceToPoint(s.occhio)) : 1;
      candidati.push({ a, n, peso: (lato * vista) / d });
    };
    for (const a of this.aperte.values()) {
      const m = a.gruppo.matrix;
      const inverso = m.clone().invert();
      spazi.set(a, {
        tronco: new THREE.Frustum().setFromProjectionMatrix(new THREE.Matrix4().multiplyMatrices(cam.projectionMatrix, cam.matrixWorldInverse).multiply(m)),
        tagli: piani.map((p) => p.clone().applyMatrix4(inverso)), occhio: occhio.clone().applyMatrix4(inverso),
      });
      const u = a.materiale.uniforms;
      u.vista.value = vista;
      u.pixel.value = renderer!.three.getPixelRatio();
      if (a.materiale.clippingPlanes !== piani) a.materiale.clippingPlanes = piani;
      a.visibili = new Set();
      pesa(a, a.radice);
    }
    // sempre il nodo più grande a video, finché c'è posto; ci si ferma quando i punti sono più fitti dei pixel che coprono
    let posto = this.limite;
    const coda: typeof candidati = [];
    const fitto = 0.75 * this.aspetto.misura;
    while (candidati.length && posto > 0) {
      let k = 0;
      for (let i = 1; i < candidati.length; i++) if (candidati[i].peso > candidati[k].peso) k = i;
      const c = candidati[k];
      candidati[k] = candidati[candidati.length - 1];
      candidati.pop();
      posto -= c.n.punti;
      c.n.usato = giro;
      c.a.visibili.add(c.n);
      if (!c.n.oggetto && c.n.errori < 4) coda.push(c);
      if (c.peso / c.a.indice.griglia > fitto) for (const f of c.n.figli) pesa(c.a, f);
    }
    this.#coda = coda.filter((c) => !this.#inCorso.has(c.n));
    this.#mostra();
    this.#sfoltisci();
    this.#carica();
  }
  #mostra(): void {
    let n = 0;
    for (const a of this.aperte.values()) {
      for (const o of a.gruppo.children) {
        o.visible = a.visibili.has(o.userData.nodo as Nodo);
        if (o.visible) n += (o.userData.nodo as Nodo).punti;
      }
    }
    this.#disegnati = n;
    this.motore.sveglia(200);
    this.suCambio?.();
  }
  /** In memoria restano al più il doppio dei punti a video: escono quelli non usati da più tempo. */
  #sfoltisci(): void {
    const tutti: { a: Aperta; n: Nodo }[] = [];
    let somma = 0;
    for (const a of this.aperte.values()) {
      for (const o of a.gruppo.children) {
        const n = o.userData.nodo as Nodo;
        somma += n.punti;
        if (!a.visibili.has(n)) tutti.push({ a, n });
      }
    }
    const tetto = Math.max(1_500_000, this.limite * 2);
    if (somma <= tetto) return;
    tutti.sort((x, y) => x.n.usato - y.n.usato || y.n.livello - x.n.livello);
    for (const { n } of tutti) {
      if (somma <= tetto) break;
      somma -= n.punti;
      n.oggetto!.removeFromParent();
      n.oggetto!.geometry.dispose();
      n.oggetto = null;
    }
  }
  #carica(): void {
    while (this.#inCorso.size < INSIEME && this.#coda.length) {
      const { a, n } = this.#coda.shift()!;
      if (this.#inCorso.has(n) || n.oggetto) continue;
      this.#inCorso.add(n);
      void this.fonte.blocco(a.id, a.impronta, n.da, n.da + n.punti * BYTE, a.stop.signal).then((dati) => {
        if (a.stop.signal.aborted) return;
        n.errori = 0;
        this.#cade = false;
        this.#aggiungi(a, n, dati);
      }).catch(() => {
        if (a.stop.signal.aborted) return;
        n.errori++;
        this.#cade = true;
        setTimeout(() => this.aggiorna(), 1500 * n.errori);
      }).finally(() => {
        this.#inCorso.delete(n);
        this.#carica();
        if (!this.#inCorso.size) this.suCambio?.();
      });
    }
  }
  #aggiungi(a: Aperta, n: Nodo, dati: ArrayBuffer): void {
    const g = new THREE.BufferGeometry();
    g.setAttribute("punto", new THREE.BufferAttribute(new Uint16Array(dati, 0, n.punti * 4), 4));
    g.setAttribute("tinta", new THREE.BufferAttribute(new Uint8Array(dati, n.punti * 8, n.punti * 4), 4, true));
    g.setDrawRange(0, n.punti);
    const o = new THREE.Points(g, a.materiale);
    o.frustumCulled = false;
    o.raycast = () => undefined; // la scelta dei punti è in colpisci()
    o.position.copy(n.cubo.min);
    o.scale.setScalar(a.indice.lato / 2 ** n.livello / QUANTI);
    o.userData.nodo = n;
    o.renderOrder = a.gruppo.renderOrder;
    o.visible = a.visibili.has(n);
    n.oggetto = o;
    a.gruppo.add(o);
    o.updateMatrixWorld(true);
    if (o.visible) this.#disegnati += n.punti;
    this.motore.sveglia(200);
    this.suCambio?.();
  }

  // ---- tocco -------------------------------------------------------------------------------------
  /** Il punto della nuvola sotto il puntatore: fra quelli entro [raggio] pixel, il più vicino all'occhio. */
  colpisci(x: number, y: number, raggio = 7): PuntoToccato | null {
    const r = this.motore.contenitore.getBoundingClientRect();
    const cam = this.motore.mondo.camera.three;
    cam.updateMatrixWorld();
    const [px, py] = [x - r.left, y - r.top];
    const proiezione = new THREE.Matrix4().multiplyMatrices(cam.projectionMatrix, cam.matrixWorldInverse);
    const piani = this.motore.mondo.renderer!.clippingPlanes;
    const prospettiva = cam instanceof THREE.PerspectiveCamera;
    const dir = cam.getWorldDirection(new THREE.Vector3());
    const occhio = cam.getWorldPosition(new THREE.Vector3());
    const trovati: { a: Aperta; p: THREE.Vector3; d: number; fondo: number }[] = [];
    const centro = new THREE.Vector3();
    for (const a of this.aperte.values()) {
      for (const n of a.visibili) {
        if (!n.oggetto) continue;
        // il nodo intero lontano dal puntatore si salta
        n.cubo.getCenter(centro).applyMatrix4(a.gruppo.matrix);
        const sfera = (a.indice.lato / 2 ** n.livello) * 0.87;
        const fondo = centro.clone().sub(occhio).dot(dir);
        if (fondo > sfera + 0.05 || !prospettiva) {
          const c = centro.clone().applyMatrix4(proiezione);
          const largo = (sfera * (r.height / 2) * cam.projectionMatrix.elements[5]) / (prospettiva ? fondo - sfera : 1);
          if (Math.hypot(((c.x + 1) / 2) * r.width - px, ((1 - c.y) / 2) * r.height - py) > largo + raggio) continue;
        }
        const m = proiezione.clone().multiply(n.oggetto.matrixWorld).elements;
        const punti = n.oggetto.geometry.getAttribute("punto").array as Uint16Array;
        const bassi = n.oggetto.geometry.getAttribute("tinta").array as Uint8Array;
        for (let i = 0; i < n.punti * 4; i += 4) {
          const b = bassi[i + 3];
          const u = punti[i] * 4 + (b & 3), v = punti[i + 1] * 4 + ((b >> 2) & 3), w = punti[i + 2] * 4 + (b >> 4);
          const h = m[3] * u + m[7] * v + m[11] * w + m[15];
          if (h <= 0) continue;
          const sx = (((m[0] * u + m[4] * v + m[8] * w + m[12]) / h + 1) / 2) * r.width - px;
          if (sx > raggio || sx < -raggio) continue;
          const sy = ((1 - (m[1] * u + m[5] * v + m[9] * w + m[13]) / h) / 2) * r.height - py;
          const d = Math.hypot(sx, sy);
          if (d > raggio) continue;
          const p = new THREE.Vector3(u, v, w).applyMatrix4(n.oggetto.matrixWorld);
          if (piani.some((q) => q.distanceToPoint(p) < 0)) continue;
          trovati.push({ a, p, d, fondo: p.clone().sub(occhio).dot(dir) });
        }
      }
    }
    if (!trovati.length) return null;
    // I punti non si coprono a vicenda: vicino al puntatore si vedono anche quelli della superficie dietro. Si sceglie il più
    // centrato, ma ogni pixel di profondità in più rispetto al primo pesa come mezzo pixel di lato.
    let primo = Infinity;
    for (const t of trovati) primo = Math.min(primo, t.fondo);
    const metri = ((prospettiva ? primo : 1) * 2) / (r.height * cam.projectionMatrix.elements[5]); // un pixel, a quella distanza
    let scelto = trovati[0], meglio = Infinity;
    for (const t of trovati) {
      const v = Math.hypot(t.d, (t.fondo - primo) / metri / 2);
      if (v < meglio) [scelto, meglio] = [t, v];
    }
    const o = scelto.a.indice.origine;
    const l = scelto.p.clone().applyMatrix4(scelto.a.gruppo.matrix.clone().invert());
    return { nuvola: scelto.a.id, scena: scelto.p, file: [l.x + o[0], l.y + o[1], l.z + o[2]] };
  }
  /** Il punto del modello sotto il puntatore, agganciato a vertici e spigoli vicini. */
  async colpisciModello(x: number, y: number): Promise<PuntoToccato | null> {
    const r = this.motore.contenitore.getBoundingClientRect();
    const raggi = this.motore.componenti.get(OBC.Raycasters).get(this.motore.mondo);
    const cam = this.motore.mondo.camera.three;
    // Si toccano quasi sempre gli angoli: se si cade appena fuori dalla sagoma, o l'aggancio porta lontano, si prova
    // tutt'intorno e si tiene il punto che a video resta più vicino al tocco.
    let scelto: THREE.Vector3 | null = null;
    let meglio = Infinity;
    for (const [dx, dy] of [[0, 0], [5, 0], [-5, 0], [0, 5], [0, -5], [4, 4], [-4, 4], [4, -4], [-4, -4]]) {
      const c = await raggi.castRay({
        position: new THREE.Vector2(((x + dx - r.left) / r.width) * 2 - 1, -((y + dy - r.top) / r.height) * 2 + 1), items: [],
        snappingClasses: [FRAGS.SnappingClass.POINT, FRAGS.SnappingClass.LINE, FRAGS.SnappingClass.FACE],
      });
      if (!c) continue;
      const q = c.point.clone().project(cam);
      const d = Math.hypot(((q.x + 1) / 2) * r.width - (x - r.left), ((1 - q.y) / 2) * r.height - (y - r.top));
      if (d < meglio) [scelto, meglio] = [c.point.clone(), d];
      if (d < 3) break;
    }
    return scelto && { nuvola: null, scena: scelto, file: null };
  }
  /** Coordinate dell'IFC, con lo zero negativo tolto. */
  ifc(p: PuntoToccato): Terna {
    return this.motore.puntoIfc(p.scena);
  }

  // ---- misure e segni ----------------------------------------------------------------------------
  misura(da: THREE.Vector3, a: THREE.Vector3): MisuraPunti {
    const [x, y, z] = versoIfc(a.clone().sub(da));
    const d = { distanza: da.distanceTo(a), inPianta: Math.hypot(x, y), dislivello: z };
    const scena = this.motore.mondo.scene.three;
    const linea = new THREE.Line(new THREE.BufferGeometry().setFromPoints([da, a]), new THREE.LineBasicMaterial({ color: 0xd32f2f, depthTest: false }));
    linea.renderOrder = 20;
    linea.raycast = () => undefined;
    scena.add(linea);
    const testo = this.#etichetta(`${d.distanza.toLocaleString("it-IT", { minimumFractionDigits: 3, maximumFractionDigits: 3 })} m`, da.clone().lerp(a, 0.5), "segno-misura");
    const m: MisuraPunti = {
      ...d, togli: () => {
        const i = this.misure.indexOf(m);
        if (i < 0) return;
        this.misure.splice(i, 1);
        linea.removeFromParent();
        linea.geometry.dispose();
        (linea.material as THREE.Material).dispose();
        testo.togli();
        this.motore.sveglia();
        this.suCambio?.();
      },
    };
    this.misure.push(m);
    this.motore.sveglia();
    this.suCambio?.();
    return m;
  }
  togliMisure(): void {
    for (const m of [...this.misure]) m.togli();
  }
  /** Segni numerati delle coppie di punti: pieni sul modello, vuoti sulla nuvola. */
  segna(testo: string, dove: THREE.Vector3, vuoto: boolean): void {
    this.#segni.push(this.#etichetta(testo, dove, vuoto ? "segno-punto vuoto-dentro" : "segno-punto"));
    this.motore.sveglia();
  }
  togliSegni(): void {
    for (const s of this.#segni.splice(0)) s.togli();
    this.motore.sveglia();
  }
  /** Posizione nella scena di un punto del file. */
  inScena(id: string, file: readonly number[]): THREE.Vector3 {
    const a = this.aperte.get(id)!;
    const o = a.indice.origine;
    return new THREE.Vector3(file[0] - o[0], file[1] - o[1], file[2] - o[2]).applyMatrix4(a.gruppo.matrix);
  }
  #etichetta(testo: string, dove: THREE.Vector3, classe: string): { togli(): void } {
    const e = document.createElement("div");
    e.className = classe;
    e.textContent = testo;
    const m = new OBF.Mark(this.motore.mondo, e);
    m.three.position.copy(dove);
    return { togli: () => m.dispose() };
  }
}

/** true se il cubo è tutto dalla parte tolta dal piano di taglio. */
function fuori(p: THREE.Plane, b: THREE.Box3): boolean {
  const n = p.normal;
  return n.x * (n.x > 0 ? b.max.x : b.min.x) + n.y * (n.y > 0 ? b.max.y : b.min.y) + n.z * (n.z > 0 ? b.max.z : b.min.z) + p.constant < 0;
}
