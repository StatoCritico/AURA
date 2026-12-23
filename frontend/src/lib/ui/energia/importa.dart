import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:pointer_interceptor/pointer_interceptor.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../../util/download.dart';
import '../../util/scelta_file.dart';
import '../comuni.dart';
import '../patrimonio/api_patrimonio.dart';
import 'scheda_sede.dart';

/// Pulsante «Importa da Excel o CSV» delle schede di Energia: carica il foglio dell'ufficio o un CSV, mostra l'anteprima, fa abbinare
/// le sedi che AURA non trova (codici vecchi, denominazioni) e salva solo alla conferma. Un impianto senza sede va sulla
/// sede del suo ambito, da associare poi in Autoproduzione.
class ImportaEnergia extends StatelessWidget {
  const ImportaEnergia({super.key, this.suImportato, this.scegli});

  final VoidCallback? suImportato;

  /// Per le prove: file al posto della finestra di scelta.
  final Future<FileScelto?> Function()? scegli;

  @override
  Widget build(BuildContext context) => Row(mainAxisSize: MainAxisSize.min, children: [
        OutlinedButton.icon(
          key: const ValueKey('importa-energia'),
          icon: const Icon(Icons.upload_file_outlined),
          label: Text(MediaQuery.sizeOf(context).width < 600 ? 'Importa' : 'Importa da Excel o CSV'), // sul telefono non ci sta
          onPressed: () async {
            final file = await (scegli?.call() ?? scegliFile(const ['xlsx', 'xls', 'xlsm', 'csv']));
            if (file == null || !context.mounted) return;
            final api = context.read<ApiClient>();
            final fatto = await showDialog<bool>(
              context: context,
              builder: (_) => PointerInterceptor(child: FinestraImporta(api: api, file: file)),
            );
            if (fatto == true) suImportato?.call();
          },
        ),
        IconButton(
          key: const ValueKey('modelli-csv'),
          icon: const Icon(Icons.download_outlined),
          tooltip: 'Scarica un modello CSV da compilare',
          onPressed: () => _modelli(context),
        ),
      ]);

  /// Le tabelle che l'utente può importare: un clic scarica il CSV con le colonne giuste.
  Future<void> _modelli(BuildContext context) async {
    final api = context.read<ApiClient>();
    try {
      final r = await api.get('$percorsoEnergia/importa') as Map<String, dynamic>;
      if (!context.mounted) return;
      final voci = (r['modelli_csv'] as List? ?? const []).cast<Map<String, dynamic>>();
      final scelta = await showDialog<String>(
        context: context,
        builder: (c) => PointerInterceptor(
          child: SimpleDialog(title: const Text('Modello CSV da compilare'), children: [
            for (final v in voci)
              SimpleDialogOption(onPressed: () => Navigator.pop(c, '${v['tabella']}'), child: Text('${v['nome']}')),
          ]),
        ),
      );
      if (scelta != null) await salvaFile(api, '$percorsoEnergia/importa/modello', '$scelta.csv', query: {'tabella': scelta});
    } catch (e) {
      if (context.mounted) mostraErrore(context, e);
    }
  }
}

class FinestraImporta extends StatefulWidget {
  const FinestraImporta({super.key, required this.api, required this.file});

  final ApiClient api;
  final FileScelto file;

  @override
  State<FinestraImporta> createState() => _FinestraImportaState();
}

class _FinestraImportaState extends State<FinestraImporta> {
  Map<String, dynamic>? _esito;
  String? _errore;
  bool _lavoro = false;
  final Map<String, int> _abbinati = {}; // riferimento → id della sede, o numero dell'ambito con il segno meno
  bool _soloVuoti = false;
  List<Voce> _sedi = const [];

  @override
  void initState() {
    super.initState();
    ApiPatrimonio(widget.api).voci('sedi').then((v) {
      if (mounted) setState(() => _sedi = v);
    }, onError: (_) {});
    _invia(false);
  }

