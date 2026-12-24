import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../../util/download.dart';
import '../permessi.dart';
import 'comune.dart';
import 'fatture.dart';
import 'fatture_comuni.dart';

/// Fatture da pagare in ordine di scadenza, con i totali per fascia.
class Scadenzario extends StatefulWidget {
  const Scadenzario({super.key, required this.contrattoId, required this.apri});

  final int? contrattoId;
  final Future<void> Function(String id) apri;

  @override
  State<Scadenzario> createState() => _ScadenzarioState();
}

class _ScadenzarioState extends State<Scadenzario> {
  Map<String, dynamic>? _r;
  Object? _errore;
  String? _fascia;

  Map<String, String> get _query => {if (widget.contrattoId != null) 'contratto_id': '${widget.contrattoId}'};

  @override
  void initState() {
    super.initState();
    _carica();
  }

  Future<void> _carica() async {
    try {
      final r = await context.read<ApiClient>().get('$percorsoFatture/scadenzario', query: _query) as Map<String, dynamic>;
      if (mounted) setState(() => _r = r);
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  static String _quando(Map<String, dynamic> f) {
    final g = f['giorni'] as int?;
    final fonte = f['scadenza_fonte'];
    final come = fonte == null || fonte == 'file' ? '' : ' ($fonte)';
    if (g == null) return 'scadenza non indicata';
    if (g < 0) return 'scaduta da ${-g} giorni$come';
    return g == 0 ? 'scade oggi$come' : 'scade il ${giorno(f['data_scadenza'])}, fra $g giorni$come';
  }

  @override
  Widget build(BuildContext context) {
    final r = _r;
    if (_errore != null) return Text('$_errore', style: TextStyle(color: Theme.of(context).colorScheme.error));
    if (r == null) return const LinearProgressIndicator();
    final fatture = (r['fatture'] as List).cast<Map<String, dynamic>>().where((f) => _fascia == null || f['fascia'] == _fascia).toList();
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        for (final f in (r['fasce'] as List).cast<Map<String, dynamic>>())
          ChoiceChip(
            label: Text('${f['nome']}: ${f['fatture']} · ${euro(f['importo'])} €'),
            selected: _fascia == f['codice'],
            onSelected: (v) => setState(() => _fascia = v ? '${f['codice']}' : null),
          ),
        AzioneModifica(
          child: OutlinedButton.icon(
              onPressed: () => salvaFile(context.read<ApiClient>(), '$percorsoFatture/scadenzario/esporta', 'scadenzario.xlsx', query: _query),
              icon: const Icon(Icons.download_outlined),
              label: const Text('Excel')),
        ),
      ]),
      const SizedBox(height: 8),
      Text('Fatture ricevute, verificate, contestate e liquidate non ancora pagate. I PDF da confermare non sono compresi.',
          style: Theme.of(context).textTheme.bodySmall),
      if (fatture.isEmpty) const Padding(padding: EdgeInsets.all(12), child: Text('Nessuna fattura da pagare.')),
      for (final f in fatture)
        RigaFattura(f, apri: () => widget.apri('${f['id']}'), aggiunta: '${_quando(f)} · da pagare ${euro(f['resta'])} €'),
      if ((r['totale'] as int) > (r['fatture'] as List).length)
        Text('Sono mostrate le prime ${(r['fatture'] as List).length} di ${r['totale']}: l\'esportazione le comprende tutte.'),
    ]);
  }
}
