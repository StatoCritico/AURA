import 'package:flutter/material.dart';
import 'package:pointer_interceptor/pointer_interceptor.dart';

import 'fv_calcoli.dart';

/// Scelta dell'utente al salvataggio di un disegno: la potenza da scrivere (null = quella in archivio non cambia) e, per
/// un disegno nuovo, l'impianto a cui associarlo o i dati dell'impianto da creare.
class EsitoConferma {
  const EsitoConferma({this.potenza, this.impiantoId, this.nuovo});

  final double? potenza;
  final int? impiantoId;

  /// sede_id, denominazione, stato.
  final Map<String, Object?>? nuovo;
}

/// Conferma della potenza (predefinita = stima dal disegno, si corregge con quella effettiva) e, con [sedi], dell'impianto:
/// nuovo o uno di quelli già in archivio. Decisione dell'utente del 23/12/2026: la stima non si scrive mai da sola.
class ConfermaDisegno extends StatefulWidget {
  const ConfermaDisegno({
    super.key,
    required this.riepilogo,
    this.stima,
    this.termica = false,
    this.archivio,
    this.sedi,
    this.sedeProposta,
    this.nomeBase = '',
    this.impianti = const [],
    this.stati = const [],
  });

  /// Area e forma del disegno, in una riga.
  final String riepilogo;
  final double? stima;

  /// Solare termico: si conferma la potenza termica.
  final bool termica;

  /// Potenza in archivio dell'impianto già scelto.
  final double? archivio;

  /// Disegno nuovo: sedi fra cui scegliere, dalla più vicina; null = l'impianto c'è già.
  final List<Map<String, dynamic>>? sedi;
  final int? sedeProposta;
  final String nomeBase;

  /// Impianti a cui si può associare il disegno (stessa forma e tipo compatibile).
  final List<Map<String, dynamic>> impianti;
  final List<String> stati;

  static Future<EsitoConferma?> mostra(BuildContext context, ConfermaDisegno finestra) => showDialog<EsitoConferma>(
        context: context,
        barrierDismissible: false,
        builder: (_) => PointerInterceptor(child: finestra), // sotto c'è la mappa (iframe)
      );

  @override
  State<ConfermaDisegno> createState() => _ConfermaDisegnoState();
}

class _ConfermaDisegnoState extends State<ConfermaDisegno> {
  late final _potenza = TextEditingController(text: _testo(widget.stima));
  late final _nome = TextEditingController();
  final _cerca = TextEditingController();
  late int? _sede = widget.sedeProposta;
  late String _stato = widget.stati.firstOrNull ?? 'studio';
  bool _associa = false;
  bool _tieni = true;
  bool _nomeScritto = false;
  int? _impianto;

  static String _testo(double? v) => v == null ? '' : v.toStringAsFixed(1).replaceAll(RegExp(r'\.0$'), '').replaceAll('.', ',');

  bool get _nuovoDisegno => widget.sedi != null;

  @override
  void initState() {
    super.initState();
    _proponiNome();
  }

  @override
  void dispose() {
    _potenza.dispose();
    _nome.dispose();
    _cerca.dispose();
    super.dispose();
  }

  void _proponiNome() {
    if (_nomeScritto) return;
    final sede = widget.sedi?.where((s) => s['id'] == _sede).firstOrNull;
    _nome.text = [widget.nomeBase, if (sede != null) '${sede['denominazione'] ?? sede['codice']}'].join(' – ');
  }

  Map<String, dynamic>? get _scelto => widget.impianti.where((i) => i['id'] == _impianto).firstOrNull;

  /// Potenza già in archivio dell'impianto a cui va il disegno.
  double? get _archivio => !_nuovoDisegno ? widget.archivio : (_associa ? numero(_scelto?['potenza_kw']) : null);

  bool get _scrive => _archivio == null || !_tieni;

