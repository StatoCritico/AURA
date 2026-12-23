import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:trina_grid/trina_grid.dart';

import '../../api/api_client.dart';
import '../../util/download.dart';
import '../../util/scelta_file.dart';
import '../comune/doppio_clic.dart';
import '../comuni.dart';
import '../permessi.dart';
import 'api_patrimonio.dart';

/// Vista "Elenco": griglia tipo foglio di calcolo (trina_grid, licenza MIT) con tutte le colonne
/// della tabella, scorrimento orizzontale, prima colonna fissa, filtri per colonna, copia e
/// incolla di celle, modifica di più celle e righe salvate insieme (POST /blocco, tutto o
/// niente). Doppio clic su una riga: [onApri] (la scheda singola), riconosciuto da AURA
/// ([DoppioClic]) e non dalla griglia. "Apri in LibreOffice"
/// esporta il foglio (.ods/.xlsx/.csv) e lo reimporta con l'anteprima delle differenze.
///
/// Le celle sono testi (anche i numeri, scritti all'italiana): la conversione e i controlli li
/// fa l'API, che risponde con l'elenco degli errori per riga e colonna. Sì/no, scelte e
/// riferimenti (ambito, comune, sede...) sono menu a tendina.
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
  final ValueChanged<int>? onApri;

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
  final Map<int, Map<String, dynamic>> _modifiche = {};
  final List<TrinaRow> _nuove = [];
  final Set<int> _eliminate = {};
  int _versione = 0;
  bool _carico = true;
  bool _salvo = false;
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

  bool get _sporca => _modifiche.isNotEmpty || _nuove.isNotEmpty || _eliminate.isNotEmpty;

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
        _modifiche.clear();
        _nuove.clear();
        _eliminate.clear();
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
    if (id != null) widget.onApri?.call(id);
  }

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
    final TrinaColumnType tipo;
    switch (c.tipo) {
      case 'booleano':
        tipo = TrinaColumnType.select(<dynamic>['', 'sì', 'no']);
      case 'scelta':
        tipo = TrinaColumnType.select(<dynamic>['', ...c.opzioni]);
      case 'rif':
        tipo = TrinaColumnType.select(<dynamic>['', ...?_vociRif[c.campo]?.map((v) => v.etichetta)]);
      default:
        tipo = TrinaColumnType.text();
    }
    final larghezza = switch (c.tipo) {
      _ when c.campo == 'id' => 90.0,
      'testo_lungo' || 'json' => 260.0,
      'testo' || 'rif' => 190.0,
      _ => 130.0,
    };
    return TrinaColumn(
      title: c.obbligatoria ? '${c.etichetta} *' : (c.sistema ? '${c.etichetta} ⚙' : c.etichetta),
      field: c.campo,
      type: tipo,
      readOnly: c.solaLettura || soloConsultazione(context), // AURA: scheda «Mostra» del gruppo
      width: larghezza,
      frozen: c.campo == 'id' ? TrinaColumnFrozen.start : TrinaColumnFrozen.none,
      enableRowChecked: c.campo == 'id',
      textAlign: (c.tipo == 'numero' || c.tipo == 'intero') ? TrinaColumnTextAlign.right : TrinaColumnTextAlign.left,
    );
  }

  TrinaRow _riga(Map<String, dynamic> r) => TrinaRow(cells: {
        for (final c in _colonne) c.campo: TrinaCell(value: _cella(c, r[c.campo])),
      });

  void _cambiata(TrinaGridOnChangedEvent e) {
    if (_nuove.contains(e.row)) {
      setState(() {}); // raccolta al salvataggio
      return;
    }
    final id = int.tryParse('${e.row.cells['id']?.value}');
    final c = _colonne.where((x) => x.campo == e.column.field).firstOrNull;
    if (id == null || c == null) return;
    setState(() => _modifiche.putIfAbsent(id, () => {})[c.campo] = _valore(c, e.value));
  }

  void _aggiungi() {
    final sm = _sm;
    if (sm == null) return;
    final r = TrinaRow(cells: {
      for (final c in _colonne) c.campo: TrinaCell(value: widget.valoriNuove[c.campo] ?? ''),
    });
    sm.appendRows([r]);
    setState(() => _nuove.add(r));
  }

  Future<void> _eliminaSelezionate() async {
    final sm = _sm;
    if (sm == null) return;
    final scelte = sm.checkedRows.isNotEmpty ? sm.checkedRows.toList() : [?sm.currentRow];
    if (scelte.isEmpty) {
      mostraMessaggio(context, 'Seleziona le righe da chiudere (casella nella colonna ID)');
      return;
    }
    if (!await conferma(context, 'Chiudere ${scelte.length} righe?',
        'Le righe del patrimonio (in archivio) non si cancellano mai: con «Salva» si chiude la loro '
        'validità (Valido al = oggi) e non compaiono più negli elenchi.')) {
      return;
    }
    setState(() {
      for (final r in scelte) {
        if (!_nuove.remove(r)) {
          final id = int.tryParse('${r.cells['id']?.value}');
          if (id != null) {
            _eliminate.add(id);
            _modifiche.remove(id);
          }
        }
      }
    });
    sm.removeRows(scelte);
  }

  Future<void> _salva() async {
    final modificabili = _colonne.where((c) => !c.solaLettura).toList();
    final nuove = [
      for (final r in _nuove)
        {
          for (final c in modificabili)
            if ('${r.cells[c.campo]?.value ?? ''}'.trim().isNotEmpty) c.campo: _valore(c, r.cells[c.campo]?.value),
        },
    ];
    setState(() => _salvo = true);
    try {
      final esito = await _ap.blocco(widget.tabella,
          modifiche: [for (final e in _modifiche.entries) {'id': e.key, 'campi': e.value}],
          nuove: nuove,
          elimina: _eliminate.toList());
      if (!mounted) return;
      mostraMessaggio(context,
          'Salvato: ${esito['modificate']} modificate, ${(esito['create'] as List).length} nuove, ${esito['eliminate']} chiuse');
      await _carica();
    } on ApiException catch (e) {
      if (mounted) {
        await showDialog<void>(
          context: context,
          builder: (c) => AlertDialog(
            title: const Text('Niente è stato salvato'),
            content: SingleChildScrollView(child: Text(e.messaggio.replaceAll('; ', '\n'))),
            actions: [TextButton(onPressed: () => Navigator.pop(c), child: const Text('Chiudi'))],
          ),
        );
      }
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _salvo = false);
    }
  }

  Future<void> _esporta(String formato) => salvaFile(
        apiDi(context),
        '$percorsoPatrimonio/${widget.tabella}/esporta',
        'patrimonio_${widget.tabella}.$formato',
        query: {...ApiPatrimonio.query(widget.filtri, q: _cerca.text.trim()), 'formato': formato},
      );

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
      // AURA: con la scheda in sola consultazione per il gruppo («Mostra») righe nuove, chiusure,
      // salvataggio ed esportazioni restano visibili ma disattivati
      AzioneModifica(
        child: OutlinedButton.icon(onPressed: _sm == null ? null : _aggiungi, icon: const Icon(Icons.add), label: const Text('Riga')),
      ),
      AzioneModifica(
        child: OutlinedButton.icon(
            onPressed: _sm == null ? null : _eliminaSelezionate,
            icon: const IconaElimina(),
            label: const Text('Chiudi')),
      ),
      AzioneModifica(
        child: FilledButton.icon(
          onPressed: _sporca && !_salvo ? _salva : null,
          icon: const Icon(Icons.save_outlined),
          label: Text(_sporca ? 'Salva (${_modifiche.length + _nuove.length + _eliminate.length})' : 'Salva'),
        ),
      ),
      if (_sporca && !solaLettura) TextButton(onPressed: _carica, child: const Text('Annulla modifiche')),
      AzioneModifica(child: PopupMenuButton<String>(
        tooltip: 'Apri in LibreOffice',
        onSelected: (v) => v == 'importa' ? _reimporta() : _esporta(v),
        itemBuilder: (_) => [
          const PopupMenuItem(value: 'ods', child: Text('Apri in LibreOffice (.ods)')),
          const PopupMenuItem(value: 'xlsx', child: Text('Esporta per Excel (.xlsx)')),
          const PopupMenuItem(value: 'csv', child: Text('Esporta CSV')),
          if (!solaLettura) ...const [
            PopupMenuDivider(),
            PopupMenuItem(value: 'importa', child: Text('Reimporta il foglio modificato…')),
          ],
        ],
        child: const Padding(
          padding: EdgeInsets.symmetric(horizontal: 8, vertical: 8),
          child: Row(mainAxisSize: MainAxisSize.min, children: [
            Icon(Icons.table_view_outlined),
            SizedBox(width: 6),
            Text('LibreOffice'),
            Icon(Icons.arrow_drop_down),
          ]),
        ),
      )),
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
          onRowChecked: (_) => _segnalaSelezione(),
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
      ]),
    );
  }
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
