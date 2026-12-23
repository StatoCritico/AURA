// Atti: I miei atti (con Nuovo atto ed editor della bozza), Fasi, Libreria normativa, Controllo atti, Modelli e checklist,
// Assistente (chat con argomenti dello specialistico, citazioni verificate, documenti caricati).
'use strict';

function paginaMieiAtti(st) {
  const filtri = `<div class="riga" style="gap:12px">${campo('', '', { hint: 'Cerca per oggetto', prefisso: 'search', stile: 'flex:3', ui: 'cerca-atti' })}` +
    `${tendina('RUP', 'I miei contratti (Ing. Marco Ferretti)', { prefisso: 'badge_outlined', stile: 'flex:2' })}${tendina('Contratto', st.p.contratto ? `${st.p.contratto} – ${D.contratto(st.p.contratto).titolo}` : 'Tutti gli atti', { prefisso: 'handshake_outlined', stile: 'flex:2', ui: 'filtro-contratto' })}${iconBtn('refresh', 'Aggiorna')}</div>`;
  const elenco = D.atti.map(a => `<div class="lt tre" style="padding-left:16px"><div class="lead">${ic(a[6] ? 'description_outlined' : 'insert_drive_file_outlined')}</div><div class="corpo"><div class="tt">${esc(a[0])}</div>` +
    `<div class="st">${esc([a[1], a[2] ? 'fase ' + a[2] : '', a[6] ? '' : ''].filter(Boolean).join(' · '))}\n${esc(`${a[3]} · ${a[4]} · modificata ${a[5]}`)}</div></div><div class="trail">${iconBtn('delete_outline', 'Elimina')}</div></div><div class="divisore"></div>`).join('');
  const sopra = [];
  if (st.p.stato === 'nuovo') {
    const c = D.contratto(st.p.contratto || '26L03');
    sopra.push({ html: dialogo('Nuovo atto', `<div class="on">${segmenti([['Per un contratto', 'handshake_outlined'], ['Atto libero', 'folder_open']], 0, { ui: 'tipo-atto' })}<div style="height:16px"></div>` +
      tendina('Contratto', `${c.codice} – ${c.titolo}`, { blocco: true, su: 'dialogo', ui: 'scelta-contratto' }) + '<div style="height:16px"></div>' +
      tendina('Fase', 'Affidamento › 23 Aggiudicazione', { blocco: true, su: 'dialogo', ui: 'scelta-fase', helper: 'Predefinita del modello: si può cambiare' }) + '<div style="height:28px"></div>' +
      campo('Modello', 'Determina di affidamento diretto (art. 50 D.Lgs. 36/2023)', { blocco: true, su: 'dialogo', ui: 'scelta-modello', prefisso: 'search', suffisso: 'close' }) +
      `<div class="riga" style="margin-top:4px;margin-bottom:12px">${check(false)}<span>Cerca anche fra i modelli per altri tipi di contratto</span></div>` +
      tendina('Codice dei contratti pubblici', 'CC03 – D.Lgs. 36/2023 con il correttivo (D.Lgs. 209/2024)', { blocco: true, su: 'dialogo', helper: 'Predefinito: vigente alla data dell\'atto' }) +
      (st.p.odl ? '<div style="height:16px"></div>' + tendina('Ordine di lavoro', `${c.codice} OdL 01 – Rifacimento del manto del lato nord`, { blocco: true, su: 'dialogo', ui: 'scelta-odl', helper: 'Facoltativo: SAL e certificati prendono la numerazione dell\'OdL' }) : '') +
      `<div style="height:8px"></div>${lt({ lead: ic('folder'), titolo: `${c.cartella}\\23_Aggiudicazione`, stile: 'padding:0' })}</div>`,
      btn('text', 'Annulla') + btn('filled', 'Crea', { ui: 'crea' }), { larghezza: 968, ui: 'dialogo-nuovo-atto' }) });
  }
  return { html: `<div class="pagina"><div class="pad" style="padding-bottom:12px">${filtri}</div><div class="scorre" style="padding:0 16px 80px" data-ui="elenco-atti">${elenco}</div>` +
    `<button class="fab" data-ui="nuovo-atto" data-apri="nuovo">${ic('add')}<span>Nuovo atto</span></button></div>`, sopra };
}

