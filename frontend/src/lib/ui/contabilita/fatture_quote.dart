import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import 'comune.dart';
import 'fatture_comuni.dart';

class _Quota {
  _Quota({Map<String, dynamic>? q, String? importo}) : importo = TextEditingController(text: q == null ? importo ?? '' : inCasella(q['imponibile'])) {
    if (q == null) return;
    scelto.scegli({'id': q['contratto_id'], 'titolo': q['contratto']});
    ordine = q['ordine_id'] as String?;
    certificato = q['certificato_id'] as String?;
    voce = q['voce_quadro'] as String?;
  }

  final scelto = ContrattoScelto();
  final TextEditingController importo;
  String? ordine, certificato, voce;
  Map<String, dynamic>? scelte;

  void libera() {
    scelto.dispose();
    importo.dispose();
  }
}

/// Ripartizione dell'imponibile fra contratti, ordini di lavoro, certificati e voci del quadro economico.
class FinestraQuote extends StatefulWidget {
  const FinestraQuote({super.key, required this.api, required this.fattura});

  final ApiClient api;
  final Map<String, dynamic> fattura;

  @override
  State<FinestraQuote> createState() => _FinestraQuoteState();
}

class _FinestraQuoteState extends State<FinestraQuote> {
  final List<_Quota> _quote = [];

  @override
  void initState() {
    super.initState();
    for (final q in (widget.fattura['quote'] as List).cast<Map<String, dynamic>>()) {
      _aggiungi(_Quota(q: q));
    }
    final possibili = (widget.fattura['contratti_possibili'] as List? ?? const []).cast<Map<String, dynamic>>();
    if (_quote.isEmpty) {
      for (final p in possibili) {
        _aggiungi(_Quota()..scelto.scegli({'id': p['id'], 'titolo': p['contratto']}));
      }
    }
    if (_quote.isEmpty) _aggiungi(_Quota(importo: inCasella(widget.fattura['imponibile'])));
  }

  @override
  void dispose() {
    for (final q in _quote) {
      q.libera();
    }
    super.dispose();
  }

  void _aggiungi(_Quota q) {
    _quote.add(q);
    q.importo.addListener(() => mounted ? setState(() {}) : null);
    q.scelto.addListener(() {
      q.ordine = q.certificato = q.voce = null;
      _scelte(q);
    });
    if (q.scelto.id != null) _scelte(q);
  }

  Future<void> _scelte(_Quota q) async {
    final id = q.scelto.id;
    if (mounted) setState(() => q.scelte = null);
    if (id == null) return;
    try {
      final r = await widget.api.get('$percorsoFatture/contratto/$id/scelte') as Map<String, dynamic>;
      if (mounted && q.scelto.id == id) setState(() => q.scelte = r);
    } on ApiException {
      // la quota si può salvare lo stesso, senza OdL, certificato e voce
    }
  }

  double get _somma => [for (final q in _quote) double.tryParse(numeroApi(q.importo.text)) ?? 0].fold(0, (a, b) => a + b);

  Widget _menu(_Quota q, String chiave, String etichetta, String? valore, String campo, ValueChanged<String?> suCambio) {
    final voci = ((q.scelte?[chiave] as List?) ?? const []).cast<Map<String, dynamic>>();
    if (voci.isEmpty) return const SizedBox.shrink();
    return DropdownMenu<String?>(
      key: ValueKey('$chiave-${q.scelto.id}-$valore'),
      label: Text(etichetta),
      initialSelection: valore,
      width: 250,
      requestFocusOnTap: false,
      dropdownMenuEntries: [
        const DropdownMenuEntry(value: null, label: 'Nessuno'),
        for (final v in voci) DropdownMenuEntry(value: '${v[campo]}', label: '${v['nome']}'),
      ],
      onSelected: (v) => setState(() => suCambio(v)),
    );
  }

