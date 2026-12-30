// Manutenzione, Energia (edifici con la mappa 2D/3D), Archivi, Trasparenza, Strumenti.
'use strict';

function paginaEdifici(voce, st) {
  // all'apertura ospedali e distretto, dalla superficie interna più grande (Territorio spento)
  const sedi = D.sedi.filter(s => s.tipo === 'edificio' && (st.p.dismessi || !s.dismessa) && ['ospedale', 'distretto'].includes(s.categoria)).sort((a, b) => b.sint - a.sint);
  const fr = `<span style="display:inline-flex;vertical-align:middle">${ic('arrow_drop_down', 's18')}</span>`;
  const scelta = st.p.edificio || '2OSP';
  const vista = st.p.modo3d || '3d';  // EdificiMappaPage apre sempre in 3D
  const intest = `<div class="riga" style="height:36px;background:var(--sc-high);padding:0 12px;gap:0;font-weight:500;letter-spacing:.1px">` +
    `<span style="width:72px">Codice${fr}</span><span style="width:130px">Comune${fr}</span><span style="flex:3">Indirizzo${fr}</span><span style="flex:4">Denominazione${fr}</span><span style="width:142px;text-align:right">Sup. interna m²${ic('arrow_downward', 's18')}</span></div>`;
  const righe = sedi.map(s => `<div class="riga" style="height:40px;padding:0 12px;gap:0;border-bottom:1px solid var(--outline-variant);${s.codice === scelta ? 'background:var(--primary-container)' : ''}" data-ui="edificio-${s.codice}">` +
    `<span style="width:72px">${s.codice}</span><span style="width:130px">${esc(s.comune)}</span><span style="flex:3;overflow:hidden;white-space:nowrap;text-overflow:ellipsis;padding-right:8px">${esc(s.indirizzo)}</span><span style="flex:4;overflow:hidden;white-space:nowrap;text-overflow:ellipsis">${esc(s.denominazione)}</span><span style="width:100px;text-align:right">${Number(s.sint).toLocaleString('it-IT')}</span></div>`).join('');
  const elenco = `<div class="col" style="width:660px;flex:none;min-height:0" data-ui="elenco-edifici"><div style="padding:12px 12px 6px">${campo('Cerca per codice, comune, indirizzo o denominazione', '', { blocco: true, compatto: true, prefisso: 'search' })}</div>` +
    `<div class="riga wrap" style="padding:0 12px 6px;gap:6px 12px">${tendina('Ambito', 'Tutti', { compatto: true, larghezza: 170 })}${tendina('Comune', 'Tutti', { compatto: true, larghezza: 170 })}${chip('Ospedali', { sel: true, spunta: true })}${chip('Distretto', { sel: true, spunta: true })}${chip('Territorio')}${chip('Anche dismessi', { sel: !!st.p.dismessi, spunta: true })}${btn('text', voce === 'manutenzione' ? 'Vai al fascicolo' : 'Vai a scheda', { icona: 'open_in_new', compatto: true, ui: 'vai-a-scheda' })}<span class="t-bs">${sedi.length} edifici</span></div>` +
    intest + `<div class="scorre">${righe}</div></div>`;
  const s = D.sede(scelta);
  const comandi = `<div class="riga wrap" style="padding:12px 12px 6px;gap:12px">${modoMappa(vista)}${btn('outlined', 'Torna all\'edificio', { icona: 'center_focus_strong' })}<span class="t-bm">${s.codice} · ${esc(s.denominazione)}</span></div>`;
  return `<div class="pagina"><div class="riga" style="flex:1;min-height:0;align-items:stretch;gap:0">${elenco}<div class="vdiv"></div>` +
    `<div class="col" style="flex:1;min-width:0;min-height:0">${comandi}${Mappa.riquadro({ vista: vista === '2d' ? 'sede' : vista, contorni: true, particelle: false, ui: 'mappa-edifici', nome: s.denominazione, codice: s.codice, via: s.indirizzo.replace(/\s+\d+\w*$/, '') })}</div></div>` +
    crediti(CREDITI_MAPPA.slice(0, 4)) + '</div>';
}
PAGINE.manutenzione = st => ({ html: paginaEdifici('manutenzione', st) });
PAGINE.energia = st => ({ html: paginaEdifici('energia', st) });

// ---- Archivi ------------------------------------------------------------------------------------
const SERVER_MCP = [
  { chiave: 'aura', icona: 'hub_outlined', nome: 'AURA (questo server)', esterno: false, attivo: true, url: 'http://api:8000/api/v1/mcp', intest: 'Authorization', sorgente: 'progettazione/aura_mcp.md', licenza: 'AGPL-3.0',
    descr: 'Strumenti di sola lettura di AURA: articoli vigenti e verifica dei riferimenti normativi, sedi, contratti e atti, calcoli (termini, revisione prezzi, fasce ARERA, gas), EUR-Lex e sentenze OpenGA.',
    strumenti: [['articolo_vigente', 'Articolo vigente'], ['verifica_riferimento', 'Verifica dei riferimenti normativi'], ['cerca_sedi', 'Cerca sedi'], ['contratto', 'Scheda del contratto'], ['calcola_termine', 'Calcolo di un termine'], ['revisione_prezzi', 'Revisione prezzi (art. 60 D.Lgs. 36/2023)']] },
  { chiave: 'normattiva', icona: 'menu_book_outlined', nome: 'Normattiva (normattiva-mcp)', esterno: true, attivo: true, url: 'http://mcp-normattiva-adellorto:8000/mcp', intest: '', sorgente: 'github.com/adellorto/normattiva-mcp', licenza: 'MIT',
    descr: 'Ricerca atti, lettura di articoli e atti interi, atti modificati di recente (API OpenData di Normattiva, nessuna chiave).',
    strumenti: [['cerca_atti', 'Ricerca degli atti per parole, tipo, anno'], ['leggi_articolo', 'Testo di un articolo'], ['atti_modificati', 'Atti modificati di recente']] },
  { chiave: 'zornade', icona: 'map_outlined', nome: 'Dati catastali e territoriali (Zornade)', esterno: true, attivo: true, url: 'https://mcp.zornade.com/mcp', intest: 'x-api-key', sorgente: 'github.com/zornade/zornade-mcp', licenza: 'MIT',
    descr: 'Geocodifica (ANNCSU), particelle catastali per comune/foglio/punto, rischi, valori immobiliari, elenchi amministrativi.',
    strumenti: [['geocodifica', 'Coordinate di un indirizzo (ANNCSU)'], ['particella_da_punto', 'Particella catastale in un punto'], ['particelle_foglio', 'Particelle di un foglio']] },
  { chiave: 'anac', icona: 'gavel_outlined', nome: 'Contratti pubblici (ANAC)', esterno: true, attivo: false, url: '', intest: '', sorgente: 'github.com/SimonBerg255/anac-mcp', licenza: 'non dichiarata',
    descr: 'Banca dati nazionale dei contratti pubblici (BDNCP, open data CC BY-SA 4.0): ricerca contratti, dettaglio CIG, analisi di mercato (art. 14 D.Lgs. 36/2023), profilo delle stazioni appaltanti.', strumenti: [] },
  { chiave: 'specialistica', icona: 'school_outlined', nome: 'Assistente specialistico', esterno: false, attivo: true, url: 'http://mcp-specialistica:8000/mcp', intest: 'Authorization', sorgente: 'mcp-specialistica/ (AURA)', licenza: 'AGPL-3.0',
    descr: 'Fonti ufficiali dell\'assistente specialistico per argomento (norme nazionali, UE e regionali vigenti, sentenze, pareri, regole tecniche) e bandi aperti: elenca_argomenti, elenca_regioni, cerca_fonti, fonti_argomento, testo_fonte, bandi_aperti.',
    strumenti: [['elenca_argomenti', 'Argomenti con il numero di fonti'], ['cerca_fonti', 'Fonti vigenti dell\'argomento per parole'], ['testo_fonte', 'Testo vigente di una fonte'], ['bandi_aperti', 'Bandi aperti agli enti pubblici']] },
  { chiave: 'siseps', icona: 'local_hospital_outlined', nome: 'Dati ospedalieri SISEPS', esterno: false, attivo: true, url: 'http://mcp-siseps:8000/mcp', intest: '', sorgente: 'mcp-siseps/ (AURA)', licenza: 'AGPL-3.0',
    descr: 'Posti letto, giornate di degenza e dimessi degli ospedali dell\'azienda (SISEPS - ReportER, Regione Emilia-Romagna), per presidio, stabilimento, disciplina e sede di AURA: elenca_strutture, posti_letto, giornate_degenza, stato_aggiornamento.',
    strumenti: [['elenca_strutture', 'Presidi e stabilimenti con le sedi di AURA abbinate'], ['posti_letto', 'Posti letto per anno, stabilimento, disciplina e regime'], ['giornate_degenza', 'Giornate di degenza e dimessi per anno, stabilimento e disciplina'], ['stato_aggiornamento', 'Ultimo controllo e ultima variazione della copia']] },
];