function editorAtto(st) {
  const c = D.contratto('26L03');
  const op = D.operatori[0];
  const d = (t, cls = '') => `<span class="dato ${cls}">${t}</span>`;
  const passo = (t, n) => `<div style="padding-top:${n === 0 ? 16 : 32}px;padding-bottom:12px"><div class="t-tm" style="color:var(--primary)">${t}</div><div style="height:1px;background:rgba(53,97,142,.4);margin-top:4px"></div></div>`;
  const dom = (t, si) => `<div class="riga" style="justify-content:space-between;padding:6px 0"><span style="flex:1">${t}</span>${segmenti(['Sì', 'No'], si ? 0 : 1)}${iconBtn('help_outline', 'Spiegazione', { piccola: true })}</div>`;
  const compila = `<div class="scorre" style="padding:0 16px 24px">` + passo('Domande iniziali', 0) +
    `<div class="t-bs var" style="margin-bottom:8px">Le risposte decidono quali capoversi entrano nell'atto e quali dati ti vengono chiesti.</div>` +
    dom('L\'affidamento è sotto i 40.000 euro?', false) + dom('Il RUP ha reso la dichiarazione sul conflitto di interessi?', true) + dom('C\'è la verifica dei requisiti dell\'operatore?', true) + dom('Serve la garanzia definitiva?', false) +
    passo('Fase 1 · Intestazione e oggetto', 1) +
    `<div class="col" style="gap:14px">${campo('Oggetto dell\'atto', 'Affidamento diretto dei lavori di rifacimento delle coperture del Padiglione B dell\'Ospedale Centrale', { blocco: true, multi: true })}` +
    `${campo('Numero della determina a contrarre', '412', { blocco: true })}${campo('Data della determina a contrarre', '18/03/2026', { blocco: true, suffisso: 'calendar_today_outlined' })}</div>` +
    passo('Fase 2 · Premesse', 2) +
    `<div class="col" style="gap:14px">${campo('Operatore economico', `${op.denominazione} (P. IVA ${op.piva})`, { blocco: true, fuoco: true, suffisso: 'search', ui: 'campo-operatore' })}` +
    `${campo('Importo dell\'affidamento (IVA esclusa)', '138.500,00 €', { blocco: true })}${campo('Preventivo prot. n.', '', { blocco: true, hint: 'es. 2026/0012345' })}` +
    `${btn('outlined', 'Aggiungi riferimenti dalla libreria normativa', { icona: 'add' })}</div></div>`;
  const atto = `<div class="col" style="flex:1;min-height:0"><div style="padding:8px 16px"><div class="riga wrap" style="gap:8px" data-ui="comandi-atto">` +
    btn('tonal', 'Controllo rapido', { icona: 'rule' }) + btn('filled', 'Verifica con checklist', { icona: 'fact_check', ui: 'verifica-checklist' }) +
    `<span class="btn outlined" style="color:var(--on-surface);padding:0 12px 0 16px" data-tip="Scarica il documento" data-ui="scarica-atto">${ic('download')}<span>Scarica</span>${ic('arrow_drop_down')}</span>` +
    btn('outlined', 'Versioni', { icona: 'history' }) + '<span class="t-bs">Salvato alle 10:42</span></div>' +
    (st.p.esiti ? card(`<div class="riga">${ic('expand_less')}<span class="t-ts" style="flex:1">Esiti dei controlli</span></div>` +
      `<div class="t-bm" style="padding:8px 4px"><div class="riga">${ic('check_circle', 's18', 'color:#388E3C')}Riferimenti normativi: 7 verificati su Normattiva, tutti vigenti</div><div class="riga">${ic('check_circle', 's18', 'color:#388E3C')}Checklist «Affidamento diretto lavori»: 14 punti superati</div><div class="riga">${ic('error_outline', 's18', 'color:#FF8F00')}Punto 9: indicare gli estremi del DURC (data e protocollo)</div></div>`, { stile: 'margin-top:8px;padding:8px 12px' }) : '') + '</div>' +
    `<div class="scorre" style="padding:8px 16px 24px;background:var(--sc)"><div class="foglio" data-ui="foglio-atto">` +
    `<div style="text-align:center;font-weight:700">AZIENDA USL DI ESEMPIO</div><div style="text-align:center">Ufficio tecnico – Patrimonio e manutenzioni</div><div style="text-align:center;margin-top:12px;font-weight:700">DETERMINA DIRIGENZIALE</div>` +
    `<div style="margin:16px 0;display:flex"><b style="margin-right:6px">Oggetto:</b><b>${d('Affidamento diretto dei lavori di rifacimento delle coperture del Padiglione B dell\'Ospedale Centrale')} – CIG ${d(c.cig)} – CUP ${d(c.cup)}</b></div>` +
    `<div style="text-align:center;font-weight:700;letter-spacing:2px;margin:12px 0">IL DIRIGENTE</div>` +
    `<p>Richiamata la propria determina a contrarre n. ${d('412')} del ${d('18/03/2026')}, con la quale è stato avviato il procedimento per l'affidamento diretto dei lavori in oggetto ai sensi dell'art. 50, comma 1, lettera a), del D.Lgs. 36/2023;</p>` +
    `<p>Dato atto che il RUP, ${d('Ing. Marco Ferretti')}, ha reso la dichiarazione sull'assenza di conflitto di interessi ai sensi dell'art. 16 del D.Lgs. 36/2023;</p>` +
    `<p>Visto il preventivo dell'operatore economico ${d(op.denominazione, 'attivo')}, con sede in ${d(op.localita, 'attivo')}, P. IVA ${d(op.piva, 'attivo')}, per l'importo di euro ${d('138.500,00')} oltre IVA, ritenuto congruo;</p>` +
    `<p>Verificato il possesso dei requisiti dell'operatore e acquisito il DURC prot. n. ${d('[[durc_protocollo]]', 'manca')};</p>` +
    `<div style="text-align:center;font-weight:700;letter-spacing:2px;margin:12px 0">DETERMINA</div><p>1. di affidare a ${d(op.denominazione)} i lavori di rifacimento delle coperture del Padiglione B per l'importo di euro ${d('138.500,00')} oltre IVA;</p></div></div></div>`;
  return `<div class="pagina"><div class="appbar" style="background:var(--surface);border-bottom:0" data-ui="barra-editor">${iconBtn('arrow_back', 'Indietro')}<div style="margin-left:8px"><div class="t-tl">Determina dirigenziale</div><div class="t-bs">Determina di affidamento diretto (art. 50 D.Lgs. 36/2023)</div></div></div>` +
    `<div class="riga" style="flex:1;min-height:0;align-items:stretch;gap:0"><div class="col" style="width:42%;min-height:0" data-ui="pannello-compila">${compila}</div>` +
    `<div style="width:9px;display:flex;align-items:center;justify-content:center;position:relative"><div class="vdiv" style="position:absolute;top:0;bottom:0"></div><div style="width:5px;height:48px;border-radius:3px;background:var(--outline);position:relative"></div></div>` +
    `<div class="col" style="flex:1;min-height:0" data-ui="pannello-atto">${atto}</div></div></div>`;
}

