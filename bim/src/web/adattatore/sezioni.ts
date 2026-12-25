import * as OBC from "@thatopen/components";
import * as THREE from "three";
import type { DatiSezione } from "../tipi";
import type { Motore } from "./motore";

export type Asse = "x" | "y" | "z";
/** Assi dell'IFC (Z in alto) nella scena (Y in alto); il verso è quello della parte che resta. */
const VERSI: Record<Asse, THREE.Vector3> = {
  x: new THREE.Vector3(-1, 0, 0),
  y: new THREE.Vector3(0, 0, 1),
  z: new THREE.Vector3(0, -1, 0),
};

export interface Sezione {
  id: string;
  nome: string;
  /** maniglia nel disegno; i lati della scatola non ce l'hanno */
  maniglia: boolean;
}

/** Piani di taglio con riempimento del taglio, solo per gli elementi visibili. */
export class Sezioni {
  readonly elenco: Sezione[] = [];
  suCambio: (() => void) | null = null;
  maniglieVisibili = true;

  #clipper: OBC.Clipper;
  #tagli = new Map<string, THREE.Group>();
  #materialePieno = new THREE.MeshBasicMaterial({ color: 0x5b6472, side: THREE.DoubleSide });
  #materialeLinea = new THREE.LineBasicMaterial({ color: 0x1b1f24 });
  #attesa: ReturnType<typeof setTimeout> | null = null;
  #giro = 0;