function paginaServerMcp(st) {
  const k = st.sotto || 'specialistica';
  const s = SERVER_MCP.find(x => x.chiave === k) || SERVER_MCP[0];
  const barra = barraSchede(SERVER_MCP.map(x => ({ chiave: x.chiave, icona: x.icona, testo: x.nome })), k, { base: 'archivi/server_mcp/', ui: 'barra-server-mcp', guida: false });
  const prova = st.p.stato === 'prova' || s.strumenti.length;
  const corpo = sezione(s.nome, `<div>${esc(s.descr)}</div><div class="riga wrap" style="margin-top:6px;gap:4px 16px">${btn('text', s.sorgente, { icona: 'open_in_new' })}` +
      `<span class="${s.licenza === 'non dichiarata' ? 'err' : ''}">Licenza: ${esc(s.licenza)}</span></div>` +
      (s.chiave === 'anac' ? '<div class="t-bs" style="margin-top:4px">Il repository non ha una licenza: finché l\'autore non la pubblica non lo includiamo nell\'installazione. Indicare l\'indirizzo di un\'istanza esistente.</div>' : '') +
      (s.chiave === 'siseps' ? '<div class="t-bs" style="margin-top:4px">Contenitore aura-mcp-siseps (docker compose --profile mcp up -d mcp-siseps): legge la copia nel database, aggiornata dal worker.</div>' : '') +
      `<div style="height:16px"></div><div class="col" style="gap:16px">${campo('Indirizzo del server (Streamable HTTP)', s.url, { blocco: true, hint: 'https://.../mcp', su: 'card' })}` +
      `<div class="riga" style="gap:12px">${campo('Intestazione della chiave', s.intest, { hint: 'x-api-key', su: 'card', larghezza: 260 })}<div style="flex:1">${campo('Chiave API', s.intest ? '' : '', { blocco: true, su: 'card', hint: s.chiave === 'zornade' ? 'Impostata: lascia vuoto per non cambiarla' : '', helper: s.chiave === 'zornade' ? 'Salvata cifrata, non si rilegge.' : '' })}</div></div></div>` +
      `<div class="riga" style="margin-top:16px">${btn('filled', 'Salva', { icona: 'save_outlined' })}${btn('outlined', 'Prova connessione', { icona: 'wifi_tethering', ui: 'prova-mcp' })}</div>` +
      (s.strumenti.length ? `<div style="margin-top:12px" class="ok">OK · ${s.strumenti.length} strumenti · provato il 19/12/2026 alle 08:02</div>` +
        s.strumenti.map(([n, d]) => lt({ denso: true, titolo: n, stileTitolo: 'font-family:monospace', sotto: d, stile: 'padding-left:0' })).join('') : '<div style="margin-top:12px">Mai provato.</div>'),
    `<span data-tip="${s.esterno ? 'Esterno: i dati inviati escono dall\'ente e passano dal controllo delle uscite' : 'Interno: nella rete dell\'ente, nessun controllo delle uscite'}">${segmenti([['Interno', 'lan_outlined'], ['Esterno', 'public']], s.esterno ? 1 : 0, { ui: 'interno-esterno' })}</span>` +
    `<span style="width:8px"></span><span data-tip="${s.attivo ? 'Attivo: AURA lo usa' : 'Disattivato'}" data-ui="attivo-mcp">${interruttore(s.attivo)}</span>`, { ui: 'scheda-server-mcp' });
  return barra + `<div class="scorre pad">${corpo}${s.chiave === 'siseps' ? pannelloSiseps() : ''}</div>`;
}

// Archivi → Server MCP → Dati ospedalieri SISEPS: copia locale e abbinamento stabilimenti → sedi (dati inventati)
function pannelloSiseps() {
  const fonti = [['Posti letto', 'Scaricato · aggiornata da ReportER il 30/11/2026 · anni 2022-2026 · 61 righe'],
    ['Giornate di degenza', 'Invariato · ultimo scaricamento il 14/12/2026 · anni 2022-2026 · 58 righe']];
  const copia = sezione('Copia dei dati SISEPS',
    `<div>Azienda in ReportER: ESEMPIO (080999)</div><div>Ultimo controllo: 20/12/2026 02:04 · ultima variazione: 14/12/2026 02:10</div>` +
    fonti.map(([t, d]) => lt({ denso: true, titolo: t, sotto: d, stile: 'padding-left:0' })).join('') +
    `<div class="riga" style="gap:12px;margin-top:12px">${campo('Azienda in ReportER', '', { hint: 'es. PARMA, o il codice dell\'anagrafe', helper: 'Vuoto: ricavata dal nome dell\'ente', su: 'card', larghezza: 300 })}` +
    `${tendina('Anni da tenere', '5', { su: 'card', larghezza: 160 })}${btn('filled', 'Salva', { icona: 'save_outlined' })}</div>`,
    btn('tonal', 'Aggiorna ora', { icona: 'sync' }), { ui: 'siseps-copia' });
  const stab = [['PRESIDIO OSPEDALIERO NORD', '', true, []],
    ['OSPEDALE DI ESEMPIO CENTRO', 'Esempio Città · distretto Nord · pubblico', false, [['1ESC Ospedale Centro', true]]],
    ['OSPEDALE DI MARINA', 'Marina di Esempio · distretto Nord · pubblico', false, [['1EMA Ospedale di Marina', false]]],
    ['PRESIDIO OSPEDALIERO SUD', '', true, []],
    ['OSPEDALE DI COLLE', 'Colle di Esempio · distretto Sud · pubblico', false, []]];
  const righe = stab.map(([n, d, pres, sedi]) => `<div style="padding:6px 0 6px ${pres ? 0 : 24}px">` +
    `<div style="${pres ? 'font-weight:600' : ''}">${esc(n)}</div>${d ? `<div class="t-bs">${esc(d)}</div>` : ''}` +
    (pres ? '' : `<div class="riga wrap" style="gap:6px;margin-top:4px">${sedi.map(([t, conf]) => chip((conf ? '' : '? ') + t, { icona: conf ? 'place_outlined' : 'help_outline', chiudi: true })).join('')}` +
      `${campo('', '', { hint: 'Aggiungi una sede…', su: 'card', larghezza: 220 })}</div>`) + `</div>`).join('');
  const sedi = sezione('Stabilimenti e sedi di AURA',
    `<div>SISEPS dà i dati per stabilimento (l'ospedale fisico) e disciplina, non per sede: abbina a ogni stabilimento le sedi di AURA. Se uno stabilimento ha più sedi, il dato vale per tutte insieme.</div>${righe}`,
    btn('tonal', 'Proponi abbinamenti'), { ui: 'siseps-sedi' });
  return copia + sedi;
}

