"use strict";
// Energia → Autoproduzione → Mappa (23/12/2026): impianti di produzione localizzati e disegnati sull'edificio 3D
// (pagina dell'app: lib/ui/energia/mappa_impianti.dart; server: /energia/impianti/..., controlli e area in
// common/energia/geometria.py). Si appoggia a aura_mappa.js (window.AURA_MAPPA) e, nella vista «Modello», a
// aura_modello.js.
//
// Cosa disegna:
//  - fotovoltaico (e solare termico) = superfici: in 2D il poligono sulla foto; in 3D e nel «Modello» i moduli veri
//    (aura_fv.js, livello WebGL «imp-fv»), secondo la posa di ogni superficie: «piano» sul tetto piano, «aderente» alla
//    falda (nel «Modello» ritagliata sulle singole falde), «file» inclinate a terra o sul tetto piano, pensilina = piano
//    unico inclinato con i pilastri. Se il livello WebGL non parte: lastre orizzontali estruse e, sulle falde del
//    «Modello», quadretti di 1 m;
//  - cogenerazione e simili = punto: un cilindro di 3 m (a terra o in copertura; interrato: un disco al suolo) e un
//    segnaposto con la sigla, sempre visibile;
//  - lo stato: studio e progetto chiari e tratteggiati, lavori e allacciamento con il bordo arancione, esercizio pieno,
//    dismesso grigio.
//
// Disegno: clic = vertice, doppio clic, Invio o clic sul primo vertice = chiude, Backspace o Canc = toglie l'ultimo, Esc =
// annulla; dopo, i vertici si trascinano (i pallini a metà lato ne aggiungono uno) e Canc toglie il vertice scelto o, se
// non ce n'è uno, la superficie scelta. Con la mappa inclinata il clic si legge sul piano del tetto (non a terra): il piano
// è quello dell'edificio cliccato (altezza del corpo negli archivi 3D; nel «Modello» la falda).
// Vertici, lati e segnaposto stanno in un SVG sopra la mappa, proiettato alla quota giusta: si vedono anche attraverso
// gli edifici.
//
// Protocollo (oltre a quello di aura_mappa.js):
//  app → pagina  { tipo: "impianti", impianti: [{ id, nome, tipo, stato, fv_tipologia, geometria }], scelto }
//                { tipo: "imp_vai", id | lat, lon, zoom }       inquadra l'impianto o un punto
//                { tipo: "imp_bozza", bozza | null, indice }     impianto in modifica: { id, forma, tipologia, stato,
//                                                                 superfici: [...], punto: {...} | null }
//                { tipo: "imp_disegna", posa, altezza_m, livello }  comincia una superficie (o il punto) della bozza; posa
//                                                                 null su un tetto = aderente se ha le falde, altrimenti piano
//                { tipo: "imp_comando", comando }                chiudi | indietro | annulla | cancella | falda (rilegge
//                                                                 inclinazione e azimut dalla falda sotto la superficie)
//  pagina → app  { tipo: "imp_scelto", id }                     clic su un impianto
//                { tipo: "imp_bozza", superfici, punto, indice, area_m2, motivo, quota_trovata }
//                                                                 motivo: chiusa | vertice | tolta | punto | falda; quota_trovata =
//                                                                 altezza del corpo sotto il disegno (null: non c'è)
//                { tipo: "imp_indice", indice }                 superficie scelta con un clic
//                { tipo: "imp_misura", area_m2, vertici, disegno }   mentre si disegna o si trascina
//                { tipo: "imp_fine", motivo }                   disegno finito (chiusa) o annullato
//                { tipo: "imp_avviso", testo }
(function () {
  const A = window.AURA_MAPPA, ml = window.maplibregl, F = window.AURA_FV;
  if (!A || !ml) return;
  const ZOOM_CORPI = 15, ZOOM_FORME = 14, ZOOM_VICINO = 16;
  const MAX_VERTICI = 200, MAX_QUADRETTI = 6000, LATO = 1;
  const PRESA = 6;                           // px: oltre, il clic è un trascinamento della mappa
  const SPESSORE = 0.15;                     // m, lastra dei moduli estrusa (ripiego)
  // gruppi di stato: colore delle superfici, dei punti, opacità, bordo
  const GRUPPI = {
    chiaro: { fv: "#90caf9", punto: "#ffab91", bordo: "#0d47a1", opaco2d: 0.4 },
    lavori: { fv: "#1e88e5", punto: "#e64a19", bordo: "#f57c00", opaco2d: 0.65 },
    pieno: { fv: "#0d3c8c", punto: "#b71c1c", bordo: "#ffffff", opaco2d: 0.85 },
    dismesso: { fv: "#8d8d8d", punto: "#8d8d8d", bordo: "#424242", opaco2d: 0.45 },
  };
  const GRUPPO = { studio: "chiaro", progetto: "chiaro", lavori: "lavori", allacciamento: "lavori", esercizio: "pieno", dismesso: "dismesso" };
  const SIGLE = { Fotovoltaico: "FV", Cogenerazione: "CG", Trigenerazione: "TG", "Fuel cell": "FC", "Solare termico": "ST" };
  const FV = F ? F.strato("imp-fv", () => !piatta() && m().getZoom() >= ZOOM_FORME) : { attivo: false };
  const I = { impianti: [], scelto: null, bozza: null, indice: null, vertice: null, disegno: null, presa: null, giu: null,
    livelli: false, corpi: new Set(), svg: null, firma: "", pop: null, quadretti: 0,
    forme: new WeakMap() };                  // superficie → { base, parti, bordi } dell'ultimo disegno
  const m = () => A.stato.mappa;
  const piatta = () => A.stato.modo === "2d";
  const gruppo = (stato) => GRUPPO[stato] || "chiaro";
  const copia = (x) => (x === null || x === undefined ? null : JSON.parse(JSON.stringify(x)));
  const num = (v) => (v === null || v === undefined || v === "" || !Number.isFinite(+v) ? null : +v);

  // ------------------------------------------------------------------ misure (stesse formule di common/energia/geometria.py)
  function metriPerGrado(lat) {
    const f = lat * Math.PI / 180;
    return [111412.84 * Math.cos(f) - 93.5 * Math.cos(3 * f) + 0.118 * Math.cos(5 * f),
      111132.92 - 559.82 * Math.cos(2 * f) + 1.175 * Math.cos(4 * f) - 0.0023 * Math.cos(6 * f)];
  }
  function inMetri(an, o = an[0]) { const [kx, ky] = metriPerGrado(o[1]); return an.map((p) => [(p[0] - o[0]) * kx, (p[1] - o[1]) * ky]); }
  function inGradi(pts, o) { const [kx, ky] = metriPerGrado(o[1]); return pts.map((p) => [o[0] + p[0] / kx, o[1] + p[1] / ky]); }
  function areaMetri(p) { let s = 0; for (let i = 0; i < p.length; i++) { const a = p[i], b = p[(i + 1) % p.length]; s += a[0] * b[1] - b[0] * a[1]; } return Math.abs(s) / 2; }
  const area = (an) => (an.length < 3 ? 0 : areaMetri(inMetri(an)));
  function distanza(a, b) { const [kx, ky] = metriPerGrado((a[1] + b[1]) / 2); return Math.hypot((b[0] - a[0]) * kx, (b[1] - a[1]) * ky); }
  function dentro(p, an) {
    let d = false;
    for (let i = 0, j = an.length - 1; i < an.length; j = i++) {
      const a = an[i], b = an[j];
      if ((a[1] > p[1]) !== (b[1] > p[1]) && p[0] < (b[0] - a[0]) * (p[1] - a[1]) / (b[1] - a[1]) + a[0]) d = !d;
    }
    return d;
  }
  function incrocia(a, b, c, d) {
    const v = (p, q, r) => Math.sign((q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]));
    return v(a, b, c) * v(a, b, d) < 0 && v(c, d, a) * v(c, d, b) < 0;
  }
  function semplice(an) {
    const n = an.length;
    for (let i = 0; i < n; i++) for (let j = i + 2; j < n; j++) if ((j + 1) % n !== i && incrocia(an[i], an[(i + 1) % n], an[j], an[(j + 1) % n])) return false;
    return true;
  }
  // un punto dentro il poligono, anche concavo (a metà dei primi due lati tagliati da una retta orizzontale)
  function interno(an) {
    const q = [...new Set(an.map((p) => p[1]))].sort((a, b) => a - b);
    let y = an[0][1], d = 0;
    for (let i = 0; i + 1 < q.length; i++) if (q[i + 1] - q[i] > d) { d = q[i + 1] - q[i]; y = (q[i] + q[i + 1]) / 2; }
    const x = [];
    for (let i = 0; i < an.length; i++) { const a = an[i], b = an[(i + 1) % an.length]; if ((a[1] > y) !== (b[1] > y)) x.push(a[0] + (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1])); }
    x.sort((a, b) => a - b);
    return x.length > 1 ? [(x[0] + x[1]) / 2, y] : an[0];
  }

  // ------------------------------------------------------------------ proiezione a una quota (MapLibre dà solo il suolo)
  // matrice delle coordinate di Mercatore (0–1, quota in unità di Mercatore) sullo schermo: la stessa che MapLibre passa ai
  // livelli «custom»
  function matrice() {
    try { return m().transform.getProjectionDataForCustomLayer(false).mainMatrix; } catch { return null; }
  }
  function lati() { const c = m().getCanvas(); return [c.clientWidth, c.clientHeight]; }
  function schermo(lonlat, h, M = matrice()) {
    if (!h || !M) { const p = m().project(lonlat); return [p.x, p.y]; }
    const c = ml.MercatorCoordinate.fromLngLat(lonlat, 0), z = h * c.meterInMercatorCoordinateUnits(), [W, H] = lati();
    const t = (k) => M[k] * c.x + M[4 + k] * c.y + M[8 + k] * z + M[12 + k];
    const w = t(3);
    return w > 0 ? [(t(0) / w + 1) / 2 * W, (1 - t(1) / w) / 2 * H] : null;
  }
  function suolo(px, h, M = matrice()) {
    if (!h || !M) { const l = m().unproject(px); return [l.lng, l.lat]; }
    const [W, H] = lati(), X = px[0] / W * 2 - 1, Y = 1 - px[1] / H * 2;
    const z = h * ml.MercatorCoordinate.fromLngLat(m().getCenter(), 0).meterInMercatorCoordinateUnits();
    const a = M[0] - X * M[3], b = M[4] - X * M[7], e = -(M[8] * z + M[12] - X * (M[11] * z + M[15]));
    const c = M[1] - Y * M[3], d = M[5] - Y * M[7], f = -(M[9] * z + M[13] - Y * (M[11] * z + M[15]));
    const det = a * d - b * c;
    if (!det) return null;
    const l = new ml.MercatorCoordinate((e * d - b * f) / det, (a * f - e * c) / det, 0).toLngLat();
    return [l.lng, l.lat];
  }

  // ------------------------------------------------------------------ corpi degli edifici sotto un punto
  function anelliDi(g) { return !g ? [] : g.type === "Polygon" ? [g.coordinates] : g.type === "MultiPolygon" ? g.coordinates : []; }
  const nellaGeometria = (p, g) => anelliDi(g).some((r) => dentro(p, r[0]) && !r.slice(1).some((b) => dentro(p, b)));
  // corpi del «Modello» (falde comprese), se la vista è quella
  function corpiModello() {
    const M = A.stato.modo === "modello" && window.AURA_MODELLO, s = M && M._S && M._S.stato;
    return s && s.proj && s.vicini && s.vicini.length ? s : null;
  }
  function falde(c) {
    try { return window.EUGENIO_VISTA3D._calcoli.faldeDi(c); } catch { return []; }
  }
  // quota del tetto (gronda o falda) del corpo del «Modello» nel punto locale q
  function quotaCorpo(c, fs, q) {
    let z = -Infinity;
    for (const f of fs) if (dentro(q, f.pts)) z = Math.max(z, f.z(q));
    return Number.isFinite(z) ? z : +c.gronda;
  }
  function tettoDi(s, c) { const fs = falde(c); return { altezza: +c.base.gronda || +c.gronda, z: (p) => quotaCorpo(c, fs, s.proj.avanti(p)) }; }
  // edificio sotto un punto: altezza (gronda) e quota del tetto in un punto; null se gli archivi lì non hanno niente
  function corpoIn(lonlat) {
    const s = corpiModello();
    if (s) {
      const q = s.proj.avanti(lonlat);
      let c = null;
      for (const x of s.vicini) if ((!c || x.gronda > c.gronda) && dentro(q, x.ring) && !(x.buchi || []).some((b) => dentro(q, b))) c = x;
      if (c) return tettoDi(s, c);
    }
    let h = null;
    for (const k of new Set([...I.corpi, ...A.stato.aggiunti])) {
      if (!m().getSource(`edifici3d-${k}`)) continue;
      for (const f of m().querySourceFeatures(`edifici3d-${k}`, { sourceLayer: "corpi" })) {
        const a = num(f.properties.altezza);
        if (a !== null && (h === null || a > h) && nellaGeometria(lonlat, f.geometry)) h = a;
      }
    }
    return h === null ? null : { altezza: h, z: () => h };
  }
  // edificio visto sotto il puntatore con la mappa inclinata (le estrusioni si toccano dove si vedono)
  function corpoVisto(px) {
    const strati = ["pick3d", ...[...A.stato.aggiunti].map((k) => `edifici3d-${k}`)].filter((id) => m().getLayer(id));
    const f = strati.length ? m().queryRenderedFeatures(px, { layers: strati })[0] : null;
    if (!f) return null;
    const s = corpiModello(), c = s && s.vicini.find((x) => String(x.id) === String(f.properties.id)), h = num(f.properties.altezza);
    return c ? tettoDi(s, c) : h === null ? null : { altezza: h, z: () => h };
  }
  // tetti del «Modello» sotto una superficie, dei soli corpi alla sua quota (entro 1 m): { falde, parti, base }; `falde` =
  // c'è almeno una falda inclinata; `base` = quota su cui appoggia un piano orizzontale senza entrare nel tetto
  function tettiSotto(s) {
    const st = F && corpiModello(), q = num(s.quota_m);
    if (!st || !s.anello || s.anello.length < 3) return null;
    const p = s.anello.map(st.proj.avanti), tutte = [];
    let inclinate = false;
    for (const c of st.vicini) {
      if (q !== null && Math.abs((+c.base.gronda || +c.gronda) - q) > 1) continue;
      const lo = (r, k) => Math.min(...r.map((v) => v[k])), hi = (r, k) => Math.max(...r.map((v) => v[k]));
      if ([0, 1].some((k) => hi(c.ring, k) <= lo(p, k) || lo(c.ring, k) >= hi(p, k))) continue;
      const fs = falde(c);
      if (fs.length) tutte.push(...fs); else tutte.push({ pts: c.ring, z: () => +c.gronda, piana: true });
    }
    const parti = F.sulleFalde(p, tutte);
    if (!parti.length) return null;
    let base = -Infinity;
    for (const x of parti) { if (!x.falda.piana) inclinate = true; for (const t of x.pezzi) for (const v of t) base = Math.max(base, x.falda.z(v)); }
    return { p, parti, base, falde: inclinate, proj: st.proj };
  }
  // falda con la parte più grande della superficie: { inclinazione, azimut } o null
  function leggiFalda(s) {
    const t = tettiSotto(s);
    if (!t || !t.falde) return null;
    return F.pendenza(t.parti.filter((x) => !x.falda.piana).reduce((a, b) => (b.area > a.area ? b : a)).falda);
  }
  // posa mostrata: nei disegni senza posa, su un tetto a falde del «Modello», aderente
  function posaDi(s, tipologia, t) {
    if (!F) return "piano";
    return !s.posa && tipologia === "tetto" && t && t.falde ? "aderente" : F.posaDi(s, tipologia);
  }
  // quota (m dal suolo) dei vertici in un punto: sul filo dei moduli, o sul piano d'appoggio per le file. `an` = anello che
  // fissa il piano inclinato (quello di partenza mentre si trascina un vertice)
  function quotaVertici(s, tipologia, an = s.anello) {
    const f = I.forme.get(s) || {}, posa = f.posa || posaDi(s, tipologia), alto = altezzaDi(s, tipologia);
    const base = tipologia !== "tetto" ? 0 : f.base !== undefined ? f.base : num(s.quota_m) || 0;
    if (posa === "file") return { base, z: () => base };
    if (posa === "aderente" && f.parti) return { base, z: (l) => { const c = corpoIn(l); return (c && Math.abs(c.altezza - (num(s.quota_m) ?? c.altezza)) <= 1 ? c.z(l) : base) + alto; } };
    if (F && num(s.inclinazione) && an && an.length > 2) { const o = an[0], z = F.piano(inMetri(an), +s.inclinazione, num(s.azimut) ?? 180, base + alto); return { base, piano: true, z: (l) => z(inMetri([l], o)[0]) }; }
    return { base, z: () => base + alto };
  }
  // dove la visuale incontra la quota z(lonlat)
  function suSuperficie(px, q) {
    if (q.piano) {                                   // piano inclinato: la quota lungo la visuale è lineare
      const h0 = q.base, l0 = suolo(px, h0), l1 = suolo(px, h0 + 1);
      if (!l0 || !l1) return null;
      const f0 = q.z(l0) - h0, f1 = q.z(l1) - h0 - 1, h = Math.abs(f1 - f0) < 1e-6 ? h0 : h0 - f0 / (f1 - f0);
      return Math.abs(h - h0) < 60 ? suolo(px, h) : l0;
    }
    let l = suolo(px, q.base);
    for (let i = 0; i < 15 && l; i++) { const n = suolo(px, q.z(l)); if (!n || distanza(n, l) < 0.02) return n || l; l = n; }
    return l;
  }

  // punto della mappa sotto il puntatore, sul piano di lavoro: { lonlat, quota, corpo }
  function punto(px) {
    const b = I.bozza, d = I.disegno;
    if (piatta() || !b) return { lonlat: suolo(px, 0), quota: null };
    const s = d ? null : superficieAttiva();
    if (s) return { lonlat: suSuperficie(px, quotaVertici(s, b.tipologia || "tetto", (I.presa && I.presa.prima) || s.anello)), quota: num(s.quota_m) };
    if (!suTetto()) return { lonlat: suolo(px, b.forma === "superfici" && b.tipologia === "pensilina" ? altezzaDi(d || {}, "pensilina") : 0), quota: null };
    let h = d && d.quota !== null && d.quota !== undefined ? d.quota : null;
    // piano di lavoro già fissato dal primo vertice; altrimenti l'edificio visto
    const fisso = h !== null && b.forma !== "punto", c = fisso ? null : corpoVisto(px);
    if (c) h = c.altezza;
    // falde del «Modello»: si cerca il punto dove la visuale incontra il tetto
    let l = suolo(px, h || 0);
    for (let i = 0; i < 15 && l; i++) {
      const k = c || corpoIn(l);
      if (!k || (fisso && Math.abs(k.altezza - h) > 0.5)) break;      // fuori dall'edificio o su un altro: resta il piano di partenza
      const n = suolo(px, k.z(l));
      if (!n || distanza(n, l) < 0.02) { l = n || l; break; }
      l = n;
    }
    return { lonlat: l, quota: h };
  }
  const suTetto = () => !!I.bozza && (I.bozza.forma === "superfici" ? (I.bozza.tipologia || "tetto") === "tetto"
    : ((I.bozza.punto || I.disegno || {}).livello || "terra") === "copertura");
  const superficieAttiva = () => (I.bozza && I.indice !== null && I.bozza.superfici ? I.bozza.superfici[I.indice] || null : null);
  function altezzaDi(s, tipologia) {
    const a = num(s.altezza_m);
    return a !== null ? a : tipologia === "pensilina" ? 3 : tipologia === "terra" ? 0.8 : s.posa === "aderente" ? 0.15 : 0.3;
  }
  // quota (m dal suolo) del disegno in corso in un punto
  function quotaSopra(s, tipologia, lonlat) {
    if (tipologia !== "tetto") return tipologia === "terra" ? 0 : altezzaDi(s, tipologia);
    const q = num(s.quota_m), a = 0.1, base = q === null ? (corpoIn(lonlat) || { altezza: 0 }).altezza : q;
    if (corpiModello()) { const c = corpoIn(lonlat); if (c && Math.abs(c.altezza - base) <= 1) return c.z(lonlat) + a; }
    return base + a;
  }
  function quotaPunto(p) {
    if (p.livello !== "copertura") return 0;
    const q = num(p.quota_m) || 0, l = [p.lon, p.lat], c = corpiModello() ? corpoIn(l) : null;
    return c && Math.abs(c.altezza - q) <= 1 ? c.z(l) : q;
  }

  // ------------------------------------------------------------------ livelli della mappa
  function creaLivelli() {
    const x = m();
    if (!x || I.livelli) return;
    I.livelli = true;
    x.addSource("impianti", { type: "geojson", data: { type: "FeatureCollection", features: [] }, tolerance: 0.05, maxzoom: 20 });
    const prima = x.getLayer("comuni-nomi-grandi") ? "comuni-nomi-grandi" : undefined;
    const pianta = ["==", ["get", "parte"], "pianta"], col = ["get", "colore"];
    x.addLayer({ id: "imp-fill", type: "fill", source: "impianti", minzoom: ZOOM_FORME, filter: pianta,
      paint: { "fill-color": col, "fill-opacity": ["get", "opaco"] } }, prima);
    const bordo = (id, tratto) => x.addLayer({ id, type: "line", source: "impianti", minzoom: ZOOM_FORME,
      filter: ["all", pianta, ["==", ["get", "gruppo"], "chiaro"]].map((f, i) => (i === 2 && !tratto ? ["!", f] : f)),
      paint: { "line-color": ["get", "bordo"], "line-width": ["case", ["get", "scelto"], 3.5, 2], ...(tratto ? { "line-dasharray": [3, 2] } : {}) } }, prima);
    bordo("imp-linea", false);
    bordo("imp-tratto", true);
    // l'opacità delle estrusioni vale per tutto il livello: due livelli
    for (const [id, chiaro, opaco] of [["imp-3d-chiaro", true, 0.6], ["imp-3d", false, 1]]) {
      const f = ["==", ["get", "gruppo"], "chiaro"];
      x.addLayer({ id, type: "fill-extrusion", source: "impianti", minzoom: ZOOM_FORME, filter: ["all", ["==", ["get", "parte"], "volume"], chiaro ? f : ["!", f]],
        paint: { "fill-extrusion-color": col, "fill-extrusion-base": ["get", "base"], "fill-extrusion-height": ["get", "alto"], "fill-extrusion-opacity": opaco,
          "fill-extrusion-vertical-gradient": false } }, prima);
    }
    if (F) {
      try { x.addLayer(FV.livello, prima); } catch (e) { FV.errore = String((e && e.message) || e); }
      if (!FV.attivo) console.warn(`Pannelli 3D non disponibili, lastre estruse: ${FV.errore}`);
    }
    I.svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    I.svg.setAttribute("class", "imp-disegno");
    I.svg.setAttribute("aria-hidden", "true");
    x.getCanvasContainer().appendChild(I.svg);
    I.pop = new ml.Popup({ closeButton: false, closeOnClick: false, offset: 14, className: "popup-sede" });
    ascolta();
  }
  const STRATI_PIANI = ["imp-fill", "imp-linea", "imp-tratto"], STRATI_VOLUMI = ["imp-3d-chiaro", "imp-3d"];
  // visibilità secondo la vista, e i pannelli sopra gli edifici e la vista three.js
  function sistema() {
    const x = m();
    for (const id of [...STRATI_PIANI, ...STRATI_VOLUMI]) {
      const v = STRATI_PIANI.includes(id) === piatta() ? "visible" : "none";
      if ((x.getLayoutProperty(id, "visibility") || "visible") !== v) x.setLayoutProperty(id, "visibility", v);
    }
    for (const k of I.corpi) if (x.getLayer(`imp-corpi-${k}`)) {
      const v = piatta() && I.bozza ? "visible" : "none";
      if ((x.getLayoutProperty(`imp-corpi-${k}`, "visibility") || "visible") !== v) x.setLayoutProperty(`imp-corpi-${k}`, "visibility", v);
    }
    const ordine = x.getLayersOrder(), i = ordine.indexOf("comuni-nomi-grandi");
    const strati = [...STRATI_PIANI, ...STRATI_VOLUMI, "imp-fv"].filter((id) => x.getLayer(id));
    if (i > 0 && ordine[i - 1] !== strati[strati.length - 1]) for (const id of strati) x.moveLayer(id, "comuni-nomi-grandi");
  }
  // contorni dei corpi (archivi di EuGEnio) in 2D mentre si disegna: guida per l'occhio e altezze dei tetti
  async function corpiNellaVista() {
    const x = m();
    if (!I.bozza || !x || x.getZoom() < ZOOM_CORPI) return;
    await A.caricaArchivi();
    for (const [, k] of A.archiviNellaVista()) {
      if (I.corpi.has(k)) continue;
      I.corpi.add(k);
      x.addLayer({ id: `imp-corpi-${k}`, type: "line", source: A.sorgenteCorpi(k), "source-layer": "corpi", minzoom: ZOOM_CORPI,
        layout: { visibility: piatta() ? "visible" : "none" },
        paint: { "line-color": "#fff59d", "line-width": ["interpolate", ["linear"], ["zoom"], 15, 0.6, 19, 1.8], "line-opacity": 0.9 } }, "imp-fill");
    }
  }

  // ------------------------------------------------------------------ volumi
  function quadrato(c, r, lati_ = 4, giro = Math.PI / 4) {
    const p = []; for (let i = 0; i < lati_; i++) p.push([c[0] + r * Math.cos(giro + 2 * Math.PI * i / lati_), c[1] + r * Math.sin(giro + 2 * Math.PI * i / lati_)]);
    return p;
  }
  // parte del poligono `an` (metri) dentro il rettangolo [x0, x1] × [y0, y1] (Sutherland-Hodgman)
  function ritaglia(an, x0, y0, x1, y1) {
    let p = an;
    for (const [k, v, segno] of [[0, x0, 1], [0, x1, -1], [1, y0, 1], [1, y1, -1]]) {
      const out = [];
      for (let i = 0; i < p.length; i++) {
        const a = p[i], b = p[(i + 1) % p.length], da = (a[k] - v) * segno, db = (b[k] - v) * segno;
        if (da >= 0) out.push(a);
        if ((da > 0 && db < 0) || (da < 0 && db > 0)) { const t = da / (da - db); out.push([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]); }
      }
      p = out;
      if (p.length < 3) return [];
    }
    return p;
  }
  // superficie su un tetto a falde del «Modello»: quadretti di 1 m alla quota della falda; null = tetto piano
  function quadrettiSuFalde(s) {
    const st = corpiModello();
    if (!st) return null;
    const loc = s.anello.map(st.proj.avanti), q = num(s.quota_m), a = altezzaDi(s, "tetto");
    const riq = (r) => r.reduce((b, p) => [Math.min(b[0], p[0]), Math.min(b[1], p[1]), Math.max(b[2], p[0]), Math.max(b[3], p[1])], [Infinity, Infinity, -Infinity, -Infinity]);
    const rs = riq(loc);
    const sotto = st.vicini.filter((c) => { const r = riq(c.ring); return r[0] < rs[2] && r[2] > rs[0] && r[1] < rs[3] && r[3] > rs[1]; })
      .map((c) => ({ c, fs: falde(c) }));
    if (!sotto.some((x) => x.fs.length && (q === null || Math.abs((+x.c.base.gronda || +x.c.gronda) - q) <= 1))) return null;
    // assi: lungo la pendenza della falda sotto il centro, altrimenti il lato più lungo
    const ci = st.proj.avanti(interno(s.anello));
    let ang = 0, L = 0;
    loc.forEach((p, i) => { const b = loc[(i + 1) % loc.length], l = Math.hypot(b[0] - p[0], b[1] - p[1]); if (l > L) { L = l; ang = Math.atan2(b[1] - p[1], b[0] - p[0]); } });
    for (const x of sotto) for (const f of x.fs) if (dentro(ci, f.pts)) {
      const gx = f.z([ci[0] + 1, ci[1]]) - f.z(ci), gy = f.z([ci[0], ci[1] + 1]) - f.z(ci);
      if (Math.hypot(gx, gy) > 0.02) ang = Math.atan2(gy, gx);
    }
    const cs = Math.cos(ang), sn = Math.sin(ang), giro = ([x, y]) => [x * cs + y * sn, -x * sn + y * cs], indietro = ([x, y]) => [x * cs - y * sn, x * sn + y * cs];
    const p = loc.map(giro), r = riq(p), lato = Math.max(LATO, Math.sqrt(areaMetri(p) / 2500)), out = [];
    for (let x = r[0]; x < r[2]; x += lato) for (let y = r[1]; y < r[3]; y += lato) {
      if (I.quadretti >= MAX_QUADRETTI) return null;
      const t = ritaglia(p, x + 0.03, y + 0.03, x + lato - 0.03, y + lato - 0.03);
      if (t.length < 3 || areaMetri(t) < 0.02) continue;
      const c = indietro([t.reduce((k, v) => k + v[0], 0) / t.length, t.reduce((k, v) => k + v[1], 0) / t.length]);
      const corpo = sotto.filter((k) => dentro(c, k.c.ring)).sort((k, l) => l.c.gronda - k.c.gronda)[0];
      const z = corpo ? quotaCorpo(corpo.c, corpo.fs, c) : q || 0;
      // mezzo quadretto più in alto lungo la pendenza la falda sale: il quadretto deve restarle sopra
      let salita = 0;
      if (corpo) for (const f of corpo.fs) if (dentro(c, f.pts)) salita = Math.hypot(f.z([c[0] + 1, c[1]]) - f.z(c), f.z([c[0], c[1] + 1]) - f.z(c)) * lato / 2;
      I.quadretti++;
      out.push({ anello: t.map(indietro).map(st.proj.indietro), base: Math.max(0, z - salita), alto: z + Math.max(a, salita + 0.08) });
    }
    return out;
  }
  function chiuso(an) { return [...an, an[0]]; }
  function disegna() {
    const x = m();
    if (!x || !I.livelli) return;
    const fs = [], blocchi = [];
    I.quadretti = 0;
    I.forme = new WeakMap();
    const metti = (an, prop) => fs.push({ type: "Feature", properties: prop, geometry: { type: "Polygon", coordinates: [chiuso(an)] } });
    for (const i of daDisegnare()) {
      const g = gruppo(i.stato), G = GRUPPI[g], base = { id: i.id, gruppo: g, bordo: G.bordo, opaco: G.opaco2d, scelto: i.id === I.scelto };
      if (i.forma === "superfici") {
        const tip = i.tipologia || "tetto";
        let blocco = null;
        for (const s of i.superfici || []) {
          if (!s.anello || s.anello.length < 3) continue;
          metti(s.anello, { ...base, parte: "pianta", colore: G.fv });
          if (piatta()) continue;
          if (FV.attivo) {
            if (!blocco) blocchi.push((blocco = nuovoBlocco(s.anello[0], g === "chiaro" ? 0.7 : 1)));
            moduli(blocco, s, tip, F.colore(G.fv));
            continue;
          }
          const vol = { ...base, parte: "volume", colore: G.fv }, q = tip === "tetto" ? quadrettiSuFalde(s) : null;
          if (q) { for (const t of q) metti(t.anello, { ...vol, base: t.base, alto: t.alto }); continue; }
          const alto = tip === "tetto" ? (num(s.quota_m) || 0) + altezzaDi(s, tip) : altezzaDi(s, tip);
          metti(s.anello, { ...vol, alto, base: Math.max(0, alto - SPESSORE) });
          if (tip !== "tetto") pilastri(s.anello, tip === "pensilina" ? 0.18 : 0.08).forEach((p) => metti(p, { ...vol, colore: "#757575", base: 0, alto: alto - SPESSORE }));
        }
      } else if (i.punto) {
        const q = quotaPunto(i.punto), o = [i.punto.lon, i.punto.lat], sotto = i.punto.livello === "interrato";
        const an = inGradi(quadrato([0, 0], sotto ? 2.5 : 1.6, 16, 0), o);
        metti(an, { ...base, parte: "pianta", colore: G.punto });
        if (!piatta()) metti(an, { ...base, parte: "volume", colore: G.punto, base: q, alto: q + (sotto ? 0.2 : 3) });
      }
    }
    if (FV.attivo) FV.imposta(blocchi.map(({ C, ...b }) => ({ ...b, V: C.V })));
    x.getSource("impianti").setData({ type: "FeatureCollection", features: fs });
    I.firma = firma();
    sistema();
    sopra();
  }
  // vertici in metri dall'origine del blocco, passando dalle coordinate di Mercatore (come edifici e three.js)
  function nuovoBlocco(o, alfa) {
    const c = ml.MercatorCoordinate.fromLngLat(o, 0), unita = c.meterInMercatorCoordinateUnits(), b = { ox: c.x, oy: c.y, unita, alfa, gradi: null };
    b.C = F.costruttore((p) => { const k = ml.MercatorCoordinate.fromLngLat(b.gradi(p), 0); return [(k.x - c.x) / unita, (c.y - k.y) / unita]; });
    return b;
  }
  // moduli di una superficie secondo la posa; ricorda posa, quota d'appoggio e bordi per vertici, clic e contorno
  function moduli(b, s, tip, colore) {
    const t = tip === "tetto" ? tettiSotto(s) : null, posa = posaDi(s, tip, t), o = s.anello[0], p = inMetri(s.anello), alto = altezzaDi(s, tip);
    const inclinazione = num(s.inclinazione), azimut = num(s.azimut), base = tip !== "tetto" ? 0 : t ? t.base : num(s.quota_m) || 0;
    const f = { posa, base }, opz = { inclinazione, azimut, base, alto, colore, piede: t && t.falde ? Math.min(num(s.quota_m) ?? base, base) : base };
    b.gradi = (q) => inGradi([q], o)[0];
    let bordi;
    if (posa === "file") bordi = F.file(b.C, p, { ...opz, lat: o[1] });
    else if (posa === "aderente" && t && t.falde) {
      f.parti = t.parti; b.gradi = t.proj.indietro;
      bordi = F.aderenti(b.C, t.p, t.parti, { alto, colore });
    } else bordi = F.pianoUnico(b.C, p, { ...opz, sostegni: tip === "pensilina" ? "pensilina" : posa === "piano" && alto > 0.15 });
    f.bordi = bordi.map((l) => l.map(([q, z]) => [b.gradi(q), z]));
    I.forme.set(s, f);
  }
  // pilastri ai vertici e lungo i lati, uno ogni 6 m, al più 60
  function pilastri(an, r) {
    const p = inMetri(an), out = [], passo = Math.max(6, p.reduce((s, a, i) => s + Math.hypot(p[(i + 1) % p.length][0] - a[0], p[(i + 1) % p.length][1] - a[1]), 0) / 60);
    p.forEach((a, i) => {
      const b = p[(i + 1) % p.length], L = Math.hypot(b[0] - a[0], b[1] - a[1]), n = Math.max(1, Math.round(L / passo));
      for (let k = 0; k < n; k++) out.push(inGradi(quadrato([a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n], r), an[0]));
    });
    return out;
  }
  // gli impianti con la bozza al posto della versione salvata
  function daDisegnare() {
    const b = I.bozza, l = I.impianti.filter((i) => !b || i.id !== b.id).map((i) => {
      const g = i.geometria;
      return { ...i, forma: g && g.tipo === "punto" ? "punto" : "superfici", tipologia: i.fv_tipologia || "tetto",
        superfici: g && g.superfici ? g.superfici : [], punto: g && g.tipo === "punto" ? g : null };
    });
    return b ? [...l, b] : l;
  }
  // cambia quando cambiano la vista o i tetti del «Modello»: allora si rifanno i volumi
  function firma() {
    const s = corpiModello();
    return [A.stato.modo, s ? s.vicini.length : 0, s ? Math.round(s.vicini.reduce((t, c) => t + (+c.colmo || 0) + (+c.gronda || 0), 0) * 10) : 0,
      s ? s.proj.indietro([0, 0]).join() : ""].join("|");
  }

  // ------------------------------------------------------------------ SVG sopra la mappa
  function el(tag, att, testo) {
    const e = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [k, v] of Object.entries(att)) e.setAttribute(k, v);
    if (testo !== undefined) e.textContent = testo;
    return e;
  }
  const traccia = (pts, chiudi) => (pts.some((p) => !p) ? "" : `M${pts.map((p) => `${p[0].toFixed(1)} ${p[1].toFixed(1)}`).join("L")}${chiudi ? "Z" : ""}`);
  // lati [[lonlat, z], [lonlat, z]] sullo schermo, uniti in un solo tracciato
  function contorno(bordi, M) {
    let d = "", prima = null;
    for (const [a, b] of bordi) {
      const p = schermo(a[0], a[1], M), q = schermo(b[0], b[1], M);
      if (!p || !q) { prima = null; continue; }
      d += `${prima && Math.hypot(prima[0] - p[0], prima[1] - p[1]) < 0.5 ? "" : `M${p[0].toFixed(1)} ${p[1].toFixed(1)}`}L${q[0].toFixed(1)} ${q[1].toFixed(1)}`;
      prima = q;
    }
    return d;
  }
  function centro(i) { return i.forma === "punto" ? (i.punto ? [i.punto.lon, i.punto.lat] : null) : (i.superfici || []).length ? interno(i.superfici[0].anello) : null; }
  function sopra() {
    if (!I.svg) return;
    const M = matrice(), z = m().getZoom(), fuori = document.createDocumentFragment(), tre = !piatta();
    I.segnaposti = [];
    for (const i of daDisegnare()) {
      const b = i === I.bozza, G = GRUPPI[gruppo(i.stato)], tratto = gruppo(i.stato) === "chiaro" ? "6 4" : "none";
      if (i.forma === "superfici" && tre && z >= ZOOM_VICINO && !b) {
        for (const s of i.superfici) {
          const f = I.forme.get(s), q = f ? null : quotaVertici(s, i.tipologia);
          const d = f ? contorno(f.bordi, M) : traccia(s.anello.map((p) => schermo(p, q.z(p), M)), true);
          if (d) fuori.appendChild(el("path", { d, fill: "none", stroke: G.bordo, "stroke-width": i.id === I.scelto ? 3 : 1.6, "stroke-dasharray": tratto }));
        }
      }
      if (i.forma === "superfici" && (z >= ZOOM_VICINO || b)) continue;
      const c = centro(i), p = c && schermo(c, tre && i.punto ? quotaPunto(i.punto) + (i.punto.livello === "interrato" ? 0 : 3) : 0, M);
      if (p) segnaposto(fuori, i, p, G, tratto, z);
    }
    if (I.bozza) modifica(fuori, M);
    I.svg.replaceChildren(fuori);
  }
  function segnaposto(f, i, p, G, tratto, z) {
    const s = i.id === I.scelto, y = p[1] - 24, sotto = i.punto && i.punto.livello === "interrato";
    I.segnaposti.push({ id: i.id, x: p[0], y });
    f.appendChild(el("line", { x1: p[0], y1: p[1], x2: p[0], y2: y, stroke: "#1a1a1a", "stroke-width": 2 }));
    f.appendChild(el("circle", { cx: p[0], cy: y, r: 13, fill: i.forma === "punto" ? G.punto : G.fv, stroke: s ? "#ff3d00" : G.bordo === "#ffffff" ? "#1a1a1a" : G.bordo,
      "stroke-width": s ? 4 : 2, "stroke-dasharray": s ? "none" : tratto === "none" ? "none" : "4 3", class: "imp-segnaposto" }));
    const chiaro = gruppo(i.stato) === "chiaro";
    f.appendChild(el("text", { x: p[0], y: y + 4, class: "imp-sigla", fill: chiaro ? "#1c1820" : "#ffffff" }, SIGLE[i.tipo] || "•"));
    if (sotto && z >= ZOOM_VICINO) f.appendChild(el("text", { x: p[0], y: p[1] + 14, class: "imp-testo" }, "interrato"));
  }
  const formato = (v, n = 0) => v.toLocaleString("it-IT", { minimumFractionDigits: n, maximumFractionDigits: n });
  function modifica(f, M) {
    const b = I.bozza, d = I.disegno;
    I.maniglie = [];
    const tre = !piatta(), tip = b.tipologia || "tetto";
    if (b.forma === "punto") {
      if (!b.punto) return;
      const p = schermo([b.punto.lon, b.punto.lat], tre ? quotaPunto(b.punto) : 0, M);
      if (p) { f.appendChild(el("circle", { cx: p[0], cy: p[1], r: 8, class: "imp-maniglia scelta" })); I.maniglie.push({ x: p[0], y: p[1], punto: 1 }); }
      return;
    }
    const alza = (s) => (l) => schermo(l, tre ? quotaSopra(s, tip, l) : 0, M);
    const an0 = (s) => (I.presa && I.presa.prima && s === superficieAttiva() ? I.presa.prima : s.anello);
    (b.superfici || []).forEach((s, k) => {
      const q = tre ? quotaVertici(s, tip, an0(s)) : null, su = (l) => schermo(l, q ? q.z(l) : 0, M);
      const pts = s.anello.map(su), attiva = k === I.indice && !d;
      const t = traccia(pts, true);
      if (!t) return;
      f.appendChild(el("path", { d: t, fill: "none", stroke: attiva ? "#ff3d00" : "#ffffff", "stroke-width": attiva ? 2.5 : 1.8, "stroke-dasharray": attiva ? "none" : "5 3" }));
      const c = su(interno(s.anello));
      if (c && !d) f.appendChild(el("text", { x: c[0], y: c[1] + 4, class: "imp-testo" }, `${k + 1}: ${formato(area(s.anello))} m²`));
      if (!attiva) return;
      if (pts.length < MAX_VERTICI) pts.forEach((p, i) => { const q = pts[(i + 1) % pts.length];
        if (Math.hypot(p[0] - q[0], p[1] - q[1]) > 40) { const x = (p[0] + q[0]) / 2, y = (p[1] + q[1]) / 2;
          f.appendChild(el("circle", { cx: x, cy: y, r: 4.5, class: "imp-maniglia meta" })); I.maniglie.push({ x, y, meta: i }); } });
      pts.forEach((p, i) => { f.appendChild(el("circle", { cx: p[0], cy: p[1], r: 6.5, class: `imp-maniglia${i === I.vertice ? " scelta" : ""}` })); I.maniglie.push({ x: p[0], y: p[1], vertice: i }); });
    });
    if (!d || !d.vertici.length) return;
    const s = { quota_m: d.quota, altezza_m: d.altezza }, l = d.cursore ? [...d.vertici, d.cursore] : d.vertici, pts = l.map(alza(s));
    const t = traccia(pts, l.length > 2);
    if (!t) return;
    f.appendChild(el("path", { d: t, fill: "rgba(255,61,0,.22)", stroke: "#ff3d00", "stroke-width": 2.5, "stroke-dasharray": "7 4" }));
    d.vertici.forEach((_, i) => f.appendChild(el("circle", { cx: pts[i][0], cy: pts[i][1], r: i ? 4.5 : 7, class: `imp-maniglia${i ? " ferma" : " prima"}`, ...(i ? {} : { "data-primo": 1 }) })));
    if (d.cursore) {
      const p = pts[pts.length - 1], lato = distanza(l[l.length - 2], d.cursore);
      f.appendChild(el("text", { x: p[0] + 14, y: p[1] - 10, class: "imp-testo inizio" }, `lato ${formato(lato, 1)} m${l.length > 2 ? ` · ${formato(area(l))} m²` : ""}`));
    }
  }

  // ------------------------------------------------------------------ disegno
  function cominciaDisegno(d) {
    if (!I.bozza) return;
    I.vertice = null;
    I.disegno = { vertici: [], cursore: null, quota: null, posa: d.posa || null, altezza: num(d.altezza_m), livello: d.livello || (I.bozza.punto && I.bozza.punto.livello) || "terra" };
    m().getContainer().classList.add("imp-in-disegno");
    m().getCanvas().focus({ preventScroll: true });
    corpiNellaVista();
    sopra();
    misura();
  }
  function finisci(motivo) {
    if (!I.disegno) return;
    I.disegno = null;
    m().getContainer().classList.remove("imp-in-disegno");
    A.invia({ tipo: "imp_fine", motivo });
    disegna();
  }
  function misura() {
    const d = I.disegno, s = superficieAttiva();
    const an = d ? (d.cursore ? [...d.vertici, d.cursore] : d.vertici) : s ? s.anello : [];
    A.invia({ tipo: "imp_misura", area_m2: Math.round(area(an) * 10) / 10, vertici: d ? d.vertici.length : an.length, disegno: !!d });
  }
  const avviso = (testo) => A.invia({ tipo: "imp_avviso", testo });
  function manda(motivo, extra = {}) {
    const b = I.bozza;
    A.invia({ tipo: "imp_bozza", superfici: copia(b.superfici) || [], punto: copia(b.punto), indice: I.indice, motivo,
      area_m2: Math.round((b.superfici || []).reduce((t, s) => t + area(s.anello), 0) * 10) / 10, quota_trovata: null, ...extra });
  }
  function aggiungiVertice(px) {
    const d = I.disegno, p = punto(px);
    if (!p.lonlat) return;
    if (I.bozza.forma === "punto") {
      I.bozza.punto = { lon: p.lonlat[0], lat: p.lonlat[1], livello: d.livello, quota_m: null };
      const c = corpoIn(p.lonlat);
      if (d.livello === "copertura") I.bozza.punto.quota_m = c ? c.altezza : p.quota;
      manda("punto", { quota_trovata: c ? c.altezza : p.quota });
      finisci("chiusa");
      return;
    }
    if (d.vertici.length >= MAX_VERTICI) { avviso(`Al più ${MAX_VERTICI} vertici: chiudi la superficie.`); return; }
    if (!d.vertici.length && !piatta() && suTetto()) {
      if (p.quota === null) { avviso("Qui la mappa non ha un edificio con l'altezza: clicca su un tetto, oppure disegna in 2D e scrivi tu la quota."); return; }
      d.quota = p.quota;
    }
    const u = d.vertici[d.vertici.length - 1];
    if (!u || distanza(u, p.lonlat) > 0.05) d.vertici.push(p.lonlat);
    sopra();
    misura();
  }
  function chiudi() {
    const d = I.disegno;
    if (!d || I.bozza.forma === "punto") return;
    if (d.vertici.length < 3) { avviso("Servono almeno 3 vertici."); return; }
    if (!semplice(d.vertici)) { avviso("I lati si incrociano: togli l'ultimo vertice (Backspace) o ricomincia (Esc)."); return; }
    if (area(d.vertici) < 1) { avviso("Superficie troppo piccola (meno di 1 m²)."); return; }
    const tetto = suTetto(), t = tetto ? quotaSotto(d.vertici) : null;
    const q = tetto ? (d.quota !== null ? d.quota : t) : 0;
    const nuova = { anello: d.vertici, quota_m: q === null ? null : Math.round(q * 10) / 10, altezza_m: d.altezza, posa: null, inclinazione: null, azimut: null };
    I.bozza.superfici = [...(I.bozza.superfici || []), Object.assign(nuova, posaNuova(nuova, d.posa))];
    I.indice = I.bozza.superfici.length - 1;
    manda("chiusa", { quota_trovata: t });
    finisci("chiusa");
  }
  // posa di una superficie appena chiusa, con inclinazione, azimut e altezza predefiniti
  function posaNuova(s, scelta) {
    const tip = I.bozza.tipologia || "tetto";
    if (!F) return {};
    if (tip === "terra") return { posa: "file", inclinazione: F.FILE_INCLINAZIONE, azimut: F.FILE_AZIMUT, altezza_m: s.altezza_m ?? 0.8 };
    if (tip === "pensilina") return { posa: "piano", inclinazione: 5, azimut: F.azimutLatoLungo(inMetri(s.anello)), altezza_m: s.altezza_m ?? 3 };
    const f = leggiFalda(s), posa = scelta || (f ? "aderente" : "piano");
    if (posa === "aderente") { if (!f) avviso(senzaFalda()); return { posa, altezza_m: s.altezza_m ?? 0.15, ...(f || {}) }; }
    if (f) avviso(`Qui il tetto ha una falda di ${formato(f.inclinazione)}°: per i moduli complanari scegli «Aderente alla falda».`);
    return posa === "file" ? { posa, inclinazione: 15, azimut: F.FILE_AZIMUT, altezza_m: s.altezza_m ?? 0.3 } : { posa: "piano", inclinazione: 0, azimut: null, altezza_m: s.altezza_m ?? 0.3 };
  }
  const senzaFalda = () => (corpiModello() ? "Qui il «Modello» non ha una falda inclinata: scrivi inclinazione e azimut."
    : "Inclinazione e azimut della falda si leggono nella vista «Modello»: aprila e premi «Leggi dalla falda», oppure scrivili.");
  function falda() {
    const s = superficieAttiva();
    if (!s || !F) return;
    const f = leggiFalda(s);
    if (!f) { avviso(senzaFalda()); return; }
    Object.assign(s, f);
    manda("falda");
    disegna();
  }
  // altezza dell'edificio sotto la superficie (al centro o, se lì non c'è niente, ai vertici); avvisa se ce n'è più d'una
  function quotaSotto(an) {
    const c = corpoIn(interno(an)), v = an.map(corpoIn).filter(Boolean).map((x) => x.altezza);
    const q = c ? c.altezza : v.length ? Math.max(...v) : null;
    const tutte = q === null ? [] : [q, ...v], lo = Math.min(...tutte), hi = Math.max(...tutte);
    if (q === null) avviso("Altezza del tetto non trovata negli archivi 3D: scrivi la quota.");
    else if (hi - lo > 1.5) avviso(`La superficie tocca corpi di altezza diversa (da ${formato(lo, 1)} a ${formato(hi, 1)} m): controlla la quota o dividila.`);
    return q;
  }
  function indietro() { const d = I.disegno; if (!d) return; d.vertici.pop(); if (!d.vertici.length) d.quota = null; sopra(); misura(); }
  function annulla() {
    if (I.disegno) finisci("annullato");
    else if (I.vertice !== null) { I.vertice = null; sopra(); }
  }
  function cancella() {
    const b = I.bozza, s = superficieAttiva();
    if (I.disegno) { indietro(); return; }
    if (!b) return;
    if (b.forma === "punto") { if (b.punto) { b.punto = null; manda("tolta"); disegna(); } return; }
    if (!s) return;
    if (I.vertice !== null) {
      if (s.anello.length <= 3) { avviso("Una superficie ha almeno 3 vertici: per toglierla usa «Cancella»."); return; }
      const prova = s.anello.filter((_, i) => i !== I.vertice);
      if (!semplice(prova)) { avviso("Senza questo vertice i lati si incrociano."); return; }
      s.anello = prova; I.vertice = null; manda("vertice"); disegna();
      return;
    }
    b.superfici.splice(I.indice, 1);
    I.indice = b.superfici.length ? Math.min(I.indice, b.superfici.length - 1) : null;
    manda("tolta");
    disegna();
  }

  // ------------------------------------------------------------------ mouse e tastiera
  // Durante la modifica clic e doppio clic si fermano prima di MapLibre (cattura sul contenitore): non aprono la scheda della
  // sede e non inquadrano la particella; trascinamento e rotella restano della mappa.
  function px(e) { const r = m().getCanvasContainer().getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; }
  function impiantoIn(p) {
    const s = (I.segnaposti || []).filter((x) => Math.hypot(x.x - p[0], x.y - p[1]) < 15).pop();
    if (s) return s.id;
    const strati = (piatta() ? ["imp-fill"] : STRATI_VOLUMI).filter((id) => m().getLayer(id));
    const f = m().queryRenderedFeatures(p, { layers: strati })[0];
    return f ? Number(f.properties.id) : piatta() || !FV.attivo ? null : moduliIn(p);
  }
  // impianto i cui moduli (livello WebGL, che MapLibre non interroga) stanno sotto un punto dello schermo: il più vicino
  function moduliIn(p) {
    if (m().getZoom() < ZOOM_FORME) return null;
    const M = matrice(), qui = suolo(p, 0, M);
    let id = null, vicino = Infinity;
    for (const i of daDisegnare()) if (i.forma === "superfici") for (const s of i.superfici || []) {
      if (!qui || distanza(qui, s.anello[0]) > 3000) continue;
      const q = quotaVertici(s, i.tipologia || "tetto"), su = s.anello.map((l) => schermo(l, q.z(l), M));
      if (!su.every(Boolean) || !dentro(p, su)) continue;
      const c = ml.MercatorCoordinate.fromLngLat(interno(s.anello), 0), w = M ? M[3] * c.x + M[7] * c.y + M[15] : 0;
      if (w < vicino) { vicino = w; id = i.id; }
    }
    return id;
  }
  // maniglia sotto il puntatore: si cerca per posizione, perché l'SVG si rifà a ogni disegno della mappa e l'elemento sotto
  // il mouse può essere già stato sostituito
  function maniglia(p) {
    let m_ = null, d = 10;
    for (const x of I.maniglie || []) { const k = Math.hypot(x.x - p[0], x.y - p[1]) + (x.meta !== undefined ? 1 : 0); if (k < d) { d = k; m_ = x; } }
    return m_;
  }
  function ascolta() {
    const x = m(), c = x.getCanvasContainer();
    c.addEventListener("pointerdown", (e) => {
      I.giu = px(e); I.trascinato = false;
      if (!I.bozza || I.disegno || e.button !== 0) return;
      const s = superficieAttiva(), t = maniglia(I.giu);
      if (!t) return;
      if (t.punto) I.presa = { punto: true, prima: copia(I.bozza.punto) };
      else if (t.vertice !== undefined && s) { I.vertice = t.vertice; I.presa = { prima: copia(s.anello) }; }
      else if (t.meta !== undefined && s) {
        const i = t.meta, a = s.anello[i], b = s.anello[(i + 1) % s.anello.length];
        I.presa = { prima: copia(s.anello) };
        s.anello.splice(i + 1, 0, [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2]);
        I.vertice = i + 1;
      }
      if (I.presa) { x.getCanvas().focus({ preventScroll: true }); sopra(); }
    }, true);
    // la presa di una maniglia non sposta la mappa
    for (const tipo of ["mousedown", "touchstart"]) c.addEventListener(tipo, (e) => { if (I.presa) { e.stopPropagation(); e.preventDefault(); } }, { capture: true, passive: false });
    window.addEventListener("pointermove", (e) => {
      const p = px(e);
      if (I.giu && Math.hypot(p[0] - I.giu[0], p[1] - I.giu[1]) > PRESA) I.trascinato = true;
      if (I.presa) {
        if (!I.trascinato) return;
        const q = punto(p);
        if (!q.lonlat) return;
        if (I.presa.punto) Object.assign(I.bozza.punto, { lon: q.lonlat[0], lat: q.lonlat[1] });
        else superficieAttiva().anello[I.vertice] = q.lonlat;
        sopra(); misura();
      } else if (I.disegno && !e.buttons && c.contains(e.target)) {
        if (I.bozza.forma === "punto") return;
        I.disegno.cursore = I.disegno.vertici.length ? punto(p).lonlat : null;
        sopra(); misura();
      }
    });
    window.addEventListener("pointerup", () => {
      I.giu = null;
      const presa = I.presa;
      if (!presa) return;
      I.presa = null;
      const b = I.bozza, s = superficieAttiva();
      if (presa.punto) {
        if (!I.trascinato) return;
        const c2 = corpoIn([b.punto.lon, b.punto.lat]);
        if (b.punto.livello === "copertura" && c2) b.punto.quota_m = c2.altezza;
        manda("punto", { quota_trovata: c2 ? c2.altezza : null });
      } else {
        if (!semplice(s.anello) || area(s.anello) < 1) { s.anello = presa.prima; I.vertice = null; avviso("Così i lati si incrociano: il vertice è tornato dov'era."); }
        else if (I.trascinato || s.anello.length !== presa.prima.length) manda("vertice");
      }
      disegna();
    });
    c.addEventListener("click", (e) => {
      if (!I.bozza) return;
      e.stopPropagation();
      if (I.trascinato) return;
      const p = px(e);
      if (I.disegno) {
        if (e.target.dataset && e.target.dataset.primo && I.disegno.vertici.length > 2) chiudi();
        else if (e.detail < 2) aggiungiVertice(p);           // il secondo clic del doppio clic non aggiunge niente
        return;
      }
      if (maniglia(p)) return;
      I.vertice = null;
      const tip = I.bozza.tipologia || "tetto";
      const k = (I.bozza.superfici || []).findIndex((s) => { const z = piatta() ? () => 0 : quotaVertici(s, tip).z, q = s.anello.map((l) => schermo(l, z(l))); return q.every(Boolean) && dentro(p, q); });
      if (k >= 0 && k !== I.indice) { I.indice = k; A.invia({ tipo: "imp_indice", indice: k }); }
      sopra();
    }, true);
    c.addEventListener("dblclick", (e) => {
      if (!I.bozza) return;
      e.stopPropagation(); e.preventDefault();
      if (I.disegno && !I.trascinato) chiudi();
    }, true);
    window.addEventListener("keydown", (e) => {
      if (!I.bozza || /^(INPUT|SELECT|TEXTAREA)$/.test((e.target && e.target.tagName) || "")) return;
      if (e.key === "Enter" && I.disegno) chiudi();
      else if (e.key === "Escape") annulla();
      else if (e.key === "Delete" || (e.key === "Backspace" && I.disegno)) cancella();
      else return;
      e.preventDefault(); e.stopPropagation();
    }, true);
    x.on("click", (e) => {
      if (I.bozza || A.stato.tegola) return;
      const id = impiantoIn([e.point.x, e.point.y]);
      if (id === null) return;
      clearTimeout(A.stato.clicInAttesa);                      // l'impianto, non la scheda della sede sotto
      I.scelto = id; disegna();
      A.invia({ tipo: "imp_scelto", id });
    });
    x.on("mousemove", (e) => {
      const id = I.bozza || !I.impianti.length ? null : impiantoIn([e.point.x, e.point.y]), i = id === null ? null : I.impianti.find((k) => k.id === id);
      if (!i) { if (I.sopra) { I.pop.remove(); I.sopra = null; x.getCanvas().style.cursor = ""; } return; }
      x.getCanvas().style.cursor = "pointer";
      if (I.sopra !== id) {
        const d = document.createElement("div"), b = document.createElement("b");
        b.textContent = i.nome;
        const g = i.geometria || {}, righe = [[i.tipo, i.forma !== "punto" && i.fv_tipologia, i.stato].filter(Boolean).join(" · "),
          [i.potenza_kw !== null && i.potenza_kw !== undefined ? `${formato(+i.potenza_kw, 1)} kW` : "", g.area_m2 ? `${formato(+(g.area_moduli_m2 || g.area_m2))} m²` : "", g.livello].filter(Boolean).join(" · ")];
        d.append(b); for (const r of righe) if (r) d.append(document.createElement("br"), r);
        I.pop.setDOMContent(d).addTo(x);
      }
      I.sopra = id;
      I.pop.setLngLat(e.lngLat);
    });
    x.on("render", sopra);
    x.on("moveend", corpiNellaVista);
    x.on("idle", () => { if (firma() !== I.firma) disegna(); else sistema(); });
  }

  // ------------------------------------------------------------------ messaggi dell'app
  function normalizza(b) {
    if (!b) return null;
    const c = copia(b);
    c.id = Number(c.id);
    c.superfici = (c.superfici || []).map((s) => ({ ...s, anello: s.anello.map((p) => [Number(p[0]), Number(p[1])]) }));
    return c;
  }
  function vai(d) {
    const x = m(), i = daDisegnare().find((k) => k.id === Number(d.id));
    const pts = i ? (i.punto ? [[i.punto.lon, i.punto.lat]] : i.superfici.flatMap((s) => s.anello)) : [];
    if (pts.length) {
      const lo = pts.map((p) => p[0]), la = pts.map((p) => p[1]);
      const cam = x.cameraForBounds([[Math.min(...lo), Math.min(...la)], [Math.max(...lo), Math.max(...la)]], { padding: 140, maxZoom: 19, bearing: x.getBearing() });
      if (cam) x.flyTo({ center: cam.center, zoom: cam.zoom, duration: 900, essential: true });
    } else if (num(d.lat) !== null && num(d.lon) !== null) x.flyTo({ center: [+d.lon, +d.lat], zoom: num(d.zoom) || 18, duration: 900, essential: true });
  }
  function messaggio(d) {
    switch (d.tipo) {
      case "impianti":
        creaLivelli();
        I.impianti = (d.impianti || []).map((i) => ({ ...i, id: Number(i.id) }));
        I.scelto = num(d.scelto);
        disegna();
        return true;
      case "imp_vai": creaLivelli(); vai(d); return true;
      case "imp_bozza":
        creaLivelli();
        if (!d.bozza && I.disegno) { I.disegno = null; m().getContainer().classList.remove("imp-in-disegno"); }
        I.bozza = normalizza(d.bozza);
        I.indice = num(d.indice);
        I.vertice = null; I.presa = null;
        if (I.bozza) { I.pop.remove(); I.sopra = null; corpiNellaVista(); }
        disegna();
        return true;
      case "imp_disegna": cominciaDisegno(d); return true;
      case "imp_comando": ({ chiudi, indietro, annulla, cancella, falda }[d.comando] || (() => {}))(); return true;
      default: return false;
    }
  }
  window.AURA_IMPIANTI = { messaggio, _calcoli: { area, semplice, interno, ritaglia, metriPerGrado, schermo, suolo, corpoIn, tettiSotto, leggiFalda, quotaVertici }, _I: I, _FV: FV,
    info: () => ({ impianti: I.impianti.length, bozza: copia(I.bozza), indice: I.indice, vertice: I.vertice, disegno: copia(I.disegno), quadretti: I.quadretti, webgl: FV.attivo, triangoli: FV.triangoli || 0 }) };
})();
