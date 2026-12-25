// AURA-Home, accesso e secondo fattore.
'use strict';
const DESCR_MODULI = {
  'Patrimonio': 'Immobili dell\'azienda: edifici, dati catastali e documenti.',
  'Contratti': 'Affidamenti diretti, accordi quadro e gare.',
  'Manutenzione': 'Manutenzione degli immobili e degli impianti (disponibile successivamente).',
  'Energia': 'Consumi, forniture e contratti dell\'energia (disponibile successivamente).',
  'Affitti': 'Locazioni attive e passive, spese condominiali, immobili da reddito e aste, con scadenze e controlli.',
  'BIM': 'Modelli IFC delle sedi: visualizzatore, ricerche, verifiche del progetto, segnalazioni BCF e giornale dei lavori.',
  'Archivi': 'Archivi dei documenti e aggiornamenti delle norme da Normattiva.',
  'Atti': 'Redazione degli atti guidata dai modelli, controllo successivo di regolarità, libreria normativa, modelli e checklist dell\'ente e l\'assistente, che scrive e rivede testi e risponde sui documenti.',
  'Trasparenza': 'Verifiche ANAC dei dati pubblicati in Amministrazione Trasparente, anticorruzione (mappatura dei processi, rischi e misure) e performance (obiettivi del PIAO).',
  'Strumenti': 'Da PDF a documento modificabile e, per chi le segue, ricerche e feedback degli utenti.',
  'Amministrazione': 'Utenti, strutture, accesso e configurazione dell\'ente.',
};

PAGINE.home = st => {
  const daFare = [
    ['description_outlined', 'Completa l\'atto «Approvazione dell\'ordine di lavoro n. 3 del contratto applicativo AQ03CA04»', 'Atti › I miei atti'],
    ['handshake_outlined', '2 ordini di lavoro di AQ03CA04 in attesa della data di avvio', 'Contratti › Contratti'],
    ['location_city_outlined', '3 visure nuove da allineare al catasto (2OSP, 3FOL)', 'Patrimonio › Visure'],
    ['visibility_outlined', '1 proposta di modifica della mappatura da esaminare', 'Trasparenza › Anticorruzione'],
    ['folder_copy_outlined', 'Argomenti: 4 novità normative da confermare (Prevenzione incendi, Energia)', 'Archivi › Argomenti'],
  ];
  const moduli = VOCI.slice(1);
  const html = `<div class="scorre pad" data-ui="home">` +
    `<div class="t-hs">Buongiorno, ${esc(D.utente.nome)}</div><div class="t-bm var">${esc(D.ente.nome)} · ${esc(D.utente.ufficio)}</div><div style="height:16px"></div>` +
    card(`<div class="riga" style="align-items:flex-start;gap:12px;color:var(--on-secondary-container)">${ic('campaign_outlined')}<div>Da lunedì 12 gennaio la cartella CONTRATTI passa sul nuovo server: nessuna azione richiesta. Per le visure catastali serve il permesso «Usa» sulla scheda Visure.</div></div>`, { stile: 'background:var(--secondary-container);margin-bottom:12px', ui: 'messaggio-benvenuto' }) +
    sezione('Da fare', daFare.map(([i, t, d]) => lt({ lead: ic(i), titolo: t, sotto: d, trail: ic('chevron_right'), stile: 'padding-left:0;padding-right:0' })).join(''), '', { ui: 'da-fare' }) +
    `<div style="height:8px"></div><div class="t-tm">I tuoi moduli</div><div style="height:8px"></div>` +
    `<div class="riga wrap" style="gap:12px;align-items:stretch" data-ui="moduli">${moduli.map(v => `<a class="card pad" href="#${v.chiave}" style="width:300px;text-decoration:none;color:inherit;display:flex;gap:12px;align-items:flex-start" data-ui="modulo-${v.chiave}">` +
      `${ic(v.icona, '', 'color:var(--primary)')}<div><div class="t-ts">${esc(v.etichetta)}</div><div class="t-bs">${esc(DESCR_MODULI[v.etichetta] || '')}</div></div></a>`).join('')}</div></div>`;
  const sopra = [];
  if (st.p.stato === 'profilo') {
    sopra.push({ html: dialogo('Il mio profilo', `<div class="on">${lt({ titolo: D.utente.nome, sotto: D.utente.username, stile: 'padding:0;min-height:56px' })}` +
      `<div style="margin:8px 0 16px">${campo('Struttura organizzativa', D.utente.struttura, { blocco: true, su: 'dialogo', helper: 'Per cambiarla rivolgiti all\'amministratore.' })}</div>` +
      `<div style="margin-bottom:12px">${campo('Settore', D.utente.ufficio, { blocco: true, su: 'dialogo', helper: 'Usato per precompilare gli atti. Se in Active Directory è indicato il reparto, all\'accesso viene aggiornato da lì.' })}</div>` +
      `<div style="margin-top:28px">${campo('Decreto di conferimento dell\'incarico', 'del Direttore generale n. 214 del 12 marzo 2025', { blocco: true, su: 'dialogo', helper: 'Richiamato negli atti per la competenza ad adottarli.' })}</div></div>`,
      btn('text', 'Annulla') + btn('filled', 'Salva'), { larghezza: 468, ui: 'dialogo-profilo' }) });
  }
  if (st.p.stato === 'richieste_mcp') {
    sopra.push({ html: dialogo('Richieste da approvare', `<div class="on"><p style="margin-top:0">Un programma collegato con la tua chiave MCP chiede di scrivere in AURA. Le scritture si fanno solo se le approvi qui.</p>` +
      card(`<div class="riga" style="align-items:flex-start;gap:12px">${ic('edit_note', '', 'color:var(--primary)')}<div style="flex:1"><div class="t-ts">Nuovo ordine di lavoro in AQ03CA04</div><div class="t-bs var">strumento aggiorna_ordine_lavoro · chiave «Portatile di G. Bianchi» · 19/12/2026 09:22</div>` +
        `<div class="t-bm" style="margin-top:6px">Oggetto: Rampa di accesso e parapetti dell'ingresso principale · Sede: 2POL · Importo: 31.700,00 €</div></div></div>` +
        `<div class="riga" style="justify-content:flex-end;margin-top:8px">${btn('text', 'Rifiuta')}${btn('filled', 'Approva')}</div>`, { stile: 'background:var(--sc-low)' }) + '</div>',
      btn('text', 'Chiudi'), { larghezza: 620, ui: 'dialogo-richieste-mcp' }) });
  }
  return { html, sopra, guida: ['AURA-Home', ['Pagina iniziale: cose da fare e moduli a cui hai accesso.', 'Ogni voce di «Da fare» apre la pagina dove si fa.']] };
};

