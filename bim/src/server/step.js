// Lettura e scrittura mirata di un file STEP (ISO 10303-21), senza la libreria IFC: il file si scorre a blocchi e ogni istruzione resta
// com'è scritta. Le istruzioni sono testi «latin1», cioè un carattere per byte: rimetterle nel file dà gli stessi byte.
import fs from 'node:fs';

const BLOCCO = 4 * 1024 * 1024;
const APICE = 39; const PUNTO_VIRGOLA = 59; const BARRA = 47; const ASTERISCO = 42; const CANCELLETTO = 35;
const bianco = (c) => c === 32 || c === 10 || c === 13 || c === 9 || c === 12;

/** Chiama su(buffer, da, a, posizione) per ogni istruzione: [da, a) sono i byte dal primo carattere utile al «;» compreso, `posizione` è dove
 *  comincia nel file. Il buffer vale solo durante la chiamata. */
export function scorri(percorso, su) {
  const fd = fs.openSync(percorso, 'r');
  try {
    let b = Buffer.alloc(0);
    let base = 0; // posizione nel file di b[0]
    let i = 0; let da = -1; let stringa = false; let commento = false;
    for (;;) {
      const inizio = da < 0 ? i : da;
      const resto = b.subarray(inizio);
      const n = Buffer.allocUnsafe(resto.length + Math.max(BLOCCO, resto.length));
      resto.copy(n);
      const letti = fs.readSync(fd, n, resto.length, n.length - resto.length, null);
      base += inizio; i -= inizio;
      if (da >= 0) da = 0;
      b = n.subarray(0, resto.length + letti);
      const ultimo = letti === 0;
      for (; i < b.length; i++) {
        const c = b[i];
        if (commento) {
          if (c === ASTERISCO) {
            if (i + 1 >= b.length && !ultimo) break;
            if (b[i + 1] === BARRA) { commento = false; i++; }
          }
        } else if (stringa) {
          if (c === APICE) stringa = false;
        } else if (c === BARRA) {
          if (i + 1 >= b.length && !ultimo) break;
          if (b[i + 1] === ASTERISCO) { commento = true; i++; } else if (da < 0) da = i;
        } else if (c === PUNTO_VIRGOLA) {
          if (da >= 0) su(b, da, i + 1, base + da);
          da = -1;
        } else {
          if (c === APICE) stringa = true;
          if (da < 0 && !bianco(c)) da = i;
        }
      }
      if (ultimo) return;
    }
  } finally { fs.closeSync(fd); }
}

/** {id, classe, apre} dell'istruzione «#12=IFCWALL(…)»; `apre` è la posizione della parentesi. null se non è un'entità; classe '' se è composta. */
export function testata(b, da, a) {
  if (b[da] !== CANCELLETTO) return null;
  let i = da + 1; let id = 0; const primo = i;
  for (; i < a && b[i] >= 48 && b[i] <= 57; i++) id = id * 10 + b[i] - 48;
  if (i === primo) return null;
  while (i < a && bianco(b[i])) i++;
  if (b[i] !== 61) return null;
  i++;
  while (i < a && bianco(b[i])) i++;
  const nome = i;
  while (i < a && ((b[i] >= 65 && b[i] <= 90) || (b[i] >= 97 && b[i] <= 122) || (b[i] >= 48 && b[i] <= 57) || b[i] === 95)) i++;
  const classe = b.latin1Slice(nome, i).toUpperCase();
  while (i < a && bianco(b[i])) i++;
  return { id, classe, apre: i };
}

/** Intervalli [da, a) dei valori separati da virgola fra le parentesi che si aprono in t[apre], e la posizione della chiusura. */
export function argomenti(t, apre) {
  const fuori = [];
  let livello = 0; let da = apre + 1;
  const metti = (a) => {
    let x = da; let y = a;
    while (x < y && bianco(t.charCodeAt(x))) x++;
    while (y > x && bianco(t.charCodeAt(y - 1))) y--;
    if (y > x || fuori.length || a !== chiude) fuori.push([x, y]);
  };
  let chiude = -1;
  for (let i = apre; i < t.length; i++) {
    const c = t.charCodeAt(i);
    if (c === APICE) { i = t.indexOf("'", i + 1); if (i < 0) break; } else if (c === BARRA && t.charCodeAt(i + 1) === ASTERISCO) { i = t.indexOf('*/', i + 2) + 1; if (i <= 0) break; } else if (c === 40) livello++;
    else if (c === 41) { if (--livello === 0) { chiude = i; metti(i); return { valori: fuori, chiude }; } } else if (c === 44 && livello === 1) { metti(i); da = i + 1; }
  }
  throw new Error('istruzione STEP non leggibile');
}

