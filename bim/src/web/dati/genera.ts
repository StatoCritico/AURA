/** Serie automatica: da uno o più modelli tutte le piante, i prospetti e le sezioni scelti, ognuno sul suo foglio con il cartiglio e il
 *  numero. Se un disegno non sta nel foglio alla scala chiesta lo si dice, oppure si divide in più fogli con una striscia in comune e un
 *  quadro d'unione. L'impaginazione è pura (la provano i test); il disegno vero serve per conoscere l'ingombro. */
import { ErroreApi } from "../api";
import type { Annotazione, Carta, Cartiglio, DisegnoFinestra, Finestra, Foglio, Soggetto, Vec2 } from "./foglio";
import { PENNE } from "./foglio";
import { areaDisegno, ingombroCartiglio } from "./foglio_disegno";
import { testoScala, titoloSoggetto, trasformaFinestra } from "./foglio_geometria";
import { caricaCaratteri } from "./foglio_pdf";
import { annullato, json, miniatura, type Strumenti, type TavolaApi } from "./stampa";
import { FORMATI } from "./tavola";

export interface RichiestaGenera {
  serie: string;
  versioni: string[];
  soggetti: { soggetto: Soggetto; titolo?: string | null }[];
  /** null = si sceglie da sé, il più piccolo o la più grande che va bene; almeno uno dei due deve esserci */
  formato: string | null;
  scala: number | null;
  /** se non ci sta: più fogli, invece di dirlo e basta */
  dividi: boolean;
  /** striscia in comune fra due fogli vicini, mm sulla carta */
  sovrapposizione?: number;
  /** primo numero, es. «A-101»; null = dopo l'ultimo della serie */
  numero?: string | null;
  cartiglio?: string | null;
  nascoste?: boolean;
  cornice?: boolean;
  lente?: string | null;
  classi_spente?: string[];
}
export interface MessaggioGenera {
  tipo: "generazione";
  fase: "disegno" | "tavola" | "finita" | "annullata" | "errore";
  fatte: number;
  totale: number;
  testo?: string;
  quota?: number;
  create: { id: string; numero: string; titolo: string }[];
  problemi: { titolo: string; testo: string }[];
  errore?: string;
}
export interface PaginaGenerata { titolo: string; foglio: Foglio }
export interface OpzioniImpagina extends Omit<RichiestaGenera, "serie" | "soggetti" | "numero"> { cartiglioDati: Cartiglio | null }

export const SCALE_AUTOMATICHE = [10, 20, 50, 100, 200, 500, 1000, 2000];
const MARGINI = { sinistra: 20, destra: 10, alto: 10, basso: 10 };
const STACCO = 3;
/** sotto la finestra: titolo e, se è una parte, dove continua */
const SOTTO = 11;
const MAX_PARTI = 60;

export function cartaDi(nome: string): Carta {
  const f = FORMATI.find((x) => x.nome === nome);
  if (!f) throw new Error(`Formato non conosciuto: ${nome}`);
  return { nome, larga: f.larga, alta: f.alta, margini: { ...MARGINI } };
}
interface Posto { x: number; y: number; larga: number; alta: number; sopra: boolean }
/** I due rettangoli liberi del foglio: sopra il cartiglio, o alla sua sinistra. */
export function posti(c: Carta, cartiglio: Cartiglio | null): Posto[] {
  const u = areaDisegno(c);
  const g = ingombroCartiglio(cartiglio);
  const p = { x: u.x + STACCO, y: u.y + STACCO };
  return [
    { ...p, larga: u.larga - 2 * STACCO, alta: u.alta - g.alta - STACCO - SOTTO, sopra: true },
    { ...p, larga: u.larga - g.larga - 2 * STACCO, alta: u.alta - STACCO - SOTTO, sopra: false },
  ].filter((r) => r.larga > 20 && r.alta > 20);
}
const ENTRO = 1e-6;
function posto(c: Carta, cartiglio: Cartiglio | null, larga: number, alta: number): Posto | null {
  const buoni = posti(c, cartiglio).filter((r) => larga <= r.larga + ENTRO && alta <= r.alta + ENTRO);
  // quello che lascia più aria intorno
  return buoni.sort((a, b) => Math.min(b.larga - larga, b.alta - alta) - Math.min(a.larga - larga, a.alta - alta))[0] ?? null;
}

let contatore = 0;
const nuovoId = (): string => `g${Date.now().toString(36)}${(contatore++).toString(36)}`;

