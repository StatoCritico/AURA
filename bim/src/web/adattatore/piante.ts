import * as OBC from "@thatopen/components";
import * as THREE from "three";
import type { Motore } from "./motore";

export type Prospetto = "fronte" | "retro" | "sinistra" | "destra";
export type Richiesta =
  /** quote nella scena (metri, Y in alto) */
  | { tipo: "pianta"; taglio: number; sotto: number }
  | { tipo: "prospetto"; lato: Prospetto };

export const STRATI = {
  sezione: "AURA_SEZIONE",
  proiezione: "AURA_PROIEZIONE",
  nascoste: "AURA_NASCOSTE",
  quote: "AURA_QUOTE",
} as const;

export interface Quota {
  uuid: string;
  a: [number, number];
  b: [number, number];
  distanza: number;
}
/** Disegno piano in metri: x verso destra, y verso il basso (come lo schermo). */
export interface Tracciato {
  sezione: Float32Array;
  proiezione: Float32Array;
  nascoste: Float32Array;
  riquadro: [number, number, number, number];
}

const DIREZIONI: Record<Prospetto, [number, number, number]> = {
  fronte: [0, 0, -1], retro: [0, 0, 1], sinistra: [1, 0, 0], destra: [-1, 0, 0],
};

/** Piante e prospetti con le linee nascoste tolte, quote ed export DXF della libreria. */
export class Piante {
  #tecnici: OBC.TechnicalDrawings;
  #quote: OBC.LinearAnnotations;
  #disegno: OBC.TechnicalDrawing | null = null;

