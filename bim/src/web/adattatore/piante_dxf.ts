import * as OBF from "@thatopen/components-front";
import * as THREE from "three";
import { aggancia, applica, coloreVisibile, type DisegnoPianta, leggiPianta, type PosizionePianta, type Punto, tratti } from "../dati/pianta_dxf";
import type { Motore } from "./motore";

export interface AspettoPianta {
  /** «disegno» = i colori dei layer, o un colore solo */
  colore: string;
  opacita: number;
  layer_spenti: string[];
  testi: boolean;
  /** anche dietro ai muri e sotto i pavimenti */
  davanti: boolean;
}
export const ASPETTO: AspettoPianta = { colore: "disegno", opacita: 1, layer_spenti: [], testi: false, davanti: false };
interface Aperta {
  id: string;
  impronta: string;
  disegno: DisegnoPianta;
  gruppo: THREE.Group;
  linee: { posto: number; oggetto: THREE.LineSegments; materiale: THREE.LineBasicMaterial }[];
  scritte: THREE.Mesh[] | null;
  aspetto: AspettoPianta;
  posizione: PosizionePianta | null;
  /** metri per unità del disegno, quota in metri */
  k: number;
  quota: number;
}
// appena sopra il pavimento, che sta alla stessa quota: altrimenti le linee sfarfallano
const RIALZO = 0.02;
const LATO = 2048;
const FOGLI = 8;
const CORPO = 24; // altezza in pixel delle scritte

/** Piante DXF sdraiate alla quota di un piano, nelle coordinate dell'IFC. */
export class PianteDxf {
  readonly aperte = new Map<string, Aperta>();
  scuro = false;
  #segni: { togli(): void }[] = [];

  constructor(private readonly motore: Motore, private readonly scarica: (id: string, impronta: string) => Promise<ArrayBuffer>) {}

  async accendi(id: string, impronta: string, come: { aspetto: AspettoPianta; posizione: PosizionePianta | null; k: number; quota: number }): Promise<void> {
    if (this.aperte.get(id)?.impronta === impronta) return this.cambia(id, come);
    const disegno = leggiPianta(await this.scarica(id, impronta));
    this.spegni(id);
    const gruppo = new THREE.Group();
    gruppo.matrixAutoUpdate = false;
    const punti = new THREE.BufferAttribute(disegno.punti, 2); // la terza coordinata vale zero
    const linee: Aperta["linee"] = [];
    disegno.testata.layer.forEach((l, posto) => {
      if (!l.linee) return;
      const g = new THREE.BufferGeometry();
      g.setAttribute("position", punti);
      g.setIndex(new THREE.BufferAttribute(tratti(disegno, l), 1));
      g.boundingSphere = new THREE.Sphere(new THREE.Vector3(), Infinity); // con due coordinate three non sa calcolarla
      const materiale = new THREE.LineBasicMaterial();
      const oggetto = new THREE.LineSegments(g, materiale);
      oggetto.frustumCulled = false;
      oggetto.raycast = () => undefined; // un tocco sceglie il modello, non il disegno
      gruppo.add(oggetto);
      linee.push({ posto, oggetto, materiale });
    });
    this.aperte.set(id, { id, impronta, disegno, gruppo, linee, scritte: null, ...come });
    this.motore.mondo.scene.three.add(gruppo);
    this.#componi(this.aperte.get(id)!);
    this.#vesti(this.aperte.get(id)!);
  }
  cambia(id: string, come: Partial<Pick<Aperta, "aspetto" | "posizione" | "k" | "quota">>): void {
    const a = this.aperte.get(id);
    if (!a) return;
    Object.assign(a, come);
    this.#componi(a);
    this.#vesti(a);
  }
  spegni(id: string): void {
    const a = this.aperte.get(id);
    if (!a) return;
    this.aperte.delete(id);
    a.gruppo.removeFromParent();
    for (const l of a.linee) {
      l.oggetto.geometry.dispose();
      l.materiale.dispose();
    }
    this.#togliScritte(a);
    if (!this.aperte.size) this.togliSegni();
    this.motore.sveglia();
  }
  /** Il primo modello aperto decide lo spostamento della scena: dopo un cambio si ricompone tutto. */
  aggiorna(): void {
    for (const a of this.aperte.values()) this.#componi(a);
  }
  tema(scuro: boolean): void {
    this.scuro = scuro;
    for (const a of this.aperte.values()) this.#vesti(a);
  }

