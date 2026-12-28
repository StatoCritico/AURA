import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:trina_grid/trina_grid.dart';

import '../../api/api_client.dart';
import '../../stato/percorso.dart';
import '../../util/scelta_file.dart';
import '../comune/excel.dart';
import '../comune/filtro_excel.dart';
import '../comune/suggerimenti.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'api_patrimonio.dart';

/// Vista "Elenco": griglia tipo foglio di calcolo (trina_grid, licenza MIT) con tutte le colonne
/// della tabella, scorrimento orizzontale, prima colonna fissa, filtri per colonna, copia e incolla.
///
/// Si usa come Excel (28/12/2026): un clic attiva la cella e battendo si scrive al posto di quello che c'è; doppio clic o
/// F2 entrano nel testo; trascinando si seleziona una zona, il quadratino la continua. Copia, incolla, riempi, annulla,
/// ordina e filtra stanno nella barra ([BarraExcel]), nel menu del tasto destro ([menuExcel]) e sui tasti soliti.
/// Cambiando cella, con Invio, Tab o un clic fuori la modifica si salva da sola (PUT della riga; più righe insieme con
/// POST /blocco). Un valore rifiutato dal server torna com'era, con il motivo. «Elimina» compare con le righe spuntate.
/// «Nuovo», in basso a destra, aggiunge una riga: si salva appena ci sono i campi obbligatori. La scheda della riga si
/// apre con «Vai a scheda» ([onApri], con la casella della colonna), dopo aver salvato: mai con il doppio clic.
///
/// «Scarica» ([ScaricaTabella]) esporta il foglio (.xlsx/.ods/.csv) e lo reimporta con l'anteprima delle differenze.
///
/// Le celle sono testi (anche i numeri, scritti all'italiana): la conversione e i controlli li fa l'API. Sì/no, scelte e
/// riferimenti (ambito, comune, sede...) si scrivono con il completamento ([ConSuggerimenti]) e valgono solo le loro
/// voci; nei testi liberi AURA propone i nomi che conosce (GET /<tabella>/suggerimenti/<campo>).
class GrigliaPatrimonio extends StatefulWidget {
  const GrigliaPatrimonio(
      {super.key,
      required this.tabella,
      this.filtri = const {},
      this.onApri,
      this.valoriNuove = const {},
      this.onSelezione,
      this.ricerca = '',
      this.onRicerca,
      this.pulsanteScheda = true,
      this.nomeScheda = 'Vai a scheda'});

  final String tabella;

  /// Filtri della categoria superiore e della sottopagina (`f.<campo>`).
  final Map<String, String> filtri;

  /// Valori iniziali delle righe nuove (es. la sede scelta in alto per i padiglioni).
  final Map<String, String> valoriNuove;
  final void Function(int id, String? colonna)? onApri;

  /// Riga selezionata (casella della colonna ID, altrimenti la riga della cella attiva), o null:
  /// per «Vai a scheda», che la apre direttamente.
  final ValueChanged<int?>? onSelezione;

  /// Testo della casella «Cerca» all'apertura e chi lo conserva: la griglia si ricrea tornando
  /// dalla scheda singola all'elenco, e la ricerca resta.
  final String ricerca;
  final ValueChanged<String>? onRicerca;

  /// «Vai a scheda» nella barra: falso se la pagina ha già il suo.
  final bool pulsanteScheda;
  final String nomeScheda;

  @override
  State<GrigliaPatrimonio> createState() => _GrigliaPatrimonioState();
}

class _GrigliaPatrimonioState extends State<GrigliaPatrimonio> {
  late final ApiPatrimonio _ap = ApiPatrimonio(apiDi(context));
  late final _cerca = TextEditingController(text: widget.ricerca);
  List<ColonnaPatrimonio> _colonne = const [];
  List<Map<String, dynamic>> _righe = const [];
  Map<String, Map<String, String>> _etichette = const {};
  final Map<String, List<Voce>> _vociRif = {};
  TrinaGridStateManager? _sm;
  final Map<int, Map<String, dynamic>> _modifiche = {}; // da mandare: id → campi
  final List<TrinaRow> _nuove = []; // righe non ancora salvate: mancano campi obbligatori
  // un passo per volta che si scrive o si incolla: riga, campo, valore di prima e di dopo
  final List<_Passo> _storia = [], _rifai = [];
  final _filtri = FiltriExcel();
  final _selezione = ValueNotifier(0); // la barra dei comandi segue selezione e passi di «Annulla»
  final _scorso = ValueNotifier(0); // la griglia è scorsa: il quadratino si sposta con le celle
  final _area = GlobalKey();
  (int, int)? _premuta; // cella su cui è sceso il mouse
  Offset? _puntoPremuto;
  bool _trascina = false;
  Zona? _origine, _arrivo; // trascinamento del quadratino
  List<String>? _rifiutate; // incollando: i valori che non vanno, in un solo messaggio
  Future<void> _coda = Future.value(); // i salvataggi vanno uno dopo l'altro
  bool _inviaPresto = false;
  int _inCorso = 0;
  bool _ultimoErrore = false, _salvatoQualcosa = false;
  int _errori = 0; // per sapere se una modifica appena chiusa è andata bene
  late String _tabellaFiltri = widget.tabella; // i filtri restano ricaricando la stessa tabella
  late String _tabella = widget.tabella; // quella delle righe a video: le modifiche in sospeso sono sue
  int _versione = 0;
  bool _carico = true;
  String? _errore;

  int? _selezionata;

  void _segnalaSelezione() {
    final sm = _sm;
    final r = sm == null ? null : (sm.checkedRows.isNotEmpty ? sm.checkedRows.first : sm.currentRow);
    final id = r == null ? null : int.tryParse('${r.cells['id']?.value}');
    _selezione.value++;
    if (id == _selezionata) return;
    _selezionata = id;
    widget.onSelezione?.call(id);
  }

  @override
  void initState() {
    super.initState();
    _filtri.addListener(_applicaFiltri);
    _carica();
  }

  @override
  void didUpdateWidget(GrigliaPatrimonio vecchio) {
    super.didUpdateWidget(vecchio);
    if (vecchio.tabella != widget.tabella || !_stessiFiltri(vecchio.filtri, widget.filtri)) _carica();
  }

  static bool _stessiFiltri(Map<String, String> a, Map<String, String> b) =>
      a.length == b.length && a.entries.every((e) => b[e.key] == e.value);

  @override
  void dispose() {
    _cerca.dispose();
    _filtri.dispose();
    _selezione.dispose();
    _scorso.dispose();
    super.dispose();
  }

