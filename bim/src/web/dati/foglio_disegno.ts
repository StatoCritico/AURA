/** Disegno di un foglio dello spazio carta, uguale sullo schermo e nel PDF. Misure in mm, y verso il basso. */
import cartiglioAura from "./cartiglio_aura.json";
import { CORPO, larghezzaTesto } from "./caratteri";
import type { Annotazione, Carta, Cartiglio, Disegni, DisegnoFinestra, Finestra, Foglio, Penna, Vec2 } from "./foglio";
import { passoScala, quotaFoglio, testoScala, titoloFinestra, TITOLO, trasformaFinestra, type Trasformazione } from "./foglio_geometria";
import type { Pittore } from "./tavola";

export interface RigaRevisione { indice: string; descrizione: string; data: string; autore: string }
/** Ciò che il disegno prende da fuori del foglio: è il `contorno` di GET /tavole/<id>. */
export interface Contorno {
  /** null = quello di AURA */
  cartiglio?: Cartiglio | null;
  valori?: Record<string, string>;
  revisioni?: RigaRevisione[];
  /** per le legende: id della lente → titolo e regole */
  lenti?: Record<string, { titolo: string; regole: { nome: string; colore: string }[] }>;
}
export interface OpzioniDisegno {
  senzaSegnalazioni?: boolean;
  /** scritta chiara di traverso, sotto il disegno */
  filigrana?: string;
  /** il foglio si stampa più piccolo: le scale scritte diventano quelle vere */
  ridotta?: { fattore: number; formato: string } | null;
}

export const FAMIGLIA = '"AURA Tavole", Roboto, Helvetica, Arial, sans-serif';
export const CARTIGLIO_AURA = cartiglioAura as unknown as Cartiglio;
const INTERLINEA = 1.5;

/** L'area dentro la squadratura. */
export const areaDisegno = (c: Carta) => ({
  x: c.margini.sinistra, y: c.margini.alto,
  larga: c.larga - c.margini.sinistra - c.margini.destra, alta: c.alta - c.margini.alto - c.margini.basso,
});

/** Dopo una riduzione fra formati A la scala è quasi tonda (1:200,24): sotto lo 0,5% si scrive tonda. */
export function scalaTonda(s: number): number {
  for (const cifre of [1, 2, 3]) {
    const passo = 10 ** (String(Math.trunc(s)).length - cifre);
    const t = Math.round(s / passo) * passo;
    if (t && Math.abs(t - s) / s < 0.005) return t;
  }
  return Math.round(s);
}
const scritta = (scala: number, o: OpzioniDisegno): string =>
  o.ridotta ? `${testoScala(scalaTonda(scala / o.ridotta.fattore))} (ridotta)` : testoScala(scala);
/** Le scale del foglio per il cartiglio, dalla più usata. */
export function scaleFoglio(f: Foglio, o: OpzioniDisegno = {}): string {
  const n = new Map<number, number>();
  for (const z of f.finestre) if (z.soggetto.tipo !== "vuota") n.set(z.scala, (n.get(z.scala) ?? 0) + 1);
  if (n.size > 3) return "varie";
  const scale = [...n].sort((a, b) => b[1] - a[1] || a[0] - b[0]).map(([s]) => s);
  if (!o.ridotta) return scale.map(testoScala).join(", ");
  return scale.length ? `${scale.map((s) => testoScala(scalaTonda(s / o.ridotta!.fattore))).join(", ")} ridotta` : "";
}

/** «bn»: tutto nero tranne il bianco; «grigi»: luminosità. */
export function tinta(colore: string, modo: Foglio["colori"]): string {
  if (!modo || modo === "colori") return colore;
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(colore.slice(i, i + 2), 16));
  const v = Math.round(0.299 * r + 0.587 * g + 0.114 * b);
  const h = modo === "bn" ? (v > 247 ? "ff" : "00") : v.toString(16).padStart(2, "0");
  return `#${h}${h}${h}`;
}

