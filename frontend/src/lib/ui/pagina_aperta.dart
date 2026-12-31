import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';

import '../stato/voci_menu.dart';
import 'permessi.dart';

/// AURA – quale pagina è aperta, sottoschede comprese (procedure guidate, progettazione/aura_macro.md, 26/12/2026).
///
/// Le barre delle schede ([BarraSchede], [BarraSecondaria] e, dove c'è una TabBar semplice, [SegnaSchede]) si registrano da
/// sole nello [StatoPagina] che home_shell.dart mette a disposizione con [RegistroPagina]: nessuna pagina deve fare niente.
/// Dalle barre visibili, dalla più esterna, nasce il percorso delle schede aperte, e da quello la chiave della pagina
/// (`energia.arera#Indagini`). Lo stesso registro apre una scheda a qualsiasi livello ([StatoPagina.apri]).

/// Una scheda aperta del percorso. [interna]: sta dentro il contenuto di una scheda del menu ([dentroScheda]), quindi è una
/// sottoscheda e non una voce, anche se ha lo stesso nome di una voce.
typedef PassoPagina = ({String etichetta, bool interna});

/// La pagina aperta, con le chiavi con cui se ne cercano le procedure.
@immutable
class PaginaAperta {
  const PaginaAperta._(this.principale, this.voce, this.livelli, this.etichette);

  /// [principale]: chiave della voce del menu verticale. Una scheda che è una voce dei permessi dà la chiave
  /// (`amministrazione.percorsi`, anche dentro il gruppo Configurazione); un gruppo che non è una voce resta come
  /// sottoscheda (`amministrazione#Organizzazione#Dati strutture`) solo se dentro non c'è una voce.
  factory PaginaAperta.da(String principale, List<PassoPagina> passi) {
    // la prima scheda di AURA-Home è la voce stessa
    if (principale == 'home' && passi.length == 1 && passi.first.etichetta == 'Home') return PaginaAperta.da(principale, const []);
    var base = principale;
    final gruppo = <String>[];
    var famiglia = const <String>[]; // il gruppo che contiene la voce trovata (Configurazione di Amministrazione)
    final sotto = <String>[];
    for (final p in passi) {
      final chiave = chiaveScheda(principale, p.etichetta);
      if (p.interna || sotto.isNotEmpty) {
        sotto.add(p.etichetta);
      } else if (chiave != null) {
        base = chiave;
        famiglia = [...gruppo];
        gruppo.clear();
      } else {
        gruppo.add(p.etichetta);
      }
    }
    final inizio = [base, ...gruppo].join('#');
    final livelli = <List<String>>[
      for (var i = sotto.length; i > 0; i--)
        [
          [inizio, ...sotto.take(i)].join('#'),
          // le schede di un dettaglio aperto da una sottoscheda (Contratti → Diretti → la scheda del contratto → Ruoli)
          if (i > 1) '$inizio#${sotto[i - 1]}',
          // una sottoscheda che ha anche una voce sua (Prev. incendi → Attività soggette → Scadenze)
          if (chiaveScheda(principale, sotto[i - 1]) case final k? when k != base) k,
        ],
      for (var i = gruppo.length; i > 0; i--)
        [
          [base, ...gruppo.take(i)].join('#'),
          if (i > 1) '$base#${gruppo[i - 1]}',
        ],
      [base],
      if (famiglia.isNotEmpty) [[principale, ...famiglia].join('#')],
      if (base != principale) [principale],
    ];
    return PaginaAperta._(principale, base, livelli, [for (final p in passi) p.etichetta]);
  }

  final String principale;

  /// La voce dei permessi: la scheda, o la principale.
  final String voce;

  /// Le chiavi della pagina, dalla più precisa alla voce principale; quelle dello stesso livello sono la stessa pagina.
  final List<List<String>> livelli;

  /// Le schede aperte, dalla più esterna, con il loro nome.
  final List<String> etichette;

  String get chiave => livelli.first.first;

  /// Nome della pagina per l'utente: l'ultima scheda aperta, o la voce.
  String get nome => etichette.isEmpty ? _nomeVoce(principale) : etichette.last;

  static String _nomeVoce(String chiave) => vociMenu.where((v) => v.chiave == chiave).firstOrNull?.etichetta ?? chiave;

