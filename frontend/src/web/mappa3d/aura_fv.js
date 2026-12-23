"use strict";
// Modelli 3D dei pannelli (23/12/2026): calcoli puri (posa, passo fra le file, aree, tagli dei poligoni), geometria dei
// moduli e livello WebGL «custom» di MapLibre che li disegna con la profondità condivisa con edifici e three.js. Lo usa
// aura_impianti.js. Senza librerie. Le formule di posa, file e aree sono quelle di common/energia/geometria.py e di
// lib/ui/energia/fv_calcoli.dart (stessi casi di prova: frontend/src/test/dati/fv_posa.json).
//
// Convenzioni: pianta in metri, x est e y nord; azimut = verso in cui scendono i moduli (0 nord, 90 est, 180 sud).
(function (radice) {
  const MODULO = 2.3, LARGO = 1.15, DISTACCO_FILE = 0.5, DECLINAZIONE = 23.44, FILE_INCLINAZIONE = 30, FILE_AZIMUT = 180;
  const DENSITA = 0.2, DENSITA_FILE = 0.1, SPESSORE = 0.05, GR = Math.PI / 180;
  const PASSO_SOSTEGNI = 3, MAX_SOSTEGNI = 4000;

  // ------------------------------------------------------------------ calcoli (gemelli di geometria.py)
  function posaDi(s, tipologia) {
    if (tipologia === "terra") return "file";
    if (tipologia === "pensilina") return "piano";
    const i = +s.inclinazione || 0;
    if (["piano", "aderente", "file"].includes(s.posa)) return s.posa === "piano" && i > 0 ? "file" : s.posa;
    return i > 0 ? "aderente" : "piano";
  }
  const verso = (azimut) => [Math.sin(azimut * GR), Math.cos(azimut * GR)];
  const lungo = (p, d) => p[0] * d[0] + p[1] * d[1];
  function passoFile(inclinazione, azimut, lat) {
    const b = inclinazione * GR, sole = Math.max(5, 90 - Math.abs(lat) - DECLINAZIONE) * GR, profonda = MODULO * Math.cos(b);
    const ombra = MODULO * Math.sin(b) / Math.tan(sole) * Math.cos((azimut - FILE_AZIMUT) * GR);
    return [profonda, profonda + Math.max(DISTACCO_FILE, ombra >= 0 ? ombra : -ombra - profonda)];
  }
  function fileModuli(p, inclinazione, azimut, lat) {
    const d = verso(azimut), s = p.map((v) => lungo(v, d)), hi = Math.max(...s), lo = Math.min(...s);
    const [profonda, passo] = passoFile(inclinazione, azimut, lat), out = [];
    const n = Math.max(1, Math.floor((hi - lo - profonda) / passo + 1e-6) + 1);
    for (let k = 0; k < n; k++) out.push([hi - k * passo - profonda, hi - k * passo]);
    return out;
  }
  // parte del poligono dove segno × (p·d − limite) >= 0
  function semipiano(p, d, limite, segno) {
    const out = [];
    for (let i = 0; i < p.length; i++) {
      const a = p[i], b = p[(i + 1) % p.length], x = (lungo(a, d) - limite) * segno, y = (lungo(b, d) - limite) * segno;
      if (x >= 0) out.push(a);
      if ((x > 0 && y < 0) || (x < 0 && y > 0)) { const t = x / (x - y); out.push([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]); }
    }
    return out.length < 3 ? [] : out;
  }
  function taglia(p, d, da, a) { const q = semipiano(p, d, da, 1); return q.length ? semipiano(q, d, a, -1) : []; }
  function segno(p) { let s = 0; for (let i = 0; i < p.length; i++) { const a = p[i], b = p[(i + 1) % p.length]; s += a[0] * b[1] - b[0] * a[1]; } return s / 2; }
  const area = (p) => Math.abs(segno(p));
  function areaModuli(p, posa, inclinazione, azimut, lat) {
    const b = inclinazione === null || inclinazione === undefined ? (posa === "file" ? FILE_INCLINAZIONE : 0) : +inclinazione, c = Math.cos(b * GR);
    if (posa !== "file") return area(p) / c;
    const az = azimut === null || azimut === undefined ? FILE_AZIMUT : +azimut, d = verso(az);
    return fileModuli(p, b, az, lat).reduce((t, [da, a]) => t + area(taglia(p, d, da, a)), 0) / c;
  }
  const stima = (p, posa, inclinazione, azimut, lat) => (posa === "file" ? area(p) * DENSITA_FILE : areaModuli(p, posa, inclinazione, azimut, lat) * DENSITA);
  // verso della pensilina: perpendicolare al lato più lungo, dalla parte più vicina al sud
  function azimutLatoLungo(p) {
    let L = -1, az = FILE_AZIMUT;
    p.forEach((a, i) => { const b = p[(i + 1) % p.length], l = Math.hypot(b[0] - a[0], b[1] - a[1]);
      if (l > L + 0.01) { L = l; az = (Math.atan2(b[0] - a[0], b[1] - a[1]) / GR + 90 + 720) % 180; } });
    return Math.round(az < 90 ? az + 180 : az) % 360;
  }

  // ------------------------------------------------------------------ poligoni
  // triangoli di un poligono semplice, anche concavo (taglio delle orecchie)
  function triangoli(poligono) {
    const p = poligono.filter((a, i) => { const b = poligono[(i + 1) % poligono.length]; return Math.hypot(a[0] - b[0], a[1] - b[1]) > 1e-6; });
    if (p.length < 3) return [];
    if (segno(p) < 0) p.reverse();
    const v = p.map((_, i) => i), out = [];
    const cr = (a, b, c) => (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
    while (v.length > 3) {
      let taglio = -1;
      for (let i = 0; i < v.length && taglio < 0; i++) {
        const a = p[v[(i + v.length - 1) % v.length]], b = p[v[i]], c = p[v[(i + 1) % v.length]], k = cr(a, b, c);
        if (Math.abs(k) < 1e-9) { v.splice(i, 1); taglio = -2; break; }            // vertice allineato
        if (k < 0) continue;
        if (!v.some((j) => { const q = p[j]; return q !== a && q !== b && q !== c && cr(a, b, q) >= 0 && cr(b, c, q) >= 0 && cr(c, a, q) >= 0; })) taglio = i;
      }
      if (taglio === -2) continue;
      if (taglio < 0) taglio = 0;                                                    // poligono degenere: si va avanti lo stesso
      const n = v.length;
      out.push([p[v[(taglio + n - 1) % n]], p[v[taglio]], p[v[(taglio + 1) % n]]]);
      v.splice(taglio, 1);
    }
    if (v.length === 3) out.push(v.map((i) => p[i]));
    return out.filter((t) => area(t) > 1e-6);
  }
  // intersezione di due poligoni convessi (b antiorario)
  function convessi(a, b) {
    let q = a;
    for (let i = 0; i < b.length && q.length; i++) {
      const u = b[i], w = b[(i + 1) % b.length], n = [-(w[1] - u[1]), w[0] - u[0]];
      q = semipiano(q, n, lungo(u, n), 1);
    }
    return q.length && area(q) > 1e-5 ? q : [];
  }
  // tratti del segmento ab dentro un poligono convesso antiorario: [t0, t1] o null
  function trattoDentro(a, b, c) {
    let t0 = 0, t1 = 1;
    for (let i = 0; i < c.length; i++) {
      const u = c[i], w = c[(i + 1) % c.length], n = [-(w[1] - u[1]), w[0] - u[0]], k = lungo(u, n);
      const x = lungo(a, n) - k, y = lungo(b, n) - k, m = 1e-6 * Math.hypot(n[0], n[1]);
      if (x < -m && y < -m) return null;
      if (Math.abs(x - y) < 1e-12) continue;
      const t = x / (x - y);
      if (x < 0) t0 = Math.max(t0, t); else if (y < 0) t1 = Math.min(t1, t);
    }
    return t1 - t0 > 1e-6 ? [t0, t1] : null;
  }
  // intervalli (lungo e) della retta p·d = s dentro il poligono; e perpendicolare a d
  function tagli(p, d, e, s) {
    const x = [];
    for (let i = 0; i < p.length; i++) {
      const a = p[i], b = p[(i + 1) % p.length], u = lungo(a, d) - s, w = lungo(b, d) - s;
      if ((u > 0) !== (w > 0)) { const t = u / (u - w); x.push(lungo(a, e) + (lungo(b, e) - lungo(a, e)) * t); }
    }
    x.sort((i, j) => i - j);
    const out = [];
    for (let i = 0; i + 1 < x.length; i += 2) if (x[i + 1] - x[i] > 0.02) out.push([x[i], x[i + 1]]);
    return out;
  }
  const lerp = (a, b, t) => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];

  // ------------------------------------------------------------------ volumi
  // vertice: x, y, z (metri dall'origine), u, v (metri sul modulo), r, g, b, faccia superiore (1) o no (0)
  const CAMPI = 9;
  const BORDO = [0.74, 0.77, 0.8], SOTTO = [0.36, 0.38, 0.41], SOSTEGNO = [0.5, 0.52, 0.54];
  const colore = (css) => [1, 3, 5].map((i) => parseInt(css.slice(i, i + 2), 16) / 255);
  function luce(gx, gy) { const n = Math.hypot(gx, gy, 1); return 0.78 + 0.26 * Math.max(0, (-gx * -0.25 + -gy * -0.55 + 0.8) / n); }
  // `metti(p)`: pianta (metri della superficie) → [x, y] rispetto all'origine del blocco
  function costruttore(metti) {
    const V = [];
    const vertice = (p, z, uv, c, sopra) => { const [x, y] = metti(p); V.push(x, y, z, uv ? uv[0] : 0, uv ? uv[1] : 0, c[0], c[1], c[2], sopra); };
    return {
      V,
      // lastra: pezzi convessi con la quota z(p) della faccia superiore, trama uv(p), lati [a, b] con lo spessore
      lastra(pezzi, z, uv, c, lati) {
        for (const q of pezzi) for (let i = 1; i + 1 < q.length; i++) for (const p of [q[0], q[i], q[i + 1]]) vertice(p, z(p), uv(p), c, 1);
        for (const q of pezzi) for (let i = 1; i + 1 < q.length; i++) for (const p of [q[0], q[i], q[i + 1]]) vertice(p, z(p) - SPESSORE, null, SOTTO, 0);
        for (const [a, b] of lati) for (const [p, k] of [[a, 0], [b, 0], [b, 1], [a, 0], [b, 1], [a, 1]]) vertice(p, z(p) - k * SPESSORE, null, BORDO, 0);
      },
      // sostegno verticale quadrato, da z0 a z1
      palo(c, r, z0, z1, d = [0, 1]) {
        if (z1 - z0 < 0.03) return;
        const e = [d[1], -d[0]], v = [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([i, j]) => [c[0] + r * (i * e[0] + j * d[0]), c[1] + r * (i * e[1] + j * d[1])]);
        v.forEach((a, i) => { const b = v[(i + 1) % 4], k = SOSTEGNO.map((x) => x * (i % 2 ? 0.82 : 1.05));
          for (const [p, z] of [[a, z0], [b, z0], [b, z1], [a, z0], [b, z1], [a, z1]]) vertice(p, z, null, k, 0); });
      },
    };
  }
  // piano inclinato con il bordo più basso del poligono alla quota z0
  function piano(p, inclinazione, azimut, z0) {
    const d = verso(azimut || 0), t = Math.tan((+inclinazione || 0) * GR), hi = Math.max(...p.map((v) => lungo(v, d)));
    return (q) => z0 + (hi - lungo(q, d)) * t;
  }
  // assi della trama: lungo la pendenza o, se è orizzontale, perpendicolare al lato più lungo; origine sul bordo
  function trama(p, d, c) {
    const e = [d[1], -d[0]], s0 = Math.max(...p.map((v) => lungo(v, d))), e0 = Math.min(...p.map((v) => lungo(v, e)));
    return (q) => [lungo(q, e) - e0, (s0 - lungo(q, d)) / c];
  }
  const lati = (p) => p.map((a, i) => [a, p[(i + 1) % p.length]]);
  // sostegni lungo il bordo, rientrati di `dentro` metri
  function perimetro(p, passo, rientro) {
    const ccw = segno(p) > 0 ? 1 : -1, out = [];
    for (const [a, b] of lati(p)) {
      const L = Math.hypot(b[0] - a[0], b[1] - a[1]);
      if (L < 2 * rientro + 0.2) continue;
      const n = [-(b[1] - a[1]) / L * ccw * rientro, (b[0] - a[0]) / L * ccw * rientro], k = Math.max(1, Math.round((L - 2 * rientro) / passo));
      for (let i = 0; i < k; i++) { const q = lerp(a, b, (rientro + (L - 2 * rientro) * i / k) / L); out.push([q[0] + n[0], q[1] + n[1]]); }
    }
    return out;
  }
  // Piano unico (tetto piano, pensilina, falda senza modello): `base` = quota d'appoggio, `piede` = da
  // dove partono i sostegni (la gronda, se il tetto sotto ha le falde), `alto` = altezza del bordo basso.
  // Restituisce i lati [[p, z], [p, z]] della faccia superiore.
  function pianoUnico(C, p, { inclinazione, azimut, base, piede = base, alto, colore: c, sostegni }) {
    const t = Math.tan((+inclinazione || 0) * GR), d = verso(t ? azimut ?? FILE_AZIMUT : azimutLatoLungo(p)), z = piano(p, inclinazione, t ? azimut ?? FILE_AZIMUT : 0, base + alto);
    const k = luce(-d[0] * t, -d[1] * t);
    C.lastra(triangoli(p), z, trama(p, d, Math.cos((+inclinazione || 0) * GR)), c.map((x) => Math.min(1, x * k)), lati(p));
    if (sostegni === "pensilina") for (const q of perimetro(p, 5, 0.35)) C.palo(q, 0.11, 0, z(q) - SPESSORE, d);
    else if (sostegni) for (const q of perimetro(p, PASSO_SOSTEGNI, 0.15)) C.palo(q, 0.03, piede, z(q) - SPESSORE, d);
    return lati(p).map((l) => l.map((q) => [q, z(q)]));
  }
  // File inclinate su cavalletti. I lati restituiti sono quelli dell'area, alla quota d'appoggio.
  function file(C, p, { inclinazione, azimut, base, piede = base, alto, colore: c, lat }) {
    const b = inclinazione ?? FILE_INCLINAZIONE, az = azimut ?? FILE_AZIMUT, d = verso(az), e = [d[1], -d[0]], t = Math.tan(b * GR), k = luce(-d[0] * t, -d[1] * t);
    const col = c.map((x) => Math.min(1, x * k)), tri = triangoli(p), e0 = Math.min(...p.map((v) => lungo(v, e)));
    const strisce = fileModuli(p, b, az, lat), passo = Math.max(PASSO_SOSTEGNI, strisce.length * (Math.max(...p.map((v) => lungo(v, e))) - e0) * 2 / MAX_SOSTEGNI);
    const pt = (s, x) => [s * d[0] + x * e[0], s * d[1] + x * e[1]];
    for (const [da, a] of strisce) {
      const pezzi = tri.map((q) => taglia(q, d, da, a)).filter((q) => q.length && area(q) > 1e-4), z = (q) => base + alto + (a - lungo(q, d)) * t;
      const bordi = [];
      for (const s of [da + 1e-3, a - 1e-3]) for (const [x, y] of tagli(p, d, e, s)) bordi.push([pt(s, x), pt(s, y)]);
      for (const [u, w] of lati(p)) {
        const x = lungo(u, d), y = lungo(w, d);
        if (Math.abs(x - y) < 1e-6 || Math.max(x, y) <= da || Math.min(x, y) >= a) continue;
        const f = (s) => Math.min(1, Math.max(0, (s - x) / (y - x)));
        bordi.push([lerp(u, w, f(x < y ? da : a)), lerp(u, w, f(x < y ? a : da))]);
      }
      C.lastra(pezzi, z, (q) => [lungo(q, e) - e0, (a - lungo(q, d)) / Math.cos(b * GR)], col, bordi);
      for (const f of [0.12, 0.88]) {
        const s = a - (a - da) * f;
        for (const [x, y] of tagli(p, d, e, s)) {
          const n = Math.max(1, Math.round((y - x - 0.4) / passo));
          for (let i = 0; i <= n; i++) { const q = pt(s, y - x < 0.5 ? (x + y) / 2 : x + 0.2 + (y - x - 0.4) * i / n); C.palo(q, 0.035, piede, z(q) - SPESSORE, d); }
        }
      }
    }
    return lati(p).map((l) => l.map((q) => [q, base + 0.05]));
  }
  // parti del poligono sulle falde: [{ falda, pezzi (convessi), area }]; falda = { pts, z(p) }
  function sulleFalde(p, falde) {
    const mio = triangoli(p), out = [];
    for (const f of falde) {
      const suo = f.tri || (f.tri = triangoli(f.pts.map((q) => [q[0], q[1]]))), pezzi = [];
      for (const a of mio) for (const b of suo) { const q = convessi(a, b); if (q.length) pezzi.push(q); }
      if (pezzi.length) out.push({ falda: f, pezzi, area: pezzi.reduce((t, q) => t + area(q), 0) });
    }
    return out;
  }
  function gradiente(f, p) { const z = f.z(p); return [f.z([p[0] + 1, p[1]]) - z, f.z([p[0], p[1] + 1]) - z]; }
  // inclinazione e azimut (verso in cui scende) di una falda
  function pendenza(f) {
    const [gx, gy] = gradiente(f, f.pts[0]), i = Math.atan(Math.hypot(gx, gy)) / GR;
    return { inclinazione: Math.round(i * 10) / 10, azimut: i < 0.5 ? null : Math.round((Math.atan2(-gx, -gy) / GR + 360) % 360) % 360 };
  }
  // Moduli complanari alle falde, staccati di `alto` metri
  function aderenti(C, p, parti, { alto, colore: c }) {
    const out = [];
    for (const { falda: f, pezzi } of parti) {
      const [gx, gy] = gradiente(f, f.pts[0]), g = Math.hypot(gx, gy), d = g > 0.02 ? [-gx / g, -gy / g] : verso(azimutLatoLungo(p)), k = luce(gx, gy);
      const z = (q) => f.z(q) + alto, bordi = [];
      for (const [a, b] of lati(p)) {
        const l = f.tri.map((q) => trattoDentro(a, b, segno(q) > 0 ? q : [...q].reverse())).filter(Boolean).sort((x, y) => x[0] - y[0]), u = [];
        for (const x of l) if (u.length && x[0] <= u[u.length - 1][1] + 1e-4) u[u.length - 1][1] = Math.max(u[u.length - 1][1], x[1]); else u.push([...x]);
        for (const [t0, t1] of u) bordi.push([lerp(a, b, t0), lerp(a, b, t1)]);
      }
      C.lastra(pezzi, z, trama(pezzi.flat(), d, 1 / Math.hypot(g, 1)), c.map((x) => Math.min(1, x * k)), bordi);
      out.push(...bordi.map((l) => l.map((q) => [q, z(q)])));
    }
    return out;
  }

  // ------------------------------------------------------------------ livello «custom» di MapLibre (WebGL 2)
  const VERTICI = `#version 300 es
in vec3 a_pos; in vec2 a_uv; in vec4 a_col;
uniform mat4 u_m; out vec2 v_uv; out vec4 v_col;
void main() { gl_Position = u_m * vec4(a_pos, 1.0); v_uv = a_uv; v_col = a_col; }`;
  // moduli di 1,15 × 2,3 m: cornice chiara, linea a metà; la trama svanisce quando è più fitta dei pixel
  const FRAMMENTI = `#version 300 es
precision highp float;
in vec2 v_uv; in vec4 v_col; uniform float u_alfa; out vec4 colore;
float linea(float x, float passo, float mezza) { float d = abs(fract(x / passo + 0.5) - 0.5) * passo, w = fwidth(x);
  return (1.0 - smoothstep(mezza, mezza + w, d)) * (1.0 - smoothstep(passo * 0.25, passo * 0.6, w)); }
void main() {
  vec3 c = v_col.rgb;
  if (v_col.a > 0.5) {
    float bordo = max(linea(v_uv.x, ${LARGO.toFixed(2)}, 0.02), linea(v_uv.y, ${MODULO.toFixed(2)}, 0.02));
    float mezzo = linea(v_uv.y + ${(MODULO / 2).toFixed(2)}, ${MODULO.toFixed(2)}, 0.008);
    c = mix(c, vec3(0.86, 0.9, 0.94), max(bordo * 0.75, mezzo * 0.35));
  }
  colore = vec4(c * u_alfa, u_alfa);
}`;
  // blocchi = [{ V, ox, oy, unita, alfa }]: vertici in metri dall'origine (ox, oy in coordinate di Mercatore)
  function strato(id, visibile) {
    let gl = null, prog = null, vao = null, buf = null, dove = {}, blocchi = [], nuovi = true, mappa = null;
    const S = { attivo: false, errore: null, triangoli: 0 };
    function compila(tipo, testo) {
      const s = gl.createShader(tipo);
      gl.shaderSource(s, testo); gl.compileShader(s);
      if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s) || "shader");
      return s;
    }
    S.livello = {
      id, type: "custom", renderingMode: "3d",
      onAdd(m, contesto) {
        mappa = m; gl = contesto; S.attivo = false;
        try {
          if (typeof WebGL2RenderingContext === "undefined" || !(gl instanceof WebGL2RenderingContext)) throw new Error("serve WebGL 2");
          prog = gl.createProgram();
          gl.attachShader(prog, compila(gl.VERTEX_SHADER, VERTICI));
          gl.attachShader(prog, compila(gl.FRAGMENT_SHADER, FRAMMENTI));
          gl.linkProgram(prog);
          if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(prog) || "programma");
          dove = { m: gl.getUniformLocation(prog, "u_m"), alfa: gl.getUniformLocation(prog, "u_alfa") };
          vao = gl.createVertexArray(); buf = gl.createBuffer();
          gl.bindVertexArray(vao); gl.bindBuffer(gl.ARRAY_BUFFER, buf);
          for (const [nome, n, da] of [["a_pos", 3, 0], ["a_uv", 2, 3], ["a_col", 4, 5]]) {
            const k = gl.getAttribLocation(prog, nome);
            gl.enableVertexAttribArray(k); gl.vertexAttribPointer(k, n, gl.FLOAT, false, CAMPI * 4, da * 4);
          }
          gl.bindVertexArray(null);
          nuovi = true; S.attivo = true; S.errore = null;
        } catch (e) { S.errore = String(e && e.message ? e.message : e); }
      },
      onRemove() { if (gl && prog) { gl.deleteProgram(prog); gl.deleteBuffer(buf); gl.deleteVertexArray(vao); } prog = null; S.attivo = false; },
      render(_, args) {
        if (!S.attivo || !blocchi.length || !visibile()) return;
        const M = args && args.defaultProjectionData ? args.defaultProjectionData.mainMatrix : args;
        gl.useProgram(prog); gl.bindVertexArray(vao);
        if (nuovi) {
          let n = 0;
          for (const b of blocchi) { b.primo = n / CAMPI; b.quanti = b.V.length / CAMPI; n += b.V.length; }
          const tutti = new Float32Array(n);
          for (const b of blocchi) tutti.set(b.V, b.primo * CAMPI);
          gl.bindBuffer(gl.ARRAY_BUFFER, buf); gl.bufferData(gl.ARRAY_BUFFER, tutti, gl.STATIC_DRAW);
          nuovi = false;
        }
        gl.disable(gl.CULL_FACE); gl.enable(gl.DEPTH_TEST); gl.depthFunc(gl.LEQUAL); gl.depthMask(true);
        gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
        for (const pieni of [true, false]) for (const b of blocchi) {
          if ((b.alfa >= 1) !== pieni || !b.quanti) continue;
          // matrice in doppia precisione: Mercatore (0-1) ← metri dall'origine, y verso nord
          const m = new Float32Array(16), u = b.unita;
          for (let r = 0; r < 4; r++) { m[r] = M[r] * u; m[4 + r] = -M[4 + r] * u; m[8 + r] = M[8 + r] * u; m[12 + r] = M[r] * b.ox + M[4 + r] * b.oy + M[12 + r]; }
          gl.uniformMatrix4fv(dove.m, false, m); gl.uniform1f(dove.alfa, b.alfa);
          // trasparenti: prima la sola profondità, così si vede soltanto la faccia davanti
          if (!pieni) { gl.colorMask(false, false, false, false); gl.drawArrays(gl.TRIANGLES, b.primo, b.quanti); gl.colorMask(true, true, true, true); }
          gl.drawArrays(gl.TRIANGLES, b.primo, b.quanti);
        }
        gl.bindVertexArray(null);
      },
    };
    S.imposta = (l) => { blocchi = l; nuovi = true; S.triangoli = l.reduce((t, b) => t + b.V.length / CAMPI / 3, 0); if (mappa) mappa.triggerRepaint(); };
    return S;
  }

  const F = { MODULO, SPESSORE, FILE_INCLINAZIONE, FILE_AZIMUT, CAMPI, posaDi, passoFile, fileModuli, areaModuli, stima, azimutLatoLungo, area, triangoli, taglia,
    tagli, sulleFalde, pendenza, piano, costruttore, pianoUnico, file, aderenti, colore, strato };
  radice.AURA_FV = F;
  if (typeof module !== "undefined" && module.exports) module.exports = F;
})(typeof window !== "undefined" ? window : globalThis);
