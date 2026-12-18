"use strict";
// Vista 3D con three.js dentro MapLibre (10/12/2026, decisione di Paolo: supera «Modelli 3D resta com'è» del 30/11 e
// «tetti tutti piani» del 09/11 c). Solo Territorio › Modelli 3D (modelli3d.html, <main data-vista3d="three">): le pagine
// di Edificio e Fotovoltaico non caricano questo file e restano con le estrusioni di MapLibre.
//
// Cosa fa:
//  - un livello «custom» di MapLibre (id «vista3d») disegna con three.js (lib/three/, MIT) l'edificio scelto e i vicini
//    caricati per il 3D (stato.corpi + stato.vicini di edificio3d.js, entro ~300 m), solo da vicino (zoom ≥ 15); fuori
//    restano le estrusioni («fill-extrusion») di MapLibre, che per i corpi disegnati qui si nascondono con un filtro;
//  - muri dalla quota al piede fino al tetto, chiusi fino alle falde (timpani); tetti inclinati veri dalle falde del corpo
//    (c.falde3d: poligoni 3D dal DSM, rotta del server; altrimenti c.falde stimate dal colmo DBTR con faldeStimate), piani
//    senza falde; forme qualsiasi (le falde si triangolano una per una);
//  - finestre ipotetiche con uno shader procedurale scritto da zero (niente texture): per ogni piano superficie finestrata =
//    superficie in pianta del corpo ÷ 8 (rapporto aeroilluminante del DM 5/7/1975), finestre di 1,20 × 1,50 m con il davanzale
//    a 0,90 m, a passo regolare e centrate nelle campate dei soli lati esposti (non in aderenza ad altre sagome), quota
//    vetrata della facciata al più del 35 %; al piano terra il 40 % delle finestre arriva a terra (porte-finestre e vetrine,
//    scelta fissa dal numero della campata); niente finestre su capannoni, tettoie, edifici industriali, monumentali (DBSN
//    edifc_mon = 01) e luoghi di culto; marcapiani leggeri; sotto il pixel il disegno diventa la sua media (niente
//    sfarfallio);
//  - luce del sole (impostaSole: azimut da nord e altezza in gradi), ombre portate sui volumi (shadow map, ricalcolata solo
//    quando cambiano il sole o gli edifici) e, con la mappa piatta, anche a terra; con il terreno 3D a terra restano le
//    ombre di oggi (ombre() di edificio3d.js). Sotto −2° le finestre cominciano ad accendersi, sotto −6° (fine del
//    crepuscolo civile) sono accese (luce gialla calda), circa il 30 % resta spento (scelta fissa per finestra);
//  - un livello «pick3d» invisibile (fill-extrusion con opacità 0) con le sagome dei corpi disegnati: il clic e
//    Maiuscolo + clic della pagina lo trovano con queryRenderedFeatures come prima.
//
// Collegamento con edificio3d.js (poche righe là): collega(mappa, api) dopo la creazione della mappa, aggiorna() a ogni
// ridisegno, nascosti() nei filtri delle estrusioni, impostaSole() da ombre(). Per gli altri: window.EUGENIO_VISTA3D.
//   impostaSole({ azimut, altezza, data })   gradi, azimut da nord in senso orario; data facoltativa (solo ricordata)
//   info()                                   stato per le prove e per la pagina (attiva, corpi, finestre, notte…)
(function () {
  const ZOOM_MIN = 15;                       // sotto: solo le estrusioni di MapLibre
  const RAGGIO_MAX = 320;                    // m dal centro del 3D (edificio scelto o centro della zona generata)
  const LARG = 1.2, ALT = 1.5, DAV = 0.9;    // finestra 1,20 × 1,50 m, davanzale a 0,90 m
  const RAPPORTO = 1 / 8;                    // DM 5/7/1975: superficie finestrata ≥ 1/8 del pavimento
  const VETRATA_MAX = 0.35, PORTE_TERRA = 0.4, SPENTE = 0.3;
  const CAMPATA_MIN = LARG + 0.8;            // finestra più un pilastrino di 0,80 m
  const SOTTO = 3;                           // m di muro sotto il piede con il terreno 3D (niente edifici sospesi)
  const COLORE_OSM = "#9a6440", FONDO_RETINO = "rgb(214,210,218)", RETINO = "#c2185b";
  // tipi senza finestre: capannoni, tettoie, industriali e simili; monumentali e luoghi di culto
  const SENZA_FINESTRE = /capannon|industrial|produttiv|tettoi|hangar|magazzin|deposit|silos|serra|stall[ae]|fienil|cabina|impiant|baracc|box auto|autorimess|garage/i;
  const MONUMENTALI = /chies|cattedral|basilic|duomo|santuari|oratori|cappell|monaster|convent|abbazi|pieve|battister|campanil|culto|moschea|sinagog|tempio|monumental|castell/i;

  const S = {
    mappa: null, api: null, T: null, promessa: null, errore: null, strato: false, renderer: null, scena: null, camera: null,
    mesh: null, suolo: null, luce: null, ambiente: null, materiale: null, uniformi: null, modello: null,
    sole: { azimut: 160, altezza: 45, data: null }, finestre: true, attiva: false, disegnati: [], edifici: [],
    corpi: [], conteggi: { corpi: 0, finestre: 0, senza: [], con: [] }, firma: "", quote: [], terreno: false, raggio: 100,
    sporco: true, attesa: 0,
  };

  // ------------------------------------------------------------------ sole e notte
  function notte(altezza) { return Math.min(1, Math.max(0, (-2 - altezza) / 4)); }   // 0 sopra −2°, 1 sotto −6°
  function impostaSole(o = {}) {
    const az = Number(o.azimut), al = Number(o.altezza);
    if (Number.isFinite(az)) S.sole.azimut = ((az % 360) + 360) % 360;
    if (Number.isFinite(al)) S.sole.altezza = Math.max(-90, Math.min(90, al));
    S.sole.data = o.data instanceof Date ? o.data : o.data ? new Date(o.data) : S.sole.data;
    applicaSole();
    if (S.mappa) S.mappa.triggerRepaint();
    return { ...S.sole, notte: notte(S.sole.altezza) };
  }
  function applicaSole() {
    if (!S.luce) return;
    const g = Math.PI / 180, a = S.sole.azimut * g, h = Math.max(S.sole.altezza, 0) * g;
    // direzione verso il sole nel sistema della scena: x est, y sud (come le coordinate di Mercatore), z in alto
    const d = [Math.sin(a) * Math.cos(h), -Math.cos(a) * Math.cos(h), Math.sin(h)];
    const R = S.raggio + 60;
    S.luce.position.set(d[0] * (R + 400), d[1] * (R + 400), d[2] * (R + 400));
    S.luce.target.position.set(0, 0, 0);
    const giorno = Math.min(1, Math.max(0, S.sole.altezza / 12));       // luce piena da 12° sopra l'orizzonte
    const nt = notte(S.sole.altezza);
    S.luce.intensity = S.sole.altezza > 0 ? 0.6 + 1.6 * giorno : 0;
    S.luce.castShadow = S.sole.altezza > 0.5;
    S.ambiente.intensity = 1.25 - 0.35 * (1 - giorno) - 0.3 * nt;
    if (S.uniformi) S.uniformi.uNotte.value = nt;
    const c = S.luce.shadow.camera;
    c.left = -R; c.right = R; c.top = R; c.bottom = -R; c.near = 1; c.far = 2 * R + 900;
    c.updateProjectionMatrix();
    if (S.renderer) S.renderer.shadowMap.needsUpdate = true;
  }

  // ------------------------------------------------------------------ dati dei corpi
  const vuota = () => ({ type: "FeatureCollection", features: [] });
  const finito = (v) => v !== null && v !== undefined && v !== "" && Number.isFinite(+v);
  function areaSegno(r) { let s = 0; for (let i = 0; i < r.length; i++) { const a = r[i], b = r[(i + 1) % r.length]; s += a[0] * b[1] - b[0] * a[1]; } return s / 2; }
  function aperto(r) { const o = r.slice(); while (o.length > 1 && o[0][0] === o[o.length - 1][0] && o[0][1] === o[o.length - 1][1]) o.pop(); return o; }
  // piani del corpo: corpo.piani come oggetto { n, interpiano, piano_terra, fonte, motivo } (contratto del 10/12/2026; qui
  // c.pianiDato, perché c.piani resta il numero della tabella), poi EUGENIO_EDIFICI.pianiCorpo o pianiStimati (aggiunte da un
  // altro lavoro in fondo a edifici_calcoli.js), altrimenti il SEGNAPOSTO qui sotto. n null = monumento o luogo di culto:
  // niente finestre
  function pianiDi(c) {
    const E = window.EUGENIO_EDIFICI, g = +c.gronda || 3;
    const oggetto = (p) => p && typeof p === "object" && !Array.isArray(p);
    const valido = (p) => oggetto(p) && +p.n >= 1 && +p.interpiano > 1.5 && +p.interpiano < 12;
    let p = oggetto(c.pianiDato) ? c.pianiDato : oggetto(c.piani) ? c.piani : null;
    if (oggetto(p) && p.n === null) return { n: 0, interpiano: g, piano_terra: g, fonte: p.fonte || "dato", nessuno: p.motivo || "monumento o luogo di culto" };
    for (const f of ["pianiCorpo", "pianiStimati"]) {
      if (valido(p) || !E || typeof E[f] !== "function") continue;
      try { let q = E[f](c); if (oggetto(q) && q.n === undefined && "piani" in q) q = { ...q, n: q.piani };   // pianiCorpo: { piani, … }
        if (oggetto(q) && q.n === null) return { n: 0, interpiano: g, piano_terra: g, fonte: q.fonte || f, nessuno: q.motivo || "monumento o luogo di culto" }; p = q; } catch { p = null; }
    }
    if (valido(p)) {
      const n = Math.round(+p.n), ip = +p.interpiano, pt = finito(p.piano_terra) && +p.piano_terra > 1.5 ? +p.piano_terra : ip;
      return { n, interpiano: ip, piano_terra: pt, fonte: p.fonte || "stima" };
    }
    // SEGNAPOSTO (10/12/2026), da togliere quando c'è pianiStimati: un piano ogni 3 m di gronda (o i piani del corpo)
    const n = finito(c.piani) && +c.piani >= 1 ? Math.round(+c.piani) : Math.max(1, Math.round(g / 3));
    return { n, interpiano: g / n, piano_terra: g / n, fonte: "segnaposto" };
  }
  function testoCorpo(c) {
    return [c.uso, c.tipo_edificio, c.destinazione, c.nome, c.edi_uso, c.edi_ty, c.building].filter(Boolean).join(" ");
  }
  // perché un corpo non ha finestre (null = le ha)
  function senzaFinestre(c) {
    const t = testoCorpo(c);
    if (String(c.edifc_mon || "").padStart(2, "0") === "01") return "monumentale (DBSN)";
    if (MONUMENTALI.test(t)) return "monumentale o luogo di culto";
    if (SENZA_FINESTRE.test(t) || ["capannone", "palestra", "industriale"].includes(String(c.uso || "").toLowerCase())) return "capannone, tettoia o edificio produttivo";
    if (!(+c.gronda >= 2.5)) return "corpo basso";
    return null;
  }
  // falde del corpo in metri locali (stato.proj) con la quota di ogni vertice sopra il piede: dal DSM (c.falde3d) o dai
  // piani inclinati stimati (c.falde con alto, basso e orientamento)
  function faldeDi(c) {
    const out = [];
    if (Array.isArray(c.falde3d) && c.falde3d.length) {
      for (const a of c.falde3d) {
        const pts = aperto(a).filter((q) => q.length >= 3 && q.every(Number.isFinite));
        if (pts.length < 3) continue;
        out.push({ pts, z: piano(pts) });
      }
      if (out.length) return out;
    }
    for (const f of c.falde || []) {
      if (!(f.pendenza >= 2) || !finito(f.alto) || !finito(f.basso) || !Array.isArray(f.ring)) continue;
      const r = aperto(f.ring);
      if (r.length < 3) continue;
      const az = (+f.orientamento || 0) * Math.PI / 180, d = [Math.sin(az), Math.cos(az)];
      const s = r.map((q) => q[0] * d[0] + q[1] * d[1]), s0 = Math.min(...s), s1 = Math.max(...s);
      const z = (q) => (s1 - s0 < 1e-6 ? +f.alto : +f.basso + (s1 - (q[0] * d[0] + q[1] * d[1])) / (s1 - s0) * (+f.alto - +f.basso));
      out.push({ pts: r.map((q) => [q[0], q[1], z(q)]), z });
    }
    return out;
  }
  // piano ai minimi quadrati z = a x + b y + c per i vertici 3D (quota fuori dai vertici: lungo i muri)
  function piano(pts) {
    const n = pts.length, mx = pts.reduce((s, q) => s + q[0], 0) / n, my = pts.reduce((s, q) => s + q[1], 0) / n, mz = pts.reduce((s, q) => s + q[2], 0) / n;
    let xx = 0, xy = 0, yy = 0, xz = 0, yz = 0;
    for (const q of pts) { const x = q[0] - mx, y = q[1] - my, z = q[2] - mz; xx += x * x; xy += x * y; yy += y * y; xz += x * z; yz += y * z; }
    const det = xx * yy - xy * xy;
    const a = Math.abs(det) < 1e-9 ? 0 : (xz * yy - yz * xy) / det, b = Math.abs(det) < 1e-9 ? 0 : (yz * xx - xz * xy) / det;
    return (q) => mz + a * (q[0] - mx) + b * (q[1] - my);
  }
  function distanzaPoligono(p, r) {
    if (dentro(p, r)) return 0;
    let d = Infinity;
    for (let i = 0; i < r.length; i++) {
      const a = r[i], b = r[(i + 1) % r.length], ex = b[0] - a[0], ey = b[1] - a[1], l2 = ex * ex + ey * ey || 1e-12;
      const t = Math.max(0, Math.min(1, ((p[0] - a[0]) * ex + (p[1] - a[1]) * ey) / l2));
      d = Math.min(d, Math.hypot(a[0] + t * ex - p[0], a[1] + t * ey - p[1]));
    }
    return d;
  }
  function dentro(p, r) {
    let d = false;
    for (let i = 0, j = r.length - 1; i < r.length; j = i++) {
      const a = r[i], b = r[j];
      if ((a[1] > p[1]) !== (b[1] > p[1]) && p[0] < (b[0] - a[0]) * (p[1] - a[1]) / (b[1] - a[1]) + a[0]) d = !d;
    }
    return d;
  }
  // quota del tetto sopra un punto (lungo i muri): la falda che lo contiene o lo tocca (la più alta), altrimenti la gronda
  function quotaTetto(p, falde, gronda) {
    let z = -Infinity;
    for (const f of falde) if (distanzaPoligono(p, f.pts) < 0.2) z = Math.max(z, f.z(p));
    return Number.isFinite(z) ? Math.max(z, 0.2) : gronda;
  }
  // tratti dei lati in aderenza ad altre sagome (stesso edificio o vicini): intervalli [t0, t1] in metri lungo il lato
  function coperti(a, b, altri) {
    const L = Math.hypot(b[0] - a[0], b[1] - a[1]);
    if (L < 1e-6) return [];
    const ux = (b[0] - a[0]) / L, uy = (b[1] - a[1]) / L, iv = [];
    for (const o of altri) for (const r of o.anelli) for (let i = 0; i < r.length; i++) {
      const c = r[i], d = r[(i + 1) % r.length], l2 = Math.hypot(d[0] - c[0], d[1] - c[1]);
      if (l2 < 1e-6) continue;
      const vx = (d[0] - c[0]) / l2, vy = (d[1] - c[1]) / l2;
      if (Math.abs(ux * vy - uy * vx) > 0.087) continue;                           // non paralleli (5°)
      if (Math.abs((c[0] - a[0]) * uy - (c[1] - a[1]) * ux) > 0.3) continue;       // non sulla stessa retta (30 cm)
      const t1 = (c[0] - a[0]) * ux + (c[1] - a[1]) * uy, t2 = (d[0] - a[0]) * ux + (d[1] - a[1]) * uy;
      const lo = Math.max(0, Math.min(t1, t2)), hi = Math.min(L, Math.max(t1, t2));
      if (hi - lo > 0.05) iv.push([lo, hi]);
    }
    iv.sort((x, y) => x[0] - y[0]);
    const m = [];
    for (const x of iv) { if (m.length && x[0] <= m[m.length - 1][1] + 0.3) m[m.length - 1][1] = Math.max(m[m.length - 1][1], x[1]); else m.push([...x]); }
    return m;
  }
  // indice a griglia dei corpi (riquadri di 25 m) per cercare i confinanti
  function griglia(corpi, lato = 25) {
    const g = new Map(), k = (i, j) => `${i}_${j}`;
    corpi.forEach((c) => {
      const b = c.riq;
      for (let i = Math.floor(b[0] / lato); i <= Math.floor(b[2] / lato); i++)
        for (let j = Math.floor(b[1] / lato); j <= Math.floor(b[3] / lato); j++) { const q = k(i, j); if (!g.has(q)) g.set(q, []); g.get(q).push(c); }
    });
    return (b) => {
      const out = new Set();
      for (let i = Math.floor((b[0] - 0.5) / lato); i <= Math.floor((b[2] + 0.5) / lato); i++)
        for (let j = Math.floor((b[1] - 0.5) / lato); j <= Math.floor((b[3] + 0.5) / lato); j++) (g.get(k(i, j)) || []).forEach((c) => out.add(c));
      return [...out];
    };
  }

  // ------------------------------------------------------------------ colori
  function lineare(css) {
    const T = S.T, c = new T.Color();
    try { c.setStyle(css); } catch { c.setStyle("#888888"); }      // setStyle porta il colore sRGB nello spazio lineare
    return [c.r, c.g, c.b];
  }
  function mescola(a, b, t) { return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t]; }
  const scala = (a, k) => [a[0] * k, a[1] * k, a[2] * k];

  // ------------------------------------------------------------------ geometria
  // tutto in metri «di Mercatore» attorno all'origine (x est, y sud come Mercatore, z in alto). I triangoli si scrivono
  // antiorari visti da fuori in un sistema con y verso nord: con y verso sud diventano orari, e la matrice di MapLibre (che
  // a sua volta rovescia l'asse y) li rimette antiorari sullo schermo; le normali calcolate da three.js vanno quindi
  // rovesciate (ricostruisci)
  function costruisci() {
    const st = S.api.stato, E = window.EUGENIO_EDIFICI, T = S.T;
    const pr = st.proj;
    if (!pr) return null;
    const [lon0, lat0] = pr.indietro([0, 0]);
    const merc = (lon, lat) => [(lon + 180) / 360, (180 - 180 / Math.PI * Math.log(Math.tan(Math.PI / 4 + lat * Math.PI / 360))) / 360];
    const [ox, oy] = merc(lon0, lat0);
    const s = 1 / (2 * Math.PI * 6371008.8 * Math.cos(lat0 * Math.PI / 180));    // unità di Mercatore per metro all'origine (raggio di MapLibre)
    const xy = (p) => { const ll = pr.indietro(p), m = merc(ll[0], ll[1]); return [(m[0] - ox) / s, (m[1] - oy) / s]; };
    S.modello = { ox, oy, s };
    const scelti = new Set((st.corpi || []).map((c) => c.id));
    const pubblici = new Set((st.pubbliciNascosti || []).map(String));
    const col = S.api.colori();
    const cPrim = lineare(col.primario), cEd = lineare(col.edifici), cOsm = lineare(COLORE_OSM), cRet = lineare(FONDO_RETINO);
    const cVetroShed = lineare("#7f9db3");
    const cSud = lineare("#f4a261"), cMezzo = lineare("#9c89b8"), cNord = lineare("#457b9d");
    const tutti = [...(st.corpi || []), ...(st.vicini || [])].filter((c) => c && Array.isArray(c.ring) && c.ring.length >= 3 && +c.gronda > 0
      && Math.hypot(...E.centroide(c.ring)) <= RAGGIO_MAX);
    const visti = new Set(), corpi = [];
    const voce = (c, ring, buchi, gronda, falde, piani) => {
      const xs = ring.map((q) => q[0]), ys = ring.map((q) => q[1]);
      return { c, ring, buchi, anelli: [ring, ...buchi], riq: [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)], gronda, falde, piani };
    };
    for (const c of tutti) {
      if (visti.has(c.id)) continue;
      visti.add(c.id);
      const ring = aperto(c.ring), buchi = (c.buchi || []).map(aperto).filter((b) => b.length >= 3);
      // sagoma divisa in pezzi dove il rilievo cambia quota (c.pezzi, dalla rotta del server): un volume per pezzo, con la
      // sua gronda, il suo tetto e i suoi piani (calcolati sull'area del pezzo); le pareti tra i pezzi sono in aderenza
      if (Array.isArray(c.pezzi) && c.pezzi.length >= 2) {
        const faldeCorpo = faldeDi(c);
        for (const q of c.pezzi) {
          const r = aperto(q.ring);
          if (r.length < 3 || !(+q.gronda > 0)) continue;
          let f = Array.isArray(q.falde3d) && q.falde3d.length ? faldeDi({ falde3d: q.falde3d }) : [];
          if (!f.length) f = faldeCorpo.filter((x) => dentro(E.centroide(x.pts.map((v) => [v[0], v[1]])), r));
          if (!f.length && Number.isFinite(+q.colmo) && +q.colmo > +q.gronda + 0.3 && q.forma !== "piano" && E.faldeStimate) {
            const st2 = E.faldeStimate({ ring: r, buchi: [], gronda: +q.gronda, colmo: +q.colmo }, q.forma || null);
            if (st2) f = faldeDi({ falde: st2.falde });
          }
          if (q.forma === "piano") f = [];
          const pz = { ...c, ring: r, buchi: [], gronda: +q.gronda, piani: null, pianiDato: q.piani || null, pezzi: null };
          corpi.push({ ...voce(c, r, [], +q.gronda, f, pianiDi(pz)), volumi: q.volumi || [], appoggio: q.appoggio || c.appoggio || null });
        }
        continue;
      }
      corpi.push({ ...voce(c, ring, buchi, +c.gronda, faldeDi(c), pianiDi(c)), volumi: c.volumi || [], appoggio: c.appoggio || null });
    }
    const vicini = griglia(corpi);
    const terreno = S.terreno, sotto = terreno ? SOTTO : 0;
    // buffer (senza indici): posizione, colore, facciata (u, v), campata (u0, larghezza, numero, segni), piani
    const P = [], C = [], F = [], K = [], N = [], Q = [];
    // (10/12/2026 sera, Paolo: «ci sono, ma non si leggono… anche se l'inquadratura è dall'alto») contorni delle falde:
    // colmi, displuvi, compluvi e gronde come linee scure sopra il tetto (posizione, colore, corpo)
    const LP = [], LC = [], LQ = [];
    let finestre = 0, raggio = 50;
    const senza = [], con = [];
    corpi.forEach((x, ib) => {
      const c = x.c, gronda = x.gronda, seme = (ib * 37) % 251;     // seme piccolo: esatto anche nei float dello shader
      const scelto = scelti.has(c.id), ret = !scelto && pubblici.has(String(c.edificio || c.id));
      const osm = S.api.osm(c);
      const base = scelto ? cPrim : ret ? cRet : osm ? cOsm : cEd;
      const falde = x.falde;
      const pp = x.piani, motivo = pp.n < 1 ? pp.nessuno
        : /^(shed|capanne_ripetute|botte|botti_ripetute)$/.test(c.formaRilievo || "") ? "capannone (tetto a shed, a capanne o a botte)" : senzaFinestre({ ...c, gronda });
      if (motivo) { if (!senza.includes(c.id)) senza.push(c.id); } else if (!con.includes(c.id)) con.push(c.id);
      const piani = [pp.n, pp.interpiano, pp.piano_terra, gronda];
      // finestre del corpo: passo dalle aree (1/8 della pianta per piano) e dalla lunghezza dei lati esposti
      const lati = [];
      const ccw = areaSegno(x.ring) > 0;
      x.anelli.forEach((r, k) => {
        for (let i = 0; i < r.length; i++) {
          let a = r[i], b = r[(i + 1) % r.length];
          // verso con l'esterno a destra: anello esterno antiorario, fori orari
          const esterno = k === 0 ? ccw : areaSegno(r) < 0;
          if (!esterno) [a, b] = [b, a];
          const L = Math.hypot(b[0] - a[0], b[1] - a[1]);
          if (L < 0.05) continue;
          const altri = vicini([Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[0], b[0]), Math.max(a[1], b[1])]).filter((y) => y !== x);
          const cop = coperti(a, b, altri);
          // tratti esposti (complemento dei coperti), solo quelli lunghi almeno una campata
          const esp = [];
          let t = 0;
          for (const [lo, hi] of cop) { if (lo - t >= CAMPATA_MIN) esp.push([t, lo]); t = Math.max(t, hi); }
          if (L - t >= CAMPATA_MIN) esp.push([t, L]);
          // tetto a una falda appoggiato a un vicino: sul lato alto (azimut appoggio.lato, ±45°) niente finestre
          const azEst = (Math.atan2(b[1] - a[1], -(b[0] - a[0])) * 180 / Math.PI + 360) % 360;   // normale esterna (dy, −dx)
          const lato = x.appoggio && finito(x.appoggio.lato) ? +x.appoggio.lato : null;
          const cieco = lato !== null && Math.abs(((azEst - lato + 540) % 360) - 180) < 45;
          lati.push({ a, b, L, cop, esp: cieco ? [] : esp });
        }
      });
      const Lesp = lati.reduce((s2, l) => s2 + l.esp.reduce((q, e) => q + e[1] - e[0], 0), 0);
      const A = E.areaCorpo({ ring: x.ring, buchi: x.buchi });
      const nPiano = A * RAPPORTO / (LARG * ALT);                       // finestre per piano
      const passo = motivo || Lesp < CAMPATA_MIN || nPiano <= 0 ? 0
        : Math.max(Lesp / nPiano, CAMPATA_MIN, LARG * ALT / (VETRATA_MAX * Math.max(pp.interpiano, 2.4)));
      // quote dei vertici del tetto per i muri: punti delle falde sul lato e incroci con i lati delle falde
      const zTetto = (p) => (falde.length ? quotaTetto(p, falde, gronda) : gronda);
      for (const l of lati) {
        const ux = (l.b[0] - l.a[0]) / l.L, uy = (l.b[1] - l.a[1]) / l.L;
        const ts = new Set([0, l.L]);
        l.cop.forEach(([lo, hi]) => { ts.add(lo); ts.add(hi); });
        l.esp.forEach(([lo, hi]) => { ts.add(lo); ts.add(hi); });
        for (const f of falde) {
          for (let i = 0; i < f.pts.length; i++) {
            const p = f.pts[i], q = f.pts[(i + 1) % f.pts.length];
            const t = (p[0] - l.a[0]) * ux + (p[1] - l.a[1]) * uy, d = Math.abs((p[0] - l.a[0]) * uy - (p[1] - l.a[1]) * ux);
            if (d < 0.1 && t > 0.02 && t < l.L - 0.02) ts.add(t);
            // incrocio del lato della falda con il muro
            const ex = q[0] - p[0], ey = q[1] - p[1], den = ux * ey - uy * ex;
            if (Math.abs(den) > 1e-9) {
              const wx = p[0] - l.a[0], wy = p[1] - l.a[1];
              const tt = (wx * ey - wy * ex) / den, ss = (wx * uy - wy * ux) / den;
              if (ss > 0 && ss < 1 && tt > 0.02 && tt < l.L - 0.02) ts.add(tt);
            }
          }
        }
        const tl = [...ts].sort((p, q) => p - q).filter((t, i, v) => i === 0 || t - v[i - 1] > 0.02);
        const pt = (t) => [l.a[0] + ux * t, l.a[1] + uy * t];
        for (let i = 0; i + 1 < tl.length; i++) {
          const t0 = tl[i], t1 = tl[i + 1], tm = (t0 + t1) / 2;
          const p0 = pt(t0), p1 = pt(t1), z0 = zTetto(p0), z1 = zTetto(p1);
          const e = l.esp.find(([lo, hi]) => tm > lo && tm < hi);
          let camp = [0, 0, 0, 0];
          if (e && passo > 0) {
            const nb = Math.floor((e[1] - e[0]) / passo);
            if (nb >= 1) camp = [e[0], (e[1] - e[0]) / nb, nb, 1];
          }
          const segni = camp[3] + (ret ? 2 : 0) + 4 * seme;
          const g0 = xy(p0), g1 = xy(p1);
          // quadrilatero del muro (esterno a destra di a→b: antiorario visto da fuori)
          const v = [[g0, -sotto, t0], [g1, -sotto, t1], [g1, z1, t1], [g0, z0, t0]];
          for (const j of [0, 1, 2, 0, 2, 3]) {
            const [g, z, u] = v[j];
            P.push(g[0], g[1], z); C.push(...base); F.push(u, z); K.push(camp[0], camp[1], camp[2], segni); N.push(...piani); Q.push(ib);
          }
        }
        // finestre contate per la legenda e le prove (campate × piani che ci stanno sotto la gronda)
        if (passo > 0) l.esp.forEach(([lo, hi]) => { const nb = Math.floor((hi - lo) / passo); finestre += nb * pianiConFinestre(pp, gronda); });
      }
      // tetto: falde inclinate (colore per orientamento sull'edificio scelto, come nella legenda) o piano alla gronda
      const tetto = (pts3, colore, contorno = false) => {
        const g2 = pts3.map((q) => xy([q[0], q[1]]));
        if (contorno) {
          const cl = scala(colore, 0.3);
          for (let i = 0; i < g2.length; i++) {
            const j = (i + 1) % g2.length;
            LP.push(g2[i][0], g2[i][1], pts3[i][2] + 0.08, g2[j][0], g2[j][1], pts3[j][2] + 0.08);
            LC.push(...cl, ...cl); LQ.push(ib, ib);
          }
        }
        let tri;
        try { tri = T.ShapeUtils.triangulateShape(g2.map((q) => new T.Vector2(q[0], q[1])), []); } catch { tri = []; }
        for (const t of tri) {
          const [i0, i1, i2] = t, a2 = (g2[i1][0] - g2[i0][0]) * (g2[i2][1] - g2[i0][1]) - (g2[i2][0] - g2[i0][0]) * (g2[i1][1] - g2[i0][1]);
          for (const j of a2 <= 0 ? [i0, i1, i2] : [i0, i2, i1]) {
            P.push(g2[j][0], g2[j][1], pts3[j][2]); C.push(...colore); F.push(g2[j][0], g2[j][1]); K.push(0, 0, 0, (ret ? 2 : 0) + 4 * seme); N.push(0, 0, 0, gronda); Q.push(ib);
          }
        }
      };
      const tettoPiano = (z) => {
        const g2 = x.ring.map(xy), fori = x.buchi.map((b) => b.map(xy));
        let tri;
        try { tri = T.ShapeUtils.triangulateShape(g2.map((q) => new T.Vector2(q[0], q[1])), fori.map((b) => b.map((q) => new T.Vector2(q[0], q[1])))); } catch { tri = []; }
        const tuttiP = g2.concat(...fori);
        for (const t of tri) {
          const [i0, i1, i2] = t, a2 = (tuttiP[i1][0] - tuttiP[i0][0]) * (tuttiP[i2][1] - tuttiP[i0][1]) - (tuttiP[i2][0] - tuttiP[i0][0]) * (tuttiP[i1][1] - tuttiP[i0][1]);
          for (const j of a2 <= 0 ? [i0, i1, i2] : [i0, i2, i1]) {
            P.push(tuttiP[j][0], tuttiP[j][1], z); C.push(...scala(base, 0.93)); F.push(tuttiP[j][0], tuttiP[j][1]); K.push(0, 0, 0, (ret ? 2 : 0) + 4 * seme); N.push(0, 0, 0, gronda); Q.push(ib);
          }
        }
      };
      if (falde.length) {
        // sotto le falde un piano appena sotto la gronda: chiude i buchi se le falde non coprono tutta la pianta
        tettoPiano(Math.max(0.1, gronda - 0.3));
        for (const f of falde) {
          const pts = f.pts, n = normale(pts), az = Math.atan2(n[0], n[1]);
          // chiaroscuro fisso per orientamento, come le carte del rilievo (luce da nord-ovest): dall'alto le falde si
          // distinguono anche col sole alto; più marcato sulle falde ripide, niente sui tetti quasi piani
          const pend = Math.atan2(Math.hypot(n[0], n[1]), Math.abs(n[2]) || 1e-9), k = Math.min(1, pend / (20 * Math.PI / 180));
          const luce = 1 + k * (0.22 * Math.cos(az - 1.75 * Math.PI) - 0.08);
          let colore = scala(base, 0.86 * luce);
          if (scelto) {
            const t = (1 - Math.cos(az - Math.PI)) / 2;
            colore = scala(t < 0.5 ? mescola(cSud, cMezzo, t * 2) : mescola(cMezzo, cNord, (t - 0.5) * 2), luce);
          }
          tetto(pts, colore, true);
        }
      } else tettoPiano(gronda);
      // quadrilatero verticale (anche a due facce): muri dei volumi tecnici e chiusure sotto le falde
      const quad = (p0, p1, zb0, zb1, zt0, zt1, colore, dueFacce = false) => {
        const g0 = xy(p0), g1 = xy(p1), L = Math.hypot(p1[0] - p0[0], p1[1] - p0[1]);
        const v = [[g0, zb0, 0], [g1, zb1, L], [g1, zt1, L], [g0, zt0, 0]];
        const ordini = dueFacce ? [[0, 1, 2, 0, 2, 3], [0, 2, 1, 0, 3, 2]] : [[0, 1, 2, 0, 2, 3]];
        for (const o of ordini) for (const j of o) {
          const [g, z, u] = v[j];
          P.push(g[0], g[1], z); C.push(...colore); F.push(u, z); K.push(0, 0, 0, (ret ? 2 : 0) + 4 * seme); N.push(0, 0, 0, gronda); Q.push(ib);
        }
      };
      // falde che non combaciano (facce adattate una per una, ali che finiscono con un timpano contro la falda dell'altra):
      // sotto ogni lato di falda interno alla pianta una chiusura verticale fino al piano di servizio sotto la gronda
      for (const f of falde) for (let i = 0; i < f.pts.length; i++) {
        const p = f.pts[i], q = f.pts[(i + 1) % f.pts.length], m = [(p[0] + q[0]) / 2, (p[1] + q[1]) / 2];
        if (!dentro(m, x.ring) || x.buchi.some((b) => dentro(m, b))) continue;
        if (x.anelli.some((r) => { for (let k = 0; k < r.length; k++) { const a = r[k], b = r[(k + 1) % r.length];
          const ex = b[0] - a[0], ey = b[1] - a[1], l2 = ex * ex + ey * ey || 1e-12, t = Math.max(0, Math.min(1, ((m[0] - a[0]) * ex + (m[1] - a[1]) * ey) / l2));
          if (Math.hypot(a[0] + t * ex - m[0], a[1] + t * ey - m[1]) < 0.3) return true; } return false; })) continue;   // lato sul bordo: c'è il muro
        const zb = Math.max(0.1, gronda - 0.3), z0 = f.z(p), z1 = f.z(q);
        // nello shed il salto tra una striscia e l'altra è la vetrata: colore vetro tenue
        if (Math.max(z0, z1) > zb + 0.05) quad(p, q, zb, zb, Math.max(z0, zb), Math.max(z1, zb), c.formaRilievo === "shed" ? mescola(base, cVetroShed, 0.6) : scala(base, 0.8), true);
      }
      // volumi tecnici sopra i tetti piani (UTA, vani scala, torrini): parallelepipedi, colore un po' più scuro, mai finestre
      for (const vt of x.volumi || []) {
        const r = aperto(vt.ring);
        if (r.length < 3) continue;
        const cc = areaSegno(r) > 0, col = scala(base, 0.72);
        for (let i = 0; i < r.length; i++) {
          let a = r[i], b = r[(i + 1) % r.length];
          if (!cc) [a, b] = [b, a];
          quad(a, b, vt.base, vt.base, vt.alto, vt.alto, col);
        }
        tetto(r.map((q) => [q[0], q[1], vt.alto]), scala(base, 0.8));
      }
      raggio = Math.max(raggio, ...x.ring.map((q) => Math.hypot(q[0], q[1])));
    });
    S.raggio = Math.min(RAGGIO_MAX + 60, raggio);
    S.conteggi = { corpi: corpi.length, finestre, senza, con };
    S.corpi = corpi;
    return { P, C, F, K, N, Q, corpi, LP, LC, LQ };
  }
  function pianiConFinestre(pp, gronda) {
    let n = 0;
    for (let k = 0; k < pp.n; k++) {
      const base = k === 0 ? 0 : pp.piano_terra + (k - 1) * pp.interpiano, hp = k === 0 ? pp.piano_terra : pp.interpiano;
      const y1 = Math.min(DAV + ALT, hp - 0.25);
      if (y1 >= DAV + 0.6 && base + y1 <= gronda - 0.1) n++;
    }
    return n;
  }
  // normale (non normalizzata) verso l'alto di una falda: direzione di discesa = componente orizzontale
  function normale(pts) {
    let nx = 0, ny = 0, nz = 0;
    for (let i = 0; i < pts.length; i++) {
      const a = pts[i], b = pts[(i + 1) % pts.length];
      nx += (a[1] - b[1]) * (a[2] + b[2]); ny += (a[2] - b[2]) * (a[0] + b[0]); nz += (a[0] - b[0]) * (a[1] + b[1]);
    }
    return nz < 0 ? [-nx, -ny, -nz] : [nx, ny, nz];
  }

  // quota del piede di ogni corpo: il terreno 3D sotto il centro (come le estrusioni di MapLibre), 0 con la mappa piatta
  function quote(corpi) {
    const m = S.mappa, E = window.EUGENIO_EDIFICI, pr = S.api.stato.proj;
    return corpi.map((x) => {
      if (!S.terreno) return 0;
      // centro della sagoma intera (anche per i pezzi: stesso piede per tutto il corpo)
      try { const e = m.queryTerrainElevation(pr.indietro(E.centroide(x.c.ring))); return Number.isFinite(e) ? e : 0; } catch { return 0; }
    });
  }

  // ------------------------------------------------------------------ shader delle facciate (onBeforeCompile di Lambert)
  const GLSL_VERTICE = `
attribute vec2 aFac;
attribute vec4 aCamp;
attribute vec4 aPiani;
varying vec2 vFac;
varying vec4 vCamp;
varying vec4 vPiani;`;
  const GLSL_FRAMMENTO = `
uniform float uFinestre;
uniform float uNotte;
varying vec2 vFac;
varying vec4 vCamp;
varying vec4 vPiani;
// numero pseudo-casuale fisso da due interi piccoli (stesso risultato a ogni fotogramma e su ogni scheda video: niente
// seno di numeri grandi, che sui telefoni dà rumore)
float caso(vec2 p) {
  p = floor(p + 0.5);
  float h = mod(p.x * 71.0 + p.y * 113.0 + 17.0, 997.0);
  return fract(h * 0.6180339 + fract(h * h * 0.00731));
}
// fascia [a, b] con i bordi sfumati su f (larghezza del pixel): niente scalini né sfarfallio
float fascia(float x, float a, float b, float f) { return clamp((x - a) / f + 0.5, 0.0, 1.0) * clamp((b - x) / f + 0.5, 0.0, 1.0); }
// x: vetro (0–1), y: vetro acceso, z: marcapiano
vec3 finestre(vec2 fw) {
  float segni = floor(vCamp.w + 0.5);          // interi interpolati: si arrotondano prima di leggerli
  float attive = mod(segni, 2.0) * uFinestre;
  float seme = floor(segni / 4.0);
  float u = vFac.x - vCamp.x, v = vFac.y;
  float w = max(vCamp.y, 0.01), nb = floor(vCamp.z + 0.5);
  float n = floor(vPiani.x + 0.5), ip = max(vPiani.y, 0.5), pt = max(vPiani.z, 0.5), gr = vPiani.w;
  float k = v < pt ? 0.0 : 1.0 + floor((v - pt) / ip);
  float base = k < 0.5 ? 0.0 : pt + (k - 1.0) * ip;
  float hp = k < 0.5 ? pt : ip;
  float vv = v - base;
  float i = floor(u / w);
  float dentro = step(-0.5, i) * step(i, nb - 0.5) * step(k, n - 0.5) * step(0.0, v);   // margini di mezzo intero: niente puntini
  float porta = k < 0.5 ? step(caso(vec2(i + 0.5, seme)), ${PORTE_TERRA.toFixed(2)}) : 0.0;
  float y1 = min(${(DAV + ALT).toFixed(2)}, hp - 0.25);
  float y0 = mix(${DAV.toFixed(2)}, 0.0, porta);
  float sta = step(${(DAV + 0.6).toFixed(2)}, y1) * step(base + y1, gr - 0.1);
  float uu = u - (i + 0.5) * w;
  float vetro = fascia(uu, -${(LARG / 2).toFixed(2)}, ${(LARG / 2).toFixed(2)}, fw.x) * fascia(vv, y0, y1, fw.y) * sta;
  float mp = k > 0.5 ? fascia(vv, 0.0, 0.15, fw.y) : 0.0;
  // sotto il pixel: la media del disegno (vetro della campata, marcapiano dell'interpiano)
  float lontano = smoothstep(0.3, 0.9, max(fw.x / ${LARG.toFixed(2)}, fw.y / ${ALT.toFixed(2)}));
  float media = sta * ${LARG.toFixed(2)} * (y1 - mix(${DAV.toFixed(2)}, 0.0, k < 0.5 ? ${PORTE_TERRA.toFixed(2)} : 0.0)) / (w * hp);
  vetro = mix(vetro, media, lontano) * dentro * attive;
  mp = mix(mp, 0.15 / hp, lontano) * attive * step(0.0, v) * step(k, n - 0.5) * step(v, gr);
  float h1 = caso(vec2(i + 3.0, k * 7.0 + seme)), h2 = caso(vec2(k * 3.0 + seme, i * 5.0 + 11.0));
  float accesa = step(${SPENTE.toFixed(2)}, h1) * smoothstep(h2 * 0.75, h2 * 0.75 + 0.25, uNotte);
  accesa = mix(accesa, ${(1 - SPENTE).toFixed(2)} * uNotte, lontano);
  return vec3(vetro, vetro * accesa, mp);
}
// retino degli edifici pubblici: righe oblique magenta su fondo chiaro (come retino.js), in metri
float retino(vec2 fw) {
  float s = (vFac.x + vFac.y) / 2.2;
  float f = max(max(fw.x, fw.y) / 2.2, 1e-4);
  float r = fascia(fract(s), 0.0, 0.18, f) + fascia(fract(s), 1.0, 1.18, f);
  return mix(clamp(r, 0.0, 1.0), 0.18, smoothstep(0.25, 0.8, f * 4.0));
}`;
  const GLSL_COLORE = `
{
  vec2 fw = max(fwidth(vFac), vec2(1e-4));
  vec3 fin = finestre(fw);
  float ret = mod(floor(floor(vCamp.w + 0.5) / 2.0), 2.0);
  diffuseColor.rgb = mix(diffuseColor.rgb, ${vec3(lin("#c2185b"))}, retino(fw) * ret * 0.85);
  diffuseColor.rgb *= 1.0 - 0.10 * fin.z;
  diffuseColor.rgb = mix(diffuseColor.rgb, mix(vec3(0.030, 0.042, 0.060), diffuseColor.rgb * 0.35, 0.25), fin.x * 0.9);
  totalEmissiveRadiance += vec3(1.0, 0.58, 0.20) * fin.y * 1.15;
}`;
  function lin(css) {   // senza three.js (le stringhe dello shader si preparano subito)
    const h = css.replace("#", ""), v = [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16) / 255);
    return v.map((x) => (x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4));
  }
  function vec3(v) { return `vec3(${v.map((x) => x.toFixed(4)).join(", ")})`; }

  function materiale() {
    const T = S.T;
    const m = new T.MeshLambertMaterial({ vertexColors: true });
    S.uniformi = { uFinestre: { value: S.finestre ? 1 : 0 }, uNotte: { value: notte(S.sole.altezza) } };
    m.onBeforeCompile = (sh) => {
      Object.assign(sh.uniforms, S.uniformi);
      sh.vertexShader = sh.vertexShader.replace("#include <common>", `#include <common>${GLSL_VERTICE}`)
        .replace("#include <begin_vertex>", "#include <begin_vertex>\n  vFac = aFac; vCamp = aCamp; vPiani = aPiani;");
      sh.fragmentShader = sh.fragmentShader.replace("#include <common>", `#include <common>${GLSL_FRAMMENTO}`)
        .replace("#include <color_fragment>", `#include <color_fragment>${GLSL_COLORE}`);
    };
    m.customProgramCacheKey = () => "eugenio-vista3d-1";
    return m;
  }

  // ------------------------------------------------------------------ livello di MapLibre
  function carica() {
    if (!S.promessa) {
      const url = new URL("lib/three/three.module.js", document.baseURI).href;
      S.promessa = import(url).then((T) => { S.T = T; return T; });
    }
    return S.promessa;
  }
  const stratoMappa = {
    id: "vista3d", type: "custom", renderingMode: "3d",
    onAdd(map, gl) {
      const T = S.T;
      try {
        const r = new T.WebGLRenderer({ canvas: map.getCanvas(), context: gl, antialias: true });
        r.autoClear = false;
        r.outputColorSpace = T.SRGBColorSpace;
        r.shadowMap.enabled = true;
        r.shadowMap.type = T.PCFShadowMap;
        r.shadowMap.autoUpdate = false;          // edifici fermi: la mappa delle ombre si rifà solo quando cambia qualcosa
        S.renderer = r;
      } catch (e) { S.errore = `three.js non si avvia (${e && e.message ? e.message : e})`; return; }
      S.scena = new T.Scene();
      S.camera = new T.Camera();
      S.ambiente = new T.AmbientLight(0xffffff, 1.2);
      S.luce = new T.DirectionalLight(0xfff4e0, 2);
      const telefono = window.matchMedia && window.matchMedia("(pointer: coarse)").matches;
      S.luce.shadow.mapSize.set(telefono ? 1024 : 2048, telefono ? 1024 : 2048);
      S.luce.shadow.bias = -0.0015; S.luce.shadow.normalBias = 0.6;
      S.scena.add(S.ambiente, S.luce, S.luce.target);
      S.materiale = materiale();
      applicaSole();
    },
    render(gl, args) {
      if (!S.attiva || !S.renderer || !S.mesh || !S.modello) return;
      // MapLibre 5: mainMatrix porta le coordinate di Mercatore (0–1, quota in unità di Mercatore) sullo schermo
      const T = S.T, M = args && args.defaultProjectionData ? args.defaultProjectionData.mainMatrix : args;
      const { ox, oy, s } = S.modello;
      const mod = new T.Matrix4().makeTranslation(ox, oy, 0).scale(new T.Vector3(s, s, s));
      S.camera.projectionMatrix = new T.Matrix4().fromArray(M).multiply(mod);
      S.camera.projectionMatrixInverse.copy(S.camera.projectionMatrix).invert();
      const r = S.renderer;
      r.resetState();
      r.setViewport(0, 0, gl.drawingBufferWidth, gl.drawingBufferHeight);
      r.render(S.scena, S.camera);
    },
  };
  function aggiungiStrato() {
    const m = S.mappa;
    if (!m || S.strato || !S.T) return;
    try {
      m.addLayer(stratoMappa, m.getLayer("fv") ? "fv" : undefined);
      S.strato = true;
    } catch (e) { S.errore = `livello 3D non aggiunto (${e && e.message ? e.message : e})`; }
  }

  // ------------------------------------------------------------------ costruzione e visibilità
  function ricostruisci() {
    S.attesa = 0;
    if (!S.T || !S.renderer || !S.api) { verifica(); return; }
    const st = S.api.stato;
    if (S.mesh) { S.scena.remove(S.mesh); S.mesh.geometry.dispose(); S.mesh = null; }
    if (S.suolo) { S.scena.remove(S.suolo); S.suolo.geometry.dispose(); S.suolo = null; }
    if (S.linee) { S.scena.remove(S.linee); S.linee.geometry.dispose(); S.linee = null; }
    S.disegnati = []; S.edifici = [];
    if (!st.in3d || !st.proj || !(st.corpi.length || st.vicini.length)) { verifica(); return; }
    S.terreno = !!(S.mappa.getTerrain && S.mappa.getTerrain());
    const T = S.T, g = costruisci();
    if (!g || !g.P.length) { verifica(); return; }
    const geo = new T.BufferGeometry();
    const pos = new Float32Array(g.P), qz = quote(g.corpi);
    S.quote = qz;
    S.zRel = new Float32Array(g.P.length / 3);
    S.corpoDi = Uint32Array.from(g.Q);
    for (let i = 0; i < S.zRel.length; i++) { S.zRel[i] = pos[3 * i + 2]; pos[3 * i + 2] += qz[g.Q[i]]; }
    geo.setAttribute("position", new T.BufferAttribute(pos, 3));
    geo.setAttribute("color", new T.Float32BufferAttribute(g.C, 3));
    geo.setAttribute("aFac", new T.Float32BufferAttribute(g.F, 2));
    geo.setAttribute("aCamp", new T.Float32BufferAttribute(g.K, 4));
    geo.setAttribute("aPiani", new T.Float32BufferAttribute(g.N, 4));
    geo.computeVertexNormals();
    const nn = geo.attributes.normal.array;     // triangoli orari con y verso sud: normali rovesciate (verso l'esterno)
    for (let i = 0; i < nn.length; i++) nn[i] = -nn[i];
    const mesh = new T.Mesh(geo, S.materiale);
    mesh.castShadow = true; mesh.receiveShadow = true; mesh.frustumCulled = false;
    S.mesh = mesh; S.scena.add(mesh);
    // contorni delle falde (sopra il tetto, alla stessa quota del piede del corpo)
    if (g.LP.length) {
      const lp = new Float32Array(g.LP);
      S.lzRel = new Float32Array(lp.length / 3); S.lCorpo = Uint32Array.from(g.LQ);
      for (let i = 0; i < S.lzRel.length; i++) { S.lzRel[i] = lp[3 * i + 2]; lp[3 * i + 2] += qz[g.LQ[i]]; }
      const lg = new T.BufferGeometry();
      lg.setAttribute("position", new T.BufferAttribute(lp, 3));
      lg.setAttribute("color", new T.Float32BufferAttribute(g.LC, 3));
      S.linee = new T.LineSegments(lg, S.materialeLinee || (S.materialeLinee = new T.LineBasicMaterial({ vertexColors: true })));
      S.linee.frustumCulled = false;
      S.scena.add(S.linee);
    }
    // mappa piatta: ombre anche a terra (sul terreno 3D restano quelle di ombre(), disegnate da MapLibre)
    if (!S.terreno) {
      const R = S.raggio + 80, piano = new T.Mesh(new T.PlaneGeometry(2 * R, 2 * R), new T.ShadowMaterial({ opacity: 0.32, side: T.DoubleSide }));
      piano.position.set(0, 0, 0.03); piano.receiveShadow = true; piano.frustumCulled = false;
      S.suolo = piano; S.scena.add(piano);
    }
    S.disegnati = [...new Set(g.corpi.map((x) => String(x.c.id)))];
    S.edifici = [...new Set(g.corpi.map((x) => String(x.c.edificio || x.c.id)))];
    // sagome per il clic (queryRenderedFeatures sul livello invisibile «pick3d»)
    try {
      S.mappa.getSource("pick3d").setData({ type: "FeatureCollection", features: g.corpi.filter((x, i, v) => x.c.lonlat && v.findIndex((y) => y.c === x.c) === i).map((x) => ({ type: "Feature",
        properties: { id: String(x.c.id), edificio: String(x.c.edificio || ""), altezza: +(x.c.colmo || x.c.gronda) || 3 }, geometry: x.c.lonlat })) });
    } catch { /* sorgente non pronta */ }
    applicaSole();
    S.attiva = false;                           // verifica() rimette filtri e visibilità
    verifica(true);
    S.mappa.triggerRepaint();
  }
  // quote dei piedi rifatte quando arrivano le tessere del terreno
  function aggiornaQuote() {
    if (!S.mesh || !S.terreno) return;
    const qz = quote(S.corpi);
    if (qz.every((q, i) => Math.abs(q - (S.quote[i] || 0)) < 0.3)) return;
    S.quote = qz;
    const pos = S.mesh.geometry.attributes.position;
    for (let i = 0; i < S.zRel.length; i++) pos.array[3 * i + 2] = S.zRel[i] + qz[S.corpoDi[i]];
    pos.needsUpdate = true;
    if (S.linee) {
      const lp = S.linee.geometry.attributes.position;
      for (let i = 0; i < S.lzRel.length; i++) lp.array[3 * i + 2] = S.lzRel[i] + qz[S.lCorpo[i]];
      lp.needsUpdate = true;
    }
    S.renderer.shadowMap.needsUpdate = true;
    S.mappa.triggerRepaint();
  }
  function deveEssereAttiva() {
    const st = S.api && S.api.stato, m = S.mappa;
    return !!(st && m && S.mesh && st.in3d && m.getZoom() >= ZOOM_MIN - 1e-6 && !S.errore);
  }
  const NIENTE = ["in", ["to-string", ["get", "id"]], ["literal", []]];
  function verifica(forza = false) {
    const m = S.mappa;
    if (!m) return;
    const on = deveEssereAttiva();
    if (on === S.attiva && !forza) return;
    S.attiva = on;
    try {
      ["scelto", "tetti-vicini", "falde"].forEach((id) => { if (m.getLayer(id)) m.setFilter(id, on ? NIENTE : null); });
      if (m.getLayer("ombre")) m.setFilter("ombre", on && S.suolo ? NIENTE : null);
      if (m.getLayer("pick3d")) m.setLayoutProperty("pick3d", "visibility", on ? "visible" : "none");
      if (m.getLayer("pubblici-3d")) m.setFilter("pubblici-3d", on && S.edifici.length ? ["!", ["in", ["to-string", ["get", "edificio"]], ["literal", S.edifici]]] : null);
    } catch { /* livelli non pronti */ }
    if (S.api && S.api.filtri) S.api.filtri();
    legenda();
    m.triggerRepaint();
  }
  function legenda() {
    const l = document.getElementById("legenda-finestre");
    if (l) l.hidden = !(S.attiva && S.finestre);
  }
  function aggiorna() {
    if (!S.api) return;
    // three.js (2 MB) si scarica solo alla prima vista 3D
    if (!S.T) {
      if (S.api.stato.in3d && !S.errore) carica().then(() => { aggiungiStrato(); aggiorna(); })
        .catch((e) => { S.errore = `three.js non caricato (${e && e.message ? e.message : e})`; verifica(true); });
      return;
    }
    // ricostruzione al prossimo giro (più ridisegni di fila ne fanno una sola)
    if (!S.attesa) S.attesa = requestAnimationFrame(ricostruisci);
  }

  // ------------------------------------------------------------------ collegamento con la pagina
  function collega(m, api) {
    S.mappa = m; S.api = api;
    const cas = document.getElementById("strato-finestre");
    if (cas) {
      S.finestre = cas.checked;
      cas.addEventListener("change", () => {
        S.finestre = cas.checked;
        if (S.uniformi) S.uniformi.uFinestre.value = S.finestre ? 1 : 0;
        legenda(); m.triggerRepaint();
      });
    }
    try {
      m.addSource("pick3d", { type: "geojson", data: vuota() });
      m.addLayer({ id: "pick3d", type: "fill-extrusion", source: "pick3d", layout: { visibility: "none" },
        paint: { "fill-extrusion-color": "#000000", "fill-extrusion-opacity": 0, "fill-extrusion-height": ["get", "altezza"], "fill-extrusion-base": 0 } });
    } catch { /* già c'è */ }
    m.on("zoom", () => verifica());
    m.on("zoomend", () => verifica());
    let tq = 0;
    m.on("sourcedata", (e) => { if (e.sourceId === "terreno" && S.mesh && S.terreno) { clearTimeout(tq); tq = setTimeout(aggiornaQuote, 300); } });
    m.on("idle", () => { if (S.mesh && S.terreno) aggiornaQuote(); });
    document.addEventListener("eugenio:aspetto", () => { if (S.mesh) aggiorna(); });
  }
  function nascosti() { return S.attiva ? S.disegnati : []; }
  function info() {
    return { pronto: !!S.renderer, attiva: S.attiva, errore: S.errore, corpi: S.conteggi.corpi, finestre: S.finestre,
      contorni: S.linee ? S.linee.geometry.attributes.position.count / 2 : 0,
      nFinestre: S.conteggi.finestre, conFinestre: S.conteggi.con.slice(), senzaFinestre: S.conteggi.senza.slice(),
      sole: { ...S.sole }, notte: notte(S.sole.altezza), terreno: S.terreno, disegnati: S.disegnati.length };
  }
  window.EUGENIO_VISTA3D = { impostaSole, collega, aggiorna, nascosti, info, verifica, carica,
    _calcoli: { pianiDi, senzaFinestre, faldeDi, coperti, notte, piano } };
})();
