"use strict";
// Corpi degli edifici attorno a un punto, con i tetti: dagli archivi 3D di EuGEnio (celle «contesto»), dal LiDAR e dai tetti
// scelti in AURA. Era in aura_modello.js: sta qui dal 26/12/2026 perché lo usano la vista «Modello» della mappa e il
// «Contesto» del visualizzatore BIM (bim/src/web/adattatore/contesto3d.ts, che carica questo file da /mappa3d/): stessi dati,
// stesse regole per i tetti, stesso disegno. L'ordine dei tetti è spiegato in testa ad aura_modello.js.
//
//   AURA_CORPI.crea({ scelti, tetti, bozza, raggio }) → { attorno, tetto, tettoScelto, chiaveArchivio, lidar }
//     scelti()   tetti scelti dagli utenti (GET /patrimonio/mappa/tetti)      tetti()  "stimati" | "scelti" | "piani"
//     raggio     metri attorno al punto, 300 se non c'è: restano fuori le celle più lontane
//     bozza(k)   falde in modifica del corpo k, o null
//   attorno(base0, archivi, [lon, lat], valido) → { proj, corpi } oppure null se nel frattempo valido() è falso
//   AURA_CORPI.archivi(base0)  elenco degli archivi (solo percorsi /edifici3d/… senza «..»)
(function () {
  const E = window.EUGENIO_EDIFICI, TT = window.AURA_TETTI;
  if (!E || !TT) return;
  const RAGGIO = 300, CELLE_MAX = 40;
  const FONTE_IPOTESI = "tetto ipotizzato";
  const numero = (v) => (v === null || v === undefined || v === "" ? null : Number.isFinite(+v) ? +v : null);
  function distanza(a, b) {
    const k = Math.PI / 180, x = (b[0] - a[0]) * k * Math.cos(((a[1] + b[1]) / 2) * k), y = (b[1] - a[1]) * k;
    return Math.sqrt(x * x + y * y) * 6371000;
  }
  async function json(url) { const r = await fetch(url, { credentials: "omit" }); if (!r.ok) throw new Error(`${r.status}`); return r.json(); }
  // archivio di un corpo per la chiave, come chiaveArchivio() di EuGEnio: «cc-by/er/<comune>»
  function chiaveArchivio(a) { return String(a.base || "").replace(/^\/edifici3d\//, "").replace(/\/?prodotti\/?$/, "").replace(/\/$/, "") || "archivio"; }
  const percorso = (b) => typeof b === "string" && /^\/edifici3d\/[\w-]+(\/[\w-]+)*\/$/.test(b) && !b.includes("..");
  async function archivi(base0) {
    const d = await json(`${base0}/edifici3d/archivi.json`);
    return (Array.isArray(d.archivi) ? d.archivi : []).filter((a) => a && percorso(a.base) && Array.isArray(a.riquadro) && a.riquadro.length === 4).slice(0, 150);
  }

  function crea(o) {
  const S = { indici: new Map(), celle: new Map(), lidar: null, lidarBase: null, lidarIndice: null, celleLidar: new Map() };
  const scelti = o.scelti || (() => ({})), modo = o.tetti || (() => "stimati"), bozzaDi = o.bozza || (() => null), raggio = o.raggio || RAGGIO;
  function anelli(geom) {
    const g = geom && (geom.type === "MultiPolygon" ? geom.coordinates[0] : geom.coordinates);
    return Array.isArray(g) ? g.filter((r) => Array.isArray(r) && r.length >= 4) : [];
  }
  function nomiCelle(cella, lon, lat) {
    const c = cella || 0.01, dlon = raggio / (111320 * Math.cos(lat * Math.PI / 180)), dlat = raggio / 110574, nomi = [];
    for (let i = Math.floor((lon - dlon) / c); i <= Math.floor((lon + dlon) / c); i++)
      for (let j = Math.floor((lat - dlat) / c); j <= Math.floor((lat + dlat) / c); j++) nomi.push(`${i}_${j}`);
    return nomi;
  }
  async function indice(base) {
    if (!S.indici.has(base)) S.indici.set(base, json(`${base}indice.json`).catch(() => null));
    return S.indici.get(base);
  }
  function cella(base, nome) {
    const k = `${base}|${nome}`;
    if (!S.celle.has(k)) {
      if (S.celle.size > 400) S.celle.clear();
      S.celle.set(k, json(`${base}contesto/${nome}.json`).catch(() => ({ features: [] })));
    }
    return S.celle.get(k);
  }
  // (10/12/2026, EuGEnio) tetto dato dal server: oggetto o testo JSON; «piano» e simili restano null
  function tettoDato(p) {
    let t = p && p.tetto;
    if (typeof t === "string" && t.trim().startsWith("{")) { try { t = JSON.parse(t); } catch { t = null; } }
    return t && typeof t === "object" && !Array.isArray(t) ? t : null;
  }
  function aCorpo(f, pr, a) {
    const p = f.properties, [esterno, ...fori] = anelli(f.geometry);
    if (!esterno) return null;
    const td = tettoDato(p), q = numero(p.quota_terreno);
    const c = { id: String(p.id), edificio: String(p.edificio || p.id), ring: esterno.map(pr.avanti), buchi: fori.slice(0, 200).map((r) => r.map(pr.avanti)),
      lonlat: f.geometry, gronda: +p.gronda || +p.altezza || 0, colmo: numero(p.colmo), tetto: "piano", tettoDato: td,
      pianiDato: p.piani && typeof p.piani === "object" ? p.piani : null, piani: numero(p.piani),
      edifc_mon: p.edifc_mon ?? null, edi_uso: p.edi_uso || null, edi_ty: p.edi_ty || null, building: p.building || null,
      uso: p.uso || null, tipo_edificio: p.tipo_edificio || null, destinazione: p.destinazione || null, nome: p.nome || null,
      foglio: p.foglio || null, numero: p.numero || null, area: numero(p.area), quota: q === null ? 0 : q, quotaNota: q !== null,
      fonte_altezza: p.fonte_altezza || "", qualita: p.qualita || "", istat: a.istat || null, chiave: `${chiaveArchivio(a)}|${p.id}`,
      lidarRec: S.lidar ? S.lidar.get(String(p.id)) || null : null };
    c.archivio = { gronda: c.gronda, colmo: c.colmo, tetto: c.tetto, fonte_altezza: c.fonte_altezza, qualita: c.qualita };
    return c;
  }
  const FORME_RILIEVO = { piano: "piano", una_falda: "monofalda", una_falda_appoggiata: "monofalda", monofalda: "monofalda", capanna: "capanna",
    padiglione: "padiglione", piramide: "padiglione", padiglione_generale: "padiglione", rettangoli: "padiglione", composto: "padiglione",
    shed: "capanna", capanne_ripetute: "capanna", botte: "capanna", botti_ripetute: "capanna" };
  function faldeDaDsm(pr, t, dz = 0) {
    const falde = [], falde3d = [], fonte = `falde stimate dal DSM${[t.fonte, t.anno].filter((x) => x !== null && x !== undefined && x !== "").length ? ` ${[t.fonte, t.anno].filter(Boolean).join(", ")}` : ""}`;
    (Array.isArray(t.falde) ? t.falde : []).slice(0, 80).forEach((f, k) => {
      const an = Array.isArray(f) ? f : f && Array.isArray(f.anello) ? f.anello : null;
      if (!an) return;
      const pts = an.filter((q) => Array.isArray(q) && q.length >= 3 && [0, 1, 2].every((i) => Number.isFinite(+q[i])))
        .map((q) => { const [x, y] = pr.avanti([+q[0], +q[1]]); return [x, y, +q[2] + dz]; });
      while (pts.length > 1 && pts[0][0] === pts[pts.length - 1][0] && pts[0][1] === pts[pts.length - 1][1]) pts.pop();
      if (pts.length < 3) return;
      const n = pts.length, mx = pts.reduce((s, q) => s + q[0], 0) / n, my = pts.reduce((s, q) => s + q[1], 0) / n, mz = pts.reduce((s, q) => s + q[2], 0) / n;
      let xx = 0, xy = 0, yy = 0, xz = 0, yz = 0;
      pts.forEach((q) => { const x = q[0] - mx, y = q[1] - my, z = q[2] - mz; xx += x * x; xy += x * y; yy += y * y; xz += x * z; yz += y * z; });
      const det = xx * yy - xy * xy, a = Math.abs(det) < 1e-9 ? 0 : (xz * yy - yz * xy) / det, b = Math.abs(det) < 1e-9 ? 0 : (yz * xx - xz * xy) / det;
      const ring = E.chiudi(pts.map((q) => [q[0], q[1]])), ap = E.area(ring);
      if (ap < 0.2) return;
      const pend = Math.atan(Math.hypot(a, b)) * 180 / Math.PI, zs = pts.map((q) => q[2]);
      falde.push({ id: `D${k + 1}`, ring, pendenza: Math.round(pend * 10) / 10, orientamento: Math.round((Math.atan2(-a, -b) * 180 / Math.PI + 360) % 360),
        superficie: Math.round(ap / Math.cos(pend * Math.PI / 180) * 10) / 10, area_pianta: Math.round(ap * 10) / 10,
        alto: Math.round(Math.max(...zs) * 100) / 100, basso: Math.round(Math.min(...zs) * 100) / 100, fonte });
      falde3d.push(pts);
    });
    return falde.length ? { falde, falde3d } : null;
  }
  function anelloLocale(pr, an) {
    return (Array.isArray(an) ? an.filter((v) => Array.isArray(v) && Number.isFinite(+v[0]) && Number.isFinite(+v[1])) : []).map((v) => pr.avanti([+v[0], +v[1]]));
  }
  function volumiDa(pr, l, dz) {
    return (Array.isArray(l) ? l : []).slice(0, 60).map((v) => {
      const ring = anelloLocale(pr, v && v.anello);
      return ring.length >= 3 && Number.isFinite(+v.base) && Number.isFinite(+v.alto) && +v.alto > +v.base ? { ring, base: +v.base + dz, alto: +v.alto + dz } : null;
    }).filter(Boolean);
  }
  function pezziDa(pr, t, dz) {
    if (!t || !Array.isArray(t.pezzi) || t.pezzi.length < 2) return null;
    const out = t.pezzi.slice(0, 40).map((q) => {
      const ring = anelloLocale(pr, q && q.anello);
      if (ring.length < 3 || !(+q.gronda > 0)) return null;
      const piano = (FORME_RILIEVO[q.forma] || "piano") === "piano";
      const r = piano ? null : faldeDaDsm(pr, { falde: Array.isArray(q.falde) ? q.falde : [], fonte: t.fonte, anno: t.anno }, dz);
      return { ring, gronda: +q.gronda + dz, colmo: Number.isFinite(+q.colmo) && q.colmo !== null ? +q.colmo + dz : null,
        forma: FORME_RILIEVO[q.forma] || null, falde3d: r ? r.falde3d : null, volumi: volumiDa(pr, q.volumi, dz),
        piani: q.piani && typeof q.piani === "object" ? q.piani : null, appoggio: q.appoggio || null };
    }).filter(Boolean);
    return out.length >= 2 ? out : null;
  }
  // forma voluta con l'inclinazione: automatica = E.tettoScelto di EuGEnio (capanna sul lato lungo, padiglione se quasi
  // quadrato o se la pianta è complessa, anche con i cortili); capanna, padiglione o una falda sul rettangolo minimo
  // giro: quarti di giro di capanna e falda unica (aura_tetti.js); 0 = come EuGEnio
  function tettoScelto(c, forma, i, giro = 0) {
    if (giro) {
      const tipo = forma === "auto" ? E.tettoScelto(c, i).tipo : forma;
      const r = (tipo === "monofalda" || (tipo === "capanna" && giro % 2)) && !E.cortiliDi(c).length ? TT.calcoli.faldeForma(c, tipo, i, giro) : null;
      if (r) return r;
    }
    if (forma === "auto") return E.tettoScelto(c, i);
    const m = E.rettangoloTetto(c);
    if (!m || m.A < 1) return { piano: true, motivo: "forma non valida" };
    if (m.Lb < 2) return { piano: true, motivo: "corpo più stretto di 2 m" };
    const colmo = Math.round((+c.gronda + (forma === "monofalda" ? m.Lb : m.Lb / 2) * Math.tan(i * Math.PI / 180)) * 100) / 100;
    const r = E.faldeStimate({ ring: c.ring, buchi: c.buchi, gronda: +c.gronda, colmo }, forma, { forza: true });
    if (!r) return E.tettoScelto(c, i);           // cortile: falde a distanza dal bordo (padiglione)
    return { tipo: r.tipo, falde: r.falde, colmo, inclinazione: i };
  }
  function falderLidar(c, r, pr) {
    // record LiDAR di EuGEnio (conLidar di edificio3d.js): gronda, colmo, forma, falde con la geometria in lon/lat
    if (!r || r.stato !== "ok" || !Array.isArray(r.falde) || !["monofalda", "capanna", "padiglione"].includes(r.tetto)) return null;
    const ok = (v) => Number.isFinite(+v) && +v > 0 && +v < 400, out = [];
    for (const f of r.falde.slice(0, 60)) {
      const g = f && f.geometria, an = g && (g.type === "Polygon" ? g.coordinates[0] : g.type === "MultiPolygon" ? g.coordinates[0][0] : null);
      if (!Array.isArray(an) || an.length < 4 || !Number.isFinite(+f.pendenza)) continue;
      out.push({ id: String(f.id || `F${out.length + 1}`).slice(0, 12), ring: an.slice(0, 2000).map((q) => pr.avanti([+q[0], +q[1]])),
        pendenza: +f.pendenza, orientamento: ((+f.orientamento || 180) % 360 + 360) % 360, superficie: +f.superficie || null,
        area_pianta: +f.area_pianta || null, alto: +f.alto, basso: +f.basso, fonte: `LiDAR – ${r.descrizione_fonte || r.fonte || "rilievo"}` });
    }
    if (!out.length || !out.some((f) => f.pendenza >= 2)) return null;
    return { falde: out, gronda: ok(r.gronda) ? Math.round(+r.gronda * 10) / 10 : null, colmo: ok(r.colmo) ? Math.round(+r.colmo * 10) / 10 : null, forma: r.tetto };
  }
  function tetto(c, pr) {
    // c.archivio: dati dell'archivio; c.base: gli stessi con la gronda corretta dall'utente (la leggono gli impianti)
    const b = c.archivio, t = c.tettoDato;
    c.base = { ...b };
    Object.assign(c, { gronda: b.gronda, colmo: null, tetto: "piano", falde: null, falde3d: null, tettoStimato: false, fonteTetto: "piano",
      pezzi: null, volumi: null, appoggio: null, formaRilievo: null, inclinazione: null });
    // falde a mano: quelle in modifica (sempre in vista) o salvate. Sotto le falde vista3d.js mette un piano alla gronda del
    // corpo: qui la gronda è la quota più bassa delle falde, se è sotto quella dell'archivio
    const bozza = bozzaDi(c.chiave);
    if (modo() === "piani" && !(bozza && bozza.length)) return c;
    const mano = bozza || (scelti()[c.chiave] && scelti()[c.chiave].f === "falde" ? scelti()[c.chiave].a : null);
    const m = mano && mano.length ? TT.calcoli.daFalde(mano, pr, "falda disegnata in AURA") : null;
    if (m) {
      const gronda = Math.max(0.2, Math.min(+scelti()[c.chiave]?.q || b.gronda, m.basso));
      Object.assign(c, { gronda, colmo: m.colmo, tetto: "falde", falde: m.falde, falde3d: m.falde3d, tettoStimato: true, fonteTetto: "scelto" });
      c.base.gronda = gronda;
      return c;
    }
    // 0) scelto da un utente (salvato in AURA)
    const sc = bozza ? null : scelti()[c.chiave];
    if (sc) {
      if (+sc.q > 0) c.gronda = c.base.gronda = +sc.q;
      if (sc.f === "piano") { c.fonteTetto = "scelto"; return c; }
      const r = tettoScelto(c, sc.f === "falde" ? "auto" : sc.f || "auto", +sc.i || 22, sc.g || 0);
      if (!r.piano) {
        Object.assign(c, { colmo: r.colmo, tetto: r.tipo, falde: r.falde.map((f) => ({ ...f, fonte: `tetto scelto in AURA (${sc.i}°)` })), falde3d: r.falde3d || null,
          tettoStimato: true, fonteTetto: "scelto", inclinazione: +sc.i });
        return c;
      }
    }
    if (modo() === "scelti") return c;
    // 1) rilievo (DSM) dato dall'archivio
    if (t) {
      const tg = Number.isFinite(+t.gronda) && +t.gronda > 0 ? +t.gronda : null, gr = b.gronda > 0 ? b.gronda : tg;
      const dz = tg !== null && gr !== null ? gr - tg : 0;
      Object.assign(c, { gronda: gr, pezzi: pezziDa(pr, t, dz), volumi: volumiDa(pr, t.volumi, dz), appoggio: t.appoggio || null, formaRilievo: t.forma || null });
      const forma = FORME_RILIEVO[t.forma] || (c.pezzi ? "padiglione" : "piano");
      const r = forma !== "piano" && Array.isArray(t.falde) && t.falde.length ? faldeDaDsm(pr, t, dz) : null;
      if (r && r.falde.some((f) => f.pendenza >= 2)) {
        const colmo = Math.max(...r.falde.map((f) => f.alto));
        Object.assign(c, { colmo: colmo > gr + 0.2 ? colmo : null, tetto: forma, falde: r.falde, falde3d: r.falde3d, tettoStimato: true, fonteTetto: "dsm" });
      } else c.fonteTetto = "dsm-piano";
      return c;
    }
    // 2) falde dal LiDAR pubblicate da EuGEnio; un tetto misurato piano resta piano (niente ipotesi)
    const l = falderLidar(c, c.lidarRec, pr);
    if (l) {
      Object.assign(c, { gronda: l.gronda || b.gronda, colmo: l.colmo, tetto: l.forma, falde: l.falde, tettoStimato: true, fonteTetto: "lidar" });
      return c;
    }
    if (c.lidarRec && c.lidarRec.stato === "ok" && c.lidarRec.tetto === "piano") {
      const g = +c.lidarRec.gronda;
      if (Number.isFinite(g) && g > 0 && g < 400) c.gronda = Math.round(g * 10) / 10;
      c.fonteTetto = "lidar-piano";
      return c;
    }
    // 3) colmo del DB topografico
    if (Number.isFinite(+b.colmo) && +b.colmo > b.gronda + 0.3) {
      const r = E.faldeStimate({ ring: c.ring, buchi: c.buchi, gronda: +b.gronda, colmo: +b.colmo });
      if (r) {
        Object.assign(c, { colmo: +b.colmo, tetto: r.tipo, falde: r.falde.map((f) => ({ ...f, fonte: "stimato dal colmo DBTR" })), tettoStimato: true, fonteTetto: "colmo" });
        return c;
      }
    }
    // 4) tetto ipotizzato di EuGEnio (22° in pianura, 32° in montagna; piano dove è plausibile)
    const r = E.tettoIpotizzato(c, { quota: c.quotaNota ? c.quota : null, istat: c.istat });
    if (r && !r.piano) {
      Object.assign(c, { colmo: r.colmo, tetto: r.tipo, falde: r.falde.map((f) => ({ ...f, fonte: `${FONTE_IPOTESI} (${r.inclinazione}°)` })),
        tettoStimato: true, fonteTetto: "ipotesi" });
    }
    return c;
  }
  // falde dal LiDAR di EuGEnio: indice (celle con le falde) e celle attorno al centro; record per id del corpo in S.lidar
  async function lidarAttorno(base0, centro) {
    try {
      if (S.lidarBase === null) {
        const d = await json(`${base0}/edifici3d/archivi.json`);
        S.lidarBase = typeof d.lidar === "string" && /^\/edifici3d\/[\w-]+(\/[\w-]+)*\/$/.test(d.lidar) ? `${base0}${d.lidar}` : "";
      }
      if (!S.lidarBase) return;
      if (S.lidarIndice === null) S.lidarIndice = await json(`${S.lidarBase}lidar/indice.json`).catch(() => ({}));
      const el = S.lidarIndice && S.lidarIndice.celle && Array.isArray(S.lidarIndice.celle.falde) ? new Set(S.lidarIndice.celle.falde) : new Set();
      const nomi = nomiCelle(S.lidarIndice && S.lidarIndice.cella, centro[0], centro[1]).filter((n) => el.has(n));
      S.lidar = S.lidar || new Map();
      await Promise.all(nomi.map((n) => {
        if (!S.celleLidar.has(n)) S.celleLidar.set(n, json(`${S.lidarBase}lidar/falde/${n}.json`)
          .then((x) => Object.entries((x && x.corpi) || {}).forEach(([id, r]) => S.lidar.set(String(id), r))).catch(() => null));
        return S.celleLidar.get(n);
      }));
    } catch { S.lidarBase = S.lidarBase || ""; }
  }
  async function attorno(base0, archivi, centro, valido = () => true) {
    const vicini = archivi.filter((a) => centro[0] >= a.riquadro[0] - 0.005 && centro[0] <= a.riquadro[2] + 0.005
      && centro[1] >= a.riquadro[1] - 0.005 && centro[1] <= a.riquadro[3] + 0.005);
    await lidarAttorno(base0, centro);
    if (!valido()) return null;
    const pr = E.proiezione(centro[0], centro[1]), visti = new Map();
    for (const a of vicini) {
      const base = `${base0}${a.base}`, ind = await indice(base);
      if (!valido()) return null;
      const elenco = ind && Array.isArray(ind.nomi_celle) ? new Set(ind.nomi_celle) : null;
      const nomi = nomiCelle(ind && ind.cella, centro[0], centro[1]).filter((n) => !elenco || elenco.has(n)).slice(0, CELLE_MAX);
      const celle = await Promise.all(nomi.map((n) => cella(base, n)));
      if (!valido()) return null;
      for (const x of celle) for (const f of x.features || []) {
        const id = String(f.properties && f.properties.id);
        if (!visti.has(id) && f.geometry) visti.set(id, [f, a]);
      }
    }
    const corpi = [];
    for (const [f, a] of visti.values()) {
      const k = aCorpo(f, pr, a);
      if (k && k.gronda > 0) corpi.push(tetto(k, pr));
    }
    return { proj: pr, corpi, archivi: [...new Set([...visti.values()].map((x) => x[1]))] };
  }
  return { attorno, tetto, tettoScelto, chiaveArchivio, lidar: () => S.lidar };
  }
  window.AURA_CORPI = { crea, archivi, RAGGIO };
})();
