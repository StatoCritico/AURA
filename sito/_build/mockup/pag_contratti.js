// Contratti: tabelle di riferimento, Contratti (Diretti, Accordi quadro, Contratti applicativi, Gare, Global) con la
// scheda del contratto (Dati, Ordini di lavoro, Ruoli, Cronologia, Documenti, Storico), Operatori, RUP, Assistenti.
'use strict';
const SOTTO_CONTRATTI = [
  { chiave: 'diretti', icona: 'assignment_turned_in_outlined', testo: 'Diretti', famiglia: 'diretto' },
  { chiave: 'accordi_quadro', icona: 'account_tree_outlined', testo: 'Accordi quadro', famiglia: 'accordo_quadro' },
  { chiave: 'contratti_applicativi', icona: 'subdirectory_arrow_right', testo: 'Contratti applicativi', famiglia: 'contratto_applicativo' },
  { chiave: 'gare', icona: 'campaign_outlined', testo: 'Gare', famiglia: 'gara' },
  { chiave: 'global', icona: 'all_inclusive', testo: 'Global', famiglia: 'global' },
];
const NOMI_FAMIGLIA = { diretto: 'affidamento', accordo_quadro: 'accordo quadro', contratto_applicativo: 'contratto applicativo', gara: 'gara', global: 'global service' };
const tipoEtichetta = s => { const t = D.tipi.find(x => x[0] === s); return t ? `${t[0]} – ${t[1]}` : ''; };
const classifEtichetta = s => { const t = D.classificazioni.find(x => x[0] === s); return t ? `${t[0]} – ${t[1]}` : ''; };
const catEtichetta = s => { const t = D.categorie.find(x => x[0] === s); return t ? `${t[0]} – ${t[1]}` : s; };

/** Barra delle azioni di TabellaScheda: filtri, conteggio, azioni (nella zona centrale della BarraSecondaria). */
function centroTabella(filtri, n, azioni) {
  return `${filtri}<span class="t-bs">${n} ${n === 1 ? 'riga' : 'righe'}</span>${azioni}`;
}

function filtriContratti(sotto, p) {
  const lettere = sotto === 'diretti' ? ['F', 'L', 'I', 'S', 'E', 'U', 'P', 'O', 'R', 'A'] : sotto === 'accordi_quadro' || sotto === 'contratti_applicativi' ? ['F', 'L', 'S'] : ['L', 'S'];
  const accese = (p.lettere || '').split(',').filter(Boolean);
  const rapido = `<span class="riga wrap" style="gap:4px" data-ui="filtro-categoria">${chip('Tutte', { sel: !accese.length, compatto: true, tip: 'Tutte le categorie' })}` +
    lettere.map(l => chip(l, { sel: accese.includes(l), compatto: true, tip: `${l} · ${catEtichetta(l).split(' – ')[1]}` })).join('') + '</span>';
  return rapido + tendina('Anno', p.anno || 'Tutti', { compatto: true, larghezza: 96, ui: 'filtro-anno' }) + tendina('Classificazione', 'Tutti', { compatto: true, larghezza: 200 }) +
    tendina('Fase', p.fase || 'Tutti', { compatto: true, larghezza: 140, ui: 'filtro-fase' }) +
    campo('Operatore', '', { compatto: true, larghezza: 240, hint: 'Operatore', prefisso: 'search', ui: 'filtro-operatore' });
}

const COLONNE_CONTRATTI = [{ t: 'Codice', w: 92 }, { t: 'Anno', w: 70, num: 1 }, { t: 'Categoria', w: 170 }, { t: 'Sigla', w: 70 }, { t: 'Oggetto esteso', w: 420 },
  { t: 'Oggetto compatto (cartella)', w: 200 }, { t: 'Oggetto del RUP (modulo)', w: 360 }, { t: 'Tipo', w: 200 }, { t: 'Fase', w: 130 }, { t: 'Classificazione', w: 200 }, { t: 'Operatore', w: 240 }, { t: 'RUP', w: 190 },
  { t: 'CIG principale', w: 130 }, { t: 'CUP principale', w: 170 }, { t: 'Natura', w: 190 }, { t: 'CPV', w: 120 }, { t: 'CCNL', w: 220 }, { t: 'Importo aggiudicato', w: 160, num: 1 }];
