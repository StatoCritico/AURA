// BIM, seconda parte (25/12/2026): spazio carta, serie di tavole e stampa, gruppi e matrici, cronologia, approvazioni,
// rilievi, bacheca, lenti. Si aggiunge a pag_bim.js. Edificio, tavole, persone e numeri sono inventati.
'use strict';

/** Il foglio in SVG, in millimetri. Come in AURA le parti tagliate hanno solo la linea più spessa: niente retini. */
const FoglioBim = (() => {
  const L = 24, P = 12, H = 3.4, N = 3; // l'edificio di ModelloBim: 24 × 12 m, tre piani
  const linea = (x1, y1, x2, y2, s, c = '#111', extra = '') => `<line x1="${x1.toFixed(2)}" y1="${y1.toFixed(2)}" x2="${x2.toFixed(2)}" y2="${y2.toFixed(2)}" stroke="${c}" stroke-width="${s}" ${extra}/>`;
  const rett = (x, y, w, h, s, c = '#111', f = 'none') => `<rect x="${x.toFixed(2)}" y="${y.toFixed(2)}" width="${w.toFixed(2)}" height="${h.toFixed(2)}" fill="${f}" stroke="${c}" stroke-width="${s}"/>`;
  const testo = (x, y, t, a, o = {}) => `<text x="${x.toFixed(2)}" y="${y.toFixed(2)}" font-size="${a}" font-family="Roboto" fill="${o.c || '#111'}" ${o.g ? 'font-weight="700"' : ''} text-anchor="${o.a || 'start'}" ${o.t || ''}>${esc(t)}</text>`;
  const quota = (x1, y1, x2, y2, t) => {
    const v = Math.abs(x1 - x2) < 0.01, mx = (x1 + x2) / 2, my = (y1 + y2) / 2;
    const tacca = (x, y) => linea(x - 1, y + 1, x + 1, y - 1, 0.35, '#1f4e79');
    return linea(x1, y1, x2, y2, 0.18, '#1f4e79') + tacca(x1, y1) + tacca(x2, y2) +
      (v ? testo(x1 - 1.2, my, t, 2.6, { a: 'middle', c: '#1f4e79', t: `transform="rotate(-90 ${x1 - 1.2} ${my})"` }) : testo(mx, y1 - 1.2, t, 2.6, { a: 'middle', c: '#1f4e79' }));
  };
  /** Pianta; k = mm di foglio per metro. */
  function pianta(x, y, k, o = {}) {
    const X = v => x + v * k, Y = v => y + v * k, T = 0.5, V = 0.15;
    const r = (a, b, w, h, s = T, c) => rett(X(a), Y(b), w * k, h * k, s, c);
    let s = '';
    const muro = (a, b, l, oriz, vuoti) => { // muro tagliato, interrotto da porte e finestre; sotto il taglio il davanzale in vista
      let p = 0;
      for (const [d, w, porta] of [...vuoti, [l, 0]]) {
        s += oriz ? r(a + p, b, d - p, 0.3) : r(a, b + p, 0.3, d - p);
        if (w && !porta) s += oriz ? r(a + d, b, w, 0.3, V, '#555') : r(a, b + d, 0.3, w, V, '#555');
        p = d + w;
      }
    };
    const fin = n => Array.from({ length: n }, (_, i) => [1.4 + i * 4, 1.6]);
    muro(0, 0, L, true, fin(6)); muro(0, P - 0.3, L, true, o.terra ? [[1.4, 1.6], [5.4, 1.6], [10.8, 2.4, 1], [17.4, 1.6], [21.4, 1.6]] : fin(6));
    muro(0, 0.3, P - 0.6, false, [[4.6, 1.8]]); muro(L - 0.3, 0.3, P - 0.6, false, [[4.6, 1.8]]);
    muro(0.3, 4.9, L - 0.6, true, [[1.6, 0.9, 1], [5.6, 0.9, 1], [9.6, 0.9, 1], [13.6, 0.9, 1], [17.6, 0.9, 1], [21.6, 0.9, 1]]);
    muro(0.3, 7.1, L - 0.6, true, [[2.6, 0.9, 1], [10.2, 3.6, 1], [15.6, 0.9, 1], [20.6, 0.9, 1]]);
    for (const a of [4, 8, 12, 16, 20]) s += r(a, 0.3, 0.12, 4.6);
    for (const a of [6, 10, 14, 19]) s += r(a, 7.4, 0.12, 4.3);
    for (let i = 0; i <= 6; i++) for (let j = 0; j <= 3; j++) s += r(Math.min(i * 4, L - 0.4), Math.min(j * 4, P - 0.4), 0.4, 0.4, T + 0.1);
    for (let i = 0; i < 9; i++) s += r(10.4 + i * 0.3, 7.8, 0.3, 2.4, V, i < 5 ? '#111' : '#777');
    if (o.quote) s += quota(X(0), Y(-0.95), X(L), Y(-0.95), '24,00') + quota(X(-0.9), Y(0), X(-0.9), Y(P), '12,00') + quota(X(4.12), Y(4.4), X(8), Y(4.4), '3,88');
    if (o.sezione) for (const v of [-0.7, P + 0.1]) s += linea(X(18), Y(v), X(18), Y(v + 0.6), 0.4, '#ba1a1a') + `<path d="M${X(18)} ${Y(v + 0.3)} h-4 m0 0 l1.6 -1 v2 z" stroke="#ba1a1a" stroke-width=".4" fill="#ba1a1a"/>` + testo(X(18.3), Y(v + 0.6), 'A', 4, { g: 1 });
    return s;
  }
  function prospetto(x, y, k, o = {}) {
    const alto = N * H + 0.3, larga = o.lato ? P : L, X = v => x + v * k, Y = v => y + (alto - v) * k, V = 0.18;
    const r = (a, b, w, h, s = V, c = '#333') => rett(X(a), Y(b + h), w * k, h * k, s, c);
    let s = r(0, 0, larga, alto, 0.25, '#111');
    for (let p = 0; p <= N; p++) s += r(-0.05, p * H, larga + 0.1, 0.3);
    for (let p = 0; p < N; p++) for (let i = 0; i < (o.lato ? 1 : 6); i++) {
      if (p === 0 && i === 2 && o.fronte) { s += r(10.8, 0.3, 1.15, 2.4) + r(11.95, 0.3, 1.15, 2.4); continue; }
      if (p === 0 && i === 3 && o.fronte) continue;
      const a = o.lato ? 4.9 : 1.4 + i * 4;
      s += r(a, p * H + 1.2, 1.6, 1.5) + r(a + 0.8, p * H + 1.2, 0.01, 1.5);
    }
    s += linea(X(-1.2), Y(0), X(larga + 1.2), Y(0), 0.5);
    if (o.quote) s += quota(X(-0.9), Y(alto), X(-0.9), Y(0), '10,50');
    return s;
  }
  function sezione(x, y, k) {
    const alto = N * H + 0.3, X = v => x + v * k, Y = v => y + (alto - v) * k;
    const r = (a, b, w, h, s = 0.5, c = '#111') => rett(X(a), Y(b + h), w * k, h * k, s, c);
    let s = '';
    for (let p = 0; p <= N; p++) s += r(0, p * H, P, 0.3);
    for (let p = 0; p < N; p++) {
      const z = p * H + 0.3;
      s += r(0, z, 0.3, 0.9) + r(0, z + 2.4, 0.3, H - 2.7) + r(P - 0.3, z, 0.3, 0.9) + r(P - 0.3, z + 2.4, 0.3, H - 2.7) + r(4.9, z, 0.3, H - 0.3) + r(7.1, z, 0.3, H - 0.3);
      for (const a of [4, 8]) s += r(a, z + H - 0.8, 0.4, 0.5, 0.18, '#555');
      s += r(5.5, z, 0.9, 2.1, 0.18, '#555') + r(5.3, z + 2.3, 1.6, 0.4, 0.5) + r(1.5, z + 0.9, 1.6, 1.5, 0.18, '#555') + r(9, z + 0.9, 1.6, 1.5, 0.18, '#555');
    }
    return s + quota(X(P + 0.9), Y(H + 0.3), X(P + 0.9), Y(0.3), '3,40');
  }
  function assonometria(x, y, w, h) {
    return `<svg x="${x}" y="${y}" width="${w}" height="${h}" viewBox="195 15 630 570" preserveAspectRatio="xMidYMid meet">${ModelloBim.svg({ cx: 410, cy: 230, senza: ['terreno'] }).replace(/<svg[^>]*>|<\/svg>/g, '').replace(/fill="#[0-9a-f]+"/g, 'fill="#fff"').replace(/stroke="#[0-9a-f]+"/g, 'stroke="#444"')}</svg>`;
  }
  function cartiglio(W, HH, t) {
    const x = W - 10 - 180, y = HH - 10 - 58, X = v => x + 180 - v, Y = v => y + 58 - v;
    const l = [[180, 0, 180, 58, .5], [180, 58, 0, 58, .5], [180, 48, 0, 48, .25], [180, 28, 0, 28, .25], [180, 18, 90, 18, .18], [180, 9, 90, 9, .18], [90, 0, 90, 28, .25], [45, 0, 45, 28, .25], [90, 9, 45, 9, .18], [90, 18, 45, 18, .18], [135, 0, 135, 18, .18]];
    const c = [['', D.ente.nome, 178, 51, 3.5, 1], ['Sede', '2OSP – Ospedale Centrale', 178, 40.5, 2.5], ['Oggetto', 'Rifacimento delle coperture del Padiglione B', 178, 33, 2.2], ['Titolo della tavola', t.titolo, 178, 20, 3, 1],
      ['Contratto', '26L03', 178, 11, 2.2], ['CIG', 'Z000000000', 133, 11, 2.2], ['CUP', 'A00A00000000000', 178, 2, 2.2], ['Progettista', 'Ing. Luca Neri', 133, 2, 2.2], ['Scala', t.scala, 88, 20, 2.8], ['Formato', t.formato || 'A3', 88, 11, 2.2], ['Data', '23/12/2026', 88, 2, 2.2],
      ['Tavola', t.numero, 43, 13, 6, 1], ['Rev.', t.rev || '–', 43, 2, 3, 1], ['Stato', t.stato || 'In lavorazione', 30, 2, 2.2]];
    return rett(x, y, 180, 58, 0.5, '#111', '#fff') + l.map(([a, b, d, e, s]) => linea(X(a), Y(b), X(d), Y(e), s)).join('') +
      c.map(([e, v, a, b, h, g]) => (e ? testo(X(a), Y(b) - h - 1.1, e, 1.6, { c: '#555' }) : '') + testo(X(a), Y(b), v, h, { g })).join('');
  }
  const finestra = (x, y, w, h, t, scala) => rett(x, y, w, h, 0.18, '#777') + testo(x, y + h + 4.4, t, 3.2, { g: 1 }) + testo(x + t.length * 1.8 + 5, y + h + 4.4, scala, 2.6);
  /** tipo: insieme | pianta | prospetto | sezione */
  function dentro(t) {
    const W = 420, HH = 297;
    let s = rett(0, 0, W, HH, 0, 'none', '#fff') + rett(20, 10, W - 30, HH - 20, 0.7);
    if (t.tipo === 'insieme') {
      s += finestra(24, 14, 262, 142, 'Pianta Piano terra', '1:100') + pianta(38, 28, 10, { quote: 1, sezione: 1, terra: 1 });
      s += finestra(24, 168, 194, 106, 'Prospetto fronte', '1:125') + prospetto(35, 178, 7.2, { fronte: 1, quote: 1 });
      s += finestra(292, 14, 114, 92, 'Sezione A-A', '1:125') + sezione(298, 20, 8);
      s += finestra(292, 116, 114, 92, 'Assonometria', '1:200') + assonometria(294, 118, 110, 88);
    } else if (t.tipo === 'pianta') s += finestra(40, 24, 280, 150, 'Pianta ' + t.titolo.replace('Pianta ', ''), '1:100') + pianta(58, 38, 10, { quote: 1, terra: t.titolo.includes('terra') });
    else if (t.tipo === 'prospetto') s += finestra(40, 50, 280, 130, t.titolo, '1:100') + prospetto(58, 60, 10, { fronte: t.titolo.includes('fronte'), quote: 1 });
    else s += finestra(110, 40, 170, 140, t.titolo, '1:100') + sezione(130, 56, 10);
    return s + cartiglio(W, HH, t);
  }
  const svg = (t, stile = '') => `<svg viewBox="0 0 420 297" style="display:block;background:#fff;${stile}">${dentro(t)}</svg>`;
  return { svg, dentro };
})();

