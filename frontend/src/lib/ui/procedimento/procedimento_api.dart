import 'package:flutter/material.dart';
import 'package:intl/intl.dart';

import '../../api/api_client.dart';
import '../../util/download.dart';
import '../bozze/bozza_editor_page.dart';
import '../comune/ricerca_documenti.dart' show apriAnteprima;
import '../comuni.dart';
import '../permessi.dart';

/// Rotte di api/src/routers/procedimento.py e corrispondenza.py.
class ProcedimentoApi {
  ProcedimentoApi(this.api);

  final ApiClient api;

  static const base = '/api/v1/procedimento';
  static const corrispondenza = '/api/v1/corrispondenza';
  static const protocollo = '/api/v1/protocollo';

  Future<List<Map<String, dynamic>>> contratti() async => ((await api.get('$base/contratti')) as List).cast<Map<String, dynamic>>();

  Future<Map<String, dynamic>> leggi(String contratto, String parte, {Map<String, String>? query}) async =>
      await api.get('$base/$contratto/$parte', query: query) as Map<String, dynamic>;
}

/// «23/12/2026 alle 09:15».
String dataOra(Object? v) {
  final d = DateTime.tryParse('$v');
  return d == null ? '—' : DateFormat("dd/MM/yyyy 'alle' HH:mm").format(d);
}

final _euro = NumberFormat.currency(locale: 'it_IT', symbol: '€', decimalDigits: 2);

String euro(Object? v) => v is num ? _euro.format(v) : '—';

/// «95.000,50» o «95000.50» -> numero; null se non è un importo.
double? leggiImporto(String t) {
  var s = t.replaceAll(RegExp(r'[€\s]'), '');
  if (s.contains(',')) {
    s = s.replaceAll('.', '').replaceAll(',', '.');
  } else if (RegExp(r'^-?\d{1,3}(\.\d{3})+$').hasMatch(s)) {
    s = s.replaceAll('.', '');
  }
  return double.tryParse(s);
}

const versi = {'E': ('Ingresso', Icons.call_received), 'U': ('Uscita', Icons.call_made), 'I': ('Interna', Icons.sync_alt)};

(String, IconData) versoDi(Object? v) => versi[v] ?? ('Da verificare', Icons.help_outline);

/// Il colore del verso: accompagna sempre icona e testo.
Color coloreVerso(BuildContext context, Object? v) {
  final c = Theme.of(context).colorScheme;
  return switch (v) { 'E' => c.primary, 'U' => c.tertiary, 'I' => c.outline, _ => c.error };
}

/// Apre un documento della cartella del contratto. Con «Mostra» si aprono solo i PDF.
Future<void> apriFileContratto(BuildContext context, String contratto, String percorso) async {
  final nome = percorso.split('/').last;
  if (soloConsultazione(context) && !nome.toLowerCase().endsWith('.pdf')) {
    mostraMessaggio(context, 'Con la sola consultazione si aprono i PDF: per gli altri formati serve il permesso «Usa»');
    return;
  }
  await salvaFile(apiDi(context), '${ProcedimentoApi.base}/$contratto/file', nome, query: {'percorso': percorso});
}

Future<void> apriBozza(BuildContext context, String id) =>
    Navigator.of(context).push(MaterialPageRoute(builder: (_) => BozzaEditorPage(bozzaId: id)));

/// Apre ciò che c'è di una lettera: il file, l'e-mail, o l'allegato nel protocollo; se sono più d'uno si sceglie.
Future<void> apriLettera(BuildContext context, Map<String, dynamic> r) async {
  final documenti = (r['documenti'] as List? ?? const []).cast<Map<String, dynamic>>();
  final allegati = (r['allegati_protocollo'] as List? ?? const []).cast<Map<String, dynamic>>();
  if (documenti.length + allegati.length == 0) {
    mostraMessaggio(context, r['riservato'] == true ? 'Documento riservato: si apre solo dal protocollo' : 'Nessun file: c\'è solo la registrazione di protocollo');
    return;
  }
  var scelta = 0;
  if (documenti.length > 1 || (documenti.isEmpty && allegati.length > 1)) {
    final s = await showDialog<int>(
      context: context,
      builder: (c) => SimpleDialog(title: const Text('Che cosa apri?'), children: [
        for (final (i, d) in documenti.indexed)
          ListTile(
              leading: const Icon(Icons.insert_drive_file_outlined),
              title: Text('${d['nome']}'),
              subtitle: Text('${d['fase'] ?? 'Cartella del contratto'}'),
              onTap: () => Navigator.pop(c, i)),
        for (final (i, a) in allegati.indexed)
          ListTile(
              leading: const Icon(Icons.cloud_download_outlined),
              title: Text('${a['nome']}'),
              subtitle: const Text('Dal protocollo'),
              onTap: () => Navigator.pop(c, documenti.length + i)),
      ]),
    );
    if (s == null || !context.mounted) return;
    scelta = s;
  }
  if (scelta >= documenti.length) {
    final n = scelta - documenti.length;
    await salvaFile(apiDi(context), '${ProcedimentoApi.corrispondenza}/${r['id']}/allegato', '${allegati[n]['nome']}', query: {'n': '$n'});
    return;
  }
  final d = documenti[scelta];
  final nome = '${d['nome']}'.toLowerCase();
  if (nome.endsWith('.eml') || nome.endsWith('.msg')) {
    await showDialog<void>(context: context, builder: (_) => FinestraMessaggio(documentoId: '${d['id']}'));
  } else if (soloConsultazione(context) && !nome.endsWith('.pdf') && !nome.endsWith('.pdf.p7m')) {
    await apriAnteprima(context, d);
  } else {
    await salvaFile(apiDi(context), '${ProcedimentoApi.corrispondenza}/documenti/${d['id']}/file', '${d['nome']}');
  }
}

