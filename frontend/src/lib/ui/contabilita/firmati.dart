import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../../util/download.dart';
import '../../util/scelta_file.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'comune.dart';
import 'liquidazione_comuni.dart';
import 'liquidazione_firma.dart' show firmatari;

/// Copie firmate di un SAL, di un certificato o di una revisione: AURA dà il documento, le firme si fanno fuori, qui si
/// ricarica il file firmato.
class FinestraFirmati extends StatefulWidget {
  const FinestraFirmati({super.key, required this.api, required this.tipo, required this.id, this.scegli});

  final ApiClient api;
  final String tipo, id;
  final Future<FileScelto?> Function()? scegli; // per i test

  @override
  State<FinestraFirmati> createState() => _FinestraFirmatiState();
}

class _FinestraFirmatiState extends State<FinestraFirmati> {
  Riga? _r;
  Object? _errore;
  bool _lavoro = false;

  static const _base = '$baseContabilita/firmati';

  @override
  void initState() {
    super.initState();
    _fai(() async => await widget.api.get('$_base/${widget.tipo}/${widget.id}') as Riga);
  }

  Future<void> _fai(Future<Riga?> Function() f) async {
    setState(() {
      _lavoro = true;
      _errore = null;
    });
    try {
      final r = await f();
      if (mounted) setState(() => _r = r ?? _r);
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  Future<void> _carica() async {
    final file = await (widget.scegli?.call() ?? scegliFile(const ['p7m', 'pdf']));
    if (file == null || !mounted) return;
    await _fai(() async =>
        await widget.api.postMultipart('$_base/${widget.tipo}/${widget.id}', campi: const {}, campoFile: 'file', bytes: file.bytes, nomeFile: file.name) as Riga);
  }

  Future<void> _archivia(Riga x) => _fai(() async {
        final r = await widget.api.post('$_base/file/${x['id']}/archivia') as Riga;
        if (mounted) mostraMessaggio(context, 'Salvato in ${r['percorso']}');
        return null;
      });

  Future<void> _elimina(Riga x) async {
    if (!await conferma(context, 'Eliminare la copia firmata?', 'Tolgo «${x['nome']}» da AURA.')) return;
    await _fai(() async {
      await widget.api.delete('$_base/file/${x['id']}');
      return await widget.api.get('$_base/${widget.tipo}/${widget.id}') as Riga;
    });
  }

  @override
  Widget build(BuildContext context) {
    final elenco = righe(_r?['firmati']), tema = Theme.of(context);
    return AlertDialog(
      title: const Text('Copie firmate'),
      content: SizedBox(
        width: 560,
        child: SingleChildScrollView(
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, spacing: 8, children: [
            if (_lavoro) const LinearProgressIndicator(),
            const Text('Scarica il PDF dal menu dei documenti, fallo firmare a tutti e carica qui il file firmato (PDF firmato o p7m).'),
            if (_r != null && elenco.isEmpty) const Text('Nessuna copia firmata.'),
            if (elenco.isNotEmpty)
              ScaricaTabella.mappe(titolo: 'Copie firmate', elenco: elenco, colonne: {
                'File': 'nome', 'Firmatari': firmatari, 'Caricato il': 'caricato_il', 'Caricato da': 'caricato_da',
              }),
            for (final x in elenco)
              ListTile(
                contentPadding: EdgeInsets.zero,
                title: Text('${x['nome']}'),
                subtitle: Text('${firmatari(x)}\nCaricato il ${quandoOra(x['caricato_il'])} da ${x['caricato_da'] ?? 'un utente'}'),
                trailing: AzioneModifica(
                  child: PopupMenuButton<String>(
                    tooltip: 'Azioni',
                    onSelected: (v) => switch (v) {
                      'scarica' => salvaFile(widget.api, '$_base/file/${x['id']}', '${x['nome']}'),
                      'archivia' => _archivia(x),
                      _ => _elimina(x),
                    },
                    itemBuilder: (_) => const [
                      PopupMenuItem(value: 'scarica', child: Text('Scarica')),
                      PopupMenuItem(value: 'archivia', child: Text('Salva nella cartella del contratto')),
                      PopupMenuItem(value: 'elimina', child: Text('Elimina')),
                    ],
                  ),
                ),
              ),
            if (elenco.isNotEmpty) Text('${_r!['avvertenza']}', style: tema.textTheme.bodySmall),
            if (_errore != null) Text('$_errore', style: TextStyle(color: tema.colorScheme.error)),
          ]),
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('Chiudi')),
        AzioneModifica(
          child: FilledButton.icon(
              key: const ValueKey('carica-firmato'), onPressed: _lavoro ? null : _carica, icon: const Icon(Icons.upload_file_outlined), label: const Text('Carica il firmato')),
        ),
      ],
    );
  }
}
