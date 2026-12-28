import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';

import '../permessi.dart' show voceCorrente;
import '../scarica_tabella.dart' show vociSoloAdmin;
import 'excel.dart';
import 'filtro_excel.dart';

/// I comandi di Excel per le tabelle di sola lettura ([DataTable]): si trascina per selezionare, Ctrl+C e il menu del tasto
/// destro copiano, ogni intestazione ordina e ha il suo filtro. Si mette intorno alla tabella com'è:
///
///     TabellaLettura(DataTable(columns: ..., rows: ...))
///
/// I testi si leggono dai widget delle celle ([testoDi]). Le ultime [fisse] righe (i totali) restano in fondo e non si
/// filtrano; predefinite: quelle che cominciano con «Totale».
class TabellaLettura extends StatefulWidget {
  const TabellaLettura(this.tabella, {super.key, this.fisse, this.filtri = true});

  final DataTable tabella;
  final int? fisse;

  /// Falso dove righe e colonne sono una griglia fissa (matrici).
  final bool filtri;

  @override
  State<TabellaLettura> createState() => _TabellaLetturaState();
}

/// Il testo di una cella, dai widget più comuni.
String testoDi(Widget? w) => switch (w) {
      Text() => w.data ?? w.textSpan?.toPlainText() ?? '',
      SelectableText() => w.data ?? w.textSpan?.toPlainText() ?? '',
      RichText() => w.text.toPlainText(),
      Icon() => w.semanticLabel ?? '',
      Chip() => testoDi(w.label),
      ActionChip() => testoDi(w.label),
      Tooltip() => switch (testoDi(w.child)) { '' => w.message ?? '', final t => t },
      Checkbox() => w.value == true ? 'Sì' : 'No',
      Container() => testoDi(w.child),
      ButtonStyleButton() => testoDi(w.child),
      SingleChildRenderObjectWidget() => testoDi(w.child),
      MultiChildRenderObjectWidget() => [for (final c in w.children) testoDi(c)].where((t) => t.isNotEmpty).join(' '),
      InkWell() => testoDi(w.child),
      ProxyWidget() => testoDi(w.child),
      _ => '',
    };

class _TabellaLetturaState extends State<TabellaLettura> {
  final _filtri = FiltriExcel();
  final _fuoco = FocusNode(debugLabel: 'tabella di lettura');
  final _chiave = GlobalKey();
  int? _ordine;
  bool _crescente = true;
  (int, int)? _attiva, _estremo, _premuta;
  bool _nelMenu = false;
  late final _foglio = _FoglioLettura(this);

  DataTable get _t => widget.tabella;
  late List<List<String>> _testi;
  late List<String> _titoli;
  late List<TipoFiltro> _tipi;
  late List<int> _righe; // indici delle righe a video

  @override
  void initState() {
    super.initState();
    _filtri.addListener(() => setState(_scegliRighe));
    _leggi();
  }

  @override
  void didUpdateWidget(TabellaLettura vecchio) {
    super.didUpdateWidget(vecchio);
    if (!identical(vecchio.tabella, widget.tabella)) _leggi();
  }

  @override
  void dispose() {
    _filtri.dispose();
    _fuoco.dispose();
    super.dispose();
  }

  void _leggi() {
    _titoli = [for (final c in _t.columns) testoDi(c.label)];
    _testi = [for (final r in _t.rows) [for (final c in r.cells) testoDi(c.child)]];
    _tipi = [
      for (final (i, c) in _t.columns.indexed)
        c.numeric ? TipoFiltro.numero : (_tutte(i, (t) => dataDaTesto(t) != null) ? TipoFiltro.data : TipoFiltro.testo),
    ];
    _scegliRighe();
    if ((_attiva?.$1 ?? 0) >= _righe.length || (_estremo?.$1 ?? 0) >= _righe.length) _attiva = _estremo = null;
  }

  bool _tutte(int colonna, bool Function(String) vale) {
    final piene = [for (final r in _testi) if (r[colonna].trim().isNotEmpty && r[colonna] != '—' && r[colonna] != '–') r[colonna]];
    return piene.isNotEmpty && piene.every(vale);
  }

  int get _fisse =>
      widget.fisse ?? _testi.reversed.takeWhile((r) => r.isNotEmpty && r.first.toLowerCase().startsWith('totale')).length;

  bool _passa(int r, {String? tranne}) => _filtri.passa((campo) => _testi[r][int.parse(campo)], tranne: tranne);

  void _scegliRighe() {
    final mobili = _testi.length - _fisse;
    _righe = [for (var r = 0; r < mobili; r++) if (_passa(r)) r];
    if (_ordine case final c?) {
      final posto = {for (final (i, r) in _righe.indexed) r: i};
      _righe.sort((a, b) {
        final x = confrontaCelle(_tipi[c], _testi[a][c], _testi[b][c]);
        return x == 0 ? posto[a]! - posto[b]! : (_crescente ? x : -x);
      });
    }
    _righe.addAll([for (var r = mobili; r < _testi.length; r++) r]);
  }

