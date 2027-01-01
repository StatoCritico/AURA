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
//    vicino; terreni rombi verdi; dismesse in grigio (niente raggruppamenti: entità di area senza luogo);
//    in costruzione (26/12/2026) con il colore del tipo e il bordo arancione tratteggiato, livello «costruzione» (acceso se
//    l'app non lo indica);
// Aggiunte di AURA (01/12/2026):
//  - categoria della sede (sedi.categoria): ospedali più grandi del 25% e più chiari, distretto come sono, territorio
//    (e supporto, terreni, senza categoria) più piccoli del 25% e più scuri;
//  - etichette delle sedi: nomi interi e codici NXXX fino al livello scelto nell'app (nessuno / ospedali / distretto /
//    territorio = tutte), con le glifi Noto Sans in glyphs/ (SIL OFL 1.1, da protomaps/basemaps-assets);
//  - nomi dei comuni (dati/comuni_nomi.json, deploy/manutenzione/genera_nomi_comuni.py): da lontano quelli sopra i
//    10.000 abitanti, dallo zoom ZOOM_COMUNI_TUTTI tutti;
//  - contorni delle sedi da vicino (dallo zoom ZOOM_CONTORNI) con un retino del colore della sede (velatura uniforme
//    semitrasparente, OPACITA_RETINO): particelle catastali
//    (WFS AdE, dal server: GET /mappa/contorni) e, per gli edifici dove EuGEnio ha gli archivi 3D (DBTR), i corpi di
//    fabbrica di quelle particelle (foglio e numero dei corpi); senza archivio il retino copre la particella.
// Aggiunte dell'11/12/2026 (la vista «3D Tiles» di Google tramite Cesium ion è stata tolta il 17/12/2026):
//  - «vai» a una sede (elenco degli edifici di Manutenzione ed Energia): volo sulla sede, nella vista scelta, con un anello
//    sulla sede scelta.
// Aggiunta del 31/12/2026: segno viola sulle sedi con modelli BIM (`modelli_bim`, solo per chi vede il BIM) e livello «solo_bim».
//
// Protocollo con l'app (postMessage, solo stessa origine e solo con la finestra madre):
//  app → pagina  { tipo: "configura", config, tessere, prova, contorni, livelli, etichette, tema }
//                                                     config = GET /mappa/config, contorni = indirizzo di GET /mappa/contorni
//                { tipo: "sedi", sedi, inquadra }                                sedi = GET /mappa/sedi (filtrate)
//                                                     con `stato` (rosso|giallo|verde|grigio) e `stato_testo` facoltativi:
//                                                     alone sotto al simbolo e riga del riquadro (Manutenzione, 23/12/2026)
//                { tipo: "etichette", nomi, codici }  livello fino a cui scrivere nomi e codici: 0 nessuno, 1 ospedali,
//                                                     2 distretto (con gli ospedali), 3 territorio (tutte)
//                { tipo: "livelli", livelli }   { tipo: "modo", modo: "2d"|"3d"|"modello" }   { tipo: "territorio" }   { tipo: "inquadra" }
//                { tipo: "vai", id, zoom }           vola sulla sede id (zoom predefinito 17,5) e la segna con un anello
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
  const COLORE_BIM = "#6a1b9a";   // segno delle sedi con modelli BIM (lo stesso della legenda in mappa_page.dart)
  const COLORI_STATO = { rosso: "#c62828", giallo: "#f9a825", verde: "#2e7d32", grigio: "#9e9e9e" };   // scadenze (Manutenzione)
  const BORDO = "#1a1a1a", GRIGIO = "#9a9a9a", CANTIERE = "#ff6d00";
  const STILI = { edificio: ["cerchio", "#1e88e5"], terreno: ["rombo", "#2e9d4f"], altro: ["triangolo", "#f08a00"] };
  const COLORE_EDIFICI = "#b9b2a8";          // corpi 3D del DB topografico (EuGEnio: --serie-6, grigio)
  // viste come in mappa3d.js / edificio3d.js di EuGEnio
  const VISTE = { alto: { pitch: 0, bearing: 0 }, "3d": { pitch: 55, bearing: -20 }, iso: { pitch: 60, bearing: -45 } };
  const ZOOM_3D = 15;                        // da qui gli edifici 3D (i PMTiles dei corpi partono dallo zoom 13)
  const OPACITA_RETINO = 0.35;               // velatura uniforme del colore della sede sui contorni (1/12/2026: niente righe)
  const ZOOM_CONTORNI = 15;                  // da qui i contorni delle sedi (a 15 un ospedale è largo qualche centinaio di px)
  // (17/12/2026) rotella più veloce di quella di serie di MapLibre (1/450): uno scatto ≈ 0,4 livelli di zoom, così con
  // due-tre giri si passa dal territorio dell'ente (zoom 9) al singolo edificio (zoom 18-19). Prima versione 1/130 e 1/50,
  // giudicata un po' troppo veloce dall'utente: ridotta del 20% (17/12 pomeriggio)
  const ROTELLA = 1 / 162.5, TOUCHPAD = 1 / 62.5;
  const ZOOM_PARTICELLA_MAX = 19.5;          // doppio clic: inquadratura della particella, mai più vicino di così
  // (21/12/2026) doppio clic a zoom sovracomunale (sotto 11: si vedono più comuni): va all'ospedale più vicino, non alla
  // sede piccola più vicina; da 11 in su la sede più vicina di qualunque categoria, come prima
  const ZOOM_SOVRACOMUNALE = 11;
  const ZOOM_COMUNI = 7, ZOOM_COMUNI_TUTTI = 11, SOGLIA_COMUNI = 10000;
  // categorie (sedi.categoria) → livello delle etichette, scala del simbolo e schiarita (+) o scurita (−) del colore
  const CATEGORIE = { 1: { nome: "ospedale", scala: 1.25, luce: 0.38 }, 2: { nome: "distretto", scala: 1, luce: 0 },
    3: { nome: "territorio", scala: 0.75, luce: -0.32 } };
  const livelloCategoria = (s) => { const c = String(s.categoria || "").trim().toLowerCase();
    return c.startsWith("ospedal") ? 1 : c.startsWith("distrett") ? 2 : 3; };
  // schiarisce (f > 0, verso il bianco) o scurisce (f < 0, verso il nero) un colore #rrggbb
  function tono(col, f) {
    const n = parseInt(col.slice(1), 16), c = [n >> 16, (n >> 8) & 255, n & 255]
      .map((v) => Math.round(f >= 0 ? v + (255 - v) * f : v * (1 + f)));
    return `#${c.map((v) => v.toString(16).padStart(2, "0")).join("")}`;
  }
  // anno del volo AGEA per regione (EuGEnio, fase10-edifici3d/ortofoto/italia.toml: ogni anno un terzo d'Italia)
  const ANNO_REGIONE = { "01": 2024, "02": 2024, "03": 2024, "05": 2024, "14": 2024, "18": 2024,
    "04": 2023, "06": 2023, "08": 2023, "10": 2023, "12": 2023, "15": 2023, "17": 2023,
    "07": 2022, "09": 2022, "11": 2022, "13": 2022, "16": 2022, "19": 2022, "20": 2022 };

  const stato = { mappa: null, config: null, tessere: "", prova: "", livelli: {}, sedi: [], modo: "2d", pronta: false,
    coda: [], errori: {}, dalServer: new Set(), avvisi: {}, archivi: null, aggiunti: new Set(), annoVista: null, sedeSotto: false,
    etichette: { nomi: 1, codici: 2 }, urlContorni: "", contorni: new Map(), contorniInCorso: new Set(), contorniErrori: new Map(),
    corpi: new Set(), caricamentoContorni: false, senzaCorpi: new Set(), corpiVerificati: new Set(), scelta: null };
  // (18/12/2026) «modello»: come il 3D, e da vicino i corpi disegnati con three.js con tetti e finestre (aura_modello.js)
  const MODI = ["2d", "3d", "modello"];
  const inclinata = () => stato.modo !== "2d";
  const estrusa = () => stato.modo !== "2d";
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
      case "modo": modo(MODI.includes(d.modo) ? d.modo : "2d"); break;
      case "vai": vai(d); break;
      case "territorio": territorio(true); break;
      case "etichette": etichette(d); break;
      case "inquadra": inquadra(); break;
      // (18/12/2026) contorno appena ricalcolato di una sede (Identifica, dopo la conferma)
      case "contorno": if (d.contorno) { stato.contorni.set(Number(d.id), d.contorno); stato.contorniErrori.delete(Number(d.id)); disegnaContorni(); } break;
      // (18/12/2026) modalità Identifica (aura_identifica.js)
      // (23/12/2026) impianti di produzione di Energia (aura_impianti.js)
      default: if (!(window.AURA_IMPIANTI && window.AURA_IMPIANTI.messaggio(d)) && window.AURA_IDENTIFICA) window.AURA_IDENTIFICA.messaggio(d); break;
    }
  }

  // ------------------------------------------------------------------ simboli delle sedi (immagini per MapLibre)
  const LATO = 28, PR = 2;                   // lato logico dei simboli (EuGEnio: 14 → 28 px tra zoom 8 e 17)
  function simbolo(forma, colore, cantiere) {
    const n = LATO * PR, c = document.createElement("canvas"); c.width = n; c.height = n;
    const g = c.getContext("2d"), m = n / 2, sp = Math.max(1.5, n / 10);
    g.fillStyle = colore; g.strokeStyle = BORDO; g.lineWidth = sp; g.lineJoin = "round";
    g.beginPath();
    if (forma === "cerchio") g.arc(m, m, m - sp / 2, 0, 2 * Math.PI);
    else if (forma === "anello") { g.strokeStyle = colore; g.lineWidth = 3.5 * PR; g.arc(m, m, m - 2 * PR, 0, 2 * Math.PI); g.stroke(); if (cantiere) bordoCantiere(g, n); return g.getImageData(0, 0, n, n); }
    else if (forma === "rombo") { const k = sp / 2; g.moveTo(m, k); g.lineTo(n - k, m); g.lineTo(m, n - k); g.lineTo(k, m); g.closePath(); }
    else if (forma === "quadrato") { const l = n * 0.8, o = (n - l) / 2, r = n / 8; g.roundRect ? g.roundRect(o, o, l, l, r) : g.rect(o, o, l, l); }
    else { g.moveTo(m, sp); g.lineTo(n - sp, n - sp); g.lineTo(sp, n - sp); g.closePath(); }
    g.fill(); g.stroke();
    if (cantiere) bordoCantiere(g, n);
    return g.getImageData(0, 0, n, n);
  }
  // bordo tratteggiato arancione sopra quello del simbolo (il tracciato è quello appena disegnato)
  function bordoCantiere(g, n) {
    g.strokeStyle = CANTIERE; g.lineWidth = Math.max(g.lineWidth, n / 7); g.setLineDash([n / 6, n / 9]); g.stroke(); g.setLineDash([]);
  }
  // un'immagine per tipo, categoria e condizione: in uso, dismessa, in costruzione (la grandezza la dà icon-size con la scala
  // della categoria)
  const nomeSimbolo = (tipo, cat, cond) => `sede-${tipo}-${cat}${cond ? `-${cond}` : ""}`;
  function aggiungiSimboli(m) {
    for (const [tipo, [forma, colore]] of Object.entries(STILI)) {
      for (const cat of [1, 2, 3]) {
        for (const cond of ["", "dismessa", "cantiere"]) {
          const col = tono(cond === "dismessa" ? GRIGIO : colore, CATEGORIE[cat].luce), nome = nomeSimbolo(tipo, cat, cond);
          m.addImage(nome, simbolo(forma, col, cond === "cantiere"), { pixelRatio: PR });
          if (forma === "cerchio") m.addImage(`${nome}-vicino`, simbolo("anello", col, cond === "cantiere"), { pixelRatio: PR });
        }
      }
    }
  }
  // (31/12/2026) segno delle sedi con modelli BIM: un cubo bianco su fondo viola, in alto a destra del simbolo
  function segnoBim() {
    const n = 18 * PR, c = document.createElement("canvas"); c.width = n; c.height = n;
    const g = c.getContext("2d"), m = n / 2, r = n * 0.3, x = r * 0.866;
    g.fillStyle = COLORE_BIM; g.strokeStyle = "#ffffff"; g.lineWidth = 1.5 * PR; g.lineJoin = "round";
    g.beginPath(); g.arc(m, m, m - PR, 0, 2 * Math.PI); g.fill(); g.stroke();
    g.beginPath(); g.moveTo(m, m - r); g.lineTo(m + x, m - r / 2); g.lineTo(m + x, m + r / 2); g.lineTo(m, m + r); g.lineTo(m - x, m + r / 2);
    g.lineTo(m - x, m - r / 2); g.closePath(); g.moveTo(m - x, m - r / 2); g.lineTo(m, m); g.lineTo(m + x, m - r / 2); g.moveTo(m, m); g.lineTo(m, m + r);
    g.stroke();
    return g.getImageData(0, 0, n, n);
  }
  const tipoDi = (s) => (STILI[String(s.tipo || "").toLowerCase()] ? String(s.tipo).toLowerCase() : "altro");
  const dismessa = (s) => s.dismessa === true || s.dismesso === true;
  const inCostruzione = (s) => s.in_costruzione === true;
  const modelliBim = (s) => Math.max(0, Number(s.modelli_bim) || 0);   // c'è solo per chi vede il BIM
  const numero = (v) => (typeof v === "number" ? v : Number(String(v ?? "").replace(",", ".")));

  // ------------------------------------------------------------------ configurazione e mappa
  function configura(d) {
    if (stato.mappa) { livelli(d.livelli || stato.livelli); return; }
    stato.config = d.config || {};
    stato.tessere = String(d.tessere || "");
    stato.prova = String(d.prova || "");
    stato.urlContorni = String(d.contorni || "");
    stato.livelli = { ...(d.livelli || {}) };
    if (d.etichette) stato.etichette = { ...stato.etichette, ...d.etichette };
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
    sources.contorni = { type: "geojson", data: { type: "FeatureCollection", features: [] } };
    sources["comuni-nomi"] = { type: "geojson", data: { type: "FeatureCollection", features: [] } };
    sources.scelta = { type: "geojson", data: { type: "FeatureCollection", features: [] } };
    // glifi delle etichette serviti dalla pagina stessa (CSP: niente font esterni)
    const base = location.href.replace(/[?#].*$/, "").replace(/[^/]*$/, "");
    return { version: 8, glyphs: `${base}glyphs/{fontstack}/{range}.pbf`, sources, layers };
  }

  function crea() {
    const r = stato.config.riquadro;          // [[sud, ovest], [nord, est]]
    const b = Array.isArray(r) && r.length === 2 ? [[r[0][1], r[0][0]], [r[1][1], r[1][0]]] : [[6.6, 36.6], [18.6, 47.1]];
    const origine = (u) => { try { return new URL(u, location.href).origin; } catch { return location.origin; } };
    const m = new ml.Map({
      container: "mappa", bounds: b, fitBoundsOptions: { padding: 16 }, maxZoom: 20, minZoom: 4.5, maxPitch: 80,
      attributionControl: false, style: stile(),
      // (02/12/2026) comandi espliciti: rotella = zoom attorno al puntatore, trascinamento = spostamento, doppio clic e
      // tastiera; la rotazione (tasto destro o Ctrl + trascinamento, che inclina anche, come in EuGEnio) solo in 3D.
      // Prima l'opzione pitchWithRotate spenta toglieva l'inclinazione anche nella vista 3D.
      // (17/12/2026) doppio clic = inquadra la particella catastale della sede più vicina (zoomParticella), non +1 di zoom;
      // Maiusc + doppio clic allontana
      scrollZoom: true, dragPan: true, doubleClickZoom: false, keyboard: true, boxZoom: false, dragRotate: false,
      // tessere del proxy di AURA su un'altra origine (sviluppo): con il cookie di sessione
      transformRequest: (url) => (stato.tessere && url.startsWith(stato.tessere) && origine(stato.tessere) !== location.origin
        ? { url, credentials: "include" } : { url }),
    });
    stato.mappa = m;
    m.touchZoomRotate.disableRotation();
    m.scrollZoom.setWheelZoomRate(ROTELLA);
    m.scrollZoom.setZoomRate(TOUCHPAD);
    m.addControl(new ml.NavigationControl({ showCompass: true, visualizePitch: true }), "top-right");
    m.addControl(new ml.ScaleControl({ unit: "metric" }), "bottom-left");
    if (window.pmtiles) { const p = new window.pmtiles.Protocol(); ml.addProtocol("pmtiles", p.tile); }
    m.on("load", async () => {
      aggiungiSimboli(m);
      const icona = ["step", ["zoom"], ["get", "icona"], zoomDettaglio(), ["get", "icona_vicino"]];
      // contorni delle sedi (particelle), sotto ai confini; i corpi degli edifici si aggiungono tra retino e bordo
      const colore = ["match", ["get", "tipo"], ...Object.entries(STILI).flatMap(([t, [, c]]) => [t, c]), GRIGIO];
      m.addLayer({ id: "contorni-retino", type: "fill", source: "contorni", minzoom: ZOOM_CONTORNI - 0.5,
        filter: ["==", ["get", "retino"], true],
        paint: { "fill-color": colore, "fill-antialias": false,
          "fill-opacity": ["interpolate", ["linear"], ["zoom"], ZOOM_CONTORNI - 0.5, 0, ZOOM_CONTORNI, OPACITA_RETINO] } });
      // bordo pieno dove c'è il retino; tratteggiato per la particella di un edificio di cui si vedono i corpi
      const bordo = (id, retino, extra) => m.addLayer({ id, type: "line", source: "contorni", minzoom: ZOOM_CONTORNI - 0.5,
        filter: ["==", ["get", "retino"], retino],
        paint: { "line-color": colore, "line-width": ["interpolate", ["linear"], ["zoom"], ZOOM_CONTORNI, 1.5, 19, 3],
          "line-opacity": ["interpolate", ["linear"], ["zoom"], ZOOM_CONTORNI - 0.5, 0, ZOOM_CONTORNI, 1], ...extra } });
      bordo("contorni-lotto", false, { "line-dasharray": [3, 2] });
      bordo("contorni-bordo", true, {});
      // nomi dei comuni: da lontano i più popolosi, da vicino tutti (due strati: il filtro non dipende dallo zoom)
      const testoComune = { "text-field": ["get", "nome"], "text-font": ["NotoSansRegular"], "text-letter-spacing": 0.04,
        "text-max-width": 9, "symbol-sort-key": ["-", 0, ["get", "ab"]], "text-padding": 4 };
      m.addLayer({ id: "comuni-nomi-grandi", type: "symbol", source: "comuni-nomi", minzoom: ZOOM_COMUNI,
        filter: [">=", ["get", "ab"], SOGLIA_COMUNI], layout: { ...testoComune,
          "text-size": ["interpolate", ["linear"], ["zoom"], ZOOM_COMUNI, ["case", [">=", ["get", "ab"], 100000], 13, 10.5],
            12, ["case", [">=", ["get", "ab"], 100000], 17, 14]] } });
      m.addLayer({ id: "comuni-nomi-piccoli", type: "symbol", source: "comuni-nomi", minzoom: ZOOM_COMUNI_TUTTI,
        filter: ["<", ["get", "ab"], SOGLIA_COMUNI], layout: { ...testoComune,
          "text-size": ["interpolate", ["linear"], ["zoom"], ZOOM_COMUNI_TUTTI, 10.5, 15, 13] } });
      // anello sulla sede scelta nell'elenco (Manutenzione, Energia): sotto al simbolo
      m.addLayer({ id: "scelta", type: "circle", source: "scelta", paint: {
        "circle-radius": ["interpolate", ["linear"], ["zoom"], 8, 11, 17, 22], "circle-color": "rgba(0,0,0,0)",
        "circle-stroke-color": "#ff3d00", "circle-stroke-width": 4, "circle-pitch-alignment": "map" } });
      // (23/12/2026) Manutenzione: alone del colore dello stato delle scadenze sotto al simbolo; senza `stato` non si vede
      m.addLayer({ id: "sedi-stato", type: "circle", source: "sedi", filter: ["!=", ["get", "stato"], ""], paint: {
        "circle-radius": ["interpolate", ["linear"], ["zoom"], 8, ["*", 11, ["get", "scala"]], 17, ["*", 21, ["get", "scala"]]],
        "circle-stroke-color": "#ffffff", "circle-stroke-width": 1, "circle-color": ["match", ["get", "stato"], ...Object.entries(COLORI_STATO).flat(), "rgba(0,0,0,0)"],
        "circle-opacity": 0.9, "circle-pitch-alignment": "map" } });
      m.addLayer({ id: "sedi", type: "symbol", source: "sedi", layout: {
        "icon-image": icona,
        "icon-size": ["interpolate", ["linear"], ["zoom"], 8, ["*", 0.5, ["get", "scala"]], 17, ["*", 1, ["get", "scala"]]],
        "icon-allow-overlap": true, "icon-ignore-placement": true, "symbol-sort-key": ["get", "ordine"] } });
      m.addImage("sede-bim", segnoBim(), { pixelRatio: PR });
      m.addLayer({ id: "sedi-bim", type: "symbol", source: "sedi", filter: [">", ["get", "bim"], 0], layout: { "icon-image": "sede-bim",
        "icon-size": ["interpolate", ["linear"], ["zoom"], 8, ["*", 0.6, ["get", "scala"]], 17, ["*", 1, ["get", "scala"]]],
        "icon-offset": [13, -13], "icon-allow-overlap": true, "icon-ignore-placement": true } });
      // etichette delle sedi (testo impostato da etichette()): gli ospedali hanno la precedenza sugli altri
      m.addLayer({ id: "sedi-etichette", type: "symbol", source: "sedi", layout: {
        "text-field": "", "text-font": ["NotoSansMedium"], "text-max-width": 14, "text-padding": 2,
        "text-size": ["interpolate", ["linear"], ["zoom"], 8, ["match", ["get", "livello"], 1, 12, 10.5], 16,
          ["match", ["get", "livello"], 1, 14, 12.5]],
        "text-variable-anchor": ["top", "bottom", "right", "left"], "text-radial-offset": ["*", 0.9, ["get", "scala"]],
        "text-justify": "auto", "symbol-sort-key": ["get", "livello"] },
        paint: { "text-color": "#1c1820", "text-halo-color": "#ffffff", "text-halo-width": 1.6, "text-halo-blur": 0.4 } });
      if (C) {
        try { await C.aggiungi(m, { clic: false, prima: "comuni-nomi-grandi" }); stato.confini = true; } catch { /* confini non disponibili */ }
      }
      // confini_gl.js li alza sopra a tutto (C.alza): nomi dei comuni e sedi tornano sopra i confini
      for (const id of ["comuni-nomi-grandi", "comuni-nomi-piccoli", "sedi", "sedi-bim", "sedi-etichette"]) m.moveLayer(id);
      m.moveLayer("sedi-stato", "sedi");
      m.moveLayer("scelta", "sedi");
      caricaNomiComuni();
      etichette({});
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
      const k = stato.contorni.get(Number(p.id)), part = k && k.particelle && k.particelle.length
        ? `particell${k.particelle.length > 1 ? "e" : "a"} ${k.particelle.slice(0, 4).map((x) => `${x.foglio}/${x.numero}`).join(", ")}`
          + `${k.particelle.length > 4 ? " …" : ""}${k.esito === "punto" ? " (quella del punto: nessuna in catasto qui)" : ""}` : "";
      const righe = [p.stato_testo, p.indirizzo, p.comune, p.categoria ? `categoria: ${p.categoria}` : "", p.dismessa ? "dismessa" : "",
        p.in_costruzione ? "in costruzione (fuori dalle rendicontazioni)" : "",
        p.bim > 0 ? (p.bim === 1 ? "un modello BIM" : `${p.bim} modelli BIM`) : "",
        p.invertite ? "latitudine e longitudine scambiate nel database" : "", m.getZoom() >= ZOOM_CONTORNI ? part : ""].filter(Boolean);
      for (const t of righe) { box.appendChild(h("br")); box.append(t); }
      box.appendChild(h("br")); box.appendChild(h("i", null, "clic: apri la scheda della sede"));
      pop.setLngLat(f.geometry.coordinates).setDOMContent(box).addTo(m);
    });
    m.on("mouseleave", "sedi", () => { m.getCanvas().style.cursor = ""; pop.remove(); });
    m.on("click", "sedi", (e) => {
      if (stato.identifica || stato.tegola) return;   // (18/12/2026) Identifica: il clic sceglie le particelle; tegola: il tetto
      const f = e.features && e.features[0];
      if (f) { stato.cliccata = true; apriScheda(Number(f.properties.id)); }
    });
    // clic sul retino di una sede (fuori dal simbolo): stessa scheda
    m.on("mouseenter", "contorni-retino", () => { m.getCanvas().style.cursor = "pointer"; });
    m.on("mouseleave", "contorni-retino", () => { m.getCanvas().style.cursor = ""; });
    m.on("click", "contorni-retino", (e) => {
      if (stato.identifica || stato.tegola) return;
      if (stato.cliccata) { stato.cliccata = false; return; }  // clic già preso dal simbolo
      const f = e.features && e.features[0];
      if (f) apriScheda(Number(f.properties.id));
    });
    m.on("click", () => { setTimeout(() => { stato.cliccata = false; }, 0); });
    m.on("dblclick", (e) => {
      e.preventDefault();
      clearTimeout(stato.clicInAttesa);     // il doppio clic su una sede non apre la scheda
      // il movimento parte dopo l'evento: dentro il gestore MapLibre lo fermerebbe subito (fine del gesto del mouse)
      const indietro = e.originalEvent && e.originalEvent.shiftKey, dove = { point: e.point, lngLat: e.lngLat };
      setTimeout(() => (indietro ? m.easeTo({ zoom: m.getZoom() - 1, around: dove.lngLat, duration: 300 }) : zoomParticella(dove)), 0);
    });
    // la mappa prende il fuoco quando il puntatore ci entra o la si tocca: tastiera (+, −, frecce) senza un clic in più
    const fuoco = () => { if (document.activeElement !== m.getCanvas()) m.getCanvas().focus({ preventScroll: true }); };
    m.getCanvas().addEventListener("pointerdown", fuoco);
    m.getContainer().addEventListener("mouseenter", fuoco);
    m.on("moveend", () => { inviaStato(); aggiornaAvviso(); aggiornaAttribuzione(); if (estrusa()) edifici3d(); contorniNellaVista();
      if (window.AURA_MODELLO) window.AURA_MODELLO.spostata(); });
    m.on("error", (e) => erroreTessera(e));
    m.on("idle", verificaCorpi);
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
    if (!m) return;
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
    for (const id of ["comuni-nomi-grandi", "comuni-nomi-piccoli"]) {
      imposta(id, "text-color", foto ? "#ffffff" : "#3a3440");
      imposta(id, "text-halo-color", foto ? "rgba(28,24,32,0.85)" : "rgba(255,255,255,0.9)");
      imposta(id, "text-halo-width", 1.4);
    }
  }

  // ------------------------------------------------------------------ sedi e livelli
  function sedi(elenco, inquadraDopo) {
    stato.sedi = elenco.filter((s) => Number.isFinite(numero(s.lat)) && Number.isFinite(numero(s.lon)));
    const features = stato.sedi.map((s) => {
      const t = tipoDi(s), d = dismessa(s), cat = livelloCategoria(s), base = nomeSimbolo(t, cat, d ? "dismessa" : inCostruzione(s) ? "cantiere" : "");
      return { type: "Feature", geometry: { type: "Point", coordinates: [numero(s.lon), numero(s.lat)] },
        properties: { id: s.id, codice: s.codice || "", denominazione: s.denominazione || "", tipo: t, dismessa: d, in_costruzione: inCostruzione(s),
          stato: s.stato || "", stato_testo: s.stato_testo || "", bim: modelliBim(s),
          invertite: s.invertite === true, indirizzo: s.indirizzo || "", comune: s.comune || "",
          livello: cat, categoria: CATEGORIE[cat].nome, scala: CATEGORIE[cat].scala,
          icona: base, icona_vicino: STILI[t][0] === "cerchio" ? `${base}-vicino` : base,
          // sopra gli ospedali, poi distretto e territorio; le dismesse sotto a tutte
          ordine: d ? 0 : 4 - cat } };
    });
    const src = stato.mappa.getSource("sedi");
    if (src) src.setData({ type: "FeatureCollection", features });
    disegnaContorni();
    if (inquadraDopo) inquadra();
    else contorniNellaVista();
  }
  function visibili() {
    return stato.sedi.filter((s) => stato.livelli[tipoDi(s)] && (!dismessa(s) || stato.livelli.dismesse)
      && (!inCostruzione(s) || stato.livelli.costruzione !== false) && (!stato.livelli.solo_bim || modelliBim(s) > 0));
  }
  function filtroSedi() {
    const tipi = Object.keys(STILI).filter((t) => stato.livelli[t]);
    const f = ["all", ["in", ["get", "tipo"], ["literal", tipi]]];
    if (!stato.livelli.dismesse) f.push(["!", ["get", "dismessa"]]);
    if (stato.livelli.costruzione === false) f.push(["!", ["get", "in_costruzione"]]);
    if (stato.livelli.solo_bim) f.push([">", ["get", "bim"], 0]);
    return f;
  }
  function filtri() {
    const m = stato.mappa;
    if (!m || !m.getLayer("sedi")) return;
    const f = filtroSedi();
    m.setFilter("sedi", f);
    if (m.getLayer("sedi-stato")) m.setFilter("sedi-stato", ["all", f, ["!=", ["get", "stato"], ""]]);
    if (m.getLayer("sedi-bim")) m.setFilter("sedi-bim", ["all", f, [">", ["get", "bim"], 0]]);
    m.setFilter("sedi-etichette", f);
    m.setFilter("contorni-retino", ["all", f, ["==", ["get", "retino"], true]]);
    m.setFilter("contorni-bordo", ["all", f, ["==", ["get", "retino"], true]]);
    m.setFilter("contorni-lotto", ["all", f, ["==", ["get", "retino"], false]]);
    filtriCorpi();
  }
  // testo delle etichette: nome intero fino al livello `nomi`, codice fino al livello `codici` (0 = nessuno)
  function etichette(d) {
    for (const k of ["nomi", "codici"]) if (d[k] !== undefined) stato.etichette[k] = Math.max(0, Math.min(3, Number(d[k]) || 0));
    const m = stato.mappa;
    if (!m || !m.getLayer("sedi-etichette")) return;
    const { nomi, codici } = stato.etichette;
    const nome = ["<=", ["get", "livello"], nomi], cod = ["<=", ["get", "livello"], codici];
    m.setLayoutProperty("sedi-etichette", "text-field", ["case",
      ["all", nome, cod], ["concat", ["get", "codice"], " · ", ["get", "denominazione"]],
      nome, ["get", "denominazione"], cod, ["get", "codice"], ""]);
    m.setLayoutProperty("sedi-etichette", "visibility", nomi || codici ? "visible" : "none");
  }
  // nomi dei comuni: un solo file per tutta Italia (≈ 300 kB, 100 kB compresso), caricato all'apertura
  async function caricaNomiComuni() {
    try {
      const r = await fetch("dati/comuni_nomi.json");
      if (!r.ok) throw new Error(String(r.status));
      const d = await r.json();
      stato.fonteComuni = d.fonte || "";
      stato.mappa.getSource("comuni-nomi").setData({ type: "FeatureCollection", features: (d.comuni || []).map(([lon, lat, nome, ab]) => (
        { type: "Feature", geometry: { type: "Point", coordinates: [lon, lat] }, properties: { nome, ab } })) });
    } catch { /* senza nomi dei comuni la mappa resta usabile */ }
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
    for (const id of ["comuni-nomi-grandi", "comuni-nomi-piccoli"]) vedi(id, stato.livelli.comuni !== false);
    for (const id of ["contorni-retino", "contorni-bordo", "contorni-lotto"]) vedi(id, stato.livelli.contorni !== false);
    coloriConfini();
    filtri();
    aggiornaAvviso();
    aggiornaAttribuzione();
    if (stato.pronta) contorniNellaVista();
  }
  function territorio(anima) {   // vista d'apertura dell'ente (config.riquadro, profilo dell'ente)
    const r = stato.config.riquadro;
    if (!Array.isArray(r) || r.length !== 2) return;
    if (stato.modo !== "2d") modo("2d", false);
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
  // vola sulla sede scelta nell'elenco (Manutenzione, Energia) e la segna con un anello; nelle viste inclinate la guarda
  // di sbieco, come la vista 3D predefinita
  function vai(d) {
    const m = stato.mappa, id = Number(d.id), s = stato.sedi.find((x) => Number(x.id) === id);
    stato.scelta = s ? id : null;
    const src = m.getSource("scelta");
    if (src) src.setData({ type: "FeatureCollection", features: s ? [{ type: "Feature", properties: { id },
      geometry: { type: "Point", coordinates: [numero(s.lon), numero(s.lat)] } }] : [] });
    if (!s) return;
    const z = Number(d.zoom) || 17.5, v = inclinata() ? VISTE["3d"] : VISTE.alto;
    m.flyTo({ center: [numero(s.lon), numero(s.lat)], zoom: z, pitch: v.pitch, bearing: inclinata() ? m.getBearing() || v.bearing : 0,
      duration: 1200, essential: true });
  }

  // ------------------------------------------------------------------ contorni delle sedi (particelle e corpi)
  // Dallo zoom ZOOM_CONTORNI: per le sedi nella vista che non li hanno ancora si chiede GET /mappa/contorni (fino a 200
  // alla volta, una richiesta per volta). Il server risponde subito con quelli già pronti (giro notturno del worker) e ne
  // calcola al più 6 dal WFS dell'AdE (5-20 s ciascuno); gli altri tornano «in_attesa» e si chiedono di nuovo. Un errore
  // si riprova dopo 5 minuti.
  function sediNellaVista() {
    const m = stato.mappa, b = m.getBounds(), dentro = [];
    for (const s of visibili()) {
      const lo = numero(s.lon), la = numero(s.lat);
      if (lo >= b.getWest() && lo <= b.getEast() && la >= b.getSouth() && la <= b.getNorth()) dentro.push(s);
    }
    return dentro;
  }
  async function contorniNellaVista() {
    const m = stato.mappa;
    if (!m || !stato.urlContorni || stato.livelli.contorni === false || m.getZoom() < ZOOM_CONTORNI - 0.5 || stato.caricamentoContorni) return;
    const ora = Date.now();
    const mancanti = sediNellaVista().map((s) => Number(s.id)).filter((id) => !stato.contorni.has(id)
      && !(stato.contorniErrori.get(id) > ora - 300000));
    if (!mancanti.length) { stato.contorniInCorso.clear(); aggiornaAvviso(); return; }
    stato.caricamentoContorni = true;
    stato.contorniInCorso = new Set(mancanti);
    aggiornaAvviso();
    const gruppo = mancanti.slice(0, 200);
    try {
      const r = await fetch(`${stato.urlContorni}?ids=${gruppo.join(",")}`, { credentials: "include" });
      if (!r.ok) throw new Error(`il server risponde ${r.status}`);
      const d = await r.json(), attesa = new Set((d.in_attesa || []).map(Number));
      for (const id of gruppo) {
        const k = (d.contorni || {})[String(id)];
        if (k) stato.contorni.set(id, k);
        else if (!attesa.has(id)) stato.contorniErrori.set(id, Date.now());
      }
      const errori = Object.values(d.errori || {});
      stato.avvisi.contorni = errori.length
        ? `Contorni catastali di ${errori.length} sed${errori.length > 1 ? "i" : "e"} non disponibili (${errori[0]}): si riprova tra qualche minuto.` : "";
    } catch (err) {
      for (const id of gruppo) stato.contorniErrori.set(id, Date.now());
      stato.avvisi.contorni = `Contorni catastali non disponibili: ${err.message || err}.`;
    }
    stato.caricamentoContorni = false;
    disegnaContorni();
    inviaStato();
    contorniNellaVista();                   // le altre sedi della vista, se ci sono
  }
  // ------------------------------------------------------------------ doppio clic: particella della sede più vicina
  // (17/12/2026) Doppio clic in un punto qualsiasi: si sceglie la sede il cui contorno contiene il punto o, se non ce n'è,
  // la sede visibile (filtri e livelli accesi) più vicina al punto (21/12/2026: a zoom sovracomunale, sotto 11, solo fra
  // gli ospedali, così si arriva all'ospedale più vicino e non a un ambulatorio); la mappa va subito sulla sede e poi inquadra i
  // confini della sua particella catastale (o delle particelle, se la sede ne ha più d'una). Il contorno si prende da
  // quelli già caricati o si chiede al server (che di solito lo ha già pronto dal giro notturno del worker).
  // il clic singolo su una sede apre la scheda poco dopo, se non arriva il secondo clic del doppio clic
  function apriScheda(id) {
    clearTimeout(stato.clicInAttesa);
    stato.clicInAttesa = setTimeout(() => invia({ tipo: "sede", id }), 280);
  }
  function distanzaMetri(lon1, lat1, lon2, lat2) {
    const k = Math.PI / 180, x = (lon2 - lon1) * k * Math.cos(((lat1 + lat2) / 2) * k), y = (lat2 - lat1) * k;
    return Math.sqrt(x * x + y * y) * 6371000;
  }
  function sedeDelPunto(e) {
    const m = stato.mappa, strati = ["sedi", "contorni-retino", "contorni-bordo", "contorni-lotto"].filter((id) => m.getLayer(id));
    const sotto = strati.length ? m.queryRenderedFeatures(e.point, { layers: strati }) : [];
    // a zoom sovracomunale contano solo gli ospedali (se ce n'è almeno uno visibile)
    const ospedali = m.getZoom() < ZOOM_SOVRACOMUNALE ? visibili().filter((s) => livelloCategoria(s) === 1) : [];
    const candidate = ospedali.length ? ospedali : visibili();
    const visibiliId = new Set(candidate.map((s) => Number(s.id)));
    for (const f of sotto) {
      const id = Number(f.properties && f.properties.id);
      if (visibiliId.has(id)) return stato.sedi.find((s) => Number(s.id) === id);
    }
    let migliore = null, d = Infinity;
    for (const s of candidate) {
      const x = distanzaMetri(e.lngLat.lng, e.lngLat.lat, numero(s.lon), numero(s.lat));
      if (x < d) { d = x; migliore = s; }
    }
    return migliore;
  }
  function riquadroGeometria(g) {
    let w = 180, s = 90, e = -180, n = -90;
    const giro = (c) => { if (typeof c[0] === "number") { w = Math.min(w, c[0]); e = Math.max(e, c[0]); s = Math.min(s, c[1]); n = Math.max(n, c[1]); } else c.forEach(giro); };
    if (g && g.coordinates) giro(g.coordinates);
    return w <= e && s <= n ? [[w, s], [e, n]] : null;
  }
  async function contornoDi(id) {
    if (stato.contorni.has(id)) return stato.contorni.get(id);
    if (!stato.urlContorni) return null;
    const r = await fetch(`${stato.urlContorni}?ids=${id}`, { credentials: "include" });
    if (!r.ok) throw new Error(`il server risponde ${r.status}`);
    const d = await r.json(), k = (d.contorni || {})[String(id)];
    if (!k) throw new Error(Object.values(d.errori || {})[0] || "contorno non ancora pronto");
    stato.contorni.set(id, k);
    stato.contorniErrori.delete(id);
    disegnaContorni();
    return k;
  }
  async function zoomParticella(e) {
    const m = stato.mappa, s = sedeDelPunto(e);
    if (!s) { m.easeTo({ zoom: m.getZoom() + 1, around: e.lngLat, duration: 300 }); return; }
    const id = Number(s.id), punto = [numero(s.lon), numero(s.lat)], nome = [s.codice, s.denominazione].filter(Boolean).join(" – ");
    stato.mirata = id;
    const vai = (k) => {
      const b = k && riquadroGeometria(k.geometria);
      if (b) m.fitBounds(b, { padding: 60, maxZoom: ZOOM_PARTICELLA_MAX, duration: 900 });
      else m.flyTo({ center: punto, zoom: Math.max(m.getZoom(), 18), duration: 900 });
    };
    if (stato.contorni.has(id)) { vai(stato.contorni.get(id)); return; }
    // contorno da chiedere: intanto la mappa va sulla sede
    m.flyTo({ center: punto, zoom: Math.max(m.getZoom(), 17), duration: 700 });
    stato.avvisi.particella = `Ricerca della particella di ${nome}…`;
    inviaStato();
    try {
      const k = await contornoDi(id);
      stato.avvisi.particella = k && k.geometria ? "" : `${nome}: particella catastale non trovata, la mappa resta sulla sede.`;
      if (stato.mirata === id) vai(k);
    } catch (err) {
      stato.avvisi.particella = `${nome}: particella catastale non disponibile (${err.message || err}).`;
    }
    inviaStato();
    if (stato.avvisi.particella) setTimeout(() => { if (stato.mirata === id) { stato.avvisi.particella = ""; inviaStato(); } }, 8000);
  }
  // archivio dei corpi 3D (EuGEnio) che copre il punto, o null
  function archivioNelPunto(lon, lat) {
    const i = (stato.archivi || []).findIndex((a) => lon >= a.riquadro[0] && lon <= a.riquadro[2] && lat >= a.riquadro[1] && lat <= a.riquadro[3]);
    return i < 0 ? null : i;
  }
  async function disegnaContorni() {
    const m = stato.mappa;
    if (!m || !m.getSource("contorni")) return;
    if (stato.contorni.size) await caricaArchivi();
    const per = new Map(stato.sedi.map((s) => [Number(s.id), s]));
    const features = [];
    stato.chiaviCorpi = new Map();          // archivio → ["foglio/numero", …] dei corpi da evidenziare
    for (const [id, k] of stato.contorni) {
      const s = per.get(id);
      if (!s || !k.geometria) continue;
      const t = tipoDi(s);
      let retino = true;
      // edifici dentro un archivio 3D: retino sui corpi delle particelle, la particella resta tratteggiata
      if (t === "edificio" && k.particelle && k.particelle.length && !stato.senzaCorpi.has(id)) {
        const a = archivioNelPunto(numero(s.lon), numero(s.lat));
        if (a !== null) {
          retino = false;
          const chiavi = stato.chiaviCorpi.get(a) || [];
          for (const p of k.particelle) chiavi.push(`${p.foglio}/${p.numero}`);
          stato.chiaviCorpi.set(a, chiavi);
        }
      }
      features.push({ type: "Feature", geometry: k.geometria,
        properties: { id, tipo: t, dismessa: dismessa(s), in_costruzione: inCostruzione(s), bim: modelliBim(s), retino, codice: s.codice || "" } });
    }
    m.getSource("contorni").setData({ type: "FeatureCollection", features });
    for (const a of stato.chiaviCorpi.keys()) corpiContorni(a);
    filtriCorpi();
  }
  // sorgente PMTiles dei corpi di un archivio (la stessa per gli edifici 3D e per i contorni)
  function sorgenteCorpi(k) {
    const m = stato.mappa, id = `edifici3d-${k}`, a = stato.archivi[k];
    if (!m.getSource(id)) m.addSource(id, { type: "vector", url: `pmtiles://${stato.config.edifici3d}${a.base}corpi.pmtiles`, attribution: a.attribuzione || "" });
    return id;
  }
  function corpiContorni(k) {
    const m = stato.mappa;
    if (stato.corpi.has(k)) return;
    stato.corpi.add(k);
    const src = sorgenteCorpi(k), colore = STILI.edificio[1];
    const base = { source: src, "source-layer": "corpi", minzoom: ZOOM_CONTORNI - 0.5, filter: ["==", ["get", "id"], ""] };
    m.addLayer({ id: `corpi-retino-${k}`, type: "fill", ...base,
      paint: { "fill-color": colore, "fill-antialias": false,
        "fill-opacity": ["interpolate", ["linear"], ["zoom"], ZOOM_CONTORNI - 0.5, 0, ZOOM_CONTORNI, OPACITA_RETINO] } }, "contorni-lotto");
    m.addLayer({ id: `corpi-bordo-${k}`, type: "line", ...base,
      paint: { "line-color": colore, "line-width": ["interpolate", ["linear"], ["zoom"], ZOOM_CONTORNI, 1.5, 19, 3] } }, "contorni-lotto");
  }
  // A mappa ferma, per ogni edificio nella vista con la particella tratteggiata: se nelle tessere caricate dell'archivio
  // non c'è nessun corpo con quel foglio e numero (particella senza fabbricati nel DBTR, numerazione diversa), il retino
  // torna sulla particella. Le tessere dei corpi arrivano fino allo zoom 16: si controlla da lì in su.
  function verificaCorpi() {
    const m = stato.mappa;
    if (!m || m.getZoom() < 16 || !stato.corpi.size) return;
    let cambiato = false;
    for (const s of sediNellaVista()) {
      const id = Number(s.id), k = stato.contorni.get(id);
      if (stato.corpiVerificati.has(id) || !k || !k.particelle || !k.particelle.length || tipoDi(s) !== "edificio") continue;
      const a = archivioNelPunto(numero(s.lon), numero(s.lat));
      if (a === null || !m.getSource(`edifici3d-${a}`) || !m.isSourceLoaded(`edifici3d-${a}`)) continue;
      const chiavi = new Set(k.particelle.map((p) => `${p.foglio}/${p.numero}`));
      const trovati = m.querySourceFeatures(`edifici3d-${a}`, { sourceLayer: "corpi" })
        .some((f) => chiavi.has(`${f.properties.foglio}/${f.properties.numero}`));
      stato.corpiVerificati.add(id);
      if (!trovati) { stato.senzaCorpi.add(id); cambiato = true; }
    }
    if (cambiato) disegnaContorni();
  }
  // corpi da evidenziare: foglio/numero delle particelle delle sedi visibili (tipi e dismesse dal pannello)
  function filtriCorpi() {
    const m = stato.mappa;
    if (!m || !stato.chiaviCorpi) return;
    const vedi = stato.livelli.contorni !== false && stato.livelli.edificio;
    const visibiliId = new Set(visibili().map((s) => Number(s.id)));
    for (const k of stato.corpi) {
      const chiavi = [];
      for (const [id, c] of stato.contorni) {
        const s = stato.sedi.find((x) => Number(x.id) === id);
        if (!s || !visibiliId.has(id) || tipoDi(s) !== "edificio" || archivioNelPunto(numero(s.lon), numero(s.lat)) !== k) continue;
        for (const p of c.particelle || []) chiavi.push(`${p.foglio}/${p.numero}`);
      }
      const f = ["in", ["concat", ["to-string", ["get", "foglio"]], "/", ["to-string", ["get", "numero"]]], ["literal", chiavi]];
      for (const id of [`corpi-retino-${k}`, `corpi-bordo-${k}`]) {
        if (!m.getLayer(id)) continue;
        m.setFilter(id, f);
        m.setLayoutProperty(id, "visibility", vedi ? "visible" : "none");
      }
    }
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
    if (stato.caricamentoContorni && stato.contorniInCorso.size) {
      const n = stato.contorniInCorso.size;
      righe.push(`Contorni catastali di ${n} sed${n > 1 ? "i" : "e"} in arrivo dall'Agenzia delle Entrate (servizio lento: 5-20 secondi, poi restano in memoria).`);
    }
    if (estrusa()) {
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
    const contorniVisti = stato.livelli.contorni !== false && m.getZoom() >= ZOOM_CONTORNI - 0.5 && stato.contorni.size;
    if (contorniVisti) righe.push("Contorni: Agenzia delle Entrate – Cartografia catastale (CC BY 4.0)");
    const archivi = new Set([...(estrusa() ? stato.aggiunti : []), ...(contorniVisti ? stato.corpi : [])]);
    if (archivi.size) {
      const att = new Set([...archivi].map((k) => stato.archivi[k] && stato.archivi[k].attribuzione).filter(Boolean));
      righe.push(`${estrusa() ? "Edifici 3D" : "Corpi degli edifici"}: ${[...att].join("; ")}, tramite EuGEnio – eugenio.statocritico.it`);
      if (stato.modo === "modello") righe.push("Modello: tetti e finestre come in EuGEnio (finestre indicative, 1/8 della superficie in pianta per piano), three.js (MIT)");
    }
    if (stato.livelli.comuni !== false && stato.fonteComuni) righe.push(`Nomi dei comuni: ${stato.fonteComuni}`);
    if (C) righe.push(C.ATTRIBUZIONE);
    righe.push("Mappa: MapLibre GL JS (BSD-3-Clause), codice ripreso da EuGEnio (AGPL-3.0); caratteri Noto Sans (SIL OFL 1.1)");
    $("attribuzione").textContent = righe.join(" · ");
  }

  // nota delle fonti ridotta a icona (23/12/2026): la scelta resta nel browser e vale per tutte le mappe di AURA; l'app
  // (lib/util/nota_mappa*.dart, stessa chiave) nasconde insieme la riga «Componenti esterni» sotto la mappa
  const CHIAVE_NOTA = "aura.mappa.nota_chiusa";
  function notaChiusa() { try { return localStorage.getItem(CHIAVE_NOTA) === "1"; } catch (e) { return false; } }
  function mostraNota(chiusa) { $("nota").hidden = chiusa; $("nota-apri").hidden = !chiusa; }
  function scegliNota(chiusa) {
    try { localStorage.setItem(CHIAVE_NOTA, chiusa ? "1" : "0"); } catch (e) { /* vale fino alla chiusura della pagina */ }
    mostraNota(chiusa);
    $(chiusa ? "nota-apri" : "nota-chiudi").focus();
  }
  $("nota-chiudi").addEventListener("click", () => scegliNota(true));
  $("nota-apri").addEventListener("click", () => scegliNota(false));
  window.addEventListener("storage", (e) => { if (e.key === CHIAVE_NOTA) mostraNota(notaChiusa()); });
  mostraNota(notaChiusa());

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
    if (!estrusa() || m.getZoom() < ZOOM_3D - 2) { aggiornaAvviso(); return; }
    for (const [, k] of archiviNellaVista()) {
      if (stato.aggiunti.has(k)) continue;
      stato.aggiunti.add(k);
      const id = sorgenteCorpi(k);
      m.addLayer({ id, type: "fill-extrusion", source: id, "source-layer": "corpi", minzoom: ZOOM_3D - 1,
        paint: { "fill-extrusion-color": COLORE_EDIFICI, "fill-extrusion-height": ["+", ["get", "altezza"], 0], "fill-extrusion-base": 0,
          "fill-extrusion-opacity": ["interpolate", ["linear"], ["zoom"], ZOOM_3D - 1, 0, ZOOM_3D, 0.85] } }, "comuni-nomi-grandi");
    }
    if (window.AURA_MODELLO) window.AURA_MODELLO.filtri();   // (18/12/2026) i corpi disegnati da three.js non si estrudono
    aggiornaAvviso();
    aggiornaAttribuzione();
  }
  function modo(nuovo, anima = true) {
    const m = stato.mappa;
    if (!m || nuovo === stato.modo) return;
    const primaInclinata = inclinata();
    stato.modo = nuovo;
    const tre = inclinata(), estrusi = estrusa();
    for (const k of stato.aggiunti) { const id = `edifici3d-${k}`; if (m.getLayer(id)) m.setLayoutProperty(id, "visibility", estrusi ? "visible" : "none"); }
    if (tre) { m.dragRotate.enable(); m.touchPitch.enable(); m.touchZoomRotate.enableRotation(); }
    else { m.dragRotate.disable(); m.touchPitch.disable(); m.touchZoomRotate.disableRotation(); if (typeof m.setVerticalFieldOfView === "function") m.setVerticalFieldOfView(36.87); }
    $("comandi3d").hidden = !tre;
    document.body.classList.toggle("in3d", tre);
    if (anima) {
      if (tre && !primaInclinata) vistaNominata("3d");
      else if (!tre) m.easeTo({ pitch: 0, bearing: 0, roll: 0, duration: 600 });
    } else if (!tre) m.jumpTo({ pitch: 0, bearing: 0, roll: 0 });
    if (estrusi) edifici3d();
    if (window.AURA_MODELLO) window.AURA_MODELLO.modo(nuovo);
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
    if (!inclinata() || !m || /^(INPUT|SELECT|TEXTAREA)$/.test((e.target && e.target.tagName) || "")) return;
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

  // per le prove nel browser (come EUGENIO_ORTOFOTO in ortofoto.js) e per i moduli aggiuntivi (aura_identifica.js,
  // aura_modello.js, 18/12/2026)
  window.AURA_MAPPA = { stato, invia, caricaArchivi, archiviNellaVista, sorgenteCorpi, disegnaContorni, inviaStato, numero,
    sediNellaVista, archivioNelPunto };
  invia({ tipo: "pronto" });
})();