const TAVOLE_BIM = [
  { numero: 'A-101', titolo: 'Pianta Piano terra', tipo: 'pianta', scala: '1:100', rev: '01', nota: 'rev. 01 del 23/12/2026' }, { numero: 'A-102', titolo: 'Pianta Piano primo', tipo: 'pianta', scala: '1:100', rev: '01', nota: 'rev. 01 del 23/12/2026' },
  { numero: 'A-103', titolo: 'Pianta Piano secondo', tipo: 'pianta', scala: '1:100', rev: '00', nota: 'rev. 00 del 10/12/2026 · cambiata dopo l\'emissione' }, { numero: 'A-104', titolo: 'Prospetto fronte', tipo: 'prospetto', scala: '1:100', rev: '00', nota: 'rev. 00 del 10/12/2026' },
  { numero: 'A-105', titolo: 'Prospetto retro', tipo: 'prospetto', scala: '1:100', rev: '00', nota: 'rev. 00 del 10/12/2026' }, { numero: 'A-106', titolo: 'Sezione A-A', tipo: 'sezione', scala: '1:100', rev: '00', nota: 'rev. 00 del 10/12/2026' },
  { numero: 'A-107', titolo: 'Tavola d\'insieme', tipo: 'insieme', scala: 'varie', nota: 'mai emessa' }];

const etichettaBim = (t, i, c) => `<span class="riga" style="display:inline-flex;gap:5px;padding:3px 10px;border-radius:8px;border:1px solid ${c || 'var(--outline-variant)'};color:${c || 'inherit'};font-size:12.5px;font-weight:500;white-space:nowrap">${i ? ic(i, 's18') : ''}${t}</span>`;
const sottobarraBim = (voci, scelta, base, ui) => barraSchede(voci.map(([chiave, testo]) => ({ chiave, testo })), scelta, { base, ui, guida: false });
const barraModelliBim = k => sottobarraBim([['modelli', 'Modelli'], ['cronologia', 'Cronologia'], ['approvazioni', 'Approvazioni'], ['rilievi', 'Rilievi']], k, 'bim/modelli/', 'barra-modelli-bim');
const barraVerificaBim = k => sottobarraBim([['verifiche', 'Verifiche'], ['gruppi', 'Gruppi e matrici'], ['ids', 'IDS'], ['codici', 'Codici'], ['automazioni', 'Automazioni']], k, 'bim/verifica/', 'barra-verifica-bim');

