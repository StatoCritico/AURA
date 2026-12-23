"use strict";
// Vista «Modello» della mappa del Patrimonio (18/12/2026, richiesta dell'utente: «preleva da EuGEnio le funzionalità per il
// disegno dei tetti e per il disegno delle finestre a 1/8 della superficie»). Collega a aura_mappa.js la vista three.js di
// EuGEnio (eugenio/vista3d.js, copiata senza modifiche dalla pagina «Modelli 3D», fase5-sito/sito, versione del
// 10/12/2026) e i calcoli degli edifici (eugenio/edifici_calcoli.js) – EuGEnio © 2026 Paolo Bianco – Stato Critico,
// AGPL-3.0, stesso autore di AURA; three.js r186 in lib/three (MIT).
//
// Cosa fa, nella vista «Modello» (inclinata come il 3D) e dallo zoom 15:
//  - carica i corpi degli edifici attorno al centro della mappa (raggio RAGGIO) dalle celle «contesto» degli archivi 3D
//    di EuGEnio (`<base>contesto/<i>_<j>.json`, celle di 0,01°, solo quelle elencate in `indice.json`), come
//    contesto() di edificio3d.js; si ricaricano quando il centro si sposta di più di SPOSTAMENTO metri;
//  - per ogni corpo il tetto, in quest'ordine:
//      0) **tetto scelto da un utente** con la tegola (18/12/2026 sera, richiesta dell'utente: «attivare le funzioni, in
//         EuGEnio disattivate, perché sia l'utente stesso a disegnare le falde, e AURA le memorizzi e le ricordi»): la
//         sezione «Coperture» delle pagine Edificio di EuGEnio (tegola, inclinazione, E.tettoScelto), qui con anche la
//         forma (automatica, capanna, padiglione, una falda, piano) e salvata nel database di AURA (GET/PUT/DELETE
//         /patrimonio/mappa/tetti, tabella tetti_scelti) per tutti gli utenti; chiave «archivio|id del corpo» come in
//         EuGEnio, così i file esportati da EuGEnio («eugenio-tetti») si importano;
//      1) falde misurate dal DSM date dall'archivio (corpo.tetto come oggetto: forma, falde, pezzi, volumi tecnici);
//      2) falde (o tetto piano) misurate dal **LiDAR** pubblicate da EuGEnio (`<lidar>lidar/falde/<i>_<j>.json`, oggi il DSM della costa
//         2019 della Regione: da Cesenatico a Cattolica), conLidar di edificio3d.js, sospese nelle pagine di EuGEnio;
//      3) falde stimate dal colmo del DB topografico (faldeStimate);
//      4) **tetto ipotizzato** (E.tettoIpotizzato, sospeso in EuGEnio dal 09/11/2026): a falde di 22° in pianura e 32°
//         in montagna; piani i capannoni, i corpi grandi (oltre 1.500 m² o lato corto oltre 25 m), bassi, con cortile o
//         poco rettangolari.
//      Dal 23/12/2026 (progettazione/aura_tetti_falde.md) la forma si gira a quarti («Ruota»: il lato verso cui scende), la
//      quota di gronda si corregge e le falde si disegnano a mano (forma «falde», editor in aura_tetti.js);
//    «Tetti» nella barra: stimati (tutto), solo scelti (gli altri piani), tutti piani;
//  - le finestre **ipotetiche** della vista three.js: per ogni piano superficie finestrata = superficie in pianta ÷ 8
//    (rapporto aeroilluminante, DM 5/7/1975), finestre 1,20 × 1,50 m sui lati esposti; piani stimati dalla gronda
//    (E.pianiCorpo). Quando ci saranno le visure in XML con i piani reali, basterà dare a ogni corpo `pianiDato`
//    ({ n, interpiano, piano_terra, fonte }) o `pianiUtente` in pianiDaVisure(): il disegno userà quelli. Casella «Finestre»;
//  - i corpi delle sedi del Patrimonio nella vista (foglio e numero delle particelle del loro contorno) in azzurro;
//  - il sole nella posizione dell'ora attuale (E.sole), le ombre portate e le finestre accese di notte come in EuGEnio.
// Fuori dal raggio e sotto lo zoom 15 restano le estrusioni di MapLibre della vista 3D.
(function () {
  const A = window.AURA_MAPPA, E = window.EUGENIO_EDIFICI, V = window.EUGENIO_VISTA3D, TT = window.AURA_TETTI;
  if (!A || !E || !V || !TT) return;
  const RAGGIO = 300, SPOSTAMENTO = 120, ZOOM = 15, CELLE_MAX = 40;
  const COLORE_SEDI = "#1e88e5", COLORE_EDIFICI = "#b9b2a8";
  const FONTE_IPOTESI = "tetto ipotizzato";
  const S = { stato: { proj: null, corpi: [], vicini: [], in3d: false, pubbliciNascosti: [] }, centro: null, indici: new Map(),
    celle: new Map(), collegata: false, tetti: "stimati", giro: 0, sole: 0, errore: null,
    // tetti scelti dagli utenti (dal server), LiDAR di EuGEnio, tegola
    scelti: {}, sceltiCaricati: false, modificabile: false, lidarBase: null, lidarIndice: null, celleLidar: new Map(),
    tegola: false, forma: "auto", inclinazione: 22, quarti: 0, inCorso: false, conFalde: false,   // conFalde: migrazione 0149
    attivo: null, daSostituire: null };                      // quarti: giri di «Ruota»; ultimo edificio a cui la tegola ha dato il tetto; falde a mano da confermare
  const MODI_TETTI = ["stimati", "scelti", "piani"];
  const NOMI_MODI_TETTI = { stimati: "Tetti: scelti e stimati", scelti: "Tetti: solo scelti", piani: "Tetti: tutti piani" };
  const FORME = { auto: "automatica", capanna: "a capanna", padiglione: "a padiglione", monofalda: "a una falda", piano: "piano" };
  const FORMA_GIRA = ["auto", "capanna", "monofalda"];
  const CURSORE_TEGOLA = `url("data:image/svg+xml,${encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="28" height="28" viewBox="0 0 24 24"><path d="M3 12.2 12 7l9 5.2-9 5.2z" fill="#c4572e" stroke="#fff" stroke-width="1.4" stroke-linejoin="round"/><path d="M3 12.2v2.4l9 5.2 9-5.2v-2.4" fill="none" stroke="#fff" stroke-width="1.4" stroke-linejoin="round"/><path d="M1 1h5M1 1v5" stroke="#111" stroke-width="1.6"/></svg>')}") 1 1, crosshair`;

  const numero = (v) => (v === null || v === undefined || v === "" ? null : Number.isFinite(+v) ? +v : null);
  function distanza(a, b) {
    const k = Math.PI / 180, x = (b[0] - a[0]) * k * Math.cos(((a[1] + b[1]) / 2) * k), y = (b[1] - a[1]) * k;
    return Math.sqrt(x * x + y * y) * 6371000;
  }
  async function json(url) { const r = await fetch(url, { credentials: "omit" }); if (!r.ok) throw new Error(`${r.status}`); return r.json(); }

  // ------------------------------------------------------------------ comandi (barra 3D di aura_mappa.js)
  function h(tag, cls, t) { const e = document.createElement(tag); if (cls) e.className = cls; if (t !== undefined) e.textContent = t; return e; }
  function comandi() {
    const barra = document.getElementById("comandi3d");
    if (!barra || document.getElementById("strato-finestre")) return;
    const g = h("span", "mappa3d-gruppo modello-solo");
    g.setAttribute("role", "group");
    g.setAttribute("aria-label", "Modello");
    const finestre = h("label");
    finestre.title = "Finestre ipotetiche: 1/8 della superficie in pianta per piano (DM 5/7/1975), 1,20 × 1,50 m sui lati esposti";
    const cas = h("input");
    cas.type = "checkbox"; cas.id = "strato-finestre"; cas.checked = true;
    finestre.append(cas, " Finestre");
    const modo = h("button");
    modo.type = "button"; modo.id = "modo-tetti";
    const testo = () => { modo.textContent = NOMI_MODI_TETTI[S.tetti];
      modo.title = "Clic: cambia (scelti e stimati → solo scelti → tutti piani). Stime: rilievo, LiDAR, colmo DBTR, ipotesi 22°/32°"; };
    testo();
    modo.addEventListener("click", () => { S.tetti = MODI_TETTI[(MODI_TETTI.indexOf(S.tetti) + 1) % MODI_TETTI.length]; testo(); ritetta(); });
    const legenda = h("span", "mappa3d-nome", "finestre indicative");
    legenda.id = "legenda-finestre";
    legenda.hidden = true;
    g.append(h("span", "mappa3d-nome", "Modello"), finestre, modo, legenda);
    barra.appendChild(g);
    pannelloTetti();
  }
  // ---- editor delle falde disegnate a mano (aura_tetti.js)
  const F = TT.crea({ A, proj: () => S.stato.proj, corpo: (k) => S.stato.vicini.find((c) => c.chiave === k) || null, salvato: (k) => S.scelti[k] || null,
    applica: (k) => rifai(k), inclinazione: () => S.inclinazione, stato: (t) => statoTetti(t), cambiato: () => clicPresi(),
    salva: async (k, falde) => { if (falde.length) await salvaTetto(k, { forma: "falde", falde }); else await togliTetto(k); } });
  // con la tegola o con le falde i clic non aprono la scheda della sede, Identifica o gli impianti
  function clicPresi() {
    A.stato.tegola = A.stato.modo === "modello" && (S.tegola || (F.attivo() && !F.impianto()));
    const b = document.getElementById("disegna-falde");
    if (!b) return;
    b.setAttribute("aria-pressed", String(F.attivo())); b.classList.toggle("attivo", F.attivo());
    document.getElementById("ritocchi-tetto").hidden = !!F.corpo();      // mentre si disegnano le falde la gronda è quella della falda
  }
  function accendiFalde(si) {
    if (!si) { if (F.modificata()) statoTetti("Falde non salvate: premi «Salva» o «Annulla»."); else F.chiudi(""); return; }
    if (F.impianto()) { statoTetti("Finisci prima la modifica dell'impianto."); return; }
    const c = S.tegola && S.attivo ? S.stato.vicini.find((x) => x.chiave === S.attivo) : null;
    accendiTegola(false);
    F.prepara();
    if (c) { F.apri(c); statoTetti(); return; }
    F.accendi(true);
    statoTetti("Clic sull'edificio di cui disegnare le falde (Esc: lascia perdere).");
  }
  // ---- «Coperture» (tegola): pannello in alto a destra, solo nella vista Modello
  function pannelloTetti() {
    if (document.getElementById("pannello-tetti")) return;
    const p = h("div", "pannello-tetti modello-solo");
    p.id = "pannello-tetti";
    p.setAttribute("role", "group");
    p.setAttribute("aria-label", "Coperture: tetti disegnati");
    const tegola = h("button", "tegola", "Tegola");
    tegola.type = "button"; tegola.id = "tegola";
    tegola.setAttribute("aria-pressed", "false");
    tegola.addEventListener("click", () => accendiTegola(!S.tegola));
    const forma = h("select");
    forma.id = "forma-tetto";
    forma.title = "Forma del tetto da dare con la tegola";
    for (const [v, t] of Object.entries(FORME)) { const o = h("option", null, t); o.value = v; forma.appendChild(o); }
    forma.addEventListener("change", () => { S.forma = forma.value; S.quarti = 0; lascia(); comandiForma(); if (S.tegola) accendiTegola(true); });
    const ruota = h("button", null, "Ruota ↻");
    ruota.type = "button"; ruota.id = "ruota-tetto";
    ruota.title = "Cambia il lato verso cui scende il tetto: la capanna gira il colmo di 90°, la falda unica passa al lato seguente. Con la tegola accesa gira l'ultimo edificio cliccato";
    ruota.addEventListener("click", ruotaTetto);
    const gronda = h("input");
    gronda.type = "number"; gronda.id = "gronda-tetto"; gronda.min = "0.5"; gronda.max = "200"; gronda.step = "0.1";
    gronda.title = "Quota di gronda dell'edificio appena cliccato con la tegola, metri dal suolo. Vuota: quella dell'archivio 3D";
    gronda.addEventListener("change", cambiaGronda);
    const eg = h("label", "campo");
    eg.append("Gronda", gronda, "m");
    const falde = h("button", "tegola", "Disegna falde");
    falde.type = "button"; falde.id = "disegna-falde";
    falde.setAttribute("aria-pressed", "false");
    falde.addEventListener("click", () => accendiFalde(!F.attivo()));
    const incl = h("input");
    incl.type = "number"; incl.id = "inclinazione-tetto"; incl.min = "5"; incl.max = "60"; incl.step = "1"; incl.value = "22";
    incl.title = "Inclinazione delle falde in gradi (5-60)";
    incl.addEventListener("change", () => { const v = Number(incl.value); S.inclinazione = Number.isFinite(v) ? Math.min(60, Math.max(5, v)) : 22;
      incl.value = String(S.inclinazione); if (S.tegola) accendiTegola(true); });
    const esporta = h("button", null, "Esporta");
    esporta.type = "button"; esporta.id = "esporta-tetti"; esporta.title = "Scarica i tetti scelti (JSON, si importa anche in EuGEnio)";
    esporta.addEventListener("click", esportaTetti);
    const importa = h("label", "importa", "Importa");
    importa.title = "Tetti da un file esportato da AURA o da EuGEnio («Coperture» → Esporta)";
    const file = h("input");
    file.type = "file"; file.accept = ".json,application/json"; file.id = "importa-tetti";
    file.addEventListener("change", (e) => { importaTetti(e.target.files && e.target.files[0]); e.target.value = ""; });
    importa.appendChild(file);
    const gradi = h("span", "campo");
    gradi.append(incl, "°");
    const riga1 = h("div", "riga"), riga2 = h("div", "riga"), riga3 = h("div", "riga");
    // il titolo chiude e riapre il pannello: accanto all'elenco di Manutenzione la mappa può essere stretta
    const titolo = h("button", "titolo");
    titolo.type = "button"; titolo.id = "titolo-coperture"; titolo.title = "Chiude o riapre i comandi delle coperture";
    const piega = (chiuso) => { p.classList.toggle("chiuso", chiuso); titolo.textContent = `Coperture ${chiuso ? "▸" : "▾"}`; titolo.setAttribute("aria-expanded", String(!chiuso)); };
    titolo.addEventListener("click", () => piega(!p.classList.contains("chiuso")));
    piega(window.innerWidth < 560);
    riga1.append(titolo, tegola, forma, gradi);
    riga2.append(ruota, eg);
    riga2.id = "ritocchi-tetto";
    riga3.append(falde, esporta, importa);
    const st = h("p", "stato-tetti");
    st.id = "stato-tetti";
    st.setAttribute("aria-live", "polite");
    p.append(riga1, riga2, riga3, F.sezione(), st);
    document.querySelector(".pagina").appendChild(p);
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && S.tegola) accendiTegola(false); });
    statoTetti();
  }
  function mostraComandi() {
    for (const el of document.querySelectorAll(".modello-solo")) el.hidden = A.stato.modo !== "modello";
    if (A.stato.modo !== "modello" && S.tegola) accendiTegola(false);
    F.sincronizza(); F.sopra();                              // falde in modifica: restano, e si riprendono tornando nel Modello
  }
  function nScelti() { return Object.keys(S.scelti).length; }
  function statoTetti(extra = "") {
    const el = document.getElementById("stato-tetti");
    if (!el) return;
    const n = nScelti();
    el.textContent = (!S.sceltiCaricati ? "Tetti scelti non ancora letti dal server." : n ? `${n} ${n === 1 ? "tetto scelto" : "tetti scelti"} dagli utenti.`
      : "Nessun tetto scelto: valgono le stime.") + (S.modificabile ? "" : " Solo consultazione: per disegnare serve «Usa» su Mappa, Identifica, Manutenzione o Energia.")
      + (extra ? ` ${extra}` : "");
    const t = document.getElementById("tegola");
    if (t) { t.disabled = !S.modificabile; t.title = S.modificabile ? "Tegola: clic su un edificio per dargli il tetto scelto qui a fianco (secondo clic: torna alla stima). Esc la spegne."
      : "Solo consultazione: permesso «Mostra»"; }
    const x = document.getElementById("esporta-tetti"); if (x) x.disabled = !n;
    const im = document.getElementById("importa-tetti"); if (im) im.disabled = !S.modificabile;
    comandiForma();
  }
  function comandiForma() {
    const manca = "Serve l'aggiornamento del database (migrazione 0149)", solo = "Solo consultazione: permesso «Mostra»";
    const d = document.getElementById("disegna-falde");
    if (!d) return;
    d.disabled = !S.modificabile || !S.conFalde;
    d.title = !S.modificabile ? solo : !S.conFalde ? manca : "Disegna a mano le falde di un edificio: forma, lato di gronda, pendenza e quota di ognuna";
    document.getElementById("ruota-tetto").disabled = !S.modificabile || !S.conFalde || !FORMA_GIRA.includes(S.forma);
    const g = document.getElementById("gronda-tetto"), c = S.attivo && S.stato.vicini.find((x) => x.chiave === S.attivo), sc = S.attivo && S.scelti[S.attivo];
    g.disabled = !S.modificabile || !S.conFalde || !c || !sc;
    g.value = sc && sc.q ? sc.q : "";
    g.placeholder = c ? String(Math.round(c.archivio.gronda * 10) / 10) : "";
  }
  function lascia() { S.attivo = S.daSostituire = null; F.evidenzia(null); }
  function accendiTegola(si) {
    if (si && F.impianto()) { statoTetti("Finisci prima la modifica dell'impianto."); si = false; }
    if (si && F.attivo()) { if (F.modificata()) { statoTetti("Falde non salvate: premi «Salva» o «Annulla»."); return; } F.chiudi(""); }
    S.tegola = !!si && S.modificabile;
    if (!S.tegola) lascia();
    clicPresi();
    const b = document.getElementById("tegola");
    if (b) { b.setAttribute("aria-pressed", String(S.tegola)); b.classList.toggle("attivo", S.tegola); }
    const m = A.stato.mappa;
    if (m) m.getCanvas().style.cursor = S.tegola ? CURSORE_TEGOLA : "";
    if (si || !F.attivo()) statoTetti(S.tegola ? (S.forma === "piano" ? "Tegola accesa: clic su un edificio per renderlo piano (secondo clic: torna alla stima)."
      : `Tegola accesa: clic su un edificio per dargli un tetto ${FORME[S.forma]} di ${S.inclinazione}° (secondo clic: torna alla stima).`) : "");
  }

  // ------------------------------------------------------------------ collegamento con la vista three.js
  function collega() {
    const m = A.stato.mappa;
    if (S.collegata || !m) return;
    S.collegata = true;
    comandi();
    V.collega(m, { stato: S.stato, filtri, osm: () => false,
      colori: () => ({ primario: COLORE_SEDI, edifici: COLORE_EDIFICI }) });
    m.on("click", (e) => { if (S.tegola) cliccaTegola(e); else if (F.attivo() && !F.corpo() && S.stato.in3d) cliccaFalde(e); });
    m.on("mousemove", () => { if (S.tegola) m.getCanvas().style.cursor = CURSORE_TEGOLA; });
    caricaScelti();
  }
  // ---- tetti scelti: server di AURA
  function urlTetti() { return String(A.stato.urlContorni || "").replace(/\/contorni$/, "/tetti"); }
  async function caricaScelti() {
    const u = urlTetti();
    if (!u) return;
    try {
      const r = await fetch(u, { credentials: "include" });
      if (!r.ok) throw new Error(`il server risponde ${r.status}`);
      const d = await r.json();
      S.scelti = d.tetti || {};
      S.modificabile = !!d.modificabile;
      S.conFalde = !!d.falde;
      S.sceltiCaricati = true;
      if (d.installata === false) S.modificabile = false;
    } catch (e) { S.errore = `tetti scelti non letti: ${e.message || e}`; }
    statoTetti();
    ritetta();
  }
  // archivio di un corpo per la chiave, come chiaveArchivio() di EuGEnio: «cc-by/er/cesena»
  function chiaveArchivio(a) { return String(a.base || "").replace(/^\/edifici3d\//, "").replace(/\/?prodotti\/?$/, "").replace(/\/$/, "") || "archivio"; }
  // corpo sotto il clic: livello «pick3d» della vista three.js o estrusioni della vista 3D
  function corpoSotto(e) {
    const m = A.stato.mappa;
    const strati = ["pick3d", ...[...A.stato.aggiunti].map((k) => `edifici3d-${k}`)].filter((id) => m.getLayer(id));
    const f = strati.length ? m.queryRenderedFeatures(e.point, { layers: strati }) : [];
    for (const x of f) {
      const id = String((x.properties && x.properties.id) || "");
      const c = S.stato.vicini.find((y) => y.id === id);
      if (c) return c;
    }
    return f.length ? "lontano" : null;
  }
  function corpoCliccato(e) {
    const c = corpoSotto(e);
    if (c && c !== "lontano") return c;
    statoTetti(c ? "Edificio fuori dal modello: porta la mappa più vicino (il modello copre 300 m attorno al centro)." : "Nessun edificio sotto il clic.");
    return null;
  }
  function cliccaFalde(e) { const c = corpoCliccato(e); if (c) { F.apri(c); statoTetti(); } }
  async function rispostaTetti(r) {
    if (r.ok) return r.status === 204 ? null : r.json();
    let m = `il server risponde ${r.status}`;
    try { const d = await r.json(); if (d && d.detail) m = typeof d.detail === "string" ? d.detail : JSON.stringify(d.detail); } catch { /* testo */ }
    throw new Error(m);
  }
  async function salvaTetto(k, dati) {
    const d = await rispostaTetti(await fetch(urlTetti(), { method: "PUT", credentials: "include", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ chiave: k, ...dati }) }));
    S.scelti[k] = d.tetto;
  }
  async function togliTetto(k) {
    await rispostaTetti(await fetch(`${urlTetti()}?chiave=${encodeURIComponent(k)}`, { method: "DELETE", credentials: "include" }));
    delete S.scelti[k];
  }
  // tetto di un edificio rifatto nel modello; i pannelli disegnati in Energia si rimettono sulle falde nuove
  function rifai(k) {
    const c = S.stato.vicini.find((x) => x.chiave === k);
    if (!c || !S.stato.proj) return;
    tetto(c, S.stato.proj);
    aggiornaVista();
  }
  function aggiornaVista() { V.aggiorna(); if (window.AURA_IMPIANTI) window.AURA_IMPIANTI._I.firma = ""; }
  // «Ruota» e «Gronda» valgono per l'ultimo edificio cliccato con la tegola
  async function ritocca(cambia, testo) {
    const k = S.attivo, p = S.scelti[k];
    if (S.inCorso || !p) return;
    S.inCorso = true;
    try {
      await salvaTetto(k, { forma: p.f, inclinazione: p.i, giro: p.g || 0, gronda: p.q ?? null, ...cambia });
      rifai(k); F.sopra();
      statoTetti(testo);
    } catch (err) { statoTetti(`Tetto non salvato: ${err.message || err}.`); }
    finally { S.inCorso = false; }
  }
  function ruotaTetto() {
    const giri = S.forma === "monofalda" ? 4 : 2, p = S.tegola && S.scelti[S.attivo], c = p && S.stato.vicini.find((x) => x.chiave === S.attivo);
    S.quarti = ((p ? p.g || 0 : S.quarti) + 1) % giri;
    if (!p) { statoTetti(`I prossimi tetti ${S.forma === "monofalda" ? `scendono verso il lato ${S.quarti + 1} di 4` : S.quarti ? "hanno il colmo girato di 90°" : "hanno il colmo sul lato lungo"}: accendi la tegola e clicca un edificio.`); return; }
    if (c && c.tetto === "padiglione") { statoTetti("Un tetto a padiglione scende già da tutti i lati: scegli «a capanna» o «a una falda»."); S.quarti = 0; return; }
    ritocca({ giro: S.quarti }, "Tetto girato di 90°, salvato in AURA.");
  }
  function cambiaGronda(e) {
    const t = e.target.value.trim(), v = t === "" ? null : Math.round(Math.min(200, Math.max(0.5, Number(t))) * 100) / 100;
    if (!S.attivo || Number.isNaN(v)) { comandiForma(); return; }
    ritocca({ gronda: v }, v === null ? "Gronda tornata a quella dell'archivio." : `Gronda a ${String(v).replace(".", ",")} m dal suolo, salvata in AURA.`);
  }
  async function cliccaTegola(e) {
    if (S.inCorso) return;
    const c = corpoCliccato(e);
    if (!c) return;
    const k = c.chiave, prima = S.scelti[k];
    if (prima && prima.f === "falde" && S.daSostituire !== k) {
      S.daSostituire = k;
      statoTetti("Questo tetto ha le falde disegnate a mano: clicca ancora per sostituirle, oppure «Disegna falde» per modificarle.");
      return;
    }
    S.daSostituire = null;
    const giro = FORMA_GIRA.includes(S.forma) ? S.quarti : 0;
    const stesso = prima && prima.f === S.forma && (S.forma === "piano" || (Number(prima.i) === S.inclinazione && (k === S.attivo || (prima.g || 0) === giro)));
    if (!stesso && S.forma !== "piano") {
      const prova = tettoScelto(c, S.forma, S.inclinazione, giro);
      if (prova.piano) { statoTetti(`Il tetto ${FORME[S.forma]} non si può disegnare su questo corpo (${prova.motivo}).`); return; }
    }
    S.inCorso = true;
    try {
      // la quota di gronda già corretta resta anche cambiando forma
      if (stesso) await togliTetto(k); else await salvaTetto(k, { forma: S.forma, inclinazione: S.inclinazione, giro, gronda: (prima && prima.q) || null });
      S.attivo = stesso ? null : k;
      rifai(k);
      F.evidenzia(S.attivo);
      statoTetti(stesso ? "Tetto tornato alla stima." : S.forma === "piano" ? "Tetto piano, salvato in AURA."
        : `Tetto ${FORME[c.tetto] || c.tetto} di ${S.inclinazione}°, salvato in AURA (lo vedono tutti).${S.conFalde ? " «Ruota» e «Gronda» lo ritoccano." : ""}`);
    } catch (err) { statoTetti(`Tetto non salvato: ${err.message || err}.`); }
    finally { S.inCorso = false; }
  }
  function esportaTetti() {
    const dati = JSON.stringify({ tipo: "eugenio-tetti", versione: 1, creato: new Date().toISOString(),
      nota: "Tetti scelti in AURA (vista Modello): archivio|id del corpo → forma (f), inclinazione in gradi (i), quarti di giro (g), quota di gronda (q), falde disegnate (a)",
      tetti: Object.fromEntries(Object.entries(S.scelti).map(([k, v]) => [k, { f: v.f, i: v.i, ...(v.g ? { g: v.g } : {}), ...(v.q ? { q: v.q } : {}), ...(v.a ? { a: v.a } : {}), t: Date.parse(v.t) || Date.now() }])) }, null, 1);
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([dati], { type: "application/json" }));
    a.download = `aura_tetti_${new Date().toISOString().slice(0, 10)}.json`;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
    statoTetti(`Esportati ${nScelti()} tetti.`);
  }
  async function importaTetti(file) {
    if (!file) return;
    try {
      if (file.size > 15e6) throw new Error("file troppo grande (oltre 15 MB)");
      const d = JSON.parse(await file.text());
      const r = await fetch(`${urlTetti()}/importa`, { method: "POST", credentials: "include", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ tetti: d && d.tetti }) });
      const x = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(typeof x.detail === "string" ? x.detail : `il server risponde ${r.status}`);
      await caricaScelti();
      statoTetti(`Importati ${x.importati} tetti${x.n_scartati ? `, ${x.n_scartati} scartati` : ""}.`);
    } catch (e) { statoTetti(`File dei tetti non letto: ${e.message || e}.`); }
  }
  // tutti i tetti rifatti (cambio di «Tetti», tetti scelti letti dal server)
  function ritetta() {
    if (!S.stato.proj) return;
    for (const c of S.stato.vicini) tetto(c, S.stato.proj);
    aggiornaVista();
  }
  // le estrusioni di MapLibre (vista 3D) nascondono i corpi che disegna three.js
  function filtri() {
    const m = A.stato.mappa;
    if (!m) return;
    const n = V.nascosti();
    for (const k of A.stato.aggiunti) {
      const id = `edifici3d-${k}`;
      if (m.getLayer(id)) m.setFilter(id, n.length ? ["!", ["in", ["to-string", ["get", "id"]], ["literal", n]]] : null);
    }
    // il livello three.js sotto ai nomi dei comuni e alle sedi (aggiunto da vista3d.js in cima)
    if (m.getLayer("vista3d") && m.getLayer("comuni-nomi-grandi")) {
      try { m.moveLayer("vista3d", "comuni-nomi-grandi"); } catch { /* già al suo posto */ }
    }
  }

  // ------------------------------------------------------------------ corpi dagli archivi di EuGEnio
  function anelli(geom) {
    const g = geom && (geom.type === "MultiPolygon" ? geom.coordinates[0] : geom.coordinates);
    return Array.isArray(g) ? g.filter((r) => Array.isArray(r) && r.length >= 4) : [];
  }
  function nomiCelle(cella, lon, lat) {
    const c = cella || 0.01, dlon = RAGGIO / (111320 * Math.cos(lat * Math.PI / 180)), dlat = RAGGIO / 110574, nomi = [];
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

  // ------------------------------------------------------------------ tetti (applicaTettoStimato di edificio3d.js, 10/12/2026)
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
    const bozza = F.bozza(c.chiave);
    if (S.tetti === "piani" && !(bozza && bozza.length)) return c;
    const mano = bozza || (S.scelti[c.chiave] && S.scelti[c.chiave].f === "falde" ? S.scelti[c.chiave].a : null);
    const m = mano && mano.length ? TT.calcoli.daFalde(mano, pr, "falda disegnata in AURA") : null;
    if (m) {
      const gronda = Math.max(0.2, Math.min(+S.scelti[c.chiave]?.q || b.gronda, m.basso));
      Object.assign(c, { gronda, colmo: m.colmo, tetto: "falde", falde: m.falde, falde3d: m.falde3d, tettoStimato: true, fonteTetto: "scelto" });
      c.base.gronda = gronda;
      return c;
    }
    // 0) scelto da un utente (salvato in AURA)
    const sc = bozza ? null : S.scelti[c.chiave];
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
    if (S.tetti === "scelti") return c;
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
  // Piani reali dalle visure (quando ci saranno le visure in XML): per ora nessun dato, i piani si stimano dalla gronda.
  function pianiDaVisure(c) { return c; }

  // corpi delle sedi nella vista: foglio e numero delle particelle del contorno di ogni edificio (stato.contorni)
  function corpiDelleSedi(corpi) {
    const chiavi = new Set();
    for (const s of A.sediNellaVista()) {
      const k = A.stato.contorni.get(Number(s.id));
      if (k && Array.isArray(k.particelle) && String(s.tipo) === "edificio") for (const p of k.particelle) chiavi.add(`${p.foglio}/${p.numero}`);
    }
    if (!chiavi.size) return [];
    const norm = (v) => String(v ?? "").trim().replace(/^0+(?=.)/, "").toUpperCase();
    return corpi.filter((c) => c.foglio && chiavi.has(`${norm(c.foglio)}/${norm(c.numero)}`));
  }

  // falde dal LiDAR di EuGEnio: indice (celle con le falde) e celle attorno al centro; record per id del corpo in S.lidar
  async function lidarAttorno(base0, centro, giro) {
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
    if (giro !== S.giro) return;
  }
  async function carica() {
    const m = A.stato.mappa;
    if (!m) return;
    S.stato.in3d = A.stato.modo === "modello";
    if (!S.stato.in3d) { V.aggiorna(); filtri(); return; }
    collega();
    if (m.getZoom() < ZOOM) { V.verifica(true); filtri(); return; }
    const c = m.getCenter(), centro = [c.lng, c.lat];
    if (S.centro && distanza(S.centro, centro) < SPOSTAMENTO) { S.stato.corpi = corpiDelleSedi(S.stato.vicini); V.aggiorna(); return; }
    const giro = ++S.giro;
    S.centro = centro;
    const archivi = await A.caricaArchivi();
    const base0 = (A.stato.config && A.stato.config.edifici3d) || "";
    const vicini = archivi.filter((a) => centro[0] >= a.riquadro[0] - 0.005 && centro[0] <= a.riquadro[2] + 0.005
      && centro[1] >= a.riquadro[1] - 0.005 && centro[1] <= a.riquadro[3] + 0.005);
    await lidarAttorno(base0, centro, giro);
    if (giro !== S.giro) return;
    const pr = E.proiezione(centro[0], centro[1]), visti = new Map();
    for (const a of vicini) {
      const base = `${base0}${a.base}`, ind = await indice(base);
      if (giro !== S.giro) return;
      const elenco = ind && Array.isArray(ind.nomi_celle) ? new Set(ind.nomi_celle) : null;
      const nomi = nomiCelle(ind && ind.cella, centro[0], centro[1]).filter((n) => !elenco || elenco.has(n)).slice(0, CELLE_MAX);
      const celle = await Promise.all(nomi.map((n) => cella(base, n)));
      if (giro !== S.giro) return;
      for (const x of celle) for (const f of x.features || []) {
        const id = String(f.properties && f.properties.id);
        if (!visti.has(id) && f.geometry) visti.set(id, [f, a]);
      }
    }
    const corpi = [];
    for (const [f, a] of visti.values()) {
      const k = aCorpo(f, pr, a);
      if (k && k.gronda > 0) corpi.push(pianiDaVisure(tetto(k, pr)));
    }
    S.stato.proj = pr;
    S.stato.vicini = corpi;
    S.stato.corpi = corpiDelleSedi(corpi);
    sole();
    V.aggiorna();
  }
  function sole() {
    const c = S.centro;
    if (!c || Date.now() - S.sole < 60000) return;
    S.sole = Date.now();
    try { const s = E.sole(new Date(), c[1], c[0]); V.impostaSole({ azimut: s.azimut, altezza: s.altezza, data: new Date() }); } catch { /* sole predefinito */ }
  }

  let attesa = 0;
  function spostata() {
    if (A.stato.modo !== "modello") return;
    clearTimeout(attesa);
    attesa = setTimeout(() => carica().catch((e) => { S.errore = String(e && e.message ? e.message : e); }), 150);
  }
  function modo() {
    collega();
    mostraComandi();
    S.stato.in3d = A.stato.modo === "modello";
    if (!S.stato.in3d) { V.aggiorna(); V.verifica(true); filtri(); return; }
    S.centro = null;
    spostata();
  }
  window.AURA_MODELLO = { modo, spostata, filtri, tegola: () => S.tegola, falde: F, info: () => ({ ...V.info(), corpiCaricati: S.stato.vicini.length,
    corpiSedi: S.stato.corpi.length, tetti: S.tetti, scelti: nScelti(), modificabile: S.modificabile, tegola: S.tegola,
    lidar: S.lidar ? S.lidar.size : 0, conTetto: S.stato.vicini.filter((c) => c.tettoStimato).length,
    fonti: S.stato.vicini.reduce((o, c) => ({ ...o, [c.fonteTetto]: (o[c.fonteTetto] || 0) + 1 }), {}), errore: S.errore }), _S: S };
})();