  constructor(private readonly motore: Motore, private readonly visibili: (modello: string) => number[]) {
    this.#clipper = motore.componenti.get(OBC.Clipper);
    this.#clipper.setup({ color: new THREE.Color(0x35618e), opacity: 0.1, size: 1 });
    this.#clipper.autoScalePlanes = false; // il piano resta grande quanto il modello a ogni distanza
    this.#clipper.onBeforeDrag.add(() => {
      // mentre si trascina la maniglia la camera sta ferma
      motore.mondo.camera.controls.enabled = false;
      for (const g of this.#tagli.values()) g.visible = false;
    });
    this.#clipper.onAfterDrag.add(() => {
      motore.mondo.camera.controls.enabled = true;
      this.aggiorna();
      this.suCambio?.();
    });
    motore.suVisibilita = () => this.aggiorna();
  }

  #piano(id: string): OBC.SimplePlane | undefined {
    return this.#clipper.list.get(id);
  }
  crea(nome: string, normale: THREE.Vector3, punto: THREE.Vector3, maniglia = true): Sezione {
    const id = this.#clipper.createFromNormalAndCoplanarPoint(this.motore.mondo, normale.clone().normalize(), punto);
    const p = this.#piano(id)!;
    let lato = 1;
    for (const m of this.motore.frammenti.list.values()) lato = Math.max(lato, m.box.getSize(new THREE.Vector3()).length());
    p.size = lato * 0.9;
    p.visible = maniglia && this.maniglieVisibili;
    const s = { id, nome, maniglia };
    this.elenco.push(s);
    void this.#dopo();
    return s;
  }
  async suAsse(asse: Asse, quota?: number): Promise<Sezione> {
    const b = await this.motore.riquadro();
    const c = b.isEmpty() ? new THREE.Vector3() : b.getCenter(new THREE.Vector3());
    if (quota !== undefined) c.y = quota;
    const nome = { x: "Verticale X", y: "Verticale Y", z: "Orizzontale" }[asse];
    return this.crea(nome, VERSI[asse], c);
  }
  /** Sei piani intorno a un riquadro, con un margine. */
  scatola(b: THREE.Box3, margine = 0.3): void {
    this.togliTutte();
    const e = b.clone().expandByScalar(margine);
    const c = e.getCenter(new THREE.Vector3());
    const lato = (nome: string, n: [number, number, number], p: THREE.Vector3) =>
      this.crea(nome, new THREE.Vector3(...n), p, false);
    lato("Scatola: sopra", [0, -1, 0], new THREE.Vector3(c.x, e.max.y, c.z));
    lato("Scatola: sotto", [0, 1, 0], new THREE.Vector3(c.x, e.min.y, c.z));
    lato("Scatola: destra", [-1, 0, 0], new THREE.Vector3(e.max.x, c.y, c.z));
    lato("Scatola: sinistra", [1, 0, 0], new THREE.Vector3(e.min.x, c.y, c.z));
    lato("Scatola: fronte", [0, 0, -1], new THREE.Vector3(c.x, c.y, e.max.z));
    lato("Scatola: retro", [0, 0, 1], new THREE.Vector3(c.x, c.y, e.min.z));
  }
  attiva(id: string): boolean {
    return this.#piano(id)?.enabled ?? false;
  }
  accendi(id: string, attiva: boolean): void {
    const p = this.#piano(id);
    const s = this.elenco.find((x) => x.id === id);
    if (!p || !s) return;
    p.enabled = attiva;
    if (attiva) p.visible = s.maniglia && this.maniglieVisibili;
    void this.#dopo();
  }
  inverti(id: string): void {
    const p = this.#piano(id);
    if (!p) return;
    p.setFromNormalAndCoplanarPoint(p.normal.clone().negate(), p.helper.position.clone());
    void this.#dopo();
  }
  /** Il cursore cresce sempre verso il positivo degli assi dell'IFC. */
  #verso(n: THREE.Vector3): 1 | -1 {
    const [x, y, z] = this.motore.direzioneIfc(n);
    return x + y + z >= 0 ? 1 : -1;
  }
  /** Posizione lungo la normale in coordinate dell'IFC, con gli estremi del modello: serve al cursore. */
  async corsa(id: string): Promise<{ min: number; max: number; valore: number } | null> {
    const p = this.#piano(id);
    if (!p) return null;
    const b = await this.motore.riquadro();
    if (b.isEmpty()) return null;
    const n = p.normal;
    const verso = this.#verso(n);
    let min = Infinity;
    let max = -Infinity;
    for (let i = 0; i < 8; i++) {
      const d = new THREE.Vector3(i & 1 ? b.max.x : b.min.x, i & 2 ? b.max.y : b.min.y, i & 4 ? b.max.z : b.min.z)
        .dot(n) * verso;
      min = Math.min(min, d);
      max = Math.max(max, d);
    }
    const valore = p.helper.position.dot(n) * verso;
    const scarto = this.#quotaIfc(p, verso) - valore;
    return { min: min + scarto, max: max + scarto, valore: valore + scarto };
  }
  #quotaIfc(p: OBC.SimplePlane, verso: number): number {
    const a = this.motore.puntoIfc(p.helper.position);
    const b = this.motore.direzioneIfc(p.normal);
    return (a[0] * b[0] + a[1] * b[1] + a[2] * b[2]) * verso;
  }
  sposta(id: string, valore: number, definitivo = true): void {
    const p = this.#piano(id);
    if (!p) return;
    const n = p.normal;
    const verso = this.#verso(n);
    const adesso = this.#quotaIfc(p, verso);
    p.setFromNormalAndCoplanarPoint(n.clone(), p.helper.position.clone().addScaledVector(n, (valore - adesso) * verso));
    if (definitivo) void this.#dopo();
    else {
      const g = this.#tagli.get(id);
      if (g) g.visible = false;
      this.motore.sveglia();
      void this.motore.frammenti.core.update();
    }
  }
  mostraManiglie(visibili: boolean): void {
    this.maniglieVisibili = visibili;
    for (const s of this.elenco) {
      const p = this.#piano(s.id);
      if (p?.enabled) p.visible = visibili && s.maniglia;
    }
    this.motore.sveglia();
  }
  togli(id: string): void {
    const i = this.elenco.findIndex((s) => s.id === id);
    if (i < 0) return;
    this.elenco.splice(i, 1);
    this.#clipper.list.delete(id);
    this.#togliTaglio(id);
    void this.#dopo();
  }
  togliTutte(): void {
    for (const s of [...this.elenco]) {
      this.#clipper.list.delete(s.id);
      this.#togliTaglio(s.id);
    }
    this.elenco.length = 0;
    void this.#dopo();
  }
  async #dopo(): Promise<void> {
    this.suCambio?.();
    this.motore.sveglia(1000);
    await this.motore.frammenti.core.update(true);
    this.aggiorna();
  }

  dati(): DatiSezione[] {
    return this.elenco.flatMap((s) => {
      const p = this.#piano(s.id);
      return p
        ? [{
            nome: s.nome,
            normale: this.motore.direzioneIfc(p.normal),
            punto: this.motore.puntoIfc(p.helper.position),
            attiva: p.enabled,
          }]
        : [];
    });
  }
  ripristina(dati: DatiSezione[]): void {
    this.togliTutte();
    for (const d of dati) {
      const s = this.crea(d.nome || "Sezione", this.motore.direzioneScena(d.normale), this.motore.puntoScena(d.punto),
        !/^(Scatola|Pianta)/.test(d.nome ?? ""));
      if (!d.attiva) this.accendi(s.id, false);
    }
  }

  // ---- riempimento del taglio ------------------------------------------------------------------
  aggiorna(): void {
    if (this.#attesa) clearTimeout(this.#attesa);
    if (!this.elenco.length && !this.#tagli.size) return;
    this.#attesa = setTimeout(() => void this.#ricalcola(), 60);
  }
  async #ricalcola(): Promise<void> {
    const giro = ++this.#giro;
    const attivi = this.motore.mondo.renderer!.clippingPlanes;
    for (const s of this.elenco) {
      const p = this.#piano(s.id);
      if (!p?.enabled) {
        this.#togliTaglio(s.id);
        continue;
      }
      const altri = attivi.filter((x) => x !== p.three);
      const gruppo = new THREE.Group();
      for (const [id, m] of this.motore.frammenti.list) {
        const visibili = this.visibili(id);
        if (!visibili.length) continue;
        m.object.updateWorldMatrix(true, false);
        const piano = p.three.clone().applyMatrix4(m.object.matrixWorld.clone().invert());
        const taglio = await m.getSection(piano, visibili).catch(() => null);
        if (giro !== this.#giro) return svuota(gruppo);
        const usati = taglio ? Math.min(taglio.buffer.length, taglio.index * 3) : 0;
        if (!taglio || usati < 6) continue;
        const pos = new THREE.BufferAttribute(taglio.buffer.slice(0, usati), 3);
        const pieno = this.#materialePieno.clone();
        pieno.clippingPlanes = altri;
        const linea = this.#materialeLinea.clone();
        linea.clippingPlanes = altri;
        const gp = new THREE.BufferGeometry();
        gp.setAttribute("position", pos);
        gp.setIndex(taglio.fillsIndices);
        const gl = new THREE.BufferGeometry();
        gl.setAttribute("position", pos);
        for (const o of [new THREE.Mesh(gp, pieno), new THREE.LineSegments(gl, linea)]) {
          o.applyMatrix4(m.object.matrixWorld);
          o.frustumCulled = false;
          gruppo.add(o);
        }
      }
      this.#togliTaglio(s.id);
      this.#tagli.set(s.id, gruppo);
      this.motore.mondo.scene.three.add(gruppo);
    }
    this.motore.sveglia();
  }
  #togliTaglio(id: string): void {
    const g = this.#tagli.get(id);
    if (!g) return;
    this.#tagli.delete(id);
    svuota(g);
  }
}

function svuota(g: THREE.Group): void {
  g.removeFromParent();
  for (const o of g.children as (THREE.Mesh | THREE.LineSegments)[]) {
    o.geometry.dispose();
    (o.material as THREE.Material).dispose();
  }
  g.clear();
}
