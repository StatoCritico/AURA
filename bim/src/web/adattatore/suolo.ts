import * as THREE from "three";
import type { FonteMappa } from "../tipi";

export interface Proiezione {
  avanti(p: [number, number]): [number, number];
  indietro(p: [number, number]): [number, number];
}
const RAGGIO = 640; // m: gli edifici arrivano a 600
const VICINO = 260; // fin qui le tessere più fitte
const PROXY = "/api/v1/patrimonio/mappa/tessere";
const LAVORI = 6;

/** Piano a terra con le tessere della mappa o dell'ortofoto (le stesse della mappa di Patrimonio). */
export class Suolo {
  readonly gruppo = new THREE.Group();
  /** anni delle ortofoto trovate qui */
  readonly anni = new Set<number>();
  mancanti = 0;
  #stop = new AbortController();

  constructor(private readonly fonte: FonteMappa, private readonly pr: Proiezione, private readonly nuova: () => void) {}

  async carica(): Promise<void> {
    const fitto = Math.min(18, this.fonte.zoom_max ?? 18), n = 2 ** (fitto - 1);
    const colonna = (lon: number) => ((lon + 180) / 360) * n;
    const riga = (lat: number) => ((1 - Math.asinh(Math.tan((lat * Math.PI) / 180)) / Math.PI) / 2) * n;
    const angolo = (x: number, y: number): [number, number] => this.pr.avanti([(x / n) * 360 - 180, (Math.atan(Math.sinh(Math.PI * (1 - (2 * y) / n))) * 180) / Math.PI]);
    const [o, s] = this.pr.indietro([-RAGGIO, -RAGGIO]), [e, no] = this.pr.indietro([RAGGIO, RAGGIO]);
    const coda: { z: number; x: number; y: number; a: [number, number]; b: [number, number]; d: number }[] = [];
    for (let x = Math.floor(colonna(o)); x <= colonna(e); x++) for (let y = Math.floor(riga(no)); y <= riga(s); y++) {
      const metti = (z: number, k: number, i: number, j: number) => {
        const a = angolo(x + i / k, y + j / k), b = angolo(x + (i + 1) / k, y + (j + 1) / k);
        coda.push({ z, x: x * k + i, y: y * k + j, a, b, d: Math.hypot((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) });
      };
      const a = angolo(x, y), b = angolo(x + 1, y + 1), d = Math.hypot((a[0] + b[0]) / 2, (a[1] + b[1]) / 2);
      if (d > RAGGIO + 80) continue;
      if (d > VICINO) metti(fitto - 1, 1, 0, 0);
      else for (const i of [0, 1]) for (const j of [0, 1]) metti(fitto, 2, i, j);
    }
    coda.sort((p, q) => p.d - q.d); // prima quelle vicine al modello
    const lavora = async () => {
      for (let t = coda.shift(); t; t = coda.shift()) {
        const img = await this.#tessera(t.z, t.x, t.y);
        if (this.#stop.signal.aborted) return img?.close();
        if (!img) this.mancanti++;
        else this.#posa(img, t.a, t.b);
      }
    };
    await Promise.all(Array.from({ length: LAVORI }, lavora));
  }
  async #tessera(z: number, x: number, y: number): Promise<ImageBitmap | null> {
    const { diretta, anni, id } = this.fonte;
    for (const anno of anni?.length ? anni : [null]) {
      const vie = [`${PROXY}/${id}/${z}/${x}/${y}.png${anno ? `?anno=${anno}` : ""}`];
      if (diretta) vie.unshift(diretta.url.replace("{z}", `${z}`).replace("{x}", `${x}`).replace("{y}", `${y}`).replace("{anno}", `${anno ?? ""}`));
      for (const u of vie) {
        try {
          // OpenStreetMap vuole sapere da quale sito arriva la richiesta (solo l'origine)
          const r = await fetch(u, { signal: this.#stop.signal, referrerPolicy: "strict-origin-when-cross-origin", credentials: u.startsWith("/") ? "same-origin" : "omit" });
          if (!r.ok) continue;
          const b = await r.blob();
          if (anno && b.type === "image/png" && b.size < 2000) break; // quell'anno qui non ha volato: si prova il precedente
          const img = await createImageBitmap(b, { imageOrientation: "flipY" });
          if (anno) this.anni.add(anno);
          return img;
        } catch {
          if (this.#stop.signal.aborted) return null;
        }
      }
    }
    return null;
  }
  #posa(img: ImageBitmap, a: [number, number], b: [number, number]): void {
    const t = new THREE.Texture(img as unknown as HTMLImageElement);
    t.flipY = false; // già capovolta: un ImageBitmap non si gira al caricamento
    t.colorSpace = THREE.SRGBColorSpace;
    t.anisotropy = 8;
    t.needsUpdate = true;
    const g = new THREE.PlaneGeometry(b[0] - a[0], a[1] - b[1]).rotateX(-Math.PI / 2);
    const m = new THREE.Mesh(g, new THREE.MeshBasicMaterial({ map: t, polygonOffset: true, polygonOffsetFactor: 4, polygonOffsetUnits: 4 }));
    m.position.set((a[0] + b[0]) / 2, -0.08, -(a[1] + b[1]) / 2);
    this.gruppo.add(m);
    this.nuova();
  }
  chiudi(): void {
    this.#stop.abort();
    for (const m of this.gruppo.children as THREE.Mesh<THREE.BufferGeometry, THREE.MeshBasicMaterial>[]) {
      (m.material.map?.image as ImageBitmap | undefined)?.close?.();
      m.material.map?.dispose();
      m.material.dispose();
      m.geometry.dispose();
    }
    this.gruppo.removeFromParent();
    this.gruppo.clear();
  }
}
