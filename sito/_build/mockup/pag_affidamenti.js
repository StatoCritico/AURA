// Contratti → Nuovi affidamenti (nuovi_affidamenti.dart): il modulo del RUP degli affidamenti diretti e la sua
// attivazione da parte dell'ufficio amministrativo (attivatori), con i dialoghi del CPV (cpv_scelta.dart) e del
// CCNL (ccnl_scelta.dart). Dati tutti inventati.
//
// Stati (hash contratti/proposte?...):
//   (nessuno)            vista del RUP: elenco a sinistra, scheda di un affidamento di lavori a destra
//   cat=F | cat=R | cat=I  la stessa scheda con un'altra categoria (F: «con posa?», R: natura a scelta, I: incarico)
//   stato=dl             autocompletamento del campo DL aperto
//   stato=soa            dialogo delle categorie OG/OS
//   stato=da_completare  schermata «Da completare prima dell'invio»
//   vista=attivatori     vista dell'ufficio amministrativo (Da attivare); con stato=simili, stato=cpv (&tab=albero),
//                        stato=ccnl, stato=creato
'use strict';

const AFF = {
  oggetto: 'Rifacimento del manto impermeabile della copertura del Padiglione A del Presidio di Valleverde',
  titolo: 'Lavori di rifacimento dell\'impermeabilizzazione della copertura del Padiglione A – Presidio di Valleverde',
  elenco: [
    ['Rifacimento del manto impermeabile della copertura del Padiglione A…', 'Bozza · 96.100,00 €'],
    ['Sostituzione dei serramenti del piano terra del Poliambulatorio Est', 'Inviato · 58.200,00 €'],
    ['Verifica di vulnerabilità sismica della Casa della Comunità di Colle Alto', 'Respinto · da correggere: manca il secondo preventivo · 32.000,00 €'],
    ['Fornitura e posa di tende tecniche per la Pediatria', 'Contratto creato · 26F09 · 12.400,00 €'],
  ],
  daAttivare: [
    ['Lavori di rifacimento dell\'impermeabilizzazione della copertura del Padiglione A…', 'Preso in carico · Ing. Marco Ferretti · 96.100,00 €'],
    ['Sostituzione dei serramenti del piano terra del Poliambulatorio Est', 'Inviato · Arch. Laura Conti · 58.200,00 €'],
    ['Servizio di manutenzione degli ascensori delle sedi territoriali', 'Inviato · Ing. Sara Galli · 41.300,00 €'],
  ],
  persone: [['Ing. Luca Neri', 'Direttore dei lavori · incarico 26I04 · l.neri@studioneri.example'], ['Arch. Elena Sarti', 'Direttore dei lavori · Coordinatore della sicurezza in esecuzione · incarico 25I09'],
    ['Studio Tecnico Valli', 'Professionista · studiovalli@pec.example'], ['Ing. Marco Ferretti', 'Dipendente · m.ferretti@ausl-esempio.it']],
  cpv: [
    ['45261420-4', 'Lavori di impermeabilizzazione', 0.94, 'Parole trovate: impermeabile, copertura. Nell\'albero: Lavori per la costruzione completa o parziale e ingegneria civile › Lavori di copertura ed altri lavori speciali di costruzione › Costruzione e lavori connessi di ossature e coperture › Lavori di rivestimento. Divisione 45 (lavori), coerente con la natura della prestazione.', ['impermeabile', 'copertura']],
    ['45261900-3', 'Lavori di riparazione e manutenzione di tetti', 0.81, 'Parole trovate: copertura, rifacimento. Divisione 45 (lavori), coerente con la natura della prestazione.', ['copertura', 'rifacimento']],
    ['45261410-1', 'Lavori di isolamento tetti', 0.66, 'Parole trovate: copertura. Divisione 45 (lavori), coerente con la natura della prestazione.', ['copertura']],
    ['45261920-9', 'Lavori di manutenzione di tetti', 0.61, 'Parole trovate: copertura. Divisione 45 (lavori), coerente con la natura della prestazione.', ['copertura']],
  ],
  percorso: '45 Lavori di costruzione › 452 Lavori per la costruzione completa o parziale e ingegneria civile › 4526 Lavori di copertura ed altri lavori speciali di costruzione › 45261 Costruzione e lavori connessi di ossature e coperture › 452614 Lavori di rivestimento',
  albero: [
    ['45261100-5', 'Costruzione di ossature per tetti', 'sottocategoria', true, 0],
    ['45261200-6', 'Lavori di copertura e tinteggiatura di tetti', 'sottocategoria', true, 2],
    ['45261300-7', 'Lavori di lattoneria e posa di grondaie', 'sottocategoria', true, 2],
    ['45261400-8', 'Lavori di rivestimento', 'sottocategoria', true, 2],
    ['45261900-3', 'Lavori di riparazione e manutenzione di tetti', 'sottocategoria', true, 2],
  ],
  ccnl: [
    ['F015', 'CCNL per i lavoratori dipendenti delle imprese artigiane e delle piccole e medie imprese industriali dell\'edilizia e affini', ['preventivo', 'principale', 'settore'],
      'Indicato nel preventivo («CCNL Edilizia artigianato»): è il CCNL che l\'impresa dichiara di applicare.'],
    ['F012', 'CCNL per i lavoratori dipendenti delle imprese edili ed affini e delle Cooperative', ['principale', 'settore'],
      'Campo di applicazione: ATECO 43 «Lavori di costruzione specializzati» (CPV 45261420-4; categoria OG1). Firmato da CGIL, CISL e UIL, CCNL di settore per il CNEL.'],
    ['F018', 'CCNL per gli addetti delle piccole e medie industrie edili ed affini', ['principale', 'settore'],
      'Campo di applicazione: ATECO 43 «Lavori di costruzione specializzati». Firmato da CGIL, CISL e UIL, CCNL di settore per il CNEL.'],
    ['B012', 'Coibentazioni Termiche Acustiche', ['settore'],
      'Attività collegata dal CNEL: 43.29 «Altri lavori di costruzione e installazione». CCNL tipico per: impermeabilizzazione, coibentazione.'],
  ],
};