function schermataAccesso(contenuto, largo) {
  return `<div style="position:absolute;inset:0;display:flex;align-items:center;justify-content:center;background:var(--surface) url(logo_ente_sfondo.svg);background-size:140px 280px" data-ui="pagina-accesso">` +
    `<div class="card" style="width:${largo ? 520 : 420}px;max-width:calc(100% - 48px);padding:32px;display:flex;flex-direction:column;align-items:stretch">` +
    `<img src="logo_ente.svg" width="60" height="60" alt="" style="align-self:center">` + contenuto + '</div></div>';
}

PAGINE.login = st => {
  const kc = st.p.keycloak !== '0';
  const errore = st.p.stato === 'errore';
  return schermataAccesso(`<div class="t-hs" style="text-align:center;margin-top:12px">AURA</div><div class="t-tm" style="text-align:center">${esc(D.ente.nome)}</div>` +
    (kc ? `<div style="height:16px"></div>${btn('filled', 'Accedi con l\'account aziendale', { icona: 'vpn_key_outlined', ui: 'accedi-keycloak' })}<div style="height:16px"></div>` +
      `<div class="riga"><div class="divisore" style="flex:1"></div><span class="t-bs" style="padding:0 8px">oppure</span><div class="divisore" style="flex:1"></div></div>` : '') +
    `<div style="height:16px"></div><div style="display:flex;justify-content:center">${segmenti(['Account di dominio', 'Utente dell\'app'], st.p.modo === 'locale' ? 1 : 0, { ui: 'modo-accesso' })}</div>` +
    `<div style="height:8px"></div><div class="t-bm" style="text-align:center">${st.p.modo === 'locale' ? 'Accedi con l\'utente e la password dell\'applicazione' : 'Accedi con le credenziali di rete (AUSLESEMPIO)'}</div><div style="height:16px"></div>` +
    campo('Nome utente', st.p.stato === 'compilato' || errore ? 'g.bianchi' : '', { prefisso: 'person', blocco: true, su: 'card', ui: 'campo-utente' }) + '<div style="height:12px"></div>' +
    campo('Password', st.p.stato === 'compilato' || errore ? '••••••••••' : '', { prefisso: 'lock', suffisso: 'visibility', blocco: true, su: 'card', ui: 'campo-password' }) +
    (errore ? '<div class="err" style="margin-top:12px">Nome utente o password non corretti</div>' : '') +
    `<div style="height:20px"></div>${btn('filled', 'Accedi', { ui: 'accedi' })}` +
    `<div style="height:24px"></div><div class="t-ts" style="text-align:center">Serve aiuto?</div><div class="t-bm" style="text-align:center;margin-top:4px">Assistenza informatica: interno 4357 · servizio.it@ausl-esempio.it</div>`);
};

