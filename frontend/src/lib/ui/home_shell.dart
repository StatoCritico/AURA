import 'package:flutter/material.dart';
import 'package:pointer_interceptor/pointer_interceptor.dart';
import 'package:provider/provider.dart';

import '../api/api_client.dart';
import '../stato/auth_state.dart';
import '../stato/configurazione_voci.dart';
import '../stato/percorso.dart';
import '../util/indirizzo.dart';
import 'admin/admin_page.dart';
import 'admin/gruppi_schede.dart' show vociConfigurazione, vociOrganizzazione;
import 'admin/sigle_contratti.dart';
import 'archivi/archivi_page.dart';
import 'archivi/temi_sorvegliati.dart' show AvvisiNormativiPanel;
import 'mcp/chiavi_mcp.dart';
import 'mcp/richiesta_approvazione.dart'; // A5: richieste di scrittura MCP da approvare
import 'bim/bim_page.dart';
import 'contratti/contratti_page.dart';
import 'navigazione.dart';
import 'pagina_aperta.dart';
import 'percorsi_pagine.dart';
import 'permessi.dart';
import 'procedure/modelli.dart' show ProceduraProposta;
import 'procedure/pannello_procedure.dart';
import 'procedure/pulsante_procedure.dart';
import 'procedure/stato_procedure.dart';
import 'riquadro.dart';
import 'lavori_in_corso.dart' show motivoInAttesaDiVerifica;
import 'manutenzione/manutenzione_page.dart';
import 'patrimonio/cantieri_scaduti.dart';
import 'patrimonio/patrimonio_page.dart';
import 'affitti/affitti_page.dart';
import 'programmazione/programmazione_page.dart';
import 'contabilita/contabilita_page.dart';
import 'energia/energia_page.dart';
import 'energia/sottoschede.dart' show TabControllerGuardato;
import 'prevenzione_incendi/importa_strategia.dart';
import 'prevenzione_incendi/prevenzione_incendi_page.dart';
import 'procedimento/procedimento_page.dart';
import 'secondo_fattore.dart' show mostraSecondoFattore; // AURA S1
import 'assistente/assistente_page.dart';
import 'atti_page.dart';
import 'chat_ai.dart';
import 'colori_voci.dart';
import 'comuni.dart';
import 'home_page.dart';
import 'strumenti/strumenti_page.dart';
import 'trasparenza/result_manager.dart';
import 'trasparenza_area_page.dart';

/// Una macrovoce del menu principale. [chiave]: nome canonico della voce (COORDINAMENTO_AGENTI.md,
/// usato anche nella matrice dei permessi dei Gruppi); [attiva]: false = visibile ma non
/// selezionabile (es. in attesa di verifica), con [motivo] al passaggio del mouse.
class _Voce {
  const _Voce(this.chiave, this.etichetta, this.icona, this.pagina, {this.attiva = true, this.motivo});

  final String chiave;
  final String etichetta;
  final IconData icona;
  final Widget pagina;
  final bool attiva;
  final String? motivo;
}

/// Le vecchie voci del menu diventate schede di un'altra voce (richiesta dell'utente del
/// 30/11/2026): chiave canonica, etichetta (= nome della scheda), chiave della voce che le
/// contiene. Le richieste di navigazione e i collegamenti della Home verso queste voci aprono
/// la voce che le contiene, sulla scheda giusta (la scheda chiesta diventa la sotto-scheda).
/// La vecchia voce `trasparenza` è la scheda "Verifiche ANAC", la prima della nuova voce
/// "Trasparenza", che ne ha preso la chiave.
const vociSpostate = [
  ('assistente', 'Assistente', 'atti'),
  ('feedback', 'Ricerche e feedback', 'strumenti'),
  ('anticorruzione', 'Anticorruzione', 'trasparenza'),
  ('performance', 'Performance', 'trasparenza'),
  ('trasparenza', 'Verifiche ANAC', 'trasparenza'),
];

class HomeShell extends StatefulWidget {
  const HomeShell({super.key, required this.utente});

  final Utente utente;

  @override
  State<HomeShell> createState() => _HomeShellState();
}

class _HomeShellState extends State<HomeShell> {
  int _indice = 0;

  /// Scheda da aprire nella voce scelta (dalla Home, es. "Controllo atti" in "Atti").
  String? _scheda;

  /// Scheda da aprire dentro [_scheda] (es. Trasparenza → Anticorruzione → Proposte).
  String? _sottoscheda;

  /// Contratto preimpostato per Atti quando ci si arriva da Contratti ("Crea atto").
  String? _contrattoAtto;

  /// Cambia a ogni selezione del menu: la pagina viene ricreata e ricarica i dati.
  int _generazione = 0;

  /// Le pagine aperte dalla voce del menu (dettagli, editor): stanno nell'area dei contenuti,
  /// con il menu sempre visibile.
  late _PagineAperte _pagine = _PagineAperte(_pagineAperte);

  /// La chat dell'assistente sta qui: resta cambiando voce del menu e si perde all'uscita.
  final _conversazione = ConversazioneAssistente();

  /// Chat AI (25/12/2026): il riquadro con il walkie-talkie e la sua conversazione, su ogni voce.
  final _chat = StatoChatAi();

  /// Procedure guidate (26/12/2026): il riquadro e la procedura in corso, che continua cambiando voce. Uno alla volta con la chat.
  late final _procedure = StatoProcedure(area: _chat.area)
    ..suApri = _apriPagina
    ..suScritto = _aggiornaPagina;

  /// Le procedure ci sono nelle voci con la riga «Macro» attiva nei permessi; una già in corso si porta a termine anche altrove.
  bool _conProcedure(String voce) => widget.utente.vedeProcedure(voce) || _procedure.occupata;

  void _pagineAperte(int n) {
    _chat.pagineAperte(n);
    _procedure.pagineAperte(n);
  }

