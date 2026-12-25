// Amministrazione: profilo dell'ente, accesso (Active Directory e Keycloak), strutture, gruppi con Usa/Mostra/Inattivo,
// utenti, percorsi, collegamento al RAG, posta, stato dei servizi, riservatezza, registro IA, dati per gli atti, pacchetti.
'use strict';

const PERMESSI = { usa: ['check_circle', 'Usa', 'var(--usa)', '#35618E'], mostra: ['visibility_outlined', 'Mostra', 'var(--mostra)', '#0B7A35'], inattivo: ['block', 'Inattivo', 'var(--inattivo)', '#757575'], misto: ['tonality', 'Misto', 'var(--misto)', '#6A3D9A'] };

function cellaPermesso(p, principale, bloccato, pennello) {
  const [icona, testo, , hex] = PERMESSI[p];
  return `<span class="riga" style="gap:4px;padding:4px 8px;border-radius:16px;border:1px solid ${hex}80;background:${hex}${bloccato ? '08' : '0F'};font-size:12px;color:${hex};${principale ? 'font-weight:600' : ''}">` +
    `${ic(icona, 's16')}${testo}${bloccato ? ic('lock_outline', 's12') : pennello ? '' : ic('arrow_drop_down', 's16')}</span>`;
}

function paginaGruppi(st) {
  const gruppi = D.gruppi;
  // permessi di esempio per gruppo (Admin, Amministrativi, RUP, Tecnici, Energia, Provveditore, Visitatori)
  const tabella = {
    home: ['usa', 'usa', 'usa', 'usa', 'usa', 'usa', 'usa'], patrimonio: ['usa', 'mostra', 'misto', 'misto', 'mostra', 'mostra', 'mostra'],
    affitti: ['usa', 'inattivo', 'inattivo', 'inattivo', 'inattivo', 'inattivo', 'inattivo'],
    bim: ['usa', 'mostra', 'usa', 'usa', 'mostra', 'mostra', 'mostra'],
    contratti: ['usa', 'usa', 'misto', 'mostra', 'mostra', 'usa', 'inattivo'], atti: ['usa', 'usa', 'usa', 'misto', 'misto', 'usa', 'inattivo'],
    manutenzione: ['usa', 'inattivo', 'mostra', 'usa', 'mostra', 'inattivo', 'inattivo'], energia: ['usa', 'inattivo', 'mostra', 'mostra', 'usa', 'inattivo', 'inattivo'],
    archivi: ['usa', 'inattivo', 'inattivo', 'inattivo', 'inattivo', 'inattivo', 'inattivo'], trasparenza: ['usa', 'misto', 'mostra', 'inattivo', 'inattivo', 'mostra', 'inattivo'],
    strumenti: ['usa', 'usa', 'usa', 'usa', 'usa', 'usa', 'usa'], amministrazione: ['usa', 'inattivo', 'inattivo', 'inattivo', 'inattivo', 'inattivo', 'inattivo'],
  };
  const schedePatr = { mappa: ['usa', 'mostra', 'usa', 'usa', 'mostra', 'mostra', 'mostra'], identifica: ['usa', 'inattivo', 'usa', 'usa', 'inattivo', 'inattivo', 'inattivo'], ambiti: ['usa', 'mostra', 'mostra', 'mostra', 'mostra', 'mostra', 'mostra'],
    comuni: ['usa', 'mostra', 'mostra', 'mostra', 'mostra', 'mostra', 'mostra'], sedi: ['usa', 'mostra', 'usa', 'usa', 'mostra', 'mostra', 'mostra'], padiglioni: ['usa', 'mostra', 'usa', 'usa', 'mostra', 'mostra', 'mostra'],
    catasto: ['usa', 'mostra', 'usa', 'mostra', 'mostra', 'mostra', 'mostra'], visure: ['usa', 'inattivo', 'usa', 'mostra', 'inattivo', 'inattivo', 'inattivo'], rendicontazioni: ['usa', 'inattivo', 'inattivo', 'inattivo', 'inattivo', 'inattivo', 'inattivo'] };
  const aperte = (st.p.aperte || 'patrimonio').split(',');
  const LV = 260, LG = 128;
  const riga = (voce, celle, o = {}) => `<div class="riga" style="gap:0;min-height:${o.h || 44}px;${o.sfondo ? `background:${o.sfondo}` : ''}"${o.ui ? ` data-ui="${o.ui}"` : ''}><div style="width:${LV}px;flex:none">${voce}</div>` +
    celle.map(c => `<div style="width:${LG}px;flex:none;display:flex;justify-content:center;padding:0 4px">${c}</div>`).join('') + '</div>';
  const intest = riga(`<div class="t-ts" style="padding:8px">Voce del menu</div>`, gruppi.map(g => `<div style="text-align:center"><div class="riga" style="justify-content:center;gap:0"><b>${g[0]}</b>${ic('more_vert', 's18')}</div><div class="t-bs">${g[1]} utenti</div><div class="t-bs var">${g[2]}</div></div>`), { h: 100 });
  let righe = '';
  for (const v of VOCI) {
    const sch = schedeDi(v.chiave);
    const aperta = aperte.includes(v.chiave);
    const nc = v.chiave === 'archivi' || v.chiave === 'patrimonio';
    righe += riga(`<div class="riga" style="gap:4px;padding:10px 4px">${sch.length ? ic(aperta ? 'expand_more' : 'chevron_right', 's20') : '<span style="width:20px"></span>'}<span class="grassetto">${v.etichetta}${sch.length ? ` (${sch.length})` : ''}</span>` +
      (nc ? `<span data-tip="Alcune schede non sono configurate">${ic('build_circle_outlined', 's16', 'color:var(--non-configurata)')}</span>` : '') + '</div>',
      tabella[v.chiave].map((p, i) => cellaPermesso(p, true, i === 0, st.p.pennello)), { sfondo: 'var(--sc-low)', ui: `riga-${v.chiave}` }) + '<div class="divisore"></div>';
    if (aperta) {
      for (const s of sch) {
        const perm = (v.chiave === 'patrimonio' ? schedePatr[s.chiave] : tabella[v.chiave].map(p => p === 'misto' ? 'mostra' : p)) || tabella[v.chiave];
        righe += riga(`<div class="riga" style="padding-left:36px;gap:4px">${esc(s.testo)}${s.stato === 'nc' ? ic('build_circle_outlined', 's16', 'color:var(--non-configurata)') : ''}</div>`, perm.map((p, i) => cellaPermesso(p, false, i === 0, st.p.pennello)), { ui: `riga-${v.chiave}-${s.chiave}` });
      }
      righe += '<div class="divisore"></div>';
    }
  }
  const legenda = [...Object.values(PERMESSI).map(([i, n, c]) => [i, n, c, { Usa: 'la funzione si vede e si usa per intero', Mostra: 'si vede in consultazione (filtri, ricerche e viste), senza modifiche né esportazioni', Inattivo: 'la voce non compare', Misto: 'le schede della voce hanno permessi diversi' }[n]]),
    ['build_circle_outlined', 'Arancio', 'var(--non-configurata)', 'accanto al nome: funzione non ancora configurata (vedi il «?» della voce)']];
  const pennello = st.p.pennello;
  const sezioneTesta = sezione('Gruppi e permessi sulle voci del menu', `<div>Ogni utente fa parte di un solo gruppo (Amministrazione → Organizzazione → Utenti). Nelle colonne i gruppi, nelle righe le voci del menu verticale: aprile per vedere le schede della loro barra. Il valore scelto su una voce vale per tutte le sue schede; «Misto» vuol dire che le schede hanno valori diversi. Le modifiche si salvano subito e valgono dal prossimo accesso (o ricaricamento della pagina) degli utenti del gruppo. Admin ha sempre tutto.</div>` +
    `<div class="riga wrap" style="gap:4px 16px;margin-top:8px" data-ui="legenda-permessi">${legenda.map(([i, n, c, s]) => `<span class="riga" style="gap:4px">${ic(i, 's16', `color:${c}`)}<span>${n}: ${s}</span></span>`).join('')}</div>` +
    `<div class="riga wrap" style="margin-top:8px">${btn('filled', 'Nuovo gruppo', { icona: 'group_add_outlined' })}${btn('outlined', 'Destinatari delle e-mail', { icona: 'mark_email_read_outlined', ui: 'destinatari-email' })}${btn('outlined', 'Espandi tutto', { icona: 'unfold_more' })}${btn('outlined', 'Comprimi tutto', { icona: 'unfold_less' })}<span style="width:16px"></span>` +
    ['usa', 'mostra', 'inattivo'].map(k => { const [i, n, , hex] = PERMESSI[k]; const on = pennello === k; return `<button class="btn outlined con-icona" data-ui="pennello-${k}" style="border:${on ? 2 : 1}px solid ${hex};color:${on ? '#fff' : hex};${on ? `background:${hex}` : ''}">${ic(i)}<span>${n}</span></button>`; }).join('') + '</div>' +
    (pennello ? `<div class="t-bs" style="margin-top:8px;color:${PERMESSI[pennello][3]}">Modalità «${PERMESSI[pennello][1]}»: clic su una cella, o tieni premuto e trascina per scegliere un rettangolo di voci e gruppi; al rilascio il valore si salva. Una voce principale vale per tutte le sue schede; Admin non cambia. Esc o un nuovo clic sul pulsante per uscire.</div>` : ''), '', { ui: 'sezione-gruppi' });
  const sopra = [];
  if (st.p.stato === 'destinatari') sopra.push({ html: dialogoDestinatari() });
  if (st.p.stato === 'menu_cella') sopra.push({ ancora: 'riga-patrimonio-visure', lato: 'sotto', html: menu(Object.entries(PERMESSI).filter(([k]) => k !== 'misto').map(([k, [i, n, , hex]]) => ({ testo: n, icona: i, colore: hex, sel: k === 'mostra' })), {}, { ui: 'menu-permesso', larghezza: 150 }) });
  return { html: `<div class="scorre pad">${sezioneTesta}${card(`<div style="width:${LV + LG * gruppi.length}px">${intest}<div class="divisore"></div>${righe}</div>`, { stile: 'padding:8px;overflow:auto', ui: 'matrice-permessi' })}</div>`, sopra };
}

