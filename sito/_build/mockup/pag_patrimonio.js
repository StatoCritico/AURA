// Patrimonio: Mappa, Identifica, Ambiti, Comuni, Sedi, Padiglioni, Catasto, Visure, Rendicontazioni.
'use strict';
const pagina = (...parti) => `<div class="pagina">${parti.join('')}</div>`;
const sedeLabel = s => `${s.codice} – ${s.denominazione}`;
const sn = b => b ? 'Sì' : 'No';
const num = n => n ? Number(n).toLocaleString('it-IT', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : '';

/** Barra dei comandi delle tabelle (BarraExcel, ui/comune/excel.dart). */
function barraExcel(o = {}) {
  const b = (icona, tip, dis) => iconBtn(icona, tip, { dis, piccola: true, cls: 'xls' });
  const sep = '<span class="xls-sep"></span>', s = !o.scelta;
  return `<span class="riga" style="gap:0" data-ui="barra-excel">${b('undo', 'Annulla (Ctrl+Z)', !o.modifiche)}${b('redo', 'Ripristina (Ctrl+Y)', true)}${sep}` +
    `${b('content_cut', 'Taglia (Ctrl+X)', s)}${b('content_copy', 'Copia (Ctrl+C)', s)}${b('content_paste', 'Incolla (Ctrl+V)', s)}${sep}` +
    `${b('vertical_align_bottom', 'Riempi in basso (Ctrl+D)', s)}${b('keyboard_tab', 'Riempi a destra (Ctrl+R)', s)}${b('backspace_outlined', 'Cancella il contenuto (Canc)', s)}${sep}` +
    `${b('select_all', 'Seleziona tutto (Ctrl+A)')}${b('filter_alt_outlined', 'Filtro: mostra o nasconde le frecce nelle intestazioni')}${sep}</span>` +
    (o.conto ? `<span class="t-bs var">${esc(o.conto)}</span>` : '');
}

/**
 * Griglia del Patrimonio: comandi di Excel in alto, frecce del filtro nelle intestazioni.
 * o.sel: riga attiva; o.zona: [riga da, riga a, colonna da, colonna a] selezionata (colonna 0: ID).
 */
function grigliaPatrimonio(colonne, righe, o = {}) {
  const z = o.zona || (o.sel >= 0 ? [o.sel, o.sel, 1, 1] : null);
  const celle = z ? (z[1] - z[0] + 1) * (z[3] - z[2] + 1) : 0;
  const barra = `<div class="riga wrap" style="gap:4px 8px;padding:4px 8px" data-ui="barra-griglia">` +
    campo('', '', { hint: 'Cerca', prefisso: 'search', compatto: true, larghezza: 220 }) + iconBtn('refresh', 'Ricarica') +
    barraExcel({ scelta: !!z, modifiche: o.modifiche, conto: celle > 1 ? `${z[1] - z[0] + 1} × ${z[3] - z[2] + 1} · Conteggio: ${celle}` : '' }) +
    `<span class="riga" style="gap:6px;padding:0 8px" data-ui="scarica">${ic('download', 's18')}<span>Scarica</span>${ic('arrow_drop_down')}</span>` +
    `<span class="t-bs">${o.totale ?? righe.length} righe</span></div>`;
  const cols = [{ t: 'ID', w: 86 }, ...colonne.map(c => ({ ...c, w: (c.w || 120) + 24, filtro: true }))];
  const cella = (v, i, j) => {
    if (!z || i < z[0] || i > z[1] || j < z[2] || j > z[3]) return v;
    return { html: `<span class="zona ${i === z[1] && j === z[3] ? 'angolo' : ''}">${v && typeof v === 'object' ? v.html : esc(v)}</span>` };
  };
  const righeHtml = righe.map((r, i) => [{ html: `${check(false)}<span style="vertical-align:middle">${r[0]}</span>` }, ...r.slice(1).map((v, j) => cella(v, i, j + 1))]);
  return `<div class="col" style="flex:1;min-height:0">${barra}<div class="trina" style="flex:1;min-height:0;display:flex;margin:0 8px 4px">` +
    tabella(cols, righeHtml, { sel: z ? z[0] : -1, ui: 'griglia' }) + `</div><div class="t-bs" style="padding:0 12px 6px;min-height:20px">${o.modifiche ? 'Salvato' : ''}</div></div>` +
    `<div style="position:absolute;right:20px;bottom:16px">${btn('filled', 'Nuovo', { icona: 'add', ui: 'nuovo' })}</div>`;
}

/** Il filtro automatico di una colonna (ui/comune/filtro_excel.dart). */
function pannelloFiltro(titolo, valori, pos) {
  const n = {};
  valori.forEach(v => { n[v] = (n[v] || 0) + 1; });
  const voce = (icona, testo, dis) => `<div class="riga" style="padding:7px 12px;gap:10px;${dis ? 'opacity:.4' : ''}">${ic(icona, 's18')}<span>${esc(testo)}</span></div>`;
  const riga = (testo, conto) => `<div class="riga" style="padding:0 12px;gap:6px">${check(true)}<span style="flex:1">${esc(testo)}</span><span class="t-bs var">${conto ?? ''}</span></div>`;
  return { html: `<div class="menu" data-ui="filtro-colonna" style="left:${pos.x}px;top:${pos.y}px;width:290px;padding:4px 0">` +
    voce('arrow_upward', 'Ordina dalla A alla Z') + voce('arrow_downward', 'Ordina dalla Z alla A') + '<div class="msep"></div>' +
    voce('filter_alt_off_outlined', `Cancella filtro da «${titolo}»`, true) +
    `<div style="padding:4px 10px">${tendina('', 'Condizione…', { compatto: true, blocco: true })}</div><div style="padding:4px 10px">${campo('', '', { hint: 'Cerca', prefisso: 'search', compatto: true, blocco: true })}</div>` +
    riga('(Seleziona tutto)') + Object.keys(n).sort().map(v => riga(v, n[v])).join('') +
    `<div class="riga" style="justify-content:flex-end;padding:8px 10px;gap:8px">${btn('text', 'Annulla')}${btn('filled', 'OK')}</div></div>` };
}

/** Il menu del tasto destro (menuExcel, ui/comune/excel.dart). */
function menuTastoDestro(pos) {
  return { html: menu([{ testo: 'Vai a scheda', icona: 'open_in_new' }, { testo: 'Copia il collegamento alla scheda', icona: 'link' }, '-',
    { testo: 'Taglia', icona: 'content_cut' }, { testo: 'Copia', icona: 'content_copy' }, { testo: 'Copia con le intestazioni', icona: 'table_chart_outlined' }, { testo: 'Incolla', icona: 'content_paste' }, '-',
    { testo: 'Riempi in basso', icona: 'vertical_align_bottom' }, { testo: 'Riempi a destra', icona: 'keyboard_tab' }, { testo: 'Cancella il contenuto', icona: 'backspace_outlined' }, '-',
    { testo: 'Seleziona la riga', icona: 'table_rows_outlined' }, { testo: 'Seleziona la colonna', icona: 'view_column_outlined' }, '-',
    { testo: 'Ordina in modo crescente', icona: 'arrow_upward' }, { testo: 'Filtra per il valore della cella', icona: 'filter_alt_outlined' }], pos, { denso: true, ui: 'menu-tasto-destro' }) };
}

function filtroSuperiore(et, val) { return tendina(et, val || 'Tutti', { compatto: true, larghezza: 210 }); }

// ---- Mappa ---------------------------------------------------------------------------------------
function pannelloLivelli(o = {}) {
  const cas = (on, testo, nota, simbolo) => `<div class="liv">${check(on)}<div style="padding:9px 0 6px">` +
    `<div class="riga" style="gap:6px">${simbolo || ''}<span>${esc(testo)}</span></div>${nota ? `<div class="t-bs var">${esc(nota)}</div>` : ''}</div></div>`;
  const sim = (forma, colore, sc = 1) => `<svg width="${14 * sc}" height="${14 * sc}" viewBox="-8 -8 16 16">${Mappa.simbolo(0, 0, forma, colore, 6.2)}</svg>`;
  const ed = D.sedi.filter(s => s.tipo === 'edificio' && !s.dismessa).length, te = D.sedi.filter(s => s.tipo === 'terreno').length;
  const cat = (sc, luce, testo, n) => `<div class="riga" style="padding:2px 0"><span style="width:24px;display:flex;justify-content:center">${sim('cerchio', Mappa.tono('#1E88E5', luce), sc)}</span><span class="t-bs">${esc(testo)} (${n})</span></div>`;
  return `<div class="pannello-livelli" data-ui="pannello-livelli"><div class="riga" style="padding-left:12px">${ic('layers_outlined', 's18')}<span class="t-ts" style="flex:1">Livelli</span>${iconBtn('chevron_right', 'Chiudi il pannello dei livelli')}</div>` +
    `<div class="scorre" style="padding:0 12px 8px">` +
    `<div class="titoletto">Sfondo</div>` + cas(true, 'Ortofoto AGEA', 'tutta Italia, voli 2022-2024 (20 cm)') + cas(false, 'Mappa (OpenStreetMap)', 'sotto l\'ortofoto') +
    cas(true, 'Confini amministrativi', 'regioni; province da zoom 7; comuni da zoom 9 (ISTAT)') + cas(true, 'Nomi dei comuni', 'sopra i 10.000 abitanti da zoom 7; tutti da zoom 11') +
    `<div class="titoletto">Sedi</div>` + cas(true, `Edifici (${ed})`, 'ad anello da zoom 15', sim('cerchio', '#1E88E5')) + cas(true, `Terreni (${te})`, '', sim('rombo', '#2E9D4F')) +
    cas(true, 'Sedi dismesse (2)', '', sim('cerchio', '#9A9A9A')) +
    cas(true, 'Contorni delle sedi', 'retino sulle particelle catastali (AdE) e sui corpi degli edifici · visibile da zoom 16', '<span style="width:14px;height:14px;display:inline-block;background:rgba(30,136,229,.35);border:1.5px solid #1E88E5"></span>') +
    `<div class="titoletto">Categorie</div>` + cat(1.25, .38, 'Ospedali: più grandi e più chiari', 7) + cat(1, 0, 'Distretto', 6) + cat(.75, -.32, 'Territorio (anche supporto, terreni): più piccoli e più scuri', 7) +
    `<div class="titoletto">Catasto</div>` + cas(o.particelle !== false, 'Particelle catastali', 'visibile da zoom 16') + cas(false, 'Contorni degli edifici', 'visibile da zoom 16') +
    `<div class="titoletto">Vista 3D</div><div class="t-bs">Con «3D» gli edifici si alzano dallo zoom 15 dove EuGEnio ha gli archivi (DB topografici regionali). Ctrl + trascinamento ruota e inclina. «Modello»: da vicino gli edifici con i tetti (disegnati dagli utenti, salvati in AURA, o stimati da EuGEnio) e le finestre indicative (1/8 della superficie in pianta per piano), come i «Modelli 3D» di EuGEnio.</div>` +
    '</div></div>';
}
const modoMappa = v => segmenti([['2D'], ['3D'], ['Modello']].map(x => x[0]), v === '3d' ? 1 : v === 'modello' ? 2 : 0, { senzaSpunta: true, ui: 'modo-mappa' });
const CREDITI_MAPPA = [['EuGEnio', 'Paolo Bianco – Stato Critico', 'AGPL-3.0'], ['Ortofoto RGB AGEA 2022-2024', 'AGEA – Agenzia per le Erogazioni in Agricoltura', 'CC BY 4.0'], ['OpenStreetMap', 'contributori di OpenStreetMap', 'ODbL'],
  ['Cartografia catastale WMS', 'Agenzia delle Entrate', 'CC BY 4.0'], ['Confini delle unità amministrative (generalizzati)', 'ISTAT', 'CC BY 4.0'], ['MapLibre GL JS', 'MapLibre', 'BSD-3-Clause'], ['PMTiles', 'Protomaps', 'BSD-3-Clause']];

function paginaMappa(st) {
  const v = st.p.vista || (st.p.stato === 'sede' || st.p.zoom === 'sede' || st.p.modo3d ? 'sede' : 'territorio');
  const vista = ['3d', 'modello'].includes(st.p.modo3d) ? st.p.modo3d : v;
  const popup = st.p.stato === 'sede' ? `<div class="popup-mappa" data-ui="riquadro-sede" style="left:calc(50% - 150px);top:calc(50% - 175px);width:300px">` +
    `<div style="font-weight:700;font-size:14px">2OSP · Ospedale Centrale</div><div>Via dei Tigli 12, Perugia</div><div style="color:#555">edificio · ospedale · indisponibile</div>` +
    `<div style="margin-top:6px"><a>Apri la scheda della sede</a> · <a>Catasto</a> · <a>Padiglioni (5)</a></div></div>` : '';
  const strumenti = `<div class="riga wrap" style="gap:8px 10px;padding:12px 12px 4px" data-ui="strumenti-mappa">` +
    btn('outlined', 'Territorio', { icona: 'map_outlined', tip: 'Inquadra tutto il territorio dell\'ente' }) + btn('outlined', 'Inquadra le sedi', { icona: 'center_focus_strong' }) +
    modoMappa(vista) + `<span class="t-bs">${v === 'territorio' ? 20 : 2} sedi sulla mappa</span>` +
    tendina('Ambito', st.p.ambito ? `${st.p.ambito} – ${D.ambiti[st.p.ambito - 1].nome}` : 'Tutti', { compatto: true, larghezza: 200, ui: 'scelta-ambito' }) +
    tendina('Nomi delle sedi', 'Ospedali', { compatto: true, larghezza: 170, ui: 'scelta-nomi' }) + tendina('Codici delle sedi', 'Distretto', { compatto: true, larghezza: 170, ui: 'scelta-codici' }) + '</div>';
  const sopra = [];
  if (st.p.stato === 'menu_ambito') sopra.push({ ancora: 'scelta-ambito', html: menu([{ testo: 'Tutti', sel: true }, ...D.ambiti.map(a => `${a.numero} – ${a.nome}`)], {}, { larghezza: 200, ui: 'menu-ambito' }) });
  const mappaHtml = Mappa.riquadro({ vista, popup, ambito: Number(st.p.ambito) || 0, ui: 'mappa' });
  return { html: pagina(strumenti, `<div class="riga" style="flex:1;min-height:0;align-items:stretch;gap:0">${mappaHtml}<div class="vdiv"></div>${st.p.livelli === 'chiuso' ? `<div>${iconBtn('layers_outlined', 'Apri il pannello dei livelli')}</div>` : pannelloLivelli()}</div>`, crediti(CREDITI_MAPPA.slice(0, 5))), sopra };
}

// ---- Identifica ----------------------------------------------------------------------------------
function paginaIdentifica(st) {
  const strumenti = `<div class="riga wrap" style="gap:8px 12px;padding:12px 12px 4px">` +
    campo('Sede da correggere (codice o nome)', '2OSP – Ospedale Centrale', { compatto: true, larghezza: 330, prefisso: 'search', ui: 'sede-da-correggere' }) +
    btn('outlined', 'Carica le particelle qui', { icona: 'download_outlined', ui: 'carica-particelle' }) + btn('outlined', 'Vai alla sede', { icona: 'center_focus_strong' }) +
    modoMappa('2d') + '<span class="t-bs">46 particelle caricate</span></div>';
  const pal = s => `<span class="pallino" style="background:${Mappa.coloriId[s]}"></span>`;
  const rigaP = (stato, titolo, dett, azione) => `<div class="riga" style="padding:1px 0">${pal(stato)}<div style="flex:1"><div${stato === 'togli' ? ' style="text-decoration:line-through"' : ''}>${titolo}</div>${dett ? `<div class="t-bs var">${dett}</div>` : ''}</div>${azione}</div>`;
  const tit = t => `<div class="titoletto" style="margin-top:14px">${t}</div>`;
  const pannello = `<div class="scorre" style="width:380px;flex:none;padding:8px 12px 12px" data-ui="pannello-identifica">` +
    `<div class="t-tm">2OSP – Ospedale Centrale</div><div class="t-bs">Via dei Tigli 12 · Perugia · codice catastale G478</div>` +
    `<div class="t-bs" style="margin-top:6px">Contorno: calcolato, 2 particelle.</div>` +
    tit('Particelle della sede (3)') +
    rigaP('sede', 'Perugia foglio 251 particella 118', 'sub 1, 2', iconBtn('remove_circle_outline', 'Togli dalla sede')) +
    rigaP('sede', 'Perugia foglio 251 particella 119', 'senza subalterno', iconBtn('remove_circle_outline', 'Togli dalla sede')) +
    rigaP('togli', 'Perugia foglio 251 particella 355', 'sub 3 · fuori dal contorno', iconBtn('undo', 'Non togliere')) +
    tit('Da aggiungere (2)') +
    [['342', ''], ['343', 'anche di 2CDC']].map(([n, altra]) => `<div class="riga" style="align-items:flex-start;padding-bottom:6px">${pal('aggiungi')}<div style="flex:1"><div>Perugia foglio 251 particella ${n}</div>` +
      (altra ? `<div class="t-bs" style="color:#F08A00">${altra}</div>` : '') + `<div style="margin-top:4px">${campo('Subalterni (es. 1-5, 8)', n === '342' ? '3' : '', { compatto: true, blocco: true, helper: 'vuoto: una riga senza subalterno' })}</div></div>${iconBtn('close', 'Non aggiungere')}</div>`).join('') +
    `<div class="riga wrap" style="margin-top:12px">${btn('filled', 'Anteprima e conferma…', { icona: 'fact_check_outlined', ui: 'anteprima-conferma' })}${btn('text', 'Annulla le scelte')}</div>` +
    tit('Legenda') + [['sede', 'della sede'], ['aggiungi', 'da aggiungere'], ['togli', 'da togliere'], ['altra', 'di un\'altra sede']].map(([s, t]) => `<div class="riga t-bs" style="padding:2px 0">${pal(s)}${t}</div>`).join('') +
    `<div class="t-bs var" style="margin-top:8px">Clic su una particella per aggiungerla o toglierla; Maiuscolo + trascinamento per sceglierne tante insieme, trascina il segnaposto per spostare il punto della sede.</div></div>`;
  const sopra = [];
  if (st.p.stato === 'anteprima') {
    const ops = ['Aggiungi al catasto: Perugia foglio 251 particella 342 sub 3', 'Aggiungi al catasto: Perugia foglio 251 particella 343 (senza subalterno)',
      'Togli dal catasto: Perugia foglio 251 particella 355 sub 3', 'Ricalcola il contorno della sede (4 particelle)'];
    sopra.push({ html: dialogo('Correzione di 2OSP – Ospedale Centrale',
      ops.map(o => `<div class="riga on" style="min-height:40px">${check(true)}<span>${esc(o)}</span></div>`).join('') +
      `<div class="riga on" style="align-items:flex-start">${check(true)}<div style="padding-top:8px"><div>Chiedi le visure delle particelle aggiunte</div><div class="t-bs var">Con visura-api; poi Visure → Allinea dati propone i subalterni (serve «Usa» su Visure)</div></div></div>` +
      `<div class="riga t-bs" style="margin-top:6px;align-items:flex-start">${ic('info_outline', 's16', 'color:var(--tertiary)')}<span>La particella 343 è anche nel catasto di 2CDC: resta anche lì.</span></div>`,
      btn('text', 'Chiudi') + btn('filled', 'Conferma', { ui: 'conferma-identifica' }), { larghezza: 688, ui: 'dialogo-anteprima' }) });
  }
  return { html: pagina(strumenti, `<div class="riga" style="flex:1;min-height:0;align-items:stretch;gap:0">${Mappa.riquadro({ vista: 'sede', identifica: true, ui: 'mappa-identifica' })}<div class="vdiv"></div>${pannello}</div>`), sopra };
}

// ---- tabelle ---------------------------------------------------------------------------------------
const SOTTO_SEDI = [{ chiave: 'immobili', icona: 'apartment_outlined', testo: 'Immobili' }, { chiave: 'terreni', icona: 'grass_outlined', testo: 'Terreni' },
  { chiave: 'reddito', icona: 'euro_outlined', testo: 'Immobili da reddito' }, { chiave: 'dismessi', icona: 'do_not_disturb_on_outlined', testo: 'Fabbricati dismessi' }];

const SUPERFICI = [
  ['Dell\'edificio', 'Superficie interna', 'I metri quadri dentro i muri, sommati su tutti i piani.', '#3F83C8', s => s.sint, 262, 210],
  ['', 'Superficie lorda', 'Come la interna, ma misurata al filo esterno dei muri: è sempre più grande.', '#1B365D', s => s.sint * 1.14, 210, 160],
  ['', 'Interna dei padiglioni', 'La somma delle superfici interne scritte sui padiglioni della sede.', '#158A85', s => s.sint * 0.92, 545, 268],
  ['', 'Lorda dei padiglioni', 'La somma delle superfici lorde scritte sui padiglioni della sede.', '#0B524F', s => s.sint * 1.05, 505, 247],
  ['All\'aperto e in copertura', 'Superficie scoperta', 'Le coperture su cui si cammina: terrazze, lastrici, balconi.', '#E08A1E', s => s.sint * 0.04, 392, 152],
  ['', 'Superficie pavimentata', 'Il suolo esterno con una pavimentazione: parcheggi, strade interne, cortili.', '#7B818B', s => s.spav, 468, 322],
  ['', 'Superficie verde', 'Il suolo esterno a verde: prati, aiuole, alberature.', '#4F9A4A', s => s.sverde, 112, 322],
  ['Al catasto', 'Superficie catastale', 'Un valore convenzionale dell\'Agenzia delle Entrate, non una misura di cantiere.', '#7A3FA0', s => s.sint * 1.1, 436, 128],
  ['', 'Superficie dei terreni', 'L\'area delle particelle del Catasto Terreni collegate alla sede.', '#8A5A33', s => s.spav + s.sverde + s.sint * 0.35, 330, 382],
];

/** Lo schema delle superfici: stesse forme e misure (660 × 400) di ui/patrimonio/schema_superfici.dart. */
function schemaSuperfici() {
  const r = (x1, y1, x2, y2, c, op = 1) => `<rect x="${x1}" y="${y1}" width="${x2 - x1}" height="${y2 - y1}" fill="${c}" opacity="${op}"/>`;
  const edificio = (piani, muri, dentro) => piani.map(p => r(p[0] - 3.5, p[1] - 3.5, p[2] + 3.5, p[3] + 3.5, muri)).join('') +
    piani.map(p => r(p[0] + 4.5, p[1] + 4.5, p[2] - 4.5, p[3] - 4.5, '#fff') + r(p[0] + 4.5, p[1] + 4.5, p[2] - 4.5, p[3] - 4.5, dentro, 0.85)).join('');
  const albero = (x, d) => r(x - 2.5, 300 - d * 1.1, x + 2.5, 300, '#8A5A33') + `<circle cx="${x}" cy="${300 - d * 1.8}" r="${d}" fill="#4F9A4A" opacity=".75"/>`;
  const ringhiera = (x1, x2, y) => { let l = `M${x1} ${y - 14}H${x2}`; for (let x = x1; x <= x2 + 0.1; x += 7) l += `M${x} ${y - 14}V${y}`; return `<path d="${l}" stroke="#E08A1E" stroke-width="1.6"/>`; };
  return `<svg viewBox="0 0 660 400" style="width:100%;height:auto;display:block" role="img" aria-label="Schema delle superfici" data-ui="schema-superfici">` +
    r(20, 309, 640, 356, '#E0E2EA') + r(20, 300, 210, 309, '#4F9A4A') + r(430, 300, 505, 309, '#7B818B') + r(585, 300, 640, 309, '#7B818B') +
    albero(55, 22) + albero(105, 17) + albero(150, 24) +
    edificio([[210, 240, 430, 300], [210, 180, 430, 240], [210, 120, 350, 180], [210, 300, 350, 345]], '#1B365D', '#3F83C8') +
    edificio([[505, 235, 585, 300]], '#0B524F', '#158A85') + '<path d="M200 116L280 82L360 116" fill="none" stroke="#43474E" stroke-width="1.4"/>' +
    r(350, 170, 430, 180, '#E08A1E') + r(182, 232, 210, 240, '#E08A1E') + ringhiera(350, 430, 170) + ringhiera(182, 210, 232) +
    '<path d="M20 364H640M20 356V372M640 356V372" stroke="#8A5A33" stroke-width="3"/>' +
    SUPERFICI.map((v, i) => `<circle cx="${v[5]}" cy="${v[6]}" r="12.8" fill="#fff"/><circle cx="${v[5]}" cy="${v[6]}" r="11" fill="${v[3]}"/>` +
      `<text x="${v[5]}" y="${v[6] + 4.3}" text-anchor="middle" fill="#fff" font-size="12" font-weight="700">${i + 1}</text>`).join('') + '</svg>';
}

function pannelloSuperfici(s) {
  const voci = SUPERFICI.map((v, i) => (v[0] ? `<div class="titoletto" style="margin:8px 0 4px">${esc(v[0])}</div>` : '') +
    `<div class="riga" style="align-items:flex-start;gap:10px;border:1px solid var(--outline-variant);border-radius:4px;padding:8px 10px;margin-bottom:6px;background:#fff">` +
    `<span style="flex:none;width:22px;height:22px;border-radius:50%;background:${v[3]};color:#fff;font-weight:700;font-size:12px;display:flex;align-items:center;justify-content:center">${i + 1}</span>` +
    `<div style="flex:1"><div style="font-weight:500">${esc(v[1])}</div><div class="t-bs">${esc(v[2])}</div></div><span style="font-weight:500;white-space:nowrap">${num(Math.round(v[4](s))) || '—'}</span></div>`).join('');
  return `<div class="riga" style="flex:1;min-height:0;align-items:stretch;gap:0" data-ui="scheda-superfici"><div class="scorre pad" style="flex:1">${schemaSuperfici()}` +
    `<div class="t-bs" style="margin-top:8px">I numeri sono quelli dell'elenco. Scegli una voce, qui o nell'elenco, per vedere che cosa misura.</div></div><div class="vdiv"></div><div class="scorre pad" style="flex:1">${voci}</div></div>`;
}

function schedaSede(s, superfici) {
  const amb = D.ambiti[s.ambito - 1];
  const campi = [['Codice', s.codice], ['Denominazione', s.denominazione], ['Tipo', s.tipo, { scelta: 1 }], ['Ambito', `${amb.numero} – ${amb.nome}`, { scelta: 1 }],
    ['Comune', s.comune, { scelta: 1 }], ['Destinazione d\'uso', s.categoria === 'ospedale' ? 'Presidio ospedaliero' : 'Servizi sanitari territoriali'], ['Categoria', s.categoria, { scelta: 1 }],
    ['Possesso', s.possesso, { scelta: 1 }], ['Possesso (dicitura originale)', s.possesso === 'indisponibile' ? 'Patrimonio indisponibile' : s.possesso], ['Data di affidamento', '', { data: 1 }],
    ['Indirizzo', s.indirizzo], ['Località', s.comune], ['In manutenzione', sn(s.manut), { scelta: 1 }], ['Dismessa', sn(s.dismessa), { scelta: 1 }],
    ['Immobile da reddito', sn(s.reddito), { scelta: 1 }], ['Superficie interna m²', num(s.sint), { destra: 1 }], ['Superficie pavimentata m²', num(s.spav), { destra: 1 }],
    ['Superficie verde m²', num(s.sverde), { destra: 1 }], ['Superficie scoperta m²', num(Math.round(s.sint * 0.04)), { destra: 1 }], ['Censito nel gestionale tecnico', sn(s.censito), { scelta: 1 }],
    ['Planimetrie disponibili', sn(s.planimetrie), { scelta: 1 }], ['Latitudine', s.lat, { destra: 1 }], ['Longitudine', s.lon, { destra: 1 }], ['Centro di costo', s.cdc], ['Note', '', { multi: 1 }], ['ID', String(s.id), { ro: 1 }]];
  const testa = `<div class="riga wrap" style="padding:12px 16px 0">${tendina('Sede da aprire', sedeLabel(s), { compatto: true, larghezza: 380 })}${btn('outlined', 'Catasto della sede', { icona: 'grid_on_outlined' })}${btn('outlined', 'Padiglioni', { icona: 'domain_outlined' })}${btn('outlined', 'Correggi sulla mappa', { icona: 'edit_location_alt_outlined' })}</div>` +
    barraSchede([{ chiave: 'generale', icona: 'article_outlined', testo: 'Generale' }, { chiave: 'superfici', icona: 'square_foot_outlined', testo: 'Superfici' }], superfici ? 'superfici' : 'generale', { guida: false, ui: 'schede-sede' });
  if (superfici) return `<div class="col" style="flex:1;min-height:0">${testa}${pannelloSuperfici(s)}</div>`;
  return `<div class="col" style="flex:1;min-height:0">${testa}<div class="scorre pad">` +
    `<div class="riga" style="align-items:flex-start;gap:16px"><div style="flex:1">${campiScheda(campi)}</div></div>` +
    `<div class="titoletto" style="margin-top:16px">Collegati</div><div class="riga wrap">${chip('Padiglioni (5)', { icona: 'domain_outlined' })}${chip('Catasto (4)', { icona: 'grid_on_outlined' })}${chip('Visure (3)', { icona: 'description_outlined' })}${chip('Contratti (6)', { icona: 'handshake_outlined' })}</div></div></div>`;
}

function paginaSedi(st) {
  const sotto = st.sotto || 'immobili';
  const filtro = { immobili: s => s.tipo === 'edificio' && !s.dismessa, terreni: s => s.tipo === 'terreno', reddito: s => s.reddito, dismessi: s => s.dismessa }[sotto] || (() => true);
  const righe = D.sedi.filter(filtro);
  const scheda = st.p.vista === 'scheda' || st.p.stato === 'scheda' || st.p.stato === 'superfici';
  const centro = filtroSuperiore('Ambito') + filtroSuperiore('Comune') + btn(scheda ? 'tonal' : 'outlined', scheda ? 'Vai a scheda' : 'Vai a scheda…', { icona: 'open_in_new', ui: 'vai-a-scheda' });
  const barra = barraSecondaria(SOTTO_SEDI, sotto, centro, { base: 'patrimonio/sedi/', vista: scheda ? 1 : 0 });
  if (scheda) return pagina(barra, schedaSede(D.sede(st.p.riga || '2OSP'), st.p.stato === 'superfici'));
  const cols = [{ t: 'Codice', w: 80 }, { t: 'Denominazione', w: 260 }, { t: 'Tipo', w: 100 }, { t: 'Ambito', w: 110 }, { t: 'Comune', w: 140 }, { t: 'Categoria', w: 110 },
    { t: 'Possesso', w: 120 }, { t: 'Indirizzo', w: 210 }, { t: 'In manutenzione', w: 130 }, { t: 'Superficie interna m²', w: 170, num: 1 }, { t: 'Superficie verde m²', w: 160, num: 1 }];
  const r = righe.map(s => [String(s.id), s.codice, s.denominazione, s.tipo, `${s.ambito} – ${D.ambiti[s.ambito - 1].nome}`, s.comune, s.categoria, s.possesso, s.indirizzo, sn(s.manut), num(s.sint), num(s.sverde)]);
  const zona = st.p.stato === 'menu' || st.p.stato === 'modifica' ? [1, 3, 2, 3] : null;
  const html = pagina(barra, grigliaPatrimonio(cols, r, { sel: st.p.sel !== undefined ? Number(st.p.sel) : 0, zona, modifiche: st.p.stato === 'modifica' ? 2 : 0 }));
  if (st.p.stato === 'filtro') return { html, sopra: [pannelloFiltro('Categoria', righe.map(s => s.categoria), { x: 830, y: 288 })] };
  if (st.p.stato === 'menu') return { html, sopra: [menuTastoDestro({ x: 520, y: 150 })] };
  return html;
}

function paginaTabellaPatrimonio(tab, st) {
  const scheda = st.p.vista === 'scheda';
  let cols, righe, filtri = '';
  if (tab === 'ambiti') {
    cols = [{ t: 'Numero', w: 80, num: 1 }, { t: 'Nome', w: 160 }, { t: 'Descrizione', w: 320 }, { t: 'Centro di costo', w: 140 }, { t: 'Percorso documenti manutenzione', w: 260 }, { t: 'Note', w: 240 }];
    righe = D.ambiti.map(a => [String(a.id), String(a.numero), a.nome, a.descrizione, a.cdc, `MANUTENZIONE\\${a.id > 4 ? 'Ovest' : a.nome}`, '']);
  } else if (tab === 'comuni') {
    filtri = filtroSuperiore('Ambito');
    cols = [{ t: 'Codice ISTAT', w: 120 }, { t: 'Denominazione', w: 200 }, { t: 'Provincia', w: 90 }, { t: 'Ambito', w: 140 }, { t: 'Codice catastale', w: 140 }];
    righe = D.comuni.map(c => [String(c.id), c.istat, c.nome, c.prov, `${c.ambito} – ${D.ambiti[c.ambito - 1].nome}`, c.belfiore]);
  } else if (tab === 'padiglioni') {
    filtri = filtroSuperiore('Sede (solo divise in padiglioni)', '2OSP – Ospedale Centrale');
    cols = [{ t: 'Codice', w: 100 }, { t: 'Sede', w: 230 }, { t: 'Nome', w: 170 }, { t: 'Descrizione', w: 280 }, { t: 'Indirizzo', w: 200 }, { t: 'Centro di costo', w: 130 }];
    righe = D.padiglioni.filter(p => p[1] === '2OSP').map((p, i) => [String(701 + i), p[0], sedeLabel(D.sede(p[1])), p[2], p[3], 'Via dei Tigli 12', 'C' + (2400 + i)]);
  } else {
    filtri = filtroSuperiore('Sede', st.p.sede ? sedeLabel(D.sede(st.p.sede)) : '');
    cols = [{ t: 'Sede', w: 230 }, { t: 'Comune catastale', w: 150 }, { t: 'Foglio', w: 70 }, { t: 'Particella', w: 90 }, { t: 'Subalterno', w: 95 }, { t: 'Categoria catastale', w: 160 },
      { t: 'Superficie catastale m²', w: 180, num: 1 }, { t: 'Principale', w: 95 }, { t: 'Rendita €', w: 110, num: 1 }, { t: 'Titolarità', w: 170 }];
    const rend = ['18.450,32', '412,10', '', '96,50', '1.320,00', '2.104,77', '940,20', '11.210,90', '1.180,00', '14.500,00', '', '9.840,55', '1.050,00', '10.100,00', '15.300,40', ''];
    righe = D.catasto.filter(c => !st.p.sede || c[0] === st.p.sede).map((c, i) => [String(801 + i), sedeLabel(D.sede(c[0])), c[1], c[2], c[3], c[4], c[5], num(c[6]), sn(c[7]), rend[i] || '', c[5].startsWith('B') || c[5].startsWith('A') || c[5].startsWith('C') || c[5].startsWith('D') ? 'Proprietà per 1/1' : 'Proprietà per 1/1']);
  }
  const centro = filtri + btn('outlined', 'Vai a scheda…', { icona: 'open_in_new', ui: 'vai-a-scheda' });
  return pagina(barraSecondaria([], null, centro, { vista: scheda ? 1 : 0 }), grigliaPatrimonio(cols, righe, { sel: st.p.sel !== undefined ? Number(st.p.sel) : -1 }));
}

// ---- Visure ----------------------------------------------------------------------------------------
const SCHEDE_VISURE = [{ chiave: 'accedi', icona: 'login', testo: 'Accedi' }, { chiave: 'scarica', icona: 'cloud_download_outlined', testo: 'Scarica' },
  { chiave: 'archivio', icona: 'folder_open_outlined', testo: 'Archivio' }, { chiave: 'allinea', icona: 'sync_alt', testo: 'Allinea dati' }];

function barraSessione(stato) {
  const v = {
    nessuna: ['lock_outline', 'var(--on-surface-variant)', 'Sessione: nessun accesso aperto'],
    accesso: ['login', '#E65100', 'Sessione: in attesa dell\'accesso con SPID o CIE · SISTER dell\'ente · scade alle 10:12'],
    pronta: ['verified_user_outlined', '#388E3C', 'Sessione: pronta · SISTER dell\'ente · Consultazione e visure · scade alle 10:41'],
    occupata: ['downloading', '#E65100', 'Sessione: scarico in corso · SISTER dell\'ente · scade alle 10:41 · scarico in corso: 14 di 36'],
  }[stato];
  return `<div class="sessione-visure" data-ui="barra-sessione-visure">${ic(v[0], 's18', `color:${v[1]}`)}<span style="color:${v[1]}">${esc(v[2])}</span></div>`;
}

/** Schermata dell'area riservata nel riquadro (immagine trasmessa dal servizio delle visure): pagina generica, senza marchi. */
function schermataAgenzia(passo) {
  const contenuto = passo === 'pronta'
    ? `<div style="padding:28px 40px"><div style="font-size:20px;font-weight:700;color:#1c3d5a">Area riservata – Servizi catastali</div><div style="margin-top:6px;color:#555">Utente autenticato · Convenzione: AZIENDA USL DI ESEMPIO</div>` +
      `<div style="display:grid;grid-template-columns:1fr 1fr;gap:14px;margin-top:22px">${['Consultazioni personali', 'Visure catastali', 'Ispezioni ipotecarie', 'Estratto di mappa', 'Planimetrie', 'Elaborato planimetrico'].map(t => `<div style="border:1px solid #c7d3df;border-radius:4px;padding:14px;color:#1c3d5a;font-weight:500">${t}</div>`).join('')}</div></div>`
    : `<div style="padding:28px 40px"><div style="font-size:20px;font-weight:700;color:#1c3d5a">Accedi all'area riservata</div><div style="margin-top:6px;color:#555">Scegli come autenticarti</div>` +
      `<div style="display:flex;gap:16px;margin-top:24px">${['Entra con SPID', 'Entra con CIE', 'Entra con CNS'].map((t, i) => `<div style="flex:1;border:1px solid #c7d3df;border-radius:4px;padding:18px;text-align:center"><div style="width:38px;height:38px;border-radius:50%;background:${i === 0 ? '#2a6cb0' : '#6b7f93'};margin:0 auto 10px"></div><div style="font-weight:600;color:#1c3d5a">${t}</div></div>`).join('')}</div>` +
      `<div style="margin-top:22px;color:#666;font-size:12px">Servizio di accesso dell'amministrazione finanziaria · pagina mostrata dal servizio delle visure</div></div>`;
  return `<div style="height:84px;background:#1c3d5a"></div><div style="height:10px;background:#d8e2ea"></div><div style="padding:30px 80px;zoom:1.6">${contenuto}</div>`;
}

function paginaVisure(st) {
  const sotto = st.sotto || 'accedi';
  const stato = st.p.sessione || (sotto === 'accedi' ? (st.p.stato === 'aperto' ? 'accesso' : st.p.stato === 'pronta' ? 'pronta' : 'nessuna') : sotto === 'scarica' ? (st.p.stato === 'in_corso' ? 'occupata' : 'pronta') : 'pronta');
  const barra = barraSchede(SCHEDE_VISURE, sotto, { base: 'patrimonio/visure/', equa: true, guida: false, ui: 'barra-visure' });
  const avviso = `<div class="riga">${ic('info_outline', 's18', 'color:var(--primary)')}<span>Entra con il tuo SPID o la tua CIE come faresti sul sito dell'Agenzia. AURA non salva le credenziali.</span></div>`;
  let corpo;
  if (sotto === 'accedi') {
    if (stato === 'nessuna') {
      corpo = `<div class="scorre pad">${avviso}<div style="height:16px"></div><div class="t-ts">Canale</div><div style="height:6px"></div>${segmenti(['SISTER dell\'ente', 'Consultazione personale'], 0, { ui: 'canale-visure' })}` +
        `<div class="t-bs" style="margin-top:6px">SISTER con la convenzione dell'ente: dopo l'accesso scegli l'ente nella pagina dell'Agenzia.</div><div style="height:12px"></div>${btn('filled', 'Apri l\'accesso', { icona: 'login', ui: 'apri-accesso' })}` +
        `<div style="height:16px"></div><div class="t-bs">Le visure si archiviano in: \\\\fileserver\\CONTRATTI\\_Visure</div></div>`;
    } else {
      corpo = `<div class="col pad" style="flex:1;min-height:0;padding:12px">${avviso}<div class="riga" style="margin:8px 0">${btn('outlined', 'Indietro', { icona: 'arrow_back' })}${btn('outlined', 'Ricarica', { icona: 'refresh' })}${btn('outlined', 'Esci', { icona: 'logout' })}<span class="spazio"></span>` +
        `${stato === 'pronta' ? '<span style="color:#388E3C">Accesso riuscito: passa alla scheda Scarica.</span>' : ''}</div>` +
        `<div style="flex:1;min-height:0;display:flex;justify-content:center"><div class="remoto" data-ui="schermata-remota" style="height:100%;aspect-ratio:1280/800;max-width:100%"><div class="remoto-interno" style="width:1280px;height:800px;transform-origin:0 0;font-size:20px;line-height:28px">${schermataAgenzia(stato)}</div></div></div></div>`;
    }
  } else if (sotto === 'scarica') {
    const sedi = D.sedi.filter(s => s.ambito === 2);
    const scelte = ['2OSP', '2CDC', '2POL'];
    const elenco = sedi.map(s => `<div class="riga" style="min-height:48px">${check(scelte.includes(s.codice))}<div style="flex:1"><div>${esc(sedeLabel(s))}</div>` +
      `<div class="t-bs var">${esc(s.comune)} · ambito 2 · ${D.catasto.filter(c => c[0] === s.codice).length} righe catasto · particelle ${[...new Set(D.catasto.filter(c => c[0] === s.codice).map(c => c[2] + '/' + c[3]))].join(', ') || 'senza foglio/particella'} · ultimi: Visura aggiornata PDF 02/10/2026</div></div></div>`).join('');
    const docs = ['Visura aggiornata PDF', 'Visura aggiornata XML', 'Visura storica PDF', 'Visura storica XML', 'Planimetrie', 'Elaborato planimetrico', 'Estratto di mappa', 'Mappa vettoriale'];
    const scelti = [0, 2, 4, 6];
    const inCorso = st.p.stato === 'in_corso';
    corpo = `<div class="scorre pad"><div class="t-tm">1. Sedi</div><div style="height:8px"></div><div class="riga wrap" style="gap:12px">${tendina('Ambito', '2 – Centro', { larghezza: 220 })}${tendina('Comune', 'Tutti', { larghezza: 240 })}${segmenti(['In uso', 'Dismesse', 'Tutte'], 0)}</div>` +
      `<div class="riga" style="margin-top:8px"><span style="flex:1">3 di ${sedi.length} sedi scelte</span>${btn('text', 'Tutte')}</div><div data-ui="elenco-sedi-visure">${elenco}</div>` +
      `<div class="divisore" style="margin:16px 0"></div><div class="t-tm">2. Documenti</div><div style="height:8px"></div><div class="riga wrap" data-ui="documenti-visure">${docs.map((d, i) => chip(d, { sel: scelti.includes(i), spunta: true })).join('')}</div>` +
      `<div style="height:12px"></div>${segmenti(['Fabbricati e terreni', 'Fabbricati', 'Terreni'], 0)}<div class="t-bs" style="margin-top:4px">Dove il canale non offre un documento (XML o storica nella Consultazione personale, planimetria di un terreno) l'esito è «non disponibile», non un errore.</div>` +
      `<div class="divisore" style="margin:16px 0"></div><div class="t-tm">3. Scarico</div><div style="height:8px"></div>${btn('filled', 'Scarica (3 sedi)', { icona: 'cloud_download_outlined', dis: inCorso, ui: 'avvia-scarico' })}` +
      (inCorso ? `<div style="margin-top:6px" class="t-bs">C'è già uno scarico in corso.</div><div style="margin-top:16px"><div class="riga"><span style="flex:1">Scarico in corso: 14 di 36</span>${btn('outlined', 'Ferma', { icona: 'stop' })}</div>` +
        `<div style="height:4px;background:var(--secondary-container);border-radius:2px;margin:8px 0"><div style="width:39%;height:4px;background:var(--primary);border-radius:2px"></div></div><div>ok 12 · non disponibili 2 · errori 0</div>` +
        ['Visura aggiornata PDF — Perugia fg 251 part 118 sub 1', 'Visura aggiornata PDF — Perugia fg 251 part 118 sub 2', 'Planimetrie — Perugia fg 251 part 119', 'Estratto di mappa — Perugia fg 251 part 118']
          .map((t, i) => lt({ denso: true, lead: ic(i === 2 ? 'remove_circle_outline' : 'check_circle', '', `color:${i === 2 ? 'var(--outline)' : '#388E3C'}`), titolo: t, sotto: i === 2 ? 'non disponibile: planimetria di un terreno' : `2OSP · ${['182 kB', '176 kB', '', '1,2 MB'][i]}` })).join('') + '</div>' : '') + '</div>';
  } else if (sotto === 'archivio') {
    const gruppo = (t, files) => `<div class="t-ts" style="margin-top:12px">${t} (${files.length})</div>` + files.map(f => lt({ denso: true, lead: ic('picture_as_pdf_outlined'), titolo: f[0], sotto: f[1], trail: iconBtn('download', 'Scarica il file') })).join('');
    corpo = `<div class="scorre pad"><div class="riga wrap" style="gap:12px">${tendina('Ambito', '2 – Centro', { larghezza: 220 })}${tendina('Sede', '2OSP – Ospedale Centrale', { larghezza: 320 })}${iconBtn('refresh', 'Rileggi la cartella')}</div>` +
      `<div class="t-bs" style="margin-top:12px">Cartella: \\\\fileserver\\CONTRATTI\\_Visure\\2 Centro\\2OSP Ospedale Centrale</div>` +
      gruppo('Visura aggiornata', [['2026-12-18_G478_251_118_1_attuale.pdf', '182 kB · 18/12/2026 09:41 · SISTER dell\'ente'], ['2026-12-18_G478_251_118_2_attuale.pdf', '176 kB · 18/12/2026 09:41'], ['2026-12-18_G478_251_119_attuale.pdf', '98 kB · 18/12/2026 09:42']]) +
      gruppo('Visura storica', [['2026-12-18_G478_251_118_1_storica.pdf', '311 kB · 18/12/2026 09:43']]) +
      gruppo('Mappe e planimetrie', [['2026-12-18_G478_251_118_estratto_mappa.pdf', '1,2 MB · 18/12/2026 09:44'], ['2026-12-18_G478_251_118_1_planimetria.pdf', '640 kB · 18/12/2026 09:45']]) + '</div>';
  } else {
    corpo = `<div class="scorre pad"><div style="max-width:880px">` +
      `<div class="riga" style="align-items:flex-start"><span class="cerchio" style="width:24px;height:24px;font-size:12px;background:var(--primary);color:#fff">${ic('check', 's16')}</span><div style="flex:1"><div class="t-bl">Leggi le visure della cartella</div></div></div>` +
      `<div class="riga" style="align-items:flex-start;margin-top:12px"><span class="cerchio" style="width:24px;height:24px;font-size:12px;background:var(--primary);color:#fff">2</span><div style="flex:1"><div class="t-bl">Controlla le differenze</div>` +
      `<div style="margin-top:8px">Cartella: \\\\fileserver\\CONTRATTI\\_Visure — 42 file, 38 letti</div>` +
      `<div class="t-ts" style="margin-top:10px">${check(true)}Unità nuove (2)</div>` +
      ['Perugia G478 fg 251 part 342 sub 3 — C/6, rendita 96,50 €', 'Perugia G478 fg 251 part 343 — Ente urbano'].map(t => `<div class="riga t-bm" style="padding-left:32px">${check(true)}${t}</div>`).join('') +
      `<div class="t-ts" style="margin-top:10px">${check(true)}Modifiche (3)</div>` +
      ['Perugia G478 fg 251 part 118 sub 1 — categoria: B/2 → B/2; rendita: 18.200,00 → 18.450,32', 'Foligno D653 fg 210 part 64 sub 1 — superficie: 29.400 → 29.600', 'Todi L188 fg 97 part 288 sub 4 — classe: 2 → U'].map(t => `<div class="riga t-bm" style="padding-left:32px">${check(true)}${t}</div>`).join('') +
      `<div class="t-ts" style="margin-top:10px">${check(false)}Non più in visura (1)</div><div class="riga t-bm" style="padding-left:32px">${check(false)}Perugia G478 fg 251 part 355 sub 3</div>` +
      `<div class="riga" style="margin-top:12px">${btn('filled', 'Avanti')}${btn('text', 'Indietro')}</div></div></div>` +
      `<div class="riga" style="align-items:flex-start;margin-top:12px"><span class="cerchio" style="width:24px;height:24px;font-size:12px;background:var(--sc-highest);color:var(--on-surface-variant)">3</span><div class="t-bl var">Conferma</div></div></div></div>`;
  }
  return pagina(barra, barraSessione(stato), `<div class="col" style="flex:1;min-height:0">${corpo}</div>`, crediti([['visura-api', 'Zornade', 'AGPL-3.0']]));
}

PAGINE.patrimonio = st => {
  const scheda = st.scheda || 'mappa';
  const barra = barraSchede(schedeDi('patrimonio'), scheda, { base: 'patrimonio/' });
  let r;
  switch (scheda) {
    case 'mappa': r = paginaMappa(st); break;
    case 'identifica': r = paginaIdentifica(st); break;
    case 'sedi': r = paginaSedi(st); break;
    case 'visure': r = paginaVisure(st); break;
    case 'rendicontazioni': r = `<div class="pad" style="max-width:720px">${card(`<div class="riga">${ic('request_quote_outlined', '', 'color:var(--non-configurata)')}<span class="t-tm">Rendicontazioni</span></div><p>Rendicontazioni del patrimonio: in arrivo. La scheda è pronta nel menu e nei permessi dei gruppi, la funzione sarà disponibile con un prossimo aggiornamento.</p>`)}</div>`; break;
    default: r = paginaTabellaPatrimonio(scheda, st);
  }
  const o = typeof r === 'string' ? { html: r } : r;
  return { ...o, html: barra + o.html, guida: window.GUIDE['Mappa'] };
};
