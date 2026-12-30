/** SHA-256 in esadecimale. `crypto.subtle` c'è solo in HTTPS: dove AURA gira in HTTP nella rete interna si calcola qui. */
export async function sha256(b: Uint8Array): Promise<string> {
  const r = globalThis.crypto?.subtle ? new Uint8Array(await crypto.subtle.digest("SHA-256", b as BufferSource)) : calcolata(b);
  return [...r].map((x) => x.toString(16).padStart(2, "0")).join("");
}
const primi = (n: number): number[] => {
  const p: number[] = [];
  for (let i = 2; p.length < n; i++) if (p.every((x) => i % x)) p.push(i);
  return p;
};
const parte = (x: number): number => ((x - Math.floor(x)) * 2 ** 32) | 0;
const K = Int32Array.from(primi(64), (x) => parte(Math.cbrt(x)));
export function calcolata(b: Uint8Array): Uint8Array {
  const h = Int32Array.from(primi(8), (x) => parte(Math.sqrt(x)));
  const w = new Int32Array(64);
  const coda = new Uint8Array(((b.length % 64) + 9 > 64 ? 128 : 64));
  const interi = b.length - (b.length % 64);
  coda.set(b.subarray(interi));
  coda[b.length % 64] = 0x80;
  const v = new DataView(coda.buffer);
  v.setUint32(coda.length - 8, Math.floor((b.length * 8) / 2 ** 32));
  v.setUint32(coda.length - 4, (b.length * 8) >>> 0);
  const giro = (x: number, n: number) => (x >>> n) | (x << (32 - n));
  const blocco = (d: Uint8Array, p: number) => {
    for (let i = 0; i < 16; i++) w[i] = (d[p + i * 4] << 24) | (d[p + i * 4 + 1] << 16) | (d[p + i * 4 + 2] << 8) | d[p + i * 4 + 3];
    for (let i = 16; i < 64; i++) {
      const a = w[i - 15], c = w[i - 2];
      w[i] = (w[i - 16] + (giro(a, 7) ^ giro(a, 18) ^ (a >>> 3)) + w[i - 7] + (giro(c, 17) ^ giro(c, 19) ^ (c >>> 10))) | 0;
    }
    let [a, e, c, d2, f, g, m, n] = h;
    for (let i = 0; i < 64; i++) {
      const t = (n + (giro(f, 6) ^ giro(f, 11) ^ giro(f, 25)) + ((f & g) ^ (~f & m)) + K[i] + w[i]) | 0;
      const u = ((giro(a, 2) ^ giro(a, 13) ^ giro(a, 22)) + ((a & e) ^ (a & c) ^ (e & c))) | 0;
      [n, m, g, f, d2, c, e, a] = [m, g, f, (d2 + t) | 0, c, e, a, (t + u) | 0];
    }
    [a, e, c, d2, f, g, m, n].forEach((x, i) => { h[i] = (h[i] + x) | 0; });
  };
  for (let p = 0; p < interi; p += 64) blocco(b, p);
  for (let p = 0; p < coda.length; p += 64) blocco(coda, p);
  const r = new Uint8Array(32);
  const u = new DataView(r.buffer);
  h.forEach((x, i) => u.setInt32(i * 4, x));
  return r;
}
