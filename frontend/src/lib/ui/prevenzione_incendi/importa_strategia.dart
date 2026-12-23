import 'package:flutter/material.dart';
import 'package:pointer_interceptor/pointer_interceptor.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../../util/download.dart';
import '../../util/scelta_file.dart';

const _percorso = '/api/v1/prevenzione-incendi/strategia';

/// Pulsante «Importa da Excel» della strategia antincendio: carica la cartella compilata (un foglio per tabella), mostra
/// l'anteprima e salva solo alla conferma. Accanto, il modello vuoto da compilare.
class BottoneImportaStrategia extends StatelessWidget {
  const BottoneImportaStrategia({super.key, this.suImportato, this.scegli, this.scarica});

  final VoidCallback? suImportato;

  /// Per le prove: file al posto della finestra di scelta, e scaricamento del modello.
  final Future<FileScelto?> Function()? scegli;
  final Future<void> Function()? scarica;

  @override
  Widget build(BuildContext context) => Row(mainAxisSize: MainAxisSize.min, children: [
        OutlinedButton.icon(
          key: const ValueKey('importa-strategia'),
          icon: const Icon(Icons.upload_file_outlined),
          label: Text(MediaQuery.sizeOf(context).width < 600 ? 'Importa' : 'Importa da Excel'), // sul telefono non ci sta
          onPressed: () async {
            final file = await (scegli?.call() ?? scegliFile(const ['xlsx', 'xls', 'xlsm']));
            if (file == null || !context.mounted) return;
            final api = context.read<ApiClient>();
            final fatto = await showDialog<bool>(
              context: context,
              barrierDismissible: false,
              builder: (_) => PointerInterceptor(child: FinestraImportaStrategia(api: api, file: file)),
            );
            if (fatto == true) suImportato?.call();
          },
        ),
        IconButton(
          key: const ValueKey('modello-strategia'),
          icon: const Icon(Icons.download_outlined),
          tooltip: 'Scarica il modello Excel da compilare',
          onPressed: scarica ??
              () => salvaFile(context.read<ApiClient>(), '$_percorso/modello.xlsx', 'strategia_antincendio_modello.xlsx'),
        ),
      ]);
}

class FinestraImportaStrategia extends StatefulWidget {
  const FinestraImportaStrategia({super.key, required this.api, required this.file});

  final ApiClient api;
  final FileScelto file;

  @override
  State<FinestraImportaStrategia> createState() => _FinestraImportaStrategiaState();
}

class _FinestraImportaStrategiaState extends State<FinestraImportaStrategia> {
  static const _massimo = 100; // righe da controllare elencate

  Map<String, dynamic>? _esito;
  String? _errore;
  bool _lavoro = false;

  @override
  void initState() {
    super.initState();
    _invia(false);
  }

