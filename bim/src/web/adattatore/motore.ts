/**
 * Adattatore verso la libreria That Open: TUTTO il codice del visualizzatore la usa solo da questa
 * cartella. Se una versione nuova cambia le API si corregge qui.
 *
 * Niente risorse esterne: il worker dei Fragments è quello del pacchetto installato, servito da noi
 * (mai `FragmentsManager.getWorker()`, che lo scarica da un CDN); nel browser non si convertono IFC,
 * quindi web-ifc e il suo wasm non si caricano.
 */
import * as OBC from "@thatopen/components";
import * as OBF from "@thatopen/components-front";
import * as FRAGS from "@thatopen/fragments";
import * as THREE from "three";
import urlWorker from "@thatopen/fragments/worker?url";
import type { DatiCamera, Riquadro, Tema } from "../tipi";
import type { Disegno, Stile } from "../dati/scena";
import type { NodoAlbero } from "../dati/modello";

export { Vector3 } from "three";
export type Mondo = OBC.SimpleWorld<OBC.SimpleScene, OBC.OrthoPerspectiveCamera, OBF.RendererWith2D>;
export type VistaNota = "assonometria" | "alto" | "fronte" | "retro" | "sinistra" | "destra";
export type Navigazione = "orbita" | "pianta" | "persona";

export interface Colpo {
  versione: string;
  id: number;
  punto: THREE.Vector3;
  normale: THREE.Vector3 | null;
}
export type IdPerModello = Map<string, number[]>;

const SFONDO = { chiaro: 0xf3f4f9, scuro: 0x14171b } as const;

/** three ha Y in alto, l'IFC Z in alto. */
export const urlFrammenti = (): string => new URL(urlWorker, location.href).href;
export const versoIfc = (v: THREE.Vector3): [number, number, number] => [v.x + 0, -v.z + 0, v.y + 0];
export const daIfc = (v: readonly number[]): THREE.Vector3 => new THREE.Vector3(v[0], v[2], -v[1]);

export class Motore implements Disegno {
  readonly componenti = new OBC.Components();
  readonly mondo: Mondo;
  readonly frammenti: OBC.FragmentsManager;
  navigazione: Navigazione = "orbita";
  /** avvisa chi disegna altro sul modello (riempimento delle sezioni) */
  suVisibilita: (() => void) | null = null;
  suCamera: (() => void) | null = null;
  /** ingombro da inquadrare quando non c'è nessun modello (nuvole di punti) */
  riquadroAltro: (() => THREE.Box3) | null = null;

  #sveglioFino = 0;
  #tasti = new Set<string>();
  #smonta: (() => void)[] = [];
  #passo = 0;

