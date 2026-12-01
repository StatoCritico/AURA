import 'package:flutter/material.dart';

import '../comuni.dart';
import '../permessi.dart';
import 'api_patrimonio.dart';
import 'navigazione.dart';
import 'scheda_sintetica.dart';

/// Vista "Scheda singola": tutti i campi di una riga, modificabili, e gli elementi collegati
/// (comuni e sedi di un ambito, padiglioni, unità catastali e visure di una sede...). In alto
/// si sceglie la riga ([onScegli]); [azioni] aggiunge pulsanti propri della pagina (per la sede:
/// "Apri catasto").
class SchedaSingola extends StatefulWidget {
  const SchedaSingola({
    super.key,
    required this.tabella,
    required this.id,
    required this.onScegli,
    this.filtri = const {},
    this.azioni,
  });

  final String tabella;
  final int? id;
  final ValueChanged<int?> onScegli;

  /// Filtri dell'elenco delle righe tra cui scegliere (categoria superiore, sottopagina).
  final Map<String, String> filtri;
  final List<Widget> Function(BuildContext context, Map<String, dynamic> riga)? azioni;

  @override
  State<SchedaSingola> createState() => _SchedaSingolaState();
}

class _SchedaSingolaState extends State<SchedaSingola> {
  late final ApiPatrimonio _ap = ApiPatrimonio(apiDi(context));
  List<ColonnaPatrimonio> _colonne = const [];
  List<Voce> _scelta = const [];
  final Map<String, List<Voce>> _vociRif = {};
  Map<String, dynamic>? _dati;
  final Map<String, TextEditingController> _testi = {};
  final Map<String, Object?> _cambiati = {};
  bool _carico = true;
  bool _salvo = false;
  String? _errore;

  @override
  void initState() {
    super.initState();
    _carica();
  }

  @override
  void didUpdateWidget(SchedaSingola vecchio) {
    super.didUpdateWidget(vecchio);
    if (vecchio.id != widget.id || vecchio.tabella != widget.tabella || '${vecchio.filtri}' != '${widget.filtri}') {
      _carica();
    }
  }

  @override
  void dispose() {
    for (final c in _testi.values) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _carica() async {
    setState(() {
      _carico = true;
      _errore = null;
    });
    try {
      final colonne = await _ap.colonne(widget.tabella);
      final scelta = await _ap.voci(widget.tabella, filtri: widget.filtri);
      for (final c in colonne.where((c) => c.tipo == 'rif' && !c.solaLettura)) {
        _vociRif[c.campo] ??= await _ap.voci(c.rif!);
      }
      final dati = widget.id == null ? null : await _ap.scheda(widget.tabella, widget.id!);
      if (!mounted) return;
      final riga = (dati?['riga'] as Map<String, dynamic>?) ?? const {};
      for (final c in colonne) {
        (_testi[c.campo] ??= TextEditingController()).text = _testo(c, riga[c.campo]);
      }
      setState(() {
        _colonne = colonne;
        _scelta = scelta;
        _dati = dati;
        _cambiati.clear();
        _carico = false;
      });
    } catch (e) {
      if (mounted) {
        setState(() {
          _errore = '$e';
          _carico = false;
        });
      }
    }
  }

  String _testo(ColonnaPatrimonio c, Object? v) {
    if (v == null) return '';
    if (c.tipo == 'numero' && v is num) return v.toString().replaceAll('.', ',');
    if (c.tipo == 'booleano') return v == true ? 'sì' : 'no';
    return v.toString();
  }

  Future<void> _salva() async {
    setState(() => _salvo = true);
    try {
      await _ap.modifica(widget.tabella, widget.id!, Map.of(_cambiati));
      if (!mounted) return;
      mostraMessaggio(context, 'Scheda salvata');
      await _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _salvo = false);
    }
  }