  void _ordina(int c, bool crescente) => setState(() {
        _ordine = c;
        _crescente = crescente;
        _scegliRighe();
      });

  // --- dalla posizione del mouse alla cella ---------------------------------------------------

  int get _primaColonna => _t.showCheckboxColumn && _t.rows.any((r) => r.onSelectChanged != null) ? 1 : 0;

  RenderTable? get _tabella {
    RenderTable? trovata;
    void cerca(RenderObject o) {
      if (trovata != null) return;
      o is RenderTable ? trovata = o : o.visitChildren(cerca);
    }

    final radice = _chiave.currentContext?.findRenderObject();
    if (radice != null) cerca(radice);
    return trovata;
  }

  (int, int)? _cellaAl(Offset globale, {bool vicina = false}) {
    final t = _tabella;
    if (t == null || _righe.isEmpty || t.rows < 2) return null;
    var p = t.globalToLocal(globale);
    if (!vicina && !t.size.contains(p)) return null;
    p = Offset(p.dx.clamp(0, t.size.width - 1), p.dy.clamp(0, t.size.height - 1));
    int? r;
    for (var i = 0; i < t.rows; i++) {
      final b = t.getRowBox(i);
      if (p.dy >= b.top && p.dy < b.bottom) r = i;
    }
    if (r == null) return null;
    if (r == 0) {
      if (!vicina) return null;
      r = 1;
    }
    var c = 0;
    for (final (i, b) in t.row(r).indexed) {
      if (p.dx >= (b.parentData! as BoxParentData).offset.dx) c = i;
    }
    return ((r - 1).clamp(0, _righe.length - 1), (c - _primaColonna).clamp(0, _t.columns.length - 1));
  }

  void _metti((int, int) a, [(int, int)? b]) => setState(() {
        _attiva = a;
        _estremo = b ?? a;
      });

  Future<void> _giu(PointerDownEvent e) async {
    _premuta = null;
    if (e.kind != PointerDeviceKind.mouse) return;
    final cella = _cellaAl(e.position);
    if (cella == null) return;
    _fuoco.requestFocus();
    if (e.buttons == kSecondaryButton) {
      if (!(_foglio.zona?.contiene(cella.$1, cella.$2) ?? false)) _metti(cella);
      _nelMenu = true; // il menu prende il fuoco, la selezione resta per i suoi comandi
      await menuExcel(context, e.position, _foglio);
      _nelMenu = false;
      if (mounted) _fuoco.requestFocus();
    } else if (e.buttons == kPrimaryButton) {
      if (HardwareKeyboard.instance.isShiftPressed && _attiva != null) return _metti(_attiva!, cella);
      _premuta = cella;
      _metti(cella);
    }
  }

  void _muovi(PointerMoveEvent e) {
    final da = _premuta, a = da == null ? null : _cellaAl(e.position, vicina: true);
    if (a != null && a != _estremo) _metti(da!, a);
  }

  KeyEventResult _tasto(FocusNode _, KeyEvent e) {
    if (e is KeyUpEvent) return KeyEventResult.ignored;
    final ctrl = HardwareKeyboard.instance.isControlPressed || HardwareKeyboard.instance.isMetaPressed;
    // solo i comandi che qui hanno senso: gli altri tasti restano al browser
    if (!ctrl || ![LogicalKeyboardKey.keyC, LogicalKeyboardKey.keyA].contains(e.logicalKey)) return KeyEventResult.ignored;
    return tastoExcel(e, ComandiExcel(context, _foglio)) ? KeyEventResult.handled : KeyEventResult.ignored;
  }

  Future<void> _apriFiltro(int c, Rect sotto) async {
    final mobili = _testi.length - _fisse;
    final scelta = await apriFiltro(context,
        sotto: sotto,
        titolo: _titoli[c],
        tipo: _tipi[c],
        attuale: _filtri.di('$c'),
        celle: [for (var r = 0; r < mobili; r++) if (_passa(r, tranne: '$c')) _testi[r][c]]);
    if (!mounted) return;
    switch (scelta) {
      case NuovoFiltro(:final filtro):
        _filtri.metti('$c', _tipi[c], filtro);
      case NuovoOrdine(:final crescente):
        _ordina(c, crescente);
      case null:
    }
  }