const CODICE_S = (c) => String.fromCharCode(c.charCodeAt(0) + 128);
const utf8 = new TextDecoder('utf-8', { fatal: true });
/** Testo di un valore STEP «'…'» (con gli apici). */
export function leggiTesto(grezzo) {
  let t = grezzo.slice(1, -1).replaceAll("''", "'");
  if (/[\x80-\xff]/.test(t)) {
    // fuori norma ma diffuso: byte non ASCII scritti in chiaro, di solito UTF-8
    try { t = utf8.decode(Buffer.from(t, 'latin1')); } catch { /* resta latin1 */ }
  }
  if (!t.includes('\\')) return t;
  return t.replace(/\\X2\\((?:[0-9A-Fa-f]{4})*)\\X0\\|\\X4\\((?:[0-9A-Fa-f]{8})*)\\X0\\|\\X\\([0-9A-Fa-f]{2})|\\S\\([\s\S])|\\P[A-I]\\|\\\\/g, (tutto, x2, x4, x, s) => {
    if (x2 !== undefined) return x2.replace(/.{4}/g, (h) => String.fromCharCode(parseInt(h, 16)));
    if (x4 !== undefined) return x4.replace(/.{8}/g, (h) => { const n = parseInt(h, 16); return n <= 0x10ffff ? String.fromCodePoint(n) : '\ufffd'; });
    if (x !== undefined) return String.fromCharCode(parseInt(x, 16));
    if (s !== undefined) return CODICE_S(s);
    return tutto === '\\\\' ? '\\' : '';
  });
}

const esa = (n, cifre) => n.toString(16).toUpperCase().padStart(cifre, '0');
/** Il valore STEP «'…'» di un testo: apici e barre raddoppiati, accenti e altri alfabeti come \X2\…\X0\, oltre il piano base \X4\…\X0\. */
export function scriviTesto(testo) {
  let fuori = ''; let aperto = '';
  const chiudi = () => { if (aperto) { fuori += '\\X0\\'; aperto = ''; } };
  for (const c of testo.toWellFormed()) {
    const n = c.codePointAt(0);
    if (n >= 32 && n <= 126) {
      chiudi();
      fuori += c === "'" ? "''" : c === '\\' ? '\\\\' : c;
      continue;
    }
    const serve = n > 0xffff ? 'X4' : 'X2';
    if (aperto !== serve) { chiudi(); fuori += `\\${serve}\\`; aperto = serve; }
    fuori += esa(n, serve === 'X4' ? 8 : 4);
  }
  chiudi();
  return `'${fuori}'`;
}

/** Numero reale come lo vuole lo STEP: sempre con il punto, esponente «E». */
export function scriviReale(n) {
  if (!Number.isFinite(n)) throw new Error('numero non valido');
  let [mantissa, esponente] = String(Object.is(n, -0) ? 0 : n).split('e');
  if (!mantissa.includes('.')) mantissa += '.';
  return esponente === undefined ? mantissa : `${mantissa}E${esponente.replace('+', '')}`;
}

export const riferimenti = (t) => {
  const fuori = [];
  // i riferimenti dentro un testo non contano
  const r = /'[^']*'|#(\d+)/g;
  for (let m = r.exec(t); m; m = r.exec(t)) if (m[1] !== undefined) fuori.push(Number(m[1]));
  return fuori;
};

/** Posizione di ogni entità: due colonne di numeri, in ordine di id. */
export class Posizioni {
  #id = new Float64Array(1 << 16); #dove = new Float64Array(1 << 16); #ordinate = true;
  quante = 0; massimo = 0;

  aggiungi(id, dove) {
    if (this.quante === this.#id.length) {
      const cresci = (v) => { const n = new Float64Array(v.length * 2); n.set(v); return n; };
      this.#id = cresci(this.#id); this.#dove = cresci(this.#dove);
    }
    if (id <= this.massimo && this.quante) this.#ordinate = false;
    this.#id[this.quante] = id; this.#dove[this.quante++] = dove;
    if (id > this.massimo) this.massimo = id;
  }

  /** Dopo l'ultima aggiunta; restituisce un id ripetuto, se c'è. */
  chiudi() {
    if (!this.#ordinate) {
      const ordine = new Uint32Array(this.quante).map((_, i) => i).sort((a, b) => this.#id[a] - this.#id[b]);
      this.#id = Float64Array.from(ordine, (i) => this.#id[i]);
      this.#dove = Float64Array.from(ordine, (i) => this.#dove[i]);
    }
    for (let i = 1; i < this.quante; i++) if (this.#id[i] === this.#id[i - 1]) return this.#id[i];
    return null;
  }

  di(id) {
    let a = 0; let b = this.quante - 1;
    while (a <= b) {
      const m = (a + b) >> 1; const x = this.#id[m];
      if (x === id) return this.#dove[m];
      if (x < id) a = m + 1; else b = m - 1;
    }
    return -1;
  }
}

/** Istruzioni singole, lette dove servono. */
export class Lettore {
  #fd;
  constructor(percorso) { this.#fd = fs.openSync(percorso, 'r'); }

  /** Il testo dell'istruzione che comincia in [dove], «;» compreso. */
  istruzione(dove) {
    for (let misura = 512; ; misura *= 4) {
      const b = Buffer.allocUnsafe(misura);
      const letti = fs.readSync(this.#fd, b, 0, misura, dove);
      const t = b.latin1Slice(0, letti);
      for (let i = 0; i < t.length; i++) {
        const c = t.charCodeAt(i);
        if (c === APICE) { i = t.indexOf("'", i + 1); if (i < 0) break; } else if (c === BARRA && t.charCodeAt(i + 1) === ASTERISCO) { i = t.indexOf('*/', i + 2) + 1; if (i <= 0) break; } else if (c === PUNTO_VIRGOLA) return t.slice(0, i + 1);
      }
      if (letti < misura) throw new Error('istruzione STEP senza fine');
    }
  }

  chiudi() { fs.closeSync(this.#fd); }
}
