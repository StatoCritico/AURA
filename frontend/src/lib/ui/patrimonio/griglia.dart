import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:trina_grid/trina_grid.dart';

import '../../api/api_client.dart';
import '../../util/scelta_file.dart';
import '../comune/doppio_clic.dart';
import '../comune/suggerimenti.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'api_patrimonio.dart';

/// Vista "Elenco": griglia tipo foglio di calcolo (trina_grid, licenza MIT) con tutte le colonne
/// della tabella, scorrimento orizzontale, prima colonna fissa, filtri per colonna, copia e incolla.
///
/// Si usa come Excel (richiesta dell'utente, 25/12/2026): un clic attiva la cella per scrivere; cambiando cella, con
/// Invio, Tab o un clic fuori la modifica si salva da sola (PUT della riga; più righe incollate insieme con POST
/// /blocco). Niente «Salva» e «Chiudi»: «Annulla» riporta l'ultima modifica, «Elimina» compare con le righe spuntate.
/// Un valore rifiutato dal server torna com'era, con il motivo. «Nuovo», in basso a destra, aggiunge una riga: si salva
/// appena ci sono i campi obbligatori. Doppio clic: [onApri] (la scheda singola, con la casella della colonna), dopo
/// aver salvato; lo riconosce AURA ([DoppioClic]) e non la griglia.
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
      this.onRicerca});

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

  @override
  State<GrigliaPatrimonio> createState() => _GrigliaPatrimonioState();
}

class _GrigliaPatrimonioState extends State<GrigliaPatrimonio> {
  late final ApiPatrimonio _ap = ApiPatrimonio(apiDi(context));
  late final _cerca = TextEditingController(text: widget.ricerca);
  final _doppioClic = DoppioClic();
  List<ColonnaPatrimonio> _colonne = const [];
  List<Map<String, dynamic>> _righe = const [];
  Map<String, Map<String, String>> _etichette = const {};
  final Map<String, List<Voce>> _vociRif = {};
  TrinaGridStateManager? _sm;
  final Map<int, Map<String, dynamic>> _modifiche = {}; // da mandare: id → campi
  final List<TrinaRow> _nuove = []; // righe non ancora salvate: mancano campi obbligatori
  final List<(int, String, Object?)> _storia = []; // riga, campo e valore di prima, per «Annulla»
  Future<void> _coda = Future.value(); // i salvataggi vanno uno dopo l'altro
  bool _inviaPresto = false;
  int _inCorso = 0;
  bool _ultimoErrore = false, _salvatoQualcosa = false;
  int _errori = 0; // per sapere se una modifica appena chiusa è andata bene
  late String _tabella = widget.tabella; // quella delle righe a video: le modifiche in sospeso sono sue
  int _versione = 0;
  bool _carico = true;
  String? _errore;

  int? _selezionata;

  void _segnalaSelezione() {
    final sm = _sm;
    final r = sm == null ? null : (sm.checkedRows.isNotEmpty ? sm.checkedRows.first : sm.currentRow);
    final id = r == null ? null : int.tryParse('${r.cells['id']?.value}');
    if (id == _selezionata) return;
    _selezionata = id;
    widget.onSelezione?.call(id);
  }

