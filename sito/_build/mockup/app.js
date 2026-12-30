// Guscio del mockup di AURA (HomeShell): menu laterale, barra della voce, area dei contenuti; navigazione via hash
// index.html#<voce>/<scheda>/<sottoscheda>?stato=<nome>&altro=valore
'use strict';
window.PAGINE = window.PAGINE || {};

const VOCI = [
  { chiave: 'home', etichetta: 'AURA-Home', icona: 'home_outlined' },
  { chiave: 'patrimonio', etichetta: 'Patrimonio', icona: 'location_city_outlined' },
  { chiave: 'affitti', etichetta: 'Affitti', icona: 'real_estate_agent_outlined' },
  { chiave: 'bim', etichetta: 'BIM', icona: 'view_in_ar_outlined' },
  { chiave: 'contratti', etichetta: 'Contratti', icona: 'handshake_outlined' },
  { chiave: 'atti', etichetta: 'Atti', icona: 'description_outlined' },
  { chiave: 'manutenzione', etichetta: 'Manutenzione', icona: 'engineering_outlined' },
  { chiave: 'energia', etichetta: 'Energia', icona: 'bolt_outlined' },
  { chiave: 'archivi', etichetta: 'Archivi', icona: 'folder_copy_outlined', segno: true },
  { chiave: 'trasparenza', etichetta: 'Trasparenza', icona: 'visibility_outlined' },
  { chiave: 'strumenti', etichetta: 'Strumenti', icona: 'build_outlined' },
  { chiave: 'amministrazione', etichetta: 'Amministrazione', icona: 'admin_panel_settings_outlined' },
];

