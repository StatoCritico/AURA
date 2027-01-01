import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_markdown_plus/flutter_markdown_plus.dart';
import 'package:pointer_interceptor/pointer_interceptor.dart';

import '../api/api_client.dart';
import '../stato/auth_state.dart';
import '../util/appunti.dart';
import '../util/markdown_testo.dart';
import 'bim/codici_cerca.dart';
import 'bim/comuni_bim.dart' show elencoDi, oggettoDi;
import 'colori_voci.dart';
import 'comuni.dart';
import 'contabilita/chat_computo.dart';
import 'icone_aura.dart';
import 'navigazione.dart';
import 'permessi.dart';
import 'procedure/modelli.dart' show ProceduraProposta;
import 'procedure/stato_procedure.dart' show Procedure, StatoProcedure;
import 'riquadro.dart';
import 'scarica_tabella.dart';

/// AURA – Chat AI (richiesta dell'utente del 25/12/2026, progettazione/aura_chat_ai.md): il pulsante con il
/// walkie-talkie, all'estrema destra di ogni barra delle schede oltre il «?», apre un riquadro sopra la pagina, largo
/// circa un quarto dello schermo, dove si fanno domande sui dati di AURA (`/api/v1/chat-ai`).
///
/// Il riquadro e la conversazione stanno in home_shell.dart: restano cambiando voce del menu e si perdono all'uscita.
/// La vede chi ha Atti → Assistente («Usa» per scrivere) e chi ha «Usa» nella voce del menu aperta (decisione
/// dell'utente del 25/12/2026). I dati seguono comunque i permessi delle singole schede.
const voceChatAi = 'atti.assistente';

/// Nella voce del menu [pagina] l'utente può fare domande: «Usa» su Atti → Assistente o sulla voce.
bool usaChatAi(Utente u, String pagina) => u.modulo('assistente') && (u.usaVoce(voceChatAi) || u.usaVoce(pagina));

/// Nella voce del menu [pagina] l'utente vede la Chat AI, anche in sola consultazione.
bool vedeChatAi(Utente u, String pagina) => usaChatAi(u, pagina) || (u.modulo('assistente') && u.vedeVoce(voceChatAi));

/// La voce che dà il permesso di usare la Chat AI in [pagina] (serve all'API per scaricare le tabelle).
String _vocePermesso(Utente u, String pagina) => !u.usaVoce(voceChatAi) && u.usaVoce(pagina) ? pagina : voceChatAi;

/// Un dato letto per una risposta: tabella o strumento, quante righe, con quali filtri.
class DatoUsato {
  DatoUsato.daJson(Map<String, dynamic> j)
      : titolo = j['titolo'] as String? ?? '',
        voci = List<String>.from(j['voci'] as List? ?? const []),
        righe = (j['righe'] as num?)?.toInt(),
        filtri = List<String>.from(j['filtri'] as List? ?? const []),
        fonte = List<String>.from(j['fonte'] as List? ?? const []),
        bim = j['bim'] as Map<String, dynamic>?;

  final String titolo;
  final List<String> voci;
  final int? righe;
  final List<String> filtri;

  /// Modelli BIM letti, con versione e data: si vedono sempre sotto la risposta, anche se il modello di IA non li scrive.
  final List<String> fonte;

  /// Elementi da aprire nel visualizzatore: {sede, modelli, elementi}.
  final Map<String, dynamic>? bim;

  String get etichetta => righe == null ? titolo : '$titolo · $righe';
}

class MessaggioChatAi {
  MessaggioChatAi.utente(this.testo)
      : daUtente = true,
        dati = const [],
        avvisi = const [],
        modifica = null,
        procedure = const [];

  MessaggioChatAi.risposta(Map<String, dynamic> j)
      : daUtente = false,
        testo = j['testo'] as String? ?? '',
        dati = [for (final d in j['dati'] as List? ?? const []) DatoUsato.daJson(d as Map<String, dynamic>)],
        avvisi = [for (final a in j['avvisi'] as List? ?? const []) '$a'],
        modifica = j['modifica'] as Map<String, dynamic>?,
        procedure = [for (final p in j['procedure'] as List? ?? const []) if (p is Map && p['codice'] != null) ProceduraProposta.daJson(p)];