  @override
  void initState() {
    super.initState();
    _chat.altro = _procedure;
    _procedure.altro = _chat;
    _chat.sottopagina = () => _procedure.pagina.aperta.chiave;
    NavigazioneAura.istanza.addListener(_suNavigazione);
    // AURA: colori dei pulsanti dei menu secondo la configurazione delle funzioni (colori_voci.dart)
    ConfigurazioneVoci.istanza.addListener(_suConfigurazione);
    if (_api case final api?) {
      ConfigurazioneVoci.istanza.carica(api);
      WidgetsBinding.instance.addPostFrameCallback((_) => _avvisiAccesso(api));
    }
    PercorsoAura.istanza
      ..suMancante = _mancante
      ..suArrivo = _arriva;
    final arrivo = prendiArrivo();
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      final a = arrivo == null ? null : Arrivo.leggi(arrivo);
      a == null ? PercorsoAura.istanza.entra(_voceAperta) : _arriva(a);
    });
  }

  String get _voceAperta {
    final voci = _voci;
    return voci[_indice.clamp(0, voci.length - 1)].chiave;
  }

  void _mancante(String che) {
    if (mounted) mostraMessaggio(context, 'Il collegamento non arriva in fondo: in questa pagina non c\'è $che, o il tuo gruppo non la vede.');
  }

  /// Apre la pagina di un collegamento (stato/percorso.dart).
  void _arriva(Arrivo a) {
    final i = _voci.indexWhere((v) => pezzoPercorso(v.chiave) == a.voce || pezzoPercorso(v.etichetta) == a.voce);
    if (i < 0 || !_voci[i].attiva) {
      PercorsoAura.istanza.entra(_voceAperta);
      mostraMessaggio(context, 'Il collegamento apre «${a.voce}», che nel tuo menu non c\'è: il tuo gruppo non la vede, o l\'indirizzo è sbagliato.');
      return;
    }
    final chiave = _voci[i].chiave;
    var pezzi = a.pezzi;
    // le schede raccolte in un gruppo valgono anche senza il nome del gruppo
    if (chiave == 'prevenzione_incendi' && const ['scadenze', 'elenco-dpr-151'].contains(pezzi.firstOrNull)) {
      pezzi = ['attivita-soggette', ...pezzi];
    }
    if (chiave == 'amministrazione' && pezzi.isNotEmpty) {
      for (final (gruppo, voci) in [('organizzazione', vociOrganizzazione), ('configurazione', vociConfigurazione)]) {
        if (voci.any((v) => pezzoPercorso(v.scheda.testo) == pezzi.first)) pezzi = [gruppo, ...pezzi];
      }
    }
    final scheda = schedeDi(chiave).where((s) => pezzi.contains(pezzoPercorso(s.etichetta))).firstOrNull;
    if (scheda != null && !widget.utente.vedeScheda(chiave, scheda.etichetta)) {
      PercorsoAura.istanza.entra(_voceAperta);
      mostraMessaggio(context, 'Il tuo gruppo non vede «${scheda.etichetta}» in ${_voci[i].etichetta}: chiedi all\'amministratore.');
      return;
    }
    // l'oggetto di un avviso (una segnalazione, un'approvazione): lo apre la pagina della voce
    if (a.oggetto case final oggetto?) NavigazioneAura.istanza.lascia(chiave, {'oggetto': oggetto});
    _seleziona(i, scheda: scheda?.etichetta, arrivo: Arrivo(chiave, pezzi, a.id));
  }

  /// Avvisi all'apertura, uno dopo l'altro: per l'amministratore appena entrato gli Amministrativi senza la sigla per i contratti;
  /// per i RUP i cantieri con la fine lavori passata (anche senza un accesso nuovo: i giorni li decide il server).
  Future<void> _avvisiAccesso(ApiClient api) async {
    if (!mounted) return;
    final bool appena;
    try {
      appena = context.read<AuthState>().prendiAppenaEntrato();
    } on ProviderNotFoundException {
      return;
    }
    if (appena && widget.utente.isAdmin) await avvisaSigleMancanti(context, api);
    if (!mounted) return;
    await avvisaCantieriScaduti(context, api, suChiudi: !widget.utente.vedeProcedure('patrimonio') ? null : (cantiere) => _procedure.proponi(ProceduraProposta(
          'patrimonio.sedi.chiudi_cantiere',
          titolo: 'Chiudi il cantiere di una sede o di un padiglione',
          descrizione: 'Controlla che cosa manca, fa completare i dati e toglie il segno «In costruzione».',
          valori: {'cantiere': cantiere},
        )));
  }

  /// L'API, se c'è (nei test delle singole pagine può mancare).
  ApiClient? get _api {
    try {
      return context.read<ApiClient>();
    } on ProviderNotFoundException {
      return null;
    }
  }

  void _suConfigurazione() {
    if (mounted) setState(() {});
  }

  @override
  void dispose() {
    NavigazioneAura.istanza.removeListener(_suNavigazione);
    // la configurazione resta: la rilegge la HomeShell successiva (es. dopo un nuovo accesso)
    ConfigurazioneVoci.istanza.removeListener(_suConfigurazione);
    _conversazione.dispose();
    _chat.dispose();
    PercorsoAura.istanza
      ..suMancante = null
      ..suArrivo = null
      ..esci();
    _procedure.dispose();
    super.dispose();
  }

  /// Una pagina chiede di passare a un'altra voce (es. Contratti → Atti, scheda Crea atto).
  void _suNavigazione() {
    final r = NavigazioneAura.istanza.richiesta;
    if (r == null) return;
    // il contratto è di «Atti»; i parametri delle altre voci li prende la loro pagina quando si costruisce
    _apri(r.voce, r.scheda,
        contratto: r.voce == 'atti' ? (NavigazioneAura.istanza.prendiParametri(r.voce)?['contratto_id'] as String?) : null);
  }

  /// Apre la voce [voce] (chiave canonica o etichetta, anche di una voce diventata scheda: vedi
  /// [vociSpostate]) sulla [scheda].
  void _apri(String voce, String? scheda, {String? contratto}) {
    final (chiave, nome, sotto) = switch (vociSpostate.where((v) => v.$1 == voce || v.$2 == voce).firstOrNull) {
      // la scheda chiesta è già una scheda della voce che la contiene (es. 'trasparenza', 'Anticorruzione')
      (_, _, final contenitore)? when vociSpostate.any((v) => v.$3 == contenitore && v.$2 == scheda) =>
        (contenitore, scheda, null),
      (_, final etichetta, final contenitore)? => (contenitore, etichetta, scheda),
      null => (voce, scheda, null),
    };
    final i = _voci.indexWhere((v) => v.chiave == chiave || v.etichetta == chiave);
    if (i >= 0) _seleziona(i, scheda: nome, sottoscheda: sotto, contratto: contratto);
  }

  /// `apri "…"` di una procedura guidata: la [pagina] (`energia.arera#Indagini`) a qualsiasi livello. false: la voce non c'è per
  /// l'utente, non vuole lasciare la pagina aperta, o una scheda non compare.
  Future<bool> _apriPagina(String pagina) async {
    final d = DestinazionePagina.da(pagina, widget.utente);
    if (d == null) return false;
    final stato = _procedure.pagina;
    // ci siamo già (e senza un dettaglio aperto sopra): non si ricarica, l'utente può aver scritto qualcosa
    if (stato.aperta.principale == d.principale && _pagine.pagine <= 1 && inizianoCon(stato.aperta.etichette, d.schede)) return true;
    final i = _voci.indexWhere((v) => v.chiave == d.principale);
    if (i < 0 || !await _seleziona(i, scheda: d.scheda, sottoscheda: d.sottoscheda)) return false;
    await WidgetsBinding.instance.endOfFrame; // la pagina nuova c'è, con le sue barre
    return mounted && await stato.apri(d.schede);
  }

  /// Una procedura ha scritto dei dati: la pagina aperta si rilegge, sulla stessa scheda. false: c'è un dettaglio aperto o del
  /// lavoro non salvato, che andrebbe perso.
  Future<bool> _aggiornaPagina() async {
    if (_pagine.pagine > 1 ||
        _pagine.rotte.any((r) => r.popDisposition == RoutePopDisposition.doNotPop) ||
        (ResultManager.modificheNonSalvate?.call() ?? false) ||
        (TabControllerGuardato.guardia?.serve() ?? false)) {
      return false;
    }
    final schede = _procedure.pagina.aperta.etichette;
    if (!await _seleziona(_indice.clamp(0, _voci.length - 1), scheda: _scheda, sottoscheda: _sottoscheda, contratto: _contrattoAtto)) return false;
    await WidgetsBinding.instance.endOfFrame;
    if (mounted) _procedure.pagina.apri(schede).ignore();
    return true;
  }

  /// true se la voce si è aperta.
  Future<bool> _seleziona(int i, {String? scheda, String? sottoscheda, String? contratto, Arrivo? arrivo}) async {
    final voci = _voci;
    if (i < 0 || i >= voci.length || !voci[i].attiva) return false; // voce disattivata o assente
    if (!await _puoiLasciare() || !mounted) return false;
    _procedure.pagina.annullaApertura(); // una scheda che una procedura aspettava di aprire nella pagina lasciata
    PermessoScheda.azzera(); // la voce nuova parte dal suo permesso
    // la configurazione si cambia in Amministrazione e in Archivi: uscendo da lì si rilegge
    // subito (anche la memoria dell'API), altrimenti se è più vecchia di un minuto
    final precedente = _indice < voci.length ? voci[_indice].chiave : null;
    if (_api case final api?) {
      if (precedente == 'amministrazione' || precedente == 'archivi') {
        ConfigurazioneVoci.istanza.carica(api, aggiorna: true);
      } else {
        ConfigurazioneVoci.istanza.seVecchia(api);
      }
    }
    setState(() {
      _indice = i;
      _scheda = scheda;
      _sottoscheda = sottoscheda;
      _contrattoAtto = contratto;
      _generazione++;
      _pagine = _PagineAperte(_pagineAperte);
      _pagineAperte(1);
    });
    PercorsoAura.istanza.entra(voci[i].chiave, arrivo: arrivo);
    return true;
  }

  /// La pagina della trasparenza può avere un documento non salvato nell'editor: quelli già
  /// salvati si aggiornano da soli, per gli altri si chiede conferma.
  Future<bool> _puoiLasciare() async {
    // una pagina aperta con modifiche da confermare (es. un editor) chiede lei cosa fare; se
    // si esce, si resta sulla voce e il menu si può cliccare di nuovo
    if (_pagine.rotte.any((r) => r.popDisposition == RoutePopDisposition.doNotPop)) {
      await _pagine.navigator?.maybePop();
      return false;
    }
    await ResultManager.salvaModifiche?.call();
    if (!(ResultManager.modificheNonSalvate?.call() ?? false) || !mounted) return true;
    return conferma(
      context,
      'Modifiche non salvate',
      'Il documento aperto nei risultati della trasparenza non è salvato: lasciando la pagina andrà perso.',
    );
  }

  /// Le macrovoci del menu, nell'ordine di AURA: Home (AURA-Home), Patrimonio, Contratti, Atti (con l'Assistente
  /// come ultima scheda), Procedimento, Contabilità, BIM (dopo Procedimento dal 25/12/2026), Affitti, Manutenzione, Prev. incendi, Energia, Archivi, Trasparenza (Verifiche
  /// ANAC, Anticorruzione, Performance), Strumenti (con Ricerche e feedback), Amministrazione.
  ///
  /// Permessi del gruppo (Amministrazione → Organizzazione → Gruppi, chiavi di [vociMenu]): una voce compare se
  /// il gruppo vede almeno una delle sue schede (o la voce, se non ha schede) e se moduli
  /// dell'ente e ruoli dell'utente la permettono come prima; le pagine tolgono dalla barra le
  /// schede «Inattivo». L'amministratore vede sempre tutto.
  List<_Voce> get _voci {
    final u = widget.utente;
    final redazione = u.modulo('redazione'); // redazione e controllo degli atti
    final assistente = AttiPage.assistente(u); // chat con l'LLM, per tutti gli utenti dell'ente
    // ricerche registrate e feedback: oggi ci sono solo quelle della mappatura e dei procedimenti
    // (questi anche con la sola trasparenza)
    final ricerche = (u.modulo('anticorruzione') || u.modulo('trasparenza')) && u.isAnalisiRicerche;
    // verifiche ANAC (trasparenza di attiPA), anticorruzione e performance, secondo moduli e ruoli
    final trasparenza = AreaTrasparenzaPage.schede(u);
    final strumenti = u.vedeScheda('strumenti', 'Da PDF a documento modificabile') || u.vedeScheda('strumenti', 'Macro') ||
        (ricerche && u.vedeScheda('strumenti', 'Ricerche e feedback'));
    final moduli = [
      // AURA: le voci dell'Ufficio tecnico, per tutti gli utenti (secondo i Gruppi)
      if (u.vedeVoce('patrimonio'))
        const _Voce('patrimonio', 'Patrimonio', Icons.location_city_outlined, PatrimonioPage()),
      // Programmazione (31/12/2026): cruscotto della direzione, finanziamenti
      if (u.vedeVoce('programmazione'))
        const _Voce('programmazione', 'Programmazione', Icons.insights_outlined, ProgrammazionePage()),
      if (u.vedeVoce('contratti'))
        _Voce('contratti', 'Contratti', Icons.handshake_outlined, ContrattiPage(scheda: _scheda)),
      // bozze, libreria normativa, controllo e modelli e l'assistente: schede della stessa voce
      if ((redazione && AttiPage.schede(u).isNotEmpty) || assistente)
        _Voce('atti', 'Atti', Icons.description_outlined, AttiPage(
          utente: u,
          scheda: _scheda,
          contrattoId: _contrattoAtto,
          conversazione: assistente ? _conversazione : null,
        )),
      // Procedimento (23/12/2026): fasi, attività, corrispondenza, conti, certificati e incarichi di un contratto
      if (u.vedeVoce('procedimento'))
        _Voce('procedimento', 'Procedimento', Icons.account_tree_outlined, ProcedimentoPage(scheda: _scheda, contrattoId: _contrattoAtto)),
      // Contabilità (23/12/2026): documenti dai file XPWE, fatture, quadro economico
      if (u.vedeVoce('contabilita'))
        const _Voce('contabilita', 'Contabilità', Icons.calculate_outlined, ContabilitaPage()),
      // BIM (24/12/2026): modelli IFC delle sedi, visualizzatore, verifiche, cantiere
      if (u.vedeVoce('bim')) _Voce('bim', 'BIM', Icons.view_in_ar_outlined, BimPage(scheda: _scheda)),
      // Affitti (23/12/2026): locazioni attive e passive, condomini, immobili da reddito, aste
      if (u.vedeVoce('affitti')) const _Voce('affitti', 'Affitti', Icons.real_estate_agent_outlined, AffittiPage()),
      // Manutenzione (21/12/2026: Sedi con la mappa 2D/3D e Padiglioni), Prev. incendi, Energia
      if (u.vedeVoce('manutenzione'))
        const _Voce('manutenzione', 'Manutenzione', Icons.engineering_outlined, ManutenzionePage()),
      if (u.vedeVoce('prevenzione_incendi'))
        const _Voce('prevenzione_incendi', 'Prev. incendi', Icons.local_fire_department_outlined, PrevenzioneIncendiPage(azione: _importaStrategia)),
      if (u.vedeVoce('energia'))
        const _Voce('energia', 'Energia', Icons.bolt_outlined, EnergiaPage()),
      if (u.vedeVoce('archivi')) _Voce('archivi', 'Archivi', Icons.folder_copy_outlined, ArchiviPage(scheda: _scheda)),
      // attiva se almeno una scheda lo è (Performance: solo per gli amministratori)
      if (trasparenza.isNotEmpty)
        _Voce('trasparenza', 'Trasparenza', Icons.visibility_outlined,
            AreaTrasparenzaPage(utente: u, scheda: _scheda, sottoscheda: _sottoscheda),
            attiva: trasparenza.any((s) => s.attiva), motivo: motivoInAttesaDiVerifica),
      // per tutti gli utenti, qualunque modulo abbia l'ente (es. da PDF a documento modificabile);
      // Ricerche e feedback disattivata per tutti tranne gli amministratori, in attesa di verifica
      if (strumenti)
        _Voce('strumenti', 'Strumenti', Icons.build_outlined,
            StrumentiPage(ricerche: ricerche, ricercheAttive: u.isAdmin, scheda: _scheda)),
      // chi non è amministratore ci trova solo la scheda RUP, se il suo gruppo la usa
      if (u.isAdmin || u.vedeScheda('amministrazione', 'RUP'))
        const _Voce('amministrazione', 'Amministrazione', Icons.admin_panel_settings_outlined, AdminPage()),
    ];
    // la pagina iniziale, aperta dopo l'accesso: da lì si va ai moduli (solo quelli attivi);
    // la vedono tutti, non dipende dai permessi (25/12/2026)
    return [
      _Voce('home', 'AURA-Home', Icons.home_outlined, HomePage(
        utente: u,
        moduli: [for (final m in moduli) if (m.attiva) (m.etichetta, m.icona)],
        onApri: _apri,
      )),
      ...moduli,
    ];
  }

  /// Testo per l'assistenza configurato dall'ente.
  void _assistenza() => showDialog<void>(
        context: context,
        builder: (c) => PointerInterceptor(
          child: AlertDialog(
            title: const Text('Assistenza'),
            content: SizedBox(width: 480, child: TestoAssistenza(widget.utente.ente.assistenza!)),
            actions: [TextButton(onPressed: () => Navigator.pop(c), child: const Text('Chiudi'))],
          ),
        ),
      );

  /// Cambio della password (solo utenti dell'app: quelle di dominio si cambiano in AD).
  Future<void> _cambiaPassword() async {
    final attuale = TextEditingController();
    final nuova = TextEditingController();
    final ripeti = TextEditingController();
    final auth = context.read<AuthState>();
    String? errore;
    var salvataggio = false;
    // il cambio lo fa la finestra, che si chiude solo se riesce (una password sbagliata si corregge lì)
    final ok = await showDialog<bool>(
      context: context,
      // PointerInterceptor: la finestra può aprirsi sopra l'editor della trasparenza (un
      // iframe), che altrimenti riceverebbe i clic
      builder: (c) => LiberaAllaFine([attuale, nuova, ripeti], child: PointerInterceptor(child: StatefulBuilder(
          builder: (c, aggiorna) => AlertDialog(
        title: const Text('Cambia la password'),
        content: SizedBox(
          width: 380,
          child: Column(mainAxisSize: MainAxisSize.min, children: [
            TextField(controller: attuale, obscureText: true, decoration: const InputDecoration(labelText: 'Password attuale')),
            TextField(
              controller: nuova,
              obscureText: true,
              decoration: InputDecoration(
                labelText: 'Nuova password',
                helperText: aiutoPassword(amministratore: widget.utente.isAdmin),
                helperMaxLines: 2,
              ),
            ),
            TextField(controller: ripeti, obscureText: true, decoration: const InputDecoration(labelText: 'Ripeti la nuova password')),
            if (errore != null)
              Padding(
                padding: const EdgeInsets.only(top: 12),
                child: Text(errore!, style: TextStyle(color: Theme.of(c).colorScheme.error)),
              ),
          ]),
        ),
        actions: [
          TextButton(onPressed: salvataggio ? null : () => Navigator.pop(c, false), child: const Text('Annulla')),
          FilledButton(
            onPressed: salvataggio
                ? null
                : () async {
                    if (nuova.text != ripeti.text) return aggiorna(() => errore = 'Le due password nuove non coincidono');
                    if (await salvaDallaFinestra(c, () => auth.cambiaPassword(attuale.text, nuova.text),
                            (e, s) => aggiorna(() => (errore, salvataggio) = (e, s))) &&
                        c.mounted) {
                      Navigator.pop(c, true);
                    }
                  },
            child: const Text('Cambia'),
          ),
        ],
      )))),
    );
    if (ok == true && mounted) mostraMessaggio(context, 'Password cambiata: le altre sessioni sono state chiuse');
  }

  String _iniziale(String nome) => nome.isEmpty ? '?' : nome.substring(0, 1).toUpperCase();

  /// Settore e decreto di incarico dell'utente (precompilano gli atti) e struttura
  /// organizzativa: questa si sceglie una sola volta, poi la cambia l'amministratore.
  /// Menu utente → Avvisi normativi: gli avvisi personali e la preferenza «ricevi avvisi normativi»
  /// (monitoraggio normativo, 6/12/2026), raggiungibili anche senza permessi su Archivi.
  Future<void> _avvisiNormativi() => showDialog<void>(
        context: context,
        builder: (c) => PointerInterceptor(
          child: Dialog(
            child: SizedBox(
              width: 900,
              height: 640,
              child: Column(children: [
                ListTile(
                  title: const Text('Avvisi normativi'),
                  trailing: IconButton(
                    tooltip: 'Chiudi',
                    icon: const Icon(Icons.close),
                    onPressed: () => Navigator.of(c).pop(),
                  ),
                ),
                const Divider(height: 1),
                const Expanded(child: AvvisiNormativiPanel()),
              ]),
            ),
          ),
        ),
      );

  Future<void> _profilo() async {
    final utente = context.read<AuthState>().utente ?? widget.utente;
    final ufficio = TextEditingController(text: utente.ufficio ?? '');
    final decreto = TextEditingController(text: utente.decretoIncarico ?? '');
    var strutture = const <Map<String, dynamic>>[];
    try {
      strutture = ((await apiDi(context).get('/api/v1/ente/strutture')) as List).cast<Map<String, dynamic>>();
    } catch (_) {
      // senza l'elenco la struttura non si sceglie; il resto del profilo si modifica
    }
    if (!mounted) return;
    String nome(Map<String, dynamic> s) => '${s['codice']} - ${s['descrizione']}';
    final assegnata = strutture.where((s) => s['id'] == utente.strutturaId).firstOrNull;
    String? scelta;
    final auth = context.read<AuthState>();
    String? errore;
    var salvataggio = false;
    final ok = await showDialog<bool>(
      context: context,
      // PointerInterceptor: come sopra, la finestra può aprirsi sopra l'editor della trasparenza
      builder: (c) => LiberaAllaFine([ufficio, decreto], child: PointerInterceptor(child: StatefulBuilder(builder: (c, aggiorna) => AlertDialog(
        title: const Text('Il mio profilo'),
        content: SizedBox(
          width: 420,
          child: Column(mainAxisSize: MainAxisSize.min, children: [
            ListTile(
              contentPadding: EdgeInsets.zero,
              title: Text(utente.nomeCompleto),
              subtitle: Text(utente.username),
            ),
            if (utente.strutturaId != null)
              InputDecorator(
                decoration: const InputDecoration(
                  labelText: 'Struttura organizzativa',
                  helperText: 'Per cambiarla rivolgiti all\'amministratore.',
                ),
                child: Text(assegnata == null ? 'Assegnata' : nome(assegnata)),
              )
            else if (strutture.isNotEmpty)
              DropdownButtonFormField<String?>(
                initialValue: scelta,
                isExpanded: true,
                decoration: const InputDecoration(
                  labelText: 'Struttura organizzativa',
                  helperText: 'Si sceglie una sola volta: per cambiarla poi serve l\'amministratore.',
                  helperMaxLines: 2,
                ),
                items: [
                  const DropdownMenuItem(value: null, child: Text('Non indicata')),
                  for (final s in strutture.where((s) => s['attiva'] == true))
                    DropdownMenuItem(value: s['id'] as String, child: Text(nome(s), overflow: TextOverflow.ellipsis)),
                ],
                onChanged: (v) => aggiorna(() => scelta = v),
              ),
            const SizedBox(height: 12),
            TextField(
              controller: ufficio,
              decoration: const InputDecoration(
                labelText: 'Settore',
                helperText: 'Usato per precompilare gli atti. Se in Active Directory è indicato il '
                    'reparto, all\'accesso viene aggiornato da lì.',
                helperMaxLines: 3,
              ),
            ),
            const SizedBox(height: 12),
            TextField(
              controller: decreto,
              decoration: const InputDecoration(
                labelText: 'Decreto di conferimento dell\'incarico',
                hintText: 'del Sindaco n. 12 del 3 gennaio 2026',
                helperText: 'Richiamato negli atti per la competenza ad adottarli (art. 107 TUEL).',
                helperMaxLines: 2,
              ),
            ),
            if (errore != null)
              Padding(
                padding: const EdgeInsets.only(top: 12),
                child: Text(errore!, style: TextStyle(color: Theme.of(c).colorScheme.error)),
              ),
          ]),
        ),
        actions: [
          TextButton(onPressed: salvataggio ? null : () => Navigator.pop(c, false), child: const Text('Annulla')),
          FilledButton(
            onPressed: salvataggio
                ? null
                : () async {
                    if (await salvaDallaFinestra(
                            c,
                            () => auth.aggiornaProfilo(
                                ufficio: ufficio.text.trim(), decretoIncarico: decreto.text.trim(), strutturaId: scelta),
                            (e, s) => aggiorna(() => (errore, salvataggio) = (e, s))) &&
                        c.mounted) {
                      Navigator.pop(c, true);
                    }
                  },
            child: const Text('Salva'),
          ),
        ],
      )))),
    );
    if (ok == true && mounted) mostraMessaggio(context, 'Profilo aggiornato');
  }

  @override
  Widget build(BuildContext context) {
    final voci = _voci;
    final indice = _indice.clamp(0, voci.length - 1);
    final misura = MediaQuery.sizeOf(context);
    final menu = MenuPrincipale.scegli(misura, voci.length);

    final menuUtente = PopupMenuButton<String>(
      tooltip: widget.utente.nomeCompleto,
      icon: CircleAvatar(child: Text(_iniziale(widget.utente.nomeCompleto))),
      // PointerInterceptor: il menu può aprirsi sopra l'editor della trasparenza (un
      // iframe), che altrimenti riceverebbe i clic
      itemBuilder: (_) => [
        PopupMenuItem(
          enabled: false,
          child: PointerInterceptor(
            child: Text('${widget.utente.nomeCompleto}\n${widget.utente.ruoli.join(', ')}'
                '\n${widget.utente.ente.nome}'
                '${widget.utente.ufficio != null ? '\n${widget.utente.ufficio}' : ''}'),
          ),
        ),
        for (final (valore, testo) in [
          ('profilo', 'Il mio profilo'),
          ('avvisi', 'Avvisi normativi'),
          ('mcp', 'Chiavi per strumenti MCP'),
          ('richieste_mcp', 'Richieste da approvare'), // A5 (mikeoss/strumenti)
          if (widget.utente.ente.assistenza != null) ('assistenza', 'Assistenza'),
          if (widget.utente.locale) ('password', 'Cambia la password'),
          if (widget.utente.isAdmin) ('secondo_fattore', 'Secondo fattore'), // AURA S1
          ('informazioni', 'Informazioni e licenza'),
          ('esci', 'Esci'),
        ])
          PopupMenuItem(
            value: valore,
            padding: EdgeInsets.zero,
            child: PointerInterceptor(
              // il clic lo gestisce direttamente la voce: sul web l'intercettore (serve sopra le
              // mappe e i PDF) a volte assorbiva il primo clic e «Esci» andava ripetuto
              child: Builder(
                builder: (ctx) => GestureDetector(
                  behavior: HitTestBehavior.opaque,
                  onTap: () => Navigator.of(ctx).pop(valore),
                  child: Container(
                    height: 48,
                    padding: const EdgeInsets.symmetric(horizontal: 16),
                    alignment: Alignment.centerLeft,
                    child: Text(testo),
                  ),
                ),
              ),
            ),
          ),
      ],
      onSelected: (v) async {
        if (v == 'esci' && await _puoiLasciare() && context.mounted) context.read<AuthState>().logout();
        if (v == 'profilo') _profilo();
        if (v == 'assistenza') _assistenza();
        if (v == 'password') _cambiaPassword();
        if (v == 'informazioni' && context.mounted) mostraInformazioni(context);
        if (v == 'avvisi' && context.mounted) _avvisiNormativi();
        if (v == 'mcp' && context.mounted) mostraChiaviMcp(context);
        if (v == 'richieste_mcp' && context.mounted) mostraRichiesteMcp(context); // A5
        if (v == 'secondo_fattore' && context.mounted) mostraSecondoFattore(context); // AURA S1
      },
    );

    // Solo la pagina selezionata, con una chiave nuova a ogni selezione: niente dati vecchi
    final contenuto = VoceAttiva(chiave: voci[indice].chiave, scheda: _scheda, child: NelPercorso(
      child: Navigator(
      key: ValueKey(_generazione),
      observers: [_pagine],
      // AURA: le voci senza schede (Home, Energia) con il permesso del gruppo sulla
      // voce; quelle con le schede lo mettono scheda per scheda («Mostra» = sola consultazione)
      onGenerateRoute: (impostazioni) => MaterialPageRoute(
        settings: impostazioni,
        builder: (context) => schedeDi(voci[indice].chiave).isEmpty && voci[indice].chiave != 'home' // la Home lo mette da sé, sotto la sua barra
            ? PermessoScheda.voce(context, voci[indice].chiave, child: voci[indice].pagina)
            : voci[indice].pagina,
      ),
    )));
    _chat.pagina = voci[indice].chiave;
    _procedure.pagina.principale = voci[indice].chiave;
    final conChat = vedeChatAi(widget.utente, voci[indice].chiave);
    final conProcedure = _conProcedure(voci[indice].chiave);
    if (!conProcedure && _procedure.aperta) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) _procedure.chiudi();
      });
    }
    // Il frame centrale: in alto la barra fissa con il nome della macrovoce (sotto, le pagine
    // mettono la loro barra delle schede, anch'essa fissa); scorre solo il contenuto
    final centrale = Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      _BarraVoce(voce: voci[indice], ente: widget.utente.ente.nome, chat: conChat ? _chat : null, procedure: conProcedure ? _procedure : null),
      const Divider(height: 1),
      Expanded(child: contenuto),
    ]);

    if (menu != MenuPrincipale.hamburger) {
      return Scaffold(
        body: Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          // sempre verticale a sinistra: macrovoci dalla Home (scorrono se non ci stanno), menu
          // utente in basso
          MenuLaterale(
            conEtichette: menu == MenuPrincipale.laterale,
            selezionata: indice,
            onSeleziona: _seleziona,
            utente: menuUtente,
            voci: [for (final v in voci) _voceMenu(v)],
          ),
          const VerticalDivider(width: 1),
          Expanded(child: _conChat(centrale, conChat, voci[indice].chiave, misura.width)),
        ]),
      );
    }
    // schermi molto stretti (telefono): le macrovoci in un pannello laterale a scomparsa
    return Scaffold(
      appBar: AppBar(
        title: Text(voci[indice].etichetta),
        actions: [
          const PulsanteCollegamento(),
          if (conProcedure) _inAlto(_procedure, () => PulsanteProcedure(stato: _procedure, soloIcona: true, nellaBarra: false)),
          if (conChat) _inAlto(_chat, () => PulsanteChatAi(stato: _chat, soloIcona: true, nellaBarra: false)),
          menuUtente,
        ],
      ),
      drawer: _pannelloVoci(voci, indice),
      body: _conChat(contenuto, conChat, voci[indice].chiave, misura.width, telefono: true),
    );
  }

  /// L'area della pagina con il riquadro della Chat AI o delle Procedure sopra, a destra, quando è aperto: circa un quarto dello
  /// schermo, tutta la larghezza sul telefono. Lo Stack c'è sempre, così aprendo il riquadro la pagina non si ricrea.
  Widget _conChat(Widget pagina, bool conChat, String voce, double schermo, {bool telefono = false}) {
    final conStato = RegistroPagina(stato: _procedure.pagina, child: _conProcedure(voce) ? Procedure(stato: _procedure, child: pagina) : pagina);
    return LayoutBuilder(
      builder: (context, vincoli) {
        Widget riquadro(StatoRiquadro stato, Widget Function() pannello) => ListenableBuilder(
              listenable: stato,
              builder: (context, _) => !stato.aperta
                  ? const SizedBox.shrink()
                  : Positioned(
                      top: stato.alto,
                      right: 0,
                      bottom: 0,
                      width: telefono ? vincoli.maxWidth : PannelloChatAi.larghezza(schermo, vincoli.maxWidth),
                      child: pannello(),
                    ),
            );
        return Stack(key: _chat.area, fit: StackFit.expand, children: [
          Positioned.fill(child: conChat ? ChatAi(stato: _chat, child: conStato) : conStato),
          // Procedure a disposizione anche della chat, che le può proporre
          if (conChat)
            riquadro(_chat, () {
              final chat = PannelloChatAi(stato: _chat, utente: widget.utente, pagina: voce, chiudiAprendo: telefono);
              return _conProcedure(voce) ? Procedure(stato: _procedure, child: chat) : chat;
            }),
          riquadro(_procedure, () => PannelloProcedure(stato: _procedure, utente: widget.utente, telefono: telefono)),
        ]);
      },
    );
  }

  /// Sul telefono, un pulsante nella barra in alto quando la pagina non ha una barra delle schede.
  Widget _inAlto(StatoRiquadro stato, Widget Function() pulsante) =>
      ListenableBuilder(listenable: stato, builder: (context, _) => stato.inBarra ? const SizedBox.shrink() : pulsante());

  /// La voce del menu laterale con il colore del suo stato (colori_voci.dart: Usa blu come
  /// sempre, Mostra verde, non configurata arancio), il puntino arancio se lo è solo qualche
  /// scheda e la guida per la modalità guida (prima riga: lo stato).
  VoceMenu _voceMenu(_Voce v) {
    final u = widget.utente;
    return VoceMenu(
      v.etichetta,
      v.icona,
      attiva: v.attiva,
      motivo: v.motivo,
      stato: statoPrincipale(u, v.chiave),
      segno: qualcheSchedaNonConfigurata(u, v.chiave),
      guida: () => conStato(Guida(v.etichetta, ['${suggerimentoDi(v.etichetta)}.']), u, v.chiave, principale: true),
    );
  }

  /// Il pannello del menu hamburger: tutte le voci, con icona e nome, quella aperta evidenziata.
  Widget _pannelloVoci(List<_Voce> voci, int indice) => Drawer(
        // PointerInterceptor: il pannello può aprirsi sopra l'editor della trasparenza (un
        // iframe), che altrimenti riceverebbe i clic
        child: PointerInterceptor(
          child: Builder(
            // colonna intera e non elenco pigro: con 15 voci l'ultima è fuori dallo schermo del telefono e deve esistere lo stesso
            builder: (context) => SingleChildScrollView(child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              SafeArea(
                bottom: false,
                child: Padding(
                  padding: const EdgeInsets.fromLTRB(16, 16, 16, 8),
                  child: Text(widget.utente.ente.nome, style: Theme.of(context).textTheme.titleMedium),
                ),
              ),
              const Divider(),
              for (final (i, v) in voci.indexed)
                ListTile(
                  // colore dello stato (colori_voci.dart); «Usa» com'è
                  iconColor: colorePulsante(statoPrincipale(widget.utente, v.chiave)),
                  textColor: colorePulsante(statoPrincipale(widget.utente, v.chiave)),
                  selectedColor: colorePulsante(statoPrincipale(widget.utente, v.chiave)),
                  leading: Icon(v.icona),
                  title: Text(v.etichetta),
                  subtitle: v.attiva ? null : const Text('Disattivata'),
                  enabled: v.attiva,
                  selected: i == indice,
                  onTap: () {
                    Scaffold.of(context).closeDrawer();
                    _seleziona(i);
                  },
                ),
            ])),
          ),
        ),
      );
}