function paginaArgomenti(st) {
  const sotto = st.sotto || 'fonti';
  const barra = barraSchede([{ chiave: 'fonti', icona: 'list_alt_outlined', testo: 'Fonti per argomento' }, { chiave: 'aggiornamento', icona: 'update', testo: 'Aggiornamento e distribuzione' }], sotto, { base: 'archivi/argomenti/', guida: false });
  if (sotto === 'aggiornamento') {
    return barra + `<div class="scorre pad">` + sezione('Aggiornamento notturno', `<div>Ogni notte alle 02:30 AURA controlla le fonti di tutti gli argomenti: testi vigenti, abrogazioni, norme nuove nei raccoglitori (Normattiva, Gazzetta Ufficiale, bollettini regionali) e bandi; le novità restano da confermare.</div>` +
      `<div style="margin-top:8px">Ultimo giro: 19/12/2026 dalle 02:30 alle 03:12 · 412 fonti controllate · 4 novità da confermare · 2 testi aggiornati · 0 errori</div>`, btn('tonal', 'Aggiorna ora', { icona: 'sync' })) +
      sezione('Server di distribuzione degli elenchi', `<div>Gli elenchi delle fonti per argomento arrivano dal server di distribuzione del progetto: un elenco nuovo si applica quando vuoi, le fonti aggiunte dall'ente restano.</div>` +
        `<div style="margin-top:12px">${campo('Indirizzo del server', 'https://elenchi.aura.statocritico.it', { blocco: true, su: 'card' })}</div><div style="margin-top:12px">Versione installata: 2026.12.1<br>Versione disponibile: 2026.12.2<br>Ultimo controllo: 19/12/2026 06:00</div>` +
        card(`<div class="riga">${ic('info_outline', 's18')}<span>C'è una versione più recente degli elenchi: applicala quando vuoi.</span></div>`, { stile: 'margin-top:8px;background:var(--secondary-container)' }),
        btn('outlined', 'Controlla', { icona: 'refresh' }) + btn('filled', 'Applica aggiornamento', { icona: 'system_update_alt' })) +
      sezione('Regione dell\'ente', `<div class="riga">${tendina('Regione', 'Umbria', { larghezza: 260, su: 'card' })}${btn('filled', 'Salva la regione')}</div>`) + '</div>';
  }
  const scelto = st.p.argomento || 'sanita';
  const conteggi = { ambiente: [52, 1], edilizia: [47, 0], lavori_pubblici: [63, 2], antincendio: [58, 2], energia: [44, 2], sicurezza: [39, 0], impianti: [36, 0], sanita: [43, 1] };
  const lista = D.argomenti.map(([k, n]) => `<div class="lt denso ${k === scelto ? 'sel' : ''}" style="padding:4px 12px" data-ui="argomento-${k}"><div class="corpo"><div class="tt">${n}</div><div class="st">${conteggi[k][0]} fonti · ${Math.round(conteggi[k][0] * .8)} vigenti</div></div>` +
    (conteggi[k][1] ? `<div class="trail"><span class="badge" style="background:var(--tertiary)">${conteggi[k][1]}</span></div>` : '') + '</div>').join('');
  const fonti = scelto === 'sanita' ? [
    ['D.M. 23 maggio 2022, n. 77', 'Modelli e standard per lo sviluppo dell\'assistenza territoriale nel SSN', 'Norma – decreto ministeriale', 'vigente', 'nazionale'],
    ['D.M. 2 aprile 2015, n. 70', 'Standard qualitativi, strutturali, tecnologici e quantitativi dell\'assistenza ospedaliera', 'Norma – decreto ministeriale', 'vigente', 'nazionale'],
    ['D.Lgs. 30 dicembre 1992, n. 502', 'Riordino della disciplina in materia sanitaria', 'Norma – decreto legislativo', 'vigente', 'nazionale'],
    ['D.P.R. 14 gennaio 1997', 'Requisiti strutturali, tecnologici e organizzativi minimi per le strutture sanitarie', 'Norma – D.P.R.', 'vigente', 'nazionale'],
    ['L.R. Umbria 9 aprile 2015, n. 11', 'Testo unico in materia di sanità e servizi sociali', 'Norma – legge regionale', 'vigente', 'regionale'],
    ['Posti letto per struttura', 'Posti letto per struttura e disciplina, ultimi tre anni (server MCP)', 'Documento – dati', 'vigente', 'nazionale'],
    ['Regolamento (UE) 2025/327', 'Spazio europeo dei dati sanitari', 'Norma – regolamento UE', 'da confermare', 'UE'],
  ] : D.norme.slice(0, 6).map(n => [n[0], n[1], 'Norma', 'vigente', 'nazionale']);
  const centro = tendina('Tipo', 'Tutti', { compatto: true, larghezza: 150 }) + tendina('Stato', 'Tutti', { compatto: true, larghezza: 140 }) + tendina('Ambito', 'Tutti', { compatto: true, larghezza: 130 }) +
    campo('', '', { compatto: true, larghezza: 200, hint: 'Cerca', prefisso: 'search' }) + `<span class="t-bs">${fonti.length} righe</span>` + btn('tonal', 'Aggiungi', { icona: 'add' }) + btn('filled', 'Conferma', { icona: 'done_all', dis: false });
  return barra + `<div class="riga" style="flex:1;min-height:0;align-items:stretch;gap:0"><div class="scorre" style="width:240px;flex:none;padding-top:8px" data-ui="elenco-argomenti">${lista}</div><div class="vdiv"></div>` +
    `<div class="col" style="flex:1;min-width:0;min-height:0">${barraSecondaria([], null, centro, {})}${tabella([{ t: 'Estremi', w: 240 }, { t: 'Titolo', w: 340 }, { t: 'Tipo', w: 190 }, { t: 'Stato', w: 120 }, { t: 'Ambito', w: 110 }, { t: 'Aggiornato', w: 140 }],
      fonti.map(f => [f[0], f[1], f[2], f[3] === 'da confermare' ? { html: '<span style="color:var(--tertiary);font-weight:600">da confermare</span>' } : f[3], f[4], f[3] === 'da confermare' ? '' : '19/12/2026 03:05']), { ui: 'tabella-fonti' })}</div></div>`;
}

