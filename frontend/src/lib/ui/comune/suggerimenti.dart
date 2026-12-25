import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:pointer_interceptor/pointer_interceptor.dart';

/// Completamento mentre si scrive (richiesta dell'utente, 25/12/2026: ovunque AURA abbia già l'elenco).
///
/// [ConSuggerimenti] mette sotto una casella di testo esistente ([controller], [fuoco]) le voci trovate da [cerca].
/// Frecce per scorrere, Invio o Tab per prendere la voce evidenziata, Esc per chiudere l'elenco, clic per scegliere.
/// Con [chiuso] (sì/no, scelte, riferimenti) l'elenco si apre appena la casella è attiva, con tutte le voci, e scrivendo
/// evidenzia la prima; altrimenti si apre dal primo carattere e il testo libero resta valido.
typedef CercaVoci = FutureOr<List<String>> Function(String testo);

/// Senza accenti e maiuscole, per confrontare e cercare.
String pianoTesto(String s) {
  const da = 'àáâäèéêëìíîïòóôöùúûüç', a = 'aaaaeeeeiiiioooouuuuc';
  final b = StringBuffer();
  for (final c in s.trim().toLowerCase().split('')) {
    final i = da.indexOf(c);
    b.write(i < 0 ? c : a[i]);
  }
  return b.toString();
}

/// Le [voci] che contengono tutte le parole di [testo]: prima quelle che iniziano così. Senza doppioni.
List<String> filtraVoci(Iterable<String> voci, String testo) {
  final p = pianoTesto(testo), parole = p.split(RegExp(r'\s+')).where((x) => x.isNotEmpty).toList();
  final inizio = <String>{}, altre = <String>{};
  for (final v in voci) {
    if (v.isEmpty) continue;
    final x = pianoTesto(v);
    if (!parole.every(x.contains)) continue;
    (x.startsWith(p) ? inizio : altre).add(v);
  }
  return {...inizio, ...altre}.toList();
}

/// La voce di un elenco chiuso indicata da [testo]: uguale (senza badare a maiuscole e accenti) o l'unica che la contiene.
/// Null se non c'è o se ce n'è più di una.
String? voceIndicata(Iterable<String> voci, String testo) {
  if (voci.contains(testo)) return testo;
  final p = pianoTesto(testo);
  final uguali = {for (final v in voci) if (pianoTesto(v) == p) v};
  if (uguali.length == 1) return uguali.first;
  final trovate = filtraVoci(voci, testo);
  return trovate.length == 1 ? trovate.first : null;
}

class ConSuggerimenti extends StatefulWidget {
  const ConSuggerimenti({
    super.key,
    required this.controller,
    required this.fuoco,
    required this.cerca,
    required this.child,
    this.chiuso = false,
    this.subito = false,
    this.evidenzia = false,
    this.mostra,
    this.onScelta,
  });

  final TextEditingController controller;
  final FocusNode fuoco;
  final CercaVoci cerca;
  final bool chiuso;

  /// L'elenco si apre appena la casella è attiva, con tutte le voci, anche se il testo libero resta valido.
  final bool subito;

  /// Scrivendo si evidenzia la prima voce: Invio la prende (sempre, con [chiuso]).
  final bool evidenzia;

  /// Il testo di una voce nell'elenco, se non è la voce stessa.
  final String Function(String voce)? mostra;

  /// Dopo la scelta di una voce (già scritta nella casella).
  final ValueChanged<String>? onScelta;
  final Widget child;

  @override
  State<ConSuggerimenti> createState() => _ConSuggerimentiState();
}

class _ConSuggerimentiState extends State<ConSuggerimenti> {
  static const _altezza = 34.0, _massimo = 8;
  final _portale = OverlayPortalController();
  final _legame = LayerLink();
  final _scorri = ScrollController();
  late final String _iniziale;
  late String _testo;
  late final FocusOnKeyEventCallback? _tastiPrima;
  List<String> _voci = const [];
  int _scelta = -1;
  int _giro = 0;
  bool _scritto = false; // l'utente ha cambiato il testo: si filtra
  Timer? _attesa;