/** Le righe di un testo dentro una larghezza: a capo fra le parole; una parola più lunga della riga si spezza. */
export function righe(testo: string, alto: number, larga?: number, grassetto = false): string[] {
  const fuori: string[] = [];
  for (const capoverso of testo.split("\n")) {
    if (!larga) {
      fuori.push(capoverso);
      continue;
    }
    let riga = "";
    for (let parola of capoverso.split(" ")) {
      const prova = riga ? `${riga} ${parola}` : parola;
      if (larghezzaTesto(prova, alto, grassetto) <= larga) {
        riga = prova;
        continue;
      }
      if (riga) fuori.push(riga);
      while (parola.length > 1 && larghezzaTesto(parola, alto, grassetto) > larga) {
        let n = parola.length - 1;
        while (n > 1 && larghezzaTesto(parola.slice(0, n), alto, grassetto) > larga) n--;
        fuori.push(parola.slice(0, n));
        parola = parola.slice(n);
      }
      riga = parola;
    }
    fuori.push(riga);
  }
  return fuori;
}
/** Una riga che sta nella larghezza: prima si stringe fino al 70%, poi si taglia con i puntini. */
function adatta(t: string, alto: number, larga: number, grassetto: boolean): { t: string; alto: number } {
  const l = larghezzaTesto(t, alto, grassetto);
  if (l <= larga) return { t, alto };
  const a = Math.max(alto * 0.7, (alto * larga) / l);
  return { t: tronca(t, a, larga, grassetto), alto: a };
}
function tronca(t: string, alto: number, larga: number, grassetto: boolean): string {
  if (larghezzaTesto(t, alto, grassetto) <= larga * 1.0001) return t;
  let s = t;
  while (s && larghezzaTesto(`${s}…`, alto, grassetto) > larga) s = s.slice(0, -1);
  return `${s.trimEnd()}…`;
}

const rettangolo = (x: number, y: number, l: number, a: number): number[] =>
  [x, y, x + l, y, x + l, y, x + l, y + a, x + l, y + a, x, y + a, x, y + a, x, y];
const spezzata = (p: Vec2[], chiusa = false): number[] => {
  const r: number[] = [];
  for (let i = 0; i + 1 < p.length; i++) r.push(...p[i], ...p[i + 1]);
  if (chiusa) r.push(...p[p.length - 1], ...p[0]);
  return r;
};
const arco = (cx: number, cy: number, r: number, da: number, a: number, n: number): Vec2[] =>
  Array.from({ length: n + 1 }, (_, i) => {
    const t = da + ((a - da) * i) / n;
    return [cx + r * Math.cos(t), cy + r * Math.sin(t)];
  });

/** Segmenti in mm, senza quelli tutti fuori dal riquadro. Durante lo spostamento si ridisegna di continuo: si ricorda l'ultimo. */
const memoria = new WeakMap<Float32Array, { chiave: string; r: Float32Array }>();
function inMm(s: Float32Array, t: Trasformazione, f: Finestra): Float32Array {
  const [ox, oy] = t.mm([0, 0]);
  const [ax, ay] = t.mm([1, 0]);
  const [bx, by] = t.mm([0, 1]);
  const chiave = [ox, oy, ax, ay, bx, by, f.x, f.y, f.larga, f.alta].join();
  const prima = memoria.get(s);
  if (prima?.chiave === chiave) return prima.r;
  // con coordinate lontane dall'origine la moltiplicazione va fatta sulle differenze: i numeri qui sono a doppia precisione
  const [a, b, c, d] = [ax - ox, ay - oy, bx - ox, by - oy];
  const [x1, y1, x2, y2] = [f.x, f.y, f.x + f.larga, f.y + f.alta];
  const r = new Float32Array(s.length);
  let n = 0;
  for (let i = 0; i + 3 < s.length; i += 4) {
    const px = ox + s[i] * a + s[i + 1] * c, py = oy + s[i] * b + s[i + 1] * d;
    const qx = ox + s[i + 2] * a + s[i + 3] * c, qy = oy + s[i + 2] * b + s[i + 3] * d;
    if ((px < x1 && qx < x1) || (px > x2 && qx > x2) || (py < y1 && qy < y1) || (py > y2 && qy > y2)) continue;
    r[n] = px;
    r[n + 1] = py;
    r[n + 2] = qx;
    r[n + 3] = qy;
    n += 4;
  }
  const corto = r.slice(0, n);
  memoria.set(s, { chiave, r: corto });
  return corto;
}