  String? get _errore {
    if (_scrive && _potenza.text.trim().isNotEmpty) {
      final v = numero(_potenza.text);
      if (v == null) return 'La potenza non è un numero';
      if (v < 0) return 'La potenza non può essere negativa';
    }
    if (_scrive && _archivio != null && _potenza.text.trim().isEmpty) return 'Scrivi la potenza che sostituisce quella in archivio';
    if (!_nuovoDisegno) return null;
    if (_associa) return _impianto == null ? 'Scegli l\'impianto' : null;
    if (_sede == null) return 'Scegli la sede';
    return _nome.text.trim().isEmpty ? 'Scrivi il nome dell\'impianto' : null;
  }

  void _conferma() => Navigator.pop(
        context,
        EsitoConferma(
          potenza: _scrive ? numero(_potenza.text) : null,
          impiantoId: _associa ? _impianto : null,
          nuovo: _nuovoDisegno && !_associa ? {'sede_id': _sede, 'denominazione': _nome.text.trim(), 'stato': _stato} : null,
        ),
      );

  List<Map<String, dynamic>> get _trovati {
    final parole = _cerca.text.toLowerCase().split(RegExp(r'\s+')).where((p) => p.isNotEmpty);
    int? sedeDi(Map<String, dynamic> i) => (i['sede'] as Map?)?['id'] as int?;
    int posto(Map<String, dynamic> i) => (sedeDi(i) == widget.sedeProposta ? 0 : 2) + (i['geometria'] == null ? 0 : 1);
    final l = [
      for (final i in widget.impianti)
        if (parole.every('${i['nome']} ${i['codice'] ?? ''} ${(i['sede'] as Map?)?['codice']} ${(i['sede'] as Map?)?['denominazione']}'
            .toLowerCase()
            .contains))
          i,
    ];
    final ordine = {for (final (k, i) in l.indexed) i: k};
    return l..sort((a, b) => posto(a) != posto(b) ? posto(a) - posto(b) : ordine[a]! - ordine[b]!);
  }

  InputDecoration _campo(String etichetta, {String? aiuto}) =>
      InputDecoration(labelText: etichetta, helperText: aiuto, helperMaxLines: 2, isDense: true, border: const OutlineInputBorder());

  List<Widget> _nuovoImpianto() => [
        DropdownMenu<int>(
          key: const ValueKey('conferma-sede'),
          initialSelection: _sede,
          expandedInsets: EdgeInsets.zero,
          enableFilter: true,
          requestFocusOnTap: true,
          menuHeight: 260,
          label: const Text('Sede (proposta: la più vicina)'),
          inputDecorationTheme: const InputDecorationTheme(isDense: true, border: OutlineInputBorder()),
          dropdownMenuEntries: [
            for (final s in widget.sedi!) DropdownMenuEntry(value: s['id'] as int, label: '${s['codice']} – ${s['denominazione'] ?? ''}'),
          ],
          onSelected: (v) => setState(() {
            _sede = v;
            _proponiNome();
          }),
        ),
        TextField(
          key: const ValueKey('conferma-nome'),
          controller: _nome,
          maxLength: 200,
          decoration: _campo('Nome dell\'impianto').copyWith(counterText: ''),
          onChanged: (_) => setState(() => _nomeScritto = true),
        ),
        DropdownMenu<String>(
          key: const ValueKey('conferma-stato'),
          initialSelection: _stato,
          label: const Text('Stato'),
          inputDecorationTheme: const InputDecorationTheme(isDense: true, border: OutlineInputBorder()),
          dropdownMenuEntries: [for (final s in widget.stati) DropdownMenuEntry(value: s, label: s)],
          onSelected: (v) => setState(() => _stato = v ?? _stato),
        ),
      ];