  Future<void> _carica() async {
    await _finisci();
    if (!mounted) return;
    _tabella = widget.tabella;
    setState(() {
      _carico = true;
      _errore = null;
    });
    try {
      final colonne = await _ap.colonne(widget.tabella);
      widget.onRicerca?.call(_cerca.text.trim());
      final dati = await _ap.tutte(widget.tabella, widget.filtri, q: _cerca.text.trim());
      for (final c in colonne.where((c) => c.tipo == 'rif')) {
        _vociRif[c.campo] = await _ap.vociRiferimento(c.rif!);
      }
      if (!mounted) return;
      setState(() {
        _colonne = colonne;
        _righe = dati.righe;
        _etichette = dati.etichette;
        _nuove.clear();
        _storia.clear();
        _rifai.clear();
        if (_tabellaFiltri != widget.tabella) {
          _tabellaFiltri = widget.tabella;
          _filtri.togli();
        }
        _versione++;
        _carico = false;
      });
      if (_selezionata != null) {
        _selezionata = null;
        widget.onSelezione?.call(null);
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          _errore = '$e';
          _carico = false;
        });
      }
    }
  }

  // --- celle, filtri e trascinamento ------------------------------------------------------

  /// Le colonne come a video, fissa compresa: gli indici di [Zona] e di TrinaGridCellPosition.
  List<TrinaColumn> _colonneVideo(TrinaGridStateManager sm) => [for (final i in sm.columnIndexesByShowFrozen) sm.refColumns[i]];

  /// La cella sotto il punto [globale]; fuori dalle celle null o, con [vicina], quella più vicina.
  (int, int)? _cellaAl(Offset globale, {bool vicina = false}) {
    final sm = _sm;
    if (sm == null || sm.refRows.isEmpty) return null;
    final griglia = _area.currentContext?.findRenderObject();
    if (griglia is! RenderBox) return null;
    final p = griglia.globalToLocal(globale);
    final y = p.dy - sm.rowsTopOffset - sm.gridBorderWidth;
    var r = ((y + _scorsoY(sm)) / sm.rowTotalHeight).floor();
    if (!vicina && (y < 0 || r >= sm.refRows.length)) return null;
    if (y < 0) r = (_scorsoY(sm) / sm.rowTotalHeight).floor() - 1;
    r = r.clamp(0, sm.refRows.length - 1);
    final colonne = _colonneVideo(sm);
    int? c;
    for (final (i, col) in colonne.indexed) {
      final x = _sinistra(sm, col);
      if (p.dx >= x && p.dx < x + col.width && !(!col.frozen.isStart && p.dx < sm.bodyLeftOffset)) {
        c = i;
        break;
      }
    }
    if (c == null && vicina) c = p.dx < sm.bodyLeftOffset ? 0 : colonne.length - 1;
    return c == null ? null : (r, c);
  }

  static double _scorsoX(TrinaGridStateManager sm) => sm.scroll.bodyRowsHorizontal?.hasClients ?? false ? sm.scroll.bodyRowsHorizontal!.offset : 0;
  static double _scorsoY(TrinaGridStateManager sm) => sm.scroll.bodyRowsVertical?.hasClients ?? false ? sm.scroll.bodyRowsVertical!.offset : 0;

  double _sinistra(TrinaGridStateManager sm, TrinaColumn col) => sm.showFrozenColumn && col.frozen.isStart
      ? col.startPosition
      : sm.bodyLeftOffset + col.startPosition - _scorsoX(sm);

  void _applicaFiltri() {
    final sm = _sm;
    if (sm == null) return;
    _confermaCella();
    if (sm.isEditing) sm.setEditing(false);
    sm.setFilter(_filtri.attivi ? (r) => _nuove.contains(r) || _filtri.passa((campo) => '${r.cells[campo]?.value ?? ''}') : null);
    _segnalaSelezione();
    if (mounted) setState(() {});
  }

  Future<void> _apriFiltro(ColonnaPatrimonio c, Rect sotto) async {
    final sm = _sm;
    if (sm == null) return;
    _confermaCella();
    final scelta = await apriFiltro(context,
        sotto: sotto,
        titolo: c.etichetta,
        tipo: _tipo(c),
        attuale: _filtri.di(c.campo),
        celle: [
          for (final r in sm.refRows.originalList)
            if (_filtri.passa((campo) => '${r.cells[campo]?.value ?? ''}', tranne: c.campo)) '${r.cells[c.campo]?.value ?? ''}',
        ]);
    if (!mounted) return;
    switch (scelta) {
      case NuovoFiltro(:final filtro):
        _filtri.metti(c.campo, _tipo(c), filtro);
      case NuovoOrdine(:final crescente):
        _ordina(sm.refColumns.firstWhere((x) => x.field == c.campo), crescente);
      case null:
    }
  }

  void _ordina(TrinaColumn c, bool crescente) => crescente ? _sm?.sortAscending(c) : _sm?.sortDescending(c);

  static TipoFiltro _tipo(ColonnaPatrimonio c) => switch (c.tipo) {
        'numero' || 'intero' => TipoFiltro.numero,
        'data' || 'data_ora' => TipoFiltro.data,
        _ => TipoFiltro.testo,
      };

  /// Trascinare con il mouse seleziona; con il dito si scorre, come sempre.
  void _giu(PointerDownEvent e) {
    _premuta = null;
    if (e.kind != PointerDeviceKind.mouse || e.buttons != kPrimaryButton) return;
    final sm = _sm, cella = _cellaAl(e.position);
    if (sm == null || cella == null || HardwareKeyboard.instance.isShiftPressed) return;
    if (sm.isEditing && sm.currentCellPosition?.rowIdx == cella.$1 && sm.currentCellPosition?.columnIdx == cella.$2) return; // si seleziona il testo
    _premuta = cella;
    _puntoPremuto = e.position;
  }

  void _muovi(PointerMoveEvent e) {
    final sm = _sm, da = _premuta;
    if (sm == null || da == null) return;
    final a = _cellaAl(e.position, vicina: true);
    if (a == null || (!_trascina && (a == da || (e.position - _puntoPremuto!).distance < 4))) return;
    if (!_trascina) {
      _trascina = true;
      _confermaCella();
      if (sm.isEditing) sm.setEditing(false);
      sm.setKeepFocus(true);
    }
    _foglio.seleziona(Zona(da, a), attiva: da);
    sm.eventManager!.addEvent(TrinaGridScrollUpdateEvent(offset: e.position)); // scorre arrivando ai bordi
  }

  void _su([PointerEvent? _]) {
    if (_trascina && _sm != null) TrinaGridScrollUpdateEvent.stopScroll(_sm!, TrinaGridScrollUpdateDirection.all);
    _premuta = null;
    _trascina = false;
  }

  void _riempiVerso(Offset p) {
    final a = _cellaAl(p, vicina: true);
    final da = _origine ??= _foglio.zona;
    if (a == null || da == null) return;
    _arrivo = zonaTrascinata(da, a);
    _foglio.seleziona(_arrivo!);
    _sm!.eventManager!.addEvent(TrinaGridScrollUpdateEvent(offset: p));
  }

  Future<void> _riempiFine() async {
    final da = _origine, a = _arrivo;
    _origine = _arrivo = null;
    if (_sm != null) TrinaGridScrollUpdateEvent.stopScroll(_sm!, TrinaGridScrollUpdateDirection.all);
    if (da != null && a != null) await ComandiExcel(context, _foglio).trascina(da, a);
  }

  /// Il quadratino sull'angolo della selezione, se l'angolo è in vista.
  Widget _quadratino(TrinaGridStateManager sm) => LayoutBuilder(
        builder: (context, spazio) => ListenableBuilder(
          listenable: Listenable.merge([sm, _selezione, _scorso]),
          builder: (context, _) {
            final z = _foglio.zona, colonne = _colonneVideo(sm);
            if (z == null || sm.isEditing || z.c1 >= colonne.length) return const SizedBox.shrink();
            final col = colonne[z.c1], alto = sm.rowsTopOffset + sm.gridBorderWidth;
            final x = _sinistra(sm, col) + col.width, y = alto + (z.r1 + 1) * sm.rowTotalHeight - _scorsoY(sm);
            final fissa = sm.showFrozenColumn && col.frozen.isStart;
            if (y < alto + 6 || y > spazio.maxHeight - 12 || x > spazio.maxWidth - 12 || (!fissa && x < sm.bodyLeftOffset + 6)) return const SizedBox.shrink();
            const l = QuadratinoRiempi.lato;
            return Stack(children: [
              Positioned(left: x - l / 2 - 1, top: y - l / 2 - 1, child: QuadratinoRiempi(onTrascina: _riempiVerso, onFine: _riempiFine)),
            ]);
          },
        ),
      );

  Future<void> _menu(TrinaGridOnRowSecondaryTapEvent e) async {
    final sm = _sm, cella = _cellaAl(e.offset);
    if (sm == null || cella == null) return;
    _confermaCella();
    if (sm.isEditing) sm.setEditing(false);
    sm.setKeepFocus(true);
    if (!(_foglio.zona?.contiene(cella.$1, cella.$2) ?? false)) _foglio.seleziona(Zona(cella, cella));
    await menuExcel(context, e.offset, _foglio);
  }

  late final _foglio = _FoglioGriglia(this);

  /// La scheda si apre a modifiche salvate.
  Future<void> _apriScheda(int id, [String? colonna]) async {
    if (widget.onApri == null) return;
    if (!await _finisci() || !mounted) return;
    if (_nuove.isNotEmpty &&
        !await conferma(context, 'Riga nuova da completare', 'Mancano ancora: ${_mancanti(_nuove.first).join(', ')}. Se apri un\'altra scheda la riga nuova si perde.')) {
      return;
    }
    widget.onApri!(id, colonna);
  }

  /// Chiude la scrittura in corso e aspetta i salvataggi. Falso se l'ultimo non è riuscito.
  Future<bool> _finisci() async {
    final prima = _errori;
    _confermaCella();
    _invia();
    await _coda;
    return _errori == prima;
  }

  /// Quello che si sta scrivendo diventa il valore della cella, come cambiando cella.
  void _confermaCella() {
    final s = _scritta;
    if (s == null || !s.mounted) return;
    final testo = s.widget.testo.text;
    if (testo != '${s.widget.cella.value}') _sm?.changeCellValue(s.widget.cella, testo);
  }

  _InScritturaState? _scritta; // la casella aperta, con la SUA cella: quella attiva della griglia cambia prima

  // --- valori: dal JSON alla cella e ritorno ---------------------------------------------

  String _cella(ColonnaPatrimonio c, Object? v) {
    if (v == null) return '';
    switch (c.tipo) {
      case 'booleano':
        return v == true ? 'sì' : 'no';
      case 'rif':
        final id = v.toString();
        return _etichette[c.campo]?[id] ??
            _vociRif[c.campo]?.where((x) => '${x.id}' == id).map((x) => x.etichetta).lastOrNull ?? // l'ultima: le voci ripetute in cima (★) vengono prima
            id;
      case 'numero':
        return v is num ? v.toString().replaceAll('.', ',') : v.toString();
      case 'json':
        return jsonEncode(v);
      default:
        return v.toString();
    }
  }

  Object? _valore(ColonnaPatrimonio c, Object? cella) {
    final s = (cella ?? '').toString().trim();
    if (s.isEmpty) return null;
    switch (c.tipo) {
      case 'booleano':
        return s == 'sì';
      case 'rif':
        final voce = _vociRif[c.campo]?.where((x) => x.etichetta == s).firstOrNull;
        if (voce != null) return voce.id;
        final dalleEtichette = _etichette[c.campo]?.entries.where((e) => e.value == s).firstOrNull;
        return dalleEtichette != null ? int.tryParse(dalleEtichette.key) : int.tryParse(s);
      default:
        return s;
    }
  }

  TrinaColumn _colonna(ColonnaPatrimonio c) {
    final fissa = c.solaLettura || soloConsultazione(context); // AURA: scheda «Mostra» del gruppo
    final larghezza = switch (c.tipo) {
      _ when c.campo == 'id' => 90.0,
      'testo_lungo' || 'json' => 260.0,
      'testo' || 'rif' => 190.0,
      _ => 150.0,
    };
    return TrinaColumn(
      title: c.obbligatoria ? '${c.etichetta} *' : (c.sistema ? '${c.etichetta} ⚙' : c.etichetta),
      field: c.campo,
      type: _TipoCella(_tipo(c)),
      readOnly: fissa,
      enableFilterMenuItem: false, // il filtro è quello nell'intestazione
      titleRenderer: c.campo == 'id' ? null : (t) => _titolo(c, t),
      editCellRenderer: fissa ? null : (campo, cella, testo, fuoco, _) => _InScrittura(
            key: ObjectKey(testo),
            cella: cella,
            testo: testo,
            fuoco: fuoco,
            elenco: _ammesse(c) != null,
            onAperta: (s) => _scritta = s,
            onChiusa: (s) {
              if (identical(_scritta, s)) _scritta = null;
            },
            onFuori: _confermaCella, // un clic fuori dalle celle (spazio vuoto, menu) salva come passare a un'altra
            child: _scrittura(c, campo, cella, testo, fuoco),
          ),
      width: larghezza,
      frozen: c.campo == 'id' ? TrinaColumnFrozen.start : TrinaColumnFrozen.none,
      enableRowChecked: c.campo == 'id',
      textAlign: (c.tipo == 'numero' || c.tipo == 'intero') ? TrinaColumnTextAlign.right : TrinaColumnTextAlign.left,
    );
  }

  /// L'intestazione: titolo (un clic ordina, trascinando si sposta), pulsante del filtro, bordo per allargare.
  Widget _titolo(ColonnaPatrimonio c, TrinaColumnTitleRendererContext t) {
    final stile = t.stateManager.style;
    return Container(
      width: t.column.width,
      height: t.height,
      padding: const EdgeInsets.only(left: 8),
      decoration: BoxDecoration(border: Border(right: BorderSide(color: stile.borderColor))),
      child: ListenableBuilder(
        listenable: _filtri,
        builder: (context, _) => Row(children: [
          Expanded(
            child: Tooltip(
              message: c.aiuto ?? '',
              waitDuration: const Duration(milliseconds: 600),
              child: Text(t.column.title, maxLines: 2, overflow: TextOverflow.ellipsis, style: stile.columnTextStyle.copyWith(fontSize: 13, height: 1.15)),
            ),
          ),
          if (_filtri.visibili) PulsanteFiltro(titolo: c.etichetta, filtrata: _filtri.filtrata(c.campo), onApri: (r) => _apriFiltro(c, r)),
          SizedBox(width: 26, child: OverflowBox(maxWidth: 40, child: t.contextMenuIcon)),
        ]),
      ),
    );
  }

  TrinaRow _riga(Map<String, dynamic> r) => TrinaRow(cells: {
        for (final c in _colonne) c.campo: TrinaCell(value: _cella(c, r[c.campo])),
      });

  /// Le voci ammesse nelle colonne con elenco; null per i testi liberi.
  List<String>? _ammesse(ColonnaPatrimonio c) => switch (c.tipo) {
        'booleano' => const ['sì', 'no'],
        'scelta' => c.opzioni,
        'rif' => [...?_vociRif[c.campo]?.map((v) => v.etichetta)],
        _ => null,
      };

  Widget _scrittura(ColonnaPatrimonio c, Widget campo, TrinaCell cella, TextEditingController testo, FocusNode fuoco) {
    final ammesse = _ammesse(c);
    if (ammesse == null && c.tipo != 'testo') {
      if (c.tipo != 'testo_lungo') return campo;
      // su più righe: la casella della griglia, di una riga sola, toglierebbe gli a capo già scritti
      return TextField(
        controller: testo,
        focusNode: fuoco,
        maxLines: null,
        expands: true,
        textAlignVertical: TextAlignVertical.center,
        style: const TextStyle(fontSize: 14),
        decoration: const InputDecoration(border: InputBorder.none, contentPadding: EdgeInsets.zero, isDense: true),
      );
    }
    return ConSuggerimenti(
      key: ObjectKey(testo),
      controller: testo,
      fuoco: fuoco,
      chiuso: ammesse != null,
      subito: c.elenco != null,
      evidenzia: c.elenco == 'utenti',
      mostra: _ap.nomeSuggerito,
      cerca: (q) async {
        if (ammesse == null) return _ap.suggerimenti(_tabella, c.campo, q);
        // gli elenchi molto lunghi arrivano a pezzi: quello che manca si cerca sul server
        if (c.tipo == 'rif' && q.isNotEmpty && ammesse.length >= 500) {
          final altre = await _ap.voci(c.rif!, q: q, limite: 50);
          final note = {for (final v in _vociRif[c.campo]!) v.id};
          _vociRif[c.campo]!.addAll(altre.where((v) => !note.contains(v.id)));
        }
        return filtraVoci(_ammesse(c)!, q);
      },
      onScelta: (v) => _sm?.changeCellValue(cella, v),
      child: campo,
    );
  }

  void _rimetti(TrinaRow r, String campo, String valore) {
    if (!mounted) return; // pagina cambiata mentre si salvava
    if (_scritta case final s? when s.mounted && identical(s.widget.cella, r.cells[campo])) s.widget.testo.text = valore;
    _sm?.changeCellValue(r.cells[campo]!, valore, callOnChangedEvent: false, force: true);
  }

  void _cambiata(TrinaGridOnChangedEvent e) {
    final c = _colonne.where((x) => x.campo == e.column.field).firstOrNull;
    if (c == null) return;
    final testo = '${e.value ?? ''}'.trim(), ammesse = _ammesse(c);
    if (ammesse != null && testo.isNotEmpty) {
      final voce = voceIndicata(ammesse, testo);
      if (voce == null) {
        _errori++;
        final molte = _rifiutate;
        molte?.add('${c.etichetta} «$testo»');
        _dopo(() {
          _rimetti(e.row, c.campo, '${e.oldValue ?? ''}');
          if (mounted && molte == null) mostraErrore(context, '${c.etichetta}: «$testo» non è fra le voci. Scegli una voce dell\'elenco.');
        });
        return;
      }
      if (voce != e.value) _dopo(() => _rimetti(e.row, c.campo, voce));
      e.cell.value = voce;
    }
    if (_nuove.contains(e.row)) {
      _dopo(() => _provaNuova(e.row));
      return;
    }
    final id = int.tryParse('${e.row.cells['id']?.value}');
    if (id == null) return;
    _modifiche.putIfAbsent(id, () => {})[c.campo] = _valore(c, e.cell.value);
    // tutte le celle incollate insieme partono con un solo invio
    if (_inviaPresto) return;
    _inviaPresto = true;
    _dopo(() {
      _inviaPresto = false;
      _invia();
    });
  }

  /// La griglia avvisa anche mentre smonta la cella: niente setState lì dentro.
  void _dopo(VoidCallback f) => Timer.run(f);

  Map<String, dynamic>? _dati(int id) => _righe.where((r) => r['id'] == id).firstOrNull;

  /// Manda le modifiche raccolte, dopo quelle già in viaggio: sono un passo di «Annulla».
  void _invia() {
    if (_modifiche.isEmpty) return;
    final parte = {for (final e in _modifiche.entries) e.key: e.value};
    _modifiche.clear();
    _inFila(() async {
      final passo = await _manda(parte);
      if (passo.isEmpty) return;
      _rifai.clear();
      _storia.add(passo);
      if (_storia.length > 100) _storia.removeAt(0);
    });
  }

  /// Scrive le righe e restituisce che cosa è cambiato davvero.
  Future<_Passo> _manda(Map<int, Map<String, dynamic>> parte) async {
    final passo = <_Cambio>[];
    if (parte.length > 1) {
      try {
        await _ap.blocco(_tabella, modifiche: [for (final e in parte.entries) {'id': e.key, 'campi': e.value}]);
        for (final e in parte.entries) {
          passo.addAll(_cambi(e.key, e.value));
          _dati(e.key)?.addAll(e.value);
          if (mounted) _riallinea(e.key);
        }
        return passo;
      } on ApiException {
        // una riga non va: si prova una per una, così le altre si salvano
      }
    }
    for (final e in parte.entries) {
      passo.addAll(await _salvaRiga(e.key, e.value));
    }
    return passo;
  }

  void _inFila(Future<void> Function() lavoro) {
    _inCorso++;
    _ultimoErrore = false;
    if (mounted) setState(() {});
    _coda = _coda.then((_) => lavoro()).catchError((Object e) {
      _ultimoErrore = true;
      _errori++;
      if (mounted) mostraErrore(context, e);
    }).whenComplete(() {
      _inCorso--;
      _salvatoQualcosa = true;
      if (mounted) _selezione.value++;
      if (mounted) setState(() {});
    });
  }

  List<_Cambio> _cambi(int id, Map<String, dynamic> campi) {
    final prima = _dati(id);
    return [if (prima != null) for (final e in campi.entries) (id, e.key, prima[e.key], e.value)];
  }

  TrinaRow? _rigaDi(int id) => _sm?.refRows.originalList.where((r) => '${r.cells['id']?.value}' == '$id').firstOrNull;

  Future<List<_Cambio>> _salvaRiga(int id, Map<String, dynamic> campi) async {
    var cambi = <_Cambio>[];
    try {
      final nuova = await _ap.modifica(_tabella, id, campi);
      cambi = _cambi(id, campi);
      _dati(id)?.addAll({...campi, ...nuova});
    } catch (e) {
      _ultimoErrore = true;
      _errori++;
      if (!mounted) return cambi;
      final scritti = [
        for (final c in _colonne)
          if (campi.containsKey(c.campo)) '${c.etichetta} «${_cella(c, campi[c.campo])}»',
      ];
      mostraErrore(context, 'Non salvato, torna il valore di prima. $e (${scritti.join(', ')})');
    }
    if (mounted) _riallinea(id);
    return cambi;
  }

  /// Le celle della riga come sul server: valori calcolati compresi, tranne quello che si sta scrivendo.
  void _riallinea(int id) {
    final r = _rigaDi(id), dati = _dati(id), sm = _sm;
    if (r == null || dati == null || sm == null) return;
    for (final c in _colonne) {
      final cella = r.cells[c.campo], v = _cella(c, dati[c.campo]);
      if (cella == null || '${cella.value}' == v || (_modifiche[id]?.containsKey(c.campo) ?? false)) continue;
      if (sm.isEditing && sm.isCurrentCell(cella) && sm.textEditingController?.text != '${cella.value}') continue;
      _rimetti(r, c.campo, v);
    }
  }

  /// Riporta l'ultimo passo di [da] e lo mette in [verso], per tornare indietro.
  void _torna(List<_Passo> da, List<_Passo> verso, {required bool indietro}) {
    if (da.isEmpty) return;
    final passo = da.removeLast();
    final righe = <int, Map<String, dynamic>>{};
    for (final (id, campo, prima, dopo) in passo) {
      (righe[id] ??= {})[campo] = indietro ? prima : dopo;
    }
    _inFila(() async {
      await _manda(righe);
      verso.add(passo);
    });
  }

  void _annulla() => _torna(_storia, _rifai, indietro: true);
  void _ripristina() => _torna(_rifai, _storia, indietro: false);

  // --- righe nuove ---------------------------------------------------------------------------

  List<String> _mancanti(TrinaRow r) => [
        for (final c in _colonne)
          if (c.obbligatoria && !c.solaLettura && '${r.cells[c.campo]?.value ?? ''}'.trim().isEmpty) c.etichetta,
      ];

  void _aggiungi() {
    final sm = _sm;
    if (sm == null) return;
    _confermaCella();
    final r = TrinaRow(cells: {
      for (final c in _colonne) c.campo: TrinaCell(value: widget.valoriNuove[c.campo] ?? ''),
    });
    sm.appendRows([r]);
    setState(() => _nuove.add(r));
    // subito in scrittura nella prima casella da riempire
    final prima = _colonne.where((c) => !c.solaLettura && '${r.cells[c.campo]!.value}'.isEmpty);
    final campo = (prima.where((c) => c.obbligatoria).firstOrNull ?? prima.firstOrNull)?.campo;
    final i = sm.refRows.indexOf(r);
    if (campo == null || i < 0) return;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      sm.setKeepFocus(true);
      sm.setCurrentCell(r.cells[campo], i);
      sm.moveScrollByRow(TrinaMoveDirection.down, i - 1);
      sm.moveScrollByColumn(TrinaMoveDirection.right, sm.columnIndex(r.cells[campo]!.column));
      sm.setEditing(true);
    });
  }

  /// La riga nuova si crea appena ha i campi obbligatori; da lì in poi è una riga come le altre.
  void _provaNuova(TrinaRow r) {
    if (!mounted || !_nuove.contains(r)) return;
    if (_mancanti(r).isNotEmpty) return setState(() {});
    _nuove.remove(r); // una sola creazione anche scrivendo in fretta
    final valori = <String, dynamic>{
      for (final c in _colonne)
        if (!c.solaLettura && '${r.cells[c.campo]?.value ?? ''}'.trim().isNotEmpty) c.campo: _valore(c, r.cells[c.campo]?.value),
    };
    _inFila(() async {
      try {
        final nuova = await _ap.crea(_tabella, valori);
        final id = nuova['id'] as int;
        _righe = [..._righe, {...valori, ...nuova}];
        if (!mounted) return;
        // scritto mentre la riga si salvava
        final dopo = <String, dynamic>{
          for (final c in _colonne)
            if (!c.solaLettura && _valore(c, r.cells[c.campo]?.value) != valori[c.campo]) c.campo: _valore(c, r.cells[c.campo]?.value),
        };
        _rimetti(r, 'id', '$id');
        if (dopo.isNotEmpty) await _salvaRiga(id, dopo);
        if (mounted) _riallinea(id);
      } catch (e) {
        _ultimoErrore = true;
        _errori++;
        if (!mounted) return;
        _nuove.add(r); // resta da completare: si riprova alla prossima modifica
        mostraErrore(context, 'Riga nuova non ancora salvata: $e');
      }
    });
  }

  // --- eliminazione ----------------------------------------------------------------------------

  Future<void> _elimina(List<TrinaRow> scelte) async {
    final sm = _sm;
    if (sm == null || scelte.isEmpty) return;
    if (!await conferma(context, 'Eliminare ${scelte.length == 1 ? 'la riga scelta' : '${scelte.length} righe'}?',
        'Le righe del patrimonio (in archivio) non si cancellano mai: si chiude la loro validità (Valido al = oggi) e non '
            'compaiono più negli elenchi. Le altre tabelle le cancellano.')) {
      return;
    }
    if (!await _finisci() || !mounted) return;
    final ids = [for (final r in scelte) ?int.tryParse('${r.cells['id']?.value}')];
    _inFila(() async {
      if (ids.isNotEmpty) await _ap.blocco(_tabella, elimina: ids);
      _righe = [for (final r in _righe) if (!ids.contains(r['id'])) r];
      for (final passi in [_storia, _rifai]) {
        for (final p in passi) {
          p.removeWhere((x) => ids.contains(x.$1));
        }
        passi.removeWhere((p) => p.isEmpty);
      }
      _nuove.removeWhere(scelte.contains);
      if (!mounted) return;
      sm.removeRows(scelte);
      _segnalaSelezione();
    });
  }

  Future<void> _reimporta() async {
    final file = await scegliFile(['ods', 'xlsx', 'csv']);
    if (file == null || !mounted) return;
    try {
      final anteprima = await _ap.importa(widget.tabella, file.name, file.bytes, conferma: false);
      if (!mounted) return;
      final applica = await showDialog<bool>(context: context, builder: (c) => _AnteprimaImport(anteprima));
      if (applica != true || !mounted) return;
      final esito = await _ap.importa(widget.tabella, file.name, file.bytes, conferma: true);
      if (!mounted) return;
      mostraMessaggio(context, esito['applicata'] == true ? 'Importazione applicata' : 'Importazione non applicata: ci sono errori');
      await _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) {
    final solaLettura = soloConsultazione(context);
    final barra = Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
      SizedBox(
        width: 220,
        child: TextField(
          controller: _cerca,
          decoration: const InputDecoration(prefixIcon: Icon(Icons.search, size: 20), hintText: 'Cerca', isDense: true),
          onSubmitted: (_) => _carica(),
        ),
      ),
      IconButton(tooltip: 'Ricarica', onPressed: _carico ? null : _carica, icon: const Icon(Icons.refresh)),
      if (_sm case final sm?)
        BarraExcel(foglio: () => _foglio, ascolta: Listenable.merge([sm, _filtri, _selezione]), conScheda: widget.pulsanteScheda),
      if ((_sm?.checkedRows.isNotEmpty ?? false) && !solaLettura)
        OutlinedButton.icon(
          key: const ValueKey('elimina-righe'),
          onPressed: () => _elimina(_sm!.checkedRows.toList()),
          icon: const IconaElimina(),
          label: Text('Elimina (${_sm!.checkedRows.length})'),
        ),
      if (_filtri.attivi && _sm != null)
        // con i filtri nelle intestazioni si scarica quello che si vede
        ScaricaTabella(
          titolo: 'patrimonio_${widget.tabella}_filtrata',
          intestazioni: [for (final c in _colonne) c.etichetta],
          righe: () => [
            for (final r in _sm!.refRows) [for (final c in _colonne) _perFoglio(c, '${r.cells[c.campo]?.value ?? ''}')],
          ],
        )
      else ScaricaTabella.server(
        titolo: 'patrimonio_${widget.tabella}',
        percorso: '$percorsoPatrimonio/${widget.tabella}/esporta',
        query: () => ApiPatrimonio.query(widget.filtri, q: _cerca.text.trim()),
        altreVoci: [if (!solaLettura) ('importa', 'Reimporta il foglio modificato…')],
        suAltra: (_) => _reimporta(),
      ),
      Text(_filtri.attivi && _sm != null ? '${_sm!.refRows.length} di ${_righe.length} righe' : '${_righe.length} righe',
          style: Theme.of(context).textTheme.bodySmall),
    ]);
    Widget corpo;
    if (_carico && _colonne.isEmpty) {
      corpo = const Center(child: CircularProgressIndicator(semanticsLabel: 'Caricamento in corso'));
    } else if (_errore != null) {
      corpo = Center(
        child: SingleChildScrollView(
          child: Column(mainAxisSize: MainAxisSize.min, children: [
            Text(_errore!, textAlign: TextAlign.center),
            TextButton.icon(onPressed: _carica, icon: const Icon(Icons.refresh), label: const Text('Riprova')),
          ]),
        ),
      );
    } else {
      corpo = SenzaMenuBrowser(child: Stack(key: _area, fit: StackFit.expand, children: [
        Listener(
        onPointerDown: _giu,
        onPointerMove: _muovi,
        onPointerUp: _su,
        onPointerCancel: _su,
        child: TrinaGrid(
          key: ValueKey(_versione),
          columns: [for (final c in _colonne) _colonna(c)],
          rows: [for (final r in _righe) _riga(r)],
          onLoaded: (TrinaGridOnLoadedEvent e) {
            _sm = e.stateManager;
            for (final g in [_sm!.scroll.vertical, _sm!.scroll.horizontal]) {
              g?.addOffsetChangedListener(() {
                if (mounted) _scorso.value++;
              });
            }
            if (_filtri.attivi) _applicaFiltri();
            WidgetsBinding.instance.addPostFrameCallback((_) {
              if (mounted) setState(() {});
            });
          },
          onChanged: _cambiata,
          onRowSecondaryTap: _menu,
          onRowChecked: (_) {
            _segnalaSelezione();
            setState(() {}); // «Elimina» compare con le righe spuntate
          },
          onActiveCellChanged: (_) => _segnalaSelezione(),
          // barre di scorrimento sempre visibili (richiesta dell'utente del 30/11/2026)
          configuration: TrinaGridConfiguration(
            shortcut: _Tasti(this),
            localeText: const TrinaGridLocaleText(
              unfreezeColumn: 'Sblocca la colonna',
              freezeColumnToStart: 'Blocca a sinistra',
              freezeColumnToEnd: 'Blocca a destra',
              autoFitColumn: 'Adatta la larghezza',
              hideColumn: 'Nascondi la colonna',
              setColumns: 'Scegli le colonne',
            ),
            scrollbar: const TrinaGridScrollbarConfig(isAlwaysShown: true, showTrack: true, thickness: 10),
          ),
          noRowsWidget: Center(child: Text(_filtri.attivi ? 'Nessuna riga con questi filtri' : 'Nessuna riga')),
        )),
        if (_sm case final sm? when !solaLettura && !_conDito) _quadratino(sm),
      ]));
    }
    // barra compatta (testo e campi come nella riga in alto), la griglia in tutto lo spazio rimasto
    return Padding(
      padding: const EdgeInsets.fromLTRB(8, 4, 8, 4),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Theme(data: BarraSecondaria.temaCompatto(Theme.of(context)), child: barra),
        const SizedBox(height: 4),
        Expanded(child: corpo),
        const SizedBox(height: 4),
        Row(children: [
          Expanded(child: _stato(context)),
          AzioneModifica(
            child: FilledButton.icon(
              key: const ValueKey('nuova-riga'),
              onPressed: _sm == null || _errore != null ? null : _aggiungi,
              icon: const Icon(Icons.add),
              label: const Text('Nuovo'),
            ),
          ),
        ]),
      ]),
    );
  }

  static bool get _conDito => defaultTargetPlatform == TargetPlatform.android || defaultTargetPlatform == TargetPlatform.iOS;

  static Object? _perFoglio(ColonnaPatrimonio c, String t) =>
      c.tipo == 'numero' || c.tipo == 'intero' ? (numeroDaTesto(t) ?? (t.isEmpty ? null : t)) : t;

  /// In basso a sinistra: che cosa manca alla riga nuova, o com'è andato l'ultimo salvataggio.
  Widget _stato(BuildContext context) {
    final tema = Theme.of(context);
    final (testo, errore) = _nuove.isNotEmpty
        ? ('Riga nuova da completare: ${_mancanti(_nuove.first).join(', ')}', true)
        : _inCorso > 0
            ? ('Salvataggio…', false)
            : _ultimoErrore
                ? ('Ultima modifica non salvata', true)
                : (_salvatoQualcosa ? 'Salvato' : '', false);
    return Semantics(
      liveRegion: true,
      child: Text(testo, style: tema.textTheme.bodySmall?.copyWith(color: errore ? tema.colorScheme.error : null)),
    );
  }
}

