"use strict";
// Mappa del Patrimonio di AURA (01/12/2026): pagina statica mostrata dall'app Flutter in un iframe della stessa origine
// (lib/ui/patrimonio/mappa_page.dart), con una policy di sicurezza propria (location /mappa3d/ di frontend/nginx.conf).
//
// Ripresa dalla pagina «Modelli 3D» di EuGEnio (https://github.com/statocritico/eugenio, fase5-sito/sito: ortofoto.js,
// edificio3d.js, confini_gl.js; versione del sito 20261130b) – EuGEnio © 2026 Paolo Bianco – Stato Critico –
// https://eugenio.statocritico.it, AGPL-3.0, stesso autore di AURA. Parti riprese e adattate:
//  - ortofoto.js: avviso sulla mappa fuori dagli zoom della fonte, attribuzione sempre visibile con la citazione e
//    l'anno vero dell'ortofoto AGEA; qui le tessere AGEA 2022-2024 si chiedono dal browser al Geoportale AGEA
//    (tessere già pronte, CORS aperto) e gli anni si sovrappongono (il più recente sopra: dove un anno non ha volato
//    il servizio dà una tessera trasparente), come il proxy di EuGEnio compone le tessere;
//  - edificio3d.js: corpi estrusi dagli archivi PMTiles di EuGEnio (`<sito>/edifici3d/archivi.json`, sorgente vettoriale
//    «corpi» con la proprietà `altezza`), viste dall'alto / 3D / isometrica (comandi3d, vistaNominata) e tastiera
//    (tastiera3d), passaggio 2D ↔ 3D (esci3d);
//  - confini_gl.js (copiato senza modifiche): confini di regioni, province e comuni (ISTAT) sopra la foto;
//  - simboli delle sedi con le convenzioni di EuGEnio (fv_cer.js, patrimonio.js): edifici cerchi azzurri, ad anello da
//    vicino; terreni rombi verdi; raggruppamenti quadrati viola; dismesse in grigio.
//
// Protocollo con l'app (postMessage, solo stessa origine e solo con la finestra madre):
//  app → pagina  { tipo: "configura", config, tessere, prova, livelli, tema }   config = GET /mappa/config
//                { tipo: "sedi", sedi, inquadra }                                sedi = GET /mappa/sedi (filtrate)
//                { tipo: "livelli", livelli }   { tipo: "modo", modo: "2d"|"3d" }   { tipo: "romagna" }   { tipo: "inquadra" }
//  pagina → app  { tipo: "pronto" } (script caricato: l'app manda «configura» e le sedi; i messaggi arrivati prima che
//                la mappa sia pronta aspettano in coda)  { tipo: "caricata" } (mappa disegnata)
//                { tipo: "stato", zoom, modo, avvisi: [testo] }  { tipo: "sede", id } (clic su una sede: l'app apre la scheda)
(function () {
  const $ = (id) => document.getElementById(id);
  const ml = window.maplibregl;
  const C = window.EUGENIO_CONFINI;
  const madre = window.parent !== window ? window.parent : null;
  const invia = (m) => { if (madre) madre.postMessage(m, location.origin); };

  // colori e forme di EuGEnio (fase5-sito/sito/fv_cer.js: COLORE_EDIFICI, COLORI_TERRENI)
  const BORDO = "#1a1a1a", GRIGIO = "#9a9a9a";
  const STILI = { edificio: ["cerchio", "#1e88e5"], terreno: ["rombo", "#2e9d4f"], raggruppamento: ["quadrato", "#8e24aa"], altro: ["triangolo", "#f08a00"] };
  const COLORE_EDIFICI = "#b9b2a8";          // corpi 3D del DB topografico (EuGEnio: --serie-6, grigio)
  // viste come in mappa3d.js / edificio3d.js di EuGEnio
  const VISTE = { alto: { pitch: 0, bearing: 0 }, "3d": { pitch: 55, bearing: -20 }, iso: { pitch: 60, bearing: -45 } };
  const ZOOM_3D = 15;                        // da qui gli edifici 3D (i PMTiles dei corpi partono dallo zoom 13)
  // anno del volo AGEA per regione (EuGEnio, fase10-edifici3d/ortofoto/italia.toml: ogni anno un terzo d'Italia)
  const ANNO_REGIONE = { "01": 2024, "02": 2024, "03": 2024, "05": 2024, "14": 2024, "18": 2024,
    "04": 2023, "06": 2023, "08": 2023, "10": 2023, "12": 2023, "15": 2023, "17": 2023,
    "07": 2022, "09": 2022, "11": 2022, "13": 2022, "16": 2022, "19": 2022, "20": 2022 };

  const stato = { mappa: null, config: null, tessere: "", prova: "", livelli: {}, sedi: [], modo: "2d", pronta: false,
    coda: [], errori: {}, dalServer: new Set(), avvisi: {}, archivi: null, aggiunti: new Set(), annoVista: null, sedeSotto: false };
  const fonte = (id) => ((stato.config && stato.config.fonti) || []).find((f) => f.id === id) || null;
  const zoomDettaglio = () => (stato.config && stato.config.zoom_dettaglio) || 16;

  function h(tag, cls, t) { const e = document.createElement(tag); if (cls) e.className = cls; if (t !== undefined) e.textContent = t; return e; }

  // ------------------------------------------------------------------ messaggi dall'app
  window.addEventListener("message", (ev) => {
    if (ev.origin !== location.origin || !madre || ev.source !== madre) return;
    const d = ev.data;
    if (!d || typeof d !== "object") return;
    if (d.tipo === "configura") { configura(d); return; }
    if (!stato.pronta) { stato.coda.push(d); return; }
    esegui(d);
  });
  function esegui(d) {
    switch (d.tipo) {
      case "sedi": sedi(d.sedi || [], d.inquadra === true); break;
      case "livelli": livelli(d.livelli || {}); break;
      case "modo": modo(d.modo === "3d" ? "3d" : "2d"); break;
      case "romagna": romagna(true); break;
      case "inquadra": inquadra(); break;
      default: break;
    }
  }

  // ------------------------------------------------------------------ simboli delle sedi (immagini per MapLibre)
  const LATO = 28, PR = 2;                   // lato logico dei simboli (EuGEnio: 14 → 28 px tra zoom 8 e 17)
  function simbolo(forma, colore) {
    const n = LATO * PR, c = document.createElement("canvas"); c.width = n; c.height = n;
    const g = c.getContext("2d"), m = n / 2, sp = Math.max(1.5, n / 10);
    g.fillStyle = colore; g.strokeStyle = BORDO; g.lineWidth = sp; g.lineJoin = "round";
    g.beginPath();
    if (forma === "cerchio") g.arc(m, m, m - sp / 2, 0, 2 * Math.PI);
    else if (forma === "anello") { g.strokeStyle = colore; g.lineWidth = 3.5 * PR; g.arc(m, m, m - 2 * PR, 0, 2 * Math.PI); g.stroke(); return g.getImageData(0, 0, n, n); }
    else if (forma === "rombo") { const k = sp / 2; g.moveTo(m, k); g.lineTo(n - k, m); g.lineTo(m, n - k); g.lineTo(k, m); g.closePath(); }
    else if (forma === "quadrato") { const l = n * 0.8, o = (n - l) / 2, r = n / 8; g.roundRect ? g.roundRect(o, o, l, l, r) : g.rect(o, o, l, l); }
    else { g.moveTo(m, sp); g.lineTo(n - sp, n - sp); g.lineTo(sp, n - sp); g.closePath(); }
    g.fill(); g.stroke();
    return g.getImageData(0, 0, n, n);
  }
  function aggiungiSimboli(m) {
    for (const [tipo, [forma, colore]] of Object.entries(STILI)) {
      for (const dism of [false, true]) {
        const col = dism ? GRIGIO : colore;
        m.addImage(`sede-${tipo}${dism ? "-dismessa" : ""}`, simbolo(forma, col), { pixelRatio: PR });
        if (forma === "cerchio") m.addImage(`sede-${tipo}${dism ? "-dismessa" : ""}-vicino`, simbolo("anello", col), { pixelRatio: PR });
      }
    }
  }
  const tipoDi = (s) => (STILI[String(s.tipo || "").toLowerCase()] ? String(s.tipo).toLowerCase() : "altro");
  const dismessa = (s) => s.dismessa === true || s.dismesso === true;
  const numero = (v) => (typeof v === "number" ? v : Number(String(v ?? "").replace(",", ".")));

  // ------------------------------------------------------------------ configurazione e mappa
  function configura(d) {
    if (stato.mappa) { livelli(d.livelli || stato.livelli); return; }
    stato.config = d.config || {};
    stato.tessere = String(d.tessere || "");
    stato.prova = String(d.prova || "");
    stato.livelli = { ...(d.livelli || {}) };
    if (d.tema === "scuro") document.documentElement.dataset.theme = "dark";
    if (!ml) { avviso("La libreria della mappa (MapLibre GL) non si è caricata."); return; }
    crea();
  }

  // indirizzo delle tessere: dal browser (fonte diretta) o dal proxy dell'API di AURA (ripiego, sempre per il catasto)
  function urlTessere(f, anno) {
    const diretta = f.diretta && !stato.dalServer.has(f.id);
    if (diretta) return String(f.diretta.url).replace("{anno}", anno || "");
    return `${stato.tessere}/${f.id}/{z}/{x}/{y}.png${anno ? `?anno=${anno}` : ""}`;
  }
  const idOrtofoto = (anno) => (anno ? `ortofoto-${anno}` : "ortofoto");
  function anniOrtofoto() { const f = fonte("ortofoto"); return f && Array.isArray(f.anni) && f.anni.length ? f.anni.slice() : [null]; }

  function stile() {
    const sources = {}, layers = [{ id: "sfondo", type: "background", paint: { "background-color": "#d9d6d0" } }];
    const raster = (id, f, anno) => {
      sources[id] = { type: "raster", tiles: [urlTessere(f, anno)], tileSize: 256, minzoom: f.zoom_min || 0, maxzoom: f.zoom_max || 19 };
      layers.push({ id, type: "raster", source: id, minzoom: f.sovrapposta ? f.zoom_min || 0 : 0,
        layout: { visibility: stato.livelli[f.id === "ortofoto" ? "ortofoto" : f.id] ? "visible" : "none" } });
    };
    if (fonte("mappa")) raster("mappa", fonte("mappa"));
    // ortofoto: l'anno più vecchio sotto, il più recente sopra (riempie i buchi degli altri)
    if (fonte("ortofoto")) for (const anno of anniOrtofoto().reverse()) raster(idOrtofoto(anno), fonte("ortofoto"), anno);
    for (const id of ["fabbricati", "catasto"]) if (fonte(id)) raster(id, fonte(id));
    sources.sedi = { type: "geojson", data: { type: "FeatureCollection", features: [] } };
    return { version: 8, sources, layers };
  }

  function crea() {
    const r = stato.config.riquadro;          // [[sud, ovest], [nord, est]]
    const b = Array.isArray(r) && r.length === 2 ? [[r[0][1], r[0][0]], [r[1][1], r[1][0]]] : [[11.40, 43.70], [12.85, 44.80]];
    const origine = (u) => { try { return new URL(u, location.href).origin; } catch { return location.origin; } };
    const m = new ml.Map({
      container: "mappa", bounds: b, fitBoundsOptions: { padding: 16 }, maxZoom: 20, minZoom: 4.5, maxPitch: 80,
      attributionControl: false, style: stile(),
      // (02/12/2026) comandi espliciti: rotella = zoom attorno al puntatore, trascinamento = spostamento, doppio clic e
      // tastiera; la rotazione (tasto destro o Ctrl + trascinamento, che inclina anche, come in EuGEnio) solo in 3D.
      // Prima l'opzione pitchWithRotate spenta toglieva l'inclinazione anche nella vista 3D.
      scrollZoom: true, dragPan: true, doubleClickZoom: true, keyboard: true, boxZoom: false, dragRotate: false,
      // tessere del proxy di AURA su un'altra origine (sviluppo): con il cookie di sessione
      transformRequest: (url) => (stato.tessere && url.startsWith(stato.tessere) && origine(stato.tessere) !== location.origin
        ? { url, credentials: "include" } : { url }),
    });
    stato.mappa = m;
    m.touchZoomRotate.disableRotation();
    m.addControl(new ml.NavigationControl({ showCompass: true, visualizePitch: true }), "top-right");
    m.addControl(new ml.ScaleControl({ unit: "metric" }), "bottom-left");
    if (window.pmtiles) { const p = new window.pmtiles.Protocol(); ml.addProtocol("pmtiles", p.tile); }
    m.on("load", async () => {
      aggiungiSimboli(m);
      const icona = ["step", ["zoom"], ["get", "icona"], zoomDettaglio(), ["get", "icona_vicino"]];
      m.addLayer({ id: "sedi", type: "symbol", source: "sedi", layout: {
        "icon-image": icona, "icon-size": ["interpolate", ["linear"], ["zoom"], 8, 0.5, 17, 1],
        "icon-allow-overlap": true, "icon-ignore-placement": true, "symbol-sort-key": ["get", "ordine"] } });
      if (C) {
        try { await C.aggiungi(m, { clic: false, prima: "sedi" }); stato.confini = true; } catch { /* confini non disponibili */ }
      }
      // confini_gl.js li alza sopra a tutto (C.alza): le sedi tornano sopra i confini
      m.moveLayer("sedi");
      livelli({});
      filtri();
      stato.pronta = true;
      stato.coda.splice(0).forEach(esegui);
      invia({ tipo: "caricata" });
      inviaStato();
      aggiornaAttribuzione();
    });
    // suggerimento al passaggio e clic sulla sede → scheda della sede nell'app
    const pop = new ml.Popup({ closeButton: false, closeOnClick: false, offset: 12, className: "popup-sede" });
    m.on("mousemove", "sedi", (e) => {
      const f = e.features && e.features[0];
      if (!f) return;
      m.getCanvas().style.cursor = "pointer";
      const p = f.properties, box = h("div");
      box.appendChild(h("b", null, [p.codice, p.denominazione].filter(Boolean).join(" – ")));
      const righe = [p.indirizzo, p.comune, p.dismessa ? "dismessa" : "", p.invertite ? "latitudine e longitudine scambiate nel database" : ""].filter(Boolean);
      for (const t of righe) { box.appendChild(h("br")); box.append(t); }
      box.appendChild(h("br")); box.appendChild(h("i", null, "clic: apri la scheda della sede"));
      pop.setLngLat(f.geometry.coordinates).setDOMContent(box).addTo(m);
    });
    m.on("mouseleave", "sedi", () => { m.getCanvas().style.cursor = ""; pop.remove(); });
    m.on("click", "sedi", (e) => {
      const f = e.features && e.features[0];
      if (f) invia({ tipo: "sede", id: Number(f.properties.id) });
    });
    // la mappa prende il fuoco quando il puntatore ci entra o la si tocca: tastiera (+, −, frecce) senza un clic in più
    const fuoco = () => { if (document.activeElement !== m.getCanvas()) m.getCanvas().focus({ preventScroll: true }); };
    m.getCanvas().addEventListener("pointerdown", fuoco);
    m.getContainer().addEventListener("mouseenter", fuoco);
    m.on("moveend", () => { inviaStato(); aggiornaAvviso(); aggiornaAttribuzione(); if (stato.modo === "3d") edifici3d(); });
    m.on("error", (e) => erroreTessera(e));
    document.addEventListener("keydown", tastiera3d);
    comandi3d(m);
  }

  // ------------------------------------------------------------------ confini amministrativi (confini_gl.js di EuGEnio)
  // Stesso disegno di EuGEnio, via via più sottili: regioni con l'alone (1,2 → 2,6 px), province da zoom 7 (0,8 → 1,8 px),
  // comuni tratteggiati da zoom 9 (0,5 → 1,2 px). Colori: EuGEnio usa --inchiostro, chiaro nel suo tema scuro; sopra
  // l'ortofoto le linee chiare con l'alone scuro si leggono (con l'inchiostro scuro del tema chiaro sparivano sulla foto),
  // sopra la sola mappa OpenStreetMap linee scure con l'alone chiaro.
  const STRATI_CONFINI = ["confini-comuni", "confini-comune-scelto", "confini-province", "confini-regioni-alone", "confini-regioni", "confini-regione-scelta"];
  function coloriConfini() {
    const m = stato.mappa;
    if (!m || !m.getLayer("confini-regioni")) return;
    const foto = stato.livelli.ortofoto !== false;
    const linea = foto ? "#ffffff" : "#1c1820", alone = foto ? "#1c1820" : "#ffffff";
    const imposta = (id, k, v) => { if (m.getLayer(id)) m.setPaintProperty(id, k, v); };
    imposta("confini-regioni", "line-color", linea);
    imposta("confini-regioni-alone", "line-color", alone);
    imposta("confini-regioni-alone", "line-opacity", foto ? 0.55 : 0.8);
    imposta("confini-province", "line-color", linea);
    imposta("confini-province", "line-opacity", foto ? 0.85 : 0.7);
    imposta("confini-comuni", "line-color", linea);
    imposta("confini-comuni", "line-opacity", foto ? 0.7 : 0.55);
  }

  // ------------------------------------------------------------------ sedi e livelli
  function sedi(elenco, inquadraDopo) {
    stato.sedi = elenco.filter((s) => Number.isFinite(numero(s.lat)) && Number.isFinite(numero(s.lon)));
    const features = stato.sedi.map((s) => {
      const t = tipoDi(s), d = dismessa(s), base = `sede-${t}${d ? "-dismessa" : ""}`;
      return { type: "Feature", geometry: { type: "Point", coordinates: [numero(s.lon), numero(s.lat)] },
        properties: { id: s.id, codice: s.codice || "", denominazione: s.denominazione || "", tipo: t, dismessa: d,
          invertite: s.invertite === true, indirizzo: s.indirizzo || "", comune: s.comune || "",
          icona: base, icona_vicino: STILI[t][0] === "cerchio" ? `${base}-vicino` : base, ordine: d ? 0 : 1 } };
    });
    const src = stato.mappa.getSource("sedi");
    if (src) src.setData({ type: "FeatureCollection", features });
    if (inquadraDopo) inquadra();
  }
  function visibili() {
    return stato.sedi.filter((s) => stato.livelli[tipoDi(s)] && (!dismessa(s) || stato.livelli.dismesse));
  }
  function filtri() {
    const m = stato.mappa;
    if (!m || !m.getLayer("sedi")) return;
    const tipi = Object.keys(STILI).filter((t) => stato.livelli[t]);
    const f = ["all", ["in", ["get", "tipo"], ["literal", tipi]]];
    if (!stato.livelli.dismesse) f.push(["!", ["get", "dismessa"]]);
    m.setFilter("sedi", f);
  }
  function livelli(l) {
    stato.livelli = { ...stato.livelli, ...l };
    const m = stato.mappa;
    if (!m) return;
    const vedi = (id, si) => { if (m.getLayer(id)) m.setLayoutProperty(id, "visibility", si ? "visible" : "none"); };
    vedi("mappa", stato.livelli.mappa);
    for (const anno of anniOrtofoto()) vedi(idOrtofoto(anno), stato.livelli.ortofoto);
    vedi("catasto", stato.livelli.catasto);
    vedi("fabbricati", stato.livelli.fabbricati);
    for (const id of STRATI_CONFINI) vedi(id, stato.livelli.confini !== false);
    coloriConfini();
    filtri();
    aggiornaAvviso();
    aggiornaAttribuzione();
  }
  function romagna(anima) {
    const r = stato.config.riquadro;
    if (!Array.isArray(r) || r.length !== 2) return;
    if (stato.modo === "3d") modo("2d", false);
    stato.mappa.fitBounds([[r[0][1], r[0][0]], [r[1][1], r[1][0]]], { padding: 16, duration: anima ? 700 : 0, pitch: 0, bearing: 0 });
  }
  function inquadra() {
    const v = visibili();
    if (!v.length) return;
    const m = stato.mappa;
    if (v.length === 1) { m.flyTo({ center: [numero(v[0].lon), numero(v[0].lat)], zoom: 16, duration: 800 }); return; }
    let w = 180, s = 90, e = -180, n = -90;
    for (const x of v) { const lo = numero(x.lon), la = numero(x.lat); w = Math.min(w, lo); e = Math.max(e, lo); s = Math.min(s, la); n = Math.max(n, la); }
    m.fitBounds([[w, s], [e, n]], { padding: 48, maxZoom: 17, duration: 800 });
  }

  // ------------------------------------------------------------------ stato verso l'app, avviso e attribuzione
  function avvisiTesto() { return Object.values(stato.avvisi).filter(Boolean); }
  function inviaStato() {
    const m = stato.mappa;
    if (m) invia({ tipo: "stato", zoom: Math.round(m.getZoom() * 10) / 10, modo: stato.modo, avvisi: avvisiTesto() });
  }
  // (da ortofoto.js di EuGEnio) avviso in alto a sinistra: fuori dagli zoom della fonte, dettagli catastali da lontano
  function avviso(t) { const a = $("avviso"); a.textContent = t || ""; a.hidden = !t; }
  function aggiornaAvviso() {
    const m = stato.mappa, f = fonte("ortofoto");
    if (!m) return;
    const z = m.getZoom(), righe = [];
    if (stato.livelli.ortofoto && f) {
      if (z < (f.zoom_min || 0) - 0.01) righe.push(`L'ortofoto si vede dallo zoom ${f.zoom_min}: avvicinati (ora ${z.toFixed(1)}).`);
      else if (z > (f.zoom_max || 19) + 0.5) righe.push(`Oltre lo zoom ${f.zoom_max} l'ortofoto AGEA non ha immagini più dettagliate: quella che vedi è ingrandita.`);
    }
    const dett = ["catasto", "fabbricati"].filter((id) => stato.livelli[id] && fonte(id) && z < (fonte(id).zoom_min || 0));
    if (dett.length) righe.push(`${dett.map((id) => fonte(id).nome).join(" e ")}: si vedono dallo zoom ${zoomDettaglio()} (ora ${z.toFixed(1)}): ingrandisci.`);
    if (stato.modo === "3d") {
      if (!stato.config.edifici3d) righe.push("Vista 3D senza edifici: archivio degli edifici 3D non configurato (PATRIMONIO_EDIFICI3D).");
      else if (z < ZOOM_3D - 0.01) righe.push(`Edifici 3D dallo zoom ${ZOOM_3D}: avvicinati (ora ${z.toFixed(1)}).`);
      else if (stato.archivi && !archiviNellaVista().length) righe.push("Qui EuGEnio non ha ancora gli edifici 3D: resta l'ortofoto inclinata.");
    }
    avviso(righe.join(" "));
  }
  // citazione AGEA con l'anno del volo della regione al centro (ortofoto.js di EuGEnio: X-Ortofoto-Anno)
  let giroAnno = 0;
  async function aggiornaAttribuzione() {
    const m = stato.mappa;
    if (!m) return;
    const mio = ++giroAnno;
    let anni = "2022-2024";
    if (C && C.regioneNelPunto) {
      const c = m.getCenter(), cod = await C.regioneNelPunto(c.lng, c.lat).catch(() => null);
      if (mio !== giroAnno) return;
      if (cod && ANNO_REGIONE[cod]) anni = String(ANNO_REGIONE[cod]);
    }
    const righe = [];
    const cita = (id) => { const f = fonte(id); if (f) righe.push(String(f.attribuzione || "").replace("{anni}", anni)); };
    if (stato.livelli.ortofoto) cita("ortofoto");
    if (stato.livelli.mappa) cita("mappa");
    if ((stato.livelli.catasto || stato.livelli.fabbricati) && m.getZoom() >= zoomDettaglio()) cita("catasto");
    if (stato.modo === "3d" && stato.aggiunti.size) {
      const att = new Set([...stato.aggiunti].map((k) => stato.archivi[k] && stato.archivi[k].attribuzione).filter(Boolean));
      righe.push(`Edifici 3D: ${[...att].join("; ")}, tramite EuGEnio – eugenio.statocritico.it`);
    }
    if (C) righe.push(C.ATTRIBUZIONE);
    righe.push("Mappa: MapLibre GL JS (BSD-3-Clause), codice ripreso da EuGEnio (AGPL-3.0)");
    $("attribuzione").textContent = righe.join(" · ");
  }

  // ------------------------------------------------------------------ tessere che non arrivano
  // come la pagina Flutter di prima: 3 errori di una fonte chiesta dal browser → si passa al proxy di AURA; 3 errori dal
  // proxy → si chiede al server cosa vede (/mappa/prova-tessere) e lo si scrive
  function idFonte(sourceId) { return /^ortofoto/.test(sourceId) ? "ortofoto" : sourceId; }
  function erroreTessera(e) {
    const sid = e && e.sourceId;
    if (!sid || !fonte(idFonte(sid))) return;
    const id = idFonte(sid), n = stato.errori[id] = (stato.errori[id] || 0) + 1;
    if (n < 3) return;
    stato.errori[id] = 0;
    const f = fonte(id);
    if (f.diretta && !stato.dalServer.has(id)) {
      stato.dalServer.add(id);
      const m = stato.mappa;
      const ids = id === "ortofoto" ? anniOrtofoto().map((a) => [idOrtofoto(a), a]) : [[id, null]];
      // sorgente rifatta (togli e rimetti, al fotogramma dopo): setTiles mentre le tessere vengono annullate fa
      // fallire il disegno raster di MapLibre 5.24 («reading 'bind'»)
      requestAnimationFrame(() => { for (const [s, anno] of ids) rifaiRaster(s, f, anno); });
      stato.avvisi[id] = `«${f.nome}»: le tessere non arrivano al browser, ora passano dal server di AURA.`;
      inviaStato();
    } else if (!stato.provaInCorso) provaServer(id);
  }
  function rifaiRaster(id, f, anno) {
    const m = stato.mappa, strati = m.getStyle().layers, i = strati.findIndex((l) => l.id === id);
    if (i < 0) return;
    const spec = { ...strati[i] }, prima = strati[i + 1] && strati[i + 1].id;
    m.removeLayer(id); m.removeSource(id);
    m.addSource(id, { type: "raster", tiles: [urlTessere(f, anno)], tileSize: 256, minzoom: f.zoom_min || 0, maxzoom: f.zoom_max || 19 });
    m.addLayer(spec, prima);
  }
  async function provaServer(id) {
    stato.provaInCorso = true;
    const f = fonte(id);
    let t;
    try {
      const r = await fetch(stato.prova, { credentials: "include" });
      if (!r.ok) throw new Error(`il server risponde ${r.status}`);
      const esito = ((await r.json()).fonti || {})[id];
      t = !esito || esito.ok ? `«${f.nome}»: alcune tessere non sono arrivate (il server raggiunge la fonte: riprova più tardi).`
        : `«${f.nome}» non disponibile: il server di AURA non raggiunge ${esito.indirizzo || "la fonte"} (${esito.motivo}). `
          + "Serve l'uscita verso Internet del contenitore api (o un server di tessere interno).";
    } catch (err) {
      t = `«${f.nome}» non disponibile: le tessere non arrivano né dal browser né dal server (${err}).`;
    }
    stato.avvisi[id] = t;
    stato.provaInCorso = false;
    inviaStato();
  }

  // ------------------------------------------------------------------ 2D ↔ 3D (edificio3d.js di EuGEnio)
  async function caricaArchivi() {
    if (stato.archivi) return stato.archivi;
    const base = stato.config.edifici3d;
    if (!base) { stato.archivi = []; return stato.archivi; }
    // stesso controllo di edificio3d.js (trovaArchivi): solo percorsi /edifici3d/… senza «..»
    const valida = (b) => typeof b === "string" && /^\/edifici3d\/[\w-]+(\/[\w-]+)*\/$/.test(b) && !b.includes("..");
    try {
      const r = await fetch(`${base}/edifici3d/archivi.json`, { credentials: "omit" });
      const d = r.ok ? await r.json() : {};
      stato.archivi = (Array.isArray(d.archivi) ? d.archivi : []).filter((a) => a && valida(a.base)
        && Array.isArray(a.riquadro) && a.riquadro.length === 4).slice(0, 150);
    } catch {
      stato.archivi = [];
      stato.avvisi.edifici3d = "Edifici 3D non disponibili: l'archivio di EuGEnio non risponde.";
      inviaStato();
    }
    return stato.archivi;
  }
  function archiviNellaVista() {
    const b = stato.mappa.getBounds(), w = b.getWest(), s = b.getSouth(), e = b.getEast(), n = b.getNorth();
    return (stato.archivi || []).map((a, k) => [a, k]).filter(([a]) => a.riquadro[0] < e && a.riquadro[2] > w && a.riquadro[1] < n && a.riquadro[3] > s);
  }
  // un sorgente PMTiles per archivio, aggiunto quando l'archivio entra nella vista (i corpi si leggono a richieste Range)
  async function edifici3d() {
    const m = stato.mappa;
    await caricaArchivi();
    if (stato.modo !== "3d" || m.getZoom() < ZOOM_3D - 2) { aggiornaAvviso(); return; }
    for (const [a, k] of archiviNellaVista()) {
      if (stato.aggiunti.has(k)) continue;
      stato.aggiunti.add(k);
      const id = `edifici3d-${k}`;
      m.addSource(id, { type: "vector", url: `pmtiles://${stato.config.edifici3d}${a.base}corpi.pmtiles`, attribution: a.attribuzione || "" });
      m.addLayer({ id, type: "fill-extrusion", source: id, "source-layer": "corpi", minzoom: ZOOM_3D - 1,
        paint: { "fill-extrusion-color": COLORE_EDIFICI, "fill-extrusion-height": ["+", ["get", "altezza"], 0], "fill-extrusion-base": 0,
          "fill-extrusion-opacity": ["interpolate", ["linear"], ["zoom"], ZOOM_3D - 1, 0, ZOOM_3D, 0.85] } }, "sedi");
    }
    aggiornaAvviso();
    aggiornaAttribuzione();
  }
  function modo(nuovo, anima = true) {
    const m = stato.mappa;
    if (!m || nuovo === stato.modo) return;
    stato.modo = nuovo;
    const tre = nuovo === "3d";
    for (const k of stato.aggiunti) { const id = `edifici3d-${k}`; if (m.getLayer(id)) m.setLayoutProperty(id, "visibility", tre ? "visible" : "none"); }
    if (tre) { m.dragRotate.enable(); m.touchPitch.enable(); m.touchZoomRotate.enableRotation(); }
    else { m.dragRotate.disable(); m.touchPitch.disable(); m.touchZoomRotate.disableRotation(); if (typeof m.setVerticalFieldOfView === "function") m.setVerticalFieldOfView(36.87); }
    $("comandi3d").hidden = !tre;
    document.body.classList.toggle("in3d", tre);
    if (anima) {
      if (tre) vistaNominata("3d");
      else m.easeTo({ pitch: 0, bearing: 0, roll: 0, duration: 600 });
    } else if (!tre) m.jumpTo({ pitch: 0, bearing: 0, roll: 0 });
    if (tre) edifici3d();
    aggiornaAvviso(); aggiornaAttribuzione(); inviaStato();
  }
  // viste come in mappa3d.js: dall'alto, 3D (inclinazione 55°, imbardata −20°), isometrica (60°, −45°, prospettiva quasi
  // nulla: MapLibre non ha la proiezione ortografica, si usa un campo visivo stretto)
  function vistaNominata(nome) {
    const m = stato.mappa;
    if (!m) return;
    const v = VISTE[nome] || VISTE["3d"];
    if (typeof m.setVerticalFieldOfView === "function") m.setVerticalFieldOfView(nome === "iso" ? 8 : 36.87);
    m.easeTo({ ...v, roll: 0, duration: 600 });
  }
  function comandi3d(m) {
    const comandi = $("comandi3d");
    const ruota = (d) => m.easeTo({ bearing: m.getBearing() + d, duration: 250 });
    const inclina = (d) => m.easeTo({ pitch: Math.max(0, Math.min(80, m.getPitch() + d)), duration: 250 });
    const rolla = (d) => { if (typeof m.setRoll === "function") m.setRoll((m.getRoll() || 0) + d); };
    const gruppi = [
      ["Zoom", [["−", "Rimpicciolisci", () => m.zoomOut()], ["+", "Ingrandisci", () => m.zoomIn()]]],
      ["Vista", [["Dall'alto", "Vista dall'alto (tasto 0)", () => vistaNominata("alto")], ["3D", "Vista 3D predefinita (tasto 3)", () => vistaNominata("3d")],
        ["Isometrica", "Vista isometrica: prospettiva quasi nulla, mappa vista a 30° sopra l'orizzonte (tasto I)", () => vistaNominata("iso")]]],
      ["Ruota", [["↺", "Ruota la mappa a sinistra", () => ruota(-15)], ["↻", "Ruota la mappa a destra", () => ruota(15)]]],
      ["Inclina", [["−", "Inclina di meno, verso la vista dall'alto", () => inclina(-10)], ["+", "Inclina di più", () => inclina(10)]]],
      ["Rollio", [["↺", "Rollio a sinistra", () => rolla(-15)], ["↻", "Rollio a destra", () => rolla(15)]]],
    ];
    for (const [nome, pulsanti] of gruppi) {
      const g = h("span", "mappa3d-gruppo"); g.setAttribute("role", "group"); g.setAttribute("aria-label", nome);
      g.appendChild(h("span", "mappa3d-nome", nome));
      for (const [t, titolo, fa] of pulsanti) {
        const b = h("button", null, t); b.type = "button"; b.title = titolo; b.setAttribute("aria-label", titolo); b.addEventListener("click", fa);
        g.appendChild(b);
      }
      comandi.appendChild(g);
    }
  }
  // tastiera come in mappa3d.js (solo nella vista 3D): frecce = spostamento, Ctrl+frecce = rotazione e inclinazione,
  // Ctrl+Maiuscolo+frecce = rollio, + e − = zoom, 0 = dall'alto, 3 = vista 3D, I = isometrica
  function tastiera3d(e) {
    const m = stato.mappa;
    if (stato.modo !== "3d" || !m || /^(INPUT|SELECT|TEXTAREA)$/.test((e.target && e.target.tagName) || "")) return;
    const frecce = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
    if (frecce[e.key]) {
      const [dx, dy] = frecce[e.key], ruota = e.ctrlKey || e.metaKey;
      if (ruota && e.shiftKey) { if (typeof m.setRoll === "function") m.setRoll((m.getRoll() || 0) + dx * 10); }
      else if (ruota) m.jumpTo({ bearing: m.getBearing() + dx * 10, pitch: Math.max(0, Math.min(80, m.getPitch() - dy * 5)) });
      else m.panBy([dx * 80, dy * 80], { duration: 0 });
    } else if (e.key === "+" || e.key === "=") m.zoomIn();
    else if (e.key === "-" || e.key === "_") m.zoomOut();
    else if (e.key === "0") vistaNominata("alto");
    else if (e.key === "3") vistaNominata("3d");
    else if (e.key === "i" || e.key === "I") vistaNominata("iso");
    else return;
    e.preventDefault();
  }

  window.AURA_MAPPA = { stato };          // per le prove nel browser (come EUGENIO_ORTOFOTO in ortofoto.js)
  invia({ tipo: "pronto" });
})();
