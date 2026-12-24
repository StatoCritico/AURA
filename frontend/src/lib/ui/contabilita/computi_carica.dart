import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../../util/scelta_file.dart';
import '../comuni.dart';
import 'comune.dart';
import 'lavori_comune.dart';

/// Anteprima di un file XPWE prima di archiviarlo: totale di AURA, confronto con quello della stampa, controlli.
class FinestraCarica extends StatefulWidget {
  const FinestraCarica({super.key, required this.api, required this.file, required this.ambito, this.contatore});

  final ApiClient api;
  final FileScelto file;
  final Map<String, String> ambito;
  final String? contatore;

  @override
  State<FinestraCarica> createState() => _FinestraCaricaState();
}

class _FinestraCaricaState extends State<FinestraCarica> {
  final _titolo = TextEditingController(), _atteso = TextEditingController();
  Map<String, dynamic>? _esito;
  String? _tipo, _errore;
  DateTime? _data;
  bool _lavoro = false;

  @override
  void initState() {
    super.initState();
    _invia(false);
  }

  @override
  void dispose() {
    _titolo.dispose();
    _atteso.dispose();
    super.dispose();
  }

  Future<void> _invia(bool conferma) async {
    setState(() {
      _lavoro = true;
      _errore = null;
    });
    try {
      final r = await widget.api.postMultipart('$baseContabilita/file',
          campi: {
            ...widget.ambito,
            'tipo': ?_tipo,
            if (_titolo.text.trim().isNotEmpty) 'titolo': _titolo.text.trim(),
            if (_data != null) 'data_documento': isoData(_data!),
            if (_atteso.text.trim().isNotEmpty) 'totale_atteso': numeroApi(_atteso.text),
            if (conferma) 'conferma': '1',
          },
          campoFile: 'file',
          bytes: widget.file.bytes,
          nomeFile: widget.file.name) as Map<String, dynamic>;
      if (!mounted) return;
      if (conferma) return Navigator.pop(context, true);
      setState(() {
        _esito = r;
        _tipo = '${r['tipo']}';
      });
    } catch (e) {
      if (mounted) setState(() => _errore = '$e');
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final r = (_esito?['riepilogo'] as Map?)?.cast<String, dynamic>();
    final confronto = (_esito?['confronto'] as Map?)?.cast<String, dynamic>();
    final colori = Theme.of(context).colorScheme;
    return FinestraLavori(
      titolo: [widget.file.name, ?widget.contatore].join(' – '),
      larghezza: 760,
      corpo: ListView(padding: const EdgeInsets.all(16), children: [
        if (_lavoro) const LinearProgressIndicator(),
        if (_errore != null) Semantics(liveRegion: true, child: Text(_errore!, style: TextStyle(color: colori.error))),
        if (r != null) ...[
          Text('${euro(r['totale'])} €', style: Theme.of(context).textTheme.headlineSmall),
          Text([
            'Totale lordo calcolato da AURA',
            '${r['numero_voci']} voci',
            '${r['numero_prezzi']} prezzi',
            if ('${r['programma'] ?? ''}'.isNotEmpty) 'scritto da ${r['programma']}',
            if (r['dal'] != null) 'misure dal ${giorno(r['dal'])} al ${giorno(r['al'])}',
          ].join(' · ')),
          if ((r['dati_generali'] as Map?)?['oggetto'] != null)
            Padding(padding: const EdgeInsets.only(top: 6), child: Text('${(r['dati_generali'] as Map)['oggetto']}', maxLines: 4, overflow: TextOverflow.ellipsis)),
          const SizedBox(height: 16),
          Wrap(spacing: 12, runSpacing: 12, crossAxisAlignment: WrapCrossAlignment.start, children: [
            Tendina<String>('Tipo di file', _tipo ?? 'computo', nomiTipoFile, (v) {
              _tipo = v;
              _invia(false);
            }, larghezza: 200),
            SizedBox(width: 300, child: TextField(controller: _titolo, decoration: const InputDecoration(labelText: 'Titolo (facoltativo)', isDense: true))),
            CasellaData('Data del documento', _data, (d) => setState(() => _data = d)),
          ]),
          const SizedBox(height: 16),
          Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
            CasellaNumero(_atteso, 'Totale stampato da PriMus', suffisso: '€', larghezza: 240),
            OutlinedButton(onPressed: _lavoro ? null : () => _invia(false), child: const Text('Confronta i totali')),
          ]),
          if (confronto != null)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Icon(confronto['uguale'] == true ? Icons.check_circle_outlined : Icons.error_outline,
                    color: confronto['uguale'] == true ? Colors.green.shade700 : colori.error),
                const SizedBox(width: 8),
                Expanded(child: Text('${confronto['messaggio']}')),
              ]),
            ),
          const SizedBox(height: 16),
          Text('Controlli', style: Theme.of(context).textTheme.titleMedium),
          const SizedBox(height: 4),
          ElencoAvvisi(elencoDi(_esito?['avvisi']), visibili: 12),
        ],
      ]),
      azioni: [
        TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Annulla')),
        FilledButton(onPressed: _lavoro || r == null ? null : () => _invia(true), child: const Text('Salva il file')),
      ],
    );
  }
}