/** Campo con errore (InputDecoration.errorText). */
function campoErr(etichetta, valore, errore, o = {}) {
  return `<div class="campo-wrap con-helper"><div class="campo errore ${o.multi ? 'multi' : ''}" style="width:${o.larghezza || 360}px"${o.ui ? ` data-ui="${o.ui}"` : ''}>` +
    `${valore ? `<span class="lab">${esc(etichetta)}</span><span class="val">${esc(valore)}</span>` : `<span class="val var">${esc(etichetta)}</span>`}` +
    `<span class="helper err">${esc(errore)}</span></div></div>`;
}
const rigaEtichetta = (et, controllo, o = {}) => `<div class="riga wrap" style="gap:12px;padding:4px 0"${o.ui ? ` data-ui="${o.ui}"` : ''}><span style="width:220px">${esc(et)}</span>${controllo}${o.errore ? `<span class="err">${esc(o.errore)}</span>` : ''}</div>`;
const valoreCalcolato = (et, v, err) => `<div class="riga" style="padding:4px 0"><span style="width:220px">${esc(et)}</span><b${err ? ' class="err"' : ''}>${esc(v)}</b></div>`;

const dataTendine = (g, m, a) => tendina('Giorno', g, { larghezza: 100 }) + tendina('Mese', m, { larghezza: 150 }) + tendina('Anno', a, { larghezza: 110 });

function elencoAffidamenti(st, attivatore) {
  const voci = attivatore ? AFF.daAttivare : AFF.elenco;
  const testa = attivatore
    ? `<div style="padding:8px">${tendina('', 'Da attivare (3)', { compatto: true, stile: 'width:100%', ui: 'filtro-stato-affidamenti' })}</div>`
    : `<div style="padding:8px">${btn('filled', 'Nuovo affidamento', { icona: 'add', ui: 'nuovo-affidamento' })}</div>`;
  return `<div class="card" style="width:320px;flex:none;margin:8px;display:flex;flex-direction:column" data-ui="elenco-affidamenti">${testa}<div class="divisore"></div>` +
    voci.map(([t, s], i) => lt({ denso: true, sel: i === 0, titolo: t, sotto: s, stileTitolo: 'white-space:normal' })).join('') + '</div>';
}