  constructor(readonly contenitore: HTMLElement) {
    const mondi = this.componenti.get(OBC.Worlds);
    this.mondo = mondi.create<OBC.SimpleScene, OBC.OrthoPerspectiveCamera, OBF.RendererWith2D>();
    this.mondo.scene = new OBC.SimpleScene(this.componenti);
    this.mondo.renderer = new OBF.RendererWith2D(this.componenti, contenitore, { antialias: true, alpha: false });
    this.mondo.renderer.showLogo = false; // i crediti sono nella finestra di aiuto
    this.mondo.camera = new OBC.OrthoPerspectiveCamera(this.componenti);
    this.componenti.init();
    this.mondo.scene.setup({
      backgroundColor: new THREE.Color(SFONDO.chiaro),
      ambientLight: { color: new THREE.Color("white"), intensity: 1.6 },
      directionalLight: { color: new THREE.Color("white"), intensity: 2.2, position: new THREE.Vector3(6, 14, 9) },
    });
    // luce di riempimento dal lato opposto: le facce in ombra restano leggibili
    const riempi = new THREE.DirectionalLight(0xffffff, 0.8);
    riempi.position.set(-8, 4, -10);
    this.mondo.scene.three.add(riempi);

    // si disegna solo quando serve: con un modello fermo la scheda grafica riposa
    this.mondo.renderer.mode = OBC.RendererMode.MANUAL;
    this.mondo.renderer.onBeforeUpdate.add(() => undefined);

    this.frammenti = this.componenti.get(OBC.FragmentsManager);
    this.frammenti.init(urlFrammenti());
    // le sezioni tagliano materiale per materiale: il riempimento del taglio può così stare
    // esattamente sul piano (va deciso prima di caricare modelli)
    this.componenti.get(OBC.Clipper).localClippingPlanes = true;

    const camera = this.mondo.camera;
    camera.threePersp.fov = 45;
    camera.threePersp.near = 0.1;
    camera.threePersp.far = 5000;
    camera.threePersp.updateProjectionMatrix();
    camera.threeOrtho.near = -2000;
    camera.threeOrtho.far = 5000;
    camera.threeOrtho.updateProjectionMatrix();
    camera.orbitMinDistance = 0.05;
    camera.orbitMaxDistance = 5000;
    camera.projection.matchOrthoDistanceEnabled = true;
    this.#controlli();
    this.mondo.onCameraChanged.add((c) => {
      for (const m of this.frammenti.list.values()) m.useCamera(c.three);
      this.sveglia();
      void this.frammenti.core.update(true);
    });

    this.frammenti.core.models.materials.list.onItemSet.add(({ value: m }) => {
      if (!("isLodMaterial" in m && m.isLodMaterial)) {
        // facce che combaciano (muro e rivestimento): spostamento diverso, niente sfarfallio
        m.polygonOffset = true;
        m.polygonOffsetUnits = 1;
        m.polygonOffsetFactor = Math.random();
      }
    });
    this.frammenti.list.onItemSet.add(({ value: m }) => {
      m.useCamera(this.mondo.camera.three);
      m.getClippingPlanesEvent = () => this.mondo.renderer!.clippingPlanes;
      this.mondo.scene.three.add(m.object);
      m.tiles.onItemSet.add(() => this.sveglia());
      m.onViewUpdated.add(() => this.sveglia());
      void this.frammenti.core.update(true);
    });

    const attivo = () => this.sveglia();
    for (const e of ["pointermove", "pointerdown", "pointerup", "wheel", "touchmove"] as const) {
      contenitore.addEventListener(e, attivo, { passive: true });
      this.#smonta.push(() => contenitore.removeEventListener(e, attivo));
    }
    const ciclo = () => {
      this.#passo = requestAnimationFrame(ciclo);
      if (this.#tasti.size) this.#cammina();
      if (performance.now() < this.#sveglioFino) this.mondo.renderer!.needsUpdate = true;
    };
    ciclo();
  }

  /** Tiene il disegno attivo per un momento (animazioni della camera, tessere in arrivo). */
  sveglia(ms = 700): void {
    this.#sveglioFino = Math.max(this.#sveglioFino, performance.now() + ms);
  }

  #controlli(): void {
    const c = this.mondo.camera.controls;
    const muove = () => {
      this.sveglia();
      void this.frammenti.core.update();
      this.suCamera?.();
    };
    const ferma = () => {
      this.sveglia();
      void this.frammenti.core.update(true);
    };
    c.addEventListener("update", muove);
    c.addEventListener("rest", ferma);
    this.#smonta.push(() => {
      c.removeEventListener("update", muove);
      c.removeEventListener("rest", ferma);
    });
  }

  tema(tema: Tema): void {
    this.mondo.scene.three.background = new THREE.Color(SFONDO[tema]);
    this.sveglia();
  }

  // ---- modelli -------------------------------------------------------------------------------
  async carica(id: string, dati: ArrayBuffer, avanzamento?: (quota: number) => void): Promise<{
    geometria: number[];
    albero: NodoAlbero | null;
  }> {
    const m = await this.frammenti.core.load(dati, {
      modelId: id,
      camera: this.mondo.camera.three,
      onProgress: (e) => {
        const p = (e as { progress?: number }).progress;
        if (typeof p === "number") avanzamento?.(p > 1 ? p / 100 : p);
      },
    });
    const [geometria, albero] = await Promise.all([
      m.getItemsIdsWithGeometry(),
      m.getSpatialStructure().catch(() => null),
    ]);
    this.sveglia(1500);
    return { geometria, albero: albero ? ripulisci(albero) : null };
  }
  /** Classe degli elementi con geometria che l'indice non elenca (aperture, elementi virtuali…). */
  async classiDi(id: string, cercati: Set<number>): Promise<Map<number, string>> {
    const r = new Map<number, string>();
    if (!cercati.size) return r;
    const per = (await this.#modello(id)?.getItemsOfCategories([/.*/])) ?? {};
    for (const [classe, ids] of Object.entries(per)) for (const x of ids) if (cercati.has(x)) r.set(x, classe);
    return r;
  }
  /** Nomi degli elementi non elencati nell'indice (progetto, sito, edificio…). */
  async nomi(id: string, ids: number[]): Promise<Map<number, string>> {
    const r = new Map<number, string>();
    const dati = (await this.#modello(id)?.getItemsData(ids, { attributesDefault: true })) ?? [];
    dati.forEach((d, i) => {
      const v = (campo: string) => {
        const x = d[campo];
        return x && !Array.isArray(x) && "value" in x && x.value ? String(x.value) : "";
      };
      r.set(ids[i], v("LongName") || v("Name"));
    });
    return r;
  }
  async scarica(id: string): Promise<void> {
    await this.frammenti.core.disposeModel(id);
    this.sveglia();
  }
  #modello(id: string): FRAGS.FragmentsModel | undefined {
    return this.frammenti.list.get(id);
  }

  // ---- disegno (chiamato dalla scena) ----------------------------------------------------------
  async mostra(id: string, ids: number[], visibile: boolean): Promise<void> {
    await this.#modello(id)?.setVisible(ids, visibile);
  }
  async stile(id: string, ids: number[], stile: Stile | null): Promise<void> {
    const m = this.#modello(id);
    if (!m) return;
    await m.resetHighlight(ids);
    if (!stile) return;
    const proprieta = ["opacity", "transparent", "depthWrite"];
    if (stile.colore) proprieta.push("color");
    await m.highlight(ids, {
      color: new THREE.Color(stile.colore ?? "#808080"),
      opacity: stile.opacita,
      transparent: stile.opacita < 1,
      depthWrite: stile.opacita >= 1,
      renderedFaces: FRAGS.RenderedFaces.TWO,
      preserveOriginalMaterial: true,
      _explicitProps: proprieta,
      customId: `aura-${stile.colore ?? "proprio"}-${stile.opacita}`,
    });
  }
  async ridisegna(): Promise<void> {
    await this.frammenti.core.update(true);
    this.sveglia(1000);
    this.suVisibilita?.();
  }

  // ---- scelta con il puntatore -----------------------------------------------------------------
  async colpisci(x: number, y: number): Promise<Colpo | null> {
    const r = this.contenitore.getBoundingClientRect();
    const posizione = new THREE.Vector2(((x - r.left) / r.width) * 2 - 1, -((y - r.top) / r.height) * 2 + 1);
    const c = (await this.componenti.get(OBC.Raycasters).get(this.mondo).castRay({ position: posizione, items: [] })) as
      | (THREE.Intersection & { localId?: number; fragments?: FRAGS.FragmentsModel })
      | null;
    if (!c || c.localId == null || !c.fragments) return null;
    return { versione: c.fragments.modelId, id: c.localId, punto: c.point, normale: c.normal ?? null };
  }

  /** Il punto del modello sotto il puntatore, agganciato a vertici e spigoli vicini (rilievi e piante DXF). */
  async aggancia(x: number, y: number): Promise<THREE.Vector3 | null> {
    const r = this.contenitore.getBoundingClientRect();
    const raggi = this.componenti.get(OBC.Raycasters).get(this.mondo);
    const cam = this.mondo.camera.three;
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
    return scelto;
  }

  // ---- ingombri e camera -----------------------------------------------------------------------
  async riquadro(elementi?: IdPerModello): Promise<THREE.Box3> {
    const b = new THREE.Box3();
    if (elementi) {
      for (const [id, ids] of elementi) {
        const m = this.#modello(id);
        if (m && ids.length) b.union(await m.getMergedBox(ids));
      }
    } else for (const m of this.frammenti.list.values()) b.union(m.box);
    if (!elementi && b.isEmpty() && this.riquadroAltro) b.copy(this.riquadroAltro());
    return b;
  }
  /** Coordinate dell'IFC del primo modello (metri, Z in alto) di un punto della scena. */
  puntoIfc(v: THREE.Vector3): [number, number, number] {
    return versoIfc(v.clone().applyMatrix4(this.frammenti.baseCoordinationMatrix.clone().invert()));
  }
  puntoScena(v: readonly number[]): THREE.Vector3 {
    return daIfc(v).applyMatrix4(this.frammenti.baseCoordinationMatrix);
  }
  direzioneIfc(v: THREE.Vector3): [number, number, number] {
    const m = new THREE.Matrix3().setFromMatrix4(this.frammenti.baseCoordinationMatrix.clone().invert());
    return versoIfc(v.clone().applyMatrix3(m).normalize());
  }
  direzioneScena(v: readonly number[]): THREE.Vector3 {
    const m = new THREE.Matrix3().setFromMatrix4(this.frammenti.baseCoordinationMatrix);
    return daIfc(v).applyMatrix3(m).normalize();
  }
  riquadroIfc(b: THREE.Box3): Riquadro {
    const a = this.puntoIfc(b.min);
    const c = this.puntoIfc(b.max);
    return [
      Math.min(a[0], c[0]), Math.min(a[1], c[1]), Math.min(a[2], c[2]),
      Math.max(a[0], c[0]), Math.max(a[1], c[1]), Math.max(a[2], c[2]),
    ];
  }

  /** Riquadri dei singoli elementi (se sono pochi): insieme danno un'inquadratura più stretta di uno solo. */
  async #riquadri(elementi: IdPerModello): Promise<THREE.Box3[]> {
    const r: THREE.Box3[] = [];
    for (const [id, ids] of elementi) {
      const m = this.#modello(id);
      if (!m || !ids.length) continue;
      if (ids.length > 200) r.push(await m.getMergedBox(ids));
      else r.push(...(await m.getBoxes(ids)));
    }
    return r.filter((b) => !b.isEmpty());
  }
  /**
   * Guarda lungo [verso] dal punto più vicino da cui tutti i vertici dei riquadri sono in vista.
   * [margine] 1,1 lascia un decimo di bordo.
   */
  async #guarda(riquadri: THREE.Box3[], verso: THREE.Vector3, margine: number, animata: boolean): Promise<void> {
    if (!riquadri.length) return;
    // se lo spazio del modello è appena cambiato (pannelli), la libreria lo sa al disegno dopo
    await new Promise((f) => setTimeout(f, 40));
    const { camera } = this.mondo;
    const c = camera.controls;
    const l = Math.max(1, this.contenitore.clientWidth) / Math.max(1, this.contenitore.clientHeight);
    const avanti = verso.clone().normalize();
    const destra = new THREE.Vector3().crossVectors(avanti, new THREE.Vector3(0, 1, 0));
    if (destra.lengthSq() < 1e-8) destra.set(1, 0, 0);
    destra.normalize();
    const su = new THREE.Vector3().crossVectors(destra, avanti);
    const ty = Math.tan(THREE.MathUtils.degToRad(camera.threePersp.fov) / 2) / margine;
    const tx = ty * l;
    // Con la camera in (cx, cy, cz) un punto si vede se |x − cx| ≤ tx·(z − cz): sono due rette per asse, e il
    // punto più avanzato che le rispetta tutte è dove si incontrano le più severe.
    const x = [Infinity, -Infinity], y = [Infinity, -Infinity], z = [Infinity, -Infinity];
    let [ax, bx, ay, by] = [-Infinity, Infinity, -Infinity, Infinity];
    const v = new THREE.Vector3();
    for (const b of riquadri) {
      for (let i = 0; i < 8; i++) {
        v.set(i & 1 ? b.max.x : b.min.x, i & 2 ? b.max.y : b.min.y, i & 4 ? b.max.z : b.min.z);
        const [px, py, pz] = [v.dot(destra), v.dot(su), v.dot(avanti)];
        x[0] = Math.min(x[0], px); x[1] = Math.max(x[1], px);
        y[0] = Math.min(y[0], py); y[1] = Math.max(y[1], py);
        z[0] = Math.min(z[0], pz); z[1] = Math.max(z[1], pz);
        ax = Math.max(ax, px - tx * pz); bx = Math.min(bx, px + tx * pz);
        ay = Math.max(ay, py - ty * pz); by = Math.min(by, py + ty * pz);
      }
    }
    const mosse: Promise<unknown>[] = [c.setFocalOffset(0, 0, 0, animata)];
    let [cx, cy, cz] = [(ax + bx) / 2, (ay + by) / 2, Math.min((bx - ax) / (2 * tx), (by - ay) / (2 * ty), z[0] - 0.5)];
    if (this.ortografica) {
      const t = camera.threeOrtho;
      [cx, cy, cz] = [(x[0] + x[1]) / 2, (y[0] + y[1]) / 2, z[0] - Math.max(5, z[1] - z[0])];
      mosse.push(c.zoomTo(Math.min((t.right - t.left) / Math.max(0.5, x[1] - x[0]), (t.top - t.bottom) / Math.max(0.5, y[1] - y[0])) / margine, animata));
    }
    const o = destra.clone().multiplyScalar(cx).addScaledVector(su, cy).addScaledVector(avanti, cz);
    const p = o.clone().addScaledVector(avanti, Math.max(0.5, (z[0] + z[1]) / 2 - cz));
    this.sveglia(1500);
    mosse.push(c.setLookAt(o.x, o.y, o.z, p.x, p.y, p.z, animata));
    await Promise.all(mosse);
    await this.frammenti.core.update(true);
  }
  async inquadra(elementi?: IdPerModello, animata = true): Promise<void> {
    const verso = this.mondo.camera.three.getWorldDirection(new THREE.Vector3());
    if (elementi) return this.#guarda(await this.#riquadri(elementi), verso, 1.25, animata);
    const b = await this.riquadro();
    if (!b.isEmpty()) await this.#guarda([b], verso, 1.1, animata);
  }
  async inquadraRiquadro(b: THREE.Box3): Promise<void> {
    if (b.isEmpty()) return;
    if (this.navigazione !== "orbita") await this.naviga("orbita");
    await this.#guarda([b], this.mondo.camera.three.getWorldDirection(new THREE.Vector3()), 1.05, true);
  }
  async vista(v: VistaNota, animata = true): Promise<void> {
    if (this.navigazione !== "orbita") await this.naviga("orbita");
    const b = await this.riquadro();
    if (b.isEmpty()) return;
    const verso = {
      assonometria: [-0.72, -0.62, -0.78], alto: [0, -1, -0.0001], fronte: [0, 0, -1], retro: [0, 0, 1],
      sinistra: [1, 0, 0], destra: [-1, 0, 0],
    }[v];
    await this.#guarda([b], new THREE.Vector3(...verso), 1.1, animata);
  }
  get ortografica(): boolean {
    return this.mondo.camera.projection.current === "Orthographic";
  }
  async proiezione(ortografica: boolean): Promise<void> {
    if (ortografica === this.ortografica) return;
    if (ortografica && this.navigazione === "persona") await this.naviga("orbita");
    this.sveglia(1500);
    await this.mondo.camera.projection.set(ortografica ? "Orthographic" : "Perspective");
    await this.frammenti.core.update(true);
  }
  async naviga(n: Navigazione): Promise<void> {
    if (n === "persona" && this.ortografica) await this.mondo.camera.projection.set("Perspective");
    this.navigazione = n;
    this.#tasti.clear();
    this.mondo.camera.set(n === "persona" ? "FirstPerson" : n === "pianta" ? "Plan" : "Orbit");
    this.sveglia();
  }
  /** Tasti per camminare in prima persona; restituisce true se il tasto è stato usato. */
  tasto(codice: string, premuto: boolean): boolean {
    if (this.navigazione !== "persona") return false;
    if (!["KeyW", "KeyA", "KeyS", "KeyD", "KeyQ", "KeyE", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"].includes(codice)) {
      return false;
    }
    if (premuto) this.#tasti.add(codice);
    else this.#tasti.delete(codice);
    return true;
  }
  fermaTasti(): void {
    this.#tasti.clear();
  }
  #cammina(): void {
    const c = this.mondo.camera.controls;
    const t = this.#tasti;
    const passo = 0.07;
    const avanti = (t.has("KeyW") || t.has("ArrowUp") ? 1 : 0) - (t.has("KeyS") || t.has("ArrowDown") ? 1 : 0);
    const lato = (t.has("KeyD") ? 1 : 0) - (t.has("KeyA") ? 1 : 0);
    const gira = (t.has("ArrowLeft") ? 1 : 0) - (t.has("ArrowRight") ? 1 : 0);
    const su = (t.has("KeyE") ? 1 : 0) - (t.has("KeyQ") ? 1 : 0);
    if (avanti) void c.forward(avanti * passo, false);
    if (lato) void c.truck(lato * passo, 0, false);
    if (su) void c.elevate(su * passo, false);
    if (gira) void c.rotate(gira * 0.025, 0, false);
    this.sveglia();
  }
  /** Porta l'occhio all'altezza di una persona in un punto della scena. */
  async entra(punto: THREE.Vector3): Promise<void> {
    const c = this.mondo.camera.controls;
    const dir = this.mondo.camera.three.getWorldDirection(new THREE.Vector3());
    dir.y = 0;
    if (dir.lengthSq() < 1e-6) dir.set(0, 0, -1);
    dir.normalize();
    const occhio = punto.clone().add(new THREE.Vector3(0, 1.6, 0));
    this.sveglia(1500);
    await c.setLookAt(occhio.x, occhio.y, occhio.z, occhio.x + dir.x, occhio.y, occhio.z + dir.z, false);
  }

  camera(): DatiCamera {
    const c = this.mondo.camera.controls;
    return {
      proiezione: this.ortografica ? "ortografica" : "prospettica",
      posizione: this.puntoIfc(c.getPosition(new THREE.Vector3())),
      bersaglio: this.puntoIfc(c.getTarget(new THREE.Vector3())),
      zoom: this.mondo.camera.three.zoom,
    };
  }
  async impostaCamera(d: DatiCamera, animata = true): Promise<void> {
    if (this.navigazione !== "orbita") await this.naviga("orbita");
    await this.proiezione(d.proiezione === "ortografica");
    const p = this.puntoScena(d.posizione);
    const b = this.puntoScena(d.bersaglio);
    this.sveglia(1500);
    const c = this.mondo.camera.controls;
    void c.zoomTo(d.zoom || 1, animata);
    await c.setLookAt(p.x, p.y, p.z, b.x, b.y, b.z, animata);
    await this.frammenti.core.update(true);
  }

  /** L'immagine si legge nello stesso giro del disegno: dopo il browser svuota il buffer. */
  async immagine(largaMax = 1600): Promise<string> {
    await this.frammenti.core.update(true);
    const r = this.mondo.renderer!;
    r.three.render(this.mondo.scene.three, this.mondo.camera.three);
    const da = r.three.domElement;
    const k = Math.min(1, largaMax / da.width);
    const a = document.createElement("canvas");
    a.width = Math.max(1, Math.round(da.width * k));
    a.height = Math.max(1, Math.round(da.height * k));
    a.getContext("2d")!.drawImage(da, 0, 0, a.width, a.height);
    return a.toDataURL("image/png");
  }

  chiudi(): void {
    cancelAnimationFrame(this.#passo);
    for (const f of this.#smonta) f();
    this.componenti.dispose();
  }
}

/** La libreria alterna nodi di categoria e nodi di elemento: qui restano i soli elementi. */
export function ripulisci(radice: FRAGS.SpatialTreeItem): NodoAlbero | null {
  const figliDi = (n: FRAGS.SpatialTreeItem, classe: string, dove: NodoAlbero[]): void => {
    const pila: [FRAGS.SpatialTreeItem, string, NodoAlbero[]][] = [[n, classe, dove]];
    while (pila.length) {
      const [x, c, r] = pila.pop()!;
      if (x.localId == null) {
        for (const f of x.children ?? []) pila.push([f, x.category ?? c, r]);
        continue;
      }
      const nodo: NodoAlbero = { id: x.localId, classe: x.category ?? c, figli: [] };
      r.push(nodo);
      for (const f of x.children ?? []) pila.push([f, "", nodo.figli]);
    }
  };
  const fuori: NodoAlbero[] = [];
  figliDi(radice, "", fuori);
  return fuori[0] ?? null;
}
