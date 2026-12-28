import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../comune/tabella_lettura.dart';
import '../../api/api_client.dart';
import '../scarica_tabella.dart';

const percorsoEnergia = '/api/v1/energia';

/// Scheda energetica di una sede: le sezioni preparate dal server (common/energia/registro.py, `scheda_sede` di ogni
/// area), ciascuna con i suoi campi, la tabella e il pulsante che apre la scheda di Energia corrispondente.
class SchedaSedeEnergia extends StatefulWidget {
  const SchedaSedeEnergia({super.key, required this.sedeId, this.suApri});

  final int sedeId;
  final void Function(String scheda)? suApri;

  /// Chiave della scheda (permesso energia.CHIAVE) → etichetta nella barra.
  static const etichette = {
    'ape': 'APE',
    'diagnosi': 'Diagnosi',
    'interventi': 'Interventi',
    'autoproduzione': 'Autoproduzione',
    'officine': 'Officine',
    'clienti_nascosti': 'Clienti nascosti',
    'contatori': 'Contatori',
    'curve': 'Curve di carico',
    'utenze': 'Utenze',
    'cer': 'CER',
    'gse': 'GSE',
    'arera': 'ARERA',
    'rendicontazioni': 'Rendicontazioni',
    'collegamenti': 'Collegamenti',
  };

  @override
  State<SchedaSedeEnergia> createState() => _SchedaSedeEnergiaState();
}

class _SchedaSedeEnergiaState extends State<SchedaSedeEnergia> {
  late Future<Map<String, dynamic>> _dati = _carica();

  Future<Map<String, dynamic>> _carica() =>
      context.read<ApiClient>().get('$percorsoEnergia/sedi/${widget.sedeId}').then((r) => r as Map<String, dynamic>);

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    return FutureBuilder<Map<String, dynamic>>(
      future: _dati,
      builder: (context, s) {
        if (s.hasError) {
          return Center(
            child: Column(mainAxisSize: MainAxisSize.min, children: [
              Text('Scheda non disponibile: ${s.error}'),
              TextButton.icon(
                onPressed: () => setState(() => _dati = _carica()),
                icon: const Icon(Icons.refresh),
                label: const Text('Riprova'),
              ),
            ]),
          );
        }
        if (!s.hasData) return const Center(child: CircularProgressIndicator());
        final sede = s.data!['sede'] as Map<String, dynamic>;
        final sezioni = (s.data!['sezioni'] as List).cast<Map<String, dynamic>>();
        return ListView(padding: const EdgeInsets.fromLTRB(16, 12, 16, 16), children: [
          Padding(
            padding: const EdgeInsets.only(right: 48),
            child: Text('${sede['codice']} – ${sede['denominazione']}', style: tema.textTheme.titleMedium),
          ),
          Text([
            for (final k in ['indirizzo', 'comune'])
              if ('${sede[k] ?? ''}'.isNotEmpty) '${sede[k]}',
            sede['superficie_mq'] == null
                ? 'superficie non indicata'
                : 'superficie ${sede['superficie_tipo']} ${'${sede['superficie_mq']}'.replaceAll('.', ',')} m²',
          ].join(' · ')),
          const SizedBox(height: 8),
          if (sezioni.isEmpty) const Text('Nessun dato dell\'energia per questa sede.'),
          for (final z in sezioni) _sezione(tema, z),
        ]);
      },
    );
  }

  Widget _sezione(ThemeData tema, Map<String, dynamic> z) {
    final stato = '${z['stato']}';
    final (icona, colore) = switch (stato) {
      'ok' => (Icons.check_circle_outline, Colors.green.shade700),
      'attenzione' => (Icons.warning_amber_outlined, Colors.orange.shade800),
      'manca' => (Icons.error_outline, tema.colorScheme.error),
      _ => (Icons.info_outline, tema.colorScheme.onSurfaceVariant),
    };
    final colonne = (z['colonne'] as List).cast<String>();
    final righe = (z['righe'] as List).cast<List<dynamic>>();
    final etichetta = SchedaSedeEnergia.etichette['${z['scheda']}'];
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(children: [
            Icon(icona, color: colore, size: 20),
            const SizedBox(width: 8),
            Expanded(child: Text('${z['titolo']}', style: tema.textTheme.titleSmall)),
            if (righe.isNotEmpty) ScaricaTabella(titolo: '${z['titolo']}', compatto: true, intestazioni: colonne, righe: () => righe),
            if (widget.suApri != null && etichetta != null)
              TextButton(onPressed: () => widget.suApri!('${z['scheda']}'), child: Text('Apri $etichetta')),
          ]),
          if (z['messaggio'] != null) Text('${z['messaggio']}', style: TextStyle(color: colore)),
          if ((z['campi'] as List).isNotEmpty)
            Wrap(spacing: 24, runSpacing: 4, children: [
              for (final c in (z['campi'] as List).cast<Map<String, dynamic>>())
                Text.rich(TextSpan(children: [
                  TextSpan(text: '${c['etichetta']}: ', style: tema.textTheme.bodySmall),
                  TextSpan(text: '${c['valore']}'),
                ])),
            ]),
          if (righe.isNotEmpty)
            SingleChildScrollView(
              scrollDirection: Axis.horizontal,
              child: TabellaLettura(DataTable(
                headingRowHeight: 32,
                dataRowMinHeight: 28,
                dataRowMaxHeight: 44,
                columnSpacing: 20,
                columns: [for (final c in colonne) DataColumn(label: Text(c))],
                rows: [
                  for (final r in righe) DataRow(cells: [for (final v in r) DataCell(Text('$v'))]),
                ],
              )),
            ),
        ]),
      ),
    );
  }
}