typedef _Cambio = (int id, String campo, Object? prima, Object? dopo);
typedef _Passo = List<_Cambio>;

/// La griglia vista dai comandi di Excel.
class _FoglioGriglia extends FoglioExcel {
  _FoglioGriglia(this.s);

  final _GrigliaPatrimonioState s;

  TrinaGridStateManager? get _sm => s._sm;
  List<TrinaColumn> get _video => _sm == null ? const [] : s._colonneVideo(_sm!);
  ColonnaPatrimonio _col(int c) => s._colonne.firstWhere((x) => x.campo == _video[c].field);
  TrinaRow? get _riga => _sm?.currentRow;

  @override
  int get righe => _sm?.refRows.length ?? 0;
  @override
  int get colonne => _video.length;

  @override
  Zona? get zona {
    final a = _sm?.currentCellPosition, b = _sm?.currentSelectingPosition;
    if (a?.rowIdx == null || a?.columnIdx == null || a!.rowIdx! >= righe) return null;
    final da = (a.rowIdx!, a.columnIdx!);
    return Zona(da, b?.rowIdx == null || b?.columnIdx == null || b!.rowIdx! >= righe ? da : (b.rowIdx!, b.columnIdx!));
  }

  @override
  void seleziona(Zona zona, {(int, int)? attiva}) {
    final sm = _sm;
    if (sm == null || zona.r1 >= righe) return;
    final (r, c) = attiva ?? (zona.r0, zona.c0);
    if (sm.isEditing) sm.setEditing(false, notify: false);
    sm.setCurrentCell(sm.refRows[r].cells[_video[c].field], r, notify: false);
    final altra = (r == zona.r0 ? zona.r1 : zona.r0, c == zona.c0 ? zona.c1 : zona.c0);
    sm.setCurrentSelectingPosition(
        cellPosition: altra == (r, c) ? null : TrinaGridCellPosition(rowIdx: altra.$1, columnIdx: altra.$2), notify: false);
    sm.notifyListeners();
    s._segnalaSelezione();
  }