/** Le schede di primo livello di ogni voce (chiavi come in stato/voci_menu.dart, dopo il punto). */
const SCHEDE = {
  patrimonio: [['mappa', 'map_outlined', 'Mappa'], ['sedi', 'apartment_outlined', 'Sedi'], ['identifica', 'edit_location_alt_outlined', 'Identifica'],
    ['ambiti', 'share_location_outlined', 'Ambiti'], ['comuni', 'location_city_outlined', 'Comuni'], ['padiglioni', 'domain_outlined', 'Padiglioni'],
    ['catasto', 'grid_on_outlined', 'Catasto'], ['visure', 'description_outlined', 'Visure'], ['rendicontazioni', 'request_quote_outlined', 'Rendicontazioni', 'nc']],
  affitti: [['quadro', 'dashboard_outlined', 'Quadro'], ['attive', 'key_outlined', 'Locazioni attive'], ['passive', 'meeting_room_outlined', 'Locazioni passive'], ['condomini', 'apartment_outlined', 'Spese condominiali'], ['reddito', 'real_estate_agent_outlined', 'Immobili da reddito'],
    ['aste', 'gavel_outlined', 'Aste'], ['scadenze', 'event_outlined', 'Scadenze'], ['indagini', 'manage_search_outlined', 'Indagini'], ['documenti', 'description_outlined', 'Documenti'], ['indici', 'percent_outlined', 'Indici']],
  bim: [['sedi', 'apartment_outlined', 'Sedi'], ['modelli', 'view_in_ar_outlined', 'Modelli'], ['visualizzatore', '3d_rotation', 'Visualizzatore'], ['esplora', 'manage_search', 'Esplora'], ['tavole', 'architecture', 'Tavole'],
    ['verifica', 'rule_outlined', 'Verifica progetto'], ['cantiere', 'construction_outlined', 'Cantiere e BCF'], ['acdat', 'hub_outlined', 'ACDat'], ['configurazione', 'settings_outlined', 'Configurazione']],
  contratti: [['contratti', 'handshake_outlined', 'Contratti'], ['proposte', 'edit_note_outlined', 'Nuovi affidamenti'], ['tipi', 'category_outlined', 'Tipi di contratto'], ['codici', 'gavel_outlined', 'Codici'],
    ['tipi_ruolo', 'badge_outlined', 'Tipi di ruolo'], ['classificazioni', 'label_outline', 'Classificazioni'], ['categorie', 'view_list_outlined', 'Categorie'],
    ['operatori', 'business_outlined', 'Operatori'], ['assistenti', 'supervisor_account_outlined', 'Assistenti']],
  atti: [['miei_atti', 'edit_document', 'I miei atti'], ['assistente', 'chat_outlined', 'Assistente'], ['fasi', 'account_tree_outlined', 'Fasi'],
    ['libreria', 'menu_book', 'Libreria normativa'], ['controllo', 'fact_check', 'Controllo atti'], ['modelli', 'architecture', 'Modelli e checklist']],
  archivi: [['pacchetti', 'inventory_2_outlined', 'Pacchetti'], ['censimento_mef', 'domain_add_outlined', 'Censimento MEF'], ['popola', 'cloud_sync_outlined', 'Popola da banche dati'],
    ['aggiornamenti', 'sync', 'Aggiornamenti'], ['monitor_convenzioni', 'travel_explore', 'Monitor convenzioni'], ['server_mcp', 'hub_outlined', 'Server MCP'],
    ['argomenti', 'topic_outlined', 'Argomenti'], ['ricerca_web', 'manage_search', 'Ricerca web', 'nc'], ['webhook', 'webhook_outlined', 'Webhook'], ['percorsi', 'folder_open_outlined', 'Percorsi']],
  trasparenza: [['verifiche_anac', 'verified_outlined', 'Verifiche ANAC'], ['anticorruzione', 'shield_outlined', 'Anticorruzione'], ['performance', 'flag_outlined', 'Performance']],
  strumenti: [['da_pdf', 'picture_as_pdf_outlined', 'Da PDF a documento modificabile'], ['feedback', 'manage_search', 'Ricerche e feedback'], ['macro', 'playlist_play', 'Macro']],
  amministrazione: [['profilo', 'badge_outlined', 'Profilo dell\'ente'], ['accesso', 'login', 'Accesso'], ['strutture', 'account_tree_outlined', 'Strutture organizzative'],
    ['gruppi', 'groups_outlined', 'Gruppi'], ['utenti', 'people_outline', 'Utenti'], ['rup', 'badge', 'RUP'], ['percorsi', 'folder_open_outlined', 'Percorsi'], ['rag', 'hub_outlined', 'Collegamento al RAG'],
    ['posta', 'outgoing_mail', 'Posta in uscita'], ['stato_servizi', 'monitor_heart_outlined', 'Stato dei servizi'], ['riservatezza', 'shield_outlined', 'Riservatezza'],
    ['registro_ia', 'fact_check_outlined', 'Registro IA'], ['dati_atti', 'apartment', 'Dati per gli atti'], ['pacchetti', 'inventory_2_outlined', 'Pacchetti']],
};
Object.assign(window.SUGGERIMENTI, {
  'Nuovi affidamenti': 'Il modulo RUP: il RUP prepara gli affidamenti diretti e li invia all\'ufficio amministrativo, che conferma il titolo, imposta CPV e CCNL e crea il contratto',
  'CIG e CUP': 'I CIG e i CUP del contratto (uno principale ciascuno), con il controllo dei codici',
  'Identifica': 'Particelle catastali delle sedi scelte e corrette sulla mappa',
  'Assistenti': 'Assistenti al RUP: collaboratori che seguono i contratti con il RUP',
  'Ordini di lavoro': 'Ordini di lavoro emessi nel contratto: progetto, avvio, importo, ordinato e residuo',
  'Cronologia': 'Eventi del contratto con la loro fonte (atti, documenti, modifiche)',
  'Documenti': 'Cerca nel testo dei file della cartella del contratto',
  'Stato dei servizi': 'Servizi da cui dipende AURA: che cosa funziona e che cosa fare se manca',
  'Riservatezza': 'Controllo delle uscite verso modelli e servizi esterni, pseudonimizzazione e registro',
  'Registro IA': 'Registro delle attività con l\'intelligenza artificiale (solo metadati)',
  'BIM': 'Modelli IFC delle sedi: visualizzatore, ricerche, verifiche, segnalazioni BCF e giornale dei lavori',
  'Manutenzione': 'Edifici con la mappa 2D e 3D', 'Energia': 'Edifici con la mappa 2D e 3D',
});
const schedeDi = voce => (SCHEDE[voce] || []).map(([chiave, icona, testo, stato]) => ({ chiave, icona, testo, stato }));