export function disegnaFoglio(foglio: Foglio, disegni: Disegni, contorno: Contorno, p: Pittore, o: OpzioniDisegno = {}): void {
  const { carta, penne } = foglio;
  p.carattere?.(FAMIGLIA, CORPO);
  const penna = (n: Penna, spessore = n.spessore) => p.linea(spessore, tinta(n.colore, foglio.colori), n.tratteggio);
  if (o.filigrana) filigrana(o.filigrana, carta, p);
  for (const f of foglio.finestre) finestra(f, disegni.get(f.id), foglio, p, penna, o);
  for (const a of foglio.annotazioni) if (!(a.tipo === "segnalazione" && o.senzaSegnalazioni)) annotazione(a, foglio, contorno, p, penna);
  const u = areaDisegno(carta);
  penna(penne.squadratura);
  p.segmenti(rettangolo(u.x, u.y, u.larga, u.alta));
  disegnaCartiglio(contorno.cartiglio ?? CARTIGLIO_AURA, valoriCartiglio(foglio, contorno, o), contorno.revisioni ?? [], p,
    carta.larga - carta.margini.destra, carta.alta - carta.margini.basso, foglio.colori);
  if (o.ridotta) {
    p.linea(0.1, "#000000");
    const scale = scaleFoglio(foglio);
    p.testo(`RIDOTTA in ${o.ridotta.formato} da ${carta.nome}${scale ? `: in originale ${scale}` : ""}`, u.x, carta.alta - carta.margini.basso / 2 + 1, 2.2);
  }
}

/** I valori dei campi: quelli dell'API, scala e formato del foglio, e per ultimi quelli scritti a mano. */
export function valoriCartiglio(foglio: Foglio, contorno: Contorno, o: OpzioniDisegno = {}): Record<string, string> {
  const mano = Object.fromEntries(Object.entries(foglio.campi ?? {}).filter(([, v]) => String(v).trim()));
  const { larga, alta, nome } = foglio.carta;
  const formato = /^A\d$/.test(nome) ? nome : `${nome} ${Math.round(larga)}×${Math.round(alta)}`;
  return {
    ...contorno.valori, scala: scaleFoglio(foglio, o), formato: o.ridotta ? `${o.ridotta.formato} (da ${formato})` : formato, ...mano,
  };
}

function filigrana(testo: string, c: Carta, p: Pittore): void {
  const alto = Math.min(c.alta * 0.22, (0.75 * Math.hypot(c.larga, c.alta)) / larghezzaTesto(testo, 1, true));
  const a = -Math.atan2(c.alta, c.larga);
  p.linea(0.1, "#e0e0e0");
  p.testo(testo, c.larga / 2 - Math.sin(a) * alto * 0.5, c.alta / 2 + Math.cos(a) * alto * 0.5, alto, { grassetto: true, centro: true, ruota: a });
}