function paginaArchivi(st) {
  const k = st.scheda || 'pacchetti';
  let corpo;
  switch (k) {
    case 'server_mcp': return paginaServerMcp(st);
    case 'argomenti': return paginaArgomenti(st);
    case 'pacchetti': corpo = paginaPacchetti(); break;
    case 'popola': {
      const sotto = st.sotto || 'sedi';
      const sk = [['comuni', 'location_city_outlined', 'Comuni'], ['sedi', 'apartment_outlined', 'Sedi'], ['posizioni', 'place_outlined', 'Posizioni (ANNCSU)'], ['catasto', 'map_outlined', 'Catasto'], ['contratti', 'description_outlined', 'Contratti'], ['operatori', 'business_outlined', 'Operatori']]
        .map(([c, i, t]) => ({ chiave: c, icona: i, testo: t }));
      return barraSchede(sk, sotto, { base: 'archivi/popola/', guida: false }) + `<div class="scorre pad">${paginaPopola(sotto)}</div>`;
    }
    case 'aggiornamenti':
      corpo = sezione('Fonti aggiornate ogni notte', ['Normattiva: testi vigenti delle norme della libreria|ogni notte alle 03:00|ultimo: 19/12/2026 03:10 · 12 articoli aggiornati', 'Gazzetta Ufficiale: atti nuovi per i temi sorvegliati|ogni notte alle 04:00|ultimo: 19/12/2026 04:02 · 2 avvisi',
        'Codici dei comuni (ISTAT)|ogni settimana|ultimo: 15/12/2026 · nessuna variazione', 'Elenco dei comuni del catasto (codici Belfiore)|ogni mese|ultimo: 01/12/2026'].map(t => { const [a, b, c] = t.split('|'); return lt({ lead: ic('sync'), titolo: a, sotto: `${b} · ${c}`, trail: btn('text', 'Aggiorna ora') }); }).join('')) +
        sezione('Temi sorvegliati', ['Revisione prezzi|art. 60 D.Lgs. 36/2023 · ogni 7 giorni · 3 avvisi', 'Prevenzione incendi nelle strutture sanitarie|D.M. 18/09/2002, D.M. 19/03/2015 · ogni 7 giorni', 'Conto termico e incentivi per l\'efficienza energetica|ogni 14 giorni · 1 avviso']
          .map(t => { const [a, b] = t.split('|'); return lt({ lead: ic('radar'), titolo: a, sotto: b, trail: iconBtn('edit', 'Modifica') }); }).join(''), btn('tonal', 'Nuovo tema', { icona: 'add' })) + riquadriFontiContratti();
      break;
    case 'monitor_convenzioni':
      corpo = sezione('Pagine controllate ogni notte', [['Convenzione per la fornitura di energia elettrica', 'portale delle convenzioni della centrale di committenza · controllata il 19/12/2026 · cambiata il 12/12/2026', true], ['Listino regionale dei prezzi delle opere pubbliche 2026', 'sito della Regione · controllata il 19/12/2026 · nessuna modifica', false], ['Convenzione per il servizio di pulizia degli immobili', 'portale delle convenzioni · controllata il 19/12/2026 · nessuna modifica', false]]
        .map(([a, b, c]) => lt({ lead: ic('travel_explore'), titolo: a, sotto: b, trail: c ? `<span class="badge" style="background:var(--tertiary)">nuovo</span>` : '' })).join(''), btn('tonal', 'Aggiungi pagina', { icona: 'add' }));
      break;
    case 'ricerca_web':
      corpo = sezione('Motore di ricerca su internet', `<div>Il motore che l'assistente usa con «Integra con ricerche su internet». Le domande escono pseudonimizzate e restano nel registro delle uscite (Amministrazione → Riservatezza).</div>` +
        `<div class="riga wrap" style="margin-top:16px;gap:8px">${['Nessuno', 'Brave Search', 'Tavily', 'Anthropic (web_search)', 'SearXNG (gratuito, sul server dell\'ente)'].map(m => chip(m, { sel: m === 'Nessuno' })).join('')}</div>` +
        `<div class="t-bs var" style="margin-top:8px;line-height:1.5">• Tavily: piano gratuito di 1.000 ricerche al mese, senza carta di credito; serve la chiave API.<br>• Brave Search: circa 1.000 ricerche al mese con il credito mensile gratuito di 5 dollari; serve la chiave API e la registrazione chiede la carta di credito.<br>• Anthropic: a pagamento (10 dollari ogni 1.000 ricerche, più il modello), solo se il modello linguistico di AURA è Claude di Anthropic.<br>• SearXNG: gratuito e senza chiave; è un contenitore sul server dell'ente che interroga i motori pubblici. Serve solo l'indirizzo, di solito http://searxng:8080.</div>` +
        `<div style="margin-top:16px">${campo('Domini preferiti (uno per riga)', 'normattiva.it<br>gazzettaufficiale.it<br>anticorruzione.it<br>salute.gov.it', { blocco: true, multi: true, html: true, su: 'card' })}</div>` +
        `<div class="riga" style="margin-top:12px">${btn('filled', 'Salva')}${btn('outlined', 'Prova', { icona: 'search' })}</div>` +
        `<div class="riga" style="margin-top:12px;color:var(--non-configurata)">${ic('build_circle_outlined', 's18')}<span>Funzione non ancora configurata: scegli il motore e la chiave (per SearXNG l'indirizzo del server).</span></div>`);
      break;
    case 'webhook':
      corpo = sezione('Collegamento', `<div>Webhook in ingresso del gestionale collegato: AURA lo usa per allineare contratti e RUP.</div><div class="riga" style="margin-top:12px">${campo('Indirizzo del webhook in ingresso', 'https://gestionale.ausl-esempio.it/rest/12/••••••••/', { su: 'card', stile: 'flex:1' })}</div>` +
        `<div class="riga" style="margin-top:12px">${btn('filled', 'Salva indirizzo')}${btn('outlined', 'Prova connessione', { icona: 'wifi_tethering' })}<span class="ok">Collegamento riuscito</span></div>`) +
        sezione('Mappatura dei campi', `<div class="riga" style="gap:12px">${tendina('Entità dei contratti', 'Affari (pipeline Lavori)', { su: 'card', larghezza: 320 })}${campo('Dominio obbligatorio delle e-mail', 'ausl-esempio.it', { su: 'card', larghezza: 300 })}</div>`, btn('filled', 'Salva mappatura')) +
        sezione('Sincronizzazione dei RUP (AURA → gestionale)', '<div>Aggiorna nel gestionale l\'elenco dei RUP con quello di AURA, dopo un\'anteprima.</div>', btn('outlined', 'Anteprima') + btn('filled', 'Applica'));
      break;
    case 'percorsi':
      corpo = sezione('Cartelle dell\'archivio', [['contratti', '\\\\fileserver\\CONTRATTI', 'scrivibile · 1,8 TB liberi'], ['visure', '\\\\fileserver\\CONTRATTI\\_Visure', 'scrivibile'], ['catasto', '\\\\fileserver\\PATRIMONIO\\Catasto', 'scrivibile'], ['energia', '\\\\fileserver\\ENERGIA', 'sola lettura']]
        .map(([k, p, n]) => lt({ lead: ic('folder_open_outlined'), titolo: `${k} → ${p}`, sotto: n, trail: iconBtn('edit', 'Modifica') })).join(''));
      break;
    default:
      corpo = pannelloMef();
  }
  return `<div class="scorre pad">${corpo}</div>`;
}

/** Censimento MEF (Archivi → Censimento MEF, e Popola da banche dati → Sedi): CensimentoMefPanel di archivi_page.dart. */
function pannelloMef() {
  const tab = (nome, n, m) => lt({ denso: true, lead: '', titolo: `Tabella «${nome}»: ${n} colonne riconosciute, ${m} non presenti`, trail: ic('expand_more') });
  return sezione('1. Dati del censimento', `<div>Immobili dichiarati dalle Pubbliche Amministrazioni al MEF (dati al 31/12/2024). Per le aziende sanitarie il file è quello degli immobili delle aziende sanitarie; si tengono solo le righe dell'ente.</div>` +
      `<div class="riga wrap" style="gap:16px;margin-top:12px">${campo('Codice fiscale dell\'ente', '01234560549', { su: 'card', larghezza: 220 })}${campo('Anno dei dati', '2024', { su: 'card', larghezza: 120 })}</div>` +
      `<div class="riga wrap" style="gap:8px;margin-top:12px">${btn('filled', 'Scarica dal sito del MEF', { icona: 'cloud_download_outlined' })}${btn('outlined', 'Carica ZIP o CSV', { icona: 'upload_file' })}</div>` +
      `<div style="margin-top:8px">Ultimo scaricamento: concluso – 214 righe dell'ente</div>` +
      `<div style="margin-top:8px">Anno 2024: 214 righe (171 fabbricati, 43 terreni) di Azienda USL di Esempio, importate il 12/12/2026</div>` +
      `<div class="t-bs var" style="margin-top:4px">Dati: MEF – Dipartimento del Tesoro, censimento «Patrimonio della PA» (CC BY 4.0)</div>`) +
    sezione('2. Confronta con le sedi e il catasto (in archivio)', `<div>Ogni sede del censimento (compendio o indirizzo) si abbina a una sede in archivio per particella catastale o per indirizzo: delle abbinate si propongono solo i dati che mancano (coordinate, superficie, comune); le altre restano da valutare, perché le sedi nuove le crea l'ufficio con il loro codice. Le unità catastali delle sedi abbinate che il catasto non ha si propongono come nuove. Prima si vede l'anteprima, poi si confermano le voci scelte.</div>` +
      `<div class="riga wrap" style="gap:8px;margin-top:12px">${btn('filled', 'Confronta sedi', { icona: 'location_city_outlined' })}${btn('filled', 'Confronta catasto', { icona: 'map_outlined' })}</div>` +
      `<div style="margin-top:8px">${tab('sedi', 9, 0)}${tab('catasto', 10, 2)}</div>`) +
    sezione('Ultime operazioni', [['Sedi popolate · concluso', '12/12/2026 10:42 – 6 sedi aggiornate (coordinate e superficie)'], ['File del MEF caricato · concluso', '12/12/2026 10:31 – 214 righe dell\'ente'], ['Catasto popolato · concluso', '28/11/2026 16:05 – 9 unità catastali nuove']]
      .map(([a, b]) => lt({ denso: true, titolo: a, sotto: b })).join(''));
}

