/** PDF vettoriale dei fogli: formati misti nello stesso file, testo selezionabile con i caratteri incorporati, spessori veri, segnalibri.
 *  Scritto qui, senza librerie né servizi: come PittorePdf di tavola.ts, ma di più pagine. */
import urlGrassetto from "../caratteri/roboto-grassetto.ttf?url";
import urlNormale from "../caratteri/roboto-normale.ttf?url";
import { conosciuto, CORPO, larghezzaTesto } from "./caratteri";
import type { Disegni, Foglio } from "./foglio";
import { CARTIGLIO_AURA, type Contorno, disegnaFoglio, type OpzioniDisegno } from "./foglio_disegno";
import { titoloFinestra } from "./foglio_geometria";
import { FORMATI, type Pittore } from "./tavola";

export interface FoglioPdf {
  foglio: Foglio;
  disegni: Disegni;
  contorno: Contorno;
  /** del segnalibro; se manca «numero – titolo» del cartiglio */
  titolo?: string;
}
export interface OpzioniPdf {
  titolo?: string;
  autore?: string;
  colori?: "colori" | "grigi" | "nero";
  /** moltiplica gli spessori delle penne */
  spessori?: number;
  senzaSegnalazioni?: boolean;
  filigrana?: string;
  /** tutto in questo formato (A4…A0), in proporzione; le scale scritte diventano quelle vere */
  formato?: string | null;
  caratteri?: Caratteri;
}
export interface Caratteri { normale: Uint8Array; grassetto: Uint8Array }

let letti: Promise<Caratteri> | null = null;
/** I caratteri delle tavole, serviti da noi: anche il canvas li usa, così lo schermo e il PDF vanno a capo negli stessi punti. */
export function caricaCaratteri(): Promise<Caratteri> {
  const leggi = async (u: string) => {
    const r = await fetch(new URL(u, location.href));
    if (!r.ok) throw new Error("I caratteri delle tavole non si scaricano.");
    return new Uint8Array(await r.arrayBuffer());
  };
  letti ??= Promise.all([leggi(urlNormale), leggi(urlGrassetto)]).then(async ([normale, grassetto]) => {
    if (typeof FontFace !== "undefined" && document.fonts) {
      for (const [b, weight] of [[normale, "400"], [grassetto, "700"]] as const) {
        document.fonts.add(await new FontFace("AURA Tavole", b.slice().buffer, { weight }).load());
      }
    }
    return { normale, grassetto };
  }).catch((e) => { letti = null; throw e; });
  return letti;
}

const PT = 72 / 25.4;
const n2 = (v: number): string => (Math.round(v * 100) / 100).toString();
const testoByte = (s: string): Uint8Array => Uint8Array.from(s, (c) => c.charCodeAt(0) & 255);
const esa = (n: number): string => n.toString(16).padStart(4, "0");
const unicode = (s: string): string => `<FEFF${[...Array(s.length)].map((_, i) => esa(s.charCodeAt(i))).join("")}>`;
async function comprimi(pezzi: Uint8Array[]): Promise<Uint8Array> {
  return new Uint8Array(await new Response(new Blob(pezzi as BlobPart[]).stream().pipeThrough(new CompressionStream("deflate"))).arrayBuffer());
}
async function espandi(b: Uint8Array): Promise<Uint8Array> {
  return new Uint8Array(await new Response(new Blob([b as BlobPart]).stream().pipeThrough(new DecompressionStream("deflate"))).arrayBuffer());
}