function paginaFasi() {
  const gruppi = [[0, 29, 'Affidamento', 'gavel_outlined'], [30, 39, 'Progettazione', 'architecture_outlined'], [40, 60, 'Esecuzione', 'engineering_outlined'], [91, 98, 'Chiusura', 'verified_outlined'], [99, 99, 'Archivio', 'inventory_2_outlined']];
  const gestione = c => ['41', '42', '43'].includes(c) ? 'Gestione: mista (eliminano gli atti sia gli Amministrativi sia il RUP del contratto)' :
    (Number(c) <= 29 || c === '44' || c === '45') ? 'Gestione: Amministrativi (eliminano gli atti)' : 'Gestione: RUP del contratto (elimina gli atti)';
  return `<div class="scorre pad" data-ui="fasi"><div class="t-bm">Ogni contratto ha nell'archivio una cartella con una sottocartella per fase: gli atti creati per un contratto si salvano nella sottocartella della fase scelta. I gruppi servono solo a orientarsi: le cartelle restano quelle delle fasi. Chi elimina gli atti lo dice la gestione di ogni fase (Amministrativi, RUP del contratto o mista).</div><div style="height:8px"></div>` +
    gruppi.map(([da, a, nome, icona], gi) => {
      const fasi = D.fasi.filter(f => Number(f[0]) >= da && Number(f[0]) <= a);
      const aperto = gi === 2;
      return card(`<div class="lt" style="padding:8px 16px"><div class="lead">${ic(icona)}</div><div class="corpo"><div class="tt">${nome}</div><div class="st">Fasi ${String(da).padStart(2, '0')}-${a} · ${fasi.length} fasi</div></div><div class="trail">${ic(aperto ? 'expand_less' : 'expand_more')}</div></div>` +
        (aperto ? `<div style="padding:0 8px 8px">${fasi.slice(0, 7).map(f => lt({ lead: `<span class="cerchio">${f[0]}</span>`, titolo: f[1], sotto: `Sottocartella: ${f[0]}_${f[1].replace(/ /g, '')}\n${f[2]}\n${gestione(f[0])}`, tre: true,
          trail: iconBtn('edit', 'Modifica') + iconBtn('delete_outline', 'Elimina') })).join('')}</div>` : ''), { pad: false, stile: 'margin-bottom:8px;overflow:hidden' });
    }).join('') + `<button class="fab">${ic('add')}<span>Nuova fase</span></button></div>`;
}