/** Popola da banche dati: una scheda per banca dati (popola_banche_dati.dart). */
function paginaPopola(sotto) {
  const stato = (righe, data, fonte) => `<div style="margin-top:8px">Ultimo scaricamento: concluso</div><div>${righe} righe scaricate il ${data}${fonte ? ` (${fonte})` : ''}</div>`;
  const anteprima = (n, extra = '') => `<div class="riga wrap" style="gap:8px">${btn('outlined', 'Anteprima', { icona: 'compare_arrows' })}${btn('filled', `Importa (${n})`, { icona: 'download_done', dis: !n })}</div>${extra}`;
  switch (sotto) {
    case 'comuni': {
      const box = (t, voci) => card(`<div class="t-ts" style="padding:8px 12px">${t}</div>` + voci.map(v => `<div class="riga" style="gap:8px;padding:4px 12px">${check(v[1])}<span>${esc(v[0])}</span></div>`).join(''), { pad: false, stile: 'width:300px' });
      return sezione('1. Elenco dei comuni ISTAT', `<div>Elenco ufficiale dei comuni italiani (codici statistici delle unità amministrative). Il collegamento permanente resta uguale a ogni aggiornamento dell'ISTAT.</div>` +
          `<div style="margin-top:12px">${campo('Indirizzo del file (xlsx)', 'https://www.istat.it/storage/codici-unita-amministrative/Elenco-comuni-italiani.xlsx', { blocco: true, su: 'card' })}</div>` +
          `<div style="margin-top:12px">${btn('filled', 'Scarica elenco ISTAT', { icona: 'cloud_download_outlined' })}</div>` + stato('7.896', '15/12/2026') +
          `<div class="t-bs var">Elenco dei comuni italiani – ISTAT (CC BY 4.0)</div>`) +
        sezione('2. Scegli le province', `<div class="riga" style="gap:12px;align-items:flex-start">${box('Regioni e province', [['Umbria (0)', false], ['Toscana (10)', false], ['Marche (5)', false], ['Lazio (5)', false]])}` +
          `<div class="col" style="gap:8px;padding-top:40px">${iconBtn('chevron_right', 'Sposta le province spuntate in «Province selezionate»')}${iconBtn('chevron_left', 'Togli le province spuntate da «Province selezionate»')}</div>` +
          `${box('Province selezionate (2)', [['Perugia (PG)', false], ['Terni (TR)', false]])}</div>`) +
        sezione('3. Anteprima e importazione', anteprima(4, `<div style="margin-top:12px">Comuni delle province scelte: 4 nuovi, 1 diverso, 87 uguali</div>` +
          lt({ denso: true, titolo: 'Nuovi da importare (4, scelti 4)', trail: ic('expand_more') }) + lt({ denso: true, titolo: 'Già presenti ma diversi (da aggiornare solo se spuntati) (1, scelti 0)', trail: ic('expand_more') }) +
          lt({ denso: true, titolo: 'Già presenti uguali (87): non si toccano', trail: ic('expand_more') }) +
          `<div class="riga wrap" style="gap:12px;margin-top:8px">${tendina('Ambito per PG', '2 – Perugia', { su: 'card', larghezza: 240 })}${tendina('Ambito per TR', '6 – Terni', { su: 'card', larghezza: 240 })}</div>`));
    }
    case 'posizioni': {
      const righe = [['2CDC\nCasa della Comunità Centro', 'Via del Mercato 4\nPerugia', 'VIA DEL MERCATO 4', 'Civico esatto', '43.1107, 12.3892', '—', '—'],
        ['2ASS\nDistretto di Assisi', 'Via Valle Verde 21\nAssisi', 'VIA VALLE VERDE 21', 'Civico esatto', '43.0705, 12.6170', '—', '—'],
        ['5COR\nConsultorio di Corciano', 'Via Monte Malbe 6\nCorciano', 'VIA MONTE MALBE 8', 'Civico vicino (+2)', '43.1291, 12.2869', '—', '—'],
        ['6EXS\nEx sanatorio collinare', 'Strada di Colle Alto\nNarni', 'STRADA DI COLLE ALTO', 'Solo via', '42.5170, 12.5160', '—', '—']];
      return sezione('1. Indirizzario ANNCSU', `<div>Numeri civici con le coordinate dell'Archivio nazionale dei numeri civici delle strade urbane (Agenzia delle Entrate e ISTAT, aggiornato ogni mese). Il server scarica il file della regione, legge solo i civici dei comuni delle sedi e abbina l'indirizzo di ogni sede. L'elenco delle sedi non cambia: si aggiornano solo le posizioni.</div>` +
          `<div class="riga wrap" style="gap:16px;margin-top:12px">${tendina('Regione (file ANNCSU)', 'Umbria (10)', { su: 'card', larghezza: 260 })}${campo('Indirizzo del file', '', { su: 'card', larghezza: 560, helper: '{regione} si sostituisce con il codice della regione' })}</div>` +
          `<div class="t-ts" style="margin-top:12px">Province delle sedi</div><div class="riga wrap" style="gap:8px;margin-top:4px">${chip('PG', { sel: true, spunta: true })}${chip('TR', { sel: true, spunta: true })}</div>` +
          `<div style="margin-top:12px">${btn('filled', 'Scarica e abbina', { icona: 'cloud_download_outlined' })}</div>` + stato('41.380', '16/12/2026') +
          `<div class="t-bs var">ANNCSU – Agenzia delle Entrate e ISTAT (CC BY 4.0). Coordinate: WGS84</div>`) +
        sezione('2. Anteprima e importazione', `<div>All'inizio sono spuntate solo le sedi senza posizione con il civico esatto. Le altre si possono spuntare a mano.</div>` +
          lt({ denso: true, lead: check(false), titolo: 'Proponi anche per le sedi che hanno già una posizione', sotto: 'Si vede la distanza fra la posizione attuale e quella dell\'ANNCSU' }) +
          anteprima(2) + `<div class="riga wrap" style="gap:8px;margin-top:12px">${chip('Tutte (4)', { sel: true, spunta: true })}${chip('Civico esatto (2)')}${chip('Civico vicino (1)')}${chip('Solo via (1)')}${chip('Non trovata (0)')}</div>` +
          `<div style="margin-top:8px">4 sedi mostrate, 2 spuntate</div>` +
          tabella([{ t: '', w: 44 }, { t: 'Sede', w: 210 }, { t: 'Indirizzo della sede', w: 190 }, { t: 'Indirizzo ANNCSU', w: 190 }, { t: 'Abbinamento', w: 140 }, { t: 'Coordinate proposte', w: 160 }, { t: 'Coordinate attuali', w: 140 }, { t: 'Distanza', w: 90, num: true }],
            righe.map((r, i) => [{ html: check(i < 2) }, ...r.map(v => ({ html: esc(v).replace('\n', '<br>') }))])));
    }
    case 'catasto':
      return sezione('1. Particelle da Zornade', `<div>Particelle della cartografia catastale dell'Agenzia delle Entrate, cercate per comune e foglio con il server MCP di Zornade: foglio, particella, superficie geometrica. Non ci sono subalterni, intestatari né rendite (per quelli serve la visura). Verso Zornade escono solo comune, foglio e particella.</div>` +
          `<div class="riga wrap" style="gap:16px;margin-top:12px;align-items:flex-start">${tendina('Comune', 'Foligno (PG)', { su: 'card', larghezza: 280 })}${campo('Fogli', '187, 188', { su: 'card', larghezza: 200, helper: 'es. 120 o 120, 121' })}${campo('Particella (facoltativa)', '', { su: 'card', larghezza: 160 })}</div>` +
          `<div style="margin-top:12px">${btn('filled', 'Cerca su Zornade', { icona: 'cloud_download_outlined' })}</div>` + stato('38', '18/12/2026', 'Zornade') +
          `<div class="t-bs var">Cartografia catastale – Agenzia delle Entrate (CC BY 4.0), tramite Zornade</div>`) +
        sezione('2. Anteprima e importazione', `<div>Le particelle nuove si aggiungono alla sede scelta (non principali); delle particelle già presenti si propone solo la superficie, se manca.</div>` +
          `<div style="margin-top:12px">${tendina('Sede delle particelle nuove', '3FOL – Ospedale di Foligno', { su: 'card', larghezza: 420 })}</div><div style="height:12px"></div>` +
          anteprima(5, `<div style="margin-top:12px">Particelle dei fogli 187 e 188: 3 nuove, 2 da completare (superficie), 33 uguali</div>` +
            lt({ denso: true, titolo: 'Nuovi da importare (3, scelti 3)', trail: ic('expand_more') }) + lt({ denso: true, titolo: 'Già presenti ma diversi (da aggiornare solo se spuntati) (2, scelti 2)', trail: ic('expand_more') }) +
            lt({ denso: true, titolo: 'Già presenti uguali (33): non si toccano', trail: ic('expand_more') })));
    case 'contratti':
    case 'operatori': {
      const c = sotto === 'contratti';
      return sezione('1. Dati ANAC dell\'ente', `<div>CIG pubblicati nell'anno dalla stazione appaltante (codice fiscale) e loro aggiudicatari, dagli open data della Banca Dati Nazionale dei Contratti Pubblici. I file di ANAC sono grandi (un file al mese e l'archivio degli aggiudicatari): lo scaricamento può durare parecchi minuti. ${c ? 'Gli operatori' : 'I contratti'} usano lo stesso scaricamento.</div>` +
          `<div class="riga wrap" style="gap:16px;margin-top:12px">${campo('Codice fiscale dell\'ente', '01234560549', { su: 'card', larghezza: 220 })}${campo('Anno', '2026', { su: 'card', larghezza: 120 })}</div>` +
          `<div style="margin-top:12px">${btn('filled', 'Scarica da ANAC', { icona: 'cloud_download_outlined' })}</div>` + stato('312', '17/12/2026', 'ANAC') +
          `<div class="t-bs var">Banca dati nazionale dei contratti pubblici – ANAC (CC BY 4.0)</div>`) +
        sezione('2. Anteprima e importazione', anteprima(c ? 6 : 4, `<div style="margin-top:12px">${c ? 'CIG dell\'anno: 6 nuovi, 3 diversi, 303 uguali' : 'Aggiudicatari: 4 nuovi, 1 diverso, 118 uguali'}</div>` +
          lt({ denso: true, titolo: `Nuovi da importare (${c ? 6 : 4}, scelti ${c ? 6 : 4})`, trail: ic('expand_more') }) + lt({ denso: true, titolo: `Già presenti ma diversi (da aggiornare solo se spuntati) (${c ? 3 : 1}, scelti 0)`, trail: ic('expand_more') }) +
          lt({ denso: true, titolo: `Già presenti uguali (${c ? 303 : 118}): non si toccano`, trail: ic('expand_more') })));
    }
    default:
      return `<div class="t-bm" style="padding:0 0 12px">Le sedi si popolano dal censimento «Patrimonio della PA» del MEF: confronto per particella o indirizzo con le sedi in archivio, anteprima e conferma. Le sedi nuove non si creano da qui: il codice NXXX lo decide l'ufficio.</div>` + pannelloMef();
  }
}