/// Come si mostra il menu principale, secondo lo spazio. In AURA è sempre verticale a sinistra
/// (le macrovoci scorrono se non ci stanno in altezza); solo sugli schermi molto stretti
/// (telefono) diventa un pannello a scomparsa.
enum MenuPrincipale {
  laterale, // barra a sinistra con icone e nomi
  lateraleIcone, // barra a sinistra con le sole icone (il nome al passaggio del mouse)
  hamburger; // icona nella barra in alto, voci in un pannello laterale (schermi molto stretti)

  static const larghezzaMinima = 600.0; // sotto: hamburger
  static const larghezzaEtichette = 900.0; // da qui: icone con i nomi

  static MenuPrincipale scegli(Size misura, [int voci = 0]) {
    if (misura.width < larghezzaMinima) return hamburger;
    if (misura.width < larghezzaEtichette) return lateraleIcone;
    return laterale;
  }
}

/// Una macrovoce del [MenuLaterale].
class VoceMenu {
  const VoceMenu(
    this.etichetta,
    this.icona, {
    this.attiva = true,
    this.motivo,
    this.stato = StatoPulsante.usa,
    this.segno = false,
    this.guida,
  });

  final String etichetta;
  final IconData icona;
  final bool attiva;
  final String? motivo; // perché è disattivata