const NATURA_CAT = { L: 'Lavori', S: 'Servizi', I: 'Servizi di natura intellettuale (incarichi a professionisti)', E: 'Servizi di natura intellettuale (incarichi a professionisti)', F: 'Fornitura (mera)' };
const rigaContratto = c => [c.codice, String(c.anno), catEtichetta(c.categoria), c.sigla, c.titolo, c.breve, '', tipoEtichetta(c.tipo), c.fase, classifEtichetta(c.classif),
  c.operatore, D.nomeRup(c.rupEmail), c.cig, c.cup, NATURA_CAT[c.categoria] || '', '', '', euro(c.importo)];

function campiContratto(c) {
  return [['Codice', c.codice, { ro: 1 }], ['Anno', String(c.anno), { ro: 1, destra: 1 }], ['Categoria', catEtichetta(c.categoria), { ro: 1 }], ['Sigla', c.sigla, { ro: 1 }],
    ['Oggetto esteso', c.titolo, { multi: 1 }], ['Oggetto compatto (cartella)', c.breve], ['Oggetto del RUP (modulo)', '', { ro: 1, multi: 1 }], ['Tipo', tipoEtichetta(c.tipo), { scelta: 1 }], ['Fase', c.fase, { scelta: 1, ui: 'campo-fase' }],
    ['Classificazione', classifEtichetta(c.classif), { scelta: 1 }], ['Operatore', c.operatore || '—', { ro: 1 }], ['RUP', D.nomeRup(c.rupEmail), { scelta: 1, ui: 'campo-rup' }],
    ['CIG principale', c.cig, { ro: 1 }], ['CUP principale', c.cup, { ro: 1 }], ['Natura', NATURA_CAT[c.categoria] || '', { scelta: 1 }], ['CPV', ''], ['CCNL', ''], ['Importo aggiudicato', euro(c.importo), { destra: 1 }], ['Determina n.', c.detn], ['Determina del', data(c.detd), { data: 1 }],
    ['Inizio', data(c.inizio), { data: 1 }], ['Fine', data(c.fine), { data: 1 }], ['Codice appalti', c.ccnn === 'CC03' ? 'CC03 – D.Lgs. 36/2023 con il correttivo (D.Lgs. 209/2024)' : 'CC02 – D.Lgs. 36/2023', { scelta: 1 }],
    ['Avvio della procedura', data(c.detd || c.inizio), { data: 1 }], ['Accordo quadro', c.padre, { ro: 1 }], ['Cartella', c.cartella], ['Note', '', { multi: 1 }],
    ['Progressivo', c.codice.replace(/\D/g, '').slice(-2), { ro: 1, destra: 1 }], ['Origine', 'AURA', { ro: 1 }], ['Modificato da', 'g.bianchi', { ro: 1 }], ['Modificato il', '18/12/2026 10:42', { ro: 1 }]];
}