function paginaLibreria(st) {
  const sotto = st.sotto || 'norme';
  const schede = [{ chiave: 'riferimenti', icona: 'bookmarks_outlined', testo: 'Riferimenti' }, { chiave: 'norme', icona: 'library_books_outlined', testo: 'Norme (Normattiva)' },
    { chiave: 'regolamenti', icona: 'account_balance_outlined', testo: 'Regolamenti e altre norme' }, { chiave: 'consulta', icona: 'search', testo: 'Consulta articolo' }];
  let corpo;
  if (sotto === 'consulta') {
    corpo = `<div class="scorre pad"><div class="riga wrap" style="gap:12px">${campo('URN dell\'atto', 'urn:nir:stato:decreto.legislativo:2023-03-31;36', { larghezza: 420 })}${campo('Articolo', '50', { larghezza: 120 })}` +
      `${chip('Vigente al 19/12/2026', { icona: 'event' })}${btn('filled', 'Mostra', { icona: 'search' })}</div>` +
      `<div class="t-bm" style="margin:16px 0 6px">Articoli in libreria (oppure indica un altro numero e premi Mostra):</div><div class="riga wrap">${['1', '14', '16', '17', '48', '49', '50', '108', '119'].map(a => chip('Art. ' + a, { sel: a === '50', compatto: true })).join('')}</div>` +
      card(`<div class="t-tm">D.Lgs. 36/2023 – art. 50 (Procedure per l'affidamento)</div><div class="t-bs var">Testo vigente dal 31/12/2024</div><div style="margin-top:8px" class="t-bm">` +
        `1. Salvo quanto previsto dagli articoli 62 e 63, le stazioni appaltanti procedono all'affidamento dei contratti di lavori, servizi e forniture di importo inferiore alle soglie di cui all'articolo 14 con le seguenti modalità:</div>` +
        `<div class="t-bm" style="padding-left:16px;margin-top:6px">a) affidamento diretto per lavori di importo inferiore a 150.000 euro, anche senza consultazione di più operatori economici, assicurando che siano scelti soggetti in possesso di documentate esperienze pregresse idonee all'esecuzione delle prestazioni contrattuali anche individuati tra gli iscritti in elenchi o albi istituiti dalla stazione appaltante;</div>` +
        `<div class="riga" style="justify-content:flex-end;margin-top:8px">${btn('outlined', 'Salva come riferimento', { icona: 'bookmark_add_outlined' })}</div>`, { stile: 'margin-top:16px' }) + '</div>';
  } else {
    const righe = D.norme.map(n => lt({ lead: ic('gavel_outlined'), titolo: `${n[0]} – ${n[1]}`, sotto: `${n[2]} · ${n[3]} · aggiornata il 19/12/2026 alle 03:10 · ${[1450, 306, 138, 26, 53, 31, 19, 12][D.norme.indexOf(n)]} articoli`, trail: ic('chevron_right') })).join('<div class="divisore"></div>');
    corpo = `<div class="scorre pad"><div class="riga" style="margin-bottom:8px">${campo('', '', { hint: 'Cerca per titolo o estremi', prefisso: 'search', stile: 'flex:1' })}${btn('tonal', 'Aggiungi norma', { icona: 'add' })}</div>${card(righe, { pad: false })}</div>`;
  }
  return barraSchede(schede, sotto, { base: 'atti/libreria/', guida: false, ui: 'barra-libreria' }) + `<div class="col" style="flex:1;min-height:0">${corpo}</div>`;
}

function paginaControllo() {
  const controlli = [['Determina n. 412/2026 – Affidamento diretto coperture Padiglione B', 'Determina di affidamento diretto · sorteggio di dicembre', 'CONFORME', '19/12/2026'],
    ['Determina n. 455/2026 – Servizio di manutenzione del verde ambito Centro', 'Determina di affidamento diretto · sorteggio di dicembre', 'CONFORME_CON_RILIEVI', '18/12/2026'],
    ['Determina n. 501/2026 – Fornitura UPS sale operatorie', 'Determina di affidamento diretto', 'IN_CORSO', '18/12/2026'],
    ['Determina n. 377/2026 – Contratto applicativo AQ03CA04', 'Contratto applicativo su accordo quadro', 'NON_CONFORME', '11/12/2026']];
  const esito = { CONFORME: ['Conforme', '#2E7D32'], CONFORME_CON_RILIEVI: ['Conforme con rilievi', '#EF6C00'], IN_CORSO: ['Analisi in corso', '#546E7A'], NON_CONFORME: ['Non conforme', '#C62828'] };
  return `<div class="pagina"><div class="scorre pad"><div class="t-bm" style="margin-bottom:8px">Controllo successivo di regolarità amministrativa: carica l'atto, scegli la checklist e AURA verifica i punti e i riferimenti normativi; l'esito finale resta al controllore.</div>` +
    card(controlli.map(c => { const [t, col] = esito[c[2]]; return lt({ lead: ic('fact_check_outlined'), titolo: c[0], sotto: `${c[1]} · ${c[3]}`, trail: `<span style="padding:2px 8px;border-radius:12px;border:1px solid ${col}99;background:${col}1F;color:${col};font-size:12px;font-weight:600">${t}</span>` }); }).join('<div class="divisore"></div>'), { pad: false }) +
    `</div><button class="fab">${ic('add')}<span>Nuovo controllo</span></button></div>`;
}