  /// Colore di icona, nome e bordo (colori_voci.dart).
  final StatoPulsante stato;

  /// Puntino arancio: qualche scheda della voce non è configurata.
  final bool segno;

  /// Guida della voce in modalità guida (null: il clic annulla la modalità, come prima).
  final Guida Function()? guida;
}

/// Menu principale verticale a sinistra: le macrovoci a partire dalla Home (scorrono con la
/// rotella o il trascinamento se non ci stanno in altezza) e il menu utente in basso, sempre
/// visibili. Niente logo in alto (richiesta dell'utente del 30/11/2026).
/// Nello stile della NavigationRail di Material 3 (indicatore a pillola sull'icona).
class MenuLaterale extends StatefulWidget {
  const MenuLaterale({
    super.key,
    required this.voci,
    required this.selezionata,
    required this.onSeleziona,
    required this.utente,
    this.conEtichette = true,
  });

  final List<VoceMenu> voci;
  final int selezionata;
  final ValueChanged<int> onSeleziona;
  final Widget utente;
  final bool conEtichette;

  /// Spazio in più per la barra di scorrimento, quando le voci non ci stanno in altezza.
  static const larghezzaBarra = 14.0;

  @override
  State<MenuLaterale> createState() => _MenuLateraleState();
}

class _MenuLateraleState extends State<MenuLaterale> {
  final _scorrimento = ScrollController();
  bool _scorre = false;