  /// Nome di una chiave: «Energia › ARERA › Indagini» (la freccia → non è nel carattere dell'app).
  static String nomeDi(String chiave) {
    final parti = chiave.split('#');
    final voce = vociMenu.where((v) => v.chiave == parti.first).firstOrNull;
    return [
      if (voce?.principale case final p?) _nomeVoce(p),
      voce?.etichetta ?? parti.first,
      ...parti.skip(1),
    ].join(' › ');
  }

  @override
  bool operator ==(Object other) => other is PaginaAperta && other.principale == principale && listEquals(other.etichette, etichette) && other.chiave == chiave;

  @override
  int get hashCode => Object.hash(principale, chiave, Object.hashAll(etichette));

  @override
  String toString() => chiave;
}

/// Le barre delle schede della pagina aperta e il percorso che ne risulta.
class StatoPagina extends ChangeNotifier {
  final _barre = <_SegnaSchedeState>{};
  String _principale = 'home';
  PaginaAperta _aperta = PaginaAperta.da('home', const []);
  int _giri = 0;
  bool _programmato = false;
  bool _chiusa = false;

  PaginaAperta get aperta => _aperta;

  /// La voce del menu verticale aperta.
  set principale(String chiave) {
    if (chiave == _principale) return;
    _principale = chiave;
    _ricalcola();
  }

  void _registra(_SegnaSchedeState b) {
    _barre.add(b);
    _ricalcola();
  }

  void _togli(_SegnaSchedeState b) {
    _barre.remove(b);
    _ricalcola();
  }

  /// A pagina finita, e ancora una volta dopo: passando fra schede lontane TabBarView sposta le pagine alla fine.
  void _ricalcola() {
    _giri = 2;
    _programma();
  }

  void _programma() {
    if (_programmato || _chiusa) return;
    _programmato = true;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      _programmato = false;
      if (_chiusa) return;
      if (--_giri > 0) _programma();
      _applica();
      final nuova = PaginaAperta.da(_principale, [
        for (final b in _visibili()) if (b.apertaOra case final e?) (etichetta: e, interna: b.interna),
      ]);
      if (nuova == _aperta) return;
      _aperta = nuova;
      notifyListeners();
    });
    WidgetsBinding.instance.ensureVisualUpdate();
  }

  /// Le barre che si vedono, dalla più esterna; una sola per controller (le sottoschede di molte pagine ripetono la barra).
  List<_SegnaSchedeState> _visibili() {
    final viste = <({_SegnaSchedeState barra, int posto})>[
      for (final b in _barre)
        if (b.posto() case final posto?) (barra: b, posto: posto),
    ]..sort((a, b) => a.posto - b.posto);
    final controlli = <TabController>{};
    return [
      for (final v in viste)
        if (v.barra.controllo case final c? when controlli.add(c)) v.barra,
    ];
  }

  // --- apertura di una scheda ---------------------------------------------------------------------

  List<String> _attese = const [];
  DateTime _scadenza = DateTime(0);
  final _tentativi = <String, int>{};
  Completer<bool>? _arrivo;

  /// Quanto si aspetta che le schede chieste compaiano (alcune pagine prima leggono i dati).
  static const attesa = Duration(seconds: 12);

  /// Apre le schede [etichette], una dentro l'altra, man mano che le barre compaiono. Va chiamato quando la pagina della voce è
  /// già stata costruita. true: ci si è arrivati; false: una scheda non c'è (o l'utente è andato altrove).
  Future<bool> apri(List<String> etichette) {
    annullaApertura();
    if (etichette.isEmpty) return Future.value(true);
    _attese = [for (final e in etichette) etichettaPulita(e)];
    _scadenza = DateTime.now().add(attesa);
    _tentativi.clear();
    final arrivo = _arrivo = Completer<bool>();
    _ricalcola();
    return arrivo.future.timeout(attesa, onTimeout: () {
      if (identical(arrivo, _arrivo)) annullaApertura();
      return false;
    });
  }

  void annullaApertura() => _fine(false);

  void _fine(bool arrivati) {
    _attese = const [];
    final c = _arrivo;
    _arrivo = null;
    if (c != null && !c.isCompleted) c.complete(arrivati);
  }

  void _applica() {
    if (_attese.isEmpty) return;
    if (DateTime.now().isAfter(_scadenza)) return _fine(false);
    final barre = _visibili();
    var da = 0;
    for (final e in _attese) {
      final i = barre.indexWhere((b) => b.nomi.contains(e), da);
      if (i < 0) return; // la barra non c'è ancora
      final b = barre[i];
      if (b.apertaOra != e) {
        // una pagina può rifiutare il cambio (lavoro non salvato): non si insiste
        final n = _tentativi.update('$i $e', (n) => n + 1, ifAbsent: () => 1);
        if (n > 3) return _fine(false);
        b.apri(e);
        return;
      }
      da = i + 1;
    }
    _fine(true);
  }

  @override
  void dispose() {
    _chiusa = true;
    _fine(false);
    super.dispose();
  }
}