function schedaRup(st, ro) {
  const cat = st.p.cat || 'L';
  const lavori = cat === 'L';
  const incarico = cat === 'I';
  const errori = st.p.stato === 'da_completare' ? { allegati: 'Allega il preventivo', dichiara_congruita: 'Obbligatoria', sicurezza: 'Scegli il documento sulla sicurezza' } : {};
  const nomeCat = { L: 'L – Lavori', F: 'F – Forniture', R: 'R – PNRR', I: 'I – Servizi professionali' }[cat];
  const sez = (t, c, ui, azioni = '') => sezione(t, c, azioni, { ui });
  let natura;
  if (cat === 'F') natura = rigaEtichetta('Fornitura con posa?', segmenti(['Sì, con posa', 'No, mera fornitura'], 0), { ui: 'scelta-posa' });
  else if (cat === 'R') natura = tendina('Natura della prestazione', 'Servizi', { larghezza: 360, ui: 'scelta-natura' });
  else natura = valoreCalcolato('Natura', incarico ? 'Servizi di natura intellettuale (incarichi a professionisti)' : 'Lavori');
  const persone = lavori
    ? campo('DL – direttore dei lavori (obbligatorio)', st.p.stato === 'dl' ? '' : 'Ing. Luca Neri', { hint: st.p.stato === 'dl' ? ' ' : undefined, larghezza: 360, suffisso: ro ? undefined : 'arrow_drop_down', helper: ro ? undefined : 'Scrivi o scegli dall\'anagrafica', fuoco: st.p.stato === 'dl', ui: 'campo-dl' }) +
      campo('E-mail del DL', 'l.neri@studioneri.example', { larghezza: 360 })
    : campo('DEC – direttore dell\'esecuzione (obbligatorio)', incarico ? 'Ing. Marco Ferretti' : 'Geom. Paolo Riva', { larghezza: 360, suffisso: ro ? undefined : 'arrow_drop_down', helper: ro ? undefined : 'Scrivi o scegli dall\'anagrafica' }) + campo('E-mail del DEC', incarico ? 'm.ferretti@ausl-esempio.it' : 'p.riva@ausl-esempio.it', { larghezza: 360 });
  const prestazione = sez('Prestazione e persone', `<div class="riga wrap" style="gap:12px;align-items:flex-start">` +
    tendina('Categoria', nomeCat, { larghezza: 360, ui: 'scelta-categoria' }) + natura + persone + '</div>', 'sez-prestazione');
  const datiLavori = !lavori ? '' : sez('Dati dei lavori', `<div class="riga wrap" style="gap:12px;align-items:flex-start">` +
      campo('CSE – coordinatore per la sicurezza', 'Arch. Elena Sarti', { larghezza: 360, suffisso: ro ? undefined : 'arrow_drop_down', helper: ro ? undefined : 'Scrivi o scegli dall\'anagrafica', ui: 'campo-cse' }) +
      campo('E-mail del CSE', 'e.sarti@archsarti.example', { larghezza: 360 }) +
      rigaEtichetta('Categorie OG/OS', btn('outlined', 'OG1, OS8', { icona: 'checklist', ui: 'scelta-soa' })) +
      tendina('Tipo di intervento', 'Manutenzione straordinaria', { larghezza: 360 }) + '</div>', 'sez-lavori');
  const oggetto = sez('Oggetto e motivazione', `<div class="col" style="gap:12px">` +
    campo('Oggetto completo', incarico ? 'Verifica di vulnerabilità sismica della Casa della Comunità di Colle Alto' : AFF.oggetto, { larghezza: 740, multi: true, helper: 'Scrivi l\'oggetto intero, come deve comparire negli atti: l\'ufficio amministrativo lo rivede e ne ricava quello compatto' }) +
    campo('CPV proposto dal RUP (obbligatorio)', incarico ? '71315400-3  Verifica e ispezione di edifici' : '45261420-4  Lavori di impermeabilizzazione', { larghezza: 740, helper: 'L\'ufficio amministrativo lo conferma o lo cambia' }) +
    campo('CUP (se c\'è; più d\'uno separati da virgole)', '', { larghezza: 740 }) +
    campo('Motivazione', 'Infiltrazioni d\'acqua nei locali del secondo piano dopo le piogge di novembre: il manto esistente è a fine vita e va rifatto prima dell\'inverno.', { larghezza: 740, multi: true, stile: 'min-height:112px', helper: 'Perché è necessario affidare (e il criterio di scelta del preventivo, se non è solo il prezzo) · 148/1000' }) +
    rigaEtichetta('Finanziamento', segmenti(['Stato', 'Regione', 'Azienda'], 2)) + '</div>', 'sez-oggetto');
  const date = sez('Opzioni e date', rigaEtichetta('Sono previste opzioni?', segmenti(['Sì', 'No'], 0)) +
    '<div class="t-bs">Le opzioni sono parti dell\'affidamento attivate in seguito su richiesta: un importo che si può usare dopo, entro le soglie.</div>' +
    rigaEtichetta('Data entro cui eseguire le prestazioni (opzioni escluse)', dataTendine('31', 'marzo', '2027')) +
    rigaEtichetta('Scadenza con le opzioni (durata totale)', dataTendine('30', 'settembre', '2027')) +
    '<div class="t-bs">È successiva alla data per eseguire le prestazioni e corrisponde alla durata totale. Se le opzioni si attivano troppo tardi si fa una proroga.</div>', 'sez-date');
  const sicurezza = sez('Sicurezza', (errori.sicurezza ? campoErr('Documento sulla sicurezza', '', errori.sicurezza, { larghezza: 740 }) : tendina('Documento sulla sicurezza', lavori ? 'PSC specifico' : incarico ? 'Informativa per servizi di natura intellettuale' : 'DUVRI semplificato (forniture con posa e manutenzione di attrezzature)', { larghezza: 740 })) +
    (lavori || incarico ? '' : `<div class="riga" style="margin-top:6px">${ic('info_outline', 's18')}<span>Per forniture con posa e servizi non di natura intellettuale (es. manutenzione di attrezzature).</span></div>`), 'sez-sicurezza');
  const importi = sez('Importi', `<div class="riga wrap" style="gap:12px">` +
    campo('Importo a base d\'asta', '82.000,00', { larghezza: 360, helper: incarico ? 'Coincide con la parcella lorda da DM' : 'Al lordo dello sconto' }) +
    (incarico ? '' : segmenti(['Oneri esclusi', 'Oneri inclusi'], 0, { ui: 'scelta-oneri' })) + campo('Importo delle opzioni', '10.000,00', { larghezza: 360 }) + '</div>' +
    (incarico ? '' : rigaEtichetta('Oneri della sicurezza (non ribassabili)', segmenti(['€', '%'], 1) + campo('Percentuale', '5', { larghezza: 180 })) + valoreCalcolato('Oneri della sicurezza', '4.100,00 € (5.00% dell\'importo ribassabile, in aggiunta)')) +
    valoreCalcolato('Valore complessivo stimato', incarico ? '92.000,00 €' : '96.100,00 €') +
    rigaEtichetta('Sconto proposto (da riconfermare o migliorare sulla piattaforma)', segmenti(['€', '%', 'Offerta a PU'], 1) + campo('Percentuale', '8', { larghezza: 180 })) +
    valoreCalcolato('Sconto', '6.560,00 € (8.00%)') + valoreCalcolato('Importo contrattuale (scontato, oneri compresi, senza opzioni)', incarico ? '75.440,00 €' : '79.540,00 €') +
    (incarico ? '' : rigaEtichetta('Costo della manodopera', segmenti(['€', '%'], 1) + campo('Percentuale', '35', { larghezza: 180 })) + valoreCalcolato('Manodopera', '30.135,00 € (35.00% di base + oneri)')) +
    tendina('IVA', lavori ? '10%' : '22%', { larghezza: 180 }) +
    '<div class="t-bs" style="margin-top:6px">Gli importi devono essere coerenti con il preventivo: se non lo sono la procedura segue gli importi del modulo e il preventivo va a protocollo così com\'è.</div>', 'sez-importi');
  const preventivi = sez('Preventivi', rigaEtichetta('Sono stati richiesti più preventivi?', segmenti(['Sì', 'No'], 1)) +
    (errori.allegati ? `<div class="err">${errori.allegati}</div>` : lt({ denso: true, lead: ic('picture_as_pdf_outlined'), titolo: 'Preventivo Edilcoperture Valleverde.pdf', sotto: 'Preventivo', trail: iconBtn('open_in_new', 'Apri in una nuova scheda') + iconBtn('download', 'Scarica') + (ro ? '' : iconBtn('delete_outline', 'Togli')) })) +
    `<div class="riga" style="gap:8px" data-ui="controllo-importi"><span style="flex:1">${errori.allegati ? 'Controllo degli importi: allega il preventivo' : `<b>Importi coerenti con il preventivo (controllo del 22/12, ore 12:47)</b><br>Importi individuati nel preventivo: 82.000,00 € · ${incarico ? '' : '4.100,00 € · '}${incarico ? '75.440,00' : '79.540,00'} €`}</span>${ro ? '' : btn('text', 'Compila gli importi dal preventivo', { icona: 'auto_awesome', dis: !!errori.allegati })}${btn('text', 'Controlla gli importi con AURA', { icona: 'fact_check_outlined', dis: !!errori.allegati })}</div>`,
    'sez-preventivi', ro ? '' : btn('text', 'Allega il preventivo', { icona: 'attach_file' }) + btn('text', 'Altri preventivi', { icona: 'post_add' }));
  const nome = 'Edilcoperture Valleverde S.r.l.';
  const dich = (testo, on, err) => `<div class="riga" style="align-items:flex-start;padding:6px 0">${check(on, ro)}<div><div>${esc(testo)}</div>${err ? `<div class="err t-bs">${err}</div>` : ''}</div></div>`;
  const operatore = sez('Operatore economico e dichiarazioni', `<div class="riga wrap" style="gap:12px">${campo('Operatore economico (ragione sociale)', nome, { larghezza: 360, suffisso: ro ? undefined : 'arrow_drop_down', helper: ro ? undefined : `Prima chi ha già contratti della categoria ${cat}` })}${campo('Partita IVA (facoltativa)', '01234560543', { larghezza: 200 })}` +
    `${campo('Codice fiscale (facoltativo)', '', { larghezza: 220 })}</div>` +
    dich(`L'operatore economico ${nome} è in possesso di documentate esperienze pregresse idonee all'esecuzione delle prestazioni contrattuali.`, true) +
    dich(`Il preventivo dell'operatore economico ${nome} per l'importo di ${incarico ? '75.440,00' : '79.540,00'} € (al netto dello sconto, oneri della sicurezza compresi, opzioni escluse) è stato valutato e ritenuto congruo in relazione alle prestazioni da eseguire e al valore di mercato desunto da attività similari.`, !errori.dichiara_congruita, errori.dichiara_congruita) +
    campo('Note per l\'ufficio (facoltative)', '', { larghezza: 740 }), 'sez-operatore');
  return prestazione + preventivi + datiLavori + oggetto + date + sicurezza + importi + operatore;
}