  List<Widget> _esistente(ThemeData tema) {
    final l = _trovati;
    return [
      TextField(
        key: const ValueKey('conferma-cerca'),
        controller: _cerca,
        decoration: _campo('Cerca per nome o sede').copyWith(prefixIcon: const Icon(Icons.search)),
        onChanged: (_) => setState(() {}),
      ),
      Container(
        height: 200,
        decoration: BoxDecoration(border: Border.all(color: tema.colorScheme.outlineVariant), borderRadius: BorderRadius.circular(4)),
        child: l.isEmpty
            ? const Center(child: Text('Nessun impianto di questo tipo.'))
            : Material(
                type: MaterialType.transparency,
                child: ListView.builder(
                  itemCount: l.length,
                  itemBuilder: (c, k) {
                    final i = l[k], kw = numero(i['potenza_kw']);
                    return ListTile(
                      key: ValueKey('associa-${i['id']}'),
                      dense: true,
                      selected: i['id'] == _impianto,
                      selectedTileColor: tema.colorScheme.primaryContainer,
                      title: Text('${i['nome']}'),
                      subtitle: Text([
                        '${(i['sede'] as Map?)?['codice'] ?? 'senza sede'}',
                        i['tipo'],
                        i['stato'],
                        kw == null ? 'potenza vuota' : '${_testo(kw)} kW',
                        if (i['geometria'] != null) 'già disegnato: il disegno si sostituisce',
                      ].join(' · ')),
                      onTap: () => setState(() {
                        _impianto = i['id'] as int;
                        _tieni = true;
                      }),
                    );
                  },
                ),
              ),
      ),
    ];
  }

  Widget _campoPotenza() => TextField(
        key: const ValueKey('conferma-potenza'),
        controller: _potenza,
        keyboardType: const TextInputType.numberWithOptions(decimal: true),
        decoration: _campo(
          widget.termica ? 'Potenza termica (kW)' : 'Potenza (kW)',
          aiuto: widget.stima == null ? 'Se non la sai lascia vuoto' : 'Stimata dal disegno: scrivi quella effettiva, se la sai',
        ),
        onChanged: (_) => setState(() {}),
      );

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final archivio = _archivio;
    return AlertDialog(
      title: Text(_nuovoDisegno ? 'Salva il disegno' : 'Conferma la potenza'),
      content: SizedBox(
        width: 480,
        child: SingleChildScrollView(
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, mainAxisSize: MainAxisSize.min, spacing: 12, children: [
            Text(widget.riepilogo, key: const ValueKey('conferma-riepilogo')),
            if (_nuovoDisegno) ...[
              SegmentedButton<bool>(
                key: const ValueKey('conferma-destinazione'),
                showSelectedIcon: false,
                segments: const [
                  ButtonSegment(value: false, label: Text('Nuovo impianto')),
                  ButtonSegment(value: true, label: Text('Impianto esistente')),
                ],
                selected: {_associa},
                onSelectionChanged: (s) => setState(() => _associa = s.first),
              ),
              if (_associa) ..._esistente(tema) else ..._nuovoImpianto(),
            ],
            if (archivio != null)
              RadioGroup<bool>(
                groupValue: _tieni,
                onChanged: (v) => setState(() => _tieni = v ?? true),
                child: Column(children: [
                  RadioListTile<bool>(
                    key: const ValueKey('conferma-tieni'),
                    value: true,
                    dense: true,
                    contentPadding: EdgeInsets.zero,
                    title: Text('Tieni la potenza in archivio: ${_testo(archivio)} kW'),
                  ),
                  RadioListTile<bool>(
                    key: const ValueKey('conferma-sostituisci'),
                    value: false,
                    dense: true,
                    contentPadding: EdgeInsets.zero,
                    title: Text(widget.stima == null ? 'Sostituiscila' : 'Sostituiscila (stimata dal disegno: ${_testo(widget.stima)} kW)'),
                  ),
                ]),
              ),
            if (_scrive) _campoPotenza(),
            if (_errore != null) Text(_errore!, key: const ValueKey('conferma-errore'), style: tema.textTheme.bodySmall),
          ]),
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('Torna al disegno')),
        FilledButton(key: const ValueKey('conferma-salva'), onPressed: _errore == null ? _conferma : null, child: const Text('Salva')),
      ],
    );
  }
}