  Future<void> _invia(bool conferma) async {
    setState(() {
      _lavoro = true;
      _errore = null;
    });
    try {
      final r = await widget.api.postMultipart(
        '$percorsoEnergia/importa',
        campi: {
          'conferma': conferma ? '1' : '0',
          'abbinamenti': jsonEncode({for (final a in _abbinati.entries) if (a.value > 0) a.key: a.value}),
          'ambiti': jsonEncode({for (final a in _abbinati.entries) if (a.value < 0) a.key: -a.value}),
          'solo_vuoti': _soloVuoti ? '1' : '0',
        },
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

  @override
  Widget build(BuildContext context) {
    final e = _esito;
    final applicata = e?['applicata'] == true;
    final c = (e?['conteggi'] as Map?) ?? const {};
    final mancanti = ((e?['sedi_mancanti'] as List?) ?? const []).cast<Map<String, dynamic>>();
    final problemi = [
      for (final r in ((e?['righe'] as List?) ?? const []).cast<Map<String, dynamic>>())
        if (r['esito'] == 'errori' || (r['avvisi'] as List? ?? const []).isNotEmpty) r,
    ];
    final ambiti = ((e?['ambiti'] as List?) ?? const []).cast<Map<String, dynamic>>();
    final daAssociare = (c['da_associare'] ?? 0) as num;
    final tenuti = (c['campi_tenuti'] ?? 0) as num;
    final daSalvare = ((c['nuove'] ?? 0) as num) + ((c['aggiornate'] ?? 0) as num);
    return AlertDialog(
      title: Text(applicata ? 'Importazione completata' : 'Importa ${widget.file.name}'),
      content: SizedBox(
        width: 720,
        child: SingleChildScrollView(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisSize: MainAxisSize.min, children: [
            if (_lavoro) const LinearProgressIndicator(),
            if (_errore != null) Text(_errore!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
            if (e != null) ...[
              Text('Riconosciuto: ${(e['importatori'] as List).map((x) => (x as Map)['nome']).join(', ')}'),
              Text('${c['nuove']} nuove · ${c['aggiornate']} da aggiornare · ${c['invariate']} invariate · '
                  '${c['senza_sede']} senza sede · ${c['errori']} con errori'),
              if (daAssociare > 0)
                Text('$daAssociare impianti ${applicata ? 'sono' : 'andranno'} sulla sede del loro ambito: '
                    'la sede vera si sceglie in Autoproduzione → Da associare'),
              if (tenuti > 0) Text('$tenuti valori già presenti in AURA e diversi dal file: restano quelli di AURA'),
              if (!applicata)
                CheckboxListTile(
                  key: const ValueKey('solo-vuoti'),
                  dense: true,
                  contentPadding: EdgeInsets.zero,
                  controlAffinity: ListTileControlAffinity.leading,
                  title: const Text('Riempi solo i campi vuoti'),
                  subtitle: const Text('Le righe già presenti tengono i valori scritti o corretti in AURA'),
                  value: _soloVuoti,
                  onChanged: _lavoro
                      ? null
                      : (v) {
                          _soloVuoti = v ?? false;
                          _invia(false);
                        },
                ),
              if (mancanti.isNotEmpty) ...[
                const SizedBox(height: 12),
                Text('Sedi da abbinare (le righe senza una sede né un ambito non si salvano)',
                    style: Theme.of(context).textTheme.titleSmall),
                for (final m in mancanti) _abbinamento(m, applicata, m['ambiti_ammessi'] == true ? ambiti : const []),
              ],
              if (problemi.isNotEmpty) ...[
                const SizedBox(height: 12),
                Text('Da controllare', style: Theme.of(context).textTheme.titleSmall),
                for (final r in problemi.take(100))
                  Text('${r['origine']}: ${[if (r['messaggio'] != null) r['messaggio'], ...(r['avvisi'] as List? ?? const [])].join('; ')}'),
                if (problemi.length > 100) Text('… e altre ${problemi.length - 100} righe'),
              ],
            ],
          ]),
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context, applicata), child: Text(applicata ? 'Chiudi' : 'Annulla')),
        if (!applicata && mancanti.isNotEmpty)
          TextButton(onPressed: _lavoro ? null : () => _invia(false), child: const Text('Aggiorna l\'anteprima')),
        if (!applicata)
          FilledButton(
            key: const ValueKey('conferma-importa'),
            onPressed: _lavoro || e == null || (daSalvare == 0 && _abbinati.isEmpty) ? null : () => _invia(true),
            child: const Text('Importa'),
          ),
      ],
    );
  }

  Widget _abbinamento(Map<String, dynamic> m, bool bloccato, List<Map<String, dynamic>> ambiti) {
    final rif = '${m['riferimento']}';
    final proposte = (m['proposte'] as List).cast<Map<String, dynamic>>();
    final idProposti = {for (final p in proposte) p['id'] as int};
    final ambito = m['ambito'] as Map<String, dynamic>?;
    return Row(children: [
      SizedBox(width: 220, child: Text('$rif (${m['righe']})')),
      Expanded(
        child: DropdownButton<int>(
          key: ValueKey('abbina-$rif'),
          isExpanded: true,
          value: _abbinati[rif],
          hint: Text(
            [
              if (ambito != null) 'Ambito ${ambito['nome']}, da associare',
              if (proposte.isNotEmpty) 'proposta: ${proposte.first['etichetta']}',
              if (proposte.isEmpty && ambito == null) ambiti.isEmpty ? 'Scegli la sede' : 'Scegli la sede o l\'ambito',
            ].join(' · '),
            overflow: TextOverflow.ellipsis,
          ),
          items: [
            for (final p in proposte) DropdownMenuItem(value: p['id'] as int, child: Text('★ ${p['etichetta']}')),
            for (final a in ambiti)
              DropdownMenuItem(value: -(a['numero'] as int), child: Text('Ambito ${a['nome']} (da associare)')),
            for (final s in _sedi)
              if (!idProposti.contains(s.id)) DropdownMenuItem(value: s.id, child: Text(s.etichetta)),
          ],
          onChanged: bloccato ? null : (v) => setState(() => v == null ? _abbinati.remove(rif) : _abbinati[rif] = v),
        ),
      ),
    ]);
  }
}