  @override
  void dispose() {
    _scorrimento.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final colori = Theme.of(context).colorScheme;
    final larghezza = widget.conEtichette ? 96.0 : 72.0;
    return Material(
      color: colori.surface,
      child: SizedBox(
        width: larghezza + (_scorre ? MenuLaterale.larghezzaBarra : 0),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Expanded(
            // la barra di scorrimento sta di fianco alle icone, non sopra: se serve, la fascia si allarga
            child: NotificationListener<ScrollMetricsNotification>(
              onNotification: (n) {
                final scorre = n.metrics.maxScrollExtent > 0;
                if (scorre != _scorre) setState(() => _scorre = scorre);
                return false;
              },
              child: Scrollbar(
                controller: _scorrimento,
                thumbVisibility: _scorre,
                child: ScrollConfiguration(
                  behavior: ScrollConfiguration.of(context).copyWith(scrollbars: false),
                  child: ListView(
                    controller: _scorrimento,
                    padding: EdgeInsets.only(top: 12, bottom: 4, right: _scorre ? MenuLaterale.larghezzaBarra : 0),
                    children: [
                      for (final (i, v) in widget.voci.indexed)
                        _VoceLaterale(
                          voce: v,
                          selezionata: i == widget.selezionata,
                          conEtichetta: widget.conEtichette,
                          onTap: v.attiva ? () => widget.onSeleziona(i) : null,
                        ),
                    ],
                  ),
                ),
              ),
            ),
          ),
          SizedBox(width: larghezza, child: Padding(padding: const EdgeInsets.symmetric(vertical: 12), child: Center(heightFactor: 1, child: widget.utente))),
        ]),
      ),
    );
  }
}