  @override
  String titolo(int c) => _col(c).etichetta;
  @override
  TipoFiltro tipo(int c) => _GrigliaPatrimonioState._tipo(_col(c));
  @override
  String campo(int c) => _video[c].field;
  @override
  String testo(int r, int c) => '${_sm!.refRows[r].cells[_video[c].field]?.value ?? ''}';

  @override
  bool get modificabile => s.mounted && !soloConsultazione(s.context);
  @override
  bool scrivibile(int r, int c) => modificabile && !_video[c].readOnly;

  @override
  Future<void> scrivi(Map<(int, int), String> celle) async {
    final sm = _sm!, video = _video;
    // le righe si fissano prima: scrivendo, l'ordine e i filtri non cambiano, ma l'attesa sì
    final dove = [for (final e in celle.entries) (sm.refRows[e.key.$1].cells[video[e.key.$2].field]!, _col(e.key.$2), e.value)];
    final rifiutate = s._rifiutate = <String>[];
    for (final (cella, c, testo) in dove) {
      final n = c.tipo == 'numero' || c.tipo == 'intero' ? numeroDaTesto(testo) : null;
      // «1.234,50 €» di un altro foglio diventa il numero come si scrive qui
      final t = n == null ? testo : (n == n.roundToDouble() && !testo.contains(',') ? n.toStringAsFixed(0) : '$n'.replaceAll('.', ','));
      if ('${cella.value ?? ''}' != t) sm.changeCellValue(cella, t, notify: false);
    }
    s._rifiutate = null;
    sm.notifyListeners();
    await Future<void>.delayed(Duration.zero); // l'invio parte a fine giro
    await s._coda;
    if (rifiutate.isNotEmpty && s.mounted) {
      mostraErrore(s.context, 'Non sono fra le voci ammesse e restano com\'erano: ${rifiutate.take(5).join(', ')}${rifiutate.length > 5 ? ' e altre ${rifiutate.length - 5}' : ''}.');
    }
  }