function finestra(f: Finestra, d: DisegnoFinestra | undefined, foglio: Foglio, p: Pittore, penna: (n: Penna, s?: number) => void, o: OpzioniDisegno): void {
  const { penne } = foglio;
  if (f.soggetto.tipo !== "vuota" && !d) {
    p.linea(0.2, "#8c939b", [2, 2]);
    p.segmenti(rettangolo(f.x, f.y, f.larga, f.alta));
    p.testo("Disegno da calcolare", f.x + f.larga / 2, f.y + f.alta / 2, Math.min(4, f.larga / 16), { centro: true });
  }
  if (d) {
    const t = trasformaFinestra(f, d);
    const traccia = (s: Float32Array) => { if (s.length) p.segmenti(inMm(s, t, f)); };
    p.ritaglia(f.x, f.y, f.larga, f.alta);
    if (f.nascoste && d.nascoste.length) {
      penna(penne.nascoste);
      traccia(d.nascoste);
    }
    penna(penne.proiezione);
    traccia(d.proiezione);
    for (const [colore, s] of d.colorati ?? []) {
      p.linea(penne.proiezione.spessore, tinta(colore, foglio.colori));
      traccia(s);
    }
    penna(penne.sezione);
    traccia(d.sezione);
    for (const [colore, s] of d.colorati_sezione ?? []) {
      p.linea(penne.sezione.spessore, tinta(colore, foglio.colori));
      traccia(s);
    }
    if (f.quote.length) penna(penne.quote);
    const giro = (f.ruota * Math.PI) / 180;
    for (const q of f.quote) {
      const g = quotaFoglio(q, t.k);
      const l: number[] = [];
      for (let i = 0; i < g.linee.length; i += 2) l.push(...t.mm([g.linee[i], g.linee[i + 1]]));
      const a = g.angolo - giro;
      for (const capo of g.capi) { // stanghette a 45°, come nel disegno edile
        const [x, y] = t.mm(capo);
        const c = Math.cos(a - Math.PI / 4) * 1.2, s = Math.sin(a - Math.PI / 4) * 1.2;
        l.push(x - c, y - s, x + c, y + s);
      }
      p.segmenti(l);
      const [x, y] = t.mm(g.testo);
      p.testo(g.valore, x + Math.sin(a), y - Math.cos(a), 2.5, { centro: true, ruota: a });
    }
    p.finito();
  }
  if (f.cornice) {
    penna(penne.squadratura, Math.min(0.25, penne.squadratura.spessore));
    p.segmenti(rettangolo(f.x, f.y, f.larga, f.alta));
  }
  const titolo = titoloFinestra(f);
  if (f.mostra_titolo && titolo) {
    penna(penne.testi);
    const y = f.y + f.alta + TITOLO.sotto;
    p.testo(titolo, f.x, y, TITOLO.alto, { grassetto: true });
    if (f.soggetto.tipo !== "vuota") p.testo(scritta(f.scala, o), f.x + larghezzaTesto(titolo, TITOLO.alto, true) + 4, y, TITOLO.alto * 0.75);
  }
}