function campoCpv(o = {}) {
  return `<div class="campo blocco multi" style="align-items:flex-start" data-ui="campo-cpv"><span class="lab">Codice CPV</span><div style="flex:1">` +
    `<div class="grassetto">45261420-4  Lavori di impermeabilizzazione</div><div class="t-bs var" style="white-space:normal">${esc(AFF.percorso)}</div></div>` +
    `${iconBtn('clear', 'Togli il codice')}${btn('text', 'Scegli', { icona: 'account_tree_outlined', ui: 'scegli-cpv' })}</div>`;
}

function schedaAttivatore(st) {
  const simili = st.p.stato === 'simili'
    ? `<div class="card" style="background:var(--error-container);margin:8px 0" data-ui="titoli-simili"><div style="padding:8px">Titoli simili: rendilo più preciso</div>` +
      [['78%', 'Lavori di impermeabilizzazione della copertura del Padiglione B – Presidio di Valleverde', 'Contratto 25L14'], ['64%', 'Rifacimento della copertura del Padiglione A del Presidio di Valleverde', 'Affidamento in corso']]
        .map(([p, t, s]) => lt({ denso: true, lead: `<b>${p}</b>`, titolo: t, sotto: s })).join('') + '</div>' : '';
  const creato = st.p.stato === 'creato';
  return sezione('Attivazione (ufficio amministrativo)', `<div>${creato ? 'Assegnato a Francesca Pini (preso da Francesca Pini)' : 'Assegnato a Francesca Pini (preso da Francesca Pini)'}</div><div style="height:8px"></div>` +
    campo(`Oggetto completo${creato || st.p.stato === 'cpv' || st.p.stato === 'ccnl' ? ' – confermato' : ''}`, AFF.titolo, { blocco: true, multi: true, ui: 'titolo-affidamento' }) +
    `<div class="riga wrap" style="margin-top:12px;gap:8px">${campo('Oggetto compatto (nome della cartella)', 'ImpermCopertPadA', { larghezza: 420, helper: 'Proposto da AURA: lettere, cifre e «_», senza spazi né accenti' })}${btn('text', 'Proposta di AURA', { icona: 'auto_awesome' })}</div>` +
    `<div class="riga wrap" style="margin-top:4px">${btn('text', 'Titoli simili', { icona: 'compare_arrows', ui: 'titoli-simili-btn' })}${btn('tonal', 'Conferma l\'oggetto', { icona: 'check', ui: 'conferma-titolo' })}</div>${simili}` +
    `<div class="riga wrap" style="gap:8px;margin-top:12px"><span>CPV proposto dal RUP: 45261420-4</span><b>confermato</b></div><div style="height:8px"></div>${campoCpv()}` +
    `<div class="riga wrap" style="gap:8px;margin-top:8px" data-ui="cpv-secondari"><span>CPV secondari:</span>${chip('45261900-3', { chiudi: true })}${btn('text', 'Aggiungi CPV secondario', { icona: 'add', ui: 'aggiungi-cpv-secondario' })}</div>` +
    `<div style="height:12px"></div><div class="campo-wrap con-helper" style="display:block"><div class="campo blocco" data-ui="campo-ccnl"><span class="lab">CCNL applicato</span><span class="val">F015 — CCNL per i lavoratori dipendenti delle imprese artigiane e delle piccole e medie imprese industriali dell'edilizia e affini</span>${iconBtn('clear', 'Togli il CCNL')}${iconBtn('manage_search', 'Scegli il CCNL')}` +
    `<span class="helper">Codice del CNEL: scegli fra le proposte di AURA, cerca o sfoglia per settore</span></div></div>`, '', { ui: 'sez-attivazione' });
}