function schedaContratto(c, tab, p) {
  const ca = c.famiglia === 'contratto_applicativo' || c.famiglia === 'diretto' || c.famiglia === 'gara' || c.famiglia === 'global';
  const schede = [{ chiave: 'dati', icona: 'article_outlined', testo: 'Dati' }, { chiave: 'cig', icona: 'qr_code_2_outlined', testo: 'CIG e CUP' },
    ...(c.famiglia === 'accordo_quadro' ? [{ chiave: 'applicativi', icona: 'account_tree_outlined', testo: 'Contratti applicativi' }] : []),
    ...(ca ? [{ chiave: 'ordini', icona: 'assignment_outlined', testo: 'Ordini di lavoro' }] : []),
    { chiave: 'ruoli', icona: 'badge_outlined', testo: 'Ruoli' }, { chiave: 'cronologia', icona: 'timeline', testo: 'Cronologia' },
    { chiave: 'documenti', icona: 'manage_search', testo: 'Documenti' }, { chiave: 'storico', icona: 'history', testo: 'Storico' }];
  let corpo;
  if (tab === 'ordini') {
    const voce = (t, v, sotto, colore) => card(`<div class="t-lm">${t}</div><div class="t-tl" style="color:${colore || 'var(--primary)'}">${v}</div>${sotto ? `<div class="t-bs">${sotto}</div>` : ''}`, { stile: 'padding:8px 14px' });
    const validi = D.ordini.filter(o => o[1] !== 'annullato');
    const ordinato = validi.reduce((a, o) => a + o[9], 0);
    const cols = [{ t: 'OdL', w: 150 }, { t: 'Stato', w: 120 }, { t: 'Oggetto', w: 340 }, { t: 'Sede', w: 240 }, { t: 'Progetto', w: 220 }, { t: 'CUP', w: 140 },
      { t: 'Emesso il', w: 110 }, { t: 'Avvio', w: 110 }, { t: 'Fine', w: 110 }, { t: 'Importo', w: 140, num: 1 }, { t: 'Capitolo contabile', w: 160 }];
    const righe = D.ordini.map(o => [o[0], o[1], o[2], o[3], o[4], o[5], data(o[6]), data(o[7]), data(o[8]), euro(o[9]), o[10]]);
    corpo = `<div class="riga wrap" style="padding:12px 16px 4px;gap:8px" data-ui="riepilogo-ordini">${voce('Ordini validi', String(validi.length), '1 annullati')}${voce('Ordinato', euro(ordinato))}` +
      `${voce('Importo del contratto', euro(c.importo))}${voce('Residuo', euro(c.importo - ordinato))}</div>` +
      barraSecondaria([], null, centroTabella('', righe.length, btn('tonal', 'Nuovo ordine di lavoro', { icona: 'add', ui: 'nuovo-ordine' }) + iconBtn('delete_outline', 'Elimina l\'ordine selezionato')), {}) +
      tabella(cols, righe, { sel: p.sel !== undefined ? Number(p.sel) : 1, ui: 'tabella-ordini' });
  } else if (tab === 'ruoli') {
    const cols = [{ t: 'Ruolo', w: 260 }, { t: 'Titolo', w: 220 }, { t: 'Collega', w: 180 }, { t: 'Fase', w: 130 }, { t: 'Dal', w: 110 }, { t: 'Al', w: 110 }, { t: 'Compenso', w: 130, num: 1 }, { t: 'Note', w: 200 }];
    corpo = barraSecondaria([], null, centroTabella('', D.ruoli.length, btn('tonal', 'Nuovo ruolo', { icona: 'add' }) + iconBtn('delete_outline', 'Elimina il ruolo selezionato')), {}) +
      tabella(cols, D.ruoli.map(r => [r[0], r[1], r[2], r[3], data(r[4]), data(r[5]), r[6] ? euro(r[6]) : '', '']), { ui: 'tabella-ruoli' });
  } else if (tab === 'cig') {
    corpo = `<div class="scorre">` + barraSecondaria([], null, centroTabella('<span class="t-ts">CUP</span>', c.cup ? 1 : 0, btn('tonal', 'Aggiungi CUP', { icona: 'add' })), { viste: false }) +
      tabella([{ t: 'CUP', w: 170 }, { t: 'Principale', w: 100 }, { t: 'Descrizione', w: 420 }], c.cup ? [[c.cup, 'Sì', c.titolo]] : [], { ui: 'tabella-cup' }) +
      barraSecondaria([], null, centroTabella('<span class="t-ts">CIG</span>', 1, btn('tonal', 'Aggiungi CIG', { icona: 'add' })), { viste: false }) +
      tabella([{ t: 'CIG', w: 120 }, { t: 'Tipo', w: 120 }, { t: 'Stato', w: 110 }, { t: 'Oggetto', w: 320 }, { t: 'Importo', w: 140, num: 1 }, { t: 'Sicurezza', w: 130, num: 1 }, { t: 'Acquisito il', w: 120 }],
        [[c.cig, 'Principale', 'Attivo', c.titolo, euro(c.importo), '', data(c.detd)]], { ui: 'tabella-cig' }) + '</div>';
  } else if (tab === 'storico') {
    const cols = [{ t: 'Quando', w: 160 }, { t: 'Colonna', w: 160 }, { t: 'Prima', w: 280 }, { t: 'Dopo', w: 280 }, { t: 'Utente', w: 160 }];
    corpo = barraSecondaria([], null, centroTabella('', D.storico.length, ''), {}) + tabella(cols, D.storico, { ui: 'tabella-storico' });
  } else if (tab === 'cronologia') {
    const ev = [['16/03/2026', 'Consegna dei lavori', 'Verbale di consegna · 47_Consegna/Verbale consegna AQ03CA04.pdf', 'documento'], ['26/02/2026', 'Determina di affidamento n. 377', 'Dati del contratto · determina', 'dato'],
      ['20/03/2026', 'OdL 01 emesso', 'Ordini di lavoro', 'dato'], ['14/04/2026', 'OdL 02 emesso', 'Ordini di lavoro · 44_Ordini/OdL02 firmato.pdf', 'documento'], ['02/12/2026', 'Modifica dell\'importo contrattuale', 'Storico delle modifiche', 'modifica']];
    corpo = `<div class="scorre pad"><div class="riga wrap" style="gap:8px"><span class="t-ts">${ev.length} eventi</span>${tendina('', 'Lacune oltre 60 giorni', { compatto: true, larghezza: 220 })}${btn('outlined', 'Esporta CSV', { icona: 'download', compatto: true })}${btn('outlined', 'Esporta DOCX', { icona: 'download', compatto: true })}</div>` +
      `<div class="riga wrap" style="margin:8px 0">${chip('Documenti (2)', { sel: true, compatto: true })}${chip('Dati (2)', { sel: true, compatto: true })}${chip('Modifiche (1)', { sel: true, compatto: true })}</div>` +
      `<div class="t-tl" style="margin:12px 0 4px">2026</div>` + ev.map(e => `<div class="riga" style="align-items:flex-start;padding:6px 0"><span class="t-ts" style="width:96px;color:var(--primary)">${e[0]}</span><div style="flex:1"><div>${esc(e[1])}</div><div class="t-bs var">${esc(e[2])}</div></div></div>`).join('') +
      `<div class="card pad t-bm" style="margin-top:8px;background:var(--tertiary-container);color:var(--on-tertiary-container)">Lacuna: nessun evento documentato dal 15/04/2026 al 02/12/2026 (231 giorni)</div></div>`;
  } else if (tab === 'documenti') {
    corpo = `<div class="scorre pad"><div class="riga">${campo('Cerca nei documenti del contratto', 'impermeabilizzazione', { blocco: true, prefisso: 'search', stile: 'flex:1' })}${btn('filled', 'Cerca')}</div>` +
      `<div class="t-bs var" style="margin:8px 0">Documenti letti: 37 di 41 della cartella ${esc(c.cartella)} (4 scansioni senza testo)</div>` +
      [['44_Ordini/OdL02 firmato.pdf', 'pag. 1', '…ordine di lavoro n. 2 per l\'<b>impermeabilizzazione</b> della copertura piana del Padiglione Servizi, con…'],
        ['03_Allegati/Computo metrico OdL02.pdf', 'pag. 3', '…guaina bituminosa per <b>impermeabilizzazione</b> a doppio strato, compresa la…'],
        ['48_Esecuzione/Giornale lavori maggio.pdf', 'pag. 2', '…completata l\'<b>impermeabilizzazione</b> del lato nord; domani prova di tenuta…']]
        .map(([f, pg, t]) => lt({ lead: ic('picture_as_pdf_outlined'), titolo: `${f} · ${pg}`, sotto: t, sottoHtml: true, trail: ic('open_in_new') })).join('') + '</div>';
  } else if (tab === 'applicativi') {
    const figli = D.contratti.filter(x => x.padre === c.codice);
    corpo = barraSecondaria([], null, centroTabella('', figli.length, btn('filled', 'Crea atto', { icona: 'note_add_outlined' })), {}) +
      tabella([{ t: 'Codice', w: 100 }, { t: 'Anno', w: 70, num: 1 }, { t: 'Categoria', w: 150 }, { t: 'OdL', w: 70, num: 1 }, { t: 'Ordinato', w: 140, num: 1 }, { t: 'Residuo', w: 140, num: 1 }, { t: 'Sigla', w: 70 }, { t: 'Titolo (oggetto)', w: 420 }],
        figli.map((f, i) => [f.codice, String(f.anno), catEtichetta(f.categoria), String([4, 2, 0][i] ?? 0), euro([229300, 118000, 0][i] ?? 0), euro(f.importo - ([229300, 118000, 0][i] ?? 0)), f.sigla, f.titolo]));
  } else {
    corpo = `<div class="scorre pad"><div class="riga wrap" style="margin-bottom:12px">${btn('filled', 'Crea atto', { icona: 'note_add_outlined', ui: 'crea-atto' })}` +
      `<span>${c.ccnn}: ${c.ccnn === 'CC03' ? 'D.Lgs. 36/2023 con il correttivo (D.Lgs. 209/2024)' : 'D.Lgs. 36/2023'}</span><span>${NOMI_FAMIGLIA[c.famiglia]} · fase ${c.fase}</span></div>${campiScheda(campiContratto(c))}</div>`;
  }
  return `<div class="col" style="flex:1;min-height:0">${intestazioneScheda(`${c.codice} – ${c.titolo}`, 1, 3)}` +
    barraSchede(schede, tab, { href: k => `#contratti/contratti/${p._sotto}?stato=scheda&riga=${c.codice}&tab=${k}`, guida: false, ui: 'barra-scheda-contratto' }) +
    `<div class="col" style="flex:1;min-height:0">${corpo}</div></div>`;
}