/** Quello che serve di un TrueType: dal carattere al disegno, e le larghezze. */
class Tipo {
  readonly #posti = new Map<number, number>();
  readonly #larghezze: number[] = [];
  constructor(readonly nome: string, readonly dati: Uint8Array) {
    const v = new DataView(dati.buffer, dati.byteOffset, dati.byteLength);
    const tavole = new Map<string, number>();
    for (let i = 0; i < v.getUint16(4); i++) {
      const p = 12 + i * 16;
      tavole.set(String.fromCharCode(...dati.subarray(p, p + 4)), v.getUint32(p + 8));
    }
    const unita = v.getUint16(tavole.get("head")! + 18);
    const quanti = v.getUint16(tavole.get("hhea")! + 34);
    const hmtx = tavole.get("hmtx")!;
    for (let i = 0; i < v.getUint16(tavole.get("maxp")! + 4); i++) {
      this.#larghezze.push(Math.round((v.getUint16(hmtx + Math.min(i, quanti - 1) * 4) * 1000) / unita));
    }
    const cmap = tavole.get("cmap")!;
    let s = 0;
    for (let i = 0; i < v.getUint16(cmap + 2) && !s; i++) {
      const q = cmap + v.getUint32(cmap + 4 + i * 8 + 4);
      if (v.getUint16(q) === 4) s = q;
    }
    const n = v.getUint16(s + 6) / 2;
    for (let i = 0; i < n; i++) {
      const fine = v.getUint16(s + 14 + i * 2);
      const inizio = v.getUint16(s + 16 + (n + i) * 2);
      const scarto = v.getUint16(s + 16 + (2 * n + i) * 2);
      const p = s + 16 + (3 * n + i) * 2;
      const lontano = v.getUint16(p);
      for (let c = inizio; c <= fine && c < 0xffff; c++) {
        const g = lontano ? v.getUint16(p + lontano + (c - inizio) * 2) : c;
        if (g || !lontano) this.#posti.set(c, (g + scarto) & 0xffff);
      }
    }
  }
  codici(t: string): string {
    let s = "";
    for (const c of t) s += esa(this.#posti.get((conosciuto(c) ? c : "?").codePointAt(0)!) ?? 0);
    return s;
  }
  get larghezze(): string {
    return `[0 [${this.#larghezze.join(" ")}]]`;
  }
  /** per cercare e copiare il testo: dal disegno al carattere */
  get mappa(): string {
    const voci = [...this.#posti].map(([c, g]) => `<${esa(g)}> <${esa(c)}>`);
    const blocchi: string[] = [];
    for (let i = 0; i < voci.length; i += 100) blocchi.push(`${Math.min(100, voci.length - i)} beginbfchar\n${voci.slice(i, i + 100).join("\n")}\nendbfchar`);
    return `/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def\n`
      + `/CMapName /Adobe-Identity-UCS def\n/CMapType 2 def\n1 begincodespacerange\n<0000> <FFFF>\nendcodespacerange\n${blocchi.join("\n")}\n`
      + "endcmap\nCMapName currentdict /CMap defineresource pop\nend\nend";
  }
}

interface ImmaginePdf { larga: number; alta: number; spazio: string; filtro: string; dati: Uint8Array; alfa: Uint8Array | null }

/** Punti RGBA letti dal browser: per i formati meno comuni e per i JPEG in grigio. */
async function dalBrowser(grezzi: Uint8Array, tipo: string): Promise<{ larga: number; alta: number; punti: Uint8ClampedArray }> {
  if (typeof createImageBitmap === "undefined") throw new Error("Immagine del foglio in un formato non previsto: salvarla come PNG a 8 bit.");
  const i = await createImageBitmap(new Blob([grezzi as BlobPart], { type: `image/${tipo}` }));
  const c = new OffscreenCanvas(i.width, i.height);
  const g = c.getContext("2d")!;
  g.drawImage(i, 0, 0);
  return { larga: i.width, alta: i.height, punti: g.getImageData(0, 0, i.width, i.height).data };
}
async function dalPng(b: Uint8Array): Promise<{ larga: number; alta: number; punti: Uint8ClampedArray } | null> {
  const v = new DataView(b.buffer, b.byteOffset, b.byteLength);
  const larga = v.getUint32(16), alta = v.getUint32(20);
  const [bit, tipo, , , intreccio] = b.subarray(24, 29);
  const canali = ({ 0: 1, 2: 3, 3: 1, 4: 2, 6: 4 } as Record<number, number>)[tipo];
  if (bit !== 8 || intreccio || !canali) return null;
  const idat: Uint8Array[] = [];
  let tavolozza: Uint8Array | null = null, trasparenti: Uint8Array | null = null;
  for (let p = 8; p + 12 <= b.length;) {
    const l = v.getUint32(p);
    const nome = String.fromCharCode(...b.subarray(p + 4, p + 8));
    const corpo = b.subarray(p + 8, p + 8 + l);
    if (nome === "IDAT") idat.push(corpo);
    else if (nome === "PLTE") tavolozza = corpo;
    else if (nome === "tRNS") trasparenti = corpo;
    p += 12 + l;
  }
  if (tipo === 3 && !tavolozza) return null;
  if (tipo !== 3 && trasparenti) return null;
  const tutto = new Uint8Array(idat.reduce((n, x) => n + x.length, 0));
  idat.reduce((p, x) => { tutto.set(x, p); return p + x.length; }, 0);
  const r = await espandi(tutto);
  const passo = larga * canali;
  if (r.length < (passo + 1) * alta) return null;
  const s = new Uint8Array(passo * alta);
  for (let y = 0; y < alta; y++) {
    const filtro = r[y * (passo + 1)];
    for (let x = 0; x < passo; x++) {
      const q = r[y * (passo + 1) + 1 + x];
      const a = x >= canali ? s[y * passo + x - canali] : 0;
      const su = y ? s[(y - 1) * passo + x] : 0;
      const c = x >= canali && y ? s[(y - 1) * passo + x - canali] : 0;
      let k = 0;
      if (filtro === 1) k = a;
      else if (filtro === 2) k = su;
      else if (filtro === 3) k = (a + su) >> 1;
      else if (filtro === 4) {
        const t = a + su - c;
        const [pa, pb, pc] = [Math.abs(t - a), Math.abs(t - su), Math.abs(t - c)];
        k = pa <= pb && pa <= pc ? a : pb <= pc ? su : c;
      }
      s[y * passo + x] = q + k;
    }
  }
  const punti = new Uint8ClampedArray(larga * alta * 4);
  for (let i = 0; i < larga * alta; i++) {
    const p = i * canali, q = i * 4;
    if (tipo === 3) {
      punti.set(tavolozza!.subarray(s[p] * 3, s[p] * 3 + 3), q);
      punti[q + 3] = trasparenti && s[p] < trasparenti.length ? trasparenti[s[p]] : 255;
    } else if (tipo === 2 || tipo === 6) {
      punti.set(s.subarray(p, p + 3), q);
      punti[q + 3] = tipo === 6 ? s[p + 3] : 255;
    } else {
      punti[q] = punti[q + 1] = punti[q + 2] = s[p];
      punti[q + 3] = tipo === 4 ? s[p + 1] : 255;
    }
  }
  return { larga, alta, punti };
}
async function leggiImmagine(url: string, grigi: boolean): Promise<ImmaginePdf> {
  const m = /^data:image\/(png|jpeg);base64,(.+)$/.exec(url);
  if (!m) throw new Error("Immagine del foglio non valida: servono PNG o JPEG.");
  const b = testoByte(atob(m[2]));
  if (m[1] === "jpeg" && !grigi) {
    const v = new DataView(b.buffer);
    for (let p = 2; p + 9 < b.length;) {
      const segno = v.getUint16(p);
      if (segno >= 0xffc0 && segno <= 0xffcf && ![0xffc4, 0xffc8, 0xffcc].includes(segno)) {
        const canali = b[p + 9];
        if (b[p + 4] !== 8 || (canali !== 3 && canali !== 1)) break;
        return { alta: v.getUint16(p + 5), larga: v.getUint16(p + 7), spazio: canali === 1 ? "DeviceGray" : "DeviceRGB", filtro: "DCTDecode", dati: b, alfa: null };
      }
      p += 2 + v.getUint16(p + 2);
    }
  }
  const { larga, alta, punti } = (m[1] === "png" ? await dalPng(b) : null) ?? await dalBrowser(b, m[1]);
  const canali = grigi ? 1 : 3;
  const colori = new Uint8Array(larga * alta * canali);
  const alfa = new Uint8Array(larga * alta);
  let piena = true;
  for (let i = 0; i < larga * alta; i++) {
    const [r, g, z, a] = punti.subarray(i * 4, i * 4 + 4);
    if (grigi) colori[i] = 0.299 * r + 0.587 * g + 0.114 * z;
    else colori.set([r, g, z], i * 3);
    alfa[i] = a;
    if (a !== 255) piena = false;
  }
  return {
    larga, alta, spazio: grigi ? "DeviceGray" : "DeviceRGB", filtro: "FlateDecode", dati: await comprimi([colori]), alfa: piena ? null : await comprimi([alfa]),
  };
}

/** Il file che cresce: oggetti numerati, scritti una volta e dimenticati. */
class Scrittore {
  readonly #pezzi: Uint8Array[] = [];
  readonly #posti: number[] = [0];
  #p = 0;
  constructor() {
    this.#scrivi("%PDF-1.7\n%\u00e2\u00e3\u00cf\u00d3\n");
  }
  #scrivi(x: string | Uint8Array): void {
    const b = typeof x === "string" ? testoByte(x) : x;
    this.#pezzi.push(b);
    this.#p += b.length;
  }
  numero(): number {
    return this.#posti.push(0) - 1;
  }
  oggetto(corpo: string, n = this.numero()): number {
    this.#posti[n] = this.#p;
    this.#scrivi(`${n} 0 obj\n${corpo}\nendobj\n`);
    return n;
  }
  flusso(voci: string, dati: Uint8Array): number {
    const n = this.numero();
    this.#posti[n] = this.#p;
    this.#scrivi(`${n} 0 obj\n<< ${voci} /Length ${dati.length} >>\nstream\n`);
    this.#scrivi(dati);
    this.#scrivi("\nendstream\nendobj\n");
    return n;
  }
  chiudi(radice: number, info: number): Uint8Array {
    const indice = this.#p;
    const q = this.#posti;
    this.#scrivi(`xref\n0 ${q.length}\n0000000000 65535 f \n${q.slice(1).map((p) => `${String(p).padStart(10, "0")} 00000 n \n`).join("")}`);
    this.#scrivi(`trailer\n<< /Size ${q.length} /Root ${radice} 0 R /Info ${info} 0 R >>\nstartxref\n${indice}\n%%EOF\n`);
    const r = new Uint8Array(this.#p);
    let p = 0;
    for (const b of this.#pezzi) {
      r.set(b, p);
      p += b.length;
    }
    return r;
  }
}

/** Una pagina. k = punti per millimetro del foglio (meno di 72/25,4 se si riduce). */
class PittorePagina implements Pittore {
  readonly usate = new Set<string>();
  #blocchi: Uint8Array[] = [];
  #o: string[] = [];
  constructor(private readonly tipi: { F1: Tipo; F2: Tipo }, private readonly immagini: Map<string, { nome: string }>, private readonly alta: number,
    private readonly k: number, private readonly dx: number, private readonly dy: number, private readonly spessori: number) {}
  #di(s: string): void {
    if (this.#o.push(s) > 5000) this.#vuota();
  }
  #vuota(): void {
    this.#blocchi.push(testoByte(`${this.#o.join("\n")}\n`));
    this.#o = [];
  }
  #x = (v: number) => n2(v * this.k + this.dx);
  #y = (v: number) => n2((this.alta - v) * this.k + this.dy);
  linea(spessore: number, colore: string, tratteggio: number[] = []): void {
    const c = [1, 3, 5].map((i) => (parseInt(colore.slice(i, i + 2), 16) / 255).toFixed(3)).join(" ");
    // sotto 0,05 mm molte stampanti non tracciano niente
    const w = Math.max(spessore * this.spessori * this.k, 0.05 * PT);
    this.#di(`${w.toFixed(3)} w\n${c} RG\n${c} rg\n[${tratteggio.map((x) => n2(x * this.k)).join(" ")}] 0 d`);
  }
  segmenti(s: Float32Array | number[]): void {
    let fine = "";
    let aperti = 0;
    for (let i = 0; i + 3 < s.length; i += 4) {
      const da = `${this.#x(s[i])} ${this.#y(s[i + 1])}`;
      const a = `${this.#x(s[i + 2])} ${this.#y(s[i + 3])}`;
      this.#di(da === fine ? `${a} l` : `${da} m ${a} l`); // i segmenti di fila sono una linea sola: file più piccolo, angoli chiusi
      fine = a;
      if (++aperti === 500) {
        this.#di("S");
        aperti = 0;
        fine = "";
      }
    }
    if (aperti) this.#di("S");
  }
  riempi(p: number[]): void {
    let s = "";
    for (let i = 0; i + 1 < p.length; i += 2) s += `${this.#x(p[i])} ${this.#y(p[i + 1])} ${i ? "l" : "m"} `;
    this.#di(`${s}f`);
  }
  testo(t: string, x: number, y: number, alto: number, o: { grassetto?: boolean; centro?: boolean; ruota?: number } = {}): void {
    if (!t) return;
    const a = -(o.ruota ?? 0);
    let px = x, py = y;
    if (o.centro) {
      const meta = larghezzaTesto(t, alto, o.grassetto) / 2;
      px -= Math.cos(a) * meta;
      py += Math.sin(a) * meta;
    }
    const c = Math.cos(a).toFixed(5), s = Math.sin(a).toFixed(5), ms = (-Math.sin(a)).toFixed(5);
    const f = o.grassetto ? "F2" : "F1";
    this.#di(`BT /${f} ${n2(alto * CORPO * this.k)} Tf ${c} ${s} ${ms} ${c} ${this.#x(px)} ${this.#y(py)} Tm <${this.tipi[f].codici(t)}> Tj ET`);
  }
  immagine(dati: string, x: number, y: number, l: number, a: number): boolean {
    const i = this.immagini.get(dati);
    if (!i) return false;
    this.usate.add(i.nome);
    this.#di(`q ${n2(l * this.k)} 0 0 ${n2(a * this.k)} ${this.#x(x)} ${this.#y(y + a)} cm /${i.nome} Do Q`);
    return true;
  }
  ritaglia(x: number, y: number, l: number, a: number): void {
    this.#di(`q ${this.#x(x)} ${this.#y(y + a)} ${n2(l * this.k)} ${n2(a * this.k)} re W n`);
  }
  finito(): void {
    this.#di("Q");
  }
  chiudi(): Promise<Uint8Array> {
    this.#vuota();
    const b = this.#blocchi;
    this.#blocchi = [];
    return comprimi(b);
  }
}

/** Il formato di arrivo con lo stesso verso del foglio, e quanto si riduce. null se è già quello. */
export function riduzione(foglio: Foglio, formato: string | null | undefined): { larga: number; alta: number; fattore: number } | null {
  const f = FORMATI.find((x) => x.nome === formato);
  if (!f) return null;
  const { larga, alta } = foglio.carta;
  const [l, a] = larga >= alta ? [f.larga, f.alta] : [f.alta, f.larga];
  const fattore = Math.min(l / larga, a / alta);
  return Math.abs(l - larga) < 1 && Math.abs(a - alta) < 1 ? null : { larga: l, alta: a, fattore };
}

/** Un PDF con una pagina per foglio, nell'ordine dato. Una finestra senza disegno è un errore: non si stampa una tavola a metà. */
export async function pdf(fogli: FoglioPdf[], o: OpzioniPdf = {}): Promise<Uint8Array> {
  if (!fogli.length) throw new Error("Nessuna tavola da stampare.");
  for (const f of fogli) {
    const manca = f.foglio.finestre.find((z) => z.soggetto.tipo !== "vuota" && !f.disegni.has(z.id));
    if (manca) throw new Error(`Il disegno «${titoloFinestra(manca)}» non è stato calcolato.`);
  }
  const caratteri = o.caratteri ?? await caricaCaratteri();
  const s = new Scrittore();
  const tipi = { F1: new Tipo("AURATV+Roboto-Regular", caratteri.normale), F2: new Tipo("AURATV+Roboto-Bold", caratteri.grassetto) };
  const nTipi: string[] = [];
  for (const [sigla, t] of Object.entries(tipi)) {
    const file = s.flusso(`/Length1 ${t.dati.length} /Filter /FlateDecode`, await comprimi([t.dati]));
    const descrittore = s.oggetto(`<< /Type /FontDescriptor /FontName /${t.nome} /Flags 32 /FontBBox [-913 -271 2061 1057] /ItalicAngle 0 /Ascent 928 `
      + `/Descent -244 /CapHeight 711 /StemV ${sigla === "F2" ? 140 : 88} /FontFile2 ${file} 0 R >>`);
    const figlio = s.oggetto(`<< /Type /Font /Subtype /CIDFontType2 /BaseFont /${t.nome} /CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> `
      + `/FontDescriptor ${descrittore} 0 R /DW 500 /W ${t.larghezze} /CIDToGIDMap /Identity >>`);
    const mappa = s.flusso("/Filter /FlateDecode", await comprimi([testoByte(t.mappa)]));
    nTipi.push(`/${sigla} ${s.oggetto(`<< /Type /Font /Subtype /Type0 /BaseFont /${t.nome} /Encoding /Identity-H /DescendantFonts [${figlio} 0 R] /ToUnicode ${mappa} 0 R >>`)} 0 R`);
  }
  const padre = s.numero();
  const immagini = { colori: new Map<string, { nome: string }>(), grigi: new Map<string, { nome: string }>() };
  const numeri = new Map<string, number>();
  const pagine: number[] = [];
  const segnalibri: string[] = [];
  const modo = o.colori === "nero" ? "bn" : o.colori === "grigi" ? "grigi" : undefined;
  for (const f of fogli) {
    const foglio: Foglio = modo && f.foglio.colori !== "bn" ? { ...f.foglio, colori: modo } : f.foglio;
    const grigi = !!foglio.colori && foglio.colori !== "colori";
    const archivio = grigi ? immagini.grigi : immagini.colori;
    const cartiglio = f.contorno.cartiglio ?? CARTIGLIO_AURA;
    for (const url of [cartiglio.logo?.dati, ...foglio.annotazioni.map((a) => (a.tipo === "immagine" ? a.dati : null))]) {
      if (!url || archivio.has(url)) continue;
      const i = await leggiImmagine(url, grigi).catch((e) => { throw new Error(`Un'immagine del foglio non si legge: ${e?.message || "file danneggiato"}`); });
      const alfa = i.alfa && s.flusso(`/Type /XObject /Subtype /Image /Width ${i.larga} /Height ${i.alta} /ColorSpace /DeviceGray /BitsPerComponent 8 /Filter /FlateDecode`, i.alfa);
      const nome = `Im${numeri.size + 1}`;
      numeri.set(nome, s.flusso(`/Type /XObject /Subtype /Image /Width ${i.larga} /Height ${i.alta} /ColorSpace /${i.spazio} /BitsPerComponent 8 /Filter /${i.filtro}`
        + (alfa ? ` /SMask ${alfa} 0 R` : ""), i.dati));
      archivio.set(url, { nome });
    }
    const { carta } = foglio;
    const r = riduzione(foglio, o.formato);
    const [l, a, q] = r ? [r.larga, r.alta, r.fattore] : [carta.larga, carta.alta, 1];
    const p = new PittorePagina(tipi, archivio, carta.alta, PT * q, ((l - carta.larga * q) / 2) * PT, ((a - carta.alta * q) / 2) * PT, o.spessori ?? 1);
    const d: OpzioniDisegno = {
      senzaSegnalazioni: o.senzaSegnalazioni, filigrana: o.filigrana, ridotta: r && { fattore: r.fattore, formato: o.formato! },
    };
    disegnaFoglio(foglio, f.disegni, f.contorno, p, d);
    const contenuto = s.flusso("/Filter /FlateDecode", await p.chiudi());
    const figure = [...p.usate].map((x) => `/${x} ${numeri.get(x)} 0 R`).join(" ");
    pagine.push(s.oggetto(`<< /Type /Page /Parent ${padre} 0 R /MediaBox [0 0 ${n2(l * PT)} ${n2(a * PT)}] /Contents ${contenuto} 0 R `
      + `/Resources << /Font << ${nTipi.join(" ")} >>${figure ? ` /XObject << ${figure} >>` : ""} >> >>`));
    const v = f.contorno.valori ?? {};
    segnalibri.push(f.titolo ?? ([v.numero, v.titolo].filter(Boolean).join(" – ") || `Foglio ${pagine.length}`));
  }
  s.oggetto(`<< /Type /Pages /Count ${pagine.length} /Kids [${pagine.map((x) => `${x} 0 R`).join(" ")}] >>`, padre);
  const radiceSegni = s.numero();
  const segni = segnalibri.map(() => s.numero());
  segnalibri.forEach((t, i) => s.oggetto(`<< /Title ${unicode(t)} /Parent ${radiceSegni} 0 R /Dest [${pagine[i]} 0 R /Fit]`
    + `${i ? ` /Prev ${segni[i - 1]} 0 R` : ""}${i + 1 < segni.length ? ` /Next ${segni[i + 1]} 0 R` : ""} >>`, segni[i]));
  s.oggetto(`<< /Type /Outlines /First ${segni[0]} 0 R /Last ${segni[segni.length - 1]} 0 R /Count ${segni.length} >>`, radiceSegni);
  const due = (x: number) => String(x).padStart(2, "0");
  const ora = new Date();
  const info = s.oggetto(`<< /Title ${unicode(o.titolo ?? segnalibri[0])} /Author ${unicode(o.autore ?? fogli[0].contorno.valori?.ente ?? "")} /Creator (AURA) /Producer (AURA) `
    + `/CreationDate (D:${ora.getUTCFullYear()}${due(ora.getUTCMonth() + 1)}${due(ora.getUTCDate())}${due(ora.getUTCHours())}${due(ora.getUTCMinutes())}${due(ora.getUTCSeconds())}Z) >>`);
  // PrintScaling None: una tavola in scala non si deve adattare al foglio della stampante
  const radice = s.oggetto(`<< /Type /Catalog /Pages ${padre} 0 R /Outlines ${radiceSegni} 0 R /Lang (it-IT) /PageMode ${pagine.length > 1 ? "/UseOutlines" : "/UseNone"} `
    + "/ViewerPreferences << /PrintScaling /None /PickTrayByPDFSize true >> >>");
  return s.chiudi(radice, info);
}