function paginaAccesso() {
  const campoH = (et, val, aiuto, o = {}) => `<div style="margin-bottom:${aiuto ? 30 : 12}px">${campo(et, val, { blocco: true, su: 'card', helper: aiuto, ...o })}</div>`;
  const sw = (t, s, on) => `<div class="riga" style="align-items:flex-start;padding:8px 0"><div style="flex:1"><div class="t-bl">${t}</div><div class="t-bm var">${s}</div></div>${interruttore(on)}</div>`;
  return `<div class="scorre pad" style="max-width:1000px">` +
    sezione('Modi di accesso', sw('Utenti dell\'applicazione', 'Utente e password gestiti qui (scheda Utenti), per chi non è in Active Directory', true) +
      sw('Keycloak', 'Accesso unico (OpenID Connect) con il pulsante "Accedi con Keycloak"', true) + sw('Active Directory dell\'ente', 'Credenziali di rete; al primo accesso l\'utente entra in Visitatori', true), '', { ui: 'modi-accesso' }) +
    sezione('Keycloak', sw('Usa la configurazione dell\'installazione', 'Variabili KEYCLOAK_ISSUER, KEYCLOAK_CLIENT_ID e KEYCLOAK_CLIENT_SECRET del server', false) + '<div style="height:12px"></div>' +
      campoH('Issuer (indirizzo del realm)', 'https://sso.ausl-esempio.it/realms/aziendale', 'Es. https://sso.ente.it/realms/aziendale') + campoH('Client ID', 'aura', 'Client "confidential" creato nel realm per AURA') +
      campoH('Client secret', '', 'Già impostato: lascia vuoto per non cambiarlo. Si salva cifrato.', { hint: '••••••••' }) + campoH('Scope', 'openid profile email', 'openid è sempre incluso') + campoH('Testo del pulsante di accesso', 'Accedi con l\'account aziendale') +
      `<div class="t-bs" style="margin-bottom:8px">Realm: https://sso.ausl-esempio.it/realms/aziendale · client: aura</div>${btn('outlined', 'Prova il collegamento', { icona: 'wifi_tethering', ui: 'prova-keycloak' })}`, '', { ui: 'sezione-keycloak' }) +
    sezione('Active Directory', campoH('Indirizzo del server', 'ldaps://dc01.ausl-esempio.local', 'Es. ldaps://dc.ente.local (ldaps: connessione cifrata)') + campoH('Dominio', 'ausl-esempio.local', 'Per l\'accesso come utente@dominio, es. ente.local') +
      campoH('Base DN', 'OU=Utenti,DC=ausl-esempio,DC=local', 'Dove cercare gli utenti, es. DC=ente,DC=local') +
      `<div style="margin-bottom:46px">${campo('Certificato della CA (PEM)', '-----BEGIN CERTIFICATE-----<br>MIIDdzCCAl+gAwIBAgIQ…<br>-----END CERTIFICATE-----', { blocco: true, multi: true, html: true, su: 'card', helper: 'Certificato dell\'autorità che ha firmato quello del domain controller. Vuoto: CA di sistema.' })}</div>` +
      campoH('Attesa massima (secondi)', '10') + sw('Verifica il certificato del server', 'Disattivare solo per prove: senza verifica non è garantito di parlare con il vero domain controller', true) +
      `<div style="height:8px"></div>${btn('outlined', 'Prova con un account', { icona: 'person_search', ui: 'prova-ad' })}`, '', { ui: 'sezione-ad' }) +
    `<div class="riga" style="justify-content:flex-end">${btn('filled', 'Salva', { icona: 'save_outlined' })}</div></div>`;
}