function paginaContratti(st) {
  const sotto = st.sotto || 'diretti';
  const def = SOTTO_CONTRATTI.find(s => s.chiave === sotto) || SOTTO_CONTRATTI[0];
  let righe = D.contratti.filter(c => c.famiglia === def.famiglia);
  if (st.p.fase) righe = righe.filter(c => c.fase === st.p.fase);
  const scheda = st.p.stato === 'scheda' || st.p.vista === 'scheda';
  const sel = st.p.riga ? righe.findIndex(c => c.codice === st.p.riga) : (st.p.sel !== undefined ? Number(st.p.sel) : -1);
  const azioni = btn('filled', 'Crea atto', { icona: 'note_add_outlined', dis: sel < 0, ui: 'crea-atto', tip: 'Apre Atti → Crea atto con il contratto selezionato già scelto' }) +
    btn('outlined', 'Aggiungi contratto', { icona: 'add', tip: 'Accordi quadro, applicativi, gare, global service e utenze, con la cartella; gli affidamenti diretti nascono dal modulo RUP' });
  const barra = barraSecondaria(SOTTO_CONTRATTI, sotto, centroTabella(filtriContratti(sotto, st.p), righe.length, azioni), { base: 'contratti/contratti/', vista: scheda ? 1 : 0, schedaAttiva: sel >= 0 });
  const sopra = [];
  if (st.p.stato === 'menu_fase') {
    sopra.push({ ancora: 'filtro-fase', html: menu(['Tutti', 'pianificazione', 'istruttoria', 'gara', 'affidamento', 'esecuzione', 'sospensione', 'collaudo', 'verifica', 'consegna', 'chiusura', 'revoca'].map((t, i) => ({ testo: t, sel: i === 0 })), {}, { denso: true, larghezza: 180, ui: 'menu-fase' }) });
  }
  if (scheda) {
    const c = D.contratto(st.p.riga) || righe[0];
    return { html: pagina(barra, schedaContratto(c, st.p.tab || 'dati', { ...st.p, _sotto: sotto })), sopra };
  }
  const extra = sotto === 'contratti_applicativi' ? [{ t: 'Accordo quadro', w: 110 }] : [];
  const cols = [...COLONNE_CONTRATTI.slice(0, 3), ...extra, ...COLONNE_CONTRATTI.slice(3)];
  const r = righe.map(c => { const x = rigaContratto(c); return extra.length ? [...x.slice(0, 3), c.padre, ...x.slice(3)] : x; });
  return { html: pagina(barra, tabella(cols, r, { sel, ui: 'tabella-contratti' })), sopra };
}