  @override
  void initState() {
    super.initState();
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
      _doppioClic.azzera();
      setState(() {
        _colonne = colonne;
        _righe = dati.righe;
        _etichette = dati.etichette;
        _nuove.clear();
        _storia.clear();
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

  /// Riga della griglia sotto il punto [globale] (null fuori dalle righe: intestazione, filtri,
  /// spazio vuoto), con i filtri e l'ordinamento della griglia e lo scorrimento.
  TrinaRow? _rigaAl(Offset globale) {
    final sm = _sm;
    if (sm == null || sm.gridGlobalOffset == null) return null;
    final idx = sm.getRowIdxByOffset(globale.dy);
    return idx == null ? null : sm.getRowByIdx(idx);
  }

  /// Rilascio del clic sulla griglia: il secondo clic sulla stessa riga entro mezzo secondo apre
  /// la sua scheda ([onApri]), anche se il primo ha aperto la modifica della cella.
  void _rilascio(PointerUpEvent e) {
    TrinaRow? riga;
    final doppio = _doppioClic.rilascio(e, () {
      riga = _rigaAl(e.position);
      return riga == null ? null : '${riga!.cells['id']?.value ?? identityHashCode(riga)}';
    });
    if (doppio != true) return;
    final id = int.tryParse('${riga?.cells['id']?.value}');
    if (id != null) _apriScheda(id, _sm?.currentColumn?.title);
  }

  /// La scheda si apre a modifiche salvate: un doppio clic per sbaglio non fa perdere niente.
  Future<void> _apriScheda(int id, String? colonna) async {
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
      _ => 130.0,
    };
    return TrinaColumn(
      title: c.obbligatoria ? '${c.etichetta} *' : (c.sistema ? '${c.etichetta} ⚙' : c.etichetta),
      field: c.campo,
      type: TrinaColumnType.text(),
      readOnly: fissa,
      enableAutoEditing: !fissa, // un clic e si scrive
      editCellRenderer: fissa ? null : (campo, cella, testo, fuoco, _) => _InScrittura(
            key: ObjectKey(testo),
            cella: cella,
            testo: testo,
            fuoco: fuoco,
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
        _dopo(() {
          _rimetti(e.row, c.campo, '${e.oldValue ?? ''}');
          if (mounted) mostraErrore(context, '${c.etichetta}: «$testo» non è fra le voci. Scegli una voce dell\'elenco.');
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

  /// Manda le modifiche raccolte, dopo quelle già in viaggio.
  void _invia() {
    if (_modifiche.isEmpty) return;
    final parte = {for (final e in _modifiche.entries) e.key: e.value};
    _modifiche.clear();
    _inFila(() async {
      if (parte.length > 1) {
        try {
          await _ap.blocco(_tabella, modifiche: [for (final e in parte.entries) {'id': e.key, 'campi': e.value}]);
          for (final e in parte.entries) {
            _ricorda(e.key, e.value);
            _dati(e.key)?.addAll(e.value);
          }
          return;
        } on ApiException {
          // una riga non va: si prova una per una, così le altre si salvano
        }
      }
      for (final e in parte.entries) {
        await _salvaRiga(e.key, e.value);
      }
    });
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
      if (mounted) setState(() {});
    });
  }

  void _ricorda(int id, Map<String, dynamic> campi) {
    final prima = _dati(id);
    if (prima == null) return;
    for (final campo in campi.keys) {
      _storia.add((id, campo, prima[campo]));
    }
    if (_storia.length > 100) _storia.removeRange(0, _storia.length - 100);
  }

  TrinaRow? _rigaDi(int id) => _sm?.refRows.originalList.where((r) => '${r.cells['id']?.value}' == '$id').firstOrNull;

  Future<void> _salvaRiga(int id, Map<String, dynamic> campi, {bool ricorda = true}) async {
    try {
      final nuova = await _ap.modifica(_tabella, id, campi);
      if (ricorda) _ricorda(id, campi);
      _dati(id)?.addAll({...campi, ...nuova});
    } catch (e) {
      _ultimoErrore = true;
      _errori++;
      if (!mounted) return;
      final scritti = [
        for (final c in _colonne)
          if (campi.containsKey(c.campo)) '${c.etichetta} «${_cella(c, campi[c.campo])}»',
      ];
      mostraErrore(context, 'Non salvato, torna il valore di prima. $e (${scritti.join(', ')})');
    }
    if (mounted) _riallinea(id);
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

  Future<void> _annulla() async {
    if (_storia.isEmpty) return;
    final (id, campo, valore) = _storia.removeLast();
    _inFila(() => _salvaRiga(id, {campo: valore}, ricorda: false));
  }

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

  Future<void> _eliminaSpuntate() async {
    final sm = _sm;
    if (sm == null || sm.checkedRows.isEmpty) return;
    final scelte = sm.checkedRows.toList();
    if (!await conferma(context, 'Eliminare ${scelte.length == 1 ? 'la riga spuntata' : '${scelte.length} righe'}?',
        'Le righe del patrimonio (in archivio) non si cancellano mai: si chiude la loro validità (Valido al = oggi) e non '
            'compaiono più negli elenchi. Le altre tabelle le cancellano.')) {
      return;
    }
    if (!await _finisci() || !mounted) return;
    final ids = [for (final r in scelte) ?int.tryParse('${r.cells['id']?.value}')];
    _inFila(() async {
      if (ids.isNotEmpty) await _ap.blocco(_tabella, elimina: ids);
      _righe = [for (final r in _righe) if (!ids.contains(r['id'])) r];
      _storia.removeWhere((x) => ids.contains(x.$1));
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
      IconButton(
        tooltip: 'Filtri per colonna',
        onPressed: _sm == null ? null : () => _sm!.setShowColumnFilter(!_sm!.showColumnFilter),
        icon: const Icon(Icons.filter_alt_outlined),
      ),
      // AURA: con la scheda in sola consultazione per il gruppo («Mostra») le azioni restano visibili ma disattivate
      if (_storia.isNotEmpty && !solaLettura)
        TextButton.icon(
          key: const ValueKey('annulla-modifica'),
          onPressed: _inCorso > 0 ? null : _annulla,
          icon: const Icon(Icons.undo),
          label: const Text('Annulla'),
        ),
      if ((_sm?.checkedRows.isNotEmpty ?? false) && !solaLettura)
        OutlinedButton.icon(
          key: const ValueKey('elimina-righe'),
          onPressed: _eliminaSpuntate,
          icon: const IconaElimina(),
          label: Text('Elimina (${_sm!.checkedRows.length})'),
        ),
      ScaricaTabella.server(
        titolo: 'patrimonio_${widget.tabella}',
        percorso: '$percorsoPatrimonio/${widget.tabella}/esporta',
        query: () => ApiPatrimonio.query(widget.filtri, q: _cerca.text.trim()),
        altreVoci: [if (!solaLettura) ('importa', 'Reimporta il foglio modificato…')],
        suAltra: (_) => _reimporta(),
      ),
      Text('${_righe.length} righe', style: Theme.of(context).textTheme.bodySmall),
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
      // doppio clic riconosciuto qui ([DoppioClic]): quello della griglia (300 ms con l'orologio,
      // stessa cella) si perdeva con i doppi clic lenti o sulla cella già attiva, che il primo
      // clic apre in modifica
      corpo = Listener(
        onPointerDown: _doppioClic.pressione,
        onPointerUp: _rilascio,
        child: TrinaGrid(
          key: ValueKey(_versione),
          columns: [for (final c in _colonne) _colonna(c)],
          rows: [for (final r in _righe) _riga(r)],
          onLoaded: (TrinaGridOnLoadedEvent e) {
            _sm = e.stateManager;
            WidgetsBinding.instance.addPostFrameCallback((_) {
              if (mounted) setState(() {});
            });
          },
          onChanged: _cambiata,
          onRowChecked: (_) {
            _segnalaSelezione();
            setState(() {}); // «Elimina» compare con le righe spuntate
          },
          onActiveCellChanged: (_) => _segnalaSelezione(),
          // barre di scorrimento sempre visibili (richiesta dell'utente del 30/11/2026)
          configuration: const TrinaGridConfiguration(
            scrollbar: TrinaGridScrollbarConfig(isAlwaysShown: true, showTrack: true, thickness: 10),
          ),
          noRowsWidget: const Center(child: Text('Nessuna riga')),
        ),
      );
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

/// La casella di scrittura della cella [cella]: dice quando si apre, quando si chiude e quando perde il fuoco.
class _InScrittura extends StatefulWidget {
  const _InScrittura({
    super.key,
    required this.cella,
    required this.testo,
    required this.fuoco,
    required this.onAperta,
    required this.onChiusa,
    required this.onFuori,
    required this.child,
  });

  final TrinaCell cella;
  final TextEditingController testo;
  final FocusNode fuoco;
  final ValueChanged<_InScritturaState> onAperta, onChiusa;
  final VoidCallback onFuori;
  final Widget child;

  @override
  State<_InScrittura> createState() => _InScritturaState();
}

class _InScritturaState extends State<_InScrittura> {
  @override
  void initState() {
    super.initState();
    widget.onAperta(this);
    widget.fuoco.addListener(_fuoco);
  }

  void _fuoco() {
    if (widget.fuoco.hasFocus) return;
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