  @override
  Widget build(BuildContext context) {
    final imponibile = double.tryParse('${widget.fattura['imponibile']}') ?? 0;
    final resto = imponibile - _somma;
    return FinestraModulo(
      titolo: 'Contratti della fattura',
      larghezza: 640,
      salva: () async => await widget.api.put('$percorsoFatture/${widget.fattura['id']}/quote', {
        'quote': [
          for (final q in _quote)
            if (q.scelto.id != null)
              {'contratto_id': q.scelto.id, 'imponibile': numeroApi(q.importo.text), 'ordine_id': q.ordine, 'certificato_id': q.certificato, 'voce_quadro': q.voce},
        ],
      }),
      contenuto: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text('Imponibile ${euro(imponibile)} €. Dividilo se la fattura riguarda più contratti, più certificati o più voci del quadro economico.'),
        for (final (i, q) in _quote.indexed)
          Card(
            key: ObjectKey(q),
            margin: const EdgeInsets.only(top: 12),
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Wrap(spacing: 12, runSpacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
                ChangeNotifierProvider<ContrattoScelto>.value(value: q.scelto, child: const SceltaContratto(larghezza: 560)),
                SizedBox(
                  width: 180,
                  child: TextField(
                    key: ValueKey('quota-$i'),
                    controller: q.importo,
                    keyboardType: const TextInputType.numberWithOptions(decimal: true),
                    decoration: const InputDecoration(labelText: 'Imponibile', suffixText: '€', isDense: true),
                  ),
                ),
                _menu(q, 'certificati', 'Certificato di pagamento', q.certificato, 'id', (v) => q.certificato = v),
                _menu(q, 'ordini', 'Ordine di lavoro', q.ordine, 'id', (v) => q.ordine = v),
                _menu(q, 'voci', 'Voce del quadro economico', q.voce, 'codice', (v) => q.voce = v),
                IconButton(
                  icon: const Icon(Icons.delete_outline),
                  tooltip: 'Togli la quota',
                  onPressed: () => setState(() {
                    _quote.remove(q);
                    WidgetsBinding.instance.addPostFrameCallback((_) => q.libera());
                  }),
                ),
              ]),
            ),
          ),
        const SizedBox(height: 12),
        Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
          TextButton.icon(
              onPressed: () => setState(() => _aggiungi(_Quota(importo: resto > 0.004 ? euro(resto) : ''))), icon: const Icon(Icons.add), label: const Text('Aggiungi una quota')),
          if (resto.abs() > 0.004)
            Text(resto > 0 ? 'Restano ${euro(resto)} € da ripartire' : 'Le quote superano l\'imponibile di ${euro(-resto)} €',
                style: TextStyle(color: resto < 0 ? Theme.of(context).colorScheme.error : null)),
        ]),
      ]),
    );
  }
}

/// Cambio di stato, con il motivo per contestazione e rifiuto.
class FinestraStato extends StatefulWidget {
  const FinestraStato({super.key, required this.api, required this.fattura});

  final ApiClient api;
  final Map<String, dynamic> fattura;

  @override
  State<FinestraStato> createState() => _FinestraStatoState();
}

class _FinestraStatoState extends State<FinestraStato> {
  late String _stato;
  String? _causa;
  final _motivo = TextEditingController();

  @override
  void initState() {
    super.initState();
    _stato = '${widget.fattura['stato']}';
  }

  @override
  void dispose() {
    _motivo.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final cause = (widget.fattura['cause_rifiuto'] as Map).cast<String, dynamic>();
    return FinestraModulo(
      titolo: 'Stato della fattura',
      salva: () async => await widget.api.post('$percorsoFatture/${widget.fattura['id']}/stato', {'stato': _stato, 'causa': _causa, 'motivo': _motivo.text.trim()}),
      contenuto: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Wrap(spacing: 8, runSpacing: 4, children: [
          for (final s in nomiStati.entries)
            ChoiceChip(label: Text(s.value), selected: _stato == s.key, onSelected: (_) => setState(() => _stato = s.key)),
        ]),
        if (_stato == 'rifiutata') ...[
          const SizedBox(height: 12),
          const Text('Una fattura elettronica si rifiuta entro 15 giorni e solo per una di queste cause (D.M. 132/2020). Se l\'importo non torna con il SAL o con il '
              'certificato, contestala e chiedi una nota di credito.'),
          RadioGroup<String>(
            groupValue: _causa,
            onChanged: (v) => setState(() => _causa = v),
            child: Column(children: [
              for (final c in cause.entries) RadioListTile<String>(value: c.key, title: Text('${c.value}'), contentPadding: EdgeInsets.zero, dense: true),
            ]),
          ),
        ],
        if (_stato == 'contestata' || _stato == 'rifiutata') ...[
          const SizedBox(height: 12),
          TextField(
              key: const ValueKey('motivo'),
              controller: _motivo,
              maxLines: 3,
              minLines: 1,
              decoration: InputDecoration(labelText: _stato == 'contestata' ? 'Motivo' : 'Dettagli (facoltativi)')),
        ],
      ]),
    );
  }
}