function annotazione(a: Annotazione, foglio: Foglio, contorno: Contorno, p: Pittore, penna: (n: Penna, s?: number) => void): void {
  const { penne } = foglio;
  switch (a.tipo) {
    case "testo": {
      penna(penne.testi);
      const g = (-(a.ruota ?? 0) * Math.PI) / 180;
      righe(a.testo, a.alto, a.larga, a.grassetto).forEach((r, i) => {
        const giu = i * a.alto * INTERLINEA;
        if (r) p.testo(r, a.x - Math.sin(g) * giu, a.y + Math.cos(g) * giu, a.alto, { grassetto: a.grassetto, ruota: g });
      });
      return;
    }
    case "linea":
      penna(penne.segni);
      p.segmenti(spezzata(a.punti));
      return;
    case "freccia": {
      penna(penne.segni);
      const [x, y] = a.punti[a.punti.length - 1];
      const [px, py] = a.punti[a.punti.length - 2];
      const l = Math.hypot(x - px, y - py) || 1;
      const [ux, uy] = [(x - px) / l, (y - py) / l];
      const m = Math.min(3, l);
      // la linea finisce dentro la punta, che così resta aguzza
      p.segmenti(spezzata([...a.punti.slice(0, -1), [x - ux * m * 0.8, y - uy * m * 0.8]]));
      p.riempi?.([x, y, x - ux * m - uy * m * 0.3, y - uy * m + ux * m * 0.3, x - ux * m + uy * m * 0.3, y - uy * m - ux * m * 0.3]);
      return;
    }
    case "rettangolo":
      penna(penne.segni);
      p.segmenti(rettangolo(a.x, a.y, a.larga, a.alta));
      if (a.revisione) triangolo(a.x + a.larga, a.y, a.revisione, p);
      return;
    case "nuvola":
      penna(penne.segni);
      p.segmenti(nuvola(a.x, a.y, a.larga, a.alta));
      if (a.revisione) triangolo(a.x + a.larga, a.y, a.revisione, p);
      return;
    case "nord": {
      penna(penne.testi);
      const r = a.alto / 2;
      const g = (-a.angolo * Math.PI) / 180;
      const v = (x: number, y: number): Vec2 => [a.x + x * Math.cos(g) - y * Math.sin(g), a.y + x * Math.sin(g) + y * Math.cos(g)];
      p.segmenti(spezzata(arco(a.x, a.y, r * 0.72, 0, 2 * Math.PI, 48)));
      const [su, sin, des, cen] = [v(0, -r * 0.72), v(-r * 0.36, r * 0.5), v(r * 0.36, r * 0.5), v(0, r * 0.25)];
      p.segmenti(spezzata([su, sin, cen], true));
      p.riempi?.([...su, ...des, ...cen]);
      const [x, y] = v(0, -r * 0.8);
      p.testo("N", x, y, r * 0.28, { grassetto: true, centro: true, ruota: g });
      return;
    }
    case "scala_grafica": {
      const f = foglio.finestre.find((z) => z.id === a.finestra);
      if (!f) return;
      const { metri, mm } = passoScala(f.scala);
      penna(penne.testi);
      p.segmenti([...rettangolo(a.x, a.y, 2 * mm, 1.5), a.x + mm, a.y, a.x + mm, a.y + 1.5]);
      p.riempi?.([a.x, a.y, a.x + mm, a.y, a.x + mm, a.y + 1.5, a.x, a.y + 1.5]);
      const n = (v: number) => v.toLocaleString("it-IT");
      ["0", n(metri), `${n(2 * metri)} m`].forEach((t, i) => p.testo(t, a.x + i * mm, a.y + 4.2, 2, { centro: true }));
      return;
    }
    case "legenda": {
      const l = contorno.lenti?.[a.lente];
      penna(penne.testi);
      if (!l) return p.testo("Legenda: lente non trovata", a.x, a.y + 3, 2.5);
      p.testo(tronca(l.titolo, 3, a.larga, true), a.x, a.y + 3, 3, { grassetto: true });
      l.regole.forEach((r, i) => {
        const y = a.y + 6 + i * 5;
        p.linea(0.1, tinta(r.colore, foglio.colori));
        p.riempi?.([a.x, y, a.x + 7, y, a.x + 7, y + 3.5, a.x, y + 3.5]);
        penna(penne.testi);
        p.testo(tronca(r.nome, 2.5, a.larga - 9, false), a.x + 9, y + 3, 2.5);
      });
      return;
    }
    case "immagine":
      if (!p.immagine?.(a.dati, a.x, a.y, a.larga, a.alta, !!foglio.colori && foglio.colori !== "colori")) {
        p.linea(0.1, "#8c939b", [1, 1]);
        p.segmenti(rettangolo(a.x, a.y, a.larga, a.alta));
      }
      return;
    case "segnalazione": {
      penna(penne.segni);
      p.segmenti(spezzata(arco(a.x, a.y, 3.5, 0, 2 * Math.PI, 32)));
      const n = String(a.numero);
      const alto = n.length > 3 ? 1.6 : 2.2;
      p.testo(n, a.x, a.y + alto / 2, alto, { grassetto: true, centro: true });
    }
  }
}

/** Il triangolo della revisione, sull'angolo di ciò che è cambiato. */
function triangolo(x: number, y: number, indice: string, p: Pittore): void {
  p.segmenti(spezzata([[x, y - 5.5], [x - 3.4, y + 0.4], [x + 3.4, y + 0.4]], true));
  p.testo(indice, x, y - 0.4, indice.length > 2 ? 1.5 : 2, { grassetto: true, centro: true });
}
/** Nuvoletta di revisione: archi di circa 5 mm lungo il bordo, verso l'esterno. */
function nuvola(x: number, y: number, l: number, a: number): number[] {
  const r: number[] = [];
  const lato = (x1: number, y1: number, x2: number, y2: number) => {
    const d = Math.hypot(x2 - x1, y2 - y1);
    const n = Math.max(1, Math.round(d / 5));
    const g = Math.atan2(y2 - y1, x2 - x1);
    for (let i = 0; i < n; i++) {
      const t = (i + 0.5) / n;
      r.push(...spezzata(arco(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, d / n / 2, g + Math.PI, g + 2 * Math.PI, 8)));
    }
  };
  lato(x, y, x + l, y);
  lato(x + l, y, x + l, y + a);
  lato(x + l, y + a, x, y + a);
  lato(x, y + a, x, y);
  return r;
}

/** Il cartiglio con l'angolo in basso a destra in (destra, basso). Nei suoi dati x cresce verso sinistra e y verso l'alto; dei riquadri
 *  (campi, logo, tabella) x e y sono l'angolo in basso a sinistra, dei testi l'inizio della riga di base. */