class _VoceLaterale extends StatelessWidget {
  const _VoceLaterale({required this.voce, required this.selezionata, required this.conEtichetta, this.onTap});

  final VoceMenu voce;
  final bool selezionata;
  final bool conEtichetta;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final colori = tema.colorScheme;
    final attiva = onTap != null;
    // AURA (8/12/2026): «Mostra» verde, non configurata arancio, con il bordo della pillola;
    // «Usa» com'era (colori_voci.dart)
    final dello = attiva ? colorePulsante(voce.stato) : null;
    final colore = !attiva
        ? colori.onSurface.withValues(alpha: 0.38)
        : dello ??
            (selezionata ? colori.onSecondaryContainer : colori.onSurfaceVariant);
    final pillola = AnimatedContainer(
      duration: const Duration(milliseconds: 150),
      width: 56,
      height: 32,
      decoration: BoxDecoration(
        color: !selezionata
            ? Colors.transparent
            : dello == null
                ? colori.secondaryContainer
                : Color.alphaBlend(dello.withValues(alpha: 0.12), colori.surface),
        borderRadius: BorderRadius.circular(16),
        border: dello == null ? null : Border.all(color: dello, width: 1.5),
      ),
      child: Icon(voce.icona, color: colore),
    );
    // il puntino arancio: qualche scheda della voce non è configurata
    final icona = !voce.segno
        ? pillola
        : Stack(clipBehavior: Clip.none, children: [
            pillola,
            Positioned(
              right: -2,
              top: -2,
              child: Container(
                key: const ValueKey('segno-non-configurata'),
                width: 10,
                height: 10,
                decoration: BoxDecoration(
                  color: ColoriVoci.nonConfigurata,
                  shape: BoxShape.circle,
                  border: Border.all(color: colori.surface, width: 1.5),
                ),
              ),
            ),
          ]);
    final suggerimento = !attiva
        ? '${voce.etichetta}: ${voce.motivo ?? 'voce disattivata'}'
        : voce.stato == StatoPulsante.nonConfigurata
            ? '${voce.etichetta}: funzione non ancora configurata'
            : voce.segno
                ? '${voce.etichetta}: alcune schede non sono ancora configurate'
                : voce.stato == StatoPulsante.mostra
                    ? '${voce.etichetta}: sola consultazione'
                    : voce.etichetta;
    return MarcaGuida(
      guida: voce.guida,
      child: Semantics(
        button: true,
        selected: selezionata,
        enabled: attiva,
        label: suggerimento,
        excludeSemantics: true,
        child: Tooltip(
          message: suggerimento,
          waitDuration: conEtichetta ? const Duration(milliseconds: 800) : Duration.zero,
          child: InkWell(
            onTap: onTap,
            mouseCursor: attiva ? SystemMouseCursors.click : SystemMouseCursors.forbidden,
            child: Padding(
              padding: EdgeInsets.symmetric(vertical: conEtichetta ? 6 : 8, horizontal: 4),
              child: Column(mainAxisSize: MainAxisSize.min, children: [
                icona,
                if (conEtichetta) ...[
                  const SizedBox(height: 4),
                  // un nome di una parola sola (Programmazione) si stringe, non si spezza
                  _nomeIntero(voce.etichetta, Text(
                    voce.etichetta,
                    textAlign: TextAlign.center,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: tema.textTheme.labelMedium?.copyWith(
                      color: !attiva
                          ? colore
                          : dello ?? (selezionata ? colori.onSurface : colori.onSurfaceVariant),
                      fontWeight: selezionata ? FontWeight.w600 : null,
                    ),
                  )),
                ],
              ]),
            ),
          ),
        ),
      ),
    );
  }
}