/** Il pannello di sinistra e il foglio dello spazio carta, con una finestra scelta. */
function spazioCarta() {
  const f = (e, v, o = {}) => `<div style="flex:1"><div class="t-bs" style="margin-bottom:3px">${e}</div><div class="riga" style="height:34px;padding:0 10px;border:1px solid var(--outline-variant);border-radius:8px;background:var(--sc)" ${o.ui ? `data-ui="${o.ui}"` : ''}><span style="flex:1;${o.hint ? 'opacity:.6' : ''}">${v}</span>${o.tendina ? ic('expand_more', 's18') : ''}</div></div>`;
  const due = (...x) => `<div class="riga" style="gap:10px;margin-top:9px">${x.join('')}</div>`;
  const sw = (t, on) => `<div class="riga" style="gap:10px;margin-top:9px">${interruttore(on)}<span>${t}</span></div>`;
  const sez = (t, ui) => `<div class="riga" style="gap:4px;padding:9px 0;border-top:1px solid var(--outline-variant);font-weight:500" ${ui ? `data-ui="${ui}"` : ''}>${ic('chevron_right', 's18')}${t}</div>`;
  const pannello = `<div class="col" style="width:330px;flex:none;min-height:0;border-right:1px solid var(--outline-variant)" data-ui="pannello-carta"><div class="riga" style="padding:8px 6px 0 16px"><div class="t-tm" style="flex:1;font-size:16px">Disegni</div>${iconBtn('close', 'Chiudi Spazio carta')}</div>${linguetteVista('carta')}` +
    `<div class="scorre" style="padding:12px 16px 8px;flex:1">${due(`<div style="width:86px;flex:none">${f('Numero', 'A-107')}</div>`, f('Titolo', 'Tavola d\'insieme'))}<div style="margin:4px 0">${btn('text', 'Elenco delle tavole', { icona: 'architecture', compatto: true })}</div>` +
    `<div style="border:1px solid var(--outline-variant);border-radius:12px;padding:10px 12px;margin-bottom:8px" data-ui="proprieta-finestra"><div class="riga"><b style="flex:1">Pianta Piano terra</b><span class="t-bs">1:100</span></div><div class="riga" style="gap:2px;margin-top:6px">${btn('tonal', 'Entra', { compatto: true })}${['copy', 'layers_outlined', 'delete_outline'].map((i, n) => iconBtn(i, ['Copia (Ctrl+C)', 'Porta davanti', 'Togli (Canc)'][n], { piccola: true })).join('')}</div>` +
    due(f('Scala', '1:100', { tendina: 1, ui: 'carta-scala' }), f('Ruota (gradi)', '0')) + due(f('Titolo', 'Pianta Piano terra', { hint: 1 })) + due(f('Piano', 'Piano terra (quota 0 m)', { tendina: 1 })) + due(f('Taglio sul piano (m)', '1.2'), f('Si vede sotto (m)', '1.25')) +
    sw('Blocca scala e disegno', false) + sw('Linee nascoste', false) + sw('Cornice', true) + sw('Titolo con la scala', true) + due(f('Colori', 'Penne del foglio', { tendina: 1 })) + '</div>' +
    sez('Nuova finestra', 'carta-nuova-finestra') + sez('Oggetti del foglio (8)') + sez('Foglio') + sez('Cartiglio', 'carta-cartiglio') + sez('Penne e colori') + '</div>' +
    `<div class="riga" style="gap:8px;padding:8px 12px;border-top:1px solid var(--outline-variant)">${btn('outlined', 'Anteprima di stampa', { compatto: true })}${btn('filled', 'Stampa in PDF', { icona: 'print_outlined', compatto: true, ui: 'carta-stampa' })}</div></div>`;
  const S = [['near_me_outlined', 'Scegli e sposta', 1], ['straighten_outlined', 'Quota'], ['title', 'Testo'], ['horizontal_rule', 'Linea'], ['north_east', 'Freccia'], ['crop_square', 'Rettangolo'], ['cloud_outlined', 'Nuvola di revisione'], ['navigation_outlined', 'Freccia del nord'], ['tune', 'Scala grafica'], ['view_list_outlined', 'Legenda di una lente'], ['mode_comment_outlined', 'Segnalazione'], ['image_outlined', 'Immagine']];
  const barra = `<div class="riga" style="height:44px;padding:0 10px;gap:2px;border-bottom:1px solid var(--outline-variant)" data-ui="strumenti-carta">${S.map(([i, t, s]) => `<span style="border-radius:18px;${s ? 'background:var(--primary-container)' : ''}">${iconBtn(i, t, { piccola: true })}</span>`).join('')}<span class="vdiv" style="height:24px;margin:0 6px"></span>${iconBtn('undo', 'Annulla (Ctrl+Z)', { piccola: true })}${iconBtn('grid_on_outlined', 'Griglia di 5 mm', { piccola: true })}<span style="flex:1"></span>${iconBtn('remove', 'Riduci (−)', { piccola: true })}<span>49%</span>${iconBtn('add', 'Ingrandisci (+)', { piccola: true })}<span style="color:#0b7a35;font-weight:500;margin:0 8px" data-ui="carta-stato">Salvata</span></div>`;
  const k = 1.62, tacche = (n, oriz) => Array.from({ length: n + 1 }, (_, i) => `<g transform="translate(${oriz ? `${24 + 14 + i * 20 * k},0` : `0,${20 + 12 + i * 20 * k}`})"><line ${oriz ? 'y1="13" y2="20"' : 'x1="17" x2="24"'} stroke="#555" stroke-width="1"/><text font-size="9" fill="#444" ${oriz ? 'x="-3" y="10" text-anchor="end"' : 'x="9" y="-3" transform="rotate(-90 9 -3)" text-anchor="end"'}>${i * 20}</text></g>`).join('');
  const m = [[24, 14], [155, 14], [286, 14], [24, 85], [286, 85], [24, 156], [155, 156], [286, 156]].map(([x, y]) => `<rect x="${x - 1.8}" y="${y - 1.8}" width="3.6" height="3.6" fill="#fff" stroke="#1a73e8" stroke-width=".7"/>`).join('');
  const foglio = `<div style="flex:1;position:relative;overflow:hidden;background:#dfe2ea" data-ui="foglio-carta"><svg width="100%" height="100%" style="position:absolute;inset:0"><rect width="100%" height="20" fill="#f3f4f9"/><rect width="24" height="100%" fill="#f3f4f9"/><text x="4" y="13" font-size="9" fill="#444">mm</text>${tacche(21, true)}${tacche(15, false)}</svg>` +
    `<svg viewBox="0 0 420 297" style="position:absolute;left:38px;top:32px;width:${420 * k}px;background:#fff;box-shadow:0 1px 6px rgba(0,0,0,.35)">${FoglioBim.dentro(TAVOLE_BIM[6])}<rect x="24" y="14" width="262" height="142" fill="none" stroke="#1a73e8" stroke-width=".8"/>${m}</svg></div>`;
  return pannello + `<div class="col" style="flex:1;min-width:0">${barra}${foglio}</div>`;
}