function paginaModelli(st) {
  const sotto = st.sotto || 'modelli';
  const schede = [{ chiave: 'modelli', icona: 'article_outlined', testo: 'Modelli di atto (12)' }, { chiave: 'specificita', icona: 'extension_outlined', testo: 'Specificità (5)' }, { chiave: 'checklist', icona: 'checklist', testo: 'Checklist (8)' }];
  const modelli = [['Determina di affidamento diretto (art. 50 D.Lgs. 36/2023)', 'AFF_DIR_L', 3, '23 Aggiudicazione', 'approvato'], ['Determina a contrarre', 'CONTRARRE', 2, '05 Indizione', 'approvato'],
    ['Ordine di lavoro su accordo quadro', 'ODL_AQ', 2, '44 Ordini', 'approvato'], ['Determina di liquidazione', 'LIQUIDAZ', 4, '45 Fatture', 'approvato'], ['Nomina di un professionista', 'NOMINA_PROF', 1, '40 Professionisti', 'bozza'],
    ['Approvazione del certificato di regolare esecuzione', 'CRE', 2, '91 CRE', 'approvato'], ['Dichiarazione sul conflitto di interessi del RUP', 'DICH_RUP', 1, '01 Istruttoria', 'approvato']];
  return barraSchede(schede, sotto, { guida: false }) + `<div class="scorre pad"><div class="riga" style="margin-bottom:8px">${campo('', '', { hint: 'Cerca', prefisso: 'search', larghezza: 320 })}${check(false)}<span>Mostra disattivati</span><span class="spazio"></span>${btn('filled', 'Nuovo modello', { icona: 'add' })}</div>` +
    card(modelli.map(m => lt({ lead: ic('article_outlined'), titolo: m[0], sotto: `${m[1]} · v${m[2]} · fase ${m[3]} · ${m[4]}`, trail: iconBtn('edit', 'Modifica') + iconBtn('content_copy', 'Duplica') })).join('<div class="divisore"></div>'), { pad: false }) + '</div>';
}

// ---- Assistente -------------------------------------------------------------------------------
const cit = (esito, testo) => `<span class="cit ${esito}" data-ui="citazione">${ic(esito === 'v' ? 'verified_outlined' : esito === 't' ? 'error_outline' : 'help_outline', 's14')}${esc(testo)}</span>`;

function rispostaAntincendio() {
  return `<p>Per un reparto di degenza in un ospedale <b>esistente</b> la regola tecnica di riferimento è il D.M. 18 settembre 2002, come aggiornato dal D.M. 19 marzo 2015, che ha introdotto l'adeguamento per fasi successive.</p>` +
    `<h4>Compartimentazione</h4><ul><li>Le aree di degenza devono essere suddivise in compartimenti con superficie massima di <b>1.000 m²</b> ${cit('v', 'D.M. 18/09/2002, parte 3')}.</li>` +
    `<li>Ogni compartimento deve poter accogliere i degenti di quello adiacente in caso di evacuazione orizzontale progressiva ${cit('v', 'D.M. 18/09/2002, parte 3')}.</li>` +
    `<li>Le strutture di separazione devono avere resistenza al fuoco almeno <b>REI 60</b>, ridotta a REI 30 per alcune strutture esistenti secondo il piano di adeguamento ${cit('t', 'D.M. 19/03/2015, parte 2')}.</li></ul>` +
    `<h4>Scadenze</h4><p>Il D.M. 19 marzo 2015 fissa le scadenze per i requisiti dei vari livelli; verifica con il responsabile tecnico antincendio a quale scadenza è riferito il progetto ${cit('n', 'Documento di valutazione dei rischi 2OSP, parte 12')}.</p>`;
}
function rispostaSanita() {
  return `<p>Per la nuova Casa della Comunità di Corciano valgono gli standard del D.M. 77/2022 e, per i posti letto ospedalieri del bacino, quelli del D.M. 70/2015.</p>` +
    `<h4>Standard della Casa della Comunità</h4><ul><li>Una Casa della Comunità <b>hub</b> ogni 40.000-50.000 abitanti ${cit('v', 'D.M. 77/2022, parte 4')}.</li>` +
    `<li>Ospedale di comunità: <b>0,2 posti letto ogni 1.000 abitanti</b>, in moduli da 15-20 posti letto ${cit('v', 'D.M. 77/2022, parte 7')}.</li></ul>` +
    `<h4>Posti letto del bacino</h4><p>Secondo i dati dei posti letto e delle degenze dell'ambito Ovest (ultimo anno disponibile) i posti letto di ospedale di comunità sono 12 per circa 98.000 abitanti, sotto lo standard di 20 ${cit('v', 'Posti letto per struttura 2025, parte 2')}.</p>` +
    `<p>Lo standard nazionale dei posti letto ospedalieri resta di <b>3,7 per 1.000 abitanti</b>, di cui 0,7 per la riabilitazione e la lungodegenza post-acuzie ${cit('v', 'D.M. 70/2015, parte 1')}.</p>`;
}