  #componi(a: Aperta): void {
    const [ox, oy] = applica(a.posizione, a.disegno.testata.origine, a.k);
    const s = (a.posizione?.scala ?? 1) * a.k;
    // dalla base della scena alle coordinate dell'IFC (Z in alto), poi il disegno
    a.gruppo.matrix.copy(this.motore.frammenti.baseCoordinationMatrix)
      .multiply(new THREE.Matrix4().set(1, 0, 0, 0, 0, 0, 1, 0, 0, -1, 0, 0, 0, 0, 0, 1))
      .multiply(new THREE.Matrix4().makeTranslation(ox, oy, a.quota + RIALZO))
      .multiply(new THREE.Matrix4().makeRotationZ(((a.posizione?.rotazione ?? 0) * Math.PI) / 180))
      .multiply(new THREE.Matrix4().makeScale(s, s, s));
    a.gruppo.updateMatrixWorld(true);
    this.motore.sveglia();
  }
  #spenti(a: Aperta): Set<string> {
    return new Set(a.aspetto.layer_spenti.map((n) => n.toLowerCase()));
  }
  #vesti(a: Aperta): void {
    const spenti = this.#spenti(a);
    const veste = (m: THREE.Material, o: THREE.Object3D) => {
      m.opacity = a.aspetto.opacita;
      m.transparent = a.aspetto.opacita < 1 || a.aspetto.davanti || "map" in m;
      m.depthTest = !a.aspetto.davanti;
      m.depthWrite = false;
      m.clippingPlanes = this.motore.mondo.renderer!.clippingPlanes; // le sezioni tagliano anche il disegno
      m.needsUpdate = true;
      o.renderOrder = a.aspetto.davanti ? 15 : 1;
    };
    for (const { posto, oggetto, materiale } of a.linee) {
      const l = a.disegno.testata.layer[posto];
      oggetto.visible = !spenti.has(l.nome.toLowerCase());
      materiale.color.set(a.aspetto.colore === "disegno" ? coloreVisibile(l.colore, this.scuro) : a.aspetto.colore);
      veste(materiale, oggetto);
    }
    this.#togliScritte(a);
    if (a.aspetto.testi) {
      a.scritte = this.#scritte(a, spenti);
      for (const m of a.scritte) {
        veste(m.material as THREE.Material, m);
        a.gruppo.add(m);
      }
      a.gruppo.updateMatrixWorld(true);
    }
    this.motore.sveglia();
  }
  #togliScritte(a: Aperta): void {
    for (const m of a.scritte ?? []) {
      m.removeFromParent();
      m.geometry.dispose();
      (m.material as THREE.MeshBasicMaterial).map?.dispose();
      (m.material as THREE.Material).dispose();
    }
    a.scritte = null;
  }
  /** Le scritte stanno tutte in poche immagini: una per scritta sarebbero migliaia. */
  #scritte(a: Aperta, spenti: Set<string>): THREE.Mesh[] {
    const { layer, testi } = a.disegno.testata;
    const fuori: THREE.Mesh[] = [];
    let tela!: CanvasRenderingContext2D;
    let x = 0, y = LATO, posti: number[] = [], uv: number[] = [], indici: number[] = [];
    const chiudi = () => {
      if (!indici.length) return;
      const g = new THREE.BufferGeometry();
      g.setAttribute("position", new THREE.BufferAttribute(new Float32Array(posti), 3));
      g.setAttribute("uv", new THREE.BufferAttribute(new Float32Array(uv), 2));
      g.setIndex(indici);
      const map = new THREE.CanvasTexture(tela.canvas);
      map.colorSpace = THREE.SRGBColorSpace;
      const m = new THREE.Mesh(g, new THREE.MeshBasicMaterial({ map, side: THREE.DoubleSide }));
      m.raycast = () => undefined;
      m.frustumCulled = false;
      fuori.push(m);
      [posti, uv, indici] = [[], [], []];
    };
    const nuova = () => {
      const c = document.createElement("canvas");
      c.width = c.height = LATO;
      tela = c.getContext("2d")!;
      tela.font = `${CORPO}px Roboto, Arial, sans-serif`;
      [x, y] = [0, 0];
    };
    for (const t of testi) {
      const l = layer[t.l];
      if (spenti.has(l.nome.toLowerCase()) || !(t.h > 0)) continue;
      if (y + CORPO * 1.5 > LATO) {
        chiudi();
        if (fuori.length >= FOGLI) break;
        nuova();
      }
      const larga = Math.min(LATO, Math.ceil(tela.measureText(t.t).width) + 2);
      if (x + larga > LATO) {
        [x, y] = [0, y + CORPO * 1.5];
        if (y + CORPO * 1.5 > LATO) {
          chiudi();
          if (fuori.length >= FOGLI) break;
          nuova();
        }
      }
      tela.fillStyle = a.aspetto.colore === "disegno" ? coloreVisibile(l.colore, this.scuro) : a.aspetto.colore;
      tela.fillText(t.t, x + 1, y + CORPO * 1.1, LATO);
      const s = t.h / (CORPO * 0.72); // l'altezza del CAD è quella delle maiuscole
      const [c, n] = [Math.cos((t.r * Math.PI) / 180) * s, Math.sin((t.r * Math.PI) / 180) * s];
      const base = posti.length / 3;
      for (const [u, v] of [[0, -0.4 * CORPO], [larga, -0.4 * CORPO], [larga, 1.1 * CORPO], [0, 1.1 * CORPO]]) posti.push(t.x + c * u - n * v, t.y + n * u + c * v, 0);
      const [u0, u1, v0, v1] = [x / LATO, (x + larga) / LATO, 1 - (y + CORPO * 1.5) / LATO, 1 - y / LATO];
      uv.push(u0, v0, u1, v0, u1, v1, u0, v1);
      indici.push(base, base + 1, base + 2, base, base + 2, base + 3);
      x += larga;
    }
    chiudi();
    return fuori;
  }

  // ---- tocco -------------------------------------------------------------------------------------
  /** Il punto del disegno [id] sotto il puntatore, agganciato alle linee vicine: coordinate del file (unità del disegno) e scena. */
  colpisci(id: string, x: number, y: number, raggio = 12): { file: Punto; scena: THREE.Vector3; agganciato: boolean } | null {
    const a = this.aperte.get(id);
    if (!a) return null;
    const r = this.motore.contenitore.getBoundingClientRect();
    const cam = this.motore.mondo.camera.three;
    cam.updateMatrixWorld();
    const inverso = a.gruppo.matrix.clone().invert();
    const sulPiano = (px: number, py: number): Punto | null => {
      const raggi = new THREE.Raycaster();
      raggi.setFromCamera(new THREE.Vector2(((px - r.left) / r.width) * 2 - 1, -((py - r.top) / r.height) * 2 + 1), cam);
      const l = raggi.ray.clone().applyMatrix4(inverso);
      if (Math.abs(l.direction.z) < 1e-9) return null;
      const t = -l.origin.z / l.direction.z;
      return t > 0 ? [l.origin.x + t * l.direction.x, l.origin.y + t * l.direction.y] : null;
    };
    const q = sulPiano(x, y);
    if (!q) return null;
    const vicini = [sulPiano(x + raggio, y), sulPiano(x, y + raggio)].filter((v) => v !== null);
    const largo = Math.max(...vicini.map((v) => Math.hypot(v[0] - q[0], v[1] - q[1])), 0);
    const spenti = this.#spenti(a);
    const p = aggancia(a.disegno, q, largo, (l) => spenti.has(a.disegno.testata.layer[l].nome.toLowerCase()));
    const s = p ?? q;
    const o = a.disegno.testata.origine;
    return { file: [s[0] + o[0], s[1] + o[1]], scena: new THREE.Vector3(s[0], s[1], 0).applyMatrix4(a.gruppo.matrix), agganciato: !!p };
  }
  /** Posizione nella scena di un punto del file. */
  inScena(id: string, file: Punto): THREE.Vector3 {
    const a = this.aperte.get(id)!;
    const o = a.disegno.testata.origine;
    return new THREE.Vector3(file[0] - o[0], file[1] - o[1], 0).applyMatrix4(a.gruppo.matrix);
  }
  riquadro(id: string): THREE.Box3 {
    const a = this.aperte.get(id)!;
    const [x0, y0, x1, y1] = a.disegno.testata.riquadro;
    return new THREE.Box3().setFromPoints(([[x0, y0], [x1, y0], [x1, y1], [x0, y1]] as Punto[]).map((p) => this.inScena(id, p)));
  }
  segna(testo: string, dove: THREE.Vector3, vuoto: boolean): void {
    const e = document.createElement("div");
    e.className = vuoto ? "segno-punto vuoto-dentro" : "segno-punto";
    e.textContent = testo;
    const m = new OBF.Mark(this.motore.mondo, e);
    m.three.position.copy(dove);
    this.#segni.push({ togli: () => m.dispose() });
    this.motore.sveglia();
  }
  togliSegni(): void {
    for (const s of this.#segni.splice(0)) s.togli();
    this.motore.sveglia();
  }
}