function dialogoCpv(st) {
  const tab = st.p.tab || 'proposte';
  const schede = barraSchede([{ chiave: 'proposte', icona: 'auto_awesome', testo: 'Proposte di AURA' }, { chiave: 'cerca', icona: 'search', testo: 'Cerca' }, { chiave: 'albero', icona: 'account_tree_outlined', testo: 'Albero' }], tab, { guida: false, equa: true, ui: 'schede-cpv' });
  let corpo;
  const grigia = (c, d, motivo) => `<div class="lt denso" style="opacity:.6" data-ui="cpv-non-selezionabile"><div class="corpo"><div class="tt">${c}  ${esc(d)}</div><div class="st">Non selezionabile: ${esc(motivo)}</div></div></div>`;
  if (tab === 'albero') {
    const briciole = ['Divisioni', '45 Lavori di costruzione', '452 Lavori per la costruzione completa o parziale e ingegneria civile', '4526 Lavori di copertura ed altri lavori speciali di costruzione', '45261 Costruzione e lavori connessi di ossature e coperture']
      .map((t, i, a) => `<span class="${i === a.length - 1 ? '' : 'link'}">${esc(t)}</span>`).join(ic('chevron_right', 's18'));
    const voce = ([c, d, liv, ok, figli], sel) => `<div class="lt denso ${sel ? 'sel' : ''}"${sel ? ' data-ui="cpv-evidenziato"' : ''}><div class="corpo"><div class="tt">${c}  ${esc(d)}</div><div class="st">${liv}</div></div>` +
      `<div class="trail">${ok ? btn('text', 'Scegli') : ''}${figli ? iconBtn('chevron_right', `Apri (${figli})`) : ''}</div></div>`;
    corpo = `<div class="riga wrap t-bs" style="padding:8px 12px;gap:2px;color:var(--primary)" data-ui="briciole-cpv">${briciole}</div>` +
      lt({ denso: true, lead: ic('subdirectory_arrow_left'), titolo: 'Scegli «45261000-4 Costruzione e lavori connessi di ossature e coperture»' }) +
      AFF.albero.map((v, i) => voce(v, i === 4)).join('');
  } else if (tab === 'cerca') {
    corpo = `<div class="riga" style="padding:12px">${campo('Parola chiave o codice', 'lattoneria', { stile: 'flex:1' })}${btn('filled', 'Cerca')}</div>` +
      `<div class="riga" style="padding:0 12px">${check(true)}<span>Solo codici della natura «Lavori»</span></div>` +
      lt({ denso: true, titolo: '45261300-7  Lavori di lattoneria e posa di grondaie', sotto: '45 Lavori di costruzione › 452 … › 45261 Costruzione e lavori connessi di ossature e coperture', trail: btn('text', 'Scegli') }) +
      grigia('45261310-0', 'Lavori di lattoneria', 'codice con cifra di controllo -0: non accettato da alcune piattaforme regionali di e-procurement') +
      lt({ denso: true, titolo: '45261320-3  Posa di grondaie', sotto: '45 Lavori di costruzione › 452 … › 452613 Lavori di lattoneria e posa di grondaie', trail: btn('text', 'Scegli') });
  } else {
    corpo = `<div class="riga" style="justify-content:flex-end;padding:4px 12px">${btn('text', 'Ricalcola', { icona: 'refresh' })}</div>` + AFF.cpv.map(([c, d, p, m, parole], i) => card(
      `<div class="riga" style="align-items:flex-start"><div style="flex:1"><div class="grassetto">${c}  ${esc(d)}</div><div class="t-bs var">${esc((c.startsWith('452619') && c !== '45261900-3' ? AFF.percorso.split(' › ').slice(0, 4).concat(['452619 Lavori di riparazione e manutenzione di tetti']) : AFF.percorso.split(' › ').slice(0, c === '45261900-3' ? 4 : 5)).join(' › '))}</div>` +
      `<div class="t-bm" style="margin-top:4px">${esc(m)}</div><div class="riga wrap" style="gap:4px;margin-top:4px">${parole.map(x => chip(x, { compatto: true })).join('')}</div>` +
      `<div style="height:4px;background:var(--secondary-container);border-radius:2px;margin-top:6px"><div style="height:4px;width:${Math.round(p * 100)}%;background:var(--primary);border-radius:2px"></div></div></div>${btn('filled', 'Scegli')}</div>`,
      { stile: `margin:6px 12px;${i === 0 ? 'background:var(--secondary-container)' : ''}` })).join('');
  }
  const avviso = 'Verificare che il codice sia coerente con l\'oggetto del contratto, nella descrizione e nei livelli superiori dell\'albero (comunicato ANAC del 9/5/2023): forniture = divisioni 03-44 e 48, lavori = 45, servizi = 50-98. Si scelgono solo categorie e sottocategorie (non i codici «-0», che alcune piattaforme regionali di e-procurement non accettano).';
  return dialogo('Scelta del codice CPV – Lavori', `<div class="col" style="height:100%">${schede}<div class="scorre">${corpo}</div><div class="t-bs" style="padding:8px 12px 0">${esc(avviso)}</div></div>`,
    btn('text', 'Annulla'), { larghezza: 900, stile: 'height:720px', ui: 'dialogo-cpv' });
}