function paginaStatoServizi() {
  const asp = { ok: ['check_circle', '#388E3C', 'Funziona'], avviso: ['warning_amber', '#EF6C00', 'Da controllare'], errore: ['error', '#D32F2F', 'Non funziona'], nc: ['remove_circle_outline', '#607D8B', 'Non configurato'] };
  const conta = { ok: 0, avviso: 0, errore: 0, nc: 0 };
  D.servizi.forEach(([, v]) => v.forEach(([, s]) => conta[s]++));
  const imp = {
    'Spazio dell\'archivio': ['Con l\'archivio pieno non si caricano atti, documenti e allegati.', 'Libera spazio sul disco dell\'archivio (ARCHIVIO_DIR) o ampliane il volume.', 'Liberi 38 GB su 500 GB (7,6%)'],
    'Modello esterno (facoltativo)': ['È facoltativo: senza, AURA usa solo il modello aziendale e nessun testo esce dall\'azienda.', 'Controlla le impostazioni LLM_ESTERNO_* nel file .env.', 'Risponde in 2,4 s (lento)'],
    'Server MCP: Contratti pubblici (ANAC)': ['Senza questo server non funzionano le funzioni che usano i suoi strumenti.', 'Facoltativo: attivalo in Archivi → Server MCP se serve.', 'Disattivato'],
  };
  return `<div class="scorre pad">` + sezione('Stato dei servizi', `<div>Verifica i servizi da cui dipende AURA e spiega che cosa non funziona se uno manca e che cosa fare. Controllato il 19/12/2026 alle 09:40.</div>` +
    `<div class="riga wrap" style="gap:16px;margin-top:8px">${Object.entries(conta).map(([k, n]) => `<span class="riga" style="gap:6px">${ic(asp[k][0], 's20', `color:${asp[k][1]}`)}${asp[k][2]}: ${n}</span>`).join('')}</div>`, btn('tonal', 'Controlla di nuovo', { icona: 'refresh' }), { ui: 'riepilogo-servizi' }) +
    D.servizi.map(([gruppo, voci]) => sezione(gruppo, voci.map(([n, s]) => {
      const [i, c, e] = asp[s]; const x = imp[n];
      return `<div class="riga" style="align-items:flex-start;padding:8px 0;gap:16px">${ic(i, '', `color:${c}`)}<div style="flex:1"><div class="grassetto">${esc(n)}</div><div style="color:${c};font-size:13px">${e}</div>` +
        (x ? `<div class="var">${esc(x[0])}</div><div><b>Cosa fare: </b>${esc(x[1])}</div><div>${esc(x[2])}</div>` : `<div class="t-bs var">Durata del controllo: ${[12, 38, 7, 410, 95, 22][n.length % 6]} ms</div>`) + '</div></div>';
    }).join(''))).join('') + '</div>';
}