function tabellaRiferimento(chiave, st) {
  const descr = {
    tipi: 'Tipi di contratto. AQ → Accordi quadro, CA → Contratti applicativi, BG → Gare (codice AAGNN), GS → Global (codice GSNN); gli altri tipi, e i contratti senza tipo, sono Diretti. Le sigle AQ, CA, BG e GS decidono il codice: non si cambiano né si chiudono.',
    codici: 'Le evoluzioni del codice dei contratti pubblici dal D.Lgs. 50/2016 (tabella unica, usata anche dal servizio di documenti). Il codice vigente alla nascita del contratto gli resta assegnato: i modelli di atto lo seguono. Un codice assegnato a contratti non si elimina.',
    tipi_ruolo: 'I tipi di ruolo dei ruoli dei contratti: tabella dell\'archivio, tipi usati nei ruoli ed elenco di riferimento. «Nomi in Bitrix24»: altri nomi con cui il tipo è riconosciuto.',
    classificazioni: 'Classificazioni funzionali di contratti e interventi: si decidono in AURA. La sigla di una classificazione in uso non si cambia.',
    categorie: 'La lettera del codice AAXNN del contratto (valori fissi del database); accordi quadro AQNN, applicativi AQNNCANN, global service GSNN, gare AAGNN (la G è solo nel codice: la gara ha la sua categoria).',
  }[chiave];
  let cols, righe;
  const macro = { AQ: 'Accordi quadro', CA: 'Contratti applicativi', BG: 'Gare', GS: 'Global' };
  if (chiave === 'tipi') { cols = [{ t: 'Sigla', w: 90 }, { t: 'Denominazione', w: 320 }, { t: 'Sottovoce di Contratti', w: 200 }, { t: 'Valido', w: 80 }, { t: 'Note', w: 320 }]; righe = D.tipi.map(t => [t[0], t[1], macro[t[0]] || 'Diretti', 'Sì', '']); }
  else if (chiave === 'codici') { cols = [{ t: 'Codice', w: 90 }, { t: 'Denominazione', w: 380 }, { t: 'Riferimento normativo', w: 380 }, { t: 'Vigente dal', w: 120 }, { t: 'Vigente fino al', w: 130 }]; righe = D.codiciAppalti.map(c => [c[0], c[1], c[1].split(' (')[0], data(c[2]), data(c[3])]); }
  else if (chiave === 'tipi_ruolo') { cols = [{ t: 'Codice', w: 90 }, { t: 'Tipo di ruolo', w: 340 }, { t: 'Nomi in Bitrix24', w: 280 }, { t: 'Ruoli', w: 80, num: 1 }, { t: 'Dove', w: 260 }]; righe = D.tipiRuolo.map((t, i) => [t[0], t[1], t[0], String([42, 18, 37, 9, 21, 14, 6, 11][i]), 'archivio e ruoli']); }
  else if (chiave === 'classificazioni') { cols = [{ t: 'Sigla', w: 90 }, { t: 'Denominazione', w: 260 }, { t: 'Criterio', w: 420 }, { t: 'Ordine', w: 80, num: 1 }, { t: 'Valida', w: 80 }]; righe = D.classificazioni.map((c, i) => [c[0], c[1], '', String((i + 1) * 10), 'Sì']); }
  else { cols = [{ t: 'Lettera', w: 90 }, { t: 'Categoria', w: 320 }]; righe = D.categorie; }
  const filtri = `<span class="riga" style="max-width:520px;gap:6px" data-tip="${esc(descr)}">${ic('info_outline', 's18')}<span style="display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden">${esc(descr)}</span></span>`;
  const azioni = chiave === 'categorie' ? `<span class="riga" style="gap:4px">${ic('lock_outline', 's16')} Valori fissi del database</span>` :
    (chiave === 'tipi_ruolo' ? btn('tonal', 'Importa i tipi di ruolo…', { icona: 'playlist_add' }) : '') + btn('tonal', 'Nuova voce', { icona: 'add' }) + iconBtn('delete_outline', 'Elimina la voce selezionata');
  return pagina(barraSecondaria([], null, centroTabella(filtri, righe.length, azioni), {}), tabella(cols, righe, {}));
}

