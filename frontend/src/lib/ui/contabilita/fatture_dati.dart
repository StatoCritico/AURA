import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../comuni.dart';
import 'comune.dart';
import 'fatture_comuni.dart';

/// Dati essenziali di una fattura: conferma di quelli letti da un PDF, correzione, o fattura scritta a mano.
class ModuloDatiFattura extends StatefulWidget {
  const ModuloDatiFattura({super.key, required this.api, this.fattura, this.contrattoId, required this.fatto, this.etichetta = 'Salva'});

  final ApiClient api;

  /// Null: fattura nuova.
  final Map<String, dynamic>? fattura;
  final int? contrattoId;
  final String etichetta;
  final ValueChanged<Map<String, dynamic>> fatto;

  @override
  State<ModuloDatiFattura> createState() => ModuloDatiFatturaState();
}

class ModuloDatiFatturaState extends State<ModuloDatiFattura> {
  static const _testi = ['numero', 'fornitore', 'fornitore_piva', 'cig', 'cup', 'causale', 'imponibile', 'iva', 'totale', 'ritenuta'];
  late final Map<String, TextEditingController> _c;
  late String _tipo;
  String? _data, _scadenza, _errore;
  bool? _scissione;
  bool _lavoro = false;

  Map<String, dynamic> get _f => widget.fattura ?? const {};

  @override
  void initState() {
    super.initState();
    _c = {for (final k in _testi) k: TextEditingController(text: _iniziale(k))};
    _tipo = '${_f['tipo_documento'] ?? 'TD01'}';
    _data = _f['data'] as String?;
    _scadenza = (_f['dati'] as Map?)?['scadenza_fonte'] == 'utente' ? _f['data_scadenza'] as String? : null;
    _scissione = _f['split_payment'] as bool?;
  }

  String _iniziale(String k) {
    final v = _f[k];
    if (v is List) return v.join(', ');
    return const ['imponibile', 'iva', 'totale', 'ritenuta'].contains(k) ? inCasella(v) : '${v ?? ''}';
  }

  @override
  void dispose() {
    for (final c in _c.values) {
      c.dispose();
    }
    super.dispose();
  }

  String? _testo(String k) => _c[k]!.text.trim().isEmpty ? null : _c[k]!.text.trim();
  String? _importo(String k) => _testo(k) == null ? null : numeroApi(_c[k]!.text);
  List<String> _codici(String k) => [for (final x in _c[k]!.text.split(RegExp(r'[\s,;]+'))) if (x.isNotEmpty) x];