  final bool daUtente;
  final String testo;
  final List<DatoUsato> dati;
  final List<String> avvisi;

  /// Modifica di un computo da confermare: la Chat AI la propone, non la fa.
  final Map<String, dynamic>? modifica;

  /// Procedure guidate che rispondono alla domanda: le avvia sempre l'utente.
  final List<ProceduraProposta> procedure;
}

/// Il riquadro (aperto o no, dove comincia) e la conversazione.
class StatoChatAi extends StatoRiquadro {
  /// Voce del menu aperta, da cui può dipendere il permesso: la mette home_shell.dart.
  String pagina = 'home';

  /// Chiave completa della pagina aperta, sottoscheda compresa (`energia.arera#Indagini`): serve a proporre le procedure giuste.
  String Function()? sottopagina;

  final messaggi = <MessaggioChatAi>[];
  bool inAttesa = false;
  String? errore;

  /// Perché la Chat AI non si può usare (modello interno mancante); null se si può o non si sa ancora.
  String? motivo;
  bool _informata = false;

  int _turno = 0;

  // --- conversazione ------------------------------------------------------------------------------

  Future<void> caricaInformazioni(ApiClient api) async {
    if (_informata) return;
    _informata = true;
    try {
      final r = await api.get('/api/v1/chat-ai?pagina=$pagina') as Map<String, dynamic>;
      motivo = r['attiva'] == true ? null : (r['motivo'] as String? ?? 'La Chat AI non è disponibile');
    } catch (_) {
      _informata = false; // si riprova alla prossima apertura; intanto la domanda dirà l'errore
    }
    avvisa();
  }

  /// Al massimo 200 caratteri: oltre l'API la rifiuterebbe.
  String? get _sottopagina => switch (sottopagina?.call()) { final s? when s.length <= 200 => s, _ => null };

  Future<void> invia(ApiClient api, String testo, {String? pagina}) async {
    messaggi.add(MessaggioChatAi.utente(testo));
    await riprova(api, pagina: pagina);
  }

  Future<void> riprova(ApiClient api, {String? pagina}) async {
    final turno = ++_turno;
    inAttesa = true;
    errore = null;
    avvisa();
    MessaggioChatAi? risposta;
    String? problema;
    try {
      final r = await api.post('/api/v1/chat-ai/messaggi', {
        'messaggi': [
          // il server usa solo gli ultimi: non serve mandare la giornata intera
          for (final m in messaggi.skip(math.max(0, messaggi.length - 20)))
            {'role': m.daUtente ? 'user' : 'assistant', 'content': m.testo},
        ],
        'pagina': pagina,
        'sottopagina': ?_sottopagina,
      });
      risposta = MessaggioChatAi.risposta(r as Map<String, dynamic>);
    } on ApiException catch (e) {
      problema = e.messaggio;
    } catch (_) {
      problema = 'AURA non risponde: controlla la connessione e riprova';
    }
    if (turno != _turno || chiusa) return; // nel frattempo: conversazione nuova o uscita
    if (risposta != null) messaggi.add(risposta);
    errore = problema;
    inAttesa = false;
    avvisa();
  }

  /// Una frase di AURA nella conversazione, per esempio dopo una modifica confermata.
  void aggiungi(String testo) {
    messaggi.add(MessaggioChatAi.risposta({'testo': testo}));
    avvisa();
  }

  void nuova() {
    _turno++;
    messaggi.clear();
    inAttesa = false;
    errore = null;
    avvisa();
  }
}

/// Mette [stato] a disposizione delle barre della pagina. Senza (test delle singole pagine) il pulsante non c'è.
class ChatAi extends InheritedWidget {
  const ChatAi({super.key, required this.stato, required super.child});

  final StatoChatAi stato;

  static StatoChatAi? di(BuildContext context) => context.getInheritedWidgetOfExactType<ChatAi>()?.stato;

  @override
  bool updateShouldNotify(ChatAi oldWidget) => stato != oldWidget.stato;
}

