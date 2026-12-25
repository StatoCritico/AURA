// Fase larga del clash: albero di riquadri [minx,miny,minz,maxx,maxy,maxz], costruzione O(n log² n), ricerca O(log n + trovati).

const FOGLIA = 8;

export class AlberoScatole {
  /** @param {number[][]} scatole */
  constructor(scatole) {
    this.scatole = scatole;
    this.radice = scatole.length ? this.#costruisci(scatole.map((_, i) => i)) : null;
  }

  #costruisci(indici) {
    const box = [Infinity, Infinity, Infinity, -Infinity, -Infinity, -Infinity];
    const centri = [Infinity, Infinity, Infinity, -Infinity, -Infinity, -Infinity];
    for (const i of indici) {
      const s = this.scatole[i];
      for (let k = 0; k < 3; k++) {
        box[k] = Math.min(box[k], s[k]); box[k + 3] = Math.max(box[k + 3], s[k + 3]);
        const c = (s[k] + s[k + 3]) / 2;
        centri[k] = Math.min(centri[k], c); centri[k + 3] = Math.max(centri[k + 3], c);
      }
    }
    if (indici.length <= FOGLIA) return { box, indici };
    let asse = 0;
    for (let k = 1; k < 3; k++) if (centri[k + 3] - centri[k] > centri[asse + 3] - centri[asse]) asse = k;
    const chiave = (i) => this.scatole[i][asse] + this.scatole[i][asse + 3];
    indici.sort((a, b) => chiave(a) - chiave(b) || a - b);
    const meta = indici.length >> 1;
    return { box, a: this.#costruisci(indici.slice(0, meta)), b: this.#costruisci(indici.slice(meta)) };
  }

  /** Indici dei riquadri che si sovrappongono a `s` di più di `margine` su ogni asse (negativo = distanza ammessa). */
  cerca(s, margine) {
    const trovati = [];
    const pila = this.radice ? [this.radice] : [];
    while (pila.length) {
      const n = pila.pop();
      if (!sovrapposti(n.box, s, margine)) continue;
      if (n.indici) { for (const i of n.indici) if (sovrapposti(this.scatole[i], s, margine)) trovati.push(i); } else pila.push(n.a, n.b);
    }
    return trovati;
  }
}

/** Vero se per separare i due riquadri lungo un asse serve uno spostamento maggiore di `margine`. */
export function sovrapposti(p, q, margine) {
  return p[3] - q[0] > margine && q[3] - p[0] > margine
    && p[4] - q[1] > margine && q[4] - p[1] > margine
    && p[5] - q[2] > margine && q[5] - p[2] > margine;
}

/** Riquadro comune; dove i due non si toccano, lo spazio fra loro. */
export function comune(p, q) {
  const r = [0, 0, 0, 0, 0, 0];
  for (let k = 0; k < 3; k++) {
    const a = Math.max(p[k], q[k]); const b = Math.min(p[k + 3], q[k + 3]);
    r[k] = Math.min(a, b); r[k + 3] = Math.max(a, b);
  }
  return r;
}