/// Un'e-mail della cartella: intestazioni, testo e nomi degli allegati.
class FinestraMessaggio extends StatefulWidget {
  const FinestraMessaggio({super.key, required this.documentoId});

  final String documentoId;

  @override
  State<FinestraMessaggio> createState() => _FinestraMessaggioState();
}

class _FinestraMessaggioState extends State<FinestraMessaggio> {
  late final Future<Map<String, dynamic>> _m = apiDi(context)
      .get('${ProcedimentoApi.corrispondenza}/documenti/${widget.documentoId}/messaggio')
      .then((v) => v as Map<String, dynamic>);

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: const Text('E-mail'),
        content: SizedBox(
          width: 720,
          height: 520,
          child: Caricamento<Map<String, dynamic>>(
            future: _m,
            builder: (context, m) {
              final allegati = (m['allegati'] as List? ?? const []);
              return ListView(children: [
                Text('${m['oggetto'] ?? '(senza oggetto)'}', style: Theme.of(context).textTheme.titleMedium),
                const SizedBox(height: 4),
                Text('Da: ${m['da'] ?? '—'}'),
                Text('A: ${(m['a'] as List? ?? const []).join(', ')}'),
                Text('Data: ${formatData(m['data'])}'),
                if (allegati.isNotEmpty) Text('Allegati nel messaggio: ${allegati.join(', ')}'),
                const Divider(),
                SelectableText('${m['testo'] ?? ''}'),
              ]);
            },
          ),
        ),
        actions: [
          AzioneModifica(
            child: TextButton(
              onPressed: () => salvaFile(apiDi(context), '${ProcedimentoApi.corrispondenza}/documenti/${widget.documentoId}/file', 'messaggio'),
              child: const Text('Scarica il messaggio'),
            ),
          ),
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Chiudi')),
        ],
      );
}

/// Avvisi della pagina, in un riquadro solo.
class Avvisi extends StatelessWidget {
  const Avvisi(this.avvisi, {super.key});

  final List<dynamic> avvisi;

  @override
  Widget build(BuildContext context) {
    if (avvisi.isEmpty) return const SizedBox.shrink();
    final c = Theme.of(context).colorScheme;
    return Container(
      width: double.infinity,
      margin: const EdgeInsets.fromLTRB(12, 8, 12, 0),
      padding: const EdgeInsets.all(10),
      decoration: BoxDecoration(color: c.tertiaryContainer, borderRadius: BorderRadius.circular(8)),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        for (final a in avvisi) Text('$a', style: TextStyle(color: c.onTertiaryContainer)),
      ]),
    );
  }
}

const statiFase = {
  'FATTA': ('Fatta', Icons.check_circle),
  'SALTATA': ('Saltata', Icons.error_outline),
  'DA_FARE': ('Da fare', Icons.radio_button_unchecked),
  'SECONDO_CASI': ('Secondo i casi', Icons.help_outline),
  'NON_NECESSARIA': ('Non necessaria', Icons.remove_circle_outline),
};

Color coloreStato(BuildContext context, Object? stato) {
  final c = Theme.of(context).colorScheme;
  return switch (stato) { 'FATTA' => c.primary, 'SALTATA' => c.error, 'DA_FARE' => c.tertiary, _ => c.outline };
}

/// Icona e nome dello stato di una fase.
class StatoFase extends StatelessWidget {
  const StatoFase(this.stato, {super.key});

  final Object? stato;

  @override
  Widget build(BuildContext context) {
    final (nome, icona) = statiFase[stato] ?? ('$stato', Icons.help_outline);
    final colore = coloreStato(context, stato);
    return Row(mainAxisSize: MainAxisSize.min, children: [
      Icon(icona, size: 18, color: colore),
      const SizedBox(width: 4),
      Flexible(child: Text(nome, style: TextStyle(color: colore), overflow: TextOverflow.ellipsis)),
    ]);
  }
}
