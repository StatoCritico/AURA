import 'package:flutter/material.dart';

import '../comuni.dart';
import 'contratti_api.dart';

/// «Importa i tipi di ruolo» (solo amministratore, Contratti → Tipi di ruolo): anteprima delle voci
/// che mancano nella tabella `tipi_ruolo` dell'archivio (tipi usati nei ruoli di Bitrix24 ed elenco
/// di riferimento con la fonte), scelta delle voci, conferma. Aggiunge solo righe nuove: nessuna
/// voce presente si modifica o si cancella (common/contratti/tipi_ruolo.py).
class ImportaTipiRuoloDialog extends StatefulWidget {
  const ImportaTipiRuoloDialog({super.key, required this.api});

  final ContrattiApi api;

  @override
  State<ImportaTipiRuoloDialog> createState() => _ImportaTipiRuoloDialogState();
}

class _ImportaTipiRuoloDialogState extends State<ImportaTipiRuoloDialog> {
  late final Future<Map<String, dynamic>> _anteprima = widget.api.importaTipiRuolo().then((a) {
    _scelti.addAll([for (final v in _voci(a)) '${v['nome']}']);
    return a;
  });
  final _scelti = <String>{};
  bool _invio = false;

  List<Map<String, dynamic>> _voci(Map<String, dynamic> a) => (a['voci'] as List? ?? const []).cast<Map<String, dynamic>>();

  Future<void> _conferma() async {
    setState(() => _invio = true);
    try {
      final esito = await widget.api.importaTipiRuolo(conferma: true, nomi: _scelti.toList());
      if (!mounted) return;
      mostraMessaggio(context, 'Tipi di ruolo aggiunti: ${esito['aggiunti']}');
      Navigator.pop(context, true);
    } catch (e) {
      if (!mounted) return;
      setState(() => _invio = false);
      mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) => FutureBuilder<Map<String, dynamic>>(
        future: _anteprima,
        builder: (context, snap) {
          final a = snap.data;
          final voci = a == null ? const <Map<String, dynamic>>[] : _voci(a);
          final importabile = a?['importabile'] == true;
          final colonne = a?['colonne'] as Map<String, dynamic>?;
          return AlertDialog(
            title: const Text('Importa i tipi di ruolo'),
            content: SizedBox(
              width: 720,
              child: snap.connectionState != ConnectionState.done
                  ? const SizedBox(height: 120, child: Center(child: CircularProgressIndicator()))
                  : snap.hasError
                      ? Text(snap.error.toString())
                      : Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
                          Text(
                            'Si aggiungono alla tabella tipi_ruolo dell\'archivio i tipi che mancano: quelli usati nei '
                            'ruoli dei contratti e quelli dell\'elenco di riferimento (la fonte è accanto a ciascuno). '
                            'Le voci già presenti (${a?['gia_presenti'] ?? 0}) non cambiano.',
                          ),
                          if (colonne != null)
                            Padding(
                              padding: const EdgeInsets.only(top: 6),
                              child: Text(
                                'Colonne trovate: nome = ${colonne['nome'] ?? '—'}, codice = ${colonne['codice'] ?? '—'}, '
                                'nomi in Bitrix24 = ${colonne['alias'] ?? '—'}, fonte = ${colonne['fonte'] ?? '—'}',
                                style: Theme.of(context).textTheme.bodySmall,
                              ),
                            ),
                          if (!importabile)
                            Padding(
                              padding: const EdgeInsets.only(top: 12),
                              child: Text('${a?['motivo'] ?? ''}', style: TextStyle(color: Theme.of(context).colorScheme.error)),
                            ),
                          const SizedBox(height: 8),
                          if (voci.isEmpty)
                            const Text('Nessun tipo di ruolo da aggiungere: la tabella è completa.')
                          else
                            Flexible(
                              child: ListView(shrinkWrap: true, children: [
                                for (final v in voci)
                                  CheckboxListTile(
                                    dense: true,
                                    value: _scelti.contains('${v['nome']}'),
                                    onChanged: !importabile || _invio
                                        ? null
                                        : (s) => setState(() => s == true ? _scelti.add('${v['nome']}') : _scelti.remove('${v['nome']}')),
                                    title: Text('${v['codice'] ?? ''} – ${v['nome']}'),
                                    subtitle: Text([
                                      v['stato'],
                                      if ((v['ruoli'] ?? 0) != 0) 'usato in ${v['ruoli']} ruoli',
                                      if (v['fonte'] != null) 'fonte: ${v['fonte']}',
                                    ].join(' · ')),
                                  ),
                              ]),
                            ),
                        ]),
            ),
            actions: [
              TextButton(onPressed: _invio ? null : () => Navigator.pop(context, false), child: const Text('Annulla')),
              FilledButton(
                onPressed: importabile && _scelti.isNotEmpty && !_invio ? _conferma : null,
                child: Text('Aggiungi ${_scelti.length} tipi di ruolo'),
              ),
            ],
          );
        },
      );
}