  @override
  void initState() {
    super.initState();
    _tastiPrima = widget.fuoco.onKeyEvent;
    _iniziale = _testo = widget.controller.text;
    widget.fuoco.onKeyEvent = _tasto;
    widget.fuoco.addListener(_suFuoco);
    widget.controller.addListener(_suTesto);
    if (widget.fuoco.hasFocus) _suFuoco();
  }

  @override
  void dispose() {
    _attesa?.cancel();
    widget.fuoco.removeListener(_suFuoco);
    widget.controller.removeListener(_suTesto);
    if (widget.fuoco.onKeyEvent == _tasto) widget.fuoco.onKeyEvent = _tastiPrima;
    _scorri.dispose();
    super.dispose();
  }

  void _suFuoco() {
    if (!widget.fuoco.hasFocus) return _chiudi();
    if (widget.chiuso || widget.subito) _cerca();
  }

  void _suTesto() {
    if (widget.controller.text == _testo) return; // solo il cursore
    _testo = widget.controller.text;
    if (!widget.fuoco.hasFocus) return;
    _scritto = _testo != _iniziale || _scritto;
    _attesa?.cancel();
    _attesa = Timer(const Duration(milliseconds: 120), _cerca);
  }

  Future<void> _cerca() async {
    final giro = ++_giro;
    final testo = _scritto ? _testo.trim() : '';
    if (!widget.chiuso && !widget.subito && testo.isEmpty) return _chiudi();
    List<String> voci;
    try {
      voci = await widget.cerca(testo);
    } catch (_) {
      voci = const []; // i suggerimenti sono un aiuto: senza, si scrive lo stesso
    }
    if (!mounted || giro != _giro || !widget.fuoco.hasFocus) return;
    if (voci.isEmpty || (voci.length == 1 && voci.first == _testo)) return _chiudi();
    setState(() {
      _voci = voci;
      _scelta = (widget.chiuso || widget.evidenzia) && testo.isNotEmpty ? 0 : -1;
    });
    // fuori dalla costruzione della pagina: la casella può attivarsi mentre la griglia si disegna
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted && giro == _giro && widget.fuoco.hasFocus) _portale.show();
    });
    WidgetsBinding.instance.ensureVisualUpdate();
  }

  void _chiudi() {
    _giro++;
    _attesa?.cancel();
    if (_portale.isShowing) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted && _portale.isShowing) _portale.hide();
      });
      WidgetsBinding.instance.ensureVisualUpdate();
    }
    _voci = const [];
    _scelta = -1;
  }

  void _prendi(String v) {
    _testo = v;
    widget.controller.value = TextEditingValue(text: v, selection: TextSelection.collapsed(offset: v.length));
    _chiudi();
    widget.onScelta?.call(v);
  }

  void _sposta(int di) {
    setState(() => _scelta = (_scelta + di).clamp(0, _voci.length - 1));
    if (!_scorri.hasClients) return;
    final su = _scelta * _altezza, giu = su + _altezza, vista = _scorri.position;
    if (su < vista.pixels) _scorri.jumpTo(su);
    if (giu > vista.pixels + vista.viewportDimension) _scorri.jumpTo(giu - vista.viewportDimension);
  }

  KeyEventResult _tasto(FocusNode nodo, KeyEvent e) {
    if (e is! KeyUpEvent && _voci.isNotEmpty) {
      final k = e.logicalKey;
      if (k == LogicalKeyboardKey.arrowDown || k == LogicalKeyboardKey.arrowUp) {
        _sposta(k == LogicalKeyboardKey.arrowDown ? 1 : -1);
        return KeyEventResult.handled;
      }
      if (k == LogicalKeyboardKey.escape) {
        setState(_chiudi);
        return KeyEventResult.handled;
      }
      // Invio e Tab prendono la voce e poi fanno il loro lavoro (salvare, passare alla casella dopo)
      if ((k == LogicalKeyboardKey.enter || k == LogicalKeyboardKey.numpadEnter || k == LogicalKeyboardKey.tab) && _scelta >= 0) {
        _prendi(_voci[_scelta]);
      }
    }
    return _tastiPrima?.call(nodo, e) ?? KeyEventResult.ignored;
  }

  Widget _elenco(BuildContext context) {
    final casella = this.context.findRenderObject();
    if (casella is! RenderBox || !casella.attached || _voci.isEmpty) return const SizedBox.shrink();
    final tema = Theme.of(this.context);
    final altezza = (_voci.length > _massimo ? _massimo + 0.5 : _voci.length) * _altezza + 2;
    final sotto = MediaQuery.sizeOf(this.context).height - casella.localToGlobal(Offset(0, casella.size.height)).dy;
    final sopra = sotto < altezza + 8 && casella.localToGlobal(Offset.zero).dy > altezza;
    final larghezza = casella.size.width < 260 ? 260.0 : casella.size.width;
    return Positioned(
      width: larghezza,
      height: altezza,
      child: CompositedTransformFollower(
        link: _legame,
        showWhenUnlinked: false,
        targetAnchor: sopra ? Alignment.topLeft : Alignment.bottomLeft,
        followerAnchor: sopra ? Alignment.bottomLeft : Alignment.topLeft,
        // stessa regione della casella: il clic su una voce non la fa uscire dalla scrittura
        child: TextFieldTapRegion(
          child: PointerInterceptor(
            child: Material(
              elevation: 6,
              color: tema.colorScheme.surface,
              shape: RoundedRectangleBorder(side: BorderSide(color: tema.colorScheme.outlineVariant), borderRadius: BorderRadius.circular(4)),
              clipBehavior: Clip.antiAlias,
              child: ListView.builder(
                controller: _scorri,
                padding: EdgeInsets.zero,
                itemExtent: _altezza,
                itemCount: _voci.length,
                itemBuilder: (_, i) => Semantics(
                  button: true,
                  selected: i == _scelta,
                  child: InkWell(
                    key: ValueKey('voce-${_voci[i]}'),
                    canRequestFocus: false,
                    onTap: () => _prendi(_voci[i]),
                    child: Container(
                      color: i == _scelta ? tema.colorScheme.primaryContainer : null,
                      alignment: Alignment.centerLeft,
                      padding: const EdgeInsets.symmetric(horizontal: 10),
                      child: Text(widget.mostra?.call(_voci[i]) ?? _voci[i], maxLines: 1, overflow: TextOverflow.ellipsis, style: tema.textTheme.bodyMedium),
                    ),
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) => CompositedTransformTarget(
        link: _legame,
        child: OverlayPortal(controller: _portale, overlayChildBuilder: _elenco, child: widget.child),
      );
}

/// Casella da attivare all'apertura di una scheda: quella della colonna su cui si è fatto doppio clic nell'elenco. Vale per
/// le caselle con la stessa [etichetta], una volta sola.
class CasellaAttiva extends InheritedWidget {
  const CasellaAttiva({super.key, required this.etichetta, required super.child});

  final String? etichetta;

  static String _nome(String s) => s.replaceAll(RegExp(r'[\s*⚙]+$'), '');

  static bool vale(BuildContext context, String etichetta) {
    final e = context.getInheritedWidgetOfExactType<CasellaAttiva>()?.etichetta;
    return e != null && _nome(e) == _nome(etichetta);
  }

  /// Da chiamare in initState di una casella: se è quella da attivare, le dà il fuoco e la porta in vista.
  static void attiva(State stato, String etichetta, FocusNode fuoco) {
    if (!vale(stato.context, etichetta)) return;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!stato.mounted) return;
      fuoco.requestFocus();
      Scrollable.ensureVisible(stato.context, alignment: 0.3);
    });
  }

  @override
  bool updateShouldNotify(CasellaAttiva vecchio) => false;
}

/// Un nodo del fuoco per i campi che non ne hanno uno proprio, attivato da [CasellaAttiva].
class ConFuoco extends StatefulWidget {
  const ConFuoco({super.key, required this.etichetta, required this.builder});

  final String etichetta;
  final Widget Function(BuildContext context, FocusNode fuoco) builder;

  @override
  State<ConFuoco> createState() => _ConFuocoState();
}

class _ConFuocoState extends State<ConFuoco> {
  final _fuoco = FocusNode();

  @override
  void initState() {
    super.initState();
    CasellaAttiva.attiva(this, widget.etichetta, _fuoco);
  }

  @override
  void dispose() {
    _fuoco.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => widget.builder(context, _fuoco);
}
