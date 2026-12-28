import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/foundation.dart';
import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:intl/intl.dart';

import '../../stato/percorso.dart';
import '../comuni.dart';
import '../permessi.dart' show voceCorrente;
import '../scarica_tabella.dart';
import 'doppio_clic.dart';
import 'campi_scheda.dart';
import 'excel.dart';
import 'filtro_excel.dart';
import 'suggerimenti.dart';

export 'campi_scheda.dart' show SchedaCampi;

/// Vista doppia comune di AURA: **Elenco** (griglia con tutte le colonne, scorrimento
/// orizzontale, celle modificabili) e **Scheda** singola («Vai a scheda», nella barra e nel menu del tasto destro, o la
/// vista «Scheda singola»), con il passaggio alla riga precedente e successiva.
///
/// Usata dall'area contratti (contratti, operatori, tabelle di riferimento); pensata anche per
/// patrimonio (sedi). Uso minimo:
/// ```dart
/// TabellaScheda(
///   colonne: const [ColonnaTabella('nome', 'Nome', modificabile: true), ColonnaTabella('anno', 'Anno', tipo: TipoColonna.intero)],
///   righe: righe,
///   onSalvaCampo: (riga, campo, valore) => api.put('/x/${riga['id']}', {campo: valore}),
/// )
/// ```
/// [schedaBuilder] sostituisce la scheda predefinita ([SchedaCampi] con tutte le colonne): per
/// aggiungere schede annidate si usa [SchedaCampi] dentro la propria scheda.
///
/// In alto una sola riga compatta ([BarraSecondaria]): a sinistra le voci del menu secondario
/// della pagina ([schede] con [controllerSchede]), al centro [filtri], il numero di righe e
/// [azioni], a destra «Elenco» e «Scheda singola». Durante il caricamento ([caricamento],
/// [errore]) la riga resta e la tabella mostra l'attesa o l'errore. Le barre di scorrimento,
/// verticale e orizzontale, sono sempre visibili; la tabella occupa tutto lo spazio che ha.
///
/// Come Excel (28/12/2026): un clic attiva la cella e battendo si scrive al posto di quello che c'è; doppio clic, F2 o un
/// altro clic sulla cella attiva entrano nel testo; Invio, un'altra cella o un clic fuori salvano da soli, Esc annulla.
/// Trascinando si seleziona, il quadratino riempie; copia, incolla, riempi, annulla, ordina e filtra come in tutte le
/// tabelle (excel.dart, filtro_excel.dart). Scelte e sì/no si scrivono con il completamento ([ConSuggerimenti]).
/// [nuovo]: il pulsante per aggiungere una riga, in basso a destra, anche con la tabella vuota.

/// Tipo dei valori di una colonna: decide formato, allineamento e campo di modifica.
enum TipoColonna { testo, testoLungo, intero, importo, data, booleano, scelta }

class ColonnaTabella {
  const ColonnaTabella(
    this.campo,
    this.titolo, {
    this.tipo = TipoColonna.testo,
    this.larghezza = 160,
    this.modificabile = false,
    this.scelte,
    this.testo,
    this.nellaScheda = true,
    this.nellElenco = true,
  });

  /// Chiave del valore nella riga (Map) e campo inviato a [TabellaScheda.onSalvaCampo].
  final String campo;
  final String titolo;
  final TipoColonna tipo;
  final double larghezza;
  final bool modificabile;

  /// Per [TipoColonna.scelta]: (valore, etichetta).
  final List<(Object?, String)>? scelte;

  /// Testo da mostrare al posto del valore (es. il nome della voce collegata).
  final String Function(Map<String, dynamic> riga)? testo;

  final bool nellaScheda;
  final bool nellElenco;
}

final _importo = NumberFormat.currency(locale: 'it_IT', symbol: '€', decimalDigits: 2);

/// Il valore di [c] nella [riga] come testo.
String testoCella(ColonnaTabella c, Map<String, dynamic> riga) {
  if (c.testo != null) return c.testo!(riga);
  final v = riga[c.campo];
  if (v == null || v == '') return '';
  switch (c.tipo) {
    case TipoColonna.importo:
      return v is num ? _importo.format(v) : (num.tryParse('$v') != null ? _importo.format(num.parse('$v')) : '$v');
    case TipoColonna.data:
      return formatData(v);
    case TipoColonna.booleano:
      return v == true ? 'Sì' : 'No';
    case TipoColonna.scelta:
      for (final (valore, etichetta) in c.scelte ?? const <(Object?, String)>[]) {
        if (valore == v) return etichetta;
      }
      return '$v';
    default:
      return '$v';
  }
}

/// Il valore di [c] nella [riga] per il foglio di calcolo: numeri, date e sì/no veri, il resto come a video.
Object? valoreCella(ColonnaTabella c, Map<String, dynamic> riga) => c.testo != null
    ? testoCella(c, riga)
    : switch (c.tipo) {
        TipoColonna.importo || TipoColonna.intero => numero(riga[c.campo]) ?? riga[c.campo],
        TipoColonna.data || TipoColonna.booleano => riga[c.campo],
        _ => testoCella(c, riga),
      };

int _confronta(ColonnaTabella c, Map<String, dynamic> a, Map<String, dynamic> b) {
  final va = a[c.campo], vb = b[c.campo];
  if (c.testo == null && va is num && vb is num) return va.compareTo(vb);
  if (c.testo == null && va is bool && vb is bool) return (va ? 1 : 0) - (vb ? 1 : 0);
  return testoCella(c, a).toLowerCase().compareTo(testoCella(c, b).toLowerCase());
}

/// Salva un campo: riga, campo, nuovo valore. Può restituire la riga aggiornata dal server.
typedef SalvaCampo = Future<Map<String, dynamic>?> Function(Map<String, dynamic> riga, String campo, Object? valore);

class TabellaScheda extends StatefulWidget {
  const TabellaScheda({
    super.key,
    required this.colonne,
    required this.righe,
    this.onSalvaCampo,
    this.schedaBuilder,
    this.titoloScheda,
    this.chiave = 'id',
    this.vuota = 'Nessun elemento',
    this.onSelezione,
    this.azioni = const [],
    this.altezzaRiga = 40,
    this.schede = const [],
    this.controllerSchede,
    this.onTapScheda,
    this.filtri = const [],
    this.caricamento = false,
    this.errore,
    this.riprova,
    this.guida,
    this.titolo = 'tabella',
    this.scarica,
    this.solaConsultazione,
    this.nuovo,
  });

  /// Nome del foglio e del file di «Scarica».
  final String titolo;

  /// Pulsante «Nuovo», in basso a destra sotto l'elenco.
  final Widget? nuovo;