  @override
  VoidCallback? get annulla => s._storia.isEmpty || s._inCorso > 0 || !modificabile ? null : s._annulla;
  @override
  VoidCallback? get ripristina => s._rifai.isEmpty || s._inCorso > 0 || !modificabile ? null : s._ripristina;

  @override
  bool get conSchede => s.widget.onApri != null;
  @override
  String get nomeVaiAScheda => s.widget.nomeScheda;
  int? get _id => int.tryParse('${_riga?.cells['id']?.value}');
  @override
  VoidCallback? get vaiAScheda {
    final id = _id;
    return id == null || !conSchede ? null : () => s._apriScheda(id, _sm?.currentColumn?.title);
  }

  @override
  int? get idScheda => s.widget.pulsanteScheda || !conSchede || !PercorsoAura.istanza.collegabile(s.context) ? null : _id; // un indirizzo ce l'hanno le schede di PaginaTabella

  @override
  VoidCallback? get inserisciRiga => modificabile ? s._aggiungi : null;
  @override
  VoidCallback? get eliminaRighe {
    final z = zona;
    return !modificabile || z == null ? null : () => s._elimina([for (var r = z.r0; r <= z.r1; r++) _sm!.refRows[r]]);
  }

  @override
  void ordina(int c, {required bool crescente}) => s._ordina(_video[c], crescente);
  @override
  FiltriExcel get filtri => s._filtri;
  @override
  bool get soloUnaCella => copiaRidotta(s.context);
}