/// «Proposte (3)» → «Proposte».
String etichettaPulita(String e) => e.replaceAll(RegExp(r'\s*\(\d+[^)]*\)$'), '').trim();

/// Mette lo [stato] a disposizione delle barre della pagina. Senza (test delle singole pagine) le barre non si registrano.
class RegistroPagina extends InheritedWidget {
  const RegistroPagina({super.key, required this.stato, required super.child});

  final StatoPagina stato;

  static StatoPagina? di(BuildContext context) => context.getInheritedWidgetOfExactType<RegistroPagina>()?.stato;

  @override
  bool updateShouldNotify(RegistroPagina oldWidget) => stato != oldWidget.stato;
}

/// Registra una barra di schede. [BarraSchede] e [BarraSecondaria] lo contengono già; intorno a una TabBar semplice si mette a
/// mano, con le etichette delle sue schede. [controller] null: quello del [DefaultTabController].
class SegnaSchede extends StatefulWidget {
  const SegnaSchede({super.key, required this.etichette, this.controller, this.onTap, required this.child});

  final List<String> etichette;
  final TabController? controller;
  final ValueChanged<int>? onTap;
  final Widget child;

  @override
  State<SegnaSchede> createState() => _SegnaSchedeState();
}

class _SegnaSchedeState extends State<SegnaSchede> {
  StatoPagina? _stato;
  TabController? controllo;

  /// La barra è dentro il contenuto di una scheda del menu.
  bool interna = false;
  bool _primaPagina = true;

  late List<String> nomi = [for (final e in widget.etichette) etichettaPulita(e)];

  String? get apertaOra {
    final i = controllo?.index ?? -1;
    return i < 0 || i >= nomi.length ? null : nomi[i];
  }

  void apri(String etichetta) {
    final i = nomi.indexOf(etichetta);
    controllo?.animateTo(i);
    widget.onTap?.call(i);
  }

  /// Quanto è interna la barra (le pagine di dettaglio dopo quella con le schede); null: non si vede.
  int? posto() {
    if (!mounted || controllo == null) return null;
    var profondita = 0;
    var vista = true;
    int? pagina; // l'indice della pagina più vicina: arrivati alla sua TabBarView si confronta con la scheda scelta
    context.visitAncestorElements((e) {
      profondita++;
      final r = e is RenderObjectElement ? e.renderObject : null;
      final p = r?.parentData;
      if (p is SliverMultiBoxAdaptorParentData && r!.parent is RenderSliverFillViewport) pagina = p.index;
      switch (e.widget) {
        case Offstage(offstage: true) || Visibility(visible: false):
          vista = false;
        case TabBarView(:final controller):
          final c = controller ?? DefaultTabController.maybeOf(e);
          if (c != null && pagina != null && pagina != c.index) vista = false;
          pagina = null;
        case _:
      }
      return vista;
    });
    return vista ? profondita + (_primaPagina ? 0 : 1000000) : null;
  }

  void _suCambio() => _stato?._ricalcola();

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    interna = dentroScheda(context);
    _primaPagina = ModalRoute.of(context)?.isFirst ?? true;
    final stato = RegistroPagina.di(context);
    if (stato != _stato) {
      _stato?._togli(this);
      _stato = stato?.._registra(this);
    }
    _collega();
  }

  void _collega() {
    final c = _stato == null ? null : widget.controller ?? DefaultTabController.maybeOf(context);
    if (c == controllo) return;
    controllo?.removeListener(_suCambio);
    controllo = c?..addListener(_suCambio);
    _suCambio();
  }

  @override
  void didUpdateWidget(SegnaSchede vecchio) {
    super.didUpdateWidget(vecchio);
    final nuovi = [for (final e in widget.etichette) etichettaPulita(e)];
    if (!listEquals(nuovi, nomi)) {
      nomi = nuovi;
      _suCambio();
    }
    _collega();
  }

  @override
  void dispose() {
    controllo?.removeListener(_suCambio);
    _stato?._togli(this);
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => widget.child;
}