/** Stato corrente letto dall'hash. */
function leggiHash() {
  const h = decodeURIComponent(location.hash.replace(/^#/, ''));
  const [percorso, query = ''] = h.split('?');
  const parti = percorso.split('/').filter(Boolean);
  const p = Object.fromEntries(new URLSearchParams(query));
  return { voce: parti[0] || 'home', scheda: parti[1], sotto: parti[2], altro: parti.slice(3), p };
}

function menuLaterale(voce, icone) {
  const voci = VOCI.map(v => {
    const sel = v.chiave === voce;
    return `<a class="voce-rail ${sel ? 'sel' : ''} ${v.stato || ''}" href="#${v.chiave}" data-ui="voce-${v.chiave}" data-tip="${esc(v.segno ? `${v.etichetta}: alcune schede non sono ancora configurate` : v.etichetta)}">` +
      `<span class="pillola">${ic(v.icona)}${v.segno ? '<span class="segno-nc"></span>' : ''}</span><span class="etichetta">${esc(v.etichetta)}</span></a>`;
  }).join('');
  return `<nav class="rail ${icone ? 'icone' : ''}" data-ui="menu-laterale"><div class="rail-voci">${voci}</div>` +
    `<div class="rail-utente"><span class="avatar-btn" data-ui="menu-utente" data-tip="${esc(D.utente.nome)}"><span class="avatar">${D.utente.iniziale}</span></span></div></nav>`;
}

function menuUtente() {
  const u = D.utente;
  return { ancora: 'menu-utente', lato: 'sopra-destra', html: menu([
    { testo: `${u.nome}\n${u.ruoli.join(', ')}\n${D.ente.nome}\n${u.ufficio}`, info: true },
    { testo: 'Il mio profilo' }, { testo: 'Avvisi normativi' }, { testo: 'Chiavi per strumenti MCP' }, { testo: 'Richieste da approvare', ui: 'voce-richieste-mcp' },
    { testo: 'Assistenza' }, { testo: 'Secondo fattore', ui: 'voce-secondo-fattore' }, { testo: 'Informazioni e licenza' }, { testo: 'Esci' },
  ], {}, { ui: 'menu-utente-aperto', larghezza: 300 }) };
}

/** Finestra della guida (apriGuida): titolo nella barra blu, paragrafi; trascinabile. */
function finestraGuida(titolo, paragrafi) {
  return `<div class="finestra-guida" data-ui="finestra-guida" style="left:25%;top:25%;width:50%;height:50%">` +
    `<div class="fg-tit">${ic('help_outline')}<div class="t-tm" style="flex:1">${esc(titolo)}</div>${iconBtn('close', 'Chiudi la guida')}</div>` +
    `<div class="fg-corpo">${paragrafi.map(p => `<p>${esc(p)}</p>`).join('')}</div></div>`;
}

function render() {
  const st = leggiHash();
  const app = document.getElementById('app');
  const sopra = document.getElementById('sopra');
  sopra.innerHTML = '';
  if (st.voce === 'login' || st.voce === 'secondo_fattore') {
    app.innerHTML = PAGINE[st.voce](st);
    dopoRender(st, []);
    return;
  }
  const voce = VOCI.find(v => v.chiave === st.voce) || VOCI[0];
  const W = window.innerWidth;
  const fn = PAGINE[voce.chiave];
  const ris = fn ? fn(st) : { html: '<div class="pad">Pagina non disponibile nel mockup</div>' };
  const r = typeof ris === 'string' ? { html: ris } : ris;
  const contenuto = `<div class="contenuto" data-ui="contenuto">${r.html}</div>`;
  if (W < 600) {
    app.innerHTML = `<div class="centrale"><div class="appbar">${iconBtn('menu', 'Apri il menu di navigazione', { ui: 'hamburger' })}<div class="titolo">${esc(voce.etichetta)}</div>` +
      `<span class="avatar-btn" data-ui="menu-utente"><span class="avatar">${D.utente.iniziale}</span></span></div>${contenuto}</div>`;
  } else {
    app.innerHTML = menuLaterale(voce.chiave, W < 900) + '<div class="vdiv"></div>' +
      `<div class="centrale"><div class="barra-voce" data-ui="barra-voce">${ic(voce.icona)}<span class="t-tm">${esc(voce.etichetta)}</span><span class="ente">${esc(D.ente.nome)}</span></div>` +
      `<div class="hdiv"></div>${contenuto}</div>`;
  }
  document.querySelector('.voce-rail.sel')?.scrollIntoView({ block: 'nearest' }); // con le finestre basse il menu scorre
  const strati = [...(r.sopra || [])];
  if (st.p.stato === 'menu_utente' || st.p.menu === 'utente') strati.push(menuUtente());
  if (st.p.stato === 'cassetto') strati.push({ html: cassetto(voce.chiave) });
  if (st.p.modo === 'guida' || st.p.stato === 'modo_guida') strati.push({ html: '<div class="velo-guida" data-ui="velo-guida"><div class="pill">Guida: fai clic su una voce o su un controllo · Esc annulla · Invio: guida della sezione</div></div>' });
  if (st.p.guida) {
    const g = window.GUIDE[st.p.guida] || r.guida;
    if (g) strati.push({ html: finestraGuida(g[0], g[1]) });
  }
  if (st.p.proc) { // pulsante «Procedure» fra Guida e Chat AI; ?proc=elenco o conferma apre il riquadro, ?proc=1 solo il pulsante
    const chat = document.querySelector('[data-ui="pulsante-chat-ai"]');
    chat?.insertAdjacentHTML('beforebegin', `<div class="guida-btn proc-btn" data-ui="pulsante-procedure" data-tip="Procedure: le attività di questa pagina guidate passo per passo">${ic('playlist_play')}<span>Procedure</span></div>`);
    if (st.p.proc !== '1') {
      const btn = document.querySelector('[data-ui="pulsante-procedure"]');
      btn?.classList.add('attivo');
      strati.push({ html: riquadroProcedure(st.p.proc, btn ? btn.getBoundingClientRect().bottom : 44) });
    }
  }
  if (st.p.chat) {
    const btn = document.querySelector('[data-ui="pulsante-chat-ai"]');
    btn?.classList.add('attivo');
    strati.push({ html: chatAi(btn ? btn.getBoundingClientRect().bottom : 44) });
  }
  dopoRender(st, strati);
}

/** Una procedura dell'elenco (TesseraProcedura): titolo, descrizione, durata e segni. */
function tesseraProcedura([titolo, descr, min, ...segni]) {
  const segno = s => `<span class="pr-segno ${s === 'chiede conferma' ? 'err' : ''}">${ic({ 'chiede conferma': 'warning_amber', 'sola lettura': 'visibility_outlined' }[s] || 'schedule')}${esc(s)}</span>`;
  return `<div class="pr-tessera"><div style="flex:1;min-width:0"><div class="t-ts">${esc(titolo)}</div><div class="t-bs">${esc(descr)}</div><div class="pr-segni">${[`${min} min`, ...segni].map(segno).join('')}</div></div>` +
    `<div class="pr-avvia">${ic('play_arrow')}</div></div>`;
}

/** Riquadro «Procedure» (?proc=elenco: le procedure di Patrimonio → Sedi; ?proc=conferma: una in corso, ferma sulla conferma in rosso). */
function riquadroProcedure(quale, alto) {
  const testa = (titolo, indietro) => `<div class="ca-tit">${indietro ? iconBtn('arrow_back', 'Torna all\'elenco') : ic('playlist_play')}<div class="t-tm" style="flex:1">${esc(titolo)}</div>${iconBtn('close', 'Chiudi le procedure')}</div>`;
  let corpo;
  if (quale === 'conferma') {
    const riga = (icona, testo, cls = '') => `<div class="pr-riga ${cls}">${ic(icona)}<div>${testo}</div></div>`;
    corpo = testa('Cancella subito i documenti convertiti', true) + '<div class="pr-avanza"><div style="width:60%"></div></div><div class="ca-corpo">' +
      riga('check', 'Conversioni dell\'ultimo giorno', 'ok') + riga('reply', 'Conversioni da cancellare: <strong>2 scelte</strong>') +
      `<div class="pr-richiesta" data-ui="procedura-conferma"><div class="riga" style="gap:8px;align-items:flex-start"><span class="err">${ic('warning_amber')}</span><div><div class="t-ts err" style="font-weight:700">Controlla prima di continuare</div>` +
      `<div class="t-bl">Elimina la conversione e i suoi file: 2 operazioni (DELETE). L\'eliminazione può essere definitiva.</div></div></div><div class="pr-dettagli"><div>• lavoro_id: 3f2a81c4-…</div><div>• lavoro_id: b07e95d2-…</div></div>` +
      `<div class="riga" style="gap:8px;justify-content:flex-end;margin-top:12px">${btn('outlined', 'Annulla')}${btn('filled', 'Sì, esegui', { cls: 'pericolo', ui: 'si-esegui' })}</div></div></div>`;
  } else {
    corpo = testa('Procedure') + `<div style="padding:12px 12px 4px"><div class="ca-campo" style="padding:0"><div class="cc">Cerca fra tutte le procedure</div></div></div><div class="ca-corpo" style="padding-top:4px"><div class="pr-sezione">In questa pagina: Sedi</div>` + [
      ['Registra una sede nuova', 'Chiede l\'ambito, il codice e i dati principali, controlla che il codice sia libero e crea la sede.', 3, 'chiede conferma'],
      ['Controlla che cosa manca alle sedi', 'Elenca le sedi attive senza indirizzo, comune, coordinate o superficie, da completare nella scheda.', 1, 'sola lettura'],
      ['Riepilogo di una sede', 'Dati principali, padiglioni e unità catastali di una sede, da leggere o scaricare.', 1, 'sola lettura'],
      ['Registra una sede nuova in costruzione', 'Crea la sede e la segna in costruzione: si usa subito in tutte le pagine di AURA, ma resta fuori dalle rendicontazioni finché non chiudi il cantiere.', 4, 'chiede conferma'],
      ['Chiudi il cantiere e metti la sede nelle rendicontazioni', 'Controlla che cosa manca alla sede, fa completare i dati e toglie il segno «In costruzione».', 5, 'chiede conferma'],
    ].map(tesseraProcedura).join('') + '</div>';
  }
  return `<div class="chat-ai" data-ui="riquadro-procedure" style="top:${alto}px">${corpo}</div>`;
}

/** Riquadro della Chat AI (?chat=1) con una domanda e la risposta: dati inventati. */
function chatAi(alto) {
  const righe = [['1 – Nord', 41], ['2 – Centro', 36], ['3 – Sud', 27]];
  return `<div class="chat-ai" data-ui="chat-ai" style="top:${alto}px"><div class="ca-tit">${ICONA_CHAT_AI}<div class="t-tm" style="flex:1">Chat AI</div>${iconBtn('add_comment_outlined', 'Nuova conversazione')}${iconBtn('close', 'Chiudi la Chat AI')}</div>` +
    `<div class="ca-corpo"><div class="ca-io">Quante sedi ci sono in ogni ambito, senza quelle dismesse?</div>` +
    `<div class="ca-ai">Le sedi non dismesse sono <strong>104</strong>.<table><tr><th>Ambito</th><th>Sedi</th></tr>${righe.map(r => `<tr><td>${esc(r[0])}</td><td>${r[1]}</td></tr>`).join('')}</table>` +
    `<div class="ca-dati">Dati letti<br><span class="ca-chip" data-ui="chat-ai-dato">Sedi · 104</span></div></div></div>` +
    `<div class="ca-campo"><div class="cc">Scrivi una domanda</div><div class="ca-invia">${ic('send')}</div></div>` +
    `<div class="ca-nota">Risposte di un'intelligenza artificiale: controlla i dati prima di usarli.</div></div>`;
}

function cassetto(voce) {
  return `<div class="velo" style="justify-content:flex-start;align-items:stretch" data-ui="cassetto"><div style="width:304px;background:var(--sc-low);border-radius:0 16px 16px 0;padding:0 12px">` +
    `<div class="t-tm" style="padding:16px 16px 8px">${esc(D.ente.nome)}</div><div class="divisore"></div>` +
    VOCI.map(v => `<div class="lt denso ${v.chiave === voce ? 'sel' : ''}" style="border-radius:28px;${v.chiave === voce ? 'background:var(--secondary-container)' : ''}"><div class="lead">${ic(v.icona)}</div><div class="corpo"><div class="tt">${esc(v.etichetta)}</div></div></div>`).join('') +
    '</div></div>';
}

/** Dopo il disegno: barre delle schede che non ci stanno (solo icone), strati (menu, dialoghi), suggerimenti, evidenziazioni. */
function dopoRender(st, strati) {
  for (const b of document.querySelectorAll('.barra-schede')) {
    const schede = b.querySelector('.schede');
    const guida = b.querySelector('.guida-btn');
    if (schede && schede.scrollWidth + (guida ? guida.offsetWidth : 0) > b.clientWidth + 1) {
      b.classList.add('icone');
      if (guida) { guida.querySelector('span').style.display = 'none'; }
    }
  }
  for (const r of document.querySelectorAll('.remoto')) {
    const i = r.querySelector('.remoto-interno');
    if (i) i.style.transform = `scale(${r.clientWidth / 1280})`;
  }
  const sopra = document.getElementById('sopra');
  for (const s of strati) {
    const div = document.createElement('div');
    div.innerHTML = s.html;
    const el = div.firstElementChild;
    sopra.appendChild(el);
    if (s.ancora) posiziona(el, s.ancora, s.lato);
  }
  if (st.p.tip) mostraSuggerimento(document.querySelector(`[data-ui="${st.p.tip}"]`), true);
  if (st.p.messaggio) { const d = document.createElement('div'); d.innerHTML = snack(st.p.messaggio); sopra.appendChild(d.firstElementChild); }
  document.body.dataset.pronto = '1';
}

function posiziona(el, ancora, lato = 'sotto') {
  const a = document.querySelector(`[data-ui="${ancora}"]`);
  if (!a) return;
  const r = a.getBoundingClientRect();
  el.style.position = 'absolute';
  if (lato === 'sopra-destra') { el.style.left = `${r.right - 8}px`; el.style.bottom = `${window.innerHeight - r.bottom + 4}px`; el.style.top = 'auto'; }
  else if (lato === 'sotto-destra') { el.style.right = `${window.innerWidth - r.right}px`; el.style.top = `${r.bottom + 2}px`; el.style.left = 'auto'; }
  else if (lato === 'sopra') { el.style.left = `${r.left}px`; el.style.bottom = `${window.innerHeight - r.top + 2}px`; el.style.top = 'auto'; }
  else { el.style.left = `${r.left}px`; el.style.top = `${r.bottom + 2}px`; if (!el.style.width) el.style.minWidth = `${r.width}px`; }
}

// suggerimenti (Tooltip, 0,2 s)
let timerSugg = null;
function mostraSuggerimento(el, fisso) {
  document.querySelectorAll('.suggerimento').forEach(x => x.remove());
  if (!el || !el.dataset.tip) return;
  const t = document.createElement('div');
  t.className = 'suggerimento';
  t.dataset.ui = 'suggerimento';
  t.textContent = el.dataset.tip;
  document.getElementById('sopra').appendChild(t);
  const r = el.getBoundingClientRect();
  let x = r.left + r.width / 2 - t.offsetWidth / 2;
  x = Math.max(8, Math.min(window.innerWidth - t.offsetWidth - 8, x));
  let y = r.bottom + 8;
  if (y + t.offsetHeight > window.innerHeight - 8) y = r.top - t.offsetHeight - 8;
  t.style.left = `${x}px`; t.style.top = `${y}px`;
  if (fisso) t.dataset.fisso = '1';
}
document.addEventListener('mouseover', e => {
  const el = e.target.closest('[data-tip]');
  clearTimeout(timerSugg);
  if (!el) { document.querySelectorAll('.suggerimento:not([data-fisso])').forEach(x => x.remove()); return; }
  timerSugg = setTimeout(() => mostraSuggerimento(el), 200);
});

// clic: gli elementi con data-vai cambiano hash; menu utente e altri aperti dal parametro
document.addEventListener('click', e => {
  const v = e.target.closest('[data-vai]');
  if (v) { location.hash = v.dataset.vai; return; }
  const a = e.target.closest('[data-apri]');
  if (a) {
    const st = leggiHash();
    const q = new URLSearchParams(st.p); q.set('stato', a.dataset.apri);
    location.hash = location.hash.split('?')[0] + '?' + q.toString();
    return;
  }
  if (e.target.closest('[data-ui="menu-utente"]')) {
    const st = leggiHash(); const q = new URLSearchParams(st.p); q.set('stato', 'menu_utente');
    location.hash = location.hash.split('?')[0] + '?' + q.toString();
    return;
  }
  if (e.target.closest('[data-ui="pulsante-guida"]')) {
    const st = leggiHash(); const q = new URLSearchParams(st.p); q.set('modo', 'guida');
    location.hash = location.hash.split('?')[0] + '?' + q.toString();
    return;
  }
  if (e.target.closest('.velo, .velo-guida') && !e.target.closest('.dialogo')) {
    location.hash = location.hash.split('?')[0];
  }
});
window.addEventListener('hashchange', render);
window.addEventListener('resize', render);
document.addEventListener('DOMContentLoaded', render);