function paginaPacchetti() {
  return sezione('Pacchetti installati', [['Modelli degli atti dei lavori pubblici', 'aura-modelli-lavori 2.4.0 · 12 modelli, 8 checklist · installato il 02/12/2026', 'Aggiornamento disponibile: 2.5.0'],
    ['Assistente specialistico: argomenti ed elenchi', 'aura-specialistica 2026.12.1 · 8 argomenti · installato il 10/12/2026', ''],
    ['Fasi dei contratti (v06)', 'aura-fasi 6.0.0 · 52 fasi · installato il 18/12/2026', ''],
    ['Schemi ANAC per Amministrazione trasparente', 'aura-trasparenza 1.3.2 · 31 schemi · installato il 20/11/2026', '']]
    .map(([a, b, c]) => lt({ lead: ic('inventory_2_outlined'), titolo: a, sotto: b + (c ? `\n${c}` : ''), trail: c ? btn('tonal', 'Aggiorna') : iconBtn('more_vert', 'Azioni') })).join(''),
  btn('outlined', 'Carica un pacchetto (.zip)', { icona: 'upload_file' }) + btn('outlined', 'Esporta la configurazione dell\'ente', { icona: 'download' }));
}

PAGINE.archivi = st => {
  const scheda = st.scheda || 'pacchetti';
  return { html: barraSchede(schedeDi('archivi'), scheda, { base: 'archivi/' }) + `<div class="pagina">${paginaArchivi(st)}</div>`, guida: window.GUIDE['Pacchetti'] };
};

// ---- Trasparenza --------------------------------------------------------------------------------
function paginaVerifiche(st) {
  const sotto = st.sotto || 'analisi';
  const sk = [['analisi', 'manage_search', 'Analisi'], ['schede', 'article_outlined', 'Schede'], ['risultati', 'folder_outlined', 'Risultati'], ['avviate', 'pending_actions', 'Analisi avviate'], ['procedimenti', 'assignment_outlined', 'Procedimenti']]
    .map(([c, i, t]) => ({ chiave: c, icona: i, testo: t }));
  const barra = `<div class="riga" style="gap:0">${barraSchede(sk, sotto, { base: 'trasparenza/verifiche_anac/', guida: false, ui: 'barra-verifiche' }).replace('class="barra-schede', 'style="flex:1" class="barra-schede')}${iconBtn('gavel_outlined', 'Normativa di riferimento (si apre in una nuova scheda)')}</div>`;
  let corpo;
  if (sotto === 'avviate') {
    corpo = card([['Bandi di gara e contratti – pagina «Bandi di gara e contratti»', 'Pagina web · 31 controlli · completata', 'conclusa 19/12/2026 09:31 · 2 min 14 s', 'ok'], ['Determina n. 455/2026 – affidamento del servizio del verde', 'Documenti · art. 37 D.Lgs. 33/2013', 'in corso da 40 s', 'corso']]
      .map(([t, d, e, s]) => lt({ lead: s === 'ok' ? ic('check_circle', '', 'color:#388E3C') : '<svg width="24" height="24" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9" fill="none" stroke="var(--primary)" stroke-width="3" stroke-dasharray="40 20"/></svg>', titolo: t, sotto: `${d} · ${e}`, trail: btn('text', s === 'ok' ? 'Apri' : 'Annulla') })).join('<div class="divisore"></div>'), { pad: false });
  } else {
    corpo = sezione('Nuova analisi', `<div class="t-bm">Verifica i dati pubblicati in Amministrazione trasparente con gli schemi ANAC: scegli il tipo di atto, poi carica i documenti o indica la pagina del sito dell'ente.</div><div style="height:16px"></div>` +
      tendina('Tipo di atto *', 'Bandi di gara e contratti (art. 37 D.Lgs. 33/2013)', { blocco: true, su: 'card' }) + `<div style="height:16px"></div>${segmenti([['Documenti', 'upload_file'], ['Pagina web', 'language']], 1)}<div style="height:16px"></div>` +
      campo('Indirizzo della pagina *', 'https://www.ausl-esempio.it/amministrazione-trasparente/bandi-di-gara-e-contratti', { blocco: true, su: 'card', prefisso: 'link' }) +
      `<div class="riga" style="margin-top:16px">${btn('filled', 'Avvia l\'analisi', { icona: 'play_arrow' })}${btn('text', 'Cancella i dati')}</div>`, '', { stile: 'max-width:900px' });
  }
  return barra + `<div class="scorre pad">${corpo}</div>`;
}