function paginaRiservatezza() {
  return `<div class="scorre pad" style="max-width:1100px">` +
    sezione('Modalità del controllo delle uscite', `<div>Prima di mandare un testo fuori dall'ente (modello esterno, server MCP esterni, altri servizi) AURA cerca i dati personali e decide se il testo può uscire.</div><div style="height:12px"></div>` +
      segmenti(['Rigida', 'Bilanciata', 'Aperta'], 1, { ui: 'modalita-uscite' }) +
      `<div class="col" style="gap:4px;margin-top:12px">${[['Rigida: non esce nessun testo con dati rilevati, forti o deboli.', false], ['Bilanciata: i dati forti (codici fiscali, IBAN, marcature «riservato») non escono; per quelli deboli (email, telefoni, POD, termini sanitari...) serve una conferma, che nei lavori automatici non c\'è.', true], ['Aperta: non escono solo i testi marcati come riservati e quelli con codici fiscali o IBAN.', false]]
        .map(([t, on]) => `<div class="riga" style="align-items:flex-start;gap:8px">${ic(on ? 'radio_button_checked' : 'radio_button_unchecked', 's18')}<span>${t}</span></div>`).join('')}</div>`) +
    sezione('Modelli linguistici', lt({ lead: ic('dns_outlined'), titolo: 'Modello interno (gateway dell\'ente)', sotto: 'qwen3-32b · configurato · i testi restano nella rete dell\'ente', stile: 'padding-left:0' }) +
      lt({ lead: ic('public'), titolo: 'Modello esterno', sotto: 'configurato · usato solo per i testi che il controllo delle uscite lascia passare', stile: 'padding-left:0' })) +
    sezione('Pseudonimizzazione verso il modello esterno', `<div>Quando un testo può andare al modello esterno, AURA sostituisce i dati personali con segnaposto coerenti ([PERSONA_01], [CODICE_FISCALE_01], [EMAIL_01]…) e rimette i valori veri nella risposta.</div>` +
      `<div class="riga" style="margin-top:8px"><span style="flex:1">Pseudonimizza i testi inviati al modello esterno</span>${interruttore(true)}</div>`) +
    sezione('Prova il riconoscitore', `${campo('Testo di prova (non viene salvato)', 'Il sig. Mario Verdi, nato a Todi, ha chiesto l\'accesso alla cartella clinica: rispondere a mario.verdi@example.com', { blocco: true, multi: true, su: 'card' })}` +
      `<div class="t-ts" style="margin-top:12px">Livello: RISERVATO</div><div>• persona (debole): Mario Verdi</div><div>• termine sanitario (debole): cartella clinica</div><div>• email (debole): mario.verdi@example.com</div>` +
      `<div style="margin-top:6px">Modalità bilanciata: chiedi conferma · rigida: blocca · aperta: consenti</div>`, btn('tonal', 'Prova', { icona: 'search' }) + btn('outlined', 'Pseudonimizza', { icona: 'masks' })) +
    sezione('Registro delle uscite', `<div class="riga wrap" style="gap:12px;margin-bottom:8px">${tendina('Esito', 'Tutti', { larghezza: 160, su: 'card' })}${tendina('Destinazione', 'Tutte', { larghezza: 200, su: 'card' })}${tendina('Periodo', 'Ultimi 7 giorni', { larghezza: 200, su: 'card' })}</div>` +
      tabella([{ t: 'Data e ora', w: 140 }, { t: 'Utente', w: 110 }, { t: 'Destinazione', w: 200 }, { t: 'Livello', w: 100 }, { t: 'Esito', w: 220 }],
        [['19/12/2026 08:57', 'm.ferretti', 'modello esterno', 'INTERNO', 'consentita (pseudonimi: 2)'], ['19/12/2026 08:12', 'automatico', 'Server MCP: Zornade', 'PUBBLICO', 'consentita'], ['18/12/2026 17:02', 's.galli', 'modello esterno', 'RISERVATO', 'bloccata: dati sanitari']]), '', { stile: 'display:flex;flex-direction:column' }) + '</div>';
}