function paginaOperatori(st) {
  const cols = [{ t: 'Denominazione', w: 300 }, { t: 'Tipo', w: 140 }, { t: 'Partita IVA', w: 130 }, { t: 'Codice fiscale', w: 170 }, { t: 'PEC', w: 240 }, { t: 'Indirizzo', w: 260 }, { t: 'Località', w: 160 }, { t: 'Ordine professionale', w: 200 }, { t: 'N. iscrizione', w: 120 }];
  const righe = D.operatori.map(o => [o.denominazione, o.tipo, o.piva, o.cf, o.pec, o.indirizzo, o.localita, o.ordine, o.iscr]);
  const filtri = segmenti(['Tutti', 'Imprese', 'Professionisti', 'Enti'], 0) + campo('Cerca', '', { compatto: true, larghezza: 220, prefisso: 'search', hint: 'Cerca' });
  const azioni = btn('outlined', 'Importa operatori', { icona: 'upload_file', compatto: true }) + `<span class="riga" style="color:var(--primary);gap:6px">${ic('download')}<span>Scarica CSV</span>${ic('arrow_drop_down')}</span>` + btn('tonal', 'Nuovo operatore', { icona: 'add' });
  return pagina(barraSecondaria([], null, centroTabella(filtri, righe.length, azioni), {}), tabella(cols, righe, { sel: st.p.sel !== undefined ? Number(st.p.sel) : -1 }));
}