export function disegnaCartiglio(c: Cartiglio, valori: Record<string, string>, revisioni: RigaRevisione[], p: Pittore, destra: number, basso: number,
  colori?: Foglio["colori"]): void {
  const X = (x: number) => destra - x;
  const Y = (y: number) => basso - y;
  for (const l of c.linee) {
    if (!(l.spessore > 0)) continue;
    p.linea(l.spessore, "#000000");
    p.segmenti([X(l.da[0]), Y(l.da[1]), X(l.a[0]), Y(l.a[1])]);
  }
  p.linea(0.18, "#000000");
  for (const t of c.testi) if (t.testo) p.testo(t.testo, X(t.x), Y(t.y), t.alto, { grassetto: t.grassetto });
  for (const f of c.campi) {
    if (f.etichetta) p.testo(tronca(f.etichetta, 1.5, f.larga, false), X(f.x), Y(f.y) - f.alto - 1.3, 1.5);
    const v = (valori[f.chiave] ?? "").trim();
    if (!v) continue;
    if ((f.righe ?? 1) > 1) {
      const max = f.righe!;
      let r = righe(v, f.alto, f.larga, f.grassetto);
      if (r.length > max) r = [...r.slice(0, max - 1), tronca(r.slice(max - 1).join(" "), f.alto, f.larga, !!f.grassetto)];
      r.forEach((t, i) => p.testo(t, X(f.x), Y(f.y) + i * f.alto * INTERLINEA, f.alto, { grassetto: f.grassetto }));
    } else {
      const a = adatta(v.replace(/\s+/g, " "), f.alto, f.larga, !!f.grassetto);
      p.testo(a.t, X(f.x), Y(f.y), a.alto, { grassetto: f.grassetto });
    }
  }
  if (c.logo && !p.immagine?.(c.logo.dati, X(c.logo.x), Y(c.logo.y) - c.logo.alta, c.logo.larga, c.logo.alta, !!colori && colori !== "colori")) {
    p.linea(0.1, "#8c939b", [1, 1]);
    p.segmenti(rettangolo(X(c.logo.x), Y(c.logo.y) - c.logo.alta, c.logo.larga, c.logo.alta));
  }
  const t = c.revisioni;
  if (!t || !revisioni.length) return;
  // dal basso: i titoli, poi le revisioni dalla più vecchia; se sono troppe si vedono le ultime
  const mostrate = [{ indice: "Rev.", descrizione: "Descrizione", data: "Data", autore: "Autore" }, ...revisioni.slice(-t.righe)];
  const colonne: [keyof RigaRevisione, number][] = [["indice", 0.07], ["descrizione", 0.53], ["data", 0.13], ["autore", 0.27]];
  const alto = Math.min(2.2, t.riga * 0.45);
  const cima = Y(t.y) - mostrate.length * t.riga;
  p.linea(0.18, "#000000");
  p.segmenti(rettangolo(X(t.x), cima, t.larga, mostrate.length * t.riga));
  mostrate.forEach((r, i) => {
    const y = Y(t.y) - i * t.riga;
    if (i) p.segmenti([X(t.x), y, X(t.x) + t.larga, y]);
    let x = X(t.x);
    for (const [k, q] of colonne) {
      const a = adatta(String(r[k] ?? ""), i ? alto : alto * 0.8, t.larga * q - 2, !i);
      p.testo(a.t, x + 1, y - (t.riga - a.alto) / 2, a.alto, { grassetto: !i });
      x += t.larga * q;
    }
  });
  let x = X(t.x);
  for (const [, q] of colonne.slice(0, -1)) {
    x += t.larga * q;
    p.segmenti([x, cima, x, Y(t.y)]);
  }
}
/** Quanto spazio prende il cartiglio nell'angolo in basso a destra, con la tabella delle revisioni piena. */
export function ingombroCartiglio(c: Cartiglio | null | undefined): { larga: number; alta: number } {
  const x = c ?? CARTIGLIO_AURA;
  const t = x.revisioni;
  return { larga: Math.max(x.larga, t ? t.x : 0), alta: Math.max(x.alta, t ? t.y + t.riga * (t.righe + 1) : 0) };
}