function paginaRegistroIa(st) {
  const cols = [{ t: 'Data e ora', w: 140 }, { t: 'Utente', w: 110 }, { t: 'Funzione', w: 200 }, { t: 'Compito', w: 190 }, { t: 'Oggetto', w: 140 }, { t: 'Modello', w: 140 }, { t: 'Destinazione', w: 110 },
    { t: 'Livello', w: 80 }, { t: 'Pseudonimi', w: 100 }, { t: 'Car. inviati', w: 100, num: 1 }, { t: 'Car. ricevuti', w: 100, num: 1 }, { t: 'Durata (ms)', w: 100, num: 1 }, { t: 'Esito', w: 110 }, { t: 'Controllo delle uscite', w: 220 }, { t: 'Segnalazioni', w: 200 }];
  const righe = D.registroIa.map(r => [r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7], r[8] ? 'Sì' : 'No', r[9].toLocaleString('it-IT'), r[10].toLocaleString('it-IT'), r[11].toLocaleString('it-IT'), r[12], r[13], r[14]]);
  const filtri = `<div class="riga wrap" style="gap:12px;padding:12px 16px 0">${tendina('Periodo', 'Ultimi 7 giorni', { larghezza: 200, denso: true })}${tendina('Funzione', 'Tutte', { larghezza: 220, denso: true })}${tendina('Destinazione', 'Tutte', { larghezza: 180, denso: true })}${campo('Id oggetto', '', { larghezza: 180, denso: true })}</div>` +
    `<div class="riga wrap" style="padding:8px 16px;gap:6px">${['Assistente (chat): 214', 'Assistente specialistico: 96', 'Verifica con checklist: 41', 'Argomenti: giro notturno: 7', 'Analisi della trasparenza: 12'].map(t => `<span class="chip compatto" style="cursor:default">${t}</span>`).join('')}</div>` +
    `<div class="t-bs" style="padding:0 16px">Dal 12/12/2026 al 19/12/2026: 370 attività con l'IA · 1.284.300 caratteri inviati, 402.110 ricevuti · 61 con il modello esterno (tutte pseudonimizzate) · Solo metadati: mai il contenuto dei testi inviati o ricevuti né dati personali dei documenti.</div>`;
  const barra = barraSecondaria([], null, `${iconBtn('chevron_left', 'Pagina precedente')}<span>Pagina 1 di 8 (370)</span>${iconBtn('chevron_right', 'Pagina successiva')}${iconBtn('refresh', 'Aggiorna')}${btn('outlined', 'Esporta CSV', { icona: 'download' })}${btn('text', 'Conservazione…', { icona: 'schedule' })}`, {});
  return `<div class="pagina">${filtri}${barra}${tabella(cols, righe, { sel: 2, ui: 'tabella-registro-ia' })}</div>`;
}