function paginaAnticorruzione(st) {
  const sotto = st.sotto || 'elenco';
  const sk = [['mappatura', 'account_tree_outlined', 'Mappatura'], ['elenco', 'table_rows_outlined', 'Elenco'], ['catalogo', 'inventory_2_outlined', 'Catalogo'], ['proposte', 'rate_review_outlined', 'Proposte'],
    ['monitoraggio', 'fact_check_outlined', 'Monitoraggio'], ['riepilogo', 'insights', 'Riepilogo'], ['relazioni', 'summarize_outlined', 'Relazioni']].map(([c, i, t]) => ({ chiave: c, icona: i, testo: t }));
  const barra = barraSchede(sk, sotto, { base: 'trasparenza/anticorruzione/', guida: false, ui: 'barra-anticorruzione' });
  if (sotto === 'mappatura') {
    const aree = [['A - Acquisizione e gestione del personale', 9], ['B - Lavori e contratti', 14], ['C - Gestione delle entrate e delle spese', 7], ['D - Patrimonio', 6],
      ['E - Controlli, verifiche, ispezioni e sanzioni', 5], ['F - Incarichi e nomine', 4], ['G - Affari legali e contenzioso', 3], ['H - Attività libero-professionale e liste di attesa', 5]];
    const pubb = `<span class="riga" style="gap:4px">${interruttore(true)}<span>Mappatura pubblicata</span>${iconBtn('link', 'Copia il link da mettere sul sito dell\'ente')}</span>` +
      `<span class="riga" style="gap:4px">${interruttore(false)}<span>Pubblica i procedimenti (art. 35)</span></span>`;
    const testa = `<div class="riga wrap" style="gap:8px 12px">${campo('Cerca un processo', '', { compatto: true, larghezza: 320, prefisso: 'search' })}${btn('filled', 'Nuova area', { icona: 'add' })}${pubb}</div>`;
    const elenco = aree.map(([t, n]) => lt({ lead: ic('folder_outlined'), titolo: t, sotto: `${n} processi`, trail: iconBtn('edit_outlined', 'Modifica l\'area') + iconBtn('delete_outline', 'Elimina l\'area') })).join('') +
      lt({ lead: ic('folder_off_outlined'), titolo: 'Senza area', sotto: '1 processo' });
    return { html: barra + `<div class="scorre pad">${testa}<div style="height:16px"></div>${card(elenco, { pad: false, ui: 'aree-rischio' })}</div>` };
  }
  const proc = [['Autorizzazione al subappalto', 'Lavori e contratti', 'UT02 - Ufficio tecnico', 'Medio', '30 giorni', 'Sì'], ['Affidamento diretto di lavori sotto i 150.000 euro', 'Lavori e contratti', 'UT02 - Ufficio tecnico', 'Alto', '30 giorni', 'Sì'],
    ['Liquidazione delle fatture dei contratti', 'Gestione delle entrate e delle spese', 'AM03 - Gare e contratti', 'Medio', '30 giorni', 'Sì'], ['Concessione in uso temporaneo di locali', 'Patrimonio', 'PA01 - Patrimonio', 'Basso', '60 giorni', 'No'],
    ['Accesso agli atti di gara', 'Lavori e contratti', 'AM03 - Gare e contratti', 'Basso', '30 giorni', 'Sì'], ['Rilascio del nulla osta per interventi sugli immobili', 'Patrimonio', 'UT02 - Ufficio tecnico', 'Medio', '45 giorni', 'Sì']];
  const filtri = `<div class="riga wrap" style="gap:8px 12px;padding:12px 16px 4px">${segmenti(['Aree', 'Processi', 'Attività', 'Rischi', 'Misure', 'Procedimenti'], 5)}${campo('Cerca in procedimenti', '', { compatto: true, larghezza: 240, prefisso: 'search' })}` +
    `${tendina('Struttura organizzativa', 'Tutte', { compatto: true, larghezza: 240 })}${chip('Comprese le sottostrutture', { sel: true, spunta: true })}${btn('outlined', 'Esporta in Excel', { icona: 'download', compatto: true })}</div>`;
  const tab = `<div class="scorre" style="padding:8px 16px 16px">${card(`<table class="datatable" style="width:100%"><thead><tr><th>Procedimento</th><th>Area</th><th>Struttura responsabile</th><th>Rischio</th><th>Termine</th><th>Dati art. 35</th></tr></thead><tbody>` +
    proc.map((p, i) => `<tr${i === 1 ? ' style="background:var(--primary-container)"' : ''}><td>${esc(p[0])}</td><td>${esc(p[1])}</td><td>${esc(p[2])}</td><td>${p[3]}</td><td>${p[4]}</td><td>${p[5] === 'Sì' ? ic('check_circle', 's18', 'color:#388E3C') : ic('warning_amber', 's18', 'color:#EF6C00')}</td></tr>`).join('') + '</tbody></table>', { pad: false })}</div>`;
  const sopra = [];
  if (st.p.stato === 'art35') {
    sopra.push({ html: dialogo('Dati per la trasparenza (art. 35)', `<div class="t-bs">Dal procedimento (si modificano con "Modifica" del procedimento):</div>` +
      ['Denominazione: Affidamento diretto di lavori sotto i 150.000 euro', 'Struttura responsabile: UT02 - Ufficio tecnico', 'Termine di conclusione: 30 giorni'].map(t => `<div class="t-bs">• ${t}</div>`).join('') +
      `<div class="col on" style="gap:16px;margin-top:16px">${campo('Breve descrizione del procedimento', 'Affidamento di lavori di importo inferiore a 150.000 euro a un operatore scelto dal RUP, con verifica dei requisiti.', { blocco: true, multi: true, su: 'dialogo' })}` +
      `${campo('Riferimenti normativi', 'art. 50, comma 1, lett. a), D.Lgs. 36/2023', { blocco: true, su: 'dialogo' })}` +
      `${tendina('L\'ufficio competente per il provvedimento finale è diverso?', 'No, è lo stesso ufficio responsabile', { blocco: true, su: 'dialogo' })}` +
      `<div class="riga" style="gap:12px">${tendina('Silenzio assenso', '—', { su: 'dialogo', larghezza: 200 })}${tendina('Dichiarazione sostitutiva', 'No', { su: 'dialogo', larghezza: 220 })}</div>` +
      `${campo('Strumenti di tutela', 'Ricorso al TAR entro 30 giorni (art. 120 c.p.a.)', { blocco: true, su: 'dialogo' })}</div>`,
      btn('text', 'Annulla') + btn('filled', 'Salva'), { larghezza: 640, ui: 'dialogo-art35' }) });
  }
  return { html: barra + filtri + tab, sopra };
}