/** Una nuvola di punti sopra l'edificio: punti a sorte (sempre gli stessi) sulle facce in vista, con un piccolo errore. */
function puntiRilievo(n = 9000) {
  let seme = 7;
  const a = () => (seme = (seme * 16807) % 2147483647) / 2147483647;
  const s = 19, cx = 420, cy = 262, C = Math.cos(Math.PI / 6), colori = ['#30409a', '#2b7bb8', '#2fa7a0', '#79c267', '#e5c93d', '#e0762f'];
  let r = '';
  for (let i = 0; i < n; i++) {
    const f = a(), e = (a() - 0.5) * 0.25;
    let [x, y, z] = f < .5 ? [a() * 24, 12 + e, a() * 10.4] : f < .78 ? [24 + e, a() * 12, a() * 10.4] : f < .9 ? [a() * 24, a() * 12, 10.4 + e] : [a() * 32 - 4, a() * 19 - 3, -0.1 + e];
    if (f < .5 && ((x % 4) > 1.4 && (x % 4) < 3) && ((z % 3.4) > 1.2 && (z % 3.4) < 2.7)) continue;
    r += `<circle cx="${(cx + (x - y) * C * s).toFixed(1)}" cy="${(cy + (x + y) * .5 * s - z * s).toFixed(1)}" r="1.5" fill="${colori[Math.max(0, Math.min(5, Math.floor(z / 10.6 * 6)))]}"/>`;
  }
  return r;
}