function paginaUtentiColonne() {
  // come admin/utenti.dart (TreColonne): Visitatori da assegnare · Gruppi con le frecce · utenti del gruppo scelto
  const voceU = (u, sel) => lt({ denso: true, sel, lead: ic('person_outline'), titolo: u[0], sotto: `${u[1]} · ${u[4]}`,
    trail: iconBtn('edit_outlined', 'Modifica', { piccola: true }) + (u[4] === 'Utente dell\'app' ? iconBtn('key', 'Reimposta la password', { piccola: true }) : '') + iconBtn('vpn_key_outlined', 'Chiavi per strumenti MCP', { piccola: true }) + (u[6] === 'attivo' ? iconBtn('phonelink_erase', 'Azzera secondo fattore', { piccola: true }) : '') });
  const visitatori = [['Chiara Vento', 'c.vento', 'Visitatori', '—', 'Active Directory'], ['Paolo Neri', 'p.neri', 'Visitatori', '—', 'Keycloak']];
  const col = (titolo, corpo, o = {}) => `<div class="card" style="flex:1;min-width:0;display:flex;flex-direction:column;padding:0"${o.ui ? ` data-ui="${o.ui}"` : ''}><div class="t-ts" style="padding:12px 12px 4px">${titolo}</div>${corpo}</div>`;
  const frecce = `<div class="riga" style="justify-content:center;gap:8px;padding:4px 0" data-ui="frecce-utenti">${iconBtn('arrow_back', 'Riporta l\'utente selezionato del gruppo in Visitatori')}${iconBtn('arrow_forward', 'Sposta il visitatore selezionato nel gruppo selezionato')}</div>`;
  const gruppi = D.gruppi.filter(g => g[0] !== 'Visitatori').map(g => lt({ denso: true, sel: g[0] === 'RUP', lead: ic(g[0] === 'Admin' ? 'admin_panel_settings_outlined' : 'group_outlined'), titolo: g[0], sotto: `${g[1]} utenti` })).join('');
  const membri = D.utenti.filter(u => u[2] === 'RUP');
  const dx = `<div style="padding:0 12px 8px"><div class="t-tm">RUP</div><div>Voci del menu: 14 da usare, 22 in consultazione. Ruoli interni: 3.</div><div class="divisore" style="margin-top:8px"></div></div>` + membri.map((u, i) => voceU(u, i === 0)).join('');
  return `<div class="pagina" style="padding:8px 8px 80px;position:relative"><div class="riga" style="flex:1;min-height:0;align-items:stretch;gap:8px">` +
    col('Visitatori', visitatori.map((u, i) => voceU(u, i === 0)).join(''), { ui: 'colonna-visitatori' }) + col('Gruppi', frecce + gruppi, { ui: 'colonna-gruppi' }) + col('Utenti di RUP', dx, { ui: 'colonna-utenti' }) +
    `</div><div style="position:absolute;right:24px;bottom:16px">${btn('filled', 'Nuovo utente dell\'app', { icona: 'person_add', ui: 'nuovo-utente' })}</div></div>`;
}

function paginaUtenti() {
  return `<div class="scorre pad"><div class="riga wrap" style="gap:12px;margin-bottom:12px">${campo('', '', { hint: 'Cerca per nome o utente', prefisso: 'search', larghezza: 320 })}${tendina('Gruppo', 'Tutti', { larghezza: 200 })}<span class="spazio"></span>${btn('tonal', 'Nuovo utente dell\'app', { icona: 'person_add_alt' })}</div>` +
    card(`<table class="datatable" style="width:100%"><thead><tr><th>Nome</th><th>Utente</th><th>Gruppo</th><th>Struttura</th><th>Accesso</th><th>Ultimo accesso</th><th>Secondo fattore</th><th></th></tr></thead><tbody>` +
      D.utenti.map(u => `<tr><td>${esc(u[0])}</td><td>${u[1]}</td><td>${tendina('', u[2], { compatto: true, larghezza: 150 })}</td><td>${esc(u[3])}</td><td>${esc(u[4])}</td><td>${u[5]}</td><td>${u[6] === 'attivo' ? `<span class="riga" style="gap:4px;color:#388E3C">${ic('verified_user_outlined', 's18')}attivo</span>` : '—'}</td><td>${iconBtn('more_vert', 'Azioni')}</td></tr>`).join('') + '</tbody></table>', { pad: false, stile: 'overflow:auto' }) + '</div>';
}