  /// Lo scaricamento quando le righe non sono tutte qui (elenco impaginato) o c'è un'esportazione del server;
  /// null: si scaricano le [righe], nell'ordine a video, con tutte le colonne.
  final Widget? scarica;

  /// Sola consultazione decisa da chi chiama (vale per «Scarica»); null: quella della scheda aperta.
  final bool? solaConsultazione;

  final List<ColonnaTabella> colonne;
  final List<Map<String, dynamic>> righe;

  /// null: tabella in sola lettura.
  final SalvaCampo? onSalvaCampo;

  /// Scheda singola personalizzata; [aggiorna] sostituisce la riga dopo una modifica.
  final Widget Function(BuildContext context, Map<String, dynamic> riga, void Function(Map<String, dynamic>) aggiorna)?
      schedaBuilder;

  final String Function(Map<String, dynamic> riga)? titoloScheda;
  final String chiave;
  final String vuota;

  /// Riga selezionata (null se nessuna): per i pulsanti della pagina (es. "Crea atto").
  final ValueChanged<Map<String, dynamic>?>? onSelezione;

  /// Pulsanti in più nella riga in alto, dopo i filtri e il numero di righe.
  final List<Widget> azioni;
  final double altezzaRiga;

  /// Voci del menu secondario della pagina (a sinistra nella riga in alto), con il loro
  /// controller (altrimenti il [DefaultTabController]) e [onTapScheda].
  final List<Scheda> schede;
  final TabController? controllerSchede;
  final ValueChanged<int>? onTapScheda;

  /// Caselle filtro della pagina, al centro della riga in alto.
  final List<Widget> filtri;

  /// Righe in caricamento: la riga in alto resta, al posto della tabella l'attesa.
  final bool caricamento;

  /// Errore del caricamento, con [riprova].
  final Object? errore;
  final VoidCallback? riprova;

  /// Guida della sezione per la modalità guida (altrimenti quella delle voci).
  final Guida? guida;

  @override
  State<TabellaScheda> createState() => _TabellaSchedaState();
}

class _TabellaSchedaState extends State<TabellaScheda> {
  late List<Map<String, dynamic>> _righe;
  Object? _selezionata; // chiave della riga selezionata
  bool _scheda = false;
  ColonnaTabella? _ordine;
  bool _crescente = true;
  final _orizzontale = ScrollController();
  final _verticale = ScrollController();
  final _doppioClic = DoppioClic();
  String? _colonna; // titolo della colonna attiva quando si è aperta la scheda
  _CampoInLineaState? _inScrittura; // la casella aperta

  // celle: chiave della riga e campo, così ordinando o filtrando restano quelle
  (Object?, String)? _attiva, _estremo;
  (Object?, String)? _aperta; // in scrittura
  String? _battuto;
  final _filtri = FiltriExcel();
  final _fuoco = FocusNode(debugLabel: 'tabella');
  final _cambi = ValueNotifier(0); // selezione, filtri e «Annulla»: la barra dei comandi segue
  final _area = GlobalKey();
  final List<_Passo> _storia = [], _rifai = [];
  String? _lavoro; // «Salvataggio 3 di 20…»
  (int, int)? _premuta;
  bool _eraAttiva = false, _trascina = false;
  Offset _puntatore = Offset.zero;
  Timer? _scorri;
  Zona? _origine, _arrivo; // trascinamento del quadratino
  late final _foglio = _FoglioScheda(this);

  @override
  void initState() {
    super.initState();
    _righe = [for (final r in widget.righe) Map<String, dynamic>.of(r)];
    _filtri.addListener(() => setState(() {}));
  }

  @override
  void didUpdateWidget(TabellaScheda vecchio) {
    super.didUpdateWidget(vecchio);
    if (!identical(vecchio.righe, widget.righe)) {
      _righe = [for (final r in widget.righe) Map<String, dynamic>.of(r)];
      if (_riga(_selezionata) == null) {
        _selezionata = null;
        _scheda = false;
      }
    }
  }

  @override
  void dispose() {
    _orizzontale.dispose();
    _verticale.dispose();
    _scorri?.cancel();
    _filtri.dispose();
    _fuoco.dispose();
    _cambi.dispose();
    super.dispose();
  }

  Map<String, dynamic>? _riga(Object? chiave) {
    if (chiave == null) return null;
    for (final r in _righe) {
      if (r[widget.chiave] == chiave) return r;
    }
    return null;
  }

  List<ColonnaTabella> get _colonneVideo => [for (final c in widget.colonne) if (c.nellElenco) c];

  static TipoFiltro _tipo(ColonnaTabella c) => switch (c.tipo) {
        TipoColonna.importo || TipoColonna.intero => TipoFiltro.numero,
        TipoColonna.data => TipoFiltro.data,
        _ => TipoFiltro.testo,
      };

  bool _passa(Map<String, dynamic> r, {String? tranne}) {
    String testo(String campo) {
      final c = widget.colonne.where((c) => c.campo == campo).firstOrNull;
      return c == null ? '' : testoCella(c, r);
    }

    return _filtri.passa(testo, tranne: tranne);
  }

  /// Le righe a video: filtrate e nell'ordine scelto.
  List<Map<String, dynamic>> get _ordinate {
    final righe = _filtri.attivi ? [for (final r in _righe) if (_passa(r)) r] : _righe;
    final o = _ordine;
    if (o == null) return righe;
    return [...righe]..sort((a, b) => _crescente ? _confronta(o, a, b) : _confronta(o, b, a));
  }

  void _ordina(ColonnaTabella c, bool crescente) => setState(() {
        _ordine = c;
        _crescente = crescente;
      });

  void _seleziona(Map<String, dynamic>? r, {bool apri = false}) {
    setState(() {
      _selezionata = r?[widget.chiave];
      if (apri && r != null) _scheda = true;
      if (r == null) _scheda = false;
    });
    widget.onSelezione?.call(r);
  }

  // --- selezione, tasti e trascinamento ------------------------------------------------------

  (int, int)? _posizione((Object?, String)? cella) {
    if (cella == null) return null;
    final r = _ordinate.indexWhere((x) => x[widget.chiave] == cella.$1), c = _colonneVideo.indexWhere((x) => x.campo == cella.$2);
    return r < 0 || c < 0 ? null : (r, c);
  }

  (Object?, String) _cella((int, int) p) => (_ordinate[p.$1][widget.chiave], _colonneVideo[p.$2].campo);

  void _metti((int, int) attiva, [(int, int)? estremo]) {
    final riga = _ordinate[attiva.$1];
    setState(() {
      _attiva = _cella(attiva);
      _estremo = _cella(estremo ?? attiva);
    });
    _cambi.value++;
    if (riga[widget.chiave] != _selezionata) _seleziona(riga);
  }