/// Pulsante «Chat AI» nello stile delle voci (icona sopra, scritta sotto), con il colore dello stato della funzione.
class PulsanteChatAi extends StatefulWidget {
  const PulsanteChatAi({super.key, required this.stato, this.soloIcona = false, this.senzaIcona = false, this.nellaBarra = true, this.alto = false});

  final StatoChatAi stato;
  final bool soloIcona;

  /// Barre di soli testi: solo la scritta.
  final bool senzaIcona;

  /// Alto come le schede con icona e nome, anche con la sola icona.
  final bool alto;

  /// Sta in una barra delle schede ([BarraSchede]), non in quella con il nome della voce.
  final bool nellaBarra;

  static const testo = 'Chat AI';
  static const suggerimento = 'Chat AI: fai una domanda sui dati di AURA';

  static double larghezza(BuildContext context) => larghezzeSchede(context, const [Scheda.testo(testo)]).first + 32;

  /// Larghezza con la sola icona.
  static const larghezzaIcona = 56.0;

  @override
  State<PulsanteChatAi> createState() => _PulsanteChatAiState();
}

class _PulsanteChatAiState extends State<PulsanteChatAi> {
  @override
  void initState() {
    super.initState();
    if (widget.nellaBarra) widget.stato.registra(this);
  }

  @override
  void dispose() {
    if (widget.nellaBarra) widget.stato.togli(this);
    super.dispose();
  }

  /// Per lo stato (colore e prima riga della guida): null, cioè «Usa», per chi può scrivere grazie alla voce aperta.
  Utente? _perStato(Utente? u) => u != null && !u.isAdmin && usaChatAi(u, widget.stato.pagina) ? null : u;

  Guida _guida(Utente? utente) => conStato(
        const Guida(PulsanteChatAi.testo, [
          'Apre un riquadro sul lato destro, dove chiedere in italiano ciò che c\'è in AURA: quante sedi, quali contratti in scadenza, quanto si è speso.',
          'L\'assistente legge solo i dati che il tuo gruppo può vedere e non modifica nulla da solo: di un computo può preparare una modifica, che confermi tu e si fa su una copia. Sotto ogni risposta c\'è l\'elenco dei dati letti: fai clic per aprire la pagina e controllare.',
          'Per scrivere testi, lavorare sui tuoi documenti o interrogare le norme usa Atti → Assistente.',
        ]),
        _perStato(utente),
        voceChatAi,
      );

  @override
  Widget build(BuildContext context) {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      final box = context.findRenderObject();
      if (box is RenderBox && box.hasSize) widget.stato.misura(box);
    });
    final tema = Theme.of(context);
    final stile = tema.tabBarTheme.labelStyle ?? tema.textTheme.titleSmall ?? const TextStyle(fontSize: 14);
    final utente = utenteDi(context);
    return ListenableBuilder(
      listenable: widget.stato,
      builder: (context, _) {
        final aperta = widget.stato.aperta;
        final colore = colorePulsante(statoVoce(_perStato(utente), voceChatAi)) ??
            (aperta ? tema.colorScheme.primary : (tema.tabBarTheme.unselectedLabelColor ?? tema.colorScheme.onSurfaceVariant));
        final conScritta = !widget.soloIcona || widget.senzaIcona;
        return MarcaGuida(
          guida: () => _guida(utente),
          child: Tooltip(
            message: PulsanteChatAi.suggerimento,
            waitDuration: ritardoSuggerimento,
            child: Semantics(
              button: true,
              toggled: aperta,
              label: PulsanteChatAi.testo,
              excludeSemantics: true,
              child: InkWell(
                onTap: widget.stato.apriOChiudi,
                child: Container(
                  height: !widget.nellaBarra ? 44 : (widget.alto || (conScritta && !widget.senzaIcona) ? 72 : 46),
                  color: aperta ? tema.colorScheme.primary.withValues(alpha: 0.08) : null,
                  padding: const EdgeInsets.symmetric(horizontal: 16),
                  child: Column(mainAxisAlignment: MainAxisAlignment.center, children: [
                    if (!widget.senzaIcona) Icon(IconeAura.walkieTalkie, color: colore, size: 24),
                    if (conScritta) ...[
                      if (!widget.senzaIcona) SizedBox(height: tema.useMaterial3 ? 2 : 10),
                      Text(PulsanteChatAi.testo, style: stile.copyWith(color: colore)),
                    ],
                  ]),
                ),
              ),
            ),
          ),
        );
      },
    );
  }
}

