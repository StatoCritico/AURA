import * as OBF from "@thatopen/components-front";
import * as THREE from "three";
import type { IdPerModello, Motore } from "./motore";

export type TipoMisura = "lunghezza" | "bordo" | "area" | "faccia" | "angolo" | "volume";

export interface VoceMisura {
  tipo: "lunghezza" | "area" | "angolo" | "volume";
  valore: string;
  togli: () => void;
}

const numero = (v: number, cifre = 2) =>
  v.toLocaleString("it-IT", { minimumFractionDigits: cifre, maximumFractionDigits: cifre });

/** Misure della libreria con unità e numeri italiani; il volume somma gli elementi toccati. */
export class Misure {
  attiva: TipoMisura | null = null;
  suCambio: (() => void) | null = null;
  /** elementi toccati con lo strumento volume */
  volume: { elementi: IdPerModello; valore: number } = { elementi: new Map(), valore: 0 };

  #lunghezza: OBF.LengthMeasurement;
  #area: OBF.AreaMeasurement;
  #angolo: OBF.AngleMeasurement;

  constructor(private readonly motore: Motore) {
    OBF.Measurement.valueFormatter = (v) => numero(v);
    const c = motore.componenti;
    this.#lunghezza = c.get(OBF.LengthMeasurement);
    this.#area = c.get(OBF.AreaMeasurement);
    this.#angolo = c.get(OBF.AngleMeasurement);
    const colore = new THREE.Color("#1f4e79");
    for (const m of [this.#lunghezza, this.#area, this.#angolo]) {
      m.world = motore.mondo;
      m.color = colore;
      m.pickerSize = 9;
      // con modelli grandi un tocco per ogni movimento del mouse è troppo: si aggancia da fermi
      m.pickMode = OBF.MeasurementPickMode.MOUSE_STOP;
      m.delay = 60;
      const avvisa = () => {
        motore.sveglia();
        this.suCambio?.();
      };
      (m.list.onItemAdded as unknown as { add(f: () => void): void }).add(avvisa);
      (m.list.onItemDeleted as unknown as { add(f: () => void): void }).add(avvisa);
      (m.list.onCleared as unknown as { add(f: () => void): void }).add(avvisa);
    }
  }

  usa(tipo: TipoMisura | null): void {
    for (const m of [this.#lunghezza, this.#area, this.#angolo]) if (m.enabled) m.enabled = false;
    this.attiva = tipo;
    if (tipo === "lunghezza" || tipo === "bordo") {
      this.#lunghezza.mode = tipo === "bordo" ? "edge" : "free";
      this.#lunghezza.enabled = true;
    } else if (tipo === "area" || tipo === "faccia") {
      this.#area.mode = tipo === "faccia" ? "face" : "free";
      this.#area.enabled = true;
    } else if (tipo === "angolo") this.#angolo.enabled = true;
    this.motore.sveglia();
    this.suCambio?.();
  }
  #strumento() {
    switch (this.attiva) {
      case "lunghezza":
      case "bordo":
        return this.#lunghezza;
      case "area":
      case "faccia":
        return this.#area;
      case "angolo":
        return this.#angolo;
      default:
        return null;
    }
  }
  async tocca(x: number, y: number): Promise<void> {
    if (this.attiva === "volume") {
      const c = await this.motore.colpisci(x, y);
      if (!c) return;
      const ids = new Set(this.volume.elementi.get(c.versione));
      if (!ids.delete(c.id)) ids.add(c.id);
      this.volume.elementi.set(c.versione, [...ids]);
      let v = 0;
      for (const [id, l] of this.volume.elementi) {
        if (l.length) v += (await this.motore.frammenti.list.get(id)?.getItemsVolume(l)) ?? 0;
      }
      this.volume.valore = v;
      this.suCambio?.();
      return;
    }
    await this.#strumento()?.create();
    this.motore.sveglia();
  }
  /** Chiude l'area in corso (Invio o doppio clic). */
  concludi(): void {
    if (this.attiva === "area") this.#area.endCreation();
    this.motore.sveglia();
  }
  annulla(): void {
    this.#strumento()?.cancelCreation();
    this.motore.sveglia();
  }
  azzeraVolume(): void {
    this.volume = { elementi: new Map(), valore: 0 };
    this.suCambio?.();
  }
  voci(): VoceMisura[] {
    const r: VoceMisura[] = [];
    for (const l of this.#lunghezza.list) {
      r.push({ tipo: "lunghezza", valore: `${numero(l.distance())} m`, togli: () => this.#lunghezza.list.delete(l) });
    }
    for (const a of this.#area.list) {
      r.push({ tipo: "area", valore: `${numero(a.rawValue)} m²`, togli: () => this.#area.list.delete(a) });
    }
    for (const a of this.#angolo.list) {
      r.push({ tipo: "angolo", valore: `${numero(a.value, 1)}°`, togli: () => this.#angolo.list.delete(a) });
    }
    return r;
  }
  togliTutte(): void {
    this.#lunghezza.list.clear();
    this.#area.list.clear();
    this.#angolo.list.clear();
    this.azzeraVolume();
    this.motore.sveglia();
  }
}