/** Le pagine di un soggetto, o perché non si può. [disegno]: ingombro e segmenti, per saltare le parti vuote. */
export function impagina(soggetto: Soggetto, disegno: Pick<DisegnoFinestra, "riquadro"> & Partial<DisegnoFinestra>, o: OpzioniImpagina, titolo?: string | null):
  { pagine: PaginaGenerata[] } | { problema: string } {
  const [x1, y1, x2, y2] = disegno.riquadro;
  const [L, A] = [x2 - x1, y2 - y1];
  if (!(L > 0.01) || !(A > 0.01)) return { problema: "non c'è nulla da disegnare" };
  const nome = titolo?.trim() || titoloSoggetto(soggetto);
  // un millimetro d'aria per lato: le linee del bordo hanno il loro spessore
  const misura = (scala: number): [number, number] => [(L * 1000) / scala + 2, (A * 1000) / scala + 2];
  const formati = o.formato ? [o.formato] : [...FORMATI].map((f) => f.nome);
  const scale = o.scala ? [o.scala] : SCALE_AUTOMATICHE;
  const base = (carta: Carta, scala: number, p: Posto, centro: Vec2 | null, altro: Partial<Finestra> = {}): Finestra => ({
    id: nuovoId(), soggetto, versioni: o.versioni, x: p.x, y: p.y, larga: p.larga, alta: p.alta, scala, ruota: 0, centro, titolo: "", mostra_titolo: true,
    cornice: !!o.cornice, bloccata: false, nascoste: !!o.nascoste, classi_spente: o.classi_spente ?? [], lente: o.lente ?? null, quote: [], ...altro,
  });
  const foglio = (carta: Carta, finestre: Finestra[], annotazioni: Annotazione[]): Foglio =>
    ({ formato: 1, carta, cartiglio: o.cartiglio ?? null, campi: {}, finestre, annotazioni, penne: structuredClone(PENNE) });
  const grafica = (f: Finestra): Annotazione => ({ id: nuovoId(), tipo: "scala_grafica", x: f.x + f.larga - 60, y: f.y + f.alta + 3.5, finestra: f.id });

  // dal formato più piccolo e, in ognuno, dalla scala più grande
  for (const formato of formati) {
    const carta = cartaDi(formato);
    for (const scala of scale) {
      const p = posto(carta, o.cartiglioDati, ...misura(scala));
      if (!p) continue;
      const f = base(carta, scala, p, null, titolo ? { titolo: nome } : {});
      return { pagine: [{ titolo: nome, foglio: foglio(carta, [f], [grafica(f)]) }] };
    }
  }
  const scala = o.scala ?? scale[scale.length - 1];
  const formato = o.formato ?? "A0";
  const carta = cartaDi(formato);
  const mm = misura(scala);
  if (!o.dividi) {
    const grande = FORMATI.find((f) => posto(cartaDi(f.nome), o.cartiglioDati, ...mm));
    const altra = SCALE_AUTOMATICHE.find((s) => s > scala && posto(carta, o.cartiglioDati, ...misura(s)));
    const p = posti(carta, o.cartiglioDati).sort((a, b) => b.larga * b.alta - a.larga * a.alta)[0];
    const invece = [grande && `il formato ${grande.nome}`, altra && `la scala ${testoScala(altra)}`, "la divisione in più fogli"].filter(Boolean);
    return { problema: `a ${testoScala(scala)} occupa ${Math.ceil(mm[0])}×${Math.ceil(mm[1])} mm e in ${formato} ce ne stanno `
      + `${Math.floor(p?.larga ?? 0)}×${Math.floor(p?.alta ?? 0)}: provare ${invece.join(" oppure ")}` };
  }

  // più fogli: una griglia centrata sul disegno, con la striscia in comune
  const k = 1000 / scala;
  const comune = Math.max(0, o.sovrapposizione ?? 20);
  const griglia = posti(carta, o.cartiglioDati).filter((p) => p.larga > comune + 20 && p.alta > comune + 20).map((p) => ({
    p, n: Math.max(1, Math.ceil((mm[0] - comune) / (p.larga - comune) - ENTRO)), m: Math.max(1, Math.ceil((mm[1] - comune) / (p.alta - comune) - ENTRO)),
  })).sort((a, b) => a.n * a.m - b.n * b.m)[0];
  if (!griglia) return { problema: `nel formato ${formato} il cartiglio non lascia posto al disegno` };
  const { p, n, m } = griglia;
  if (n * m > MAX_PARTI) return { problema: `a ${testoScala(scala)} in ${formato} servirebbero ${n * m} fogli (al massimo ${MAX_PARTI}): scegliere una scala o un formato più adatti` };
  const [passoX, passoY] = [(p.larga - comune) / k, (p.alta - comune) / k];
  const [cx, cy] = [(x1 + x2) / 2, (y1 + y2) / 2];
  const centro = (i: number, j: number): Vec2 => [cx + (i - (n - 1) / 2) * passoX, cy + (j - (m - 1) / 2) * passoY];
  const mezza: Vec2 = [p.larga / k / 2, p.alta / k / 2];
  const segmenti = [disegno.sezione, disegno.proiezione, ...(disegno.colorati?.values() ?? [])].filter((s): s is Float32Array => !!s);
  const celle: { i: number; j: number; c: Vec2 }[] = [];
  for (let j = 0; j < m; j++) for (let i = 0; i < n; i++) {
    const c = centro(i, j);
    if (!segmenti.length || segmenti.some((s) => tocca(s, c, mezza))) celle.push({ i, j, c });
  }
  const etichetta = (q: number) => `parte ${q + 1} di ${celle.length}`;
  const indice = (i: number, j: number) => celle.findIndex((z) => z.i === i && z.j === j);

  const pagine: PaginaGenerata[] = [];
  // il quadro d'unione: il disegno intero più piccolo, con i riquadri delle parti
  const quadroScala = [...SCALE_AUTOMATICHE, 5000, 10000, 20000].find((s) => s > scala && posto(carta, o.cartiglioDati, (n * passoX * 1000) / s + 5, (m * passoY * 1000) / s + 5));
  if (quadroScala) {
    const q = posto(carta, o.cartiglioDati, (n * passoX * 1000) / quadroScala, (m * passoY * 1000) / quadroScala)!;
    const f = base(carta, quadroScala, q, [cx, cy], { titolo: `${nome} – quadro d'unione`, cornice: false });
    const t = trasformaFinestra(f, disegno);
    const segni: Annotazione[] = celle.flatMap(({ c }, z) => {
      const [x, y] = t.mm([c[0] - mezza[0], c[1] - mezza[1]]);
      const [l, a] = [mezza[0] * 2 * t.k, mezza[1] * 2 * t.k];
      const alto = Math.min(8, a / 3, l / 4);
      return [{ id: nuovoId(), tipo: "rettangolo", x, y, larga: l, alta: a }, { id: nuovoId(), tipo: "testo", x: x + l / 2 - alto / 3, y: y + a / 2 + alto / 2, testo: String(z + 1), alto, grassetto: true }];
    });
    pagine.push({ titolo: `${nome} – quadro d'unione`, foglio: foglio(carta, [f], segni) });
  }
  celle.forEach(({ i, j, c }, z) => {
    const f = base(carta, scala, p, c, { titolo: `${nome} – ${etichetta(z)}`, cornice: true });
    const vicini = ([["a sinistra", -1, 0], ["a destra", 1, 0], ["sopra", 0, -1], ["sotto", 0, 1]] as const)
      .map(([dove, di, dj]) => [dove, indice(i + di, j + dj)] as const).filter(([, v]) => v >= 0).map(([dove, v]) => `${dove} parte ${v + 1}`);
    const segni: Annotazione[] = [grafica(f)];
    if (vicini.length) segni.push({ id: nuovoId(), tipo: "testo", x: f.x, y: f.y + f.alta + 9.5, testo: `Continua: ${vicini.join(", ")}. Striscia in comune ${Math.round(comune)} mm.`, alto: 2 });
    // la chiave: dove sta questa parte
    const u = areaDisegno(carta);
    const g = ingombroCartiglio(o.cartiglioDati);
    const lato = Math.min(8, 60 / n, 40 / m);
    const kx = p.sopra ? u.x + u.larga - g.larga - n * lato - 5 : u.x + u.larga - n * lato - 4;
    const ky = p.sopra ? u.y + u.alta - m * lato * 0.75 - 4 : u.y + u.alta - g.alta - m * lato * 0.75 - 5;
    for (const [w, y] of celle.entries()) {
      const [rx, ry] = [kx + y.i * lato, ky + y.j * lato * 0.75];
      segni.push({ id: nuovoId(), tipo: "rettangolo", x: rx, y: ry, larga: lato, alta: lato * 0.75 });
      if (w === z) segni.push({ id: nuovoId(), tipo: "linea", punti: [[rx, ry], [rx + lato, ry + lato * 0.75]] }, { id: nuovoId(), tipo: "linea", punti: [[rx + lato, ry], [rx, ry + lato * 0.75]] });
    }
    pagine.push({ titolo: `${nome} – ${etichetta(z)}`, foglio: foglio(carta, [f], segni) });
  });
  return { pagine };
}
function tocca(s: Float32Array, c: Vec2, m: Vec2): boolean {
  const [a, b, d, e] = [c[0] - m[0], c[1] - m[1], c[0] + m[0], c[1] + m[1]];
  for (let i = 0; i + 3 < s.length; i += 4) {
    if (Math.max(s[i], s[i + 2]) >= a && Math.min(s[i], s[i + 2]) <= d && Math.max(s[i + 1], s[i + 3]) >= b && Math.min(s[i + 1], s[i + 3]) <= e) return true;
  }
  return false;
}