function dialogoCcnl() {
  const segno = { preventivo: ['description_outlined', 'Indicato nel preventivo'], principale: ['verified_outlined', 'CGIL, CISL, UIL'], settore: ['category_outlined', 'Di settore'] };
  const voci = AFF.ccnl.map(([c, t, s, m]) => `<div class="lt tre"><div class="lead"><span class="avatar" style="background:var(--primary-container);color:var(--on-primary-container)">${c[0]}</span></div>` +
    `<div class="corpo"><div class="tt">${c} — ${esc(t)}</div><div class="st t-bs">${c[0] === 'B' ? 'Chimici' : 'Edilizia, legno e arredamento'}</div>` +
    `<div class="riga wrap" style="gap:8px">${s.map(k => `<span class="riga t-ls" style="gap:2px">${ic(segno[k][0], 's16', 'color:var(--primary)')}${segno[k][1]}</span>`).join('')}</div><div class="st" style="margin-top:4px">${esc(m)}</div></div>` +
    `<div class="trail">${ic('chevron_right')}</div></div>`).join('');
  const schede = barraSchede([{ chiave: 'proposte', icona: 'auto_awesome_outlined', testo: 'Proposte di AURA' }, { chiave: 'cerca', icona: 'search', testo: 'Cerca' }, { chiave: 'settore', icona: 'account_tree_outlined', testo: 'Per settore' }], 'proposte', { guida: false, equa: true });
  return dialogo('', `<div class="col" style="height:100%"><div class="riga"><div class="t-tl" style="flex:1;color:var(--on-surface)">Contratto collettivo (CCNL)</div>${chip('Attuale: F015')}</div>` +
    `<div style="margin:4px 0 8px">Il CCNL deve riguardare l'attività svolta dai lavoratori nell'appalto ed essere firmato dalle organizzazioni comparativamente più rappresentative (art. 11 d.lgs. 36/2023). Se il preventivo non lo dice, si può verificare con l'impresa.</div>` +
    `${schede}<div class="scorre">${voci}</div><div class="riga" style="padding-top:8px">${btn('text', 'Non applicabile', { icona: 'do_not_disturb_alt_outlined', ui: 'ccnl-non-applicabile' })}<span style="flex:1"></span>${btn('text', 'Annulla')}</div></div>`,
    '', { larghezza: 860, stile: 'height:700px', ui: 'dialogo-ccnl' });
}