  /// La cella sotto il punto [globale]; fuori dalle celle null o, con [vicina], quella più vicina.
  (int, int)? _cellaAl(Offset globale, {bool vicina = false}) {
    final area = _area.currentContext?.findRenderObject();
    final righe = _ordinate.length, colonne = _colonneVideo;
    if (area is! RenderBox || righe == 0) return null;
    final p = area.globalToLocal(globale);
    final y = p.dy - _altezzaTitoli + (_verticale.hasClients ? _verticale.offset : 0);
    final x = p.dx + (_orizzontale.hasClients ? _orizzontale.offset : 0);
    final r = (y / widget.altezzaRiga).floor();
    var c = -1, fino = 0.0;
    for (final (i, col) in colonne.indexed) {
      if (x >= fino && x < fino + col.larghezza) c = i;
      fino += col.larghezza;
    }
    if (!vicina) return p.dy < _altezzaTitoli || r >= righe || c < 0 || !area.size.contains(p) ? null : (r, c);
    return (r.clamp(0, righe - 1), c >= 0 ? c : (x < 0 ? 0 : colonne.length - 1));
  }

  Future<void> _giu(PointerDownEvent e) async {
    _doppioClic.pressione(e);
    _premuta = null;
    final cella = _cellaAl(e.position);
    if (cella == null) return;
    if (_aperta != null && _posizione(_aperta) == cella) return; // si sta scrivendo qui
    if (e.kind != PointerDeviceKind.mouse) return; // con il dito si scorre: decide il rilascio
    final destro = e.buttons == kSecondaryButton;
    if (e.buttons != kPrimaryButton && !destro) return;
    _eraAttiva = _posizione(_attiva) == cella && _estremo == _attiva;
    if (HardwareKeyboard.instance.isShiftPressed && _attiva != null && !destro) {
      _metti(_posizione(_attiva) ?? cella, cella);
    } else if (!destro || !(_foglio.zona?.contiene(cella.$1, cella.$2) ?? false)) {
      _metti(cella);
    }
    _premuta = destro ? null : cella;
    final aperta = _inScrittura;
    if (aperta != null && !await aperta.conferma()) return;
    if (!mounted) return;
    if (_aperta == null) _fuoco.requestFocus();
    if (destro) await menuExcel(context, e.position, _foglio);
  }

  void _muovi(PointerMoveEvent e) {
    final da = _premuta;
    if (da == null || _aperta != null) return;
    _puntatore = e.position;
    final a = _cellaAl(e.position, vicina: true);
    if (a == null || (!_trascina && a == da)) return;
    _trascina = true;
    if (_posizione(_estremo) != a) _metti(da, a);
    _scorriAiBordi(() {
      final b = _cellaAl(_puntatore, vicina: true);
      if (b != null && _posizione(_estremo) != b) _metti(da, b);
    });
  }

  void _su(PointerUpEvent e) {
    final trascinato = _trascina;
    _fermo();
    if (trascinato) return;
    final cella = _cellaAl(e.position);
    if (cella == null || (_aperta != null && _posizione(_aperta) == cella)) return;
    final doppio = _doppioClic.rilascio(e, () => _cella(cella));
    if (doppio == null) return;
    if (e.kind != PointerDeviceKind.mouse) {
      _eraAttiva = _posizione(_attiva) == cella;
      _metti(cella);
    }
    // doppio clic, o un altro clic sulla cella già attiva: si entra nel testo
    if (doppio || _eraAttiva) _scrivi(cella);
  }

  void _fermo() {
    _scorri?.cancel();
    _scorri = null;
    _premuta = null;
    _trascina = false;
  }

  /// Tenendo il puntatore oltre il bordo la tabella scorre e la selezione continua.
  void _scorriAiBordi(VoidCallback dopo) {
    if (_scorri != null) return;
    _scorri = Timer.periodic(const Duration(milliseconds: 40), (_) {
      final area = _area.currentContext?.findRenderObject();
      if (area is! RenderBox || !area.attached) return;
      final p = area.globalToLocal(_puntatore);
      void di(ScrollController c, double passo) {
        if (passo == 0 || !c.hasClients) return;
        final a = (c.offset + passo).clamp(0.0, c.position.maxScrollExtent);
        if (a != c.offset) c.jumpTo(a);
      }

      final y = p.dy < _altezzaTitoli ? -24.0 : (p.dy > area.size.height - 16 ? 24.0 : 0.0);
      final x = p.dx < 0 ? -24.0 : (p.dx > area.size.width - 16 ? 24.0 : 0.0);
      if (x == 0 && y == 0) return;
      di(_verticale, y);
      di(_orizzontale, x);
      dopo();
    });
  }

  void _riempiVerso(Offset p) {
    _puntatore = p;
    void segna() {
      final a = _cellaAl(_puntatore, vicina: true), da = _origine ??= _foglio.zona;
      if (a == null || da == null) return;
      _arrivo = zonaTrascinata(da, a);
      _foglio.seleziona(_arrivo!);
    }

    segna();
    _scorriAiBordi(segna);
  }

  Future<void> _riempiFine() async {
    final da = _origine, a = _arrivo;
    _origine = _arrivo = null;
    _fermo();
    if (da != null && a != null) await ComandiExcel(context, _foglio).trascina(da, a);
  }

  /// Apre la casella della cella, se si può; [battuto]: il carattere che prende il posto del testo di prima.
  void _scrivi((int, int) cella, {String? battuto}) {
    if (!_foglio.scrivibile(cella.$1, cella.$2) || _lavoro != null) return;
    setState(() {
      _aperta = _cella(cella);
      _battuto = battuto;
    });
  }

  void _sposta(int righe, int colonne, {bool estendi = false}) {
    final da = _posizione(estendi ? _estremo : _attiva), ancora = _posizione(_attiva);
    if (da == null || ancora == null) {
      if (_ordinate.isNotEmpty) _metti((0, 0));
      return;
    }
    final a = ((da.$1 + righe).clamp(0, _ordinate.length - 1), (da.$2 + colonne).clamp(0, _colonneVideo.length - 1));
    estendi ? _metti(ancora, a) : _metti(a);
    _inVista(a);
  }

  void _inVista((int, int) cella) {
    void porta(ScrollController c, double da, double lungo, double margine) {
      if (!c.hasClients) return;
      final p = c.position, vista = p.viewportDimension - margine;
      if (da < p.pixels) c.jumpTo(math.max(0, da));
      if (da + lungo > p.pixels + vista) c.jumpTo(math.min(p.maxScrollExtent, da + lungo - vista));
    }

    final colonne = _colonneVideo;
    porta(_verticale, cella.$1 * widget.altezzaRiga, widget.altezzaRiga, _spessoreBarra);
    porta(_orizzontale, colonne.take(cella.$2).fold(0.0, (a, c) => a + c.larghezza), colonne[cella.$2].larghezza, _spessoreBarra);
  }