PAGINE.secondo_fattore = st => {
  const attiva = st.p.stato === 'attiva';
  const qr = (() => { // codice QR finto (disegno a quadretti, non decodificabile come segreto reale)
    let s = '', seme = 11; const r = () => (seme = (seme * 9301 + 49297) % 233280) / 233280;
    for (let y = 0; y < 25; y++) for (let x = 0; x < 25; x++) {
      const occhio = (x < 7 && y < 7) || (x > 17 && y < 7) || (x < 7 && y > 17);
      const pieno = occhio ? ((x % 18 === 0 || x % 18 === 6 || y % 18 === 0 || y % 18 === 6) || (x % 18 >= 2 && x % 18 <= 4 && y % 18 >= 2 && y % 18 <= 4)) : r() < .48;
      if (pieno) s += `<rect x="${x * 8}" y="${y * 8}" width="8" height="8"/>`;
    }
    return `<svg width="200" height="200" viewBox="0 0 200 200" style="background:#fff;align-self:center"><g fill="#000">${s}</g></svg>`;
  })();
  const campoCodice = `<div class="riga" style="justify-content:center;gap:8px" data-ui="campo-codice">${[4, 8, 1, '', '', ''].map((c, i) => `<div class="casella" style="width:44px;height:52px;justify-content:center;font-size:22px;${i === 3 ? 'border:2px solid var(--primary)' : ''}">${c}</div>`).join('')}</div>`;
  if (attiva) {
    return schermataAccesso(`<div class="t-hs" style="text-align:center;margin-top:12px">Attiva il secondo fattore</div><div class="t-tm" style="text-align:center">r.gatti</div><div style="height:12px"></div>` +
      `<div>Gli amministratori di AURA entrano con un secondo fattore: un codice a 6 cifre che cambia ogni 30 secondi, generato da un'app di autenticazione sul telefono (Microsoft Authenticator, Google Authenticator, FreeOTP, Aegis…).</div>` +
      `<div style="height:12px"></div><div>1. Nell'app aggiungi un account inquadrando il codice QR:</div><div style="height:8px"></div>${qr}<div style="height:8px"></div>` +
      `<div class="t-bs">oppure inserisci a mano la chiave (AURA – Azienda USL di Esempio, account r.gatti):</div><div class="riga"><span class="mono" style="flex:1;font-weight:500">JBSW Y3DP EHPK 3PXP QZ7K 4M2A</span>${iconBtn('copy', 'Copia la chiave', { piccola: true })}</div>` +
      `<div style="height:12px"></div><div>2. Scrivi qui il codice a 6 cifre che l'app mostra:</div><div style="height:8px"></div>${campoCodice}<div style="height:20px"></div>${btn('filled', 'Attiva ed entra')}${btn('text', 'Torna all\'accesso')}`, true);
  }
  return schermataAccesso(`<div class="t-hs" style="text-align:center;margin-top:12px">Secondo fattore</div><div class="t-tm" style="text-align:center">g.bianchi</div><div style="height:12px"></div>` +
    `<div style="text-align:center">Scrivi il codice a 6 cifre dell'app di autenticazione.</div><div style="height:16px"></div>${campoCodice}<div style="height:20px"></div>` +
    `${btn('filled', 'Verifica', { ui: 'verifica-codice' })}${btn('text', 'Usa un codice di recupero')}${btn('text', 'Torna all\'accesso')}` +
    `<div style="height:8px"></div><div class="t-bs" style="text-align:center">Hai perso il telefono e i codici di recupero? Chiedi a un altro amministratore di azzerare il tuo secondo fattore (Amministrazione → Organizzazione → Utenti).</div>`);
};