  Widget _campo(ColonnaPatrimonio c, Map<String, dynamic> riga, Map<String, dynamic> etichette) {
    final etichetta = c.obbligatoria ? '${c.etichetta} *' : c.etichetta;
    if (c.solaLettura || soloConsultazione(context)) {
      final nomi = etichette[c.campo] as Map<String, dynamic>?;
      final Object? v = c.tipo == 'rif' ? (nomi?['${riga[c.campo]}'] ?? riga[c.campo]) : riga[c.campo];
      return InputDecorator(
        decoration: InputDecoration(labelText: etichetta, border: InputBorder.none),
        child: Text(v == null ? '—' : _testo(c, v)),
      );
    }
    switch (c.tipo) {
      case 'booleano':
      case 'scelta':
        final opzioni = c.tipo == 'booleano' ? const ['sì', 'no'] : c.opzioni;
        final attuale = _cambiati.containsKey(c.campo)
            ? (_cambiati[c.campo] is bool ? (_cambiati[c.campo] == true ? 'sì' : 'no') : _cambiati[c.campo] as String?)
            : (_testo(c, riga[c.campo]).isEmpty ? null : _testo(c, riga[c.campo]));
        return DropdownButtonFormField<String>(
          key: ValueKey('${c.campo}-${widget.id}-${identityHashCode(_dati)}'),
          initialValue: opzioni.contains(attuale) ? attuale : null,
          decoration: InputDecoration(labelText: etichetta),
          items: [
            const DropdownMenuItem<String>(value: null, child: Text('—')),
            for (final o in opzioni) DropdownMenuItem(value: o, child: Text(o)),
          ],
          onChanged: (v) => setState(() => _cambiati[c.campo] = c.tipo == 'booleano' ? (v == null ? null : v == 'sì') : v),
        );
      case 'rif':
        final voci = _vociRif[c.campo] ?? const <Voce>[];
        final attuale = _cambiati.containsKey(c.campo) ? _cambiati[c.campo] as int? : riga[c.campo] as int?;
        return DropdownMenu<int?>(
          key: ValueKey('${c.campo}-${widget.id}-${identityHashCode(_dati)}'),
          initialSelection: attuale,
          label: Text(etichetta),
          expandedInsets: EdgeInsets.zero,
          enableFilter: true,
          requestFocusOnTap: true,
          menuHeight: 320,
          dropdownMenuEntries: [
            const DropdownMenuEntry<int?>(value: null, label: '—'),
            for (final v in voci) DropdownMenuEntry<int?>(value: v.id, label: v.etichetta),
          ],
          onSelected: (v) => setState(() => _cambiati[c.campo] = v),
        );
      default:
        return TextField(
          controller: _testi[c.campo],
          maxLines: c.tipo == 'testo_lungo' ? 3 : 1,
          decoration: InputDecoration(
              labelText: etichetta, helperText: c.tipo == 'data' ? 'gg/mm/aaaa' : null),
          onChanged: (v) => setState(() => _cambiati[c.campo] = v),
        );
    }
  }

  void _apriCollegato(String tabella, int id) {
    if (tabella == 'sedi') {
      mostraSchedaSintetica(context, id);
    } else {
      navigatoreDi(context).vai(tabella, id: id);
    }
  }

  @override
  Widget build(BuildContext context) {
    final scelta = Padding(
      padding: const EdgeInsets.fromLTRB(16, 12, 16, 0),
      child: Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        DropdownMenu<int>(
          key: ValueKey('scelta-${widget.id}-${_scelta.length}'),
          width: 420,
          initialSelection: widget.id,
          label: Text('${titoliTabelle[widget.tabella]?.$1 ?? 'Riga'} da aprire'),
          enableFilter: true,
          requestFocusOnTap: true,
          menuHeight: 360,
          dropdownMenuEntries: [for (final v in _scelta) DropdownMenuEntry(value: v.id, label: v.etichetta)],
          onSelected: widget.onScegli,
        ),
        if (_dati != null && widget.azioni != null) ...widget.azioni!(context, _dati!['riga'] as Map<String, dynamic>),
        // AURA: con «Mostra» (sola consultazione) visibile ma disattivato
        if (_dati != null)
          AzioneModifica(
            child: FilledButton.icon(
              onPressed: _cambiati.isEmpty || _salvo ? null : _salva,
              icon: const Icon(Icons.save_outlined),
              label: const Text('Salva'),
            ),
          ),
      ]),
    );
    Widget corpo;
    if (_carico) {
      corpo = const Center(child: CircularProgressIndicator(semanticsLabel: 'Caricamento in corso'));
    } else if (_errore != null) {
      corpo = Center(child: Text(_errore!));
    } else if (_dati == null) {
      corpo = const Center(child: Text('Scegli una riga qui sopra o fai doppio clic su una riga dell\'elenco.'));
    } else {
      final riga = _dati!['riga'] as Map<String, dynamic>;
      final etichette = _dati!['etichette'] as Map<String, dynamic>;
      final collegati = _dati!['collegati'] as Map<String, dynamic>;
      corpo = ListView(padding: const EdgeInsets.all(16), children: [
        Text(_dati!['etichetta'].toString(), style: Theme.of(context).textTheme.titleLarge),
        const SizedBox(height: 12),
        Wrap(spacing: 16, runSpacing: 12, children: [
          for (final c in _colonne.where((c) => c.tipo != 'json'))
            SizedBox(width: c.tipo == 'testo_lungo' ? 576 : 280, child: _campo(c, riga, etichette)),
        ]),
        for (final e in collegati.entries) ...[
          const SizedBox(height: 20),
          Text('${titoliTabelle[e.key]?.$2 ?? e.key} (${(e.value as List).length})',
              style: Theme.of(context).textTheme.titleSmall),
          const SizedBox(height: 6),
          Wrap(spacing: 8, runSpacing: 8, children: [
            for (final v in (e.value as List).cast<Map<String, dynamic>>())
              ActionChip(
                avatar: Icon(e.key == 'sedi' ? Icons.info_outline : Icons.arrow_forward, size: 18),
                label: Text(v['etichetta'].toString()),
                onPressed: () => _apriCollegato(e.key, v['id'] as int),
              ),
          ]),
        ],
      ]);
    }
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [scelta, Expanded(child: corpo)]);
  }
}