/// Un mandato già emesso dalla ragioneria.
class FinestraPagamento extends StatefulWidget {
  const FinestraPagamento({super.key, required this.api, required this.fattura});

  final ApiClient api;
  final Map<String, dynamic> fattura;

  @override
  State<FinestraPagamento> createState() => _FinestraPagamentoState();
}

class _FinestraPagamentoState extends State<FinestraPagamento> {
  late final TextEditingController _importo;
  final _mandato = TextEditingController();
  late String? _data;

  @override
  void initState() {
    super.initState();
    final resta = num.tryParse('${widget.fattura['resta']}') ?? 0;
    _importo = TextEditingController(text: resta > 0 ? euro(resta) : '');
    final oggi = DateTime.now();
    _data = '${oggi.year}-${'${oggi.month}'.padLeft(2, '0')}-${'${oggi.day}'.padLeft(2, '0')}';
  }

  @override
  void dispose() {
    _importo.dispose();
    _mandato.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => FinestraModulo(
        titolo: 'Pagamento già disposto',
        salva: () async => await widget.api.post('$percorsoFatture/${widget.fattura['id']}/pagamenti',
            {'data': _data, 'importo': numeroApi(_importo.text), 'riferimento': _mandato.text.trim()}),
        contenuto: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          const Text('AURA annota il mandato emesso dalla ragioneria: non esegue pagamenti.'),
          const SizedBox(height: 12),
          Wrap(spacing: 12, runSpacing: 12, children: [
            CampoData(etichetta: 'Data', valore: _data, obbligatoria: true, suCambio: (v) => setState(() => _data = v)),
            SizedBox(
              width: 170,
              child: TextField(
                  key: const ValueKey('importo-pagamento'),
                  controller: _importo,
                  keyboardType: const TextInputType.numberWithOptions(decimal: true),
                  decoration: const InputDecoration(labelText: 'Importo', suffixText: '€', isDense: true)),
            ),
            SizedBox(width: 170, child: TextField(controller: _mandato, decoration: const InputDecoration(labelText: 'Numero del mandato', isDense: true))),
          ]),
        ]),
      );
}

/// Ciò che l'ufficio può aggiungere a una fattura elettronica: note, data di ricezione, scadenza.
class FinestraNote extends StatefulWidget {
  const FinestraNote({super.key, required this.api, required this.fattura});

  final ApiClient api;
  final Map<String, dynamic> fattura;

  @override
  State<FinestraNote> createState() => _FinestraNoteState();
}

class _FinestraNoteState extends State<FinestraNote> {
  late final TextEditingController _note;
  late String? _ricezione, _scadenza;

  @override
  void initState() {
    super.initState();
    _note = TextEditingController(text: '${widget.fattura['note'] ?? ''}');
    _ricezione = widget.fattura['data_ricezione'] as String?;
    _scadenza = widget.fattura['data_scadenza'] as String?;
  }

  @override
  void dispose() {
    _note.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => FinestraModulo(
        titolo: 'Note, ricezione e scadenza',
        salva: () async => await widget.api.put('$percorsoFatture/${widget.fattura['id']}', {
          'note': _note.text.trim(),
          'data_ricezione': _ricezione,
          if (_scadenza != widget.fattura['data_scadenza']) 'data_scadenza': _scadenza,
        }),
        contenuto: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Wrap(spacing: 12, runSpacing: 12, children: [
            CampoData(etichetta: 'Ricevuta il', valore: _ricezione, suCambio: (v) => setState(() => _ricezione = v)),
            CampoData(etichetta: 'Scadenza', valore: _scadenza, suCambio: (v) => setState(() => _scadenza = v)),
          ]),
          const SizedBox(height: 8),
          Text('Senza una scadenza scritta qui vale quella della fattura o il termine dell\'ente.', style: Theme.of(context).textTheme.bodySmall),
          const SizedBox(height: 12),
          TextField(controller: _note, maxLines: 5, minLines: 2, decoration: const InputDecoration(labelText: 'Note')),
        ]),
      );
}