/// Il riquadro della chat: intestazione, conversazione, casella della domanda.
class PannelloChatAi extends StatefulWidget {
  const PannelloChatAi({super.key, required this.stato, required this.utente, required this.pagina, this.chiudiAprendo = false});

  final StatoChatAi stato;
  final Utente utente;

  /// Chiave della voce del menu aperta: l'assistente sa da dove si chiede.
  final String pagina;

  /// Sul telefono il riquadro copre la pagina: aprendo un dato si chiude.
  final bool chiudiAprendo;

  /// Procedure proposte prima della prima domanda, e sotto una risposta.
  static const proposteIniziali = 10;
  static const proposteRisposta = 3;

  static const _quota = 0.25;
  static const _minima = 340.0;
  static const _massima = 560.0;

  /// Un quarto dello schermo, abbastanza largo da leggere e mai più dell'area della pagina.
  static double larghezza(double schermo, double area) => math.min((schermo * _quota).clamp(_minima, _massima), area);

  /// Domande d'esempio, solo sulle voci che l'utente vede; prima quelle della voce del menu aperta ([pagina]).
  static List<String> esempi(Utente u, [String pagina = '']) {
    final tutte = [
        for (final (voce, domanda) in const [
          ('patrimonio.sedi', 'Quante sedi ci sono in ogni ambito, senza quelle dismesse?'),
          ('contratti.contratti', 'Quali contratti finiscono nei prossimi 90 giorni?'),
          ('contratti.contratti', 'Importo totale dei contratti per anno'),
          ('prevenzione_incendi.attivita', 'Quali rinnovi antincendio scadono entro sei mesi?'),
          ('energia.ape', 'Quali APE sono scaduti?'),
          ('bim.esplora', 'Quante porte ci sono in ogni piano, nei modelli BIM di una sede?'),
          ('contabilita.computi', 'Quali sono le voci più pesanti di un computo?'),
          ('affitti.passive', 'Quanto paghiamo in un anno di locazioni passive?'),
        ])
          if (u.vedeVoce(voce)) (voce, domanda),
    ];
    bool qui((String, String) x) => x.$1.split('.').first == pagina.split('.').first;
    return [...tutte.where(qui), ...tutte.where((x) => !qui(x))].take(4).map((x) => x.$2).toList();
  }

  @override
  State<PannelloChatAi> createState() => _PannelloChatAiState();
}

class _PannelloChatAiState extends State<PannelloChatAi> {
  final _testo = TextEditingController();
  final _scorrimento = ScrollController();
  late final _focus = FocusNode(onKeyEvent: _tasto);
  int _visti = 0;

  StatoChatAi get _s => widget.stato;
  bool get _soloLettura => !usaChatAi(widget.utente, widget.pagina);

  @override
  void initState() {
    super.initState();
    _s.addListener(_aggiornato);
    _s.caricaInformazioni(apiDi(context));
    _inFondo();
  }

  @override
  void dispose() {
    _s.removeListener(_aggiornato);
    _testo.dispose();
    _scorrimento.dispose();
    _focus.dispose();
    super.dispose();
  }

  void _aggiornato() {
    if (!mounted) return;
    setState(() {});
    final ora = _s.messaggi.length + (_s.inAttesa ? 1 : 0);
    if (ora != _visti) _inFondo();
    _visti = ora;
  }

