import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../bozze/bozza_editor_page.dart';
import '../comuni.dart';
import '../permessi.dart';
import 'subappalti.dart' show percorsoSubappalti;

/// «Documenti e lettere» nella scheda di un subappalto: termine, documenti da spuntare, bozze da preparare.
class PulsanteDocumentiSubappalto extends StatelessWidget {
  const PulsanteDocumentiSubappalto({super.key, required this.id});

  final int id;

  @override
  Widget build(BuildContext context) => OutlinedButton.icon(
        key: const ValueKey('documenti-subappalto'),
        icon: const Icon(Icons.checklist_outlined),
        label: const Text('Documenti e lettere'),
        onPressed: () async {
          final consultazione = soloConsultazione(context);
          final bozza = await showDialog<String>(
            context: context,
            builder: (_) => FinestraDocumentiSubappalto(api: context.read<ApiClient>(), id: id, consultazione: consultazione),
          );
          if (bozza != null && context.mounted) {
            await Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => BozzaEditorPage(bozzaId: bozza)));
          }
        },
      );
}

class FinestraDocumentiSubappalto extends StatefulWidget {
  const FinestraDocumentiSubappalto({super.key, required this.api, required this.id, this.consultazione = false});

  final ApiClient api;
  final int id;
  final bool consultazione;

  @override
  State<FinestraDocumentiSubappalto> createState() => _FinestraDocumentiSubappaltoState();
}

class _FinestraDocumentiSubappaltoState extends State<FinestraDocumentiSubappalto> {
  late Future<Map<String, dynamic>> _dati = _leggi();
  bool _lavoro = false;

  String get _via => '$percorsoSubappalti/${widget.id}';

  Future<Map<String, dynamic>> _leggi() => widget.api.get('$_via/documenti').then((r) => r as Map<String, dynamic>);

  Future<void> _fai(Future<void> Function() azione) async {
    setState(() => _lavoro = true);
    try {
      await azione();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  Future<void> _segna(Map<String, dynamic> d, {String? ricevuto, String? scadenza}) => _fai(() async {
        await widget.api.put('$_via/documenti', {'tipo_id': d['tipo_id'], 'ricevuto_il': ricevuto, 'scadenza': scadenza});
        if (mounted) setState(() => _dati = _leggi());
      });

  Future<void> _scadenza(Map<String, dynamic> d) async {
    final g = await scegliData(context, DateTime.tryParse('${d['scadenza']}'));
    if (g != null) await _segna(d, ricevuto: d['ricevuto_il'] as String?, scadenza: isoData(g));
  }

  Future<void> _lettera(String codice) => _fai(() async {
        final r = await widget.api.post('$_via/lettera', {'modello': codice}) as Map<String, dynamic>;
        if (mounted) Navigator.pop(context, '${r['id']}');
      });

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context), fermo = widget.consultazione || _lavoro;
    return AlertDialog(
      title: const Text('Documenti e lettere'),
      content: SizedBox(
        width: 640,
        child: Caricamento<Map<String, dynamic>>(
          future: _dati,
          riprova: () => setState(() => _dati = _leggi()),
          builder: (context, d) {
            final t = d['termine'] as Map<String, dynamic>;
            final giorni = t['rimasti'] as num?;
            final lettere = (d['lettere'] as List).cast<Map<String, dynamic>>();
            return ListView(shrinkWrap: true, children: [
              Text('${d['impresa']} – ${d['contratto']}', style: tema.textTheme.titleSmall),
              const SizedBox(height: 4),
              Text(
                t['scadenza'] == null ? '${t['nota']}' : 'Risposta entro il ${formatData(t['scadenza'])} (${giorni! < 0 ? 'passato da ${-giorni} giorni' : '$giorni giorni'}). ${t['nota']}',
                style: tema.textTheme.bodySmall?.copyWith(color: giorni != null && giorni < 0 ? tema.colorScheme.error : null),
              ),
              const Divider(),
              for (final x in (d['documenti'] as List).cast<Map<String, dynamic>>())
                CheckboxListTile(
                  contentPadding: EdgeInsets.zero,
                  controlAffinity: ListTileControlAffinity.leading,
                  value: x['ricevuto_il'] != null,
                  onChanged: fermo ? null : (v) => _segna(x, ricevuto: v == true ? isoData(DateTime.now()) : null),
                  title: Text('${x['nome']}${x['obbligatorio'] == true ? '' : ' (facoltativo)'}'),
                  subtitle: Text([
                    'Per: ${'${x['momento']}'.toLowerCase()}',
                    if (x['ricevuto_il'] != null) 'ricevuto il ${formatData(x['ricevuto_il'])}',
                    if (x['scadenza'] != null) 'scade il ${formatData(x['scadenza'])}',
                    if (x['norma'] != null) '${x['norma']}',
                  ].join(' · ')),
                  secondary: x['ricevuto_il'] == null
                      ? null
                      : IconButton(icon: const Icon(Icons.event_outlined), tooltip: 'Scadenza del documento', onPressed: fermo ? null : () => _scadenza(x)),
                ),
              const Divider(),
              Wrap(spacing: 8, runSpacing: 8, children: [
                for (final l in lettere)
                  OutlinedButton.icon(
                    icon: const Icon(Icons.description_outlined),
                    label: Text('${l['titolo']}'),
                    onPressed: fermo || l['installato'] != true ? null : () => _lettera('${l['codice']}'),
                  ),
              ]),
              if (lettere.any((l) => l['installato'] != true))
                Padding(
                  padding: const EdgeInsets.only(top: 6),
                  child: Text('Un amministratore carica i modelli da Amministrazione → Pacchetti («Documenti dei subappalti»).', style: tema.textTheme.bodySmall),
                ),
            ]);
          },
        ),
      ),
      actions: [TextButton(onPressed: () => Navigator.pop(context), child: const Text('Chiudi'))],
    );
  }
}