function paginaAffidamenti(st) {
  const attivatore = st.p.vista === 'attivatori';
  const sopra = [];
  if (st.p.stato === 'dl') {
    sopra.push({ ancora: 'campo-dl', html: `<div class="menu" data-ui="menu-persone" style="width:360px">` + AFF.persone.map(([n, s]) => lt({ denso: true, titolo: n, sotto: s })).join('') + '</div>' });
  }
  if (st.p.stato === 'soa') {
    const voce = (c, n, on) => `<div class="riga" style="padding:6px 8px">${check(on)}<span>${c} – ${esc(n)}</span></div>`;
    sopra.push({ html: dialogo('Categorie OG/OS (una o più)', '<div class="t-ts" style="padding:8px">Le più frequenti</div>' +
      [['OG1', 'Edifici civili e industriali', 1], ['OG11', 'Impianti tecnologici', 0], ['OS28', 'Impianti termici e di condizionamento', 0], ['OS30', 'Impianti interni elettrici, telefonici, radiotelefonici e televisivi', 0]].map(([c, n, on]) => voce(c, n, on)).join('') +
      '<div class="divisore"></div><div class="t-ts" style="padding:8px">Elenco completo</div>' +
      [['OG1', 'Edifici civili e industriali', 1], ['OG2', 'Restauro e manutenzione dei beni immobili sottoposti a tutela', 0], ['OG3', 'Strade, autostrade, ponti, viadotti, ferrovie, metropolitane', 0], ['OS8', 'Opere di impermeabilizzazione', 1]].map(([c, n, on]) => voce(c, n, on)).join(''),
      btn('text', 'Annulla') + btn('filled', 'Conferma'), { larghezza: 600, ui: 'dialogo-soa' }) });
  }
  if (st.p.stato === 'da_completare') {
    sopra.push({ html: dialogo('Da completare prima dell\'invio', [['Sicurezza', 'Scegli il documento sulla sicurezza'], ['Preventivo allegato', 'Allega il preventivo'], ['Dichiarazione di congruità', 'Obbligatoria']]
      .map(([t, s]) => lt({ denso: true, lead: ic('error_outline', '', 'color:var(--error)'), titolo: t, sotto: s })).join(''), btn('filled', 'Ho capito'), { larghezza: 560, ui: 'dialogo-da-completare' }) });
  }
  if (st.p.stato === 'cpv') sopra.push({ html: dialogoCpv(st) });
  if (st.p.stato === 'ccnl') sopra.push({ html: dialogoCcnl() });
  const stato = attivatore ? (st.p.stato === 'creato' ? 'Contratto creato' : 'Preso in carico') : (st.p.stato === 'da_completare' ? 'Bozza' : 'Bozza');
  const testa = `<div class="riga wrap" style="padding:8px 8px 0;gap:12px">${chip(stato)}${st.p.stato === 'creato' ? '<span>Contratto 26L11 – 26L11_ImpermCopertPadA</span>' : ''}</div>`;
  const avvisi = attivatore && st.p.stato === 'creato' ? lt({ denso: true, lead: ic('info_outline'), titolo: 'Cartella creata con 01_Istruttoria: riepilogo del modulo, dichiarazioni di RUP e DL, preventivo' }) : '';
  const corpo = `<div class="scorre" style="padding:8px">${avvisi}${attivatore ? schedaAttivatore(st) : ''}${schedaRup(st, attivatore)}</div>`;
  const pulsanti = attivatore
    ? `<div class="riga wrap" data-ui="pulsanti-attivatore">${btn('outlined', 'Salva', { dis: st.p.stato === 'creato' })}${btn('outlined', 'Prendi in carico', { icona: 'pan_tool_outlined', dis: st.p.stato === 'creato' })}${btn('outlined', 'Assegna a collega', { icona: 'forward_to_inbox', dis: st.p.stato === 'creato' })}` +
      `${btn('outlined', 'Respingi', { icona: 'undo', dis: st.p.stato === 'creato' })}${btn('filled', 'Crea contratto', { icona: 'task_alt', ui: 'crea-contratto', dis: st.p.stato === 'creato' })}</div>`
    : `<div class="riga wrap" data-ui="pulsanti-rup">${btn('outlined', 'Salva', { icona: 'save_outlined', ui: 'salva-affidamento' })}${btn('filled', 'Invia all\'ufficio', { icona: 'send', ui: 'invia-affidamento' })}${btn('text', 'Elimina la bozza', { icona: 'delete_outline' })}</div>`;
  const destra = `<div class="col" style="flex:1;min-width:0;min-height:0" data-ui="scheda-affidamento">${testa}${corpo}<div class="divisore"></div><div style="padding:8px">${pulsanti}</div></div>`;
  return { html: `<div class="riga" style="flex:1;min-height:0;align-items:stretch;gap:0">${elencoAffidamenti(st, attivatore)}${destra}</div>`, sopra };
}

