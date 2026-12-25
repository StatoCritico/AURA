import type { ElementoIndice, Indice, VersioneAperta } from "../tipi";
import { chiaveClasse, SPENTE_ALL_APERTURA } from "./classi_it";

/** Albero di scomposizione letto dai Fragments, già ripulito dai nodi di sola categoria. */
export interface NodoAlbero {
  id: number;
  classe: string;
  figli: NodoAlbero[];
}

/** Una coppia classe + tipo di un modello: la foglia dell'albero delle classi. */
export interface VoceTipo {
  classe: string;
  tipo: string;
  /** chiave stabile per le viste salvate */
  chiave: string;
  elementi: number[];
}

export const SENZA_TIPO = "(senza tipo)";

/**
 * Un modello aperto. Gli elementi si indicano con la loro posizione nell'elenco (numeri piccoli
 * e contigui): con centomila elementi gli insiemi e gli array tipizzati restano leggeri.
 */
export class Modello {
  readonly id: string;
  titolo: string;
  disciplina: string;
  readonly elementi: ElementoIndice[];
  readonly piani: NonNullable<Indice["piani"]>;
  readonly schema: string;
  readonly albero: NodoAlbero | null;
  readonly geometria: Uint8Array;
  readonly voci: VoceTipo[] = [];
  /** posizione elemento → posizione in `voci` */
  readonly voceDi: Int32Array;
  /** posizione elemento → posizioni degli insiemi che lo contengono (scala → rampe) */
  readonly insiemiDi = new Map<number, number[]>();
  /** posizione dell'insieme → elementi con geometria che contiene */
  readonly contenutoDi = new Map<number, number[]>();
  readonly #perId = new Map<number, number>();
  readonly #perGuid = new Map<string, number>();
  readonly #pianoDi: Int32Array;

  constructor(v: VersioneAperta, indice: Indice, albero: NodoAlbero | null, idConGeometria: number[],
    mancanti: ElementoIndice[]) {
    this.id = v.id;
    this.titolo = v.titolo || "Modello";
    this.disciplina = v.disciplina || "altro";
    this.schema = indice.schema ?? "";
    this.elementi = mancanti.length ? indice.elementi.concat(mancanti) : indice.elementi;
    this.piani = [...(indice.piani ?? [])].sort((a, b) => (a.quota ?? 0) - (b.quota ?? 0));
    this.albero = albero;
    const n = this.elementi.length;
    this.elementi.forEach((e, i) => {
      this.#perId.set(e.id, i);
      if (e.guid) this.#perGuid.set(e.guid, i);
    });
    this.geometria = new Uint8Array(n);
    for (const id of idConGeometria) {
      const i = this.#perId.get(id);
      if (i !== undefined) this.geometria[i] = 1;
    }
    this.#pianoDi = new Int32Array(n).fill(-1);
    const piano = new Map<string, number>();
    this.piani.forEach((p, i) => {
      piano.set(p.nome, i);
      piano.set(p.guid, i);
      piano.set(String(p.id), i);
    });
    this.elementi.forEach((e, i) => {
      if (e.piano != null) this.#pianoDi[i] = piano.get(String(e.piano)) ?? -1;
    });
    if (albero) this.#leggiInsiemi(albero, []);

    this.voceDi = new Int32Array(n).fill(-1);
    const codici = new Map<string, number>();
    for (let i = 0; i < n; i++) {
      if (!this.geometria[i] && !this.contenutoDi.has(i)) continue;
      const e = this.elementi[i];
      const classe = chiaveClasse(e.classe);
      const tipo = e.tipo || SENZA_TIPO;
      const chiave = `${classe}|${tipo}`;
      let c = codici.get(chiave);
      if (c === undefined) {
        c = this.voci.length;
        codici.set(chiave, c);
        this.voci.push({ classe, tipo, chiave, elementi: [] });
      }
      this.voceDi[i] = c;
      this.voci[c].elementi.push(i);
    }
  }

  /** Un insieme (scala, facciata…) spesso non ha geometria sua: la hanno le sue parti. */
  #leggiInsiemi(nodo: NodoAlbero, sopra: number[]): void {
    // ricorsione evitata: alcuni modelli hanno scomposizioni molto profonde
    const pila: [NodoAlbero, number[]][] = [[nodo, sopra]];
    while (pila.length) {
      const [x, insiemi] = pila.pop()!;
      const i = this.#perId.get(x.id);
      let sotto = insiemi;
      if (i !== undefined) {
        if (insiemi.length) {
          this.insiemiDi.set(i, insiemi);
          if (this.geometria[i]) {
            for (const k of insiemi) {
              const c = this.contenutoDi.get(k);
              if (c) c.push(i);
              else this.contenutoDi.set(k, [i]);
            }
          }
        }
        if (x.figli.length && !SPAZIALI.has(chiaveClasse(x.classe))) sotto = [...insiemi, i];
      }
      for (const f of x.figli) pila.push([f, sotto]);
    }
  }

  posizione(id: number): number | undefined {
    return this.#perId.get(id);
  }
  posizioneGuid(guid: string): number | undefined {
    return this.#perGuid.get(guid);
  }
  pianoDi(i: number): string {
    const p = this.#pianoDi[i];
    if (p >= 0) return this.piani[p].nome;
    const v = this.elementi[i].piano;
    return v == null ? "" : String(v);
  }
  /** Gli elementi disegnabili corrispondenti: un insieme diventa le sue parti. */
  disegnabili(posizioni: Iterable<number>): Set<number> {
    const s = new Set<number>();
    for (const i of posizioni) {
      if (this.geometria[i]) s.add(i);
      for (const k of this.contenutoDi.get(i) ?? []) s.add(k);
    }
    return s;
  }
  idDi(posizioni: Iterable<number>): number[] {
    const r: number[] = [];
    for (const i of posizioni) r.push(this.elementi[i].id);
    return r;
  }
  nome(i: number): string {
    const e = this.elementi[i];
    return e.nome || e.codice || e.tipo || `#${e.id}`;
  }
  /** Le voci spente quando il modello si apre. */
  vociSpenteIniziali(): number[] {
    return this.voci.flatMap((v, i) => (SPENTE_ALL_APERTURA.has(v.classe) ? [i] : []));
  }
}

const SPAZIALI = new Set([
  "IFCPROJECT", "IFCSITE", "IFCBUILDING", "IFCBUILDINGSTOREY", "IFCSPACE", "IFCSPATIALZONE", "IFCFACILITY",
  "IFCFACILITYPART", "IFCBRIDGE", "IFCBRIDGEPART", "IFCROAD", "IFCROADPART", "IFCRAILWAY", "IFCRAILWAYPART",
]);
export const eSpaziale = (classe: string): boolean => SPAZIALI.has(chiaveClasse(classe));

/** Riferimento interno a un elemento: modello + posizione. */
export type Insieme = Map<string, Set<number>>;

export const vuoto = (s: Insieme | null | undefined): boolean => {
  if (!s) return true;
  for (const x of s.values()) if (x.size) return false;
  return true;
};
export const quanti = (s: Insieme): number => {
  let n = 0;
  for (const x of s.values()) n += x.size;
  return n;
};
export function aggiungi(s: Insieme, modello: string, i: number): void {
  const x = s.get(modello);
  if (x) x.add(i);
  else s.set(modello, new Set([i]));
}