/// Testi che si ordinano per quello che sono: 9 prima di 10, le date per data, le celle vuote in fondo.
class _TipoCella extends TrinaColumnTypeText {
  const _TipoCella(this.tipo);

  final TipoFiltro tipo;

  @override
  int compare(dynamic a, dynamic b) => confrontaCelle(tipo, '${a ?? ''}', '${b ?? ''}');
}

/// I tasti di Excel prima di quelli della griglia: Invio e Tab chiudono la scrittura e passano oltre.
class _Tasti extends TrinaGridShortcut {
  const _Tasti(this.s);

  final _GrigliaPatrimonioState s;

  /// La griglia passa a [handle] solo i tasti che trova qui.
  static final _azioni = <ShortcutActivator, TrinaGridShortcutAction>{
    ...TrinaGridShortcut.defaultActions,
    for (final t in [LogicalKeyboardKey.delete, LogicalKeyboardKey.backspace]) SingleActivator(t): const _Niente(),
    const SingleActivator(LogicalKeyboardKey.space, shift: true): const _Niente(),
    for (final t in [
      LogicalKeyboardKey.keyX,
      LogicalKeyboardKey.keyD,
      LogicalKeyboardKey.keyR,
      LogicalKeyboardKey.keyZ,
      LogicalKeyboardKey.keyY,
      LogicalKeyboardKey.space,
    ]) ...{SingleActivator(t, control: true): const _Niente(), SingleActivator(t, meta: true): const _Niente()},
    const SingleActivator(LogicalKeyboardKey.keyZ, control: true, shift: true): const _Niente(),
    const SingleActivator(LogicalKeyboardKey.keyZ, meta: true, shift: true): const _Niente(),
    const _Carattere(): const _Scrivi(),
  };