/// Barra fissa in alto nel frame centrale: icona e nome della macrovoce aperta, a destra il
/// nome dell'ente. Non scorre con il contenuto.
class _BarraVoce extends StatelessWidget {
  const _BarraVoce({required this.voce, required this.ente, this.chat, this.procedure});

  final _Voce voce;
  final String ente;

  /// Chat AI: il pulsante sta qui, all'estrema destra, solo quando la pagina non ha una barra delle schede (AURA-Home,
  /// pagine di dettaglio); altrimenti sta in quella, oltre il «Guida». Null: l'utente non la vede.
  final StatoChatAi? chat;

  /// Procedure guidate: il pulsante segue le stesse regole, a sinistra della Chat AI.
  final StatoProcedure? procedure;

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    return Material(
      color: tema.colorScheme.surfaceContainerLow,
      child: SizedBox(
        height: 44,
        child: Padding(
          padding: const EdgeInsets.only(left: 16),
          child: Row(children: [
            Expanded(child: Row(children: [
            Icon(voce.icona, size: 20, color: tema.colorScheme.primary),
            const SizedBox(width: 10),
            Flexible(
              child: Text(voce.etichetta, style: tema.textTheme.titleMedium, overflow: TextOverflow.ellipsis),
            ),
            const Spacer(),
            Flexible(
              child: Text(
                ente,
                style: tema.textTheme.bodySmall?.copyWith(color: tema.colorScheme.onSurfaceVariant),
                overflow: TextOverflow.ellipsis,
                textAlign: TextAlign.end,
              ),
            ),
            ])),
            const PulsanteCollegamento(),
            if (procedure case final p?)
              ListenableBuilder(
                listenable: p,
                builder: (context, _) =>
                    p.inBarra ? const SizedBox.shrink() : PulsanteProcedure(stato: p, soloIcona: true, nellaBarra: false),
            ),
            if (chat case final c?)
              ListenableBuilder(
                listenable: c,
                builder: (context, _) =>
                    c.inBarra ? const SizedBox(width: 16) : PulsanteChatAi(stato: c, soloIcona: true, nellaBarra: false),
              )
            else
              const SizedBox(width: 16),
          ]),
        ),
      ),
    );
  }
}