  KeyEventResult _tasto(FocusNode nodo, KeyEvent e) {
    if (_aperta != null || e is KeyUpEvent || !_fuoco.hasPrimaryFocus) return KeyEventResult.ignored;
    if (tastoExcel(e, ComandiExcel(context, _foglio))) return KeyEventResult.handled;
    final t = HardwareKeyboard.instance, estendi = t.isShiftPressed, ctrl = t.isControlPressed || t.isMetaPressed;
    if (t.isAltPressed && !ctrl) return KeyEventResult.ignored;
    final pagina = _verticale.hasClients ? math.max(1, _verticale.position.viewportDimension ~/ widget.altezzaRiga - 1) : 10;
    const tanto = 1 << 30;
    final mossa = switch (e.logicalKey) {
      LogicalKeyboardKey.arrowDown => (ctrl ? tanto : 1, 0),
      LogicalKeyboardKey.arrowUp => (ctrl ? -tanto : -1, 0),
      LogicalKeyboardKey.arrowRight => (0, ctrl ? tanto : 1),
      LogicalKeyboardKey.arrowLeft => (0, ctrl ? -tanto : -1),
      LogicalKeyboardKey.pageDown => (pagina, 0),
      LogicalKeyboardKey.pageUp => (-pagina, 0),
      LogicalKeyboardKey.home => (ctrl ? -tanto : 0, -tanto),
      LogicalKeyboardKey.end => (ctrl ? tanto : 0, tanto),
      _ => null,
    };
    if (mossa != null) {
      _sposta(mossa.$1, mossa.$2, estendi: estendi);
      return KeyEventResult.handled;
    }
    final attiva = _posizione(_attiva);
    if (attiva == null) return KeyEventResult.ignored;
    switch (e.logicalKey) {
      case LogicalKeyboardKey.enter || LogicalKeyboardKey.numpadEnter:
        _sposta(estendi ? -1 : 1, 0);
        return KeyEventResult.handled;
      case LogicalKeyboardKey.tab:
        // all'ultima colonna Tab esce dalla tabella: chi usa solo la tastiera non resta chiuso dentro
        if (attiva.$2 == (estendi ? 0 : _colonneVideo.length - 1)) return KeyEventResult.ignored;
        _sposta(0, estendi ? -1 : 1);
        return KeyEventResult.handled;
      case LogicalKeyboardKey.f2:
        _scrivi(attiva);
        return KeyEventResult.handled;
      default:
    }
    final c = e.character;
    if (e is KeyDownEvent && c != null && c.isNotEmpty && c.codeUnitAt(0) >= 32 && c.codeUnitAt(0) != 127 && (!ctrl || t.isAltPressed)) {
      _scrivi(attiva, battuto: c);
      return KeyEventResult.handled;
    }
    return KeyEventResult.ignored;
  }

  Future<void> _apriFiltro(ColonnaTabella c, Rect sotto) async {
    final scelta = await apriFiltro(context,
        sotto: sotto,
        titolo: c.titolo,
        tipo: _tipo(c),
        attuale: _filtri.di(c.campo),
        celle: [for (final r in _righe) if (_passa(r, tranne: c.campo)) testoCella(c, r)]);
    if (!mounted) return;
    switch (scelta) {
      case NuovoFiltro(:final filtro):
        _filtri.metti(c.campo, _tipo(c), filtro);
      case NuovoOrdine(:final crescente):
        _ordina(c, crescente);
      case null:
    }
  }

  void _vaiAScheda() {
    final riga = _riga(_attiva?.$1) ?? _riga(_selezionata);
    if (riga == null) return;
    _colonna = widget.colonne.where((c) => c.campo == _attiva?.$2).firstOrNull?.titolo;
    _seleziona(riga, apri: true);
  }

  void _vicina(Map<String, dynamic> r) {
    _colonna = null;
    _seleziona(r, apri: true);
  }

  void _aggiorna(Map<String, dynamic> nuova) {
    setState(() {
      final i = _righe.indexWhere((r) => r[widget.chiave] == nuova[widget.chiave]);
      if (i >= 0) _righe[i] = {..._righe[i], ...nuova};
    });
    final sel = _riga(_selezionata);
    if (sel != null) widget.onSelezione?.call(sel);
  }

  Future<bool> _salva(Map<String, dynamic> riga, String campo, Object? valore) async {
    final errori = await _salvaTutte([(riga[widget.chiave], campo, valore)]);
    if (errori.isEmpty) return true;
    if (mounted) mostraErrore(context, errori.first);
    return false;
  }

  /// Salva le celle una dopo l'altra: quelle riuscite sono un passo di «Annulla» (se [ricorda]). Restituisce gli errori.
  Future<List<Object>> _salvaTutte(List<(Object?, String, Object?)> celle, {bool ricorda = true}) async {
    final salva = widget.onSalvaCampo;
    if (salva == null) return const [];
    final errori = <Object>[], passo = <_Cambio>[];
    for (final (i, (chiave, campo, valore)) in celle.indexed) {
      final riga = _riga(chiave);
      if (riga == null) continue;
      if (celle.length > 1 && mounted) setState(() => _lavoro = 'Salvataggio ${i + 1} di ${celle.length}…');
      final prima = riga[campo];
      try {
        final nuova = await salva(riga, campo, valore);
        if (!mounted) return errori;
        _aggiorna(nuova ?? {widget.chiave: chiave, campo: valore});
        passo.add((chiave, campo, prima, valore));
      } catch (e) {
        errori.add(e);
        if (!mounted) return errori;
      }
    }
    if (_lavoro != null) setState(() => _lavoro = null);
    if (ricorda && passo.isNotEmpty) {
      _rifai.clear();
      _storia.add(passo);
      if (_storia.length > 100) _storia.removeAt(0);
    }
    _cambi.value++;
    return errori;
  }

  Future<void> _torna(List<_Passo> da, List<_Passo> verso, {required bool indietro}) async {
    if (da.isEmpty || _lavoro != null) return;
    final passo = da.removeLast();
    verso.add(passo);
    final errori = await _salvaTutte([
      for (final (chiave, campo, prima, dopo) in indietro ? passo.reversed : passo) (chiave, campo, indietro ? prima : dopo),
    ], ricorda: false);
    if (errori.isNotEmpty && mounted) mostraErrore(context, errori.first);
  }