function paginaAdminGenerica(k) {
  const f = (et, val, o = {}) => `<div style="margin-bottom:${o.helper ? 30 : 16}px">${campo(et, val, { blocco: true, su: 'card', ...o })}</div>`;
  switch (k) {
    case 'profilo': {
      // come ui/admin/profilo_ente.dart: una Sezione per gruppo di dati, ciascuna con il suo «Salva»
      const salva = btn('filled', 'Salva', { icona: 'save_outlined' });
      const testo = t => `<div style="margin-bottom:12px">${esc(t)}</div>`;
      return `<div class="scorre pad" style="max-width:1000px">` +
        sezione('Logo', testo('Immagine PNG o JPEG (al massimo 2 MB) riportata in testa ai documenti generati, come le schede e i verbali della trasparenza, e usata come icona e sfondo dell\'app.') +
          `<img src="logo_ente.svg" height="96" alt="" style="display:block;margin-bottom:8px"><div class="riga">${btn('outlined', 'Sostituisci', { icona: 'upload_file' })}${btn('text', 'Togli')}</div>`) +
        sezione('Caratteristiche dell\'amministrazione', testo('Descrizione dell\'ente usata come contesto nelle analisi con l\'IA: tipo di amministrazione, dimensione, organi, società partecipate, obblighi che non la riguardano...') +
          f(D.ente.nome, 'Azienda sanitaria locale con 12 comuni in 6 ambiti, due presidi ospedalieri e 14 sedi territoriali. Organi: direttore generale, collegio sindacale, collegio di direzione.', { multi: true }) + salva) +
        sezione('Assistenza agli utenti', testo('Frase mostrata dove l\'utente può aver bisogno di aiuto: pagina di accesso ("Serve aiuto?"), voce Assistenza del menu dell\'utente, pagina della normativa della trasparenza. Indirizzi email e link diventano cliccabili. Vuoto: non compare da nessuna parte.') +
          f('Testo per l\'assistenza', 'Assistenza informatica: interno 4357 · servizio.it@ausl-esempio.it', { multi: true }) + salva) +
        sezione('Messaggio nella pagina iniziale', testo('Compare in evidenza nella Home di tutti gli utenti dell\'ente, subito dopo l\'accesso: per esempio una scadenza o un avviso. Indirizzi email e link diventano cliccabili. Vuoto: non compare.') +
          f('Messaggio', 'Da lunedì 12 gennaio la cartella CONTRATTI passa sul nuovo server: nessuna azione richiesta.', { multi: true }) + salva) +
        sezione('Territorio', testo('Codice fiscale dell\'ente (proposto negli import del censimento MEF e dei contratti ANAC in Archivi), nome breve del territorio (pulsante della mappa del Patrimonio che torna alla vista d\'insieme) e vista d\'apertura della mappa in gradi decimali. Vuoti: «Territorio» e l\'Italia intera.') +
          f('Codice fiscale dell\'ente', '01234560999', { ui: 'campo-cf-ente' }) + f('Nome breve del territorio', '', { hint: 'es. Provincia', ui: 'campo-territorio' }) +
          `<div class="riga wrap" style="gap:12px;margin-bottom:8px" data-ui="riquadro-mappa">${[['Sud', '42.36'], ['Ovest', '11.88'], ['Nord', '43.62'], ['Est', '13.27']].map(([e, v]) => campo(e, v, { larghezza: 140, su: 'card' })).join('')}</div>` +
          salva, '', { ui: 'sezione-territorio' }) +
        sezione('Dichiarazione di accessibilità', testo('Indirizzo della dichiarazione di accessibilità dell\'ente (compilata su form.agid.gov.it): compare in fondo alle pagine pubbliche per i cittadini, insieme al modulo per segnalare un problema di accessibilità. Le segnalazioni arrivano in "Ricerche e feedback".') +
          f('Indirizzo della dichiarazione', 'https://form.agid.gov.it/view/0000-esempio') + salva) +
        `</div>`;
    }
    case 'strutture': return `<div class="scorre pad">${sezione('Strutture organizzative', [['DG01', 'Direzione generale', 'Direttore generale'], ['UT02', 'Ufficio tecnico', 'Ing. Marco Ferretti'], ['PA01', 'Patrimonio', 'Arch. Laura Conti'], ['EN01', 'Energia', 'Ing. Sara Galli'], ['AM03', 'Gare e contratti', 'Dott. Andrea Moretti'], ['SI01', 'Sistemi informativi', 'Roberto Gatti']]
      .map(([c, d, r]) => lt({ lead: `<span class="cerchio" style="font-size:12px">${c}</span>`, titolo: `${c} - ${d}`, sotto: `Responsabile: ${r} · ${[3, 18, 7, 4, 9, 5][c.charCodeAt(1) % 6]} utenti`, trail: iconBtn('edit', 'Modifica') })).join(''), btn('tonal', 'Nuova struttura', { icona: 'add' }))}</div>`;
    case 'percorsi': return `<div class="scorre pad">${sezione('Percorsi delle cartelle', [['CONTRATTI', '\\\\fileserver\\CONTRATTI', '/mnt/contratti nel contenitore · scrivibile'], ['Visure', '\\\\fileserver\\CONTRATTI\\_Visure', 'scrivibile'], ['Modelli', '/srv/aura/modelli', 'scrivibile']]
      .map(([a, b, c]) => lt({ lead: ic('folder_open_outlined'), titolo: a, sotto: `${b} · ${c}`, trail: iconBtn('edit', 'Modifica') })).join(''))}</div>`;
    case 'rag': return `<div class="scorre pad" style="max-width:1000px">${sezione('Collegamento al RAG', `<div style="margin-bottom:16px">Il RAG converte in testo i documenti allegati all'assistente, anche le scansioni, e cerca i passaggi più vicini alla domanda nell'archivio documentale dell'ente.</div>` +
      f('Indirizzo dell\'API', 'https://rag.ausl-esempio.local/api/v1') + f('Chiave', '', { hint: 'Impostata: lascia vuoto per non cambiarla', helper: 'Salvata cifrata, non si rilegge.' }) +
      `<div class="riga">${btn('filled', 'Salva')}${btn('outlined', 'Prova', { icona: 'wifi_tethering' })}${btn('text', 'Togli il collegamento', { icona: 'delete_outline' })}<span class="ok">Collegato: 4 argomenti, 18.240 documenti</span></div>`)}</div>`;
    case 'posta': return `<div class="scorre pad" style="max-width:1000px">${sezione('Posta in uscita', `<div style="margin-bottom:16px">Server da cui partono le notifiche via email: al RPCT quando un referente invia o modifica una proposta, gli avvisi normativi, il monitor delle convenzioni.</div>` +
      `<div class="riga" style="gap:12px;align-items:flex-start">${f('Server SMTP', 'smtp.ausl-esempio.it', { stile: 'flex:1' })}${f('Porta', '587', { larghezza: 110 })}${tendina('Sicurezza', 'STARTTLS', { larghezza: 160, su: 'card' })}</div>` +
      f('Utente', 'aura-notifiche', { helper: 'Vuoto: senza autenticazione' }) + f('Password', '', { hint: '••••••••' }) + f('Mittente', 'AURA – Azienda USL di Esempio <aura@ausl-esempio.it>') + f('Rispondi a (facoltativo)', 'ufficio.tecnico@ausl-esempio.it') +
      `<div class="riga">${btn('filled', 'Salva')}${btn('text', 'Togli la posta in uscita', { icona: 'delete_outline' })}</div>`) + sezione('Prova', `<div class="riga" style="align-items:flex-start;gap:12px"><div style="flex:1">${f('Invia a', '', { helper: 'Vuoto: il tuo indirizzo' })}</div>${btn('outlined', 'Invia un\'email di prova', { icona: 'send_outlined', ui: 'prova-posta' })}</div>`)}</div>`;
    case 'dati_atti': return `<div class="scorre pad" style="max-width:1000px">${sezione('Dati dell\'ente per gli atti', f('Intestazione degli atti', 'AZIENDA USL DI ESEMPIO') + f('Organo che adotta le determine', 'Il Dirigente') + f('Luogo', 'Perugia') + f('Formula di chiusura', 'Il presente atto è firmato digitalmente ai sensi del D.Lgs. 82/2005.', { multi: true }))}</div>`;
    case 'pacchetti': return `<div class="scorre pad">${paginaPacchetti()}</div>`;
    default: return '';
  }
}

PAGINE.amministrazione = st => {
  const scheda = st.scheda || 'gruppi';
  const barra = barraSchede(schedeDi('amministrazione'), scheda, { base: 'amministrazione/' });
  let r;
  switch (scheda) {
    case 'gruppi': r = paginaGruppi(st); break;
    case 'accesso': r = paginaAccesso(); break;
    case 'stato_servizi': r = paginaStatoServizi(); break;
    case 'riservatezza': r = paginaRiservatezza(); break;
    case 'registro_ia': r = paginaRegistroIa(st); break;
    case 'utenti': r = st.p.vista === 'colonne' ? paginaUtentiColonne() : paginaUtenti(); break;
    case 'rup': r = paginaRup(st); break;
    default: r = paginaAdminGenerica(scheda);
  }
  const o = typeof r === 'string' ? { html: r } : r;
  return { ...o, html: barra + `<div class="pagina">${o.html}</div>`, guida: window.GUIDE['Profilo dell\'ente'] };
};