function paginaRup(st) {
  const cols = [{ t: 'Nome e cognome', w: 220 }, { t: 'Titolo', w: 90 }, { t: 'E-mail', w: 260 }, { t: 'Attivo', w: 80 }, { t: 'Contratti', w: 90, num: 1 }, { t: 'Nome', w: 140 }, { t: 'Cognome', w: 140 },
    { t: 'Codice fiscale', w: 180 }, { t: 'Luogo di nascita', w: 160 }, { t: 'Unità operativa', w: 300 }];
  const righe = D.rup.map(r => [r.nome, r.titolo, r.email, r.attivo ? 'Sì' : 'No', String(r.contratti), r.n, r.c, r.cf, r.luogo, r.uo]);
  const azioni = btn('filled', 'Importa o aggiorna RUP', { icona: 'upload_file' }) + btn('outlined', 'Unisci RUP…', { icona: 'merge' }) + btn('outlined', 'Elimina RUP…', { icona: 'delete_outline' });
  return pagina(barraSecondaria([], null, centroTabella(segmenti(['Attivi', 'Tutti'], 0), righe.length, azioni), {}), tabella(cols, righe, { sel: st.p.sel !== undefined ? Number(st.p.sel) : -1 }));
}

function paginaAssistenti(st) {
  const cols = [{ t: 'Nome e cognome', w: 200 }, { t: 'E-mail', w: 250 }, { t: 'Qualifica', w: 200 }, { t: 'Assiste il RUP', w: 200 }, { t: 'Contratti seguiti', w: 220 }, { t: 'Attivo', w: 80 }, { t: 'Utente di AURA', w: 140 }];
  const righe = D.assistenti.map(a => [a[0], a[1], a[2], a[3], a[4], a[5] ? 'Sì' : 'No', a[5] ? a[1].split('@')[0] : '—']);
  const filtri = tendina('RUP', 'Tutti', { compatto: true, larghezza: 220 }) + segmenti(['Attivi', 'Tutti'], 0);
  const azioni = btn('tonal', 'Nuovo assistente', { icona: 'person_add_alt' }) + btn('outlined', 'Assegna ai contratti…', { icona: 'playlist_add' }) + iconBtn('delete_outline', 'Elimina l\'assistente selezionato');
  const scheda = st.p.stato === 'scheda';
  const barra = barraSecondaria([], null, centroTabella(filtri, righe.length, azioni), { vista: scheda ? 1 : 0, schedaAttiva: true });
  if (scheda) {
    const a = D.assistenti[0];
    return pagina(barra, `<div class="col" style="flex:1;min-height:0">${intestazioneScheda(a[0], 1, D.assistenti.length)}<div class="scorre pad">` +
      campiScheda([['Nome e cognome', a[0]], ['E-mail', a[1]], ['Qualifica', a[2], { scelta: 1 }], ['Assiste il RUP', a[3], { scelta: 1 }], ['Attivo', 'Sì', { scelta: 1 }], ['Utente di AURA', 'd.lori', { ro: 1 }],
        ['Struttura', 'UT02 - Ufficio tecnico', { ro: 1 }], ['Note', 'Segue la contabilità e gli ordini di lavoro degli accordi quadro edili.', { multi: 1 }]]) +
      `<div class="t-ts" style="margin:16px 0 8px">Contratti seguiti (2)</div>` + tabella([{ t: 'Codice', w: 110 }, { t: 'Titolo (oggetto)', w: 460 }, { t: 'RUP', w: 200 }, { t: 'Ruolo nel contratto', w: 200 }, { t: 'Dal', w: 110 }],
        [['26L03', D.contratto('26L03').titolo, 'Ing. Marco Ferretti', 'Assistente al RUP', '04/05/2026'], ['AQ03CA04', D.contratto('AQ03CA04').titolo, 'Ing. Marco Ferretti', 'Assistente al RUP', '16/03/2026']]) + '</div></div>');
  }
  // Vista predefinita come la versione consegnata: caselle ricercabili Contratto / Assistente al RUP, Conferma · Cambia · Togli,
  // elenco delle associazioni e, in sola lettura, i contratti di cui sei assistente (?vecchia=1 per la vista precedente).
  if (!st.p.vecchia) {
    const ass = [['26L03', 'Ing. Marco Ferretti', 'Arch. Laura Conti', 'confermata', 'm.ferretti', '04/05/2026'],
      ['AQ03CA04', 'Ing. Marco Ferretti', 'Arch. Laura Conti', 'confermata', 'm.ferretti', '16/03/2026'],
      ['26S12', 'Arch. Laura Conti', 'Geom. Paolo Riva', 'confermata', 'l.conti', '15/04/2026'],
      ['GS05', 'Ing. Sara Galli', 'Geom. Paolo Riva', 'da confermare', 'g.bianchi', '02/02/2025'],
      ['27G01', 'Dott. Andrea Moretti', 'Ing. Sara Galli', 'confermata', 'g.bianchi', '10/11/2026']];
    const selA = st.p.sel !== undefined ? Number(st.p.sel) : 0;
    const a0 = ass[selA] || ass[0];
    const stato = s => s === 'da confermare' ? { html: `<span class="riga" style="gap:4px;color:#E65100">${ic('warning_amber', 's16')}da confermare</span>` } : s;
    const scelta = `<div class="riga wrap" style="gap:12px;padding:12px 16px 4px;align-items:center" data-ui="associa-assistente">` +
      tendina('Contratto', `${a0[0]} – ${D.contratto(a0[0]).titolo}`, { prefisso: 'search', larghezza: 460, ui: 'scelta-contratto-assistente' }) +
      tendina('Assistente al RUP', a0[2], { prefisso: 'person_search', larghezza: 280, ui: 'scelta-assistente' }) +
      btn('filled', 'Conferma', { icona: 'check', ui: 'conferma-assistente', tip: 'Associa l\'assistente al contratto (o conferma un\'associazione da confermare)' }) +
      btn('outlined', 'Cambia', { icona: 'edit', ui: 'cambia-assistente' }) + btn('outlined', 'Togli', { icona: 'delete_outline', ui: 'togli-assistente' }) + '</div>' +
      `<div class="t-bs var" style="padding:0 16px 8px">L'assistente si sceglie tra i RUP attivi e deve essere diverso dal RUP del contratto. Sul contratto ha gli stessi poteri del RUP.</div>`;
    const colsA = [{ t: 'Contratto', w: 110 }, { t: 'Titolo (oggetto)', w: 420 }, { t: 'RUP', w: 190 }, { t: 'Assistente al RUP', w: 190 }, { t: 'Stato', w: 150 }, { t: 'Associato da', w: 130 }, { t: 'Dal', w: 110 }];
    const righeA = ass.map(r => [r[0], D.contratto(r[0]).titolo, r[1], r[2], stato(r[3]), r[4], r[5]]);
    const miei = `<div class="t-ts" style="padding:16px 16px 6px">Contratti di cui sei assistente (sola lettura)</div>` +
      tabella([{ t: 'Contratto', w: 110 }, { t: 'Titolo (oggetto)', w: 420 }, { t: 'RUP', w: 190 }, { t: 'Fase', w: 130 }],
        [['26E02', D.contratto('26E02').titolo, 'Ing. Sara Galli', 'istruttoria']], { ui: 'tabella-miei-assistiti' });
    const barraA = barraSecondaria([], null, centroTabella(tendina('RUP', 'Tutti', { compatto: true, larghezza: 220 }), ass.length, ''), {});
    return pagina(barraA, `<div class="scorre" style="flex:1;min-height:0">${scelta}` +
      tabella(colsA, righeA, { sel: selA, ui: 'tabella-assistenti' }) + miei + '</div>');
  }
  return pagina(barra, `<div class="pad t-bs var" style="padding:8px 16px 0">Gli assistenti al RUP seguono i contratti con il RUP: vedono e preparano gli atti dei contratti assegnati e compaiono nei ruoli del contratto come «Assistente al RUP».</div>` + tabella(cols, righe, { sel: st.p.sel !== undefined ? Number(st.p.sel) : -1 }));
}

PAGINE.contratti = st => {
  const scheda = st.scheda || 'contratti';
  const barra = barraSchede(schedeDi('contratti'), scheda, { base: 'contratti/' });
  let r;
  if (scheda === 'contratti') r = paginaContratti(st);
  else if (scheda === 'proposte') r = paginaAffidamenti(st);
  else if (scheda === 'operatori') r = paginaOperatori(st);
  else if (scheda === 'rup') r = paginaRup(st);
  else if (scheda === 'assistenti') r = paginaAssistenti(st);
  else r = tabellaRiferimento(scheda, st);
  const o = typeof r === 'string' ? { html: r } : r;
  return { ...o, html: barra + (scheda === 'proposte' ? `<div class="pagina">${o.html}</div>` : o.html), guida: window.GUIDE[scheda === 'contratti' ? 'Diretti' : 'Tipi di contratto'] };
};