  Future<void> salva({bool conferma = false}) async {
    final mancano = [
      if (_testo('numero') == null) 'numero',
      if (_data == null) 'data',
      if (_testo('fornitore') == null) 'fornitore',
      for (final k in ['imponibile', 'iva', 'totale']) if (_testo(k) == null) nomiCampi[k]!,
    ];
    if (mancano.isNotEmpty) {
      setState(() => _errore = 'Mancano: ${mancano.join(', ')}');
      return;
    }
    setState(() {
      _lavoro = true;
      _errore = null;
    });
    final corpo = {
      'tipo_documento': _tipo, 'numero': _testo('numero'), 'data': _data, 'fornitore': _testo('fornitore'), 'fornitore_piva': _testo('fornitore_piva'),
      'causale': _testo('causale'), 'cig': _codici('cig'), 'cup': _codici('cup'), 'imponibile': _importo('imponibile'), 'iva': _importo('iva'),
      'totale': _importo('totale'), 'ritenuta': _importo('ritenuta'), 'split_payment': _scissione, 'data_scadenza': _scadenza,
      if (conferma) 'conferma_differenze': true,
      if (widget.contrattoId != null) 'contratto_id': widget.contrattoId, //
    };
    try {
      final r = widget.fattura == null ? await widget.api.post(percorsoFatture, corpo) : await widget.api.put('$percorsoFatture/${_f['id']}', corpo);
      if (mounted) widget.fatto(r as Map<String, dynamic>);
    } on ApiException catch (e) {
      if (!mounted) return;
      final dettaglio = e.corpo is Map ? (e.corpo as Map)['detail'] : null;
      if (e.status == 409 && dettaglio is Map && dettaglio['conferma'] == true) {
        setState(() => _lavoro = false);
        if (await _chiedi('$e') && mounted) await salva(conferma: true);
        return;
      }
      setState(() => _errore = '$e');
    } catch (e) {
      if (mounted) setState(() => _errore = '$e');
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  Future<bool> _chiedi(String testo) => conferma(context, 'Salvare lo stesso?', '$testo. Se nel documento è proprio scritto così, conferma.');

  Widget _campo(String k, String etichetta, {double larghezza = 190, bool numero = false, String? aiuto}) {
    final lettura = ((_f['dati'] as Map?)?['lettura'] as Map?) ?? const {};
    final fonte = (lettura['fonti'] as Map?)?[k];
    final modello = ((lettura['dal_modello'] as List?) ?? const []).contains(k);
    final manca = ((lettura['mancano'] as List?) ?? const []).contains(k) && _f['da_confermare'] == true;
    return ConstrainedBox(
      constraints: BoxConstraints(maxWidth: larghezza),
      child: TextField(
        key: ValueKey('campo-$k'),
        controller: _c[k],
        keyboardType: numero ? const TextInputType.numberWithOptions(decimal: true) : null,
        maxLines: k == 'causale' ? 3 : 1,
        minLines: 1,
        decoration: InputDecoration(
          labelText: etichetta,
          isDense: true,
          suffixText: numero ? '€' : null,
          helperText: fonte != null ? '${modello ? 'Proposto dall\'IA, nel PDF' : 'Nel PDF'}: «$fonte»' : (manca ? 'Non trovato nel PDF' : aiuto),
          helperMaxLines: 3,
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisSize: MainAxisSize.min, children: [
        Wrap(spacing: 12, runSpacing: 14, children: [
          DropdownMenu<String>(
            label: const Text('Tipo'),
            initialSelection: _tipo,
            width: 250,
            requestFocusOnTap: false,
            dropdownMenuEntries: [
              const DropdownMenuEntry(value: 'TD01', label: 'Fattura'),
              const DropdownMenuEntry(value: 'TD02', label: 'Acconto o anticipazione'),
              const DropdownMenuEntry(value: 'TD04', label: 'Nota di credito'),
              const DropdownMenuEntry(value: 'TD06', label: 'Parcella'),
              if (!const ['TD01', 'TD02', 'TD04', 'TD06'].contains(_tipo)) DropdownMenuEntry(value: _tipo, label: '${_f['tipo'] ?? _tipo}'),
            ],
            onSelected: (v) => setState(() => _tipo = v ?? 'TD01'),
          ),
          _campo('numero', 'Numero'),
          CampoData(etichetta: 'Data', valore: _data, obbligatoria: true, suCambio: (v) => setState(() => _data = v)),
          _campo('fornitore', 'Fornitore', larghezza: 392),
          _campo('fornitore_piva', 'Partita IVA', aiuto: 'Con la sigla del paese se è estera'),
          _campo('imponibile', 'Imponibile', numero: true),
          _campo('iva', 'IVA', numero: true, aiuto: '0 se non c\'è'),
          _campo('totale', 'Totale', numero: true),
          _campo('ritenuta', 'Ritenuta d\'acconto', numero: true),
          _campo('cig', 'CIG', larghezza: 250, aiuto: 'Più codici: separali con una virgola'),
          _campo('cup', 'CUP', larghezza: 250),
          CampoData(etichetta: 'Scadenza', valore: _scadenza, suCambio: (v) => setState(() => _scadenza = v)),
          _campo('causale', 'Causale', larghezza: 594),
        ]),
        const SizedBox(height: 12),
        const Text('IVA in scissione dei pagamenti (la versa l\'ente all\'Erario)'),
        const SizedBox(height: 4),
        SegmentedButton<bool>(
          emptySelectionAllowed: true,
          segments: const [ButtonSegment(value: true, label: Text('Sì')), ButtonSegment(value: false, label: Text('No'))],
          selected: {?_scissione},
          onSelectionChanged: (v) => setState(() => _scissione = v.isEmpty ? null : v.first),
        ),
        if (_errore != null)
          Padding(
            padding: const EdgeInsets.only(top: 12),
            child: Semantics(liveRegion: true, child: Text(_errore!, style: TextStyle(color: Theme.of(context).colorScheme.error))),
          ),
        const SizedBox(height: 16),
        FilledButton.icon(
          key: const ValueKey('salva-dati'),
          onPressed: _lavoro ? null : salva,
          icon: const Icon(Icons.check),
          label: Text(widget.etichetta),
        ),
      ]);
}

/// Fattura scritta a mano, in una finestra.
class FinestraDatiFattura extends StatelessWidget {
  const FinestraDatiFattura({super.key, required this.api, this.fattura, this.contrattoId});

  final ApiClient api;
  final Map<String, dynamic>? fattura;
  final int? contrattoId;

  @override
  Widget build(BuildContext context) => AlertDialog(
        insetPadding: const EdgeInsets.symmetric(horizontal: 12, vertical: 24),
        title: Text(fattura == null ? 'Fattura scritta a mano' : 'Dati della fattura'),
        content: SizedBox(
          width: 620,
          child: SingleChildScrollView(
            child: Padding(
              padding: const EdgeInsets.only(top: 6),
              child: ModuloDatiFattura(api: api, fattura: fattura, contrattoId: contrattoId, fatto: (r) => Navigator.pop(context, r)),
            ),
          ),
        ),
        actions: [TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla'))],
      );
}

/// Termini di pagamento, tolleranza delle quadrature e partita IVA dell'ente.
class FinestraImpostazioni extends StatefulWidget {
  const FinestraImpostazioni({super.key, required this.api});

  final ApiClient api;

  @override
  State<FinestraImpostazioni> createState() => _FinestraImpostazioniState();
}

class _FinestraImpostazioniState extends State<FinestraImpostazioni> {
  final _giorni = TextEditingController(), _tolleranza = TextEditingController(), _piva = TextEditingController();
  bool _fineMese = true, _dalFile = false;
  String? _errore;

  @override
  void initState() {
    super.initState();
    widget.api.get('$percorsoFatture/impostazioni').then((r) {
      if (!mounted) return;
      setState(() {
        _giorni.text = '${r['giorni_pagamento']}';
        _tolleranza.text = inCasella(r['tolleranza']);
        _piva.text = '${r['partita_iva'] ?? ''}';
        _fineMese = r['fine_mese'] == true;
        _dalFile = r['scadenza_dal_file'] == true;
      });
    }, onError: (Object e) {
      if (mounted) setState(() => _errore = '$e');
    });
  }

  @override
  void dispose() {
    for (final c in [_giorni, _tolleranza, _piva]) {
      c.dispose();
    }
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => FinestraModulo(
        titolo: 'Termini di pagamento e tolleranza',
        salva: () => widget.api.put('$percorsoFatture/impostazioni', {
          'giorni_pagamento': _giorni.text.trim(), 'tolleranza': numeroApi(_tolleranza.text), 'partita_iva': _piva.text.trim(), //
          'fine_mese': _fineMese, 'scadenza_dal_file': _dalFile, //
        }),
        contenuto: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          if (_errore != null) Text(_errore!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
          TextField(
            key: const ValueKey('giorni'),
            controller: _giorni,
            keyboardType: TextInputType.number,
            decoration: const InputDecoration(
                labelText: 'Giorni per il pagamento',
                helperText: 'Dalla data della fattura: 60 per gli enti sanitari, 30 per gli altri (art. 4 D.Lgs. 231/2002). Per i lavori il termine '
                    'decorre dal SAL: se serve scrivi la scadenza nella singola fattura.',
                helperMaxLines: 6),
          ),
          CheckboxListTile(
            key: const ValueKey('fine-mese'),
            contentPadding: EdgeInsets.zero,
            controlAffinity: ListTileControlAffinity.leading,
            title: const Text('Porta la scadenza a fine mese'),
            value: _fineMese,
            onChanged: (v) => setState(() => _fineMese = v ?? false),
          ),
          CheckboxListTile(
            key: const ValueKey('dal-file'),
            contentPadding: EdgeInsets.zero,
            controlAffinity: ListTileControlAffinity.leading,
            title: const Text('Se il fornitore ha scritto una scadenza, usa quella'),
            value: _dalFile,
            onChanged: (v) => setState(() => _dalFile = v ?? false),
          ),
          const SizedBox(height: 16),
          TextField(
            controller: _tolleranza,
            keyboardType: const TextInputType.numberWithOptions(decimal: true),
            decoration: const InputDecoration(
                labelText: 'Tolleranza delle quadrature', suffixText: '€', helperText: 'Scarto ammesso fra fatture, certificati, SAL e quadro economico', helperMaxLines: 3),
          ),
          const SizedBox(height: 16),
          TextField(
            controller: _piva,
            decoration: const InputDecoration(
                labelText: 'Partita IVA dell\'ente', helperText: 'Serve a riconoscere le fatture intestate ad altri e a leggere meglio i PDF', helperMaxLines: 3),
          ),
        ]),
      );
}
