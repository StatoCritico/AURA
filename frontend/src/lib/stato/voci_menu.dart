/// AURA – le voci del menu per i permessi dei gruppi (Amministrazione → Organizzazione → Gruppi).
///
/// Stessa tabella di VOCI_MENU in common/gruppi.py (un test Python le confronta): chiave,
/// etichetta e voce principale. Le principali (principale null) sono le voci del menu verticale
/// (home_shell.dart), nell'ordine del menu; le secondarie le schede della prima riga della
/// barra orizzontale della voce, con l'etichetta della scheda (il pulsante «Guida» non è una
/// funzione e non c'è). Una scheda nuova va aggiunta qui e in common/gruppi.py: la pagina dei
/// Gruppi ne mostra subito la riga e il menu la filtra secondo il permesso del gruppo.
library;

class VocePermessi {
  const VocePermessi(this.chiave, this.etichetta, this.principale);

  final String chiave;
  final String etichetta;

  /// Chiave della voce del menu verticale che contiene la scheda; null: è una principale.
  final String? principale;

  bool get isPrincipale => principale == null;

  /// La riga «Macro» di una voce (30/12/2026): solo il permesso delle sue procedure guidate, senza scheda. In Strumenti «Macro» è
  /// anche una scheda e qui non conta. Inattivo: niente procedure in quella voce; mostra: solo di sola lettura; usa: tutte.
  bool get rigaMacro => principale != null && principale != 'strumenti' && chiave == '$principale.macro';
}

/// Le righe «Macro» delle voci ([VocePermessi.rigaMacro]).
final vociSoloMacro = {for (final v in vociMenu) if (v.rigaMacro) v.chiave};

/// Voci che sono solo un permesso, senza una scheda propria (20/12/2026): «Presa in carico» abilita
/// nella scheda «Nuovi affidamenti» la sezione degli amministrativi (attivazione dei contratti); le righe «Macro» abilitano le
/// procedure guidate della loro voce.
final vociSoloPermesso = {'contratti.presa_in_carico', ...vociSoloMacro};

/// Voci di tutti gli utenti, che non si regolano nei Gruppi (SEMPRE in common/gruppi.py).
const vociSempre = {'home'};