  @override
  Widget build(BuildContext context) {
    final selezionata = _riga(_selezionata);
    final Widget corpo;
    if (widget.errore != null) {
      corpo = Center(
        child: Column(mainAxisSize: MainAxisSize.min, children: [
          Semantics(liveRegion: true, child: Text('${widget.errore}', textAlign: TextAlign.center)),
          if (widget.riprova != null)
            TextButton.icon(onPressed: widget.riprova, icon: const Icon(Icons.refresh), label: const Text('Riprova')),
        ]),
      );
    } else if (widget.caricamento) {
      corpo = const Center(child: CircularProgressIndicator(semanticsLabel: 'Caricamento in corso'));
    } else {
      corpo = _scheda && selezionata != null ? _vistaScheda(selezionata) : _griglia();
    }
    final pronta = !widget.caricamento && widget.errore == null;
    final inScheda = _scheda && selezionata != null;
    final conta = '${_righe.length} ${_righe.length == 1 ? 'riga' : 'righe'}';
    return SchedaNelPercorso(
      pronta: pronta,
      aperta: inScheda ? int.tryParse('$_selezionata') : null,
      apri: (id) {
        final r = _righe.where((r) => '${r[widget.chiave]}' == '$id').firstOrNull;
        if (r != null) _vicina(r);
        return r != null;
      },
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      BarraSecondaria(
        schede: widget.schede,
        controller: widget.controllerSchede,
        onTap: widget.onTapScheda,
        guida: widget.guida,
        centro: [
          ...widget.filtri,
          if (!widget.caricamento && widget.errore == null)
            Text(_filtri.attivi ? '${_ordinate.length} di $conta' : conta, style: Theme.of(context).textTheme.bodySmall),
          ...widget.azioni,
          if (!widget.caricamento && widget.errore == null)
            widget.scarica ?? ScaricaTabella(
              titolo: widget.titolo,
              consultazione: widget.solaConsultazione,
              intestazioni: [for (final c in widget.colonne) c.titolo],
              righe: () => [for (final r in _ordinate) [for (final c in widget.colonne) valoreCella(c, r)]],
            ),
        ],
        viste: BarraSecondaria.visteElencoScheda,
        vista: _scheda && selezionata != null ? 1 : 0,
        visteAttive: [true, selezionata != null],
        onVista: (i) => setState(() {
          _scheda = i == 1;
          _colonna = null;
        }),
      ),
      if (pronta && !inScheda)
        Padding(
          padding: const EdgeInsets.fromLTRB(8, 2, 8, 2),
          child: BarraExcel(foglio: () => _foglio, ascolta: Listenable.merge([_cambi, _filtri]), fine: [
            if (_lavoro case final l?) Text(l, style: Theme.of(context).textTheme.bodySmall),
          ]),
        ),
      Expanded(child: corpo),
      if (widget.nuovo != null && !(_scheda && selezionata != null))
        Padding(
          padding: const EdgeInsets.fromLTRB(8, 4, 8, 4),
          child: Align(alignment: Alignment.centerRight, child: widget.nuovo),
        ),
    ]));
  }

  // --- Scheda singola ------------------------------------------------------------------------

  Widget _vistaScheda(Map<String, dynamic> riga) {
    final ordinate = _ordinate;
    final i = ordinate.indexWhere((r) => r[widget.chiave] == riga[widget.chiave]);
    final titolo = widget.titoloScheda?.call(riga) ?? testoCella(widget.colonne.first, riga);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Material(
        color: Theme.of(context).colorScheme.surfaceContainerLow,
        child: Row(children: [
          IconButton(
            tooltip: 'Torna all\'elenco',
            icon: const Icon(Icons.arrow_back),
            onPressed: () => setState(() => _scheda = false),
          ),
          Expanded(
            child: Text(titolo, style: Theme.of(context).textTheme.titleMedium, overflow: TextOverflow.ellipsis),
          ),
          IconButton(
            tooltip: 'Precedente',
            icon: const Icon(Icons.chevron_left),
            onPressed: i > 0 ? () => _vicina(ordinate[i - 1]) : null,
          ),
          Text('${i + 1} / ${ordinate.length}'),
          IconButton(
            tooltip: 'Successiva',
            icon: const Icon(Icons.chevron_right),
            onPressed: i >= 0 && i < ordinate.length - 1 ? () => _vicina(ordinate[i + 1]) : null,
          ),
        ]),
      ),
      Expanded(
        // la chiave ricrea la scheda cambiando riga: niente campi della riga precedente
        child: CasellaAttiva(
          key: ValueKey(riga[widget.chiave]),
          etichetta: _colonna,
          child: widget.schedaBuilder?.call(context, riga, _aggiorna) ??
              SingleChildScrollView(
                padding: const EdgeInsets.all(16),
                child: SchedaCampi(
                  colonne: widget.colonne,
                  riga: riga,
                  // l'errore torna alla casella, che lo mostra sotto di sé
                  onSalvaCampo: widget.onSalvaCampo == null
                      ? null
                      : (r, c, v) async {
                          final nuova = await widget.onSalvaCampo!(r, c, v);
                          _aggiorna(nuova ?? {widget.chiave: r[widget.chiave], c: v});
                          return nuova;
                        },
                ),
              ),
        ),
      ),
    ]);
  }

  // --- Griglia -------------------------------------------------------------------------------

  static const _spessoreBarra = 14.0, _altezzaTitoli = 40.0;

  Widget _griglia() {
    final colonne = _colonneVideo;
    final larghezza = colonne.fold(0.0, (a, c) => a + c.larghezza);
    final righe = _ordinate;
    final zona = _foglio.zona;
    final tema = Theme.of(context);
    final bordo = BorderSide(color: tema.dividerColor);
    return LayoutBuilder(builder: (context, vincoli) {
      // spazio per la barra verticale, che sta sul bordo destro visibile sopra l'ultima colonna
      final totale = larghezza + _spessoreBarra < vincoli.maxWidth ? vincoli.maxWidth : larghezza + _spessoreBarra;
      final intestazione = Material(
        color: tema.colorScheme.surfaceContainerHigh,
        child: Row(children: [
          for (final c in colonne)
            InkWell(
              onTap: () => setState(() {
                if (_ordine?.campo == c.campo) {
                  _crescente = !_crescente;
                } else {
                  _ordine = c;
                  _crescente = true;
                }
              }),
              child: Container(
                width: c.larghezza,
                height: _altezzaTitoli,
                padding: const EdgeInsets.only(left: 8, right: 2),
                alignment: Alignment.centerLeft,
                decoration: BoxDecoration(border: Border(right: bordo, bottom: bordo)),
                child: Row(children: [
                  Expanded(
                    child: Text(c.titolo, style: tema.textTheme.labelLarge, overflow: TextOverflow.ellipsis, maxLines: 1),
                  ),
                  if (_ordine?.campo == c.campo) Icon(_crescente ? Icons.arrow_upward : Icons.arrow_downward, size: 14),
                  if (_filtri.visibili) PulsanteFiltro(titolo: c.titolo, filtrata: _filtri.filtrata(c.campo), onApri: (r) => _apriFiltro(c, r)),
                ]),
              ),
            ),
        ]),
      );
      final elenco = righe.isEmpty
          ? Align(
              alignment: Alignment.topLeft,
              child: SizedBox(
                width: vincoli.maxWidth,
                child: Center(child: Padding(padding: const EdgeInsets.all(24), child: Text(_filtri.attivi && _righe.isNotEmpty ? 'Nessuna riga con questi filtri' : widget.vuota))),
              ),
            )
          : ListView.builder(
              controller: _verticale,
              padding: const EdgeInsets.only(bottom: _spessoreBarra),
              itemCount: righe.length,
              itemExtent: widget.altezzaRiga,
              itemBuilder: (context, i) => _rigaGriglia(righe[i], colonne, i, bordo, zona),
            );
      // barre sempre visibili (richiesta dell'utente del 30/11/2026): l'orizzontale in basso, la
      // verticale fuori dallo scorrimento orizzontale, così resta sul bordo destro visibile
      Widget tabella = Scrollbar(
        controller: _orizzontale,
        thumbVisibility: true,
        trackVisibility: true,
        notificationPredicate: (n) => n.depth == 0 && n.metrics.axis == Axis.horizontal,
        child: SingleChildScrollView(
          controller: _orizzontale,
          scrollDirection: Axis.horizontal,
          child: SizedBox(
            width: totale,
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [intestazione, Expanded(child: elenco)]),
          ),
        ),
      );
      if (righe.isNotEmpty) {
        tabella = Scrollbar(
          controller: _verticale,
          thumbVisibility: true,
          trackVisibility: true,
          notificationPredicate: (n) => n.depth == 1 && n.metrics.axis == Axis.vertical,
          child: tabella,
        );
      }
      // niente barre automatiche in più (desktop): bastano queste
      return ScrollConfiguration(
        behavior: ScrollConfiguration.of(context).copyWith(scrollbars: false),
        child: SenzaMenuBrowser(
          child: Focus(
            focusNode: _fuoco,
            onKeyEvent: _tasto,
            child: Stack(key: _area, fit: StackFit.expand, children: [
              Listener(onPointerDown: _giu, onPointerMove: _muovi, onPointerUp: _su, onPointerCancel: (_) => _fermo(), child: tabella),
              if (_foglio.modificabile && zona != null && _aperta == null && !_conDito) _quadratino(zona, colonne, vincoli),
            ]),
          ),
        ),
      );
    });
  }

  static bool get _conDito => defaultTargetPlatform == TargetPlatform.android || defaultTargetPlatform == TargetPlatform.iOS;

  Widget _quadratino(Zona z, List<ColonnaTabella> colonne, BoxConstraints spazio) => ListenableBuilder(
        listenable: Listenable.merge([_verticale, _orizzontale]),
        builder: (context, _) {
          final x = colonne.take(z.c1 + 1).fold(0.0, (a, c) => a + c.larghezza) - (_orizzontale.hasClients ? _orizzontale.offset : 0);
          final y = _altezzaTitoli + (z.r1 + 1) * widget.altezzaRiga - (_verticale.hasClients ? _verticale.offset : 0);
          const l = QuadratinoRiempi.lato;
          if (x < 6 || y < _altezzaTitoli + 6 || x > spazio.maxWidth - _spessoreBarra || y > spazio.maxHeight - _spessoreBarra) return const SizedBox.shrink();
          return Stack(children: [
            Positioned(left: x - l / 2 - 1, top: y - l / 2 - 1, child: QuadratinoRiempi(onTrascina: _riempiVerso, onFine: _riempiFine)),
          ]);
        },
      );

  Widget _rigaGriglia(Map<String, dynamic> riga, List<ColonnaTabella> colonne, int i, BorderSide bordo, Zona? zona) {
    final tema = Theme.of(context), chiave = riga[widget.chiave];
    final colore = chiave == _selezionata
        ? tema.colorScheme.primaryContainer.withValues(alpha: 0.35)
        : (i.isOdd ? tema.colorScheme.surfaceContainerLowest : null);
    // Material e non Container colorato: l'evidenziazione al passaggio del mouse (InkWell) si
    // disegna sul Material, e un Container colorato la nascondeva nelle righe a fondo alterno e
    // in quella selezionata (18/12/2026: «alcune celle si evidenziano, altre no»)
    return Material(
        color: colore ?? Colors.transparent,
        child: Row(children: [
          for (final (j, c) in colonne.indexed)
            Container(
              width: c.larghezza,
              // il fondo delle celle scelte sta sopra la riga, il bordo della cella attiva davanti al testo
              decoration: BoxDecoration(
                color: zona != null && zona.celle > 1 && zona.contiene(i, j) ? tema.colorScheme.primaryContainer.withValues(alpha: 0.8) : null,
                border: Border(right: bordo, bottom: bordo),
              ),
              foregroundDecoration:
                  _attiva == (chiave, c.campo) ? BoxDecoration(border: Border.all(color: tema.colorScheme.primary, width: 2)) : null,
              child: _aperta == (chiave, c.campo)
                  ? _CampoInLinea(
                      key: ValueKey('scrive|$chiave|${c.campo}'),
                      colonna: c,
                      valore: riga[c.campo],
                      mostrato: testoCella(c, riga),
                      battuto: _battuto,
                      onStato: (campo, aperto) {
                        if (aperto) _inScrittura = campo;
                        if (!aperto && identical(_inScrittura, campo)) _inScrittura = null;
                        if (!aperto && _aperta == (chiave, c.campo)) _aperta = null; // uscita dalla vista scorrendo
                      },
                      onTasto: (righe, col) {
                        if (!mounted) return;
                        _sposta(righe, col);
                        _fuoco.requestFocus();
                      },
                      onFine: (cambiato, valore) async {
                        final riuscito = !cambiato || await _salva(riga, c.campo, valore);
                        if (mounted && _aperta == (chiave, c.campo)) {
                          final qui = _inScrittura?._fuoco.hasFocus ?? false;
                          setState(() => _aperta = null);
                          if (qui) _fuoco.requestFocus();
                        }
                        return riuscito;
                      },
                    )
                  : _CellaGriglia(
                      colonna: c,
                      riga: riga,
                      modificabile: c.modificabile && widget.onSalvaCampo != null,
                      onTap: () {
                        if (chiave != _selezionata) _seleziona(riga);
                      },
                    ),
            ),
        ]),
    );
  }
}