/** «A-101» → «A-102», come common/bim/tavole.py: numero_dopo. */
export function numeroDopo(n: string): string {
  const m = /^(.*?)(\d+)(\D*)$/s.exec(n);
  return m ? `${m[1]}${String(Number(m[2]) + 1).padStart(m[2].length, "0")}${m[3]}` : `${n} 2`;
}

export async function genera(r: RichiestaGenera, s: Omit<Strumenti, "di"> & { di(m: MessaggioGenera): void }, segnale: AbortSignal): Promise<void> {
  const m: MessaggioGenera = { tipo: "generazione", fase: "disegno", fatte: 0, totale: r.soggetti.length, create: [], problemi: [] };
  const di = (fase: MessaggioGenera["fase"], altro: Partial<MessaggioGenera> = {}) => s.di({ ...m, fase, ...altro });
  try {
    if (!r.formato && !r.scala) throw new Error("Scegliere almeno il formato o la scala.");
    const [cartigli, gia] = await Promise.all([
      json<{ id: string; dati: Cartiglio }[]>("/tavole/cartigli", "GET", undefined, segnale),
      json<{ numero: string }[]>(`/tavole/serie/${encodeURIComponent(r.serie)}/tavole`, "GET", undefined, segnale), caricaCaratteri(),
    ]);
    const usati = new Set(gia.map((t) => t.numero.toLowerCase()));
    let numero = r.numero?.trim() || (gia.length ? numeroDopo(gia[gia.length - 1].numero) : "101");
    const cartiglioDati = cartigli.find((c) => c.id === r.cartiglio)?.dati ?? null;
    const crea = async (p: PaginaGenerata, d: DisegnoFinestra) => {
      for (;;) {
        while (usati.has(numero.toLowerCase())) numero = numeroDopo(numero);
        try {
          const foto = miniatura(p.foglio, new Map([[p.foglio.finestre[0].id, d]]), { cartiglio: cartiglioDati, valori: { titolo: p.titolo, numero }, revisioni: [] });
          const t = await json<TavolaApi>(`/tavole/serie/${encodeURIComponent(r.serie)}/tavole`, "POST",
            { titolo: p.titolo.slice(0, 255), numero, foglio: p.foglio, miniatura: foto.length < 300 * 1024 ? foto : null }, segnale);
          m.create.push({ id: t.id, numero, titolo: p.titolo });
          usati.add(numero.toLowerCase());
          return;
        } catch (e) {
          if (!(e instanceof ErroreApi) || e.stato !== 409) throw e;
          usati.add(numero.toLowerCase()); // l'ha presa un altro nel frattempo
        }
      }
    };
    for (const { soggetto, titolo } of r.soggetti) {
      annullato(segnale);
      const nome = titolo?.trim() || titoloSoggetto(soggetto);
      try {
        const prova: Finestra = {
          id: "prova", soggetto, versioni: r.versioni, x: 0, y: 0, larga: 100, alta: 100, scala: r.scala ?? 100, ruota: 0, centro: null, titolo: "", mostra_titolo: false,
          cornice: false, bloccata: false, nascoste: !!r.nascoste, classi_spente: r.classi_spente ?? [], lente: r.lente ?? null, quote: [],
        };
        const d = await s.calcola(prova, (testo, quota) => di("disegno", { testo: `${nome}: ${testo}`, quota }), segnale);
        const x = impagina(soggetto, d, { ...r, cartiglioDati }, titolo);
        if ("problema" in x) m.problemi.push({ titolo: nome, testo: x.problema });
        else for (const p of x.pagine) {
          annullato(segnale);
          await crea(p, d);
        }
      } catch (e) {
        annullato(segnale);
        if (e instanceof ErroreApi && [401, 403, 404].includes(e.stato)) throw e;
        m.problemi.push({ titolo: nome, testo: e instanceof Error ? e.message : String(e) });
      }
      m.fatte++;
      di("tavola");
    }
    di("finita");
  } catch (e) {
    if (segnale.aborted) di("annullata");
    else di("errore", { errore: e instanceof Error ? e.message : String(e) });
  } finally {
    await s.libera().catch(() => undefined);
  }
}