const vociMenu = <VocePermessi>[
  VocePermessi('home', 'AURA-Home', null),
  VocePermessi('patrimonio', 'Patrimonio', null),
  VocePermessi('patrimonio.mappa', 'Mappa', 'patrimonio'),
  VocePermessi('patrimonio.sedi', 'Sedi', 'patrimonio'),
  VocePermessi('patrimonio.identifica', 'Identifica', 'patrimonio'),
  VocePermessi('patrimonio.ambiti', 'Ambiti', 'patrimonio'),
  VocePermessi('patrimonio.comuni', 'Comuni', 'patrimonio'),
  VocePermessi('patrimonio.padiglioni', 'Padiglioni', 'patrimonio'),
  VocePermessi('patrimonio.catasto', 'Catasto', 'patrimonio'),
  VocePermessi('patrimonio.visure', 'Visure', 'patrimonio'),
  VocePermessi('patrimonio.rendicontazioni', 'Rendicontazioni', 'patrimonio'),
  VocePermessi('patrimonio.macro', 'Macro', 'patrimonio'),
  VocePermessi('programmazione', 'Programmazione', null),
  VocePermessi('programmazione.cruscotto', 'Cruscotto', 'programmazione'),
  VocePermessi('programmazione.finanziamenti', 'Finanziamenti', 'programmazione'),
  VocePermessi('programmazione.macro', 'Macro', 'programmazione'),
  VocePermessi('contratti', 'Contratti', null),
  VocePermessi('contratti.contratti', 'Contratti', 'contratti'),
  VocePermessi('contratti.proposte', 'Nuovi affidamenti', 'contratti'),
  VocePermessi('contratti.presa_in_carico', 'Presa in carico', 'contratti'),
  VocePermessi('contratti.tipi', 'Tipi di contratto', 'contratti'),
  VocePermessi('contratti.codici', 'Codici', 'contratti'),
  VocePermessi('contratti.tipi_ruolo', 'Tipi di ruolo', 'contratti'),
  VocePermessi('contratti.classificazioni', 'Classificazioni', 'contratti'),
  VocePermessi('contratti.categorie', 'Categorie', 'contratti'),
  VocePermessi('contratti.operatori', 'Operatori', 'contratti'),
  VocePermessi('contratti.assistenti', 'Assistenti', 'contratti'),
  VocePermessi('contratti.garanzie', 'Garanzie e polizze', 'contratti'),
  VocePermessi('contratti.subappalti', 'Subappalti', 'contratti'),
  VocePermessi('contratti.macro', 'Macro', 'contratti'),
  VocePermessi('atti', 'Atti', null),
  VocePermessi('atti.miei_atti', 'I miei atti', 'atti'),
  VocePermessi('atti.assistente', 'Assistente', 'atti'),
  VocePermessi('atti.fasi', 'Fasi', 'atti'),
  VocePermessi('atti.libreria', 'Libreria normativa', 'atti'),
  VocePermessi('atti.controllo', 'Controllo atti', 'atti'),
  VocePermessi('atti.modelli', 'Modelli e checklist', 'atti'),
  VocePermessi('atti.tabelle', 'Tabelle', 'atti'),
  VocePermessi('atti.linee_guida', 'Linee guida', 'atti'),
  VocePermessi('atti.relazioni', 'Relazioni', 'atti'),
  VocePermessi('atti.accesso', 'Accesso agli atti', 'atti'),
  VocePermessi('atti.macro', 'Macro', 'atti'),
  VocePermessi('procedimento', 'Procedimento', null), // 23/12/2026
  VocePermessi('procedimento.quadro', 'Quadro economico', 'procedimento'),
  VocePermessi('procedimento.collegamenti', 'Collegamenti', 'procedimento'),
  VocePermessi('procedimento.fasi', 'Fasi', 'procedimento'),
  VocePermessi('procedimento.attivita', 'Attività', 'procedimento'),
  VocePermessi('procedimento.corrispondenza', 'Corrispondenza', 'procedimento'),
  VocePermessi('procedimento.protocollo', 'Protocollo', 'procedimento'),
  VocePermessi('procedimento.revisione', 'Revisione prezzi', 'procedimento'),
  VocePermessi('procedimento.riepilogo', 'Riepilogo', 'procedimento'),
  VocePermessi('procedimento.esecuzione', 'Esecuzione', 'procedimento'),
  VocePermessi('procedimento.certificato', 'CRE e collaudo', 'procedimento'),
  VocePermessi('procedimento.fascicolo', 'Fascicolo dell\'opera', 'procedimento'),
  VocePermessi('procedimento.macro', 'Macro', 'procedimento'),
  VocePermessi('contabilita', 'Contabilità', null),
  VocePermessi('contabilita.riepilogo', 'Riepilogo', 'contabilita'),
  VocePermessi('contabilita.fatture', 'Fatture', 'contabilita'),
  VocePermessi('contabilita.liquidazione', 'Liquidazione', 'contabilita'),
  VocePermessi('contabilita.computi', 'Computi e SAL', 'contabilita'),
  VocePermessi('contabilita.certificati', 'Certificati di pagamento', 'contabilita'),
  VocePermessi('contabilita.revisione', 'Revisione prezzi', 'contabilita'),
  VocePermessi('contabilita.prezzari', 'Prezzari', 'contabilita'),
  VocePermessi('contabilita.collegamento', 'Gestionale contabile', 'contabilita'),
  VocePermessi('contabilita.incentivi', 'Incentivi tecnici', 'contabilita'),
  VocePermessi('contabilita.macro', 'Macro', 'contabilita'),
  VocePermessi('bim', 'BIM', null),
  VocePermessi('bim.sedi', 'Sedi', 'bim'),
  VocePermessi('bim.modelli', 'Modelli', 'bim'),
  VocePermessi('bim.visualizzatore', 'Visualizzatore', 'bim'),
  VocePermessi('bim.esplora', 'Esplora', 'bim'),
  VocePermessi('bim.tavole', 'Tavole', 'bim'),
  VocePermessi('bim.verifica', 'Verifica progetto', 'bim'),
  VocePermessi('bim.cantiere', 'Cantiere e BCF', 'bim'),
  VocePermessi('bim.informativa', 'Gestione informativa', 'bim'),
  VocePermessi('bim.consegna', 'Consegna as built', 'bim'),
  VocePermessi('bim.acdat', 'ACDat', 'bim'),
  VocePermessi('bim.configurazione', 'Configurazione', 'bim'),
  VocePermessi('bim.macro', 'Macro', 'bim'),
  VocePermessi('affitti', 'Affitti', null),
  VocePermessi('affitti.quadro', 'Quadro', 'affitti'),
  VocePermessi('affitti.scadenze', 'Scadenze', 'affitti'),
  VocePermessi('affitti.reddito', 'Immobili da reddito', 'affitti'),
  VocePermessi('affitti.attive', 'Locazioni attive', 'affitti'),
  VocePermessi('affitti.passive', 'Locazioni passive', 'affitti'),
  VocePermessi('affitti.condomini', 'Spese condominiali', 'affitti'),
  VocePermessi('affitti.indagini', 'Indagini', 'affitti'),
  VocePermessi('affitti.aste', 'Aste', 'affitti'),
  VocePermessi('affitti.indici', 'Indici', 'affitti'),
  VocePermessi('affitti.documenti', 'Modelli', 'affitti'),
  VocePermessi('affitti.macro', 'Macro', 'affitti'),
  VocePermessi('manutenzione', 'Manutenzione', null),
  VocePermessi('manutenzione.sedi', 'Sedi', 'manutenzione'),
  VocePermessi('manutenzione.padiglioni', 'Padiglioni', 'manutenzione'),
  VocePermessi('manutenzione.fascicolo', 'Fascicolo', 'manutenzione'),
  VocePermessi('manutenzione.nuovi_impianti', 'Nuovi impianti', 'manutenzione'),
  VocePermessi('manutenzione.autorizzazioni', 'Autorizzazioni', 'manutenzione'),
  VocePermessi('manutenzione.ascensori', 'Ascensori', 'manutenzione'),
  VocePermessi('manutenzione.terra', 'Impianti di terra', 'manutenzione'),
  VocePermessi('manutenzione.atex', 'ATEX', 'manutenzione'),
  VocePermessi('manutenzione.illum', 'Illuminazione di emergenza', 'manutenzione'),
  VocePermessi('manutenzione.irai', 'Rivelazione incendi (IRAI)', 'manutenzione'),
  VocePermessi('manutenzione.quadri', 'Quadri elettrici', 'manutenzione'),
  VocePermessi('manutenzione.scariche_atm', 'Scariche atmosferiche', 'manutenzione'),
  VocePermessi('manutenzione.ups_ge', 'UPS e gruppi elettrogeni', 'manutenzione'),
  VocePermessi('manutenzione.inail', 'INAIL', 'manutenzione'),
  VocePermessi('manutenzione.ped', 'PED', 'manutenzione'),
  VocePermessi('manutenzione.sollevamento', 'Apparecchi di sollevamento', 'manutenzione'),
  VocePermessi('manutenzione.criter', 'CRITER', 'manutenzione'),
  VocePermessi('manutenzione.fgas', 'F-gas', 'manutenzione'),
  VocePermessi('manutenzione.uta', 'UTA', 'manutenzione'),
  VocePermessi('manutenzione.locali_medici', 'Locali medici', 'manutenzione'),
  VocePermessi('manutenzione.acqua', 'Acque a uso umano', 'manutenzione'),
  VocePermessi('manutenzione.registro_eventi', 'Registro eventi', 'manutenzione'),
  VocePermessi('manutenzione.sanitaria', 'Accreditamento', 'manutenzione'),
  VocePermessi('manutenzione.referenti', 'Referenti', 'manutenzione'),
  VocePermessi('manutenzione.macro', 'Macro', 'manutenzione'),
  VocePermessi('prevenzione_incendi', 'Prev. incendi', null),
  VocePermessi('prevenzione_incendi.sedi', 'Sedi', 'prevenzione_incendi'),
  VocePermessi('prevenzione_incendi.adeguamento', 'Adeguamento', 'prevenzione_incendi'),
  VocePermessi('prevenzione_incendi.attivita', 'Attività soggette', 'prevenzione_incendi'),
  VocePermessi('prevenzione_incendi.scadenze', 'Scadenze', 'prevenzione_incendi'),
  VocePermessi('prevenzione_incendi.documenti', 'Documenti VVF', 'prevenzione_incendi'),
  VocePermessi('prevenzione_incendi.elenco', 'Elenco DPR 151', 'prevenzione_incendi'),
  VocePermessi('prevenzione_incendi.squadra', 'SGSA', 'prevenzione_incendi'),
  VocePermessi('prevenzione_incendi.programma', 'Programma e risorse', 'prevenzione_incendi'),
  VocePermessi('prevenzione_incendi.documento', 'Documento di strategia', 'prevenzione_incendi'),
  VocePermessi('prevenzione_incendi.riferimenti', 'Riferimenti', 'prevenzione_incendi'),
  VocePermessi('prevenzione_incendi.macro', 'Macro', 'prevenzione_incendi'),
  VocePermessi('energia', 'Energia', null),
  VocePermessi('energia.sedi', 'Sedi', 'energia'),
  VocePermessi('energia.ape', 'APE', 'energia'),
  VocePermessi('energia.diagnosi', 'Diagnosi', 'energia'),
  VocePermessi('energia.interventi', 'Interventi', 'energia'),
  VocePermessi('energia.autoproduzione', 'Autoproduzione', 'energia'),
  VocePermessi('energia.officine', 'Officine', 'energia'),
  VocePermessi('energia.clienti_nascosti', 'Clienti nascosti', 'energia'),
  VocePermessi('energia.contatori', 'Contatori', 'energia'),
  VocePermessi('energia.curve', 'Curve di carico', 'energia'),
  VocePermessi('energia.utenze', 'Utenze', 'energia'),
  VocePermessi('energia.cabine_depositi', 'Cabine e depositi', 'energia'),
  VocePermessi('energia.cer', 'CER', 'energia'),
  VocePermessi('energia.gse', 'GSE', 'energia'),
  VocePermessi('energia.arera', 'ARERA', 'energia'),
  VocePermessi('energia.rendicontazioni', 'Rendicontazioni', 'energia'),
  VocePermessi('energia.collegamenti', 'Collegamenti', 'energia'),
  VocePermessi('energia.macro', 'Macro', 'energia'),
  VocePermessi('archivi', 'Archivi', null),
  VocePermessi('archivi.pacchetti', 'Pacchetti', 'archivi'),
  VocePermessi('archivi.censimento_mef', 'Censimento MEF', 'archivi'),
  VocePermessi('archivi.popola', 'Popola da banche dati', 'archivi'),
  VocePermessi('archivi.aggiornamenti', 'Aggiornamenti', 'archivi'),
  VocePermessi('archivi.monitor_convenzioni', 'Monitor convenzioni', 'archivi'),
  VocePermessi('archivi.server_mcp', 'Server MCP', 'archivi'),
  VocePermessi('archivi.argomenti', 'Argomenti', 'archivi'),
  VocePermessi('archivi.ricerca_web', 'Ricerca web', 'archivi'),
  VocePermessi('archivi.webhook', 'Webhook', 'archivi'),
  VocePermessi('archivi.percorsi', 'Percorsi', 'archivi'),
  VocePermessi('archivi.macro', 'Macro', 'archivi'),
  VocePermessi('trasparenza', 'Trasparenza', null),
  VocePermessi('trasparenza.obblighi', 'Obblighi', 'trasparenza'),
  VocePermessi('trasparenza.contratti', 'Contratti pubblicati', 'trasparenza'),
  VocePermessi('trasparenza.verifiche_anac', 'Verifiche ANAC', 'trasparenza'),
  VocePermessi('trasparenza.anticorruzione', 'Anticorruzione', 'trasparenza'),
  VocePermessi('trasparenza.performance', 'Performance', 'trasparenza'),
  VocePermessi('trasparenza.macro', 'Macro', 'trasparenza'),
  VocePermessi('strumenti', 'Strumenti', null),
  VocePermessi('strumenti.da_pdf', 'Da PDF a documento modificabile', 'strumenti'),
  VocePermessi('strumenti.feedback', 'Ricerche e feedback', 'strumenti'),
  VocePermessi('strumenti.macro', 'Macro', 'strumenti'),
  VocePermessi('amministrazione', 'Amministrazione', null),
  // Accesso; Organizzazione (da profilo a dati per gli atti); Configurazione (da percorsi a stato dei servizi); le altre
  VocePermessi('amministrazione.accesso', 'Accesso', 'amministrazione'),
  VocePermessi('amministrazione.profilo', 'Profilo dell\'ente', 'amministrazione'),
  VocePermessi('amministrazione.strutture', 'Strutture organizzative', 'amministrazione'),
  VocePermessi('amministrazione.gruppi', 'Gruppi', 'amministrazione'),
  VocePermessi('amministrazione.utenti', 'Utenti', 'amministrazione'),
  VocePermessi('amministrazione.rup', 'RUP', 'amministrazione'), // 23/12/2026: era in Contratti
  VocePermessi('amministrazione.dati_atti', 'Dati per gli atti', 'amministrazione'),
  VocePermessi('amministrazione.percorsi', 'Percorsi', 'amministrazione'),
  VocePermessi('amministrazione.rag', 'Collegamento al RAG', 'amministrazione'),
  VocePermessi('amministrazione.posta', 'Posta in uscita', 'amministrazione'),
  VocePermessi('amministrazione.stato_servizi', 'Stato dei servizi', 'amministrazione'),
  VocePermessi('amministrazione.riservatezza', 'Riservatezza', 'amministrazione'),
  VocePermessi('amministrazione.registro_ia', 'Registro IA', 'amministrazione'), // S2: solo l'amministratore
  VocePermessi('amministrazione.pacchetti', 'Pacchetti', 'amministrazione'),
  VocePermessi('amministrazione.macro', 'Macro', 'amministrazione'),
];

/// Le schede della voce principale [chiave], nell'ordine della barra (vuoto: senza schede). Senza la riga «Macro».
List<VocePermessi> schedeDi(String chiave) => [for (final v in vociMenu) if (v.principale == chiave && !v.rigaMacro) v];

/// Chiave della scheda [etichetta] della voce principale [principale]; null se non c'è.
String? chiaveScheda(String principale, String etichetta) {
  for (final v in vociMenu) {
    if (v.principale == principale && v.etichetta == etichetta && !v.rigaMacro) return v.chiave;
  }
  return null;
}

const _livello = {'inattivo': 0, 'mostra': 1, 'usa': 2};

/// Il permesso più ampio (usa > mostra > inattivo).
String piuAmpio(Iterable<String> permessi) =>
    permessi.fold('inattivo', (a, b) => (_livello[b] ?? 0) > (_livello[a] ?? 0) ? b : a);
