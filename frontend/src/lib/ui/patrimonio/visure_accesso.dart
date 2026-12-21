import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:provider/provider.dart';

import '../comuni.dart';
import '../permessi.dart';
import 'api_patrimonio.dart';
import 'visure_sessione.dart';

/// Visure → Accedi (progettazione/aura_visure_sister.md, sezione 5): accesso assistito all'area riservata
/// dell'Agenzia delle Entrate. Si sceglie il canale, si apre l'accesso e nel riquadro si vede la pagina del
/// browser del servizio: clic, doppio clic e rotella vanno alla pagina (in coordinate 1280×800), la tastiera
/// pure quando il riquadro ha il fuoco. AURA non salva le credenziali: i tasti non si registrano e non si
/// scrivono nella console.
class AccessoVisure extends StatefulWidget {
  const AccessoVisure({super.key});

  /// Avviso mostrato prima e durante l'accesso.
  static const avviso = 'Entra con il tuo SPID o la tua CIE come faresti sul sito dell\'Agenzia. '
      'AURA non salva le credenziali.';

  @override
  State<AccessoVisure> createState() => _AccessoVisureState();
}

class _AccessoVisureState extends State<AccessoVisure> {
  late final SessioneVisure _sessione = context.read<SessioneVisure>();
  late final ApiPatrimonio _ap = _sessione.ap;
  String _canale = 'sister';
  bool _lavoro = false;
  Map<String, dynamic>? _servizio;

  // schermata remota
  Uint8List? _immagine;
  int _numero = 0;
  bool _inCiclo = false;
  bool _chiuso = false;
  Timer? _timerAttesa;
  Completer<void>? _attesa;

  // invio ordinato degli eventi (l'ordine dei tasti conta)
  Future<void> _coda = Future.value();
  double _rotella = 0;
  bool _rotellaInCoda = false;
  Offset _puntoRotella = Offset.zero;
  Offset _puntoDoppio = Offset.zero;
  bool _erroreMostrato = false;
  final _fuoco = FocusNode(debugLabel: 'schermata remota delle visure');

  @override
  void initState() {
    super.initState();
    _sessione.addListener(_cambiata);
    _leggiServizio();
    _cambiata();
  }

  @override
  void dispose() {
    _chiuso = true;
    _sessione.removeListener(_cambiata);
    _fermaAttesa();
    _fuoco.dispose();
    super.dispose();
  }

  Future<void> _leggiServizio() async {
    try {
      final s = await _ap.visureServizio();
      if (mounted) setState(() => _servizio = s);
    } catch (_) {
      // lo stato del servizio è un aiuto: gli errori veri arrivano aprendo l'accesso
    }
  }

  bool get _deveGirare => !_chiuso && _sessione.puoUsare && _sessione.attiva && _sessione.visibile;

  void _cambiata() {
    if (!mounted) return;
    if (_deveGirare && !_inCiclo) _ciclo();
    if (!_sessione.attiva && _immagine != null) {
      setState(() {
        _immagine = null;
        _numero = 0;
      });
    }
  }

  /// Ciclo delle schermate: ognuna si chiede con `dopo` = numero dell'ultima ricevuta; il servizio
  /// aspetta fino a 10 s una schermata nuova, altrimenti risponde 204. Si ferma quando la scheda si
  /// chiude, la pagina è nascosta o la sessione non è più aperta.
  Future<void> _ciclo() async {
    if (_inCiclo) return;
    _inCiclo = true;
    try {
      while (mounted && _deveGirare) {
        try {
          final s = await _ap.schermoVisure(dopo: _numero);
          if (!mounted || !_deveGirare) break;
          if (s != null && s.numero > _numero) {
            setState(() {
              _immagine = s.byte;
              _numero = s.numero;
            });
          } else {
            await _aspetta(const Duration(milliseconds: 300));
          }
        } catch (_) {
          if (!mounted) break;
          await _aspetta(const Duration(seconds: 2));
          await _sessione.aggiorna();
        }
      }
    } finally {
      _inCiclo = false;
    }
  }

  Future<void> _aspetta(Duration d) {
    final c = Completer<void>();
    _attesa = c;
    _timerAttesa = Timer(d, () {
      if (!c.isCompleted) c.complete();
    });
    return c.future;
  }

  void _fermaAttesa() {
    _timerAttesa?.cancel();
    final c = _attesa;
    if (c != null && !c.isCompleted) c.complete();
  }

  /// Manda [evento] alla pagina remota dopo quelli già in coda. Il corpo non si registra.
  void _invia(Map<String, Object?> evento) {
    _coda = _coda.then((_) => _manda(evento));
  }

  Future<void> _manda(Map<String, Object?> evento) async {
    if (!mounted || !_sessione.attiva) return;
    try {
      await _ap.inputVisure(evento);
      _erroreMostrato = false;
    } catch (e) {
      // un solo avviso per una serie di errori (es. sessione scaduta mentre si scrive)
      if (mounted && !_erroreMostrato) {
        _erroreMostrato = true;
        mostraErrore(context, e);
        _sessione.aggiorna();
      }
    }
  }