  @override
  Map<ShortcutActivator, TrinaGridShortcutAction> get actions => _azioni;

  @override
  bool handle({required TrinaKeyManagerEvent keyEvent, required TrinaGridStateManager stateManager, required HardwareKeyboard state}) {
    final sm = stateManager;
    if (!s.mounted) return false;
    if (!sm.isEditing && tastoExcel(keyEvent.event, ComandiExcel(s.context, s._foglio))) return true;
    if (keyEvent.isEnter || keyEvent.isTab) {
      s._confermaCella();
      if (sm.isEditing) sm.setEditing(false);
      if (keyEvent.isEnter) {
        sm.moveCurrentCell(keyEvent.isShiftPressed ? TrinaMoveDirection.up : TrinaMoveDirection.down, force: true);
        return true;
      }
    }
    return super.handle(keyEvent: keyEvent, stateManager: sm, state: state);
  }
}

class _Niente extends TrinaGridShortcutAction {
  const _Niente();

  @override
  void execute({required TrinaKeyManagerEvent keyEvent, required TrinaGridStateManager stateManager}) {}
}

/// Qualunque carattere battuto, anche accentato (la griglia conosce solo quelli della tastiera americana).
class _Carattere extends ShortcutActivator {
  const _Carattere();

  @override
  bool accepts(KeyEvent event, HardwareKeyboard state) {
    final c = event.character;
    return event is KeyDownEvent && c != null && c.isNotEmpty && c.codeUnitAt(0) >= 32 && c.codeUnitAt(0) != 127 &&
        (!state.isControlPressed || state.isAltPressed) && !state.isMetaPressed; // Ctrl+Alt è AltGr: @, €, #
  }