  void _inFondo() => WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted && _scorrimento.hasClients && _s.messaggi.isNotEmpty) _scorrimento.jumpTo(_scorrimento.position.maxScrollExtent);
      });

  /// Invio manda la domanda, Maiusc+Invio va a capo, Esc chiude il riquadro.
  KeyEventResult _tasto(FocusNode _, KeyEvent e) {
    if (e is! KeyDownEvent) return KeyEventResult.ignored;
    if (e.logicalKey == LogicalKeyboardKey.escape) {
      _s.chiudi();
      return KeyEventResult.handled;
    }
    if (e.logicalKey != LogicalKeyboardKey.enter || HardwareKeyboard.instance.isShiftPressed) return KeyEventResult.ignored;
    _invia();
    return KeyEventResult.handled;
  }

  void _invia([String? domanda]) {
    final testo = (domanda ?? _testo.text).trim();
    if (testo.isEmpty || _s.inAttesa || _soloLettura || _s.motivo != null) return;
    if (domanda == null) _testo.clear();
    _s.invia(apiDi(context), testo, pagina: widget.pagina);
    _focus.requestFocus();
  }

  /// Apre la pagina che mostra il dato: la prima delle sue voci che l'utente vede.
  VoidCallback? _apri(DatoUsato d) {
    if (d.bim case final b? when widget.utente.vedeVoce('bim.visualizzatore')) {
      return () {
        if (widget.chiudiAprendo) _s.chiudi();
        apriNelBim(oggettoDi(b['sede']), elencoDi(b['modelli']), elencoDi(b['elementi']));
      };
    }
    final chiave = d.voci.where(widget.utente.vedeVoce).firstOrNull;
    if (chiave == null) return null;
    final voce = vociMenu.where((v) => v.chiave == chiave).firstOrNull;
    if (voce == null) return null;
    return () {
      if (widget.chiudiAprendo) _s.chiudi();
      NavigazioneAura.istanza.vai(voce.principale ?? voce.chiave, scheda: voce.principale == null ? null : voce.etichetta);
    };
  }

  Widget _riquadro(Color colore, Widget child, {bool aDestra = false}) => Align(
        alignment: aDestra ? Alignment.centerRight : Alignment.centerLeft,
        child: Container(
          margin: EdgeInsets.only(bottom: 10, left: aDestra ? 28 : 0),
          padding: const EdgeInsets.all(10),
          decoration: BoxDecoration(color: colore, borderRadius: BorderRadius.circular(10)),
          child: child,
        ),
      );

  Widget _avvia(StatoProcedure procedure, ProceduraProposta p) => Padding(
        padding: const EdgeInsets.only(top: 8),
        child: Tooltip(
          message: p.descrizione,
          waitDuration: ritardoSuggerimento,
          child: FilledButton.tonalIcon(
            style: FilledButton.styleFrom(alignment: Alignment.centerLeft, padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8)),
            icon: const Icon(Icons.play_arrow, size: 20),
            label: Text('Avvia: ${p.titolo}'),
            onPressed: () => procedure.proponi(p),
          ),
        ),
      );

  // le procedure della pagina aperta, per la schermata iniziale
  Future<List<ProceduraProposta>>? _diPagina;
  String? _paginaLetta;

  Future<List<ProceduraProposta>> _leggiProcedure(StatoProcedure s) async => [
        for (final g in await s.diPagina(apiDi(context), s.pagina.aperta))
          for (final p in g.procedure)
            if (p.eseguibile) ProceduraProposta(p.codice, titolo: p.titolo, descrizione: p.descrizione),
      ].take(PannelloChatAi.proposteIniziali).toList();

  /// Prima di ogni domanda: le procedure della pagina aperta, sottoscheda compresa. Se non si leggono, niente: c'è il loro riquadro.
  Widget _procedureIniziali(StatoProcedure s, ThemeData tema) => ListenableBuilder(
        listenable: s.pagina,
        builder: (context, _) {
          if (_diPagina == null || _paginaLetta != s.pagina.aperta.chiave) {
            _paginaLetta = s.pagina.aperta.chiave;
            _diPagina = _leggiProcedure(s);
          }
          return FutureBuilder<List<ProceduraProposta>>(
            key: ValueKey(_paginaLetta),
            future: _diPagina,
            builder: (context, snap) => switch (snap.data) {
              final trovate? when trovate.isNotEmpty => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                  const SizedBox(height: 8),
                  Semantics(header: true, child: Text('Attività guidate in questa pagina: ${s.pagina.aperta.nome}', style: tema.textTheme.titleSmall)),
                  for (final p in trovate) _avvia(s, p),
                ]),
              _ => const SizedBox.shrink(),
            },
          );
        },
      );

  Widget _risposta(MessaggioChatAi m, ThemeData tema) {
    final colori = tema.colorScheme;
    final piccolo = tema.textTheme.bodySmall?.copyWith(color: colori.onSurfaceVariant);
    final tabelle = m.testo.contains('|') ? tabelleMarkdown(m.testo) : const <List<List<String>>>[];
    return _riquadro(
      colori.surfaceContainerHighest,
      Column(crossAxisAlignment: CrossAxisAlignment.stretch, mainAxisSize: MainAxisSize.min, children: [
        SelectionArea(
          child: MarkdownBody(
            data: m.testo,
            imageBuilder: (_, _, _) => const SizedBox.shrink(), // l'indirizzo lo sceglie il modello: non si carica
            styleSheet: MarkdownStyleSheet.fromTheme(tema).copyWith(
              // il riquadro è stretto: tabelle con testo più piccolo e meno margine
              tableHead: tema.textTheme.bodySmall?.copyWith(fontWeight: FontWeight.w600),
              tableBody: tema.textTheme.bodySmall,
              tableCellsPadding: const EdgeInsets.symmetric(horizontal: 6, vertical: 4),
            ),
          ),
        ),
        for (final a in m.avvisi)
          Padding(padding: const EdgeInsets.only(top: 6), child: Text(a, style: tema.textTheme.bodySmall?.copyWith(color: colori.error))),
        if (m.modifica case final modifica?)
          SchedaModificaComputo(api: apiDi(context), modifica: modifica, attiva: !_soloLettura, fatta: _s.aggiungi),
        if (Procedure.di(context) case final procedure?)
          for (final p in m.procedure.take(PannelloChatAi.proposteRisposta))
            _avvia(procedure, p),
        const SizedBox(height: 8),
        Row(crossAxisAlignment: CrossAxisAlignment.end, children: [
          Expanded(
            child: m.dati.isEmpty
                ? Text('Nessun dato di AURA letto per questa risposta', style: piccolo)
                : Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Text('Dati letti', style: piccolo),
                    const SizedBox(height: 4),
                    Wrap(spacing: 6, runSpacing: 6, children: [
                      for (final d in m.dati)
                        Tooltip(
                          message: [
                            if (d.filtri.isEmpty) 'Senza filtri' else ...d.filtri,
                            if (d.bim != null) 'Apre gli elementi nel visualizzatore BIM',
                          ].join('\n'),
                          child: ActionChip(
                            avatar: d.bim == null ? null : const Icon(Icons.threed_rotation, size: 16),
                            label: Text(d.etichetta, style: tema.textTheme.labelSmall),
                            visualDensity: VisualDensity.compact,
                            materialTapTargetSize: MaterialTapTargetSize.shrinkWrap,
                            onPressed: _apri(d),
                          ),
                        ),
                    ]),
                    for (final f in {for (final d in m.dati) ...d.fonte}) Text('Modello BIM: $f', style: piccolo),
                  ]),
          ),
          for (final (i, t) in tabelle.indexed)
            ScaricaTabella(
              titolo: tabelle.length == 1 ? 'Tabella della risposta' : 'Tabella ${i + 1} della risposta',
              compatto: true,
              voce: _vocePermesso(widget.utente, widget.pagina),
              intestazioni: t.first,
              righe: () => t.skip(1).toList(),
            ),
          IconButton(
            tooltip: 'Copia la risposta',
            visualDensity: VisualDensity.compact,
            icon: const Icon(Icons.copy, size: 16),
            onPressed: () async {
              await copiaFormattato(html: markdownInHtml(m.testo), testo: markdownInTesto(m.testo));
              if (mounted) mostraMessaggio(context, 'Risposta copiata');
            },
          ),
        ]),
      ]),
    );
  }

  Widget _inizio(ThemeData tema) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Text('Chiedi qualcosa sui dati di AURA', style: tema.textTheme.titleSmall),
        const SizedBox(height: 4),
        Text('Leggo solo ciò che il tuo gruppo può vedere e non modifico nulla senza la tua conferma.', style: tema.textTheme.bodySmall),
        const SizedBox(height: 12),
        if (!_soloLettura && _s.motivo == null)
          for (final e in PannelloChatAi.esempi(widget.utente, _s.pagina))
            Padding(
              padding: const EdgeInsets.only(bottom: 8),
              child: OutlinedButton(
                style: OutlinedButton.styleFrom(alignment: Alignment.centerLeft, padding: const EdgeInsets.all(10), shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(8))),
                onPressed: () => _invia(e),
                child: Text(e),
              ),
            ),
        if (Procedure.di(context) case final procedure?) _procedureIniziali(procedure, tema),
      ]);

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final colori = tema.colorScheme;
    final bloccata = _soloLettura ? suggerimentoSoloConsultazione : _s.motivo;
    // PointerInterceptor: sotto possono esserci la mappa o l'editor (iframe), che altrimenti riceverebbero i clic
    return PointerInterceptor(
      child: PermessoScheda.voce(
        context,
        _vocePermesso(widget.utente, widget.pagina),
        child: Material(
          elevation: 8,
          color: colori.surface,
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Container(
              color: colori.surfaceContainerLow,
              padding: const EdgeInsets.fromLTRB(14, 2, 4, 2),
              child: Row(children: [
                Icon(IconeAura.walkieTalkie, size: 20, color: colori.primary),
                const SizedBox(width: 8),
                Expanded(child: Text(PulsanteChatAi.testo, style: tema.textTheme.titleMedium)),
                IconButton(
                  tooltip: 'Nuova conversazione',
                  icon: const Icon(Icons.add_comment_outlined, size: 20),
                  onPressed: _s.messaggi.isEmpty ? null : _s.nuova,
                ),
                IconButton(tooltip: 'Chiudi la Chat AI', icon: const Icon(Icons.close, size: 20), onPressed: _s.chiudi),
              ]),
            ),
            const Divider(height: 1),
            Expanded(
              child: ListView(controller: _scorrimento, padding: const EdgeInsets.all(12), children: [
                if (_s.messaggi.isEmpty) _inizio(tema),
                for (final m in _s.messaggi)
                  m.daUtente ? _riquadro(colori.primaryContainer, SelectableText(m.testo), aDestra: true) : _risposta(m, tema),
                if (_s.inAttesa)
                  Row(children: [
                    const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2)),
                    const SizedBox(width: 10),
                    Expanded(child: Text('Leggo i dati di AURA…', style: tema.textTheme.bodySmall)),
                  ]),
                if (_s.errore != null)
                  _riquadro(
                    colori.errorContainer,
                    Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                      Text(_s.errore!),
                      TextButton(onPressed: () => _s.riprova(apiDi(context), pagina: widget.pagina), child: const Text('Riprova')),
                    ]),
                  ),
              ]),
            ),
            if (bloccata != null)
              Padding(
                padding: const EdgeInsets.fromLTRB(12, 0, 12, 8),
                child: Text(bloccata, style: tema.textTheme.bodySmall?.copyWith(color: colori.error)),
              ),
            Padding(
              padding: const EdgeInsets.fromLTRB(12, 0, 8, 4),
              child: Row(crossAxisAlignment: CrossAxisAlignment.end, children: [
                Expanded(
                  child: TextField(
                    controller: _testo,
                    focusNode: _focus,
                    autofocus: true,
                    enabled: bloccata == null,
                    minLines: 1,
                    maxLines: 5,
                    inputFormatters: [LengthLimitingTextInputFormatter(4000)],
                    decoration: const InputDecoration(hintText: 'Scrivi una domanda', border: OutlineInputBorder(), isDense: true),
                  ),
                ),
                const SizedBox(width: 4),
                IconButton.filled(
                  tooltip: 'Invia',
                  onPressed: _s.inAttesa || bloccata != null ? null : _invia,
                  icon: const Icon(Icons.send, size: 20),
                ),
              ]),
            ),
            Padding(
              padding: const EdgeInsets.fromLTRB(12, 0, 12, 8),
              child: Text('Risposte di un\'intelligenza artificiale: controlla i dati prima di usarli.',
                  style: tema.textTheme.labelSmall?.copyWith(color: colori.onSurfaceVariant)),
            ),
          ]),
        ),
      ),
    );
  }
}