  constructor(private readonly motore: Motore, private readonly visibili: (modello: string) => number[]) {
    const c = motore.componenti;
    this.#tecnici = c.get(OBC.TechnicalDrawings);
    this.#quote = this.#tecnici.use(OBC.LinearAnnotations);
    const base = this.#quote.styles.get("default")!;
    this.#quote.styles.set("default", {
      ...base, color: 0x1f4e79, fontSize: 0.18, tickSize: 0.12, textOffset: 0.08,
      unit: { factor: 1, suffix: "m" },
    });
  }

  async genera(r: Richiesta, avanzamento?: (testo: string, quota?: number) => void): Promise<Tracciato> {
    this.chiudi();
    const d = this.#tecnici.create(this.motore.mondo);
    this.#disegno = d;
    d.three.visible = false; // si guarda nella tavola, non nel 3D
    d.layers.create(STRATI.sezione, { material: new THREE.LineBasicMaterial({ color: 0x000000 }) });
    d.layers.create(STRATI.proiezione, { material: new THREE.LineBasicMaterial({ color: 0x5b6472 }) });
    d.layers.create(STRATI.nascoste, { material: new THREE.LineBasicMaterial({ color: 0xa0a6ad }), visible: false });
    d.layers.create(STRATI.quote, { material: new THREE.LineBasicMaterial({ color: 0x1f4e79 }) });

    const b = await this.motore.riquadro();
    if (b.isEmpty()) throw new Error("Nessun modello aperto.");
    const elementi: OBC.ModelIdMap = {};
    for (const id of this.motore.frammenti.list.keys()) {
      const v = this.visibili(id);
      if (v.length) elementi[id] = new Set(v);
    }
    if (!Object.keys(elementi).length) throw new Error("Nessun elemento visibile da disegnare.");

    if (r.tipo === "pianta") {
      // il DXF esce nelle coordinate dell'IFC, così si sovrappone agli altri disegni; con coordinate
      // geografiche la precisione dei numeri non basterebbe: lì resta vicino all'origine
      const o = this.motore.puntoScena([0, 0, 0]);
      const vicino = Math.abs(o.x) < 1000 && Math.abs(o.z) < 1000;
      d.three.position.set(vicino ? o.x : 0, r.taglio, vicino ? o.z : 0);
      d.far = Math.max(0.1, r.taglio - r.sotto);
      d.three.updateWorldMatrix(true, true);
      avanzamento?.("Taglio degli elementi…");
      await this.#taglia(d, new THREE.Plane(new THREE.Vector3(0, -1, 0), r.taglio), elementi);
    } else {
      const v = new THREE.Vector3(...DIREZIONI[r.lato]);
      d.orientTo(v);
      const c = b.getCenter(new THREE.Vector3());
      const m = b.getSize(new THREE.Vector3());
      const profondo = Math.abs(v.x) > 0.5 ? m.x : m.z;
      d.three.position.copy(c).addScaledVector(v, -(profondo / 2 + 0.5));
      d.far = profondo + 1;
      d.three.updateWorldMatrix(true, true);
    }

    const proiettore = this.motore.componenti.get(OBC.EdgeProjector);
    proiettore.generator.angleThreshold = 40;
    // il calcolo su WebGPU, se la scheda non c'è, ripiega su WebGL2 e sbaglia senza dirlo: si usa il processore
    proiettore.generator.useWebGPU = false;
    // un punto ogni 5 cm, meno fitto sugli edifici grandi
    const lungo = Math.max(b.max.x - b.min.x, b.max.z - b.min.z);
    proiettore.cullerPixelsPerMeter = Math.max(0.05, lungo / 2000);
    await d.addProjectionFromItems(elementi, {
      layers: { visible: STRATI.proiezione, hidden: STRATI.nascoste },
      onProgress: (_t, q) => avanzamento?.("Proiezione degli spigoli…", q),
    });
    this.motore.sveglia();
    if (this.#disegno !== d) throw new Error("Disegno annullato.");
    return this.#leggi(d);
  }

  async #taglia(d: OBC.TechnicalDrawing, piano: THREE.Plane, elementi: OBC.ModelIdMap): Promise<void> {
    for (const [id, ids] of Object.entries(elementi)) {
      const m = this.motore.frammenti.list.get(id);
      if (!m) continue;
      m.object.updateWorldMatrix(true, false);
      const s = await m.getSection(piano.clone().applyMatrix4(m.object.matrixWorld.clone().invert()), [...ids]);
      const usati = Math.min(s.buffer.length, s.index * 3);
      if (usati < 6) continue;
      const g = new THREE.BufferGeometry();
      g.setAttribute("position", new THREE.BufferAttribute(s.buffer.slice(0, usati), 3));
      const l = new THREE.LineSegments(g);
      l.applyMatrix4(m.object.matrixWorld);
      d.addProjectionLines(OBC.TechnicalDrawing.toDrawingSpace(l, d), STRATI.sezione);
      g.dispose();
    }
  }

  #leggi(d: OBC.TechnicalDrawing): Tracciato {
    const per: Record<string, number[][]> = {};
    const q: [number, number, number, number] = [Infinity, Infinity, -Infinity, -Infinity];
    d.three.traverse((o) => {
      if (!(o instanceof THREE.LineSegments) || o.userData.isDimension) return;
      const strato = String(o.userData.layer ?? "0");
      const pos = o.geometry.attributes.position as THREE.BufferAttribute;
      const r: number[] = [];
      for (let i = 0; i + 1 < pos.count; i += 2) {
        const x1 = pos.getX(i), y1 = pos.getZ(i), x2 = pos.getX(i + 1), y2 = pos.getZ(i + 1);
        if (Math.abs(x1 - x2) < 1e-4 && Math.abs(y1 - y2) < 1e-4) continue;
        r.push(x1, y1, x2, y2);
        if (strato !== STRATI.nascoste) {
          q[0] = Math.min(q[0], x1, x2);
          q[1] = Math.min(q[1], y1, y2);
          q[2] = Math.max(q[2], x1, x2);
          q[3] = Math.max(q[3], y1, y2);
        }
      }
      (per[strato] ??= []).push(r);
    });
    const unisci = (s: string) => new Float32Array((per[s] ?? []).flat());
    return {
      sezione: unisci(STRATI.sezione),
      proiezione: unisci(STRATI.proiezione),
      nascoste: unisci(STRATI.nascoste),
      riquadro: Number.isFinite(q[0]) ? q : [0, 0, 1, 1],
    };
  }

  aggiungiQuota(a: [number, number], b: [number, number], distanza: number): Quota | null {
    const d = this.#disegno;
    if (!d) return null;
    d.activeLayer = STRATI.quote;
    const q = this.#quote.add(d, {
      pointA: new THREE.Vector3(a[0], 0, a[1]),
      pointB: new THREE.Vector3(b[0], 0, b[1]),
      offset: distanza,
      style: "default",
    });
    return { uuid: q.uuid, a, b, distanza };
  }
  togliQuota(uuid: string): void {
    if (this.#disegno) this.#quote.delete(this.#disegno, [uuid]);
  }
  nascoste(visibili: boolean): void {
    this.#disegno?.layers.setVisibility(STRATI.nascoste, visibili);
  }
  dxf(): string {
    if (!this.#disegno) throw new Error("Prima si genera il disegno.");
    return this.motore.componenti.get(OBC.DxfManager).exporter.export([{ drawing: this.#disegno, viewports: [{}] }]);
  }
  chiudi(): void {
    const d = this.#disegno;
    if (!d) return;
    this.#disegno = null;
    this.#quote.clear([d]);
    this.#tecnici.list.delete(d.uuid);
  }
}