typedef _Cambio = (Object? chiave, String campo, Object? prima, Object? dopo);
typedef _Passo = List<_Cambio>;

/// La tabella vista dai comandi di Excel.
class _FoglioScheda extends FoglioExcel {
  _FoglioScheda(this.s);

  final _TabellaSchedaState s;

  ColonnaTabella _col(int c) => s._colonneVideo[c];

  @override
  int get righe => s._ordinate.length;
  @override
  int get colonne => s._colonneVideo.length;

  @override
  Zona? get zona {
    final a = s._posizione(s._attiva);
    return a == null ? null : Zona(a, s._posizione(s._estremo) ?? a);
  }

  @override
  void seleziona(Zona zona, {(int, int)? attiva}) {
    final a = attiva ?? (zona.r0, zona.c0);
    s._metti(a, (a.$1 == zona.r0 ? zona.r1 : zona.r0, a.$2 == zona.c0 ? zona.c1 : zona.c0));
  }

  @override
  String titolo(int c) => _col(c).titolo;
  @override
  String campo(int c) => _col(c).campo;
  @override
  TipoFiltro tipo(int c) => _TabellaSchedaState._tipo(_col(c));
  @override
  String testo(int r, int c) => testoCopiato(_col(c), s._ordinate[r]);
  @override
  String testoVideo(int r, int c) => testoCella(_col(c), s._ordinate[r]);