  @override
  Widget build(BuildContext context) {
    final t = _t;
    final conFiltri = widget.filtri && t.rows.length > 1;
    final tabella = DataTable(
      key: t.key,
      columns: [
        for (final (i, c) in t.columns.indexed)
          !conFiltri || _titoli[i].isEmpty
              ? c
              : DataColumn(
                  numeric: c.numeric,
                  tooltip: c.tooltip,
                  columnWidth: c.columnWidth,
                  headingRowAlignment: c.headingRowAlignment,
                  onSort: c.onSort ?? (_, _) => _ordina(i, _ordine == i ? !_crescente : true),
                  label: Row(mainAxisSize: MainAxisSize.min, children: [
                    c.label,
                    PulsanteFiltro(titolo: _titoli[i], filtrata: _filtri.filtrata('$i'), onApri: (r) => _apriFiltro(i, r)),
                  ]),
                ),
      ],
      rows: [for (final r in _righe) t.rows[r]],
      sortColumnIndex: _ordine ?? t.sortColumnIndex,
      sortAscending: _ordine == null ? t.sortAscending : _crescente,
      onSelectAll: t.onSelectAll,
      decoration: t.decoration,
      dataRowColor: t.dataRowColor,
      dataRowMinHeight: t.dataRowMinHeight,
      dataRowMaxHeight: t.dataRowMaxHeight,
      dataTextStyle: t.dataTextStyle,
      headingRowColor: t.headingRowColor,
      headingRowHeight: t.headingRowHeight,
      headingTextStyle: t.headingTextStyle,
      horizontalMargin: t.horizontalMargin,
      columnSpacing: t.columnSpacing,
      showCheckboxColumn: t.showCheckboxColumn,
      showBottomBorder: t.showBottomBorder,
      dividerThickness: t.dividerThickness,
      checkboxHorizontalMargin: t.checkboxHorizontalMargin,
      border: t.border,
      clipBehavior: t.clipBehavior,
    );
    return SenzaMenuBrowser(
      child: Focus(
        focusNode: _fuoco,
        skipTraversal: true,
        onKeyEvent: _tasto,
        onFocusChange: (dentro) {
          if (!dentro && mounted && !_nelMenu) setState(() => _attiva = _estremo = null);
        },
        child: Listener(
          onPointerDown: _giu,
          onPointerMove: _muovi,
          onPointerUp: (_) => _premuta = null,
          onPointerCancel: (_) => _premuta = null,
          child: CustomPaint(
            foregroundPainter: _attiva == null ? null : _Scelte(this, _foglio.zona!, Theme.of(context).colorScheme.primary),
            child: KeyedSubtree(key: _chiave, child: tabella),
          ),
        ),
      ),
    );
  }
}

class _Scelte extends CustomPainter {
  const _Scelte(this.s, this.zona, this.colore);

  final _TabellaLetturaState s;
  final Zona zona;
  final Color colore;

  @override
  void paint(Canvas canvas, Size size) {
    final t = s._tabella, radice = s._chiave.currentContext?.findRenderObject();
    if (t == null || radice == null || t.rows <= zona.r1 + 1) return;
    final righe = t.getRowBox(zona.r0 + 1).expandToInclude(t.getRowBox(zona.r1 + 1));
    final celle = t.row(zona.r0 + 1).toList();
    double x(int c) => (celle[c].parentData! as BoxParentData).offset.dx;
    final da = zona.c0 + s._primaColonna, a = zona.c1 + s._primaColonna;
    final r = Rect.fromLTRB(x(da), righe.top, a + 1 < celle.length ? x(a + 1) : t.size.width, righe.bottom)
        .shift(MatrixUtils.transformPoint(t.getTransformTo(radice), Offset.zero));
    if (zona.celle > 1) canvas.drawRect(r, Paint()..color = colore.withValues(alpha: 0.12));
    canvas.drawRect(
        r.deflate(0.75),
        Paint()
          ..style = PaintingStyle.stroke
          ..strokeWidth = 1.5
          ..color = colore);
  }

  @override
  bool shouldRepaint(_Scelte vecchio) => true;
}

class _FoglioLettura extends FoglioExcel {
  _FoglioLettura(this.s);

  final _TabellaLetturaState s;

  @override
  int get righe => s._righe.length;
  @override
  int get colonne => s._titoli.length;
  @override
  Zona? get zona => s._attiva == null || s._attiva!.$1 >= righe || s._estremo!.$1 >= righe ? null : Zona(s._attiva!, s._estremo!);
  @override
  void seleziona(Zona zona, {(int, int)? attiva}) => s._metti((zona.r0, zona.c0), (zona.r1, zona.c1));
  @override
  String titolo(int c) => s._titoli[c];
  @override
  String campo(int c) => '$c';
  @override
  TipoFiltro tipo(int c) => s._tipi[c];
  @override
  String testo(int r, int c) => s._testi[s._righe[r]][c];
  @override
  bool get modificabile => false;
  @override
  bool scrivibile(int r, int c) => false;
  @override
  Future<void> scrivi(Map<(int, int), String> celle) async {}
  @override
  VoidCallback? get annulla => null;
  @override
  VoidCallback? get ripristina => null;

  /// Le righe cliccabili aprono già da sole: qui la stessa cosa dal menu.
  ValueChanged<bool?>? get _apri => s._attiva == null || s._t.showCheckboxColumn ? null : s._t.rows[s._righe[s._attiva!.$1]].onSelectChanged;
  @override
  bool get conSchede => _apri != null;
  @override
  VoidCallback? get vaiAScheda => switch (_apri) { null => null, final apri => () => apri(true) };

  @override
  void ordina(int c, {required bool crescente}) => s._ordina(c, crescente);
  @override
  FiltriExcel get filtri => s._filtri;
  @override
  bool get soloUnaCella => copiaRidotta(s.context, persone: vociSoloAdmin.contains(voceCorrente(s.context)));
}
