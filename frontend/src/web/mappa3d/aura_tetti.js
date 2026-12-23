"use strict";
// Coperture a falde nella vista «Modello» (23/12/2026, richiesta dell'utente: «occorrono funzioni per modellare le coperture
// a falde»; progettazione/aura_tetti_falde.md). Si carica prima di aura_modello.js, che lo usa: qui stanno i calcoli delle
// falde e l'editor delle falde disegnate a mano; pannello «Coperture», tetti salvati e rotte restano in aura_modello.js.
// Vale in tutte le mappe che aprono il «Modello» (Mappa, Identifica, Manutenzione, Prev. incendi, Energia).
//
// Falda: { anello: [[lon, lat]] aperto, lato, pendenza (gradi), gronda (m dal suolo) }. Il lato di gronda va dal vertice
// `lato` al successivo; quota di un punto = gronda + distanza dalla retta di quel lato (positiva dalla parte della falda) ×
// tan(pendenza). Stesse formule e stessi limiti di common/patrimonio/tetti.py.
//
// Disegno: clic = vertice, doppio clic, Invio o clic sul primo vertice = chiude, Backspace = toglie l'ultimo, Esc = annulla.
// Il puntatore si aggancia a vertici, lati e punti medi della sagoma e alle falde già disegnate (Alt: senza aggancio). Dopo:
// clic su una falda = la sceglie, clic su un suo lato = lato di gronda, i vertici si trascinano (quelli in comune con le
// falde vicine insieme; con Alt da soli), i pallini a metà lato aggiungono un vertice, Canc toglie il vertice o la falda,
// Ctrl+Z torna indietro. Come in aura_impianti.js: SVG sopra la mappa proiettato alla quota giusta ed eventi presi prima di
// MapLibre; proiezione e misure sono le sue (window.AURA_IMPIANTI._calcoli).
(function () {
  const E = window.EUGENIO_EDIFICI;
  if (!E) return;
  const MAX_FALDE = 40, MAX_VERTICI = 60, AREA_MINIMA = 0.5, STESSO = 0.05, BORDO = 0.3;
  const PRESA = 6, AGGANCIO = 12, AGGANCIO_LATO = 9;      // px
  const GRADO = Math.PI / 180;

  // ------------------------------------------------------------------ calcoli (metri locali della proiezione del «Modello»)
  const lungo = (a, b) => Math.hypot(b[0] - a[0], b[1] - a[1]);
  const giu = (v, n) => Math.round(v * 10 ** n) / 10 ** n;
  function areaSegno(p) { let s = 0; for (let i = 0; i < p.length; i++) { const a = p[i], b = p[(i + 1) % p.length]; s += a[0] * b[1] - b[0] * a[1]; } return s / 2; }
  function dentro(p, an) {
    let d = false;
    for (let i = 0, j = an.length - 1; i < an.length; j = i++) {
      const a = an[i], b = an[j];
      if ((a[1] > p[1]) !== (b[1] > p[1]) && p[0] < (b[0] - a[0]) * (p[1] - a[1]) / (b[1] - a[1]) + a[0]) d = !d;
    }
    return d;
  }
  function distanzaLato(p, a, b) {
    const ex = b[0] - a[0], ey = b[1] - a[1], t = Math.max(0, Math.min(1, ((p[0] - a[0]) * ex + (p[1] - a[1]) * ey) / (ex * ex + ey * ey || 1e-12)));
    return Math.hypot(a[0] + t * ex - p[0], a[1] + t * ey - p[1]);
  }
  // quota di un punto sul piano della falda
  function piano(pts, f) {
    const a = pts[f.lato], b = pts[(f.lato + 1) % pts.length], L = lungo(a, b) || 1e-9, k = Math.sign(areaSegno(pts)) * Math.tan(f.pendenza * GRADO) / L;
    return (q) => f.gronda + ((b[0] - a[0]) * (q[1] - a[1]) - (b[1] - a[1]) * (q[0] - a[0])) * k;
  }
  // versore di discesa: la normale del lato di gronda, verso l'esterno
  function discesa(pts, lato) {
    const a = pts[lato], b = pts[(lato + 1) % pts.length], L = lungo(a, b) || 1e-9, s = Math.sign(areaSegno(pts));
    return [s * (b[1] - a[1]) / L, -s * (b[0] - a[0]) / L];
  }
  // riga di c.falde (formato di edifici_calcoli.js) per una falda con le quote dei vertici
  function voce(id, pts3, pendenza, d, fonte) {
    const ap = Math.abs(areaSegno(pts3)), z = pts3.map((q) => q[2]);
    return { id, ring: E.chiudi(pts3.map((q) => [q[0], q[1]])), pendenza, orientamento: Math.round((Math.atan2(d[0], d[1]) / GRADO + 360) % 360),
      superficie: giu(ap / Math.cos(pendenza * GRADO), 1), area_pianta: giu(ap, 1), alto: giu(Math.max(...z), 2), basso: giu(Math.min(...z), 2), fonte };
  }
  // falde disegnate → campi del corpo: { falde, falde3d, colmo, basso }
  function daFalde(elenco, pr, fonte) {
    const falde = [], falde3d = [];
    elenco.forEach((f, k) => {
      const pts = (f.anello || []).map((p) => pr.avanti([+p[0], +p[1]]));
      if (pts.length < 3 || !(f.lato < pts.length)) return;
      const z = piano(pts, f), pts3 = pts.map((q) => [q[0], q[1], z(q)]);
      falde3d.push(pts3);
      falde.push(voce(`M${k + 1}`, pts3, +f.pendenza, discesa(pts, f.lato), fonte));
    });
    return falde.length ? { falde, falde3d, colmo: Math.max(...falde.map((f) => f.alto)), basso: Math.min(...falde.map((f) => f.basso)) } : null;
  }
  // capanna o falda unica sul rettangolo minimo, girata di `giro` quarti: 0 come edifici_calcoli.js (capanna con il colmo sul
  // lato lungo; falda unica che scende verso il più a sud dei due lati lunghi), poi in senso orario
  function semipiano(p, d, v) {                           // parte del poligono con p·d ≥ v
    const out = [], s = (q) => q[0] * d[0] + q[1] * d[1] - v;
    p.forEach((a, i) => {
      const b = p[(i + 1) % p.length], sa = s(a), sb = s(b);
      if (sa >= -1e-9) out.push(a);
      if ((sa > 1e-9 && sb < -1e-9) || (sa < -1e-9 && sb > 1e-9)) { const t = sa / (sa - sb); out.push([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]); }
    });
    return out.length > 2 && Math.abs(areaSegno(out)) > 0.05 ? out : null;
  }
  function faldeForma(c, forma, gradi, giro) {
    const m = E.rettangoloTetto(c);
    if (!m || m.A < 1 || m.Lb < 2) return null;
    let d = m.v[1] <= 0 ? m.v : [-m.v[0], -m.v[1]];
    for (let k = 0; k < giro; k++) d = [d[1], -d[0]];
    const tan = Math.tan(gradi * GRADO), s = m.anello.map((q) => q[0] * d[0] + q[1] * d[1]), s0 = Math.min(...s), s1 = Math.max(...s), sm = (s0 + s1) / 2;
    const parti = forma === "monofalda" ? [[m.anello, d, s1]] : [[semipiano(m.anello, d, sm), d, s1], [semipiano(m.anello, [-d[0], -d[1]], -sm), [-d[0], -d[1]], -s0]];
    const falde = [], falde3d = [];
    parti.forEach(([an, e, gr], k) => {
      if (!an) return;
      const pts3 = an.map((q) => [q[0], q[1], +c.gronda + Math.max(0, gr - q[0] * e[0] - q[1] * e[1]) * tan]);
      falde3d.push(pts3);
      falde.push(voce(`S${k + 1}`, pts3, gradi, e));
    });
    return falde.length ? { tipo: forma, falde, falde3d, inclinazione: gradi, colmo: giu(+c.gronda + (forma === "monofalda" ? s1 - s0 : (s1 - s0) / 2) * tan, 2) } : null;
  }
  // il taglio di una pianta concava può dare un anello che si tocca: si divide in anelli semplici
  function dividi(pts, giri = 0) {
    let p = pts.filter((q, i) => lungo(q, pts[(i + 1) % pts.length]) > 0.02);
    if (p.length < 3) return [];
    for (let i = 0; i < p.length; i++) for (let j = 0; j < p.length; j++) {
      const b = (j + 1) % p.length;
      if (i === j || i === b || lungo(p[i], p[j]) < 0.02 || lungo(p[i], p[b]) < 0.02) continue;
      if (distanzaLato(p[i], p[j], p[b]) < 0.01) { const v = p[i]; p.splice(j + 1, 0, v); if (i > j) i++; if (p.length > 400) return []; }
    }
    if (giri < 40) for (let i = 0; i < p.length; i++) for (let j = i + 1; j < p.length; j++)
      if (lungo(p[i], p[j]) < 0.02) return [...dividi(p.slice(i, j), giri + 1), ...dividi([...p.slice(j), ...p.slice(0, i)], giri + 1)];
    // vertici allineati, poi (se ne restano troppi) quelli che contano meno
    for (let tol = 0.02; tol < 5; tol *= 2) {
      for (let i = 0; i < p.length && p.length > 3; i++) if (distanzaLato(p[i], p[(i + p.length - 1) % p.length], p[(i + 1) % p.length]) < tol) { p = p.filter((_, k) => k !== i); i--; }
      if (p.length <= MAX_VERTICI) break;
    }
    return Math.abs(areaSegno(p)) >= AREA_MINIMA ? [p] : [];
  }
  // tetto attuale del corpo → falde modificabili: per ognuna il lato rivolto verso il basso (il più lungo fra quelli
  // orizzontali), la pendenza e la quota su quel lato
  function daCorpo(c, pr) {
    const out = [];
    for (const f of window.EUGENIO_VISTA3D._calcoli.faldeDi(c)) {
      const o = f.pts[0], g = [f.z([o[0] + 1, o[1]]) - f.z(o), f.z([o[0], o[1] + 1]) - f.z(o)], tan = Math.hypot(...g);
      for (const p of dividi(f.pts.map((q) => [q[0], q[1]]))) {
        const lati = p.map((a, i) => { const e = discesa(p, i); return { i, L: lungo(a, p[(i + 1) % p.length]), k: tan < 0.01 ? 1 : -(e[0] * g[0] + e[1] * g[1]) / tan }; });
        const buoni = lati.filter((l) => l.k > 0.985 && l.L > 0.3), l = buoni.length ? buoni.reduce((a, b) => (b.L > a.L ? b : a)) : lati.reduce((a, b) => (b.k > a.k ? b : a));
        const a = p[l.i], b = p[(l.i + 1) % p.length];
        out.push({ anello: p.map(pr.indietro), lato: l.i, pendenza: Math.min(60, giu(Math.atan(tan) / GRADO, 1)),
          gronda: Math.min(200, Math.max(0.5, giu(f.z([(a[0] + b[0]) / 2, (a[1] + b[1]) / 2]), 2))) });
      }
    }
    return out;
  }
  // lato di gronda proposto: quello con il tratto più lungo sul perimetro della sagoma, altrimenti il più lungo
  function latoProposto(pts, anelli) {
    const sul = (q) => anelli.some((r) => r.some((a, i) => distanzaLato(q, a, r[(i + 1) % r.length]) < BORDO));
    const l = pts.map((a, i) => { const b = pts[(i + 1) % pts.length], L = lungo(a, b);
      return { i, L, p: L * [0.1, 0.3, 0.5, 0.7, 0.9].filter((t) => sul([a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t])).length / 5 }; });
    return l.reduce((a, b) => (b.p > a.p + 0.01 || (Math.abs(b.p - a.p) <= 0.01 && b.L > a.L) ? b : a)).i;
  }
  // m² della sagoma senza falde e con più di una falda, su una griglia
  function copertura(anelli, falde) {
    const [ring, ...buchi] = anelli, xs = ring.map((p) => p[0]), ys = ring.map((p) => p[1]), passo = Math.max(0.2, Math.sqrt(Math.abs(areaSegno(ring)) / 5000));
    let n = 0, zero = 0, due = 0;
    for (let x = Math.min(...xs) + passo / 2; x < Math.max(...xs); x += passo) for (let y = Math.min(...ys) + passo / 2; y < Math.max(...ys); y += passo) {
      const q = [x, y];
      if (!dentro(q, ring) || buchi.some((b) => dentro(q, b))) continue;
      const k = falde.reduce((t, f) => t + dentro(q, f), 0);
      n++; if (!k) zero++; else if (k > 1) due++;
    }
    const q = passo * passo;
    return { area: n * q, scoperta: zero * q, doppia: due * q };
  }
  // indice del lato di gronda dopo aver tolto il vertice k da un anello di n
  function latoDopo(lato, k, n) { return Math.min(lato > k ? lato - 1 : lato === k ? (k - 1 + n) % n : lato, n - 2); }

  // ------------------------------------------------------------------ editor
  // ctx (aura_modello.js): { A, proj(), corpo(chiave), salvato(chiave), applica(chiave), salva(chiave, falde), inclinazione(), stato(testo),
  // cambiato() }
  function crea(ctx) {
    const A = ctx.A;
    const T = { on: false, chiave: null, anelli: [], quota: 0, pendenza: 22, falde: [], prima: "[]", scelta: null, vertice: null, dis: null, presa: null,
      giu: null, giuSu: {}, trascinato: false, storia: [], svg: null, eraVivo: false, evidenziato: null, avvisi: [], cursore: null, salvo: false };
    const m = () => A.stato.mappa;
    const calc = () => window.AURA_IMPIANTI._calcoli;
    const copia = (x) => JSON.parse(JSON.stringify(x));
    const formato = (v, n = 0) => v.toLocaleString("it-IT", { minimumFractionDigits: n, maximumFractionDigits: n });
    // in Energia, mentre si modifica un impianto i clic sono suoi
    const impianto = () => !!(window.AURA_IMPIANTI && window.AURA_IMPIANTI._I && window.AURA_IMPIANTI._I.bozza);
    const vivo = () => T.on && !!T.chiave && A.stato.modo === "modello" && !impianto() && !!ctx.proj();
    const modificata = () => !!T.chiave && JSON.stringify(T.falde) !== T.prima;
    const locale = (f) => f.anello.map(ctx.proj().avanti);
    const scelta = () => (T.scelta === null ? null : T.falde[T.scelta] || null);

    // ---- pannello
    const D = {};
    function h(tag, cls, t) { const e = document.createElement(tag); if (cls) e.className = cls; if (t !== undefined) e.textContent = t; return e; }
    function pulsante(id, testo, titolo, fa) { const b = h("button", null, testo); b.type = "button"; b.id = id; b.title = titolo; b.addEventListener("click", fa); return b; }
    function campo(id, etichetta, unita, min, max, passo, titolo, fa) {
      const l = h("label", "campo"), i = h("input");
      Object.assign(i, { type: "number", id, min, max, step: passo, title: titolo });
      i.addEventListener("change", () => { const f = scelta(), v = Number(i.value); if (f && i.value !== "" && Number.isFinite(v)) { ricorda(); fa(f, Math.min(max, Math.max(min, v))); cambiata(); } else pannello(); });
      l.append(etichetta, i, unita);
      D[id] = i;
      return l;
    }
    function sezione() {
      const s = h("div", "falde-mano");
      s.id = "falde-mano"; s.hidden = true;
      s.setAttribute("role", "group"); s.setAttribute("aria-label", "Falde disegnate a mano");
      const r1 = h("div", "riga"), r3 = h("div", "riga");
      D.nuova = pulsante("falda-nuova", "Nuova falda", "Disegna una falda sulla pianta: clic = vertice, doppio clic o Invio = chiude, Backspace toglie l'ultimo, Esc annulla",
        () => (T.dis ? annullaDisegno() : comincia()));
      D.parti = pulsante("falde-da-forma", "Parti dalla forma", "Trasforma il tetto che si vede ora in falde da modificare", partiDallaForma);
      r1.append(D.nuova, D.parti);
      D.elenco = h("div", "elenco-falde");
      D.elenco.setAttribute("role", "group"); D.elenco.setAttribute("aria-label", "Falde del tetto");
      D.dati = h("div", "riga");
      D.dati.append(campo("falda-pendenza", "Pendenza", "°", 0, 60, 1, "Pendenza della falda in gradi (0-60)", (f, v) => { f.pendenza = T.pendenza = giu(v, 1); }),
        campo("falda-gronda", "Gronda", "m", 0.5, 200, 0.1, "Quota del lato di gronda, metri dal suolo", (f, v) => { f.gronda = T.quota = giu(v, 2); }),
        pulsante("falda-cancella", "Cancella falda", "Cancella la falda scelta (Canc)", () => togliFalda()));
      D.aiuto = h("p", "stato-tetti"); D.avvisi = h("p", "avvisi-falde");
      D.avvisi.setAttribute("aria-live", "polite");
      D.salva = pulsante("falde-salva", "Salva", "Salva il tetto in AURA: lo vedono tutti", salva);
      D.salva.classList.add("principale");
      D.annulla = pulsante("falde-annulla", "Annulla", "Lascia il tetto com'era", () => chiudi(modificata() ? "Falde non salvate: il tetto è tornato com'era." : ""));
      r3.append(D.salva, D.annulla);
      s.append(r1, D.elenco, D.dati, D.aiuto, D.avvisi, r3);
      D.sezione = s;
      return s;
    }
    function pannello() {
      if (!D.sezione) return;
      D.sezione.hidden = !(T.on && T.chiave);
      if (D.sezione.hidden) return;
      const f = scelta();
      D.nuova.textContent = T.dis ? "Annulla disegno" : "Nuova falda";
      D.nuova.classList.toggle("attivo", !!T.dis);
      D.nuova.disabled = !T.dis && T.falde.length >= MAX_FALDE;
      D.parti.disabled = !!T.dis || T.falde.length > 0;
      D.parti.hidden = T.falde.length > 0;
      D.elenco.replaceChildren(...T.falde.map((x, k) => {
        const b = pulsante(`falda-${k + 1}`, `${k + 1} · ${formato(x.pendenza, x.pendenza % 1 ? 1 : 0)}°`, `Falda ${k + 1}: gronda a ${formato(x.gronda, 2)} m, ${formato(calc().area(x.anello))} m² in pianta`,
          () => { if (T.dis) return; T.scelta = k; T.vertice = null; pannello(); sopra(); });
        b.setAttribute("aria-pressed", String(k === T.scelta)); b.classList.toggle("scelta", k === T.scelta);
        return b;
      }));
      D.dati.hidden = !f || !!T.dis;
      if (f) { D["falda-pendenza"].value = f.pendenza; D["falda-gronda"].value = f.gronda; }
      D.aiuto.textContent = T.dis ? "Clic sulla pianta = vertice, doppio clic o Invio = chiude, Backspace toglie l'ultimo, Esc annulla. Dall'alto è più facile (tasto 0)."
        : f ? "In blu il lato di gronda: clic su un altro lato per cambiarlo. I vertici si trascinano." : T.falde.length ? "Clic su una falda per modificarla." : "Disegna la prima falda o parti dal tetto che vedi.";
      D.avvisi.textContent = T.avvisi.join(" ");
      D.avvisi.hidden = !T.avvisi.length;
      D.salva.disabled = T.salvo || !!T.dis || !modificata() || (!T.falde.length && T.prima === "[]");
      D.annulla.textContent = modificata() ? "Annulla" : "Chiudi";
      D.annulla.disabled = T.salvo;
    }
    function controlla() {
      T.avvisi = [];
      if (!T.falde.length) return;
      const pr = ctx.proj(), k = copertura(T.anelli.map((r) => r.map(pr.avanti)), T.falde.map(locale)), soglia = Math.max(1, k.area * 0.01);
      if (k.scoperta > soglia) T.avvisi.push(`Senza falda circa ${formato(k.scoperta)} m² della sagoma: lì il tetto resta piano.`);
      if (k.doppia > soglia) T.avvisi.push(`Falde sovrapposte per circa ${formato(k.doppia)} m².`);
    }
    function ricorda() { T.storia.push(JSON.stringify(T.falde)); if (T.storia.length > 60) T.storia.shift(); }
    // una modifica è finita: modello three.js, avvisi, pannello
    function cambiata() { controlla(); ctx.applica(T.chiave); pannello(); sopra(); }

    // ---- apertura e chiusura
    function accendi(si) { T.on = si; if (!si) { T.chiave = null; T.dis = null; T.presa = null; T.falde = []; } sincronizza(); pannello(); sopra(); }
    function apri(c) {
      const pr = ctx.proj(), sc = ctx.salvato(c.chiave), aperto = (r) => (r.length > 1 && lungo(r[0], r[r.length - 1]) < 0.001 ? r.slice(0, -1) : r);
      prepara();
      Object.assign(T, { on: true, chiave: c.chiave, anelli: [c.ring, ...(c.buchi || [])].map((r) => aperto(r).map(pr.indietro)), quota: +c.gronda, pendenza: ctx.inclinazione(),
        falde: sc && sc.a ? sc.a.map((f) => ({ ...copia(f), anello: f.anello.map((p) => [p[0], p[1]]) })) : [], scelta: null, vertice: null, dis: null, presa: null, storia: [] });
      if (T.falde.length) { T.scelta = 0; T.quota = T.falde[0].gronda; T.pendenza = T.falde[0].pendenza; }
      T.prima = JSON.stringify(T.falde);
      controlla(); sincronizza(); pannello(); sopra();
    }
    function chiudi(testo) {
      const k = T.chiave;
      T.falde = []; T.avvisi = [];
      accendi(false);
      if (k) ctx.applica(k);
      ctx.cambiato();
      ctx.stato(testo);
    }
    async function salva() {
      if (T.salvo || !modificata()) return;
      T.salvo = true; pannello();
      try { const n = T.falde.length; await ctx.salva(T.chiave, T.falde); T.salvo = false; chiudi(n ? `Tetto con ${n} ${n === 1 ? "falda" : "falde"}, salvato in AURA (lo vedono tutti).` : "Falde tolte: il tetto è tornato alla stima."); }
      catch (e) { T.salvo = false; pannello(); ctx.stato(`Tetto non salvato: ${e.message || e}.`); }
    }
    function partiDallaForma() {
      const c = ctx.corpo(T.chiave), pr = ctx.proj();
      if (!c) { ctx.stato("Edificio fuori dal modello: porta la mappa più vicino."); return; }
      let falde = daCorpo(c, pr);
      if (!falde.length) {                                 // tetto piano: una falda sola, senza pendenza
        const pts = dividi(c.ring.map((q) => [q[0], q[1]]))[0];
        if (pts) falde = [{ anello: pts.map(pr.indietro), lato: latoProposto(pts, [c.ring]), pendenza: 0, gronda: Math.max(0.5, giu(+c.gronda, 2)) }];
      }
      const n = falde.length;
      if (!n) { ctx.stato("Da questo tetto non si ricavano falde: disegnale a mano."); return; }
      ricorda();
      T.falde = falde.slice(0, MAX_FALDE);
      T.scelta = 0; T.vertice = null;
      ctx.stato(n > MAX_FALDE ? `Il tetto ha ${n} falde: prese le prime ${MAX_FALDE}.` : "");
      cambiata();
    }

    // ---- disegno e modifica
    function comincia() { T.dis = { vertici: [], cursore: null }; T.scelta = T.vertice = null; m().getCanvas().focus({ preventScroll: true }); sincronizza(); pannello(); sopra(); }
    function annullaDisegno() { T.dis = null; sincronizza(); pannello(); sopra(); }
    function motivo(an) { return an.length < 3 ? "servono almeno 3 vertici" : !calc().semplice(an) ? "i lati si incrociano" : calc().area(an) < AREA_MINIMA ? "la falda è troppo piccola" : null; }
    function chiudiFalda() {
      const an = T.dis.vertici, no = motivo(an);
      if (no) { ctx.stato(`Falda non chiusa: ${no}.`); return; }
      ricorda();
      const pr = ctx.proj(), pts = an.map(pr.avanti);
      T.falde.push({ anello: an, lato: latoProposto(pts, T.anelli.map((r) => r.map(pr.avanti))), pendenza: T.pendenza, gronda: giu(T.quota, 2) });
      T.scelta = T.falde.length - 1; T.dis = null;
      ctx.stato("");
      sincronizza(); cambiata();
    }
    function togliFalda() { if (T.scelta === null) return; ricorda(); T.falde.splice(T.scelta, 1); T.vertice = null; T.scelta = T.falde.length ? Math.min(T.scelta, T.falde.length - 1) : null; cambiata(); }
    function togliVertice() {
      const f = scelta(), an = f.anello.filter((_, i) => i !== T.vertice), no = motivo(an);
      if (no) { ctx.stato(`Vertice non tolto: ${no}.`); return; }
      ricorda();
      f.lato = latoDopo(f.lato, T.vertice, f.anello.length); f.anello = an; T.vertice = null;
      cambiata();
    }
    function indietro() { if (!T.storia.length) return; T.falde = JSON.parse(T.storia.pop()); T.vertice = null; if (T.scelta >= T.falde.length) T.scelta = T.falde.length ? 0 : null; cambiata(); }

    // vertici (con la quota) e lati a cui agganciarsi; `via(k, i)`: vertici da saltare perché si stanno muovendo
    function appigli(via = () => false) {
      const punti = [], lati = [];
      for (const r of T.anelli) r.forEach((a, i) => { const b = r[(i + 1) % r.length]; punti.push([a, T.quota], [[(a[0] + b[0]) / 2, (a[1] + b[1]) / 2], T.quota]); lati.push([a, T.quota, b, T.quota]); });
      T.falde.forEach((f, k) => {
        const pts = locale(f), z = piano(pts, f), n = pts.length;
        f.anello.forEach((a, i) => { const j = (i + 1) % n; if (via(k, i)) return; punti.push([a, z(pts[i])]); if (!via(k, j)) lati.push([a, z(pts[i]), f.anello[j], z(pts[j])]); });
      });
      if (T.dis && T.dis.vertici.length > 2) punti.push([T.dis.vertici[0], T.quota]);
      return { punti, lati };
    }
    // punto della pianta sotto il puntatore, alla quota h, agganciato a vertici e lati: { lonlat, tipo }
    function punto(p, h, { libero = false, via } = {}) {
      const { schermo, suolo } = calc();
      if (!libero) {
        const { punti, lati } = appigli(via);
        let meglio = null, d = AGGANCIO;
        for (const [l, z] of punti) { const s = schermo(l, z), x = s ? lungo(s, p) : Infinity; if (x < d) { d = x; meglio = { lonlat: l.slice(), tipo: "vertice" }; } }
        if (meglio) return meglio;
        d = AGGANCIO_LATO;
        for (const [a, za, b, zb] of lati) {
          const s = schermo(a, za), t = schermo(b, zb);
          if (!s || !t || distanzaLato(p, s, t) >= d) continue;
          d = distanzaLato(p, s, t);
          // il punto del lato che si vede lì: con la prospettiva la proporzione sullo schermo non è quella sul terreno
          const L = lungo(s, t), u = [(t[0] - s[0]) / L, (t[1] - s[1]) / L], v = (p[0] - s[0]) * u[0] + (p[1] - s[1]) * u[1];
          const sul = (k) => [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k];
          let lo = 0, hi = 1;
          for (let i = 0; i < 14; i++) { const k = (lo + hi) / 2, q = schermo(sul(k), za + (zb - za) * k); if (q && (q[0] - s[0]) * u[0] + (q[1] - s[1]) * u[1] < v) lo = k; else hi = k; }
          meglio = { lonlat: sul((lo + hi) / 2), tipo: "lato" };
        }
        if (meglio) return meglio;
      }
      return { lonlat: suolo(p, h), tipo: null };
    }

    // ---- SVG sopra la mappa
    function el(tag, att, testo) { const e = document.createElementNS("http://www.w3.org/2000/svg", tag); for (const [k, v] of Object.entries(att)) e.setAttribute(k, v); if (testo !== undefined) e.textContent = testo; return e; }
    const traccia = (pts, chiudi_) => (pts.some((p) => !p) ? "" : `M${pts.map((p) => `${p[0].toFixed(1)} ${p[1].toFixed(1)}`).join("L")}${chiudi_ ? "Z" : ""}`);
    function sagoma(f, anelli, z, stile) { for (const r of anelli) { const d = traccia(r.map((p) => calc().schermo(p, z)), true); if (d) f.appendChild(el("path", { d, fill: "none", ...stile })); } }
    function sopra() {
      if (!T.svg) return;
      const v = vivo(), fr = document.createDocumentFragment();
      if (v !== T.eraVivo) { T.eraVivo = v; sincronizza(); if (T.on && T.chiave && impianto()) ctx.stato("Falde sospese: finisci prima la modifica dell'impianto."); }
      if (v) disegna(fr);
      else if (T.evidenziato && A.stato.modo === "modello" && ctx.proj()) {
        const c = ctx.corpo(T.evidenziato);
        if (c) sagoma(fr, [c.ring.map(ctx.proj().indietro)], +c.gronda, { stroke: "#c4572e", "stroke-width": 3, "stroke-dasharray": "6 3" });
      }
      T.svg.replaceChildren(fr);
    }
    function disegna(fr) {
      const { schermo, interno, area } = calc(), pr = ctx.proj();
      sagoma(fr, T.anelli, T.quota, { stroke: "#ffffff", "stroke-width": 4, opacity: 0.7 });
      sagoma(fr, T.anelli, T.quota, { stroke: "#1c1820", "stroke-width": 1.5, "stroke-dasharray": "5 4" });
      const ordine = T.falde.map((_, k) => k).sort((a, b) => (a === T.scelta) - (b === T.scelta));
      for (const k of ordine) {
        const f = T.falde[k], pts = locale(f), z = piano(pts, f), s = pts.map((q, i) => schermo(f.anello[i], z(q))), attiva = k === T.scelta && !T.dis, n = pts.length;
        const d = traccia(s, true);
        if (!d) continue;
        fr.appendChild(el("path", { d, fill: attiva ? "rgba(255,61,0,.20)" : "rgba(196,87,46,.10)", stroke: attiva ? "#ff3d00" : "#8a3a1c", "stroke-width": attiva ? 2.5 : 1.6 }));
        const a = s[f.lato], b = s[(f.lato + 1) % n];
        if (attiva) fr.appendChild(el("path", { d: traccia([a, b]), stroke: "#ffffff", "stroke-width": 9, "stroke-linecap": "round" }));
        fr.appendChild(el("path", { d: traccia([a, b]), stroke: "#1565c0", "stroke-width": attiva ? 5.5 : 3, "stroke-linecap": "round" }));
        // freccia di discesa e sigla
        const c = pr.avanti(interno(f.anello)), e = discesa(pts, f.lato), l = Math.min(3, Math.sqrt(Math.abs(areaSegno(pts))) / 3), q = [c[0] + e[0] * l, c[1] + e[1] * l];
        const p0 = schermo(pr.indietro(c), z(c)), p1 = schermo(pr.indietro(q), z(q));
        if (p0 && p1 && f.pendenza > 0 && lungo(p0, p1) > 12) {
          const u = Math.atan2(p1[1] - p0[1], p1[0] - p0[0]), ala = (g) => [p1[0] - 9 * Math.cos(u + g), p1[1] - 9 * Math.sin(u + g)];
          fr.appendChild(el("path", { d: `${traccia([p0, p1])}${traccia([ala(0.5), p1, ala(-0.5)])}`, fill: "none", stroke: "#1565c0", "stroke-width": 2 }));
        }
        if (p0) fr.appendChild(el("text", { x: p0[0], y: p0[1] - 6, class: "imp-testo" }, attiva ? `${k + 1}: ${formato(f.pendenza, f.pendenza % 1 ? 1 : 0)}° · ${formato(area(f.anello))} m²` : `${k + 1}`));
        if (!attiva) continue;
        s.forEach((p, i) => fr.appendChild(el("path", { d: traccia([p, s[(i + 1) % n]]), class: "tetti-lato", "data-lato": i })));
        if (n < MAX_VERTICI) s.forEach((p, i) => { const t = s[(i + 1) % n]; if (lungo(p, t) > 44) fr.appendChild(el("circle", { cx: (p[0] + t[0]) / 2, cy: (p[1] + t[1]) / 2, r: 4.5, class: "imp-maniglia meta", "data-meta": i })); });
        s.forEach((p, i) => fr.appendChild(el("circle", { cx: p[0], cy: p[1], r: 6.5, class: `imp-maniglia${i === T.vertice ? " scelta" : ""}`, "data-vertice": i })));
      }
      if (T.dis) {
        const l = T.dis.cursore ? [...T.dis.vertici, T.dis.cursore.lonlat] : T.dis.vertici, s = l.map((p) => schermo(p, T.quota)), d = l.length > 1 ? traccia(s, l.length > 2) : "";
        if (d) fr.appendChild(el("path", { d, fill: "rgba(255,61,0,.22)", stroke: "#ff3d00", "stroke-width": 2.5, "stroke-dasharray": "7 4" }));
        T.dis.vertici.forEach((_, i) => s[i] && fr.appendChild(el("circle", { cx: s[i][0], cy: s[i][1], r: i ? 4.5 : 7, class: `imp-maniglia${i ? " ferma" : " prima"}`, ...(i ? {} : { "data-primo": 1 }) })));
        const c = s[s.length - 1];
        if (T.dis.cursore && c && l.length > 1) fr.appendChild(el("text", { x: c[0] + 14, y: c[1] - 12, class: "imp-testo inizio" }, `lato ${formato(lungo(pr.avanti(l[l.length - 2]), pr.avanti(l[l.length - 1])), 1)} m`));
      }
      const g = T.dis ? T.dis.cursore : T.presa && T.presa.aggancio;
      if (g && g.tipo) {
        const s = g.schermo || schermo(g.lonlat, T.quota);
        if (s) fr.appendChild(el(g.tipo === "vertice" ? "rect" : "circle", { class: "tetti-aggancio", ...(g.tipo === "vertice" ? { x: s[0] - 9, y: s[1] - 9, width: 18, height: 18 } : { cx: s[0], cy: s[1], r: 9 }) }));
      }
    }
    // A.stato.tegola ferma scheda della sede, Identifica e clic sugli impianti
    function sincronizza() {
      ctx.cambiato();
      const x = m();
      if (x) x.getContainer().classList.toggle("tetti-in-disegno", (T.on && !T.chiave && A.stato.modo === "modello") || (vivo() && !!T.dis));
    }

    // ---- mouse e tastiera: presi sul contenitore della mappa, prima di aura_impianti.js e di MapLibre
    function px(e) { const r = m().getCanvasContainer().getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; }
    function prepara() {
      const x = m();
      if (T.svg || !x) return;
      T.svg = el("svg", { class: "imp-disegno", "aria-hidden": "true" });
      x.getCanvasContainer().appendChild(T.svg);
      const box = x.getContainer(), qui = (e) => vivo() && x.getCanvasContainer().contains(e.target);
      const ferma = (e) => { e.stopPropagation(); e.preventDefault(); };
      box.addEventListener("pointerdown", (e) => {
        if (!qui(e)) return;
        // l'SVG si rifà a ogni ridisegno della mappa: il clic guarda dove il pulsante è stato premuto
        const f = scelta(), t = { ...e.target.dataset };
        T.giu = px(e); T.trascinato = false; T.giuSu = t;
        if (T.dis || !f || e.button !== 0) return;
        if (t.vertice !== undefined) T.vertice = +t.vertice;
        else if (t.meta === undefined) return;
        const prima = JSON.stringify(T.falde);
        if (t.meta !== undefined) {
          const i = +t.meta, a = f.anello[i], b = f.anello[(i + 1) % f.anello.length];
          f.anello.splice(i + 1, 0, [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2]);
          if (f.lato > i) f.lato++;
          T.vertice = i + 1;
        }
        const pr = ctx.proj(), q = pr.avanti(f.anello[T.vertice]), pts = locale(f), mossi = [];
        T.falde.forEach((g, k) => g.anello.forEach((p, i) => { if ((k === T.scelta && i === T.vertice) || (!e.altKey && k !== T.scelta && lungo(pr.avanti(p), q) < STESSO)) mossi.push([k, i]); }));
        T.presa = { prima, mossi, z: piano(pts, f)(q), meta: t.meta !== undefined ? +t.meta : null, aggancio: null };
        x.getCanvas().focus({ preventScroll: true });
        sopra();
      }, true);
      // la presa di un vertice non sposta la mappa
      for (const tipo of ["mousedown", "touchstart"]) box.addEventListener(tipo, (e) => { if (T.presa) ferma(e); }, { capture: true, passive: false });
      window.addEventListener("pointermove", (e) => {
        if (!T.on || !vivo()) return;
        const p = px(e);
        if (T.giu && lungo(p, T.giu) > PRESA) T.trascinato = true;
        if (T.presa) {
          if (!T.trascinato) return;
          const r = punto(p, T.presa.z, { libero: e.altKey, via: (k, i) => T.presa.mossi.some((u) => u[0] === k && u[1] === i) });
          if (!r.lonlat) return;
          T.presa.aggancio = r.tipo ? { ...r, schermo: p } : null;
          for (const [k, i] of T.presa.mossi) T.falde[k].anello[i] = r.lonlat.slice();
          sopra();
        } else if (T.dis && !e.buttons && x.getCanvasContainer().contains(e.target)) { T.dis.cursore = punto(p, T.quota, { libero: e.altKey }); sopra(); }
      });
      window.addEventListener("pointerup", () => {
        T.giu = null;
        const r = T.presa;
        if (!r) return;
        T.presa = null;
        const no = T.trascinato ? r.mossi.map(([k]) => motivo(T.falde[k].anello)).find(Boolean) : null;
        if (!T.trascinato || no) { T.falde = JSON.parse(r.prima); if (r.meta !== null || no) T.vertice = null; if (no) ctx.stato(`Così ${no}: il vertice è tornato dov'era.`); }
        // clic sul pallino senza trascinarlo: vale come clic sul lato; su un vertice: lo sceglie
        if (!T.trascinato) { if (r.meta !== null) latoDi(r.meta); else sopra(); return; }
        if (!no) { T.storia.push(r.prima); ctx.stato(""); }
        cambiata();
      });
      box.addEventListener("click", (e) => {
        if (!qui(e)) return;
        e.stopPropagation();
        if (T.trascinato) return;
        const p = px(e), t = T.giuSu;
        if (T.dis) {
          if (e.detail > 1) return;                          // il secondo clic del doppio clic non aggiunge niente
          const v = T.dis.vertici;
          if (t.primo && v.length > 2) { chiudiFalda(); return; }
          const q = punto(p, T.quota, { libero: e.altKey });
          if (!q.lonlat) return;
          const dista = (a) => lungo(ctx.proj().avanti(a), ctx.proj().avanti(q.lonlat));
          if (v.length > 2 && dista(v[0]) < STESSO) { chiudiFalda(); return; }
          if (v.length >= MAX_VERTICI) { ctx.stato(`Al più ${MAX_VERTICI} vertici: chiudi la falda.`); return; }
          if (!v.length || dista(v[v.length - 1]) > STESSO) v.push(q.lonlat);
          sopra();
          return;
        }
        if (t.vertice !== undefined || t.meta !== undefined) return;
        if (t.lato !== undefined) { latoDi(+t.lato); return; }
        // falda sotto il clic: la più piccola
        const { schermo, area } = calc();
        const sotto = T.falde.map((f, k) => { const pts = locale(f), z = piano(pts, f), s = f.anello.map((l, i) => schermo(l, z(pts[i]))); return s.every(Boolean) && dentro(p, s) ? { k, a: area(f.anello) } : null; })
          .filter(Boolean).sort((a, b) => a.a - b.a)[0];
        T.vertice = null; T.scelta = sotto ? sotto.k : null;
        pannello(); sopra();
      }, true);
      box.addEventListener("dblclick", (e) => { if (!qui(e)) return; ferma(e); if (T.dis && !T.trascinato) chiudiFalda(); }, true);
      window.addEventListener("keydown", (e) => {
        if (!T.on || A.stato.modo !== "modello" || /^(INPUT|SELECT|TEXTAREA)$/.test((e.target && e.target.tagName) || "")) return;
        if (!T.chiave) { if (e.key !== "Escape") return; chiudi(""); }
        else if (!vivo()) return;
        else if (e.key === "Enter" && T.dis) chiudiFalda();
        else if (e.key === "Escape") { if (T.dis) annullaDisegno(); else if (T.vertice !== null) { T.vertice = null; sopra(); } else if (!modificata()) chiudi(""); else ctx.stato("Per uscire: «Salva» o «Annulla»."); }
        else if (T.dis && (e.key === "Backspace" || e.key === "Delete")) { T.dis.vertici.pop(); sopra(); }
        else if (e.key === "Delete" || e.key === "Backspace") { if (T.vertice !== null) togliVertice(); else togliFalda(); }
        else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z" && !T.dis) indietro();
        else return;
        e.preventDefault(); e.stopImmediatePropagation();
      }, true);
      x.on("render", sopra);
    }
    function latoDi(i) { const f = scelta(); if (!f || f.lato === i) { sopra(); return; } ricorda(); f.lato = i; T.vertice = null; cambiata(); }

    return { sezione, accendi, apri, chiudi, prepara, modificata, impianto, sincronizza, sopra, attivo: () => T.on, vivo, corpo: () => T.chiave,
      // falde da mostrare al posto di quelle salvate (null: si vede il tetto attuale; vuoto: tolte tutte, si vede la stima)
      bozza: (chiave) => (T.on && T.chiave === chiave && (T.falde.length || T.prima !== "[]") ? T.falde : null),
      evidenzia: (chiave) => { T.evidenziato = chiave; if (chiave) prepara(); sopra(); },
      info: () => ({ attivo: T.on, corpo: T.chiave, falde: copia(T.falde), scelta: T.scelta, vertice: T.vertice, disegno: T.dis ? copia(T.dis) : null, quota: T.quota, avvisi: T.avvisi.slice(), modificata: modificata() }) };
  }
  window.AURA_TETTI = { crea, calcoli: { piano, discesa, daFalde, faldeForma, daCorpo, dividi, latoProposto, copertura, latoDopo } };
})();