  @override
  bool get modificabile => s.widget.onSalvaCampo != null && s.widget.colonne.any((c) => c.nellElenco && c.modificabile);
  @override
  bool scrivibile(int r, int c) => modificabile && _col(c).modificabile;

  @override
  Future<void> scrivi(Map<(int, int), String> celle) async {
    final righe = s._ordinate, colonne = s._colonneVideo;
    final errori = <Object>[], buone = <(Object?, String, Object?)>[];
    for (final MapEntry(key: (r, c), value: testo) in celle.entries) {
      try {
        buone.add((righe[r][s.widget.chiave], colonne[c].campo, valoreScritto(colonne[c], testo)));
      } on FormatException catch (e) {
        errori.add('${colonne[c].titolo}: ${e.message}');
      }
    }
    errori.addAll(await s._salvaTutte(buone));
    if (errori.isEmpty || !s.mounted) return;
    mostraErrore(s.context, errori.length == 1 ? errori.first : '${errori.length} celle non salvate, restano com\'erano. ${errori.take(3).join(' · ')}');
  }

  @override
  VoidCallback? get annulla => s._storia.isEmpty || s._lavoro != null ? null : () => s._torna(s._storia, s._rifai, indietro: true);
  @override
  VoidCallback? get ripristina => s._rifai.isEmpty || s._lavoro != null ? null : () => s._torna(s._rifai, s._storia, indietro: false);

  @override
  bool get conSchede => true;
  @override
  VoidCallback? get vaiAScheda => zona == null ? null : s._vaiAScheda;
  @override
  int? get idScheda => PercorsoAura.istanza.collegabile(s.context) ? int.tryParse('${s._attiva?.$1}') : null;

  @override
  void ordina(int c, {required bool crescente}) => s._ordina(_col(c), crescente);
  @override
  FiltriExcel get filtri => s._filtri;
  @override
  bool get soloUnaCella =>
      copiaRidotta(s.context, consultazione: s.widget.solaConsultazione, persone: vociSoloAdmin.contains(voceCorrente(s.context)));
}

/// Cella della griglia: testo. Clic, selezione e scrittura li decide la tabella.
class _CellaGriglia extends StatelessWidget {
  const _CellaGriglia({required this.colonna, required this.riga, required this.modificabile, required this.onTap});

  final ColonnaTabella colonna;
  final Map<String, dynamic> riga;
  final bool modificabile;

  /// Attivazione dai lettori di schermo.
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final destra = colonna.tipo == TipoColonna.importo || colonna.tipo == TipoColonna.intero;
    final testo = testoCella(colonna, riga);
    return InkWell(
      onTap: onTap,
      canRequestFocus: false, // i tasti li prende la tabella
      mouseCursor: SystemMouseCursors.cell,
      child: Tooltip(
        message: testo.length > 30 ? testo : '',
        waitDuration: const Duration(milliseconds: 600),
        child: Container(
          padding: const EdgeInsets.symmetric(horizontal: 8),
          alignment: destra ? Alignment.centerRight : Alignment.centerLeft,
          child: Text(testo, maxLines: 1, overflow: TextOverflow.ellipsis),
        ),
      ),
    );
  }
}

/// Testo dei campi di modifica in linea -> valore per il server.
Object? valoreDaTesto(TipoColonna tipo, String testo) {
  final t = testo.trim();
  if (t.isEmpty) return null;
  switch (tipo) {
    case TipoColonna.intero:
      return int.tryParse(t) ?? (throw FormatException('Numero non valido: $t'));
    case TipoColonna.importo:
      // "1.234,56" o "1234.56"
      final normalizzato = t.contains(',') ? t.replaceAll('.', '').replaceAll(',', '.') : t;
      return num.tryParse(normalizzato.replaceAll(RegExp(r'[^\d.\-]'), '')) ?? (throw FormatException('Importo non valido: $t'));
    default:
      return t;
  }
}

String _testoPerModifica(TipoColonna tipo, Object? valore) {
  if (valore == null) return '';
  if (tipo == TipoColonna.importo && valore is num) {
    return valore.toStringAsFixed(2).replaceAll('.', ',');
  }
  return '$valore';
}

/// Le scelte di una colonna come (valore, etichetta); null se si scrive un testo.
List<(Object?, String)>? _scelteDi(ColonnaTabella c) => switch (c.tipo) {
      TipoColonna.booleano => const [(true, 'Sì'), (false, 'No')],
      TipoColonna.scelta => [for (final s in c.scelte ?? const <(Object?, String)>[]) if (s.$1 != null) s],
      _ => null,
    };

/// Il valore per il server di un testo scritto o incollato nella colonna [c]; [FormatException] se non va bene.
Object? valoreScritto(ColonnaTabella c, String scritto) {
  final testo = scritto.trim();
  if (testo.isEmpty) return null;
  if (_scelteDi(c) case final scelte?) {
    final voce = voceIndicata([for (final s in scelte) s.$2], testo);
    if (voce == null) throw FormatException('«$testo» non è fra le voci di «${c.titolo}»');
    return scelte.firstWhere((s) => s.$2 == voce).$1;
  }
  if (c.tipo == TipoColonna.data) return isoDaTesto(testo);
  return valoreDaTesto(c.tipo, testo);
}