const BIM_CORNICI = { modelli: BIM_PAGINE.modelli, verifica: BIM_PAGINE.verifica, cantiere: BIM_PAGINE.cantiere, visualizzatore: BIM_PAGINE.visualizzatore };
Object.assign(BIM_PAGINE, {
  modelli(st) {
    const k = st.sotto || 'modelli';
    if (k === 'cronologia') {
      const V = [['Impianti meccanici – Padiglione B', 3, 'In verifica', 'rule_outlined', '#6a1b9a', '22/12/2026 10:42 · Ing. Sara Galli · PADB_MEC_v3.ifc', 'Abbassate le diramazioni del secondo piano sotto le travi, aggiunta la UTA 02.', 'Rispetto alla versione 2: 14 aggiunti, 27 modificati, 6 tolti', 1],
        ['Architettonico – stato di fatto', 2, 'Approvata', 'verified_outlined', '#2e7d32', '15/12/2026 09:18 · Arch. Paola Riva · OSP_ARC_v2.ifc', 'Corretti gli spessori dei muri dopo il rilievo.', 'Rispetto alla versione 1: 3 aggiunti, 58 modificati, 1 tolti', 1],
        ['Impianti meccanici – Padiglione B', 2, 'Approvata', 'verified_outlined', '#2e7d32', '03/12/2026 16:05 · Ing. Sara Galli · PADB_MEC_v2.ifc', '', 'Non ancora confrontata con la versione 1', 0]];
      return barraModelliBim(k) + `<div class="riga wrap" style="padding:12px 16px 8px;gap:10px">${tendina('Modello', 'Tutti', { larghezza: 200, compatto: true })}${campo('Caricata da', '', { larghezza: 170, compatto: true })}${campo('Dal', '01/12/2026', { larghezza: 130, compatto: true })}${campo('Al', '', { larghezza: 130, compatto: true })}${iconBtn('refresh', 'Aggiorna')}${btn('text', 'Storia di un elemento', { icona: 'history', compatto: true })}</div><div class="scorre" style="padding:4px 16px 16px" data-ui="elenco-cronologia">` +
        V.map(([t, n, s, i, c, d, nota, r, ok]) => card(`<div class="riga" style="gap:10px"><b style="font-size:15px">${esc(t)} – versione ${n}</b>${etichettaBim(s, i, c)}</div><div class="t-bs" style="margin:6px 0">${esc(d)}</div>${nota ? `<div style="margin-bottom:4px">${esc(nota)}</div>` : ''}<div>${r}</div><div class="riga" style="gap:4px;margin-top:6px">${btn('text', 'Apri', { icona: '3d_rotation', compatto: true })}${ok ? btn('text', 'Che cosa è cambiato', { icona: 'difference_outlined', compatto: true, ui: `cambiato-${n}` }) : btn('text', 'Confronta con la 1', { icona: 'sync', compatto: true })}${btn('text', nota ? 'Nota' : 'Aggiungi una nota', { icona: 'edit_note', compatto: true })}${btn('text', 'Approvazione', { icona: 'fact_check_outlined', compatto: true })}</div>`, { stile: 'margin:0 0 10px' })).join('') + '</div>';
    }
    if (k === 'approvazioni') {
      const A = [['Impianti meccanici – Padiglione B, versione 3', 'In verifica', 'rule_outlined', '#6a1b9a', 'verificata da Ing. Luca Neri · approva: Ing. Marco Ferretti', 1], ['Impianti elettrici – Padiglione B, versione 1', 'Condivisa', 'send_outlined', 'var(--primary)'], ['Architettonico – stato di fatto, versione 2', 'Approvata', 'verified_outlined', '#2e7d32'], ['Strutture, versione 1', 'In lavorazione', 'edit_outlined', ''], ['Impianti meccanici – Padiglione B, versione 2', 'Approvata', 'verified_outlined', '#2e7d32'], ['Impianti meccanici – Padiglione B, versione 1', 'Superata', 'history', '']];
      const html = barraModelliBim(k) + `<div class="scorre pad" data-ui="elenco-approvazioni"><div>È un registro interno di chi ha verificato e approvato: non è una firma digitale e non la sostituisce.</div><div class="riga wrap" style="gap:8px;margin:12px 0">${tendina('Stato', 'Tutti', { larghezza: 170, compatto: true })}${chip('Toccano a me (1)', { ui: 'toccano-a-me' })}${iconBtn('refresh', 'Aggiorna')}</div>` +
        A.map(([t, s, i, c, chi, mio]) => card(`<div class="riga"><div style="flex:1"><div style="font-size:15px;margin-bottom:6px">${esc(t)}</div><div class="riga" style="gap:8px">${etichettaBim(s, i, c)}${mio ? etichettaBim('Tocca a te', 'priority_high') : ''}${chi ? `<span>${chi}</span>` : ''}</div></div>${ic('chevron_right')}</div>`, { stile: 'margin:0 0 8px' })).join('') +
        `<div class="riga" style="gap:16px;border-top:1px solid var(--outline-variant);margin-top:14px;padding-top:12px"><div style="flex:1"><div>Chi carica non può approvare</div><div class="t-bs">Chi ha caricato una versione non può verificarla né approvarla. Vale per tutto l'ente.</div></div>${interruttore(true)}</div></div>`;
      if (st.p.stato !== 'dettaglio') return html;
      const R = [['23/12/2026 15:20', 'Ing. Luca Neri', 'Verifica positiva', 'Interferenze con le travi risolte.'], ['22/12/2026 11:05', 'Ing. Sara Galli', 'Mandata in verifica', ''], ['22/12/2026 11:02', 'Ing. Sara Galli', 'Condivisa', '']];
      return { html, sopra: [{ html: dialogo('Revisione e approvazione', `<div style="font-weight:500;font-size:16px">Impianti meccanici – Padiglione B, versione 3</div><div class="riga" style="gap:8px;margin:8px 0 12px">${etichettaBim('In verifica', 'rule_outlined', '#6a1b9a')}<span>verificata da Ing. Luca Neri · approva: Ing. Marco Ferretti</span></div><div class="riga" style="gap:8px">${btn('filled', 'Approva', { icona: 'verified_outlined', compatto: true, ui: 'approva' })}${btn('outlined', 'Respingi', { icona: 'close', compatto: true })}</div>` +
        `<div class="t-bs" style="margin:14px 0">È un registro interno di chi ha verificato e approvato: non è una firma digitale e non la sostituisce.</div><b>Registro dei passaggi (3)</b>${R.map(([q, c, p, n]) => `<div style="padding:8px 0;border-top:1px solid var(--outline-variant);margin-top:6px"><div><b style="font-weight:500">${p}</b> · ${c}</div><div class="t-bs">${q}${n ? ` · ${n}` : ''}</div></div>`).join('')}`, btn('text', 'Chiudi'), { ui: 'dialogo-approvazione', larghezza: 620 }) }] };
    }
    if (k === 'rilievi') {
      const R = [['Padiglione B, piano secondo: impianti in vista', 'Pronto', 'check', '#2e7d32', '18/12/2026', 'Rilievi Aurora S.r.l.', '18,5 milioni di punti · nel file 25,0 milioni di punti · un punto ogni 7,6 mm · PADB_P2.laz', 'Occupa 534 MB (di cui 322 MB il file originale)', 'Allineata con 4 coppie di punti, errore 8 mm', 1],
        ['Facciate del Monoblocco (drone)', 'Preparazione 62%', 'sync', 'var(--primary)', '20/12/2026', 'Rilievi Aurora S.r.l.', 'facciate_monoblocco.e57', 'Occupa 1,1 GB (di cui 1,1 GB il file originale)', 'Coordinate del file', 0]];
      const html = barraModelliBim(k) + `<div class="riga wrap" style="padding:12px 16px 8px;gap:10px">${btn('filled', 'Nuovo rilievo', { icona: 'add', ui: 'nuovo-rilievo' })}${iconBtn('refresh', 'Aggiorna')}${btn('text', 'Limiti', { icona: 'tune', compatto: true })}<span class="t-bs">I rilievi di tutte le sedi occupano 1,6 GB su 10,0 GB, 412,0 GB liberi nell'archivio</span></div><div class="scorre" style="padding:4px 16px 16px" data-ui="elenco-rilievi">` +
        R.map(([t, s, i, c, d, e, p, o, q, ok]) => card(`<div class="riga" style="align-items:flex-start"><div style="flex:1"><div style="font-size:16px;font-weight:500">${esc(t)}</div><div class="riga wrap" style="gap:6px;margin:8px 0">${etichettaBim(s, i, c)}${etichettaBim(`Rilievo del ${d}`, 'event_outlined')}${etichettaBim(e, 'construction_outlined')}</div><div class="t-bs">${p}</div><div class="t-bs">${o}</div><div class="t-bs">${q}</div></div>${iconBtn('more_vert', 'Azioni sul rilievo')}</div><div class="riga" style="gap:4px;margin-top:6px">${ok ? btn('text', 'Apri nel visualizzatore', { icona: '3d_rotation', compatto: true, ui: 'apri-rilievo' }) : ''}${btn('text', 'Originale', { icona: 'download_outlined', compatto: true })}</div>`, { stile: 'margin:0 0 10px' })).join('') + '</div>';
      if (st.p.stato !== 'nuovo') return html;
      const f = (e, v, o = {}) => `<div style="margin-top:14px;flex:1">${campo(e, v, { blocco: true, su: 'dialogo', ...o })}</div>`;
      return { html, sopra: [{ html: dialogo('Nuovo rilievo', f('Titolo', 'Copertura del Padiglione B') + `<div class="riga" style="gap:12px">${f('Data del rilievo', '22/12/2026', { suffisso: 'event_outlined' })}${f('Eseguito da (impresa o tecnico)', 'Rilievi Aurora S.r.l.')}</div>` + f('Padiglione', 'Padiglione B', { tendina: true }) +
        `<div style="margin-top:16px;font-weight:500">Nuvola di punti (.las, .laz, .ply, .e57)</div><div class="riga" style="gap:8px;margin-top:8px">${btn('outlined', 'Dal computer', { icona: 'computer' })}${btn('outlined', 'Prendi dall\'archivio', { icona: 'folder_open_outlined' })}</div><div class="t-bs" style="margin-top:6px">copertura_padB.laz (322 MB)</div>${f('Un punto ogni (mm)', '5')}<div class="t-bs" style="margin-top:4px">I punti più fitti di così si tolgono: meno spazio e disegno più veloce. 0 = tutti.</div>`, btn('text', 'Annulla') + btn('filled', 'Crea e carica'), { ui: 'dialogo-rilievo' }) }] };
    }
    const r = BIM_CORNICI.modelli(st);
    return typeof r === 'string' ? barraModelliBim(k) + r : { ...r, html: barraModelliBim(k) + r.html };
  },

  verifica(st) {
    const k = st.sotto || 'verifiche';
    if (k === 'gruppi') {
      const G = ['Condotti d\'aria', 'Tubazioni', 'Travi e pilastri', 'Pareti REI 120'];
      const cella = (n, t, g, ora, extra = '') => `<td style="padding:10px 8px;text-align:center;border:1px solid var(--outline-variant);vertical-align:middle" ${extra}><div style="font-weight:600;color:${n ? 'var(--error)' : t ? '#e65100' : '#2e7d32'}">${t ? `${n} nuove / ${t}` : 'nessuna'}</div>${g ? `<div class="t-bs">${g} da guardare</div>` : ''}<div class="t-bs">${ora}</div><div class="riga" style="justify-content:center;color:var(--primary);font-size:12.5px;gap:4px;margin-top:4px">${ic('history', 's18')}Storico</div></td>`;
      const Z = '<td style="background:var(--sc-low);border:1px solid var(--outline-variant)"></td>', no = '<td style="text-align:center;border:1px solid var(--outline-variant)"></td>', O = '23/12/2026 14:10';
      const righe = [[no, cella(2, 7, 4, O), cella(3, 23, 9, O, 'data-ui="casella-matrice"'), cella(0, 5, 0, O)], [Z, no, cella(0, 4, 1, O), cella(1, 12, 6, O)], [Z, Z, no, cella(0, 0, 0, O)], [Z, Z, Z, no]];
      return barraVerificaBim(k) + `<div class="scorre pad" data-ui="matrice">${segmenti(['Matrici (2)', 'Gruppi (6)'], 0, { senzaSpunta: true })}<div class="riga wrap" style="gap:8px;margin-top:14px">${tendina('Matrice', 'Impianti contro strutture e REI', { larghezza: 300, compatto: true })}${btn('outlined', 'Nuova matrice', { icona: 'add' })}</div><div class="t-bs" style="margin:8px 0">Elementi che si compenetrano, tolleranza 10 mm · condivisa</div>` +
        `<div class="riga wrap" style="gap:8px;margin-bottom:12px">${btn('filled', 'Controlla tutto', { icona: 'play_arrow', ui: 'controlla-tutto' })}${btn('outlined', 'Solo ciò che è cambiato', { icona: 'difference_outlined', ui: 'solo-cambiato' })}${iconBtn('edit_outlined', 'Modifica la matrice')}${iconBtn('delete_outline', 'Elimina la matrice')}${iconBtn('refresh', 'Aggiorna')}${iconBtn('download_outlined', 'Scarica la tabella')}</div>` +
        `<table style="border-collapse:collapse;width:100%;max-width:1080px;table-layout:fixed" data-ui="griglia-matrice"><tr style="background:var(--sc-high)"><th style="width:160px;border:1px solid var(--outline-variant)"></th>${G.map(g => `<th style="padding:10px 8px;font-weight:500;border:1px solid var(--outline-variant)">${esc(g)}</th>`).join('')}</tr>${G.map((g, i) => `<tr><th style="padding:10px 8px;font-weight:500;border:1px solid var(--outline-variant)">${esc(g)}</th>${righe[i].join('')}</tr>`).join('')}</table>` +
        '<div class="t-bs" style="margin-top:8px">In ogni casella: le interferenze nuove dall\'ultimo controllo e quelle in tutto. Toccala per vedere gli esiti.</div></div>';
    }
    if (k === 'codici') {
      const E = [['Locale 2.14', 'codice mancante', 'Nuovo'], ['UTA 02', 'formato errato: il segmento «Piano» deve avere una lettera e due cifre', 'Nuovo'], ['Porta tagliafuoco', 'codice doppio: lo stesso di un\'altra porta del Piano primo', 'Accettato'], ['Quadro QE-2', 'il piano del codice è P01, l\'elemento è al Piano secondo', 'Nuovo']];
      return barraVerificaBim(k) + `<div class="scorre pad" style="max-width:1000px" data-ui="codici">${segmenti(['Controllo', 'Confronto con il gestionale', 'Cerca un codice', 'Formati'], 0, { senzaSpunta: true })}<div class="riga" style="gap:8px;margin:14px 0">${btn('filled', 'Controlla i codici', { icona: 'play_arrow' })}</div>` +
        E.map(([t, d, s]) => lt({ lead: ic('error_outline'), titolo: t, sotto: `${d} · ${s}` })).join('') + '</div>';
    }
    if (k === 'ids' || k === 'automazioni') {
      const S = k === 'ids' ? [['IDS ricavato dall\'ontologia', 'ricavato dall\'ontologia, sempre aggiornato · 24 specifiche'], ['Capitolato informativo, impianti', 'versione 2 · 11 specifiche · 1 specifica non si può eseguire: apri per sapere perché']]
        : [['Modello «Impianti meccanici – Padiglione B»', 'Confronto con la versione precedente · Interferenze: matrice «Impianti contro strutture e REI» · Codici di locali e asset'], ['Tutti i modelli della sede', 'IDS «Capitolato informativo, impianti» · Controllo dell\'ontologia']];
      return barraVerificaBim(k) + `<div class="scorre pad" style="max-width:1000px"><div style="margin-bottom:12px">${btn('filled', k === 'ids' ? 'Carica un IDS' : 'Nuova automazione', { icona: k === 'ids' ? 'upload_file' : 'add' })}</div>${S.map(([t, d]) => sezione(t, `<div>${d}</div>`, btn('text', k === 'ids' ? 'Esegui' : 'Esegui adesso', { icona: 'play_arrow' }))).join('')}</div>`;
    }
    return barraVerificaBim(k) + BIM_CORNICI.verifica(st);
  },

  cantiere(st) {
    const html = BIM_CORNICI.cantiere(st);
    if (st.p.vista !== 'bacheca') return html;
    const C = { Aperta: 'var(--error)', 'In corso': 'var(--primary)', 'Da verificare': '#6a1b9a', Risolta: '#2e7d32', Chiusa: 'var(--outline)' };
    const S = [['Aperta', 7, 'Diramazione 2.4 contro la trave T2-2', 'alta', 'Ing. Sara Galli', '15/01/2027'], ['Aperta', 9, 'Muro REI senza serranda sul canale', 'alta', 'Impianti Delta S.p.A.', '20/01/2027'], ['In corso', 6, 'Porta del locale tecnico senza classe REI', 'alta', 'Ing. Luca Neri', '08/01/2027'], ['In corso', 5, 'Quota del controsoffitto diversa dalla tavola', 'media', 'Ing. Marco Ferretti', ''],
      ['Da verificare', 8, 'Quota di posa della canalina al piano primo', 'media', 'Ing. Sara Galli', '18/12/2026', 1], ['Risolta', 4, 'Manca il codice degli asset sulle UTA', 'media', 'Impianti Delta S.p.A.', ''], ['Chiusa', 3, 'Canalina attraversa il muro del filtro', 'bassa', '', '']];
    const scheda = ([, n, t, p, a, d, scaduta]) => `<div class="card" style="padding:10px 12px;margin:0 0 8px;background:var(--surface)" data-ui="cartellino-${n}"><div class="riga" style="align-items:flex-start"><span style="flex:1">${n}. ${esc(t)}</span>${iconBtn('more_vert', 'Sposta in', { piccola: true, ui: `sposta-${n}` })}</div><div class="t-bs" style="margin-top:6px">Priorità ${p}${a ? ` · ${a}` : ''}</div>${d ? `<div class="t-bs" style="${scaduta ? 'color:var(--error);font-weight:500' : ''}">scade il ${d}</div>` : ''}</div>`;
    return sottobarraBim([['segnalazioni', 'Segnalazioni'], ['giornale', 'Giornale dei lavori']], 'segnalazioni', 'bim/cantiere/', 'barra-cantiere') + `<div class="riga wrap" style="padding:10px 12px 4px;gap:8px">${btn('filled', 'Nuova', { icona: 'add', compatto: true })}${btn('outlined', 'Importa BCF', { icona: 'upload_file', compatto: true })}${btn('outlined', 'Esporta BCF', { icona: 'download_outlined', compatto: true })}${iconBtn('notifications_outlined', 'I miei avvisi per e-mail', { ui: 'avvisi-email' })}<span data-ui="scelta-bacheca">${segmenti([['', 'view_list_outlined'], ['', 'view_kanban_outlined']], 1)}</span><span style="width:8px"></span>${etichettaBim('5 aperte')}${etichettaBim('1 da verificare', '', '#6a1b9a')}${etichettaBim('1 scaduta', '', 'var(--error)')}</div>` +
      `<div class="riga" style="flex:1;min-height:0;align-items:stretch;gap:0;padding:0 6px 8px" data-ui="bacheca">${Object.keys(C).map(s => { const v = S.filter(x => x[0] === s); return `<div class="col" style="flex:1;min-width:0;margin:4px 6px;background:var(--sc-low);border-radius:12px"><div class="riga" style="padding:10px;gap:8px"><span style="width:10px;height:10px;border-radius:50%;background:${C[s]}"></span><b style="flex:1;font-weight:500">${s}</b>${v.length}</div><div style="padding:0 8px">${v.map(scheda).join('')}</div></div>`; }).join('')}</div>`;
  },

  visualizzatore(st) {
    if (st.p.stato === 'lente') {
      const R = [['Mandata', '#1f77d0', 88], ['Ripresa', '#e0762f', 60], ['Tubazioni sopra DN 50', '#2e9e57', 41], ['Senza classe di isolamento', '#d9453b', 12]];
      const p = `<div>${btn('text', 'Tutte le lenti', { compatto: true })}</div><div style="font-weight:500;margin-top:8px">Impianti da coibentare</div><div class="t-bs">Condivisa, questa sede</div><div style="margin:10px 0">${btn('outlined', 'Spegni la lente', { compatto: true })}</div><div data-ui="regole-lente">` +
        R.map(([n, c, q]) => `<div class="riga" style="gap:9px;padding:8px 0;border-bottom:1px solid var(--outline-variant)">${interruttore(true)}<span style="width:15px;height:15px;border-radius:4px;background:${c}"></span><span style="flex:1">${n}</span><span class="t-bs">${q}</span>${iconBtn('center_focus_strong', `Isola «${n}»`, { piccola: true })}</div>`).join('') + `</div><div class="riga" style="margin-top:8px">${btn('text', 'Aggiungi una regola', { icona: 'add', compatto: true })}</div>` +
        `<div style="margin-top:12px">${tendina('Una regola per ogni valore di', 'Scegli una proprietà…', { blocco: true, compatto: true })}</div><div style="margin-top:14px">${tendina('Gli altri elementi', 'in trasparenza', { blocco: true, compatto: true })}</div><div class="riga" style="gap:8px;margin-top:14px">${btn('filled', 'Salva', { compatto: true })}${btn('text', 'Esporta', { icona: 'download_outlined', compatto: true })}</div>`;
      const ev = { u0: '#2e9e57', u1: '#2e9e57', u2: '#2e9e57', a0: '#1f77d0', a1: '#1f77d0', a2: '#1f77d0' };
      for (let z = 0; z < 3; z++) for (let i = 1; i < 6; i++) ev[`r${z}${i}`] = i === 3 && z === 2 ? '#d9453b' : '#e0762f';
      return vistaIntera('lenti', pannelloVista('Lenti', p), { fantasma: true, taglio: 9.95, evidenzia: ev }, '', `<div class="riga" style="position:absolute;left:50%;top:12px;transform:translateX(-50%);height:42px;padding:0 6px 0 16px;gap:10px;border-radius:21px;background:var(--surface);box-shadow:0 2px 8px rgba(0,0,0,.28);white-space:nowrap">Lente «Impianti da coibentare»${btn('text', 'Spegni', { compatto: true })}</div>`);
    }
    if (st.p.stato === 'rilievo') {
      const cur = (t, v, q) => `<div style="margin-top:12px"><div class="t-bs">${t}</div><div class="riga" style="gap:10px"><div style="flex:1;height:4px;border-radius:2px;background:linear-gradient(90deg,var(--primary) ${q}%,var(--sc-highest) ${q}%)"></div><span class="t-bs">${v}</span></div></div>`;
      const p = card(`<div class="riga" style="gap:10px">${interruttore(true)}<b style="flex:1;font-weight:500">Facciate del Padiglione B</b>${iconBtn('center_focus_strong', 'Inquadra', { piccola: true })}</div><div class="t-bs" style="margin-top:6px">rilievo del 18/12/2026 · Rilievi Aurora S.r.l. · 18,5 milioni di punti · un punto ogni 7,6 mm</div><div class="t-bs">Allineata con 4 coppie di punti, errore 8 mm</div>`, { ui: 'rilievo-acceso', stile: 'margin:0' }) + '<div class="t-bs" style="margin:8px 0">1,2 milioni di punti a video</div><b>Aspetto</b>' +
        `<div style="margin-top:10px">${tendina('Colore', 'Quota', { blocco: true, compatto: true })}</div><div class="riga" style="gap:8px;margin-top:8px"><span class="t-bs">0,00 m</span><div style="flex:1;height:8px;border-radius:4px;background:linear-gradient(90deg,#30409a,#2b7bb8,#2fa7a0,#79c267,#e5c93d,#e0762f)"></div><span class="t-bs">10,52 m</span></div>` + cur('Dimensione dei punti', '2,0 px', 20) + cur('Trasparenza', '0%', 0) +
        `<div style="margin-top:14px">${tendina('Punti a video', 'Automatico (ora 1,2 milioni)', { blocco: true, compatto: true })}</div><div class="riga" style="gap:10px;margin-top:12px">${interruttore(false)}<span>Mostra anche i punti dietro al modello</span></div><div style="margin-top:14px"><b>Misura e posizione</b></div><div class="riga wrap" style="gap:6px;margin-top:8px">${btn('outlined', 'Misura fra due punti', { icona: 'straighten_outlined', compatto: true })}${btn('outlined', 'Allinea al modello', { compatto: true, ui: 'allinea-modello' })}</div>`;
      const svg = ModelloBim.svg({}).replace('</svg>', puntiRilievo() + '</svg>');
      return barraModelli() + `<div class="col" style="flex:1;min-height:0">${barraVista('nuvole')}<div class="riga" style="flex:1;min-height:0;align-items:stretch;gap:0">${pannelloVista('Rilievi', p)}<div style="flex:1;min-width:0;position:relative" data-ui="modello-3d"><div style="position:absolute;inset:0">${svg}</div></div></div></div>`;
    }
    return BIM_CORNICI.visualizzatore(st);
  },

  // frontend/src/lib/ui/bim/tavole*.dart, bim/src/web/pannelli/carta.ts
  tavole(st) {
    const k = st.sotto || 'serie';
    const barra = sottobarraBim([['serie', 'Serie'], ['stampe', 'Stampe'], ['cartigli', 'Cartigli']], k, 'bim/tavole/', 'barra-tavole');
    const f = (e, v, o = {}) => `<div style="margin-top:12px;flex:1">${(o.t ? tendina : campo)(e, v, { blocco: true, compatto: true, su: 'dialogo', ...o })}</div>`;
    const sw = (t, on, s = '') => `<div class="riga" style="gap:12px;margin-top:10px"><div style="flex:1"><div>${t}</div>${s ? `<div class="t-bs">${s}</div>` : ''}</div>${interruttore(on)}</div>`;
    if (st.p.stato === 'editor') return barra + `<div class="riga" style="padding:2px 8px;gap:4px;border-bottom:1px solid var(--outline-variant)">${iconBtn('arrow_back', 'Torna alla serie')}<b style="flex:1;font-weight:500">A-107 – Tavola d'insieme</b></div><div class="col" style="flex:1;min-height:0">${barraVista('carta')}<div class="riga" style="flex:1;min-height:0;align-items:stretch;gap:0">${spazioCarta()}</div></div>`;
    const conDialogo = html => {
      if (st.p.stato === 'stampa') return { html, sopra: [{ html: dialogo('Stampa di 12 tavole', f('Che cosa si stampa', 'Lo stato attuale, ridisegnato dal modello', { t: 1 }) + f('File', 'Un PDF unico', { t: 1, ui: 'stampa-file' }) + f('Nome del file', 'Tavole 2026-12-23') + `<div class="riga" style="gap:10px">${f('Ridimensiona', 'Tutto in A3', { t: 1, ui: 'stampa-ridimensiona' })}${f('Colori', 'Bianco e nero', { t: 1 })}${f('Spessori', '× 1', { t: 1 })}</div><div class="t-bs" style="margin-top:4px">Su ogni tavola ridotta si scrivono «ridotta» e la scala vera.</div>` +
        sw('Senza le segnalazioni appuntate', false) + sw('Scrivi «NON APPROVATA»', true, 'Solo sulle tavole delle serie non ancora approvate') + f('Altra filigrana (es. BOZZA)', '') + sw('Elenco degli elaborati', true, 'In prima pagina, con i segnalibri'), btn('text', 'Annulla') + btn('filled', 'Stampa in PDF', { ui: 'stampa-avvia' }), { ui: 'dialogo-stampa', larghezza: 560 }) }] };
      if (st.p.stato === 'avanzamento') return { html, sopra: [{ html: dialogo('Stampa in PDF', '<div style="height:4px;border-radius:2px;background:linear-gradient(90deg,var(--primary) 58%,var(--sc-highest) 58%);margin:4px 0 12px"></div><div>7 di 12 · A-107 Tavola d\'insieme</div><div style="margin-top:12px">Lasciare aperta questa scheda del browser fino alla fine.</div>', btn('text', 'Annulla'), { ui: 'dialogo-avanzamento', larghezza: 520 }) }] };
      if (st.p.stato === 'pronti') return { html, sopra: [{ html: dialogo('File pronti', `${lt({ lead: ic('picture_as_pdf_outlined'), titolo: 'Tavole 2026-12-23.pdf', sotto: '1,4 MB · 13 pagine', trail: ic('download_outlined'), ui: 'file-pronto', stile: 'padding-left:0' })}<div style="margin:8px 0 12px">I file restano a disposizione 7 giorni in «Stampe».</div>${btn('text', 'Elenco degli elaborati', { icona: 'download_outlined', compatto: true })}`, btn('filled', 'Chiudi'), { ui: 'dialogo-pronti', larghezza: 520 }) }] };
      return html;
    };
    if (k === 'cartigli') return barra + `<div class="scorre pad">${card(`<b>Cartiglio di AURA</b> · 180 × 58 mm · Predefinito`)}</div>`;
    if (k === 'stampe') {
      const riga = (n, t, s, on) => `<div class="riga" style="gap:14px;padding:7px 16px">${check(on)}<div style="flex:1"><div>${n} – ${esc(t)}</div><div class="t-bs">${s}</div></div></div>`;
      const gr = t => `<div style="font-weight:500;padding:12px 16px 2px">${t}</div>`;
      return conDialogo(barra + `<div class="scorre" data-ui="elenco-stampe"><div style="padding:12px 12px 0">${segmenti(['Scegli e stampa', 'Registro'], 0, { senzaSpunta: true })}</div><div class="riga wrap" style="padding:12px;gap:8px" data-ui="filtri-stampe">${chip('2OSP – Ospedale Centrale', { chiudi: true })}${chip('2CDC – Casa della Comunità Centro', { chiudi: true })}${chip('Altra sede', { icona: 'add' })}${campo('Numero, titolo o serie', '', { larghezza: 210, compatto: true, prefisso: 'search' })}${tendina('Serie', 'Tutte', { larghezza: 150, compatto: true })}${tendina('Disciplina', 'Tutte', { larghezza: 150, compatto: true })}${tendina('Formato', 'Tutti', { larghezza: 110, compatto: true })}${tendina('Revisione', 'Tutte', { larghezza: 150, compatto: true })}${tendina('Stato', 'Tutti', { larghezza: 130, compatto: true })}${tendina('Ordine nel file', 'Sede, serie, tavola', { larghezza: 190, compatto: true })}</div>` +
        `<div class="riga" style="padding:0 12px;gap:8px">${btn('filled', 'Stampa (12)', { icona: 'print_outlined', ui: 'stampa-massiva' })}${btn('text', 'Togli tutte')}<span>12 tavole con questi filtri</span></div><div class="riga" style="gap:14px;padding:10px 16px 0">${check(true)}<span>Tutte quelle in elenco</span></div>` +
        gr('Ospedale Centrale · Padiglione B, progetto esecutivo') + TAVOLE_BIM.map(t => riga(t.numero, t.titolo, `A3 · ${t.scala} · ${t.nota} · In lavorazione`, true)).join('') + gr('Casa della Comunità Centro · Stato di fatto') + [['SF-01', 'Pianta Piano terra'], ['SF-02', 'Pianta Piano primo'], ['SF-03', 'Prospetto fronte'], ['SF-04', 'Sezione A-A'], ['SF-05', 'Sezione B-B']].map(([n, t]) => riga(n, t, 'A2 · 1:50 · rev. 00 del 02/12/2026 · In lavorazione', true)).join('') + '</div>');
    }
    const griglia = TAVOLE_BIM.map((t, i) => `<div class="card" style="margin:0;overflow:hidden" data-ui="tavola-${i}"><div style="position:relative;height:178px;background:var(--sc-low);padding:8px 14px"><div style="width:228px;margin:0 auto;box-shadow:0 1px 4px rgba(0,0,0,.3)">${FoglioBim.svg(t)}</div><span style="position:absolute;left:10px;top:10px;background:var(--surface);border-radius:4px">${check(st.p.scelte && i < 3)}</span></div><div class="riga" style="padding:8px 2px 8px 12px"><div style="flex:1;min-width:0"><div style="font-weight:500">${t.numero} – ${esc(t.titolo)}</div><div class="t-bs">A3 · ${t.scala} · ${t.nota}</div></div>${iconBtn('more_vert', `Azioni sulla tavola ${t.numero}`, { piccola: true })}</div></div>`).join('');
    const html = barra + `<div class="riga" style="padding:4px 8px;gap:4px">${iconBtn('arrow_back', 'Tutte le serie')}<div class="t-tm" style="flex:1;font-size:16px">PE-ARCH – Padiglione B, progetto esecutivo</div>${etichettaBim('In lavorazione')}</div><div class="scorre" style="padding:4px 12px 16px"><div class="riga wrap" style="gap:8px;margin-bottom:12px">${btn('outlined', 'Genera dai modelli', { icona: 'layers_outlined', ui: 'genera-modelli' })}${btn('outlined', 'Nuova tavola', { icona: 'add' })}${btn('outlined', 'Stampa tutte', { icona: 'print_outlined', ui: 'stampa-tutte' })}${btn('outlined', 'Emetti revisione', { icona: 'verified_outlined', ui: 'emetti-revisione' })}${iconBtn('download_outlined', 'Scarica la tabella')}${iconBtn('more_vert', 'Altro sulla serie')}</div>` +
      `<div style="display:grid;grid-template-columns:repeat(4,1fr);gap:8px" data-ui="griglia-tavole">${griglia}</div></div>`;
    if (st.p.stato === 'genera') return { html, sopra: [{ html: dialogo('Genera le tavole dai modelli', `<b style="font-weight:500">Modelli da disegnare insieme</b>${['Architettonico – stato di fatto · versione 2', 'Strutture · versione 1'].map(t => `<div class="riga" style="gap:10px;margin-top:7px">${check(true)}${t}</div>`).join('')}<div style="margin-top:14px"><b style="font-weight:500">Piante</b></div><div class="riga wrap" style="gap:8px;margin-top:6px">${['Piano terra (quota 0 m)', 'Piano primo (quota 3,4 m)', 'Piano secondo (quota 6,8 m)'].map(t => chip(t, { sel: true, spunta: true, compatto: true })).join('')}</div>${f('Taglio a (m dal piano)', '1,2')}` +
      `<div style="margin-top:14px"><b style="font-weight:500">Prospetti</b></div><div class="riga wrap" style="gap:8px;margin-top:6px">${[['Prospetto fronte', 1], ['Prospetto retro', 1], ['Prospetto sinistro'], ['Prospetto destro']].map(([t, s]) => chip(t, { sel: s, spunta: true, compatto: true })).join('')}</div><div style="margin-top:14px"><b style="font-weight:500">Sezioni verticali</b></div><div class="riga" style="gap:10px;margin-top:6px">${check(true)}<div><div>Sezione A-A</div><div class="t-bs">A metà edificio, guardando verso x decrescenti</div></div></div>` +
      `<div style="margin-top:14px"><b style="font-weight:500">Impaginazione</b></div><div class="riga" style="gap:10px">${f('Formato', 'A3', { t: 1 })}${f('Scala', '1:100', { t: 1 })}${f('Primo numero (es. A-101)', 'A-101')}</div>${sw('Se un disegno non ci sta, dividilo in più fogli', true, 'Con una striscia in comune e un quadro d\'unione. Altrimenti si dice che cosa non ci sta e la tavola non si crea.')}`, btn('text', 'Annulla') + btn('filled', 'Genera', { ui: 'genera-avvia' }), { ui: 'dialogo-genera', larghezza: 620 }) }] };
    return conDialogo(html);
  },
});