  void _clic(String tipo, Offset locale, Size riquadro) {
    final p = puntoRemoto(locale, riquadro);
    _invia({'tipo': tipo, 'x': p.x, 'y': p.y});
  }

  /// La rotella: gli scatti ravvicinati si sommano in un solo evento.
  void _rotellaDi(PointerSignalEvent e, Size riquadro) {
    if (e is! PointerScrollEvent) return;
    GestureBinding.instance.pointerSignalResolver.register(e, (e) {
      final s = e as PointerScrollEvent;
      _rotella += s.scrollDelta.dy * larghezzaRemota / riquadro.width;
      _puntoRotella = s.localPosition;
      if (_rotellaInCoda) return;
      _rotellaInCoda = true;
      _coda = _coda.then((_) async {
        final dy = _rotella.round();
        _rotella = 0;
        _rotellaInCoda = false;
        if (dy == 0) return;
        final p = puntoRemoto(_puntoRotella, riquadro);
        await _manda({'tipo': 'rotella', 'x': p.x, 'y': p.y, 'dy': dy});
      });
    });
  }

  KeyEventResult _tasto(FocusNode _, KeyEvent e) {
    if (!_sessione.attiva || soloConsultazione(context)) return KeyEventResult.ignored;
    final tastiera = HardwareKeyboard.instance;
    final azione = azioneTastiera(e,
        controllo: tastiera.isControlPressed || tastiera.isMetaPressed, maiuscolo: tastiera.isShiftPressed);
    switch (azione) {
      case InoltraTastiera(:final evento):
        _invia(evento);
        return KeyEventResult.handled;
      case IncollaTastiera():
        _incolla();
        return KeyEventResult.handled;
      case IgnoraTastiera():
        // i tasti rilasciati di quelli inoltrati non devono arrivare ad AURA (Tab sposterebbe il fuoco)
        return e is KeyUpEvent && tastiRemoti.containsKey(e.logicalKey) ? KeyEventResult.handled : KeyEventResult.ignored;
    }
  }

  Future<void> _incolla() async {
    final dati = await Clipboard.getData(Clipboard.kTextPlain);
    final testo = dati?.text;
    if (testo != null && testo.isNotEmpty) _invia({'tipo': 'testo', 'testo': testo});
  }

  Future<void> _apri() async {
    setState(() => _lavoro = true);
    try {
      await _sessione.apri(_canale);
      _fuoco.requestFocus();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  Future<void> _esci() async {
    setState(() => _lavoro = true);
    try {
      await _sessione.esci();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  Widget _statoServizio(ThemeData tema) {
    final s = _servizio;
    if (s == null) return const SizedBox.shrink();
    final servizio = (s['servizio'] as Map<String, dynamic>?) ?? s;
    final righe = <(String, bool)>[
      if (servizio['configurato'] == false)
        ('Servizio delle visure non configurato: chiedi all\'amministratore di sistema.', true)
      else if (servizio['raggiungibile'] == false || servizio['status'] == 'errore')
        ('Il servizio delle visure non risponde${servizio['errore'] != null ? ': ${servizio['errore']}' : ''}.', true),
      if (s['cartella'] != null) ('Le visure si archiviano in: ${s['cartella']}', false),
      if (s['scrivibile'] == false) ('La cartella delle visure non è scrivibile.', true),
      if (s['errore_cartella'] != null) ('${s['errore_cartella']}', true),
    ];
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      for (final (t, errore) in righe)
        Text(t, style: tema.textTheme.bodySmall?.copyWith(color: errore ? tema.colorScheme.error : null)),
    ]);
  }

  Widget _scelta(ThemeData tema) => Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text('Canale', style: tema.textTheme.titleSmall),
        const SizedBox(height: 6),
        SegmentedButton<String>(
          segments: [
            for (final c in canaliVisure.entries) ButtonSegment(value: c.key, label: Text(c.value)),
          ],
          selected: {_canale},
          onSelectionChanged: (s) => setState(() => _canale = s.first),
        ),
        const SizedBox(height: 6),
        Text(
          _canale == 'sister'
              ? 'SISTER con la convenzione dell\'ente: dopo l\'accesso scegli l\'ente nella pagina dell\'Agenzia.'
              // 21/12/2026: l'AUSL entra così (SPID personale abilitato a operare per l'ente), non con SISTER
              : 'Consultazione personale: entri con il tuo SPID o la tua CIE; se sei incaricato dell\'ente, nell\'area '
                  'riservata scegli «Cambia utenza» e l\'utenza dell\'ente: vedi gli immobili dell\'ente e in Scarica '
                  'puoi leggerne l\'elenco. Senza cambiare utenza vedi solo gli immobili di cui sei titolare tu (i '
                  'documenti vanno nella cartella _prove con il tuo nome).',
          style: tema.textTheme.bodySmall,
        ),
        const SizedBox(height: 12),
        AzioneModifica(
          child: FilledButton.icon(
            onPressed: _lavoro || !_sessione.puoUsare ? null : _apri,
            icon: _lavoro
                ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
                : const Icon(Icons.login),
            label: const Text('Apri l\'accesso'),
          ),
        ),
      ]);