/// Il testo che si copia: come si scriverebbe nella cella (importi senza €, la voce dell'elenco per intero).
String testoCopiato(ColonnaTabella c, Map<String, dynamic> riga) {
  final v = riga[c.campo];
  if (_scelteDi(c)?.where((s) => s.$1 == v).firstOrNull case final s? when v != null) return s.$2;
  if (c.tipo == TipoColonna.importo && v != null && num.tryParse('$v') != null) return _testoPerModifica(c.tipo, num.parse('$v'));
  return testoCella(c, riga);
}

class _CampoInLinea extends StatefulWidget {
  const _CampoInLinea({super.key, required this.colonna, required this.valore, required this.mostrato, required this.onFine, required this.onStato, required this.onTasto, this.battuto});

  final ColonnaTabella colonna;
  final Object? valore;

  /// Il carattere battuto sulla cella attiva: prende il posto del testo di prima.
  final String? battuto;

  /// Invio (1 riga sotto, con Maiusc sopra) e Tab (di lato), dopo aver salvato.
  final void Function(int righe, int colonne) onTasto;

  /// Il testo a video: con un valore vuoto può venire da un altro campo (es. l'oggetto dal titolo) e si parte da quello.
  final String mostrato;

  /// Falso se il salvataggio non è riuscito.
  final Future<bool> Function(bool cambiato, Object? valore) onFine;
  final void Function(_CampoInLineaState campo, bool aperto) onStato;

  @override
  State<_CampoInLinea> createState() => _CampoInLineaState();
}

class _CampoInLineaState extends State<_CampoInLinea> {
  late final _scelte = _scelteDi(widget.colonna);
  late final String _iniziale = _scelte != null
      ? (_scelte.where((s) => s.$1 == widget.valore).firstOrNull?.$2 ?? '')
      : widget.colonna.tipo == TipoColonna.data
          ? formatData(widget.valore)
          : switch (_testoPerModifica(widget.colonna.tipo, widget.valore)) {
              '' when widget.colonna.tipo == TipoColonna.testo || widget.colonna.tipo == TipoColonna.testoLungo => widget.mostrato,
              final t => t,
            };
  late final _testo = TextEditingController(text: widget.battuto ?? _iniziale);
  final _fuoco = FocusNode();
  Future<bool>? _esito;
  bool _calendario = false; // finestra del calendario aperta: l'uscita dal campo non conta

  @override
  void initState() {
    super.initState();
    _fuoco.addListener(() {
      if (!_fuoco.hasFocus && !_calendario) conferma();
    });
    widget.onStato(this, true);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      _fuoco.requestFocus();
      // il browser seleziona tutto: in una cella già scritta si perderebbe il testo di prima; negli elenchi invece si cerca
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (!mounted) return;
        final n = _testo.text.length;
        _testo.selection = _scelte != null && widget.battuto == null ? TextSelection(baseOffset: 0, extentOffset: n) : TextSelection.collapsed(offset: n);
      });
    });
  }

  @override
  void dispose() {
    if (_esito == null) {
      // pagina cambiata mentre si scriveva: si salva lo stesso, a smontaggio finito
      final testo = _testo.text, salva = _salva;
      Timer.run(() => salva(testo));
    }
    widget.onStato(this, false);
    _testo.dispose();
    _fuoco.dispose();
    super.dispose();
  }

  Future<void> _passa(int righe, int colonne) async {
    if (await conferma()) widget.onTasto(righe, colonne);
  }

  /// Salva, una volta sola. Falso se il valore non va bene o il server lo rifiuta.
  Future<bool> conferma() => _esito ??= _salva(_testo.text);

  Future<bool> _salva(String testo) async {
    if (testo.trim() == _iniziale.trim()) return widget.onFine(false, null);
    final Object? valore;
    try {
      valore = valoreScritto(widget.colonna, testo);
    } on FormatException catch (e) {
      if (mounted) mostraErrore(context, e.message);
      await widget.onFine(false, null);
      return false;
    }
    return widget.onFine(true, valore);
  }

  Future<void> _scegliData() async {
    _calendario = true;
    DateTime? attuale;
    try {
      attuale = daIso(isoDaTesto(_testo.text));
    } on FormatException {
      attuale = null;
    }
    final d = await scegliData(context, attuale);
    _calendario = false;
    if (!mounted) return;
    if (d != null) _testo.text = formatData(isoData(d));
    await conferma();
  }

  @override
  Widget build(BuildContext context) {
    final c = widget.colonna;
    final lungo = c.tipo == TipoColonna.testoLungo;
    Widget campo = TextField(
      controller: _testo,
      focusNode: _fuoco,
      // testo lungo: gli a capo già scritti restano, Alt+Invio ne aggiunge uno
      maxLines: lungo ? null : 1,
      expands: lungo,
      textAlign: c.tipo == TipoColonna.importo || c.tipo == TipoColonna.intero ? TextAlign.right : TextAlign.left,
      decoration: InputDecoration(
        isDense: true,
        border: const OutlineInputBorder(),
        contentPadding: const EdgeInsets.all(8),
        hintText: c.tipo == TipoColonna.data ? 'gg/mm/aaaa' : null,
        suffixIconConstraints: const BoxConstraints(maxWidth: 30, maxHeight: 30),
        suffixIcon: c.tipo == TipoColonna.data
            ? InkWell(
                onTapDown: (_) => _calendario = true, // prima che il campo perda il fuoco
                onTap: _scegliData,
                child: const Tooltip(message: 'Calendario', child: Icon(Icons.calendar_today_outlined, size: 16)),
              )
            : null,
      ),
      onSubmitted: (_) => _passa(HardwareKeyboard.instance.isShiftPressed ? -1 : 1, 0),
    );
    final scelte = _scelte;
    if (scelte != null) {
      final voci = [for (final s in scelte) s.$2];
      campo = ConSuggerimenti(
        controller: _testo,
        fuoco: _fuoco,
        chiuso: true,
        cerca: (q) => filtraVoci(voci, q),
        onScelta: (_) => conferma(),
        child: campo,
      );
    }
    return CallbackShortcuts(
      bindings: {
        const SingleActivator(LogicalKeyboardKey.escape): () => _esito ??= widget.onFine(false, null),
        if (lungo) const SingleActivator(LogicalKeyboardKey.enter): () => _passa(1, 0),
        const SingleActivator(LogicalKeyboardKey.tab): () => _passa(0, 1),
        const SingleActivator(LogicalKeyboardKey.tab, shift: true): () => _passa(0, -1),
        if (lungo)
          const SingleActivator(LogicalKeyboardKey.enter, alt: true): () {
            final s = _testo.selection, t = _testo.text;
            final i = s.isValid ? s.start : t.length, f = s.isValid ? s.end : t.length;
            _testo.value = TextEditingValue(text: t.replaceRange(i, f, '\n'), selection: TextSelection.collapsed(offset: i + 1));
          },
      },
      child: campo,
    );
  }
}
