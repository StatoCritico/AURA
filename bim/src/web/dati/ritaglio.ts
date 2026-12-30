/** Triangoli e segmenti tagliati da un piano: senza libreria, si provano da soli. */

/** Resta la parte con n·p + c ≥ 0. */
export interface Semispazio { n: [number, number, number]; c: number }

/** Taglia triangoli (9 numeri l'uno). I punti nuovi si calcolano sempre nello stesso verso: due triangoli vicini
 *  ottengono lo stesso punto e fra loro non resta uno spigolo finto. */
export function tagliaTriangoli(t: ArrayLike<number>, s: Semispazio): number[] {
  const { n: [nx, ny, nz], c } = s;
  const r: number[] = [];
  const d = [0, 0, 0];
  const poli: number[] = [];
  for (let i = 0; i + 8 < t.length; i += 9) {
    let fuori = 0;
    for (let j = 0; j < 3; j++) {
      const k = i + j * 3;
      const x = nx * t[k] + ny * t[k + 1] + nz * t[k + 2] + c;
      d[j] = Math.abs(x) < 1e-6 ? 0 : x;
      if (d[j] < 0) fuori++;
    }
    if (!fuori) {
      for (let j = 0; j < 9; j++) r.push(t[i + j]);
      continue;
    }
    if (d[0] <= 0 && d[1] <= 0 && d[2] <= 0) continue;
    poli.length = 0;
    for (let j = 0; j < 3; j++) {
      const g = (j + 1) % 3;
      const a = i + j * 3, b = i + g * 3;
      if (d[j] >= 0) poli.push(t[a], t[a + 1], t[a + 2]);
      if ((d[j] < 0 && d[g] > 0) || (d[j] > 0 && d[g] < 0)) {
        const [p, q, dp, dq] = d[j] < 0 ? [a, b, d[j], d[g]] : [b, a, d[g], d[j]];
        const f = dp / (dp - dq);
        for (let m = 0; m < 3; m++) poli.push(t[p + m] + (t[q + m] - t[p + m]) * f);
      }
    }
    for (let j = 3; j + 5 < poli.length; j += 3) {
      r.push(poli[0], poli[1], poli[2], poli[j], poli[j + 1], poli[j + 2], poli[j + 3], poli[j + 4], poli[j + 5]);
    }
  }
  return r;
}

/** Segmenti piani (x1,y1,x2,y2) tenuti fra due valori di y. */
export function fasciaY(s: Float32Array, y0: number, y1: number): Float32Array {
  const r: number[] = [];
  for (let i = 0; i + 3 < s.length; i += 4) {
    let [ax, ay, bx, by] = [s[i], s[i + 1], s[i + 2], s[i + 3]];
    if (Math.max(ay, by) < y0 || Math.min(ay, by) > y1) continue;
    const taglia = (y: number) => ax + ((bx - ax) * (y - ay)) / (by - ay);
    if (ay < y0) [ax, ay] = [taglia(y0), y0];
    else if (ay > y1) [ax, ay] = [taglia(y1), y1];
    if (by < y0) [bx, by] = [taglia(y0), y0];
    else if (by > y1) [bx, by] = [taglia(y1), y1];
    r.push(ax, ay, bx, by);
  }
  return new Float32Array(r);
}

/** Toglie i segmenti ripetuti (spigoli in comune fra elementi accostati) e quelli più corti di un decimo di millimetro. */
export function senzaDoppioni(s: number[]): Float32Array {
  const visti = new Set<string>();
  const r: number[] = [];
  const q = (v: number) => Math.round(v * 2000);
  for (let i = 0; i + 3 < s.length; i += 4) {
    if (Math.hypot(s[i] - s[i + 2], s[i + 1] - s[i + 3]) < 1e-4) continue;
    const a = `${q(s[i])},${q(s[i + 1])}`, b = `${q(s[i + 2])},${q(s[i + 3])}`;
    const k = a < b ? `${a};${b}` : `${b};${a}`;
    if (visti.has(k)) continue;
    visti.add(k);
    r.push(s[i], s[i + 1], s[i + 2], s[i + 3]);
  }
  return new Float32Array(r);
}

export function riquadroDi(...s: Float32Array[]): [number, number, number, number] | null {
  const q: [number, number, number, number] = [Infinity, Infinity, -Infinity, -Infinity];
  for (const x of s) {
    for (let i = 0; i + 1 < x.length; i += 2) {
      if (x[i] < q[0]) q[0] = x[i];
      if (x[i] > q[2]) q[2] = x[i];
      if (x[i + 1] < q[1]) q[1] = x[i + 1];
      if (x[i + 1] > q[3]) q[3] = x[i + 1];
    }
  }
  return Number.isFinite(q[0]) ? q : null;
}