function paginaPerformance(st) {
  const sk = [['obiettivi', 'flag_outlined', 'Obiettivi'], ['proposte', 'rate_review_outlined', 'Proposte (1)'], ['riepilogo', 'insights', 'Riepilogo'], ['radici', 'account_tree_outlined', 'Radici'], ['piao', 'calendar_month_outlined', 'PIAO'], ['relazione', 'summarize_outlined', 'Relazione']]
    .map(([c, i, t]) => ({ chiave: c, icona: i, testo: t }));
  const barra = barraSchede(sk, st.sotto || 'obiettivi', { base: 'trasparenza/performance/', guida: false });
  const barraComp = p => `<span class="riga" style="gap:6px"><span style="width:220px;height:8px;border-radius:4px;background:var(--sc-highest);display:inline-block"><span style="display:block;height:8px;border-radius:4px;width:${p}%;background:${p >= 70 ? '#388E3C' : '#F9A825'}"></span></span>${p}%</span>`;
  const ob = [['Riduzione del 10% dei consumi termici dei presidi ospedalieri', 'Obiettivo operativo · impegno 30% · entro il 31/12/2026', 72], ['Completamento del censimento catastale delle sedi', 'Obiettivo operativo · impegno 25% · entro il 30/11/2026', 88], ['Pubblicazione tempestiva degli atti di gara in Amministrazione trasparente', 'Obiettivo trasversale · impegno 20% · entro il 31/12/2026', 64]];
  return barra + `<div class="scorre pad"><div class="riga wrap" style="gap:12px">${tendina('PIAO', 'PIAO 2026-2028', { larghezza: 260 })}${segmenti(['2026', '2027', '2028'], 0)}${tendina('Struttura', 'UT02 - Ufficio tecnico', { larghezza: 300 })}</div>` +
    `<div class="riga" style="margin:12px 0">Completamento della struttura: ${barraComp(74)}<span class="spazio"></span>${btn('outlined', 'Importa dal PIAO', { icona: 'upload_file' })}</div>` +
    ob.map(o => card(`<div class="t-tm">${esc(o[0])}</div><div class="t-bs var">${esc(o[1])}</div><div class="riga" style="margin-top:8px">Completamento: ${barraComp(o[2])}</div>` +
      `<div class="riga wrap" style="margin-top:4px">${btn('text', 'Modifica', { icona: 'edit_outlined' })}${btn('text', 'Azione', { icona: 'add' })}${btn('text', 'Misura', { icona: 'add_moderator_outlined' })}${btn('text', 'Proponi modifiche', { icona: 'rate_review_outlined' })}</div>`, { stile: 'margin-bottom:12px' })).join('') + '</div>';
}

PAGINE.trasparenza = st => {
  const scheda = st.scheda || 'verifiche_anac';
  const barra = barraSchede(schedeDi('trasparenza'), scheda, { base: 'trasparenza/' });
  const r = scheda === 'anticorruzione' ? paginaAnticorruzione(st) : scheda === 'performance' ? { html: paginaPerformance(st) } : { html: paginaVerifiche(st) };
  return { ...r, html: barra + `<div class="pagina">${r.html}</div>` };
};

// ---- Strumenti ----------------------------------------------------------------------------------
PAGINE.strumenti = st => {
  const scheda = st.scheda || 'da_pdf';
  const testa = `<div style="padding:16px 16px 0"><div class="t-tl">Strumenti</div><div style="height:4px"></div><div>Funzioni di uso quotidiano per gli uffici. I documenti restano nei sistemi dell'ente: non serve caricarli su servizi esterni.</div></div>`;
  const barra = barraSchede(schedeDi('strumenti'), scheda, { base: 'strumenti/' });
  let corpo;
  if (scheda === 'feedback') {
    corpo = barraSchede([{ chiave: 'senza', testo: 'Senza risposta' }, { chiave: 'feedback', testo: 'Feedback' }, { chiave: 'riepilogo', testo: 'Riepilogo' }], 'senza', { guida: false }) +
      `<div class="scorre pad">${card(['«orari del consultorio di Corciano» · pagina pubblica dei procedimenti · 3 volte', '«quanto costa la visura catastale» · assistente · 1 volta', '«modulo accesso agli atti di gara» · pagina pubblica dei procedimenti · 2 volte'].map(t => lt({ lead: ic('search_off'), titolo: t.split(' · ')[0], sotto: t.split(' · ').slice(1).join(' · ') })).join('<div class="divisore"></div>'), { pad: false })}</div>`;
  } else if (scheda === 'macro') {
    // Strumenti → Macro, «Procedure»: conteggi da common/macro/procedure al 26/12/2026
    const righe = [['Scrivi la tua prima macro', 'Scegli che cosa deve fare e su quale tabella: ottieni il testo già pronto da incollare nell\'editor, provare e salvare.', 8], ['Capisci perché una procedura si è fermata', 'Dal messaggio di errore alla soluzione: permessi, dati sbagliati, servizio spento, macro da correggere o esecuzione interrotta a metà.', 3]];
    const voci = [['Patrimonio', 54], ['Contratti', 68], ['Atti', 40], ['Manutenzione', 227], ['Energia', 102], ['Trasparenza', 59]];
    corpo = barraSchede([{ chiave: 'mie', testo: 'Le mie macro' }, { chiave: 'procedure', testo: 'Procedure' }, { chiave: 'esecuzioni', testo: 'Esecuzioni' }], 'procedure', { guida: false, ui: 'barra-macro' }) +
      `<div class="scorre pad" data-ui="elenco-macro"><div class="ca-cerca">${ic('search', 's18')}<span>Cerca</span></div>` +
      voci.map(([v, n]) => lt({ titolo: v, sotto: `${n} procedure`, trail: ic('expand_more') })).join('') +
      lt({ titolo: 'Strumenti', sotto: '17 procedure', trail: ic('expand_less') }) + righe.map(tesseraProcedura).join('') + '</div>';
  } else {
    corpo = '<div class="scorre pad">' + sezione('Converti un PDF', `<div>Il PDF diventa un documento da modificare con Word o LibreOffice: testo, titoli, elenchi, tabelle e immagini; le scansioni si leggono con il riconoscimento del testo.</div>` +
      `<div class="t-bs var" style="margin-top:4px">Va bene anche un PDF firmato (.p7m), fino a 50 MB. Le conversioni restano disponibili per un giorno.</div>` +
      `<div class="t-ts" style="margin-top:16px">Formato del documento</div><div style="height:6px"></div>${segmenti(['Word (.docx)', 'OpenDocument (.odt)'], 0)}<div style="height:16px"></div>${btn('filled', 'Scegli il PDF e converti', { icona: 'upload_file', ui: 'scegli-pdf' })}`) +
      sezione('Conversioni dell\'ultimo giorno', [['Capitolato speciale coperture Pad B.pdf', 'Word (.docx) · Pronto · 58 pagine · 19/12/2026 09:12', 'Pronto'], ['Verbale sopralluogo 12-12.pdf', 'OpenDocument (.odt) · Conversione in corso', 'In corso']]
        .map(([a, b, c]) => lt({ lead: ic('picture_as_pdf_outlined'), titolo: a, sotto: b, trail: c === 'Pronto' ? btn('tonal', 'Scarica', { icona: 'download' }) + iconBtn('delete_outline', 'Elimina') : '<svg width="24" height="24" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9" fill="none" stroke="var(--primary)" stroke-width="3" stroke-dasharray="40 20"/></svg>' })).join('')) + '</div>';
  }
  return { html: `<div class="pagina">${testa}${barra}<div class="col" style="flex:1;min-height:0">${corpo}</div></div>` };
};