Widget _nomeIntero(String nome, Widget testo) => nome.contains(' ') ? testo : FittedBox(fit: BoxFit.scaleDown, child: testo);

/// Copia l'indirizzo della pagina a video, da incollare in una e-mail.
class PulsanteCollegamento extends StatelessWidget {
  const PulsanteCollegamento({super.key});

  @override
  Widget build(BuildContext context) => IconButton(
        key: const ValueKey('copia-collegamento'),
        tooltip: 'Copia il collegamento a questa pagina',
        iconSize: 18,
        visualDensity: VisualDensity.compact,
        icon: const Icon(Icons.link),
        onPressed: () => copiaCollegamento(context),
      );
}

/// Tiene l'elenco delle pagine aperte nell'area dei contenuti.
class _PagineAperte extends NavigatorObserver {
  _PagineAperte(this.suCambio);

  /// Quante pagine intere ci sono (i menu a comparsa non contano): la Chat AI sceglie dove mettere il pulsante.
  final ValueChanged<int> suCambio;

  final rotte = <Route<dynamic>>[];

  int get pagine => rotte.whereType<PageRoute<dynamic>>().length;

  void _avvisa() => suCambio(pagine);

  @override
  void didPush(Route<dynamic> route, Route<dynamic>? previousRoute) {
    rotte.add(route);
    _avvisa();
  }

  @override
  void didPop(Route<dynamic> route, Route<dynamic>? previousRoute) {
    rotte.remove(route);
    _avvisa();
  }

  @override
  void didRemove(Route<dynamic> route, Route<dynamic>? previousRoute) {
    rotte.remove(route);
    _avvisa();
  }

  @override
  void didReplace({Route<dynamic>? newRoute, Route<dynamic>? oldRoute}) {
    rotte.remove(oldRoute);
    if (newRoute != null) rotte.add(newRoute);
    _avvisa();
  }
}

/// Pulsante di importazione della strategia antincendio, nella barra di Prev. incendi per chi ha «Usa».
Widget _importaStrategia(VoidCallback ricarica) => BottoneImportaStrategia(suImportato: ricarica);