  @override
  String debugDescribeKeys() => 'un carattere';
}

/// Battendo su una cella attiva si scrive al posto di quello che c'è, come in Excel.
class _Scrivi extends TrinaGridShortcutAction {
  const _Scrivi();

  @override
  void execute({required TrinaKeyManagerEvent keyEvent, required TrinaGridStateManager stateManager}) {
    final sm = stateManager, c = keyEvent.event.character!;
    if (sm.isEditing || sm.currentCell == null) return;
    sm.setEditing(true);
    if (!sm.isEditing) return;
    WidgetsBinding.instance.addPostFrameCallback((_) => Timer.run(() {
          final t = sm.textEditingController;
          if (t == null || !sm.isEditing) return;
          t.value = TextEditingValue(text: c, selection: TextSelection.collapsed(offset: c.length));
        }));
  }
}

/// La casella di scrittura della cella [cella]: dice quando si apre, quando si chiude e quando perde il fuoco.
class _InScrittura extends StatefulWidget {
  const _InScrittura({
    super.key,
    required this.cella,
    required this.testo,
    required this.fuoco,
    required this.elenco,
    required this.onAperta,
    required this.onChiusa,
    required this.onFuori,
    required this.child,
  });

  final TrinaCell cella;
  final TextEditingController testo;
  final FocusNode fuoco;

  /// Colonna con elenco: battendo si cerca la voce, quindi si parte con tutto selezionato.
  final bool elenco;
  final ValueChanged<_InScritturaState> onAperta, onChiusa;
  final VoidCallback onFuori;
  final Widget child;

  @override
  State<_InScrittura> createState() => _InScritturaState();
}

class _InScritturaState extends State<_InScrittura> {
  bool _entrata = false;

  @override
  void initState() {
    super.initState();
    widget.onAperta(this);
    widget.fuoco.addListener(_fuoco);
  }

  void _fuoco() {
    if (widget.fuoco.hasFocus) {
      // il browser seleziona tutto quando la casella prende il fuoco: battendo si perderebbe il testo di prima
      if (_entrata) return;
      _entrata = true;
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (!mounted) return;
        final n = widget.testo.text.length;
        widget.testo.selection = widget.elenco ? TextSelection(baseOffset: 0, extentOffset: n) : TextSelection.collapsed(offset: n);
      });
      return;
    }
    Timer.run(() {
      if (mounted && !widget.fuoco.hasFocus) widget.onFuori();
    });
  }

  @override
  void dispose() {
    widget.fuoco.removeListener(_fuoco);
    widget.onChiusa(this);
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => widget.child;
}

class _AnteprimaImport extends StatelessWidget {
  const _AnteprimaImport(this.a);

  final Map<String, dynamic> a;

  @override
  Widget build(BuildContext context) {
    final conteggi = a['conteggi'] as Map<String, dynamic>;
    final errori = (a['errori'] as List).cast<Map<String, dynamic>>();
    final modificate = (a['modificate'] as List).cast<Map<String, dynamic>>();
    final ignorate = (a['colonne_ignorate'] as List).cast<Object>();
    return AlertDialog(
      title: const Text('Anteprima dell\'importazione'),
      content: SizedBox(
        width: 640,
        child: ListView(shrinkWrap: true, children: [
          Text('${conteggi['nuove']} righe nuove, ${conteggi['modificate']} modificate, '
              '${a['invariate']} invariate, ${conteggi['errori']} errori'),
          if (ignorate.isNotEmpty) Text('Colonne ignorate: ${ignorate.join(', ')}'),
          if (errori.isNotEmpty) ...[
            const SizedBox(height: 8),
            Text('Errori (niente verrà applicato finché ci sono):', style: TextStyle(color: Theme.of(context).colorScheme.error)),
            for (final e in errori) Text('• ${e['messaggio']}'),
          ],
          if (modificate.isNotEmpty) ...[
            const SizedBox(height: 8),
            const Text('Modifiche:'),
            for (final m in modificate)
              Text('• ${m['etichetta']}: ${(m['differenze'] as Map).entries.map((d) => '${d.key} ${(d.value as List)[0] ?? '—'} → ${(d.value as List)[1] ?? '—'}').join('; ')}'),
          ],
        ]),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Annulla')),
        FilledButton(onPressed: errori.isEmpty ? () => Navigator.pop(context, true) : null, child: const Text('Applica')),
      ],
    );
  }
}
