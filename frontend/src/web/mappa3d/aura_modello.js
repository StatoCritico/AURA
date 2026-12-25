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
  const A = window.AURA_MAPPA, E = window.EUGENIO_EDIFICI, V = window.EUGENIO_VISTA3D, TT = window.AURA_TETTI, CC = window.AURA_CORPI;
  if (!A || !E || !V || !TT || !CC) return;
  const SPOSTAMENTO = 120, ZOOM = 15;
  const COLORE_SEDI = "#1e88e5", COLORE_EDIFICI = "#b9b2a8";
  const S = { stato: { proj: null, corpi: [], vicini: [], in3d: false, pubbliciNascosti: [] }, centro: null,
    collegata: false, tetti: "stimati", giro: 0, sole: 0, errore: null,
    // tetti scelti dagli utenti (dal server), LiDAR di EuGEnio, tegola
    scelti: {}, sceltiCaricati: false, modificabile: false,
    tegola: false, forma: "auto", inclinazione: 22, quarti: 0, inCorso: false, conFalde: false,   // conFalde: migrazione 0149
    attivo: null, daSostituire: null };                      // quarti: giri di «Ruota»; ultimo edificio a cui la tegola ha dato il tetto; falde a mano da confermare
  const MODI_TETTI = ["stimati", "scelti", "piani"];
  const NOMI_MODI_TETTI = { stimati: "Tetti: scelti e stimati", scelti: "Tetti: solo scelti", piani: "Tetti: tutti piani" };
  const FORME = { auto: "automatica", capanna: "a capanna", padiglione: "a padiglione", monofalda: "a una falda", piano: "piano" };
  const FORMA_GIRA = ["auto", "capanna", "monofalda"];
  const CURSORE_TEGOLA = `url("data:image/svg+xml,${encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="28" height="28" viewBox="0 0 24 24"><path d="M3 12.2 12 7l9 5.2-9 5.2z" fill="#c4572e" stroke="#fff" stroke-width="1.4" stroke-linejoin="round"/><path d="M3 12.2v2.4l9 5.2 9-5.2v-2.4" fill="none" stroke="#fff" stroke-width="1.4" stroke-linejoin="round"/><path d="M1 1h5M1 1v5" stroke="#111" stroke-width="1.6"/></svg>')}") 1 1, crosshair`;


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
  // corpi e tetti attorno al centro (aura_corpi.js, gli stessi del visualizzatore BIM)
  const CORPI = CC.crea({ scelti: () => S.scelti, tetti: () => S.tetti, bozza: (k) => F.bozza(k) });
  const { tetto, tettoScelto } = CORPI;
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

  // ------------------------------------------------------------------ tetti (applicaTettoStimato di edificio3d.js, 10/12/2026)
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
    const x = await CORPI.attorno(base0, archivi, centro, () => giro === S.giro);
    if (!x) return;
    const pr = x.proj, corpi = x.corpi.map(pianiDaVisure);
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
    lidar: CORPI.lidar() ? CORPI.lidar().size : 0, conTetto: S.stato.vicini.filter((c) => c.tettoStimato).length,
    fonti: S.stato.vicini.reduce((o, c) => ({ ...o, [c.fonteTetto]: (o[c.fonteTetto] || 0) + 1 }), {}), errore: S.errore }), _S: S };
})();