  Future<void> _invia(bool conferma) async {
    setState(() {
      _lavoro = true;
      _errore = null;
    });
    try {
      final r = await widget.api.postMultipart(
        '$_percorso/importa',
        campi: {'conferma': conferma ? '1' : '0'},
        campoFile: 'file',
        bytes: widget.file.bytes,
        nomeFile: widget.file.name,
      ) as Map<String, dynamic>;
      if (mounted) setState(() => _esito = r);
    } catch (e) {
      if (mounted) setState(() => _errore = '$e');
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  static List<Map<String, dynamic>> _elenco(Object? v) => ((v as List?) ?? const []).cast<Map<String, dynamic>>();

  /// «3 nuove · 1 da aggiornare · 2 scartate»: solo le voci che ci sono.
  static String _riassunto(Map<String, dynamic> c, bool applicata) {
    final voci = [
      for (final (k, uno, tanti) in [
        ('nuove', 'nuova', 'nuove'),
        ('aggiornate', applicata ? 'aggiornata' : 'da aggiornare', applicata ? 'aggiornate' : 'da aggiornare'),
        ('invariate', 'uguale', 'uguali'),
        ('sede_da_indicare', 'con la sede da indicare', 'con la sede da indicare'),
        ('scartate', 'scartata', 'scartate'),
      ])
        if ((c[k] ?? 0) as num != 0) '${c[k]} ${c[k] == 1 ? uno : tanti}',
    ];
    return voci.isEmpty ? 'nessuna riga' : voci.join(' · ');
  }

  @override
  Widget build(BuildContext context) {
    final e = _esito;
    final tema = Theme.of(context);
    final applicata = e?['applicata'] == true;
    final c = (e?['conteggi'] as Map<String, dynamic>?) ?? const {};
    final daSalvare = ((c['nuove'] ?? 0) as num) + ((c['aggiornate'] ?? 0) as num);
    final senzaSede = _elenco(e?['sedi_da_indicare']);
    final righe = _elenco(e?['righe']);
    final problemi = [
      for (final r in righe)
        if (r['esito'] == 'scartate' || (r['avvisi'] as List? ?? const []).isNotEmpty) r,
    ];
    final ignorati = [...?(e?['fogli_ignorati'] as List?), ...?(e?['colonne_ignorate'] as List?)];
    Widget titolo(String t) =>
        Padding(padding: const EdgeInsets.only(top: 12, bottom: 4), child: Text(t, style: tema.textTheme.titleSmall));
    return AlertDialog(
      title: Text(applicata ? 'Importazione completata' : 'Importa ${widget.file.name}'),
      content: SizedBox(
        width: 720,
        child: SingleChildScrollView(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisSize: MainAxisSize.min, children: [
            if (_lavoro) const LinearProgressIndicator(),
            if (_errore != null) Text(_errore!, style: TextStyle(color: tema.colorScheme.error)),
            if (e != null) ...[
              Text(_riassunto(c, applicata)),
              if (!applicata) const Text('Ancora niente è salvato. Le righe non elencate sotto sono a posto.'),
              titolo('Fogli'),
              for (final f in _elenco(e['fogli'])) Text('${f['foglio']}: ${_riassunto(f, applicata)}'),
              if (senzaSede.isNotEmpty) ...[
                titolo('Sede da indicare'),
                const Text('Scrivi il codice nella colonna Sede e ricarica il file: queste righe non si salvano.'),
                for (final r in senzaSede.take(_massimo))
                  Text('${r['foglio']} riga ${r['riga']}: ${r['nome']}'
                      '${r['codice'] == null ? '' : ' (codice «${r['codice']}» inesistente)'}'
                      '${(r['proposte'] as List? ?? const []).isEmpty ? '' : ' – forse ${(r['proposte'] as List).join(', ')}'}'),
                if (senzaSede.length > _massimo) Text('… e altre ${senzaSede.length - _massimo} righe'),
              ],
              if (problemi.isNotEmpty) ...[
                titolo('Da controllare'),
                for (final r in problemi.take(_massimo))
                  Text('${r['foglio']} riga ${r['riga']}, ${r['nome']}: '
                      '${[if (r['motivo'] != null) 'scartata, ${r['motivo']}', ...(r['avvisi'] as List? ?? const [])].join('; ')}'),
                if (problemi.length > _massimo) Text('… e altre ${problemi.length - _massimo} righe'),
              ],
              if (ignorati.isNotEmpty) ...[
                titolo('Fogli e colonne non riconosciuti'),
                Text(ignorati.join(', ')),
              ],
            ],
          ]),
        ),
      ),
      actions: [
        TextButton(
          onPressed: _lavoro ? null : () => Navigator.pop(context, applicata),
          child: Text(applicata ? 'Chiudi' : 'Annulla'),
        ),
        if (!applicata)
          FilledButton(
            key: const ValueKey('conferma-importa-strategia'),
            onPressed: _lavoro || e == null || daSalvare == 0 ? null : () => _invia(true),
            child: Text(daSalvare == 0 ? 'Importa' : 'Importa $daSalvare righe'),
          ),
      ],
    );
  }
}
