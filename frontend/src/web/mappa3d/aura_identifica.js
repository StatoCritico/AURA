"use strict";
// Patrimonio → Identifica (18/12/2026): modalità della mappa per correggere le particelle catastali di una sede
// scegliendole sulla mappa (pagina dell'app: lib/ui/patrimonio/identifica_page.dart; server: GET/POST
// /patrimonio/identifica/..., common/patrimonio/identifica.py). Si appoggia a aura_mappa.js (window.AURA_MAPPA).
//
// Cosa disegna:
//  - le particelle del WFS dell'AdE che l'app ha caricato attorno alla sede (livelli «id-particelle-*»): bordo sottile,
//    foglio/numero da vicino, riempimento secondo lo stato che l'app manda per ogni riferimento:
//      sede (blu, già della sede), aggiungi (verde), togli (rosso), altra (arancio: di un'altra sede), niente (trasparente);
//  - i corpi degli edifici degli archivi di EuGEnio (DBTR, con foglio e numero) come contorni grigi cliccabili;
//  - il punto della sede come segnaposto trascinabile.
// Comandi (solo in questa modalità, il clic non apre la scheda della sede):
//  - clic su una particella → l'app la aggiunge o la toglie; clic su un edificio → la sua particella (foglio e numero
//    del corpo, la particella caricata che contiene il punto o, se non c'è, la prima con quel foglio e numero);
//  - Maiuscolo + trascinamento → rettangolo: tutte le particelle toccate (l'app le aggiunge);
//  - trascinamento del segnaposto → nuovo punto della sede.
//
// Protocollo (oltre a quello di aura_mappa.js):
//  app → pagina  { tipo: "identifica", attiva, sede: { id, codice, lat, lon } | null, vola }
//                { tipo: "id_particelle", features, sostituisci }     particelle (FeatureCollection del server)
//                { tipo: "id_stati", stati: { rif: stato } }          colori; i rif assenti tornano «niente»
//                { tipo: "id_punto", lat, lon }                         sposta il segnaposto (null = toglilo)
//                { tipo: "id_vai_comune", nome }                        vola sul comune (sede senza punto)
//                { tipo: "contorno", id, contorno }                     contorno appena ricalcolato di una sede
//                { tipo: "id_catasto", features }                       (22/12/2026) particelle del catasto dell'ente con
//                                                                         lo stato: associata, proposta, da_associare, mista
//                { tipo: "id_vola", lat, lon, zoom }                    vola su un punto (tabelle e controlli)
//  pagina → app  { tipo: "id_particella", rif, proprieta, geometria, da: "clic"|"edificio" }
//                { tipo: "id_rettangolo", particelle: [{ rif, proprieta, geometria }] }
//                { tipo: "id_punto", lat, lon }                         segnaposto trascinato
//                { tipo: "id_vista", lat, lon, zoom }                   mappa spostata (l'app carica altre particelle)
//                { tipo: "id_avviso", testo }
//                { tipo: "id_catasto_clic", rif, unita, stato }         clic su una particella del catasto (con Ctrl il
//                                                                         clic va alle particelle del WFS come prima)
(function () {
  const A = window.AURA_MAPPA;
  const ml = window.maplibregl;
  if (!A || !ml) return;
  const COLORI = { sede: "#1e88e5", aggiungi: "#2e9d4f", togli: "#e53935", altra: "#f08a00" };
  // particelle del catasto dell'ente (22/12/2026): associate, proposte, da associare, miste
  const COLORI_CATASTO = { associata: "#00897b", proposta: "#f9a825", da_associare: "#8e24aa", mista: "#6d4c41" };
  const ZOOM_NUMERI = 17.5;
  const I = { attiva: false, sede: null, particelle: new Map(), stati: {}, marker: null, corpi: new Set(), box: null,
    inizio: null, livelli: false, ascolto: false };

  function mappa() { return A.stato.mappa; }

  // ------------------------------------------------------------------ livelli
  function creaLivelli() {
    const m = mappa();
    if (!m || I.livelli) return;
    I.livelli = true;
    m.addSource("id-particelle", { type: "geojson", data: { type: "FeatureCollection", features: [] }, promoteId: "rif" });
    const st = ["coalesce", ["feature-state", "stato"], "niente"];
    const colore = ["match", st, ...Object.entries(COLORI).flat(), "#000000"];
    const prima = m.getLayer("comuni-nomi-grandi") ? "comuni-nomi-grandi" : undefined;
    m.addLayer({ id: "id-particelle-fill", type: "fill", source: "id-particelle", paint: { "fill-color": colore,
      "fill-opacity": ["case", ["boolean", ["feature-state", "sopra"], false], ["match", st, "niente", 0.18, 0.6],
        ["match", st, "niente", 0.02, "altra", 0.2, 0.42]] } }, prima);
    m.addLayer({ id: "id-particelle-bordo", type: "line", source: "id-particelle", paint: {
      "line-color": ["match", st, "niente", "#ffffff", colore],
      "line-width": ["interpolate", ["linear"], ["zoom"], 15, ["match", st, "niente", 0.6, 1.6], 19, ["match", st, "niente", 1.2, 3]],
      "line-opacity": 0.9 } }, prima);
    m.addLayer({ id: "id-particelle-numeri", type: "symbol", source: "id-particelle", minzoom: ZOOM_NUMERI - 0.5, layout: {
      "text-field": ["concat", ["to-string", ["get", "foglio"]], "/", ["get", "numero"]], "text-font": ["NotoSansMedium"],
      "text-size": ["interpolate", ["linear"], ["zoom"], ZOOM_NUMERI, 10, 20, 14], "text-padding": 1 },
      paint: { "text-color": "#1c1820", "text-halo-color": "#ffffff", "text-halo-width": 1.4 } });
    // catasto dell'ente: sotto le particelle del WFS; da lontano un punto al centro
    m.addSource("id-catasto", { type: "geojson", data: { type: "FeatureCollection", features: [] }, promoteId: "rif" });
    m.addSource("id-catasto-punti", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
    const cc = ["match", ["get", "stato"], ...Object.entries(COLORI_CATASTO).flat(), "#555555"];
    m.addLayer({ id: "id-catasto-fill", type: "fill", source: "id-catasto", minzoom: 13,
      paint: { "fill-color": cc, "fill-opacity": 0.28 } }, "id-particelle-fill");
    m.addLayer({ id: "id-catasto-bordo", type: "line", source: "id-catasto", minzoom: 13,
      paint: { "line-color": cc, "line-width": ["interpolate", ["linear"], ["zoom"], 13, 1, 19, 3], "line-dasharray": [2, 1] } },
      "id-particelle-fill");
    m.addLayer({ id: "id-catasto-punti", type: "circle", source: "id-catasto-punti", maxzoom: 14,
      paint: { "circle-color": cc, "circle-radius": ["interpolate", ["linear"], ["zoom"], 8, 3, 14, 7],
        "circle-stroke-color": "#ffffff", "circle-stroke-width": 1 } });
    vedi(false);
  }
  function vedi(si) {
    const m = mappa();
    for (const id of ["id-particelle-fill", "id-particelle-bordo", "id-particelle-numeri", "id-catasto-fill", "id-catasto-bordo",
      "id-catasto-punti"]) if (m.getLayer(id)) m.setLayoutProperty(id, "visibility", si ? "visible" : "none");
    for (const k of I.corpi) if (m.getLayer(`id-corpi-${k}`)) m.setLayoutProperty(`id-corpi-${k}`, "visibility", si ? "visible" : "none");
  }
  // corpi degli edifici (archivi di EuGEnio) in 2D: contorni sottili, cliccabili
  async function corpiNellaVista() {
    const m = mappa();
    if (!I.attiva || !m || m.getZoom() < 15) return;
    await A.caricaArchivi();
    for (const [, k] of A.archiviNellaVista()) {
      if (I.corpi.has(k)) continue;
      I.corpi.add(k);
      const src = A.sorgenteCorpi(k);
      m.addLayer({ id: `id-corpi-${k}`, type: "line", source: src, "source-layer": "corpi", minzoom: 15,
        paint: { "line-color": "#3a3a3a", "line-width": ["interpolate", ["linear"], ["zoom"], 15, 0.5, 19, 1.6], "line-opacity": 0.8 } },
        "id-particelle-numeri");
      m.addLayer({ id: `id-corpi-clic-${k}`, type: "fill", source: src, "source-layer": "corpi", minzoom: 15,
        paint: { "fill-color": "#000000", "fill-opacity": 0.01 } }, `id-corpi-${k}`);
    }
  }

  // ------------------------------------------------------------------ dati dall'app
  function catasto(d) {
    creaLivelli();
    const fs = (d.features || []).filter((f) => f && f.properties && f.properties.rif && f.geometry);
    mappa().getSource("id-catasto").setData({ type: "FeatureCollection", features: fs });
    mappa().getSource("id-catasto-punti").setData({ type: "FeatureCollection", features: fs
      .filter((f) => f.properties.lat !== null && f.properties.lat !== undefined)
      .map((f) => ({ type: "Feature", properties: f.properties, geometry: { type: "Point", coordinates: [Number(f.properties.lon), Number(f.properties.lat)] } })) });
  }
  function vola(d) {
    if (d.lat === null || d.lat === undefined) return;
    mappa().flyTo({ center: [Number(d.lon), Number(d.lat)], zoom: Number(d.zoom || 18), duration: 900, essential: true });
  }
  function particelle(d) {
    creaLivelli();
    if (d.sostituisci) I.particelle.clear();
    for (const f of d.features || []) if (f && f.properties && f.properties.rif) I.particelle.set(f.properties.rif, f);
    mappa().getSource("id-particelle").setData({ type: "FeatureCollection", features: [...I.particelle.values()] });
    applicaStati();
  }
  function applicaStati() {
    const m = mappa();
    if (!m || !m.getSource("id-particelle")) return;
    for (const rif of I.particelle.keys()) m.setFeatureState({ source: "id-particelle", id: rif }, { stato: I.stati[rif] || "niente" });
  }
  function punto(lat, lon) {
    const m = mappa();
    if (lat === null || lat === undefined || lon === null || lon === undefined) {
      if (I.marker) { I.marker.remove(); I.marker = null; }
      return;
    }
    if (!I.marker) {
      const el = document.createElement("div");
      el.className = "id-punto";
      el.title = "Punto della sede: trascinalo per spostarlo";
      I.marker = new ml.Marker({ element: el, draggable: true, anchor: "bottom" });
      I.marker.on("dragend", () => { const p = I.marker.getLngLat(); A.invia({ tipo: "id_punto", lat: p.lat, lon: p.lng }); });
    }
    I.marker.setLngLat([Number(lon), Number(lat)]).addTo(m);
  }
  async function vaiComune(nome) {
    try {
      const r = await fetch("dati/comuni_nomi.json");
      const d = await r.json(), n = String(nome || "").trim().toLowerCase();
      const c = (d.comuni || []).find((x) => String(x[2]).toLowerCase() === n);
      if (c) mappa().flyTo({ center: [c[0], c[1]], zoom: 14, duration: 900 });
    } catch { /* resta dov'è */ }
  }

  function attiva(d) {
    const m = mappa();
    creaLivelli();
    I.attiva = !!d.attiva;
    A.stato.identifica = I.attiva;
    I.sede = d.sede || null;
    vedi(I.attiva);
    if (!I.attiva) { punto(null); return; }
    ascolta();
    if (I.sede && I.sede.lat !== null && I.sede.lat !== undefined) {
      punto(I.sede.lat, I.sede.lon);
      if (d.vola !== false) m.flyTo({ center: [Number(I.sede.lon), Number(I.sede.lat)], zoom: 17.5, duration: 900, essential: true });
    } else punto(null);
    corpiNellaVista();
  }

  // ------------------------------------------------------------------ clic, rettangolo, spostamenti
  function datiParticella(rif) {
    const f = I.particelle.get(rif);
    return f ? { rif, proprieta: f.properties, geometria: f.geometry } : null;
  }
  function dentro(p, anello) {
    let d = false;
    for (let i = 0, j = anello.length - 1; i < anello.length; j = i++) {
      const a = anello[i], b = anello[j];
      if ((a[1] > p[1]) !== (b[1] > p[1]) && p[0] < (b[0] - a[0]) * (p[1] - a[1]) / (b[1] - a[1]) + a[0]) d = !d;
    }
    return d;
  }
  function clic(e) {
    if (!I.attiva || A.stato.tegola) return;      // con la tegola accesa (vista Modello) il clic cambia il tetto
    const m = mappa();
    const catastoSotto = e.originalEvent && e.originalEvent.ctrlKey ? [] :
      m.queryRenderedFeatures(e.point, { layers: ["id-catasto-fill", "id-catasto-punti"].filter((id) => m.getLayer(id)) });
    if (catastoSotto.length) {
      const p = catastoSotto[0].properties || {};
      let unita = p.unita;
      if (typeof unita === "string") { try { unita = JSON.parse(unita); } catch { unita = []; } }
      A.invia({ tipo: "id_catasto_clic", rif: p.rif, unita: unita || [], stato: p.stato });
      return;
    }
    const sotto = m.queryRenderedFeatures(e.point, { layers: ["id-particelle-fill"] });
    const corpi = [...I.corpi].map((k) => `id-corpi-clic-${k}`).filter((id) => m.getLayer(id));
    const edificio = corpi.length ? m.queryRenderedFeatures(e.point, { layers: corpi })[0] : null;
    if (edificio && edificio.properties && edificio.properties.foglio !== undefined) {
      const fg = String(edificio.properties.foglio), num = String(edificio.properties.numero || "").replace(/^0+(?=.)/, "").toUpperCase();
      const p = [e.lngLat.lng, e.lngLat.lat];
      const stesse = [...I.particelle.values()].filter((f) => String(f.properties.foglio) === fg && String(f.properties.numero).toUpperCase() === num);
      const f = stesse.find((x) => x.geometry.coordinates.some((a) => dentro(p, a))) || stesse[0];
      if (f) { A.invia({ tipo: "id_particella", da: "edificio", ...datiParticella(f.properties.rif) }); return; }
      if (fg && num) { A.invia({ tipo: "id_avviso", testo: `Edificio della particella ${fg}/${num}: particella non caricata qui (sposta la mappa o «Carica le particelle qui»).` }); return; }
    }
    if (sotto.length) {
      const rif = sotto[0].properties.rif;
      if (I.particelle.has(rif)) A.invia({ tipo: "id_particella", da: "clic", ...datiParticella(rif) });
      return;
    }
    if (!I.particelle.size) A.invia({ tipo: "id_avviso", testo: "Particelle non ancora caricate in questa zona." });
  }
  let sopra = null;
  function passa(e) {
    if (!I.attiva) return;
    const m = mappa(), f = m.queryRenderedFeatures(e.point, { layers: ["id-particelle-fill"] })[0];
    const rif = f ? f.properties.rif : null;
    if (rif === sopra) return;
    if (sopra) m.setFeatureState({ source: "id-particelle", id: sopra }, { sopra: false });
    sopra = rif;
    if (rif) m.setFeatureState({ source: "id-particelle", id: rif }, { sopra: true });
    m.getCanvas().style.cursor = rif ? "pointer" : "";
  }
  // Maiuscolo + trascinamento: rettangolo di scelta
  function giu(e) {
    if (!I.attiva || !e.originalEvent.shiftKey || e.originalEvent.button !== 0) return;
    const m = mappa();
    e.preventDefault();
    m.dragPan.disable();
    I.inizio = e.point;
    I.box = document.createElement("div");
    I.box.className = "id-rettangolo";
    m.getCanvasContainer().appendChild(I.box);
  }
  function muovi(e) {
    if (!I.box) return;
    const a = I.inizio, b = e.point;
    Object.assign(I.box.style, { left: `${Math.min(a.x, b.x)}px`, top: `${Math.min(a.y, b.y)}px`,
      width: `${Math.abs(a.x - b.x)}px`, height: `${Math.abs(a.y - b.y)}px` });
  }
  function su(e) {
    if (!I.box) return;
    const m = mappa(), a = I.inizio, b = e.point;
    I.box.remove(); I.box = null; I.inizio = null;
    m.dragPan.enable();
    if (Math.abs(a.x - b.x) < 4 && Math.abs(a.y - b.y) < 4) return;
    const tocca = m.queryRenderedFeatures([[Math.min(a.x, b.x), Math.min(a.y, b.y)], [Math.max(a.x, b.x), Math.max(a.y, b.y)]],
      { layers: ["id-particelle-fill"] });
    const rif = [...new Set(tocca.map((f) => f.properties.rif))].filter((r) => I.particelle.has(r));
    if (rif.length) A.invia({ tipo: "id_rettangolo", particelle: rif.map(datiParticella) });
  }
  function spostata() {
    if (!I.attiva) return;
    const m = mappa(), c = m.getCenter();
    A.invia({ tipo: "id_vista", lat: c.lat, lon: c.lng, zoom: Math.round(m.getZoom() * 10) / 10 });
    corpiNellaVista();
  }
  function ascolta() {
    if (I.ascolto) return;
    I.ascolto = true;
    const m = mappa();
    m.on("click", clic);
    m.on("mousemove", passa);
    m.on("mousedown", giu);
    m.on("mousemove", muovi);
    m.on("mouseup", su);
    m.on("moveend", spostata);
  }

  function messaggio(d) {
    switch (d.tipo) {
      case "identifica": attiva(d); return true;
      case "id_particelle": particelle(d); return true;
      case "id_stati": I.stati = { ...(d.stati || {}) }; applicaStati(); return true;
      case "id_punto": punto(d.lat, d.lon); return true;
      case "id_vai_comune": vaiComune(d.nome); return true;
      case "id_catasto": catasto(d); return true;
      case "id_vola": vola(d); return true;
      default: return false;
    }
  }
  window.AURA_IDENTIFICA = { messaggio, info: () => ({ attiva: I.attiva, particelle: I.particelle.size, corpi: I.corpi.size,
    stati: { ...I.stati }, punto: I.marker ? I.marker.getLngLat() : null }) };
})();