function paginaAssistente(st) {
  const s = st.p.stato || 'risposta';
  const argomento = s === 'generale' || s === 'vuota' || s === 'documenti' ? null : (s === 'sanita' ? 'sanita' : 'antincendio');
  const nomeArg = argomento ? D.argomenti.find(a => a[0] === argomento)[1] : null;
  const descr = argomento ? 'Assistente specialistico: risponde sulle norme ufficiali vigenti e sui documenti dell\'argomento scelto, citando gli estremi. Verifica sempre ciò che propone.'
    : 'Scrive e rivede testi, riassume, risponde sui documenti che carichi. Non legge gli atti dell\'ente: verifica sempre ciò che propone.';
  const chips = `<div class="riga wrap" style="gap:4px 6px" data-ui="argomenti-assistente">${chip('Generale', { icona: 'chat_outlined', sel: !argomento, ui: 'argomento-generale' })}` +
    D.argomenti.map(([k, n]) => chip(n, { sel: k === argomento, ui: `argomento-${k}`, tip: k === 'sanita' ? 'Norme sanitarie (standard ospedalieri e territoriali, accreditamento) e dati di posti letto e degenze' : n })).join('') +
    (argomento ? `<span class="riga" style="margin-left:8px;gap:4px" data-ui="regione-assistente">${ic('place_outlined', 's18')}<span>Umbria</span>${ic('arrow_drop_down')}</span>` : '') + '</div>';
  const caselle = `<div class="riga wrap" style="gap:0 8px">` +
    `<span class="riga" style="gap:0">${check(!!argomento, true)}<span class="${argomento ? '' : 'var'}">Solo fonti normative ufficiali vigenti</span></span>` +
    `<span class="riga" style="gap:0" data-ui="integra-rag">${check(s === 'sanita')}<span>Integra con il RAG</span></span>` +
    `<span class="riga" style="gap:0" data-ui="integra-internet">${check(false)}<span>Integra con ricerche su internet</span></span></div>` +
    (argomento ? `<div class="t-bs var" style="padding-left:4px">${nomeArg}: ${argomento === 'sanita' ? '34 norme vigenti (nazionali, UE e Umbria), 9 documenti, dati di posti letto e degenze' : '41 norme vigenti (nazionali, UE e Umbria), 17 documenti (circolari, regole tecniche)'}.</div>` : '');
  const domanda = argomento === 'sanita'
    ? 'Quali standard deve rispettare la nuova Casa della Comunità di Corciano (gara 27G01)? E quanti posti letto di ospedale di comunità servono nel bacino?'
    : 'Quali requisiti di compartimentazione servono per il reparto di degenza al secondo piano del monoblocco dell\'Ospedale Centrale (edificio esistente)?';
  const fontiN = argomento === 'sanita' ? 'Fonti usate (5): 3 norme, 2 documenti' : 'Fonti usate (6): 4 norme, 2 documenti (1 regionale)';
  let messaggi = '';
  if (s === 'documenti') {
    messaggi = `<div class="fumetto utente">${`<div class="riga t-bs grassetto" style="gap:4px;margin-bottom:4px">${ic('description_outlined', 's16')}Capitolato speciale coperture Pad B.pdf, Offerta Costruzioni Aurora.pdf</div>`}Le tempistiche dell'offerta rispettano quelle del capitolato?</div>` +
      `<div class="fumetto ia"><p>Quasi del tutto. Il capitolato chiede l'ultimazione entro <b>150 giorni</b> dalla consegna ${cit('v', 'Capitolato speciale coperture Pad B.pdf, parte 6')}; l'offerta indica <b>140 giorni</b> ${cit('v', 'Offerta Costruzioni Aurora.pdf, parte 2')}.</p>` +
      `<p>Il cronoprogramma dell'offerta però prevede lo smontaggio del manto esistente in 25 giorni, mentre il capitolato fissa un massimo di 20 giorni per lavorazione con copertura aperta ${cit('t', 'Capitolato speciale coperture Pad B.pdf, parte 9')}.</p>` +
      `<div class="t-bs var" style="margin-top:8px">Passaggi consultati: Capitolato speciale coperture Pad B.pdf (parti 6, 9); Offerta Costruzioni Aurora.pdf (parte 2)</div><div class="riga" style="justify-content:flex-end">${iconBtn('copy', 'Copia la risposta', { piccola: true })}</div></div>`;
  } else if (s !== 'vuota' && s !== 'generale') {
    messaggi = `<div class="fumetto utente" data-ui="domanda"><div class="riga t-bs grassetto" style="gap:4px;margin-bottom:4px">${ic('school_outlined', 's16')}${nomeArg} · Umbria${s === 'sanita' ? ' · RAG' : ''}</div>${esc(domanda)}</div>` +
      `<div class="fumetto ia" data-ui="risposta">${argomento === 'sanita' ? rispostaSanita() : rispostaAntincendio()}` +
      `<div class="riga t-bs grassetto" style="gap:8px;margin-top:6px" data-ui="fonti-usate">${ic('fact_check_outlined', 's18')}${fontiN}${ic(st.p.fonti ? 'expand_less' : 'expand_more', 's18')}</div>` +
      (st.p.fonti ? `<div class="t-bs" style="padding:4px 0 0 26px;line-height:20px">` + (argomento === 'sanita'
        ? [['gavel_outlined', 'D.M. 23 maggio 2022, n. 77', ' – Modelli e standard per lo sviluppo dell\'assistenza territoriale'], ['gavel_outlined', 'D.M. 2 aprile 2015, n. 70', ' – Standard dell\'assistenza ospedaliera'], ['gavel_outlined', 'D.Lgs. 502/1992, art. 8-ter', ' – Autorizzazione e accreditamento'], ['bed_outlined', 'Posti letto per struttura 2025', ' – dati di posti letto e degenze (server MCP)'], ['description_outlined', 'Documento di indirizzo alla progettazione 27G01', ' – RAG dell\'ente']]
        : [['gavel_outlined', 'D.M. 18 settembre 2002', ' – Regola tecnica di prevenzione incendi per le strutture sanitarie'], ['gavel_outlined', 'D.M. 19 marzo 2015', ' – Aggiornamento della regola tecnica'], ['gavel_outlined', 'D.M. 3 agosto 2015', ' – Codice di prevenzione incendi'], ['gavel_outlined', 'D.P.R. 151/2011', ' – Procedimenti di prevenzione incendi'], ['description_outlined', 'Circolare regionale sulle strutture sanitarie', ' · regionale (Umbria)']])
        .map(([i, e, t]) => `<div class="riga" style="gap:6px">${ic(i, 's16', 'color:var(--primary)')}<span><b>${esc(e)}</b>${esc(t)}</span>${ic('open_in_new', 's14', 'color:var(--primary)')}</div>`).join('') + '</div>' : '') +
      `<div class="riga" style="justify-content:flex-end">${iconBtn('copy', 'Copia la risposta', { piccola: true })}</div></div>`;
  }
  const esterno = st.p.esterno ? `<div class="fumetto" style="background:var(--tertiary-container)"><div class="riga" style="align-items:flex-start">${ic('warning_amber', '', 'color:var(--on-tertiary-container)')}<span>Il testo che scrivi e i passaggi dei documenti che carichi vengono inviati a un fornitore esterno all'ente: non inserire né caricare dati personali.</span></div></div>` : '';
  const cerca = argomento ? '' : `<div class="riga" style="padding:0 16px 4px;gap:8px"><span class="t-bs">Cerca anche in:</span><span class="riga" style="gap:2px">nessuno${ic('arrow_drop_down')}</span></div>`;
  const largo = window.innerWidth >= 1000, stretto = window.innerWidth < 560;
  const docs0 = s === 'documenti' ? 3 : s === 'sanita' ? 1 : 0;
  const pulsanti = (largo ? '' : btn('text', `Documenti (${docs0})`, { icona: 'folder_open_outlined' })) + btn('text', stretto ? 'Nuova' : 'Nuova conversazione', { icona: 'add_comment_outlined' });
  const chat = `<div class="col" style="flex:1;min-width:0;min-height:0" data-ui="chat">` +
    (stretto ? `<div style="padding:8px 16px 0"><div class="t-bs">${descr}</div><div class="riga" style="justify-content:flex-end">${pulsanti}</div></div>`
      : `<div class="riga" style="padding:8px 16px 0;align-items:center"><div class="t-bs" style="flex:1">${descr}</div>${pulsanti}</div>`) +
    `<div style="padding:4px 16px 0" data-ui="opzioni-assistente">${chips}${caselle}</div>` +
    `<div class="scorre" style="padding:16px">${esterno}${messaggi}${s === 'attesa' ? '<div style="padding:12px"><svg width="36" height="36" viewBox="0 0 36 36"><circle cx="18" cy="18" r="15" fill="none" stroke="var(--primary)" stroke-width="4" stroke-dasharray="70 30"/></svg></div>' : ''}</div>` +
    cerca + `<div class="riga" style="padding:0 16px 16px;align-items:flex-end">${campo('', '', { hint: 'Scrivi un messaggio o incolla un testo' + (stretto ? '' : ' (Maiusc+Invio per andare a capo)'), stile: 'flex:1', ui: 'campo-messaggio' })}${iconBtn('send', 'Invia', { filled: true, ui: 'invia' })}</div></div>`;
  const docs = s === 'documenti' || s === 'sanita';
  const pannello = `<div class="col" style="width:340px;flex:none;min-height:0" data-ui="pannello-documenti"><div class="riga" style="padding:12px 8px 4px 16px"><span class="t-tm" style="flex:1">Documenti</span>${btn('tonal', 'Carica', { icona: 'upload_file', ui: 'carica-documenti' })}</div>` +
    (docs ? `<div style="padding:4px 16px"><div style="height:4px;background:var(--secondary-container);border-radius:2px"><div style="width:${s === 'sanita' ? 18 : 31}%;height:4px;background:var(--primary);border-radius:2px"></div></div><div class="t-bs" style="margin-top:4px">${s === 'sanita' ? '23.400' : '39.800'} di 128.000 token · ${s === 'sanita' ? 1 : 2} di 10 documenti</div></div>` +
      `<div class="scorre">${(s === 'sanita' ? [['Documento di indirizzo alla progettazione 27G01.pdf', '42 pagine · pronto']] : [['Capitolato speciale coperture Pad B.pdf', '58 pagine · pronto'], ['Offerta Costruzioni Aurora.pdf', '12 pagine · pronto'], ['Verbale sopralluogo.jpg', 'scansione letta · pronto']])
        .map((d, i) => `<div class="lt denso" style="padding:4px 8px 4px 4px">${check(i < 2)}<div class="corpo"><div class="tt">${esc(d[0])}</div><div class="st">${d[1]}</div></div>${iconBtn('close', 'Togli', { piccola: true })}</div>`).join('')}</div>` +
      `<div class="riga wrap" style="padding:8px 16px 0">${btn('outlined', 'Riassumi', { icona: 'short_text' })}${btn('outlined', 'Confronta', { icona: 'compare_arrows' })}${btn('outlined', 'Estrai…', { icona: 'table_rows_outlined' })}</div>`
      : `<div class="t-bs" style="padding:16px">Carica delibere, determine, leggi o altri documenti (pdf, docx, odt, txt, jpg, png; al massimo 25 MB l'uno) e fai domande su quelli selezionati: le risposte citano le parti dei documenti da cui vengono.</div><div class="spazio"></div>`) +
    `<div class="t-bs var" style="padding:16px">Le domande usano solo i documenti selezionati. I documenti restano fino a "Nuova conversazione", al ricaricamento della pagina o dopo due ore senza uso.</div></div>`;
  const sopra = [];
  if (st.p.citazione) {
    const tollerata = st.p.citazione === 't';
    const col = tollerata ? '#FF8F00' : '#388E3C', fondo = tollerata ? 'rgba(255,143,0,.25)' : 'rgba(56,142,60,.25)';
    const frase = tollerata ? 'le aree di degenza devono essere suddivise in compartimenti, con superficie massima di 1.000 m²' : 'Le aree di degenza devono essere suddivise in compartimenti con superficie massima di 1.000 m²';
    sopra.push({ html: dialogo('D.M. 18/09/2002', `<div class="t-bm on">Citata: parte 3</div><div class="riga" style="gap:6px;margin-top:8px">${ic(tollerata ? 'error_outline' : 'verified_outlined', 's18', `color:${col}`)}<span class="t-bm" style="color:${col}">${tollerata ? 'Frase trovata con piccole differenze' : 'Frase trovata nel documento'}</span></div>` +
      (tollerata ? `<div class="t-bs" style="margin-top:4px;color:var(--on-surface-variant)">Frase trovata con punteggiatura o maiuscole diverse</div>` : '') +
      `<div class="t-lm on" style="margin-top:16px">Frase citata dall'assistente</div><div class="on" style="font-style:italic;margin-top:4px">«${frase}»</div>` +
      `<div class="t-lm on" style="margin-top:16px">Nel documento</div><div class="on" style="background:var(--sc-highest);padding:12px;border-radius:8px;margin-top:4px;font-size:14px">…comunicazione con le aree di tipo C e D. <span style="background:${fondo};font-weight:600">Le aree di degenza devono essere suddivise in compartimenti con superficie massima di 1.000 m²</span>; ogni compartimento deve essere in grado di contenere i degenti del compartimento adiacente…</div>`,
      btn('text', 'Chiudi'), { larghezza: 560, ui: 'dialogo-citazione' }) });
  }
  return { html: `<div class="riga" style="flex:1;min-height:0;align-items:stretch;gap:0">${chat}${largo ? `<div class="vdiv"></div>${pannello}` : ''}</div>`, sopra };
}

PAGINE.atti = st => {
  const scheda = st.scheda || 'miei_atti';
  if (scheda === 'miei_atti' && st.p.stato === 'editor') return { html: editorAtto(st) };
  const barra = barraSchede(schedeDi('atti'), scheda, { base: 'atti/' });
  let r;
  switch (scheda) {
    case 'fasi': r = paginaFasi(); break;
    case 'libreria': r = paginaLibreria(st); break;
    case 'controllo': r = paginaControllo(); break;
    case 'modelli': r = paginaModelli(st); break;
    case 'assistente': r = paginaAssistente(st); break;
    default: r = paginaMieiAtti(st);
  }
  const o = typeof r === 'string' ? { html: r } : r;
  return { ...o, html: barra + `<div class="pagina">${o.html}</div>`, guida: window.GUIDE['I miei atti'] };
};