  Widget _pulsanti() => Wrap(spacing: 8, runSpacing: 8, children: [
        AzioneModifica(
          child: OutlinedButton.icon(
            onPressed: _lavoro ? null : () => _invia({'tipo': 'indietro'}),
            icon: const Icon(Icons.arrow_back),
            label: const Text('Indietro'),
          ),
        ),
        AzioneModifica(
          child: OutlinedButton.icon(
            onPressed: _lavoro ? null : () => _invia({'tipo': 'ricarica'}),
            icon: const Icon(Icons.refresh),
            label: const Text('Ricarica'),
          ),
        ),
        AzioneModifica(
          child: OutlinedButton.icon(
            onPressed: _lavoro ? null : _esci,
            icon: const Icon(Icons.logout),
            label: const Text('Esci'),
          ),
        ),
      ]);

  /// Il riquadro con la schermata, nel rapporto 1280×800 e scalato allo spazio che c'è.
  Widget _riquadro(ThemeData tema) => LayoutBuilder(builder: (context, vincoli) {
        final alt = vincoli.maxHeight.isFinite ? vincoli.maxHeight : altezzaRemota;
        final larghezza = math.min(vincoli.maxWidth, alt * larghezzaRemota / altezzaRemota);
        final riquadro = Size(larghezza, larghezza * altezzaRemota / larghezzaRemota);
        return Align(
          alignment: Alignment.topCenter,
          child: SizedBox.fromSize(
            size: riquadro,
            child: Focus(
              focusNode: _fuoco,
              onKeyEvent: _tasto,
              child: ListenableBuilder(
                listenable: _fuoco,
                builder: (context, figlio) => DecoratedBox(
                  position: DecorationPosition.foreground,
                  decoration: BoxDecoration(
                    border: Border.all(
                      color: _fuoco.hasFocus ? tema.colorScheme.primary : tema.colorScheme.outlineVariant,
                      width: _fuoco.hasFocus ? 2 : 1,
                    ),
                  ),
                  child: figlio,
                ),
                child: Semantics(
                  label: 'Pagina dell\'Agenzia delle Entrate: fai clic qui per usare mouse e tastiera',
                  child: MouseRegion(
                    cursor: SystemMouseCursors.click,
                    child: Listener(
                      onPointerDown: (_) => _fuoco.requestFocus(),
                      onPointerSignal: (e) => _rotellaDi(e, riquadro),
                      child: GestureDetector(
                        key: const ValueKey('schermata-remota'),
                        behavior: HitTestBehavior.opaque,
                        onTapUp: (d) => _clic('clic', d.localPosition, riquadro),
                        onDoubleTapDown: (d) => _puntoDoppio = d.localPosition,
                        onDoubleTap: () => _clic('doppio_clic', _puntoDoppio, riquadro),
                        child: ColoredBox(
                          color: tema.colorScheme.surfaceContainerHighest,
                          child: _immagine == null
                              ? const Center(child: Text('In attesa della pagina dell\'Agenzia…'))
                              : Image.memory(
                                  _immagine!,
                                  fit: BoxFit.fill,
                                  gaplessPlayback: true,
                                  filterQuality: FilterQuality.medium,
                                  errorBuilder: (_, _, _) => const Center(child: Text('Schermata non leggibile')),
                                ),
                        ),
                      ),
                    ),
                  ),
                ),
              ),
            ),
          ),
        );
      });

  @override
  Widget build(BuildContext context) {
    context.watch<SessioneVisure>();
    final tema = Theme.of(context);
    final avviso = Row(children: [
      Icon(Icons.info_outline, size: 18, color: tema.colorScheme.primary),
      const SizedBox(width: 8),
      const Expanded(child: Text(AccessoVisure.avviso)),
    ]);
    if (!_sessione.attiva) {
      return ListView(padding: const EdgeInsets.all(16), children: [
        avviso,
        const SizedBox(height: 16),
        if (!_sessione.puoUsare)
          const Text('Per accedere all\'Agenzia serve il permesso Usa sulla scheda Visure.')
        else
          _scelta(tema),
        const SizedBox(height: 16),
        _statoServizio(tema),
      ]);
    }
    return Padding(
      padding: const EdgeInsets.all(12),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        avviso,
        const SizedBox(height: 8),
        Row(crossAxisAlignment: CrossAxisAlignment.center, children: [
          Expanded(child: _pulsanti()),
          if (_sessione.pronta)
            Text('Accesso riuscito: passa alla scheda Scarica.',
                style: tema.textTheme.bodyMedium?.copyWith(color: Colors.green.shade700)),
        ]),
        const SizedBox(height: 8),
        Expanded(child: _riquadro(tema)),
      ]),
    );
  }
}