/** Amministrazione → Organizzazione → Destinatari delle e-mail (destinatari_email.dart). */
function dialogoDestinatari() {
  const utenti = [['Francesca Pini', 'f.pini@ausl-esempio.it', true, 'FP'], ['Andrea Moretti', 'a.moretti@ausl-esempio.it', true, 'AM'], ['Giulia Bianchi', 'g.bianchi@ausl-esempio.it', false, null],
    ['Marco Ferretti', 'm.ferretti@ausl-esempio.it', false, null], ['Laura Conti', 'l.conti@ausl-esempio.it', false, null]];
  return dialogo('Destinatari delle e-mail di AURA', `<div class="on t-tm">Attivatori</div><div>Ricevono l'avviso che un affidamento preparato da un RUP (Contratti → Nuovi affidamenti) è completo e lo attivano come contratto: titolo, CPV, CCNL, creazione.</div>` +
    `<div style="font-style:italic;margin:4px 0">Ricevono 2 utenti scelti</div>` +
    utenti.map(([n, e, on, s]) => `<div class="riga" style="padding:4px 0">${check(on)}<div style="flex:1"><div class="on">${n}</div><div class="t-bs">${e}</div></div>${btn('text', `Sigla: ${s || '—'}`)}</div>`).join('') +
    `<div class="riga" style="justify-content:flex-end">${btn('filled', 'Salva')}</div><div class="divisore" style="margin-top:8px"></div>`, btn('text', 'Chiudi'), { larghezza: 640, ui: 'dialogo-destinatari' });
}

/** Archivi → Aggiornamenti → Fonti: riquadri «Contratti collettivi (CNEL)» e «Vocabolario CPV». */
function riquadriFontiContratti() {
  const ccnl = sezione('Contratti collettivi (CNEL)', `<div>Elenco dei contratti collettivi nazionali dell'Archivio del CNEL (codice alfanumerico unico, firmatari, scadenze, attività ATECO per le stazioni appaltanti), usato per proporre il CCNL degli affidamenti. Se il server non raggiunge il sito del CNEL, scaricare i file Excel dalla pagina qui sotto e caricarli con «Carica file del CNEL».</div>` +
    '<div style="margin-top:8px">Versione: aggiornamento al 30/11/2026 · 1.181 CCNL validi, 362 di settore, 4.987 collegamenti ATECO</div><div>Aggiornamento automatico: ogni 7 giorni</div>' +
    '<div class="t-bs var">www.cnel.it/archivio-contratti/informazioni-per-le-stazioni-appaltanti</div><div class="t-ts" style="margin-top:8px">Ultimi aggiornamenti</div>' +
    '<div>15/12/2026 · sito del CNEL · fatto · 1.181 CCNL validi, 0 aggiunti, 0 modificati, 0 ritirati · aggiornamento al 30/11/2026</div>' +
    '<div>08/12/2026 · sito del CNEL · fatto · 1.181 CCNL validi, 6 aggiunti, 41 modificati, 2 ritirati · aggiornamento al 30/11/2026</div>' +
    '<div class="t-bs" style="margin-top:8px">Fonte: CNEL – Archivio nazionale dei contratti collettivi di lavoro.</div>',
    iconBtn('refresh', 'Ricarica') + btn('text', 'Carica file del CNEL', { icona: 'upload_file' }) + btn('filled', 'Aggiorna ora', { icona: 'play_arrow' }), { ui: 'riquadro-ccnl' });
  const cpv = sezione('Vocabolario CPV', '<div>Codici del vocabolario comune per gli appalti (CPV 2008) usati per i contratti. Ogni mese AURA controlla se nel repository di AURA è pubblicata una versione più nuova e la importa; «Controlla ora» lo fa subito. Per le altre lingue si può caricare qui il file XML (o Excel) scaricato da TED, ted.europa.eu/it/simap/cpv.</div>' +
    '<div style="margin-top:8px">Versione: 2008 (2026-05-20) del 20/05/2026 · 9454 codici validi su 9454, 7608 selezionabili</div>' +
    '<div>Ultimo: 19/12/2026 · repository di AURA · 0 aggiunti, 0 modificati, 0 ritirati</div><div class="t-bs">Nessuna versione nuova nel repository di AURA</div>' +
    `<div class="riga" style="margin-top:4px"><span style="flex:1">Storico</span>${ic('expand_more')}</div>`,
    btn('filled', 'Carica il file di TED', { icona: 'upload_file' }) + btn('outlined', 'Controlla ora', { icona: 'sync', ui: 'controlla-cpv' }) + iconBtn('refresh', 'Ricarica'), { ui: 'riquadro-cpv' });
  return ccnl + cpv;
}
