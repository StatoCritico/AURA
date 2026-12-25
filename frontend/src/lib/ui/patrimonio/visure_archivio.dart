import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../comuni.dart';
import '../scarica_tabella.dart';
import '../trasparenza/browser.dart' show scaricaBytes;
import 'api_patrimonio.dart';
import 'visure_scarica.dart' show dimensioneFile;
import 'visure_sessione.dart';

/// Visure → Archivio (progettazione/aura_visure_sister.md, sezione 5): i file della cartella di una sede
/// (`VISURE/<ambito>/<sede>/`), divisi nelle sottocartelle aggiornata, storica e mappe, con data e
/// dimensione; un clic li scarica. Il permesso è «Mostra», come la rotta dell'API.
class ArchivioVisure extends StatefulWidget {
  const ArchivioVisure({super.key});

  /// Sottocartelle della sede → titolo.
  static const sottocartelle = <String, String>{
    'aggiornata': 'Visura aggiornata',
    'storica': 'Visura storica',
    'mappe': 'Mappe e planimetrie',
  };

  /// Valore della scelta «Le mie prove» (cartella `VISURE/_prove/<utente>` del canale personale).
  static const prove = -1;

  @override
  State<ArchivioVisure> createState() => _ArchivioVisureState();
}

class _ArchivioVisureState extends State<ArchivioVisure> with AutomaticKeepAliveClientMixin {
  late final ApiPatrimonio _ap = context.read<SessioneVisure>().ap;
  List<Voce> _ambiti = const [];
  String _ambito = '';
  List<Map<String, dynamic>> _sedi = const [];
  int? _sede;
  Map<String, dynamic>? _archivio;
  bool _carica = false;

  @override
  bool get wantKeepAlive => true;

  @override
  void initState() {
    super.initState();
    _iniziale();
  }

  Future<void> _iniziale() async {
    try {
      final ambiti = await _ap.voci('ambiti');
      if (!mounted) return;
      setState(() => _ambiti = ambiti);
      await _cercaSedi();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _cercaSedi() async {
    try {
      final sedi = await _ap.visureSedi({'ambito_id': _ambito, 'dismessa': ''});
      if (mounted) setState(() => _sedi = sedi);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _leggi() async {
    final sede = _sede;
    if (sede == null) return;
    setState(() => _carica = true);
    try {
      final a = await _ap.archivioVisure(sede);
      if (mounted && _sede == sede) setState(() => _archivio = a);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _carica = false);
    }
  }

  Future<void> _scarica(Map<String, dynamic> f) async {
    try {
      final byte = await _ap.fileArchivioVisure('${f['percorso']}');
      scaricaBytes(byte, '${f['nome'] ?? '${f['percorso']}'.split('/').last}');
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  /// I file della risposta per sottocartella: elenco `file` con `sottocartella` (o la prima parte del
  /// percorso dopo la sede), oppure già divisi `{"aggiornata": [...], ...}`.
  Map<String, List<Map<String, dynamic>>> _perSottocartella() {
    final a = _archivio ?? const {};
    final gruppi = <String, List<Map<String, dynamic>>>{for (final k in ArchivioVisure.sottocartelle.keys) k: []};
    final elenco = a['file'] ?? a['files'];
    if (elenco is List) {
      for (final f in elenco.cast<Map<String, dynamic>>()) {
        var sotto = f['sottocartella'] as String?;
        if (sotto == null) {
          final parti = '${f['percorso'] ?? ''}'.split('/');
          sotto = parti.length >= 2 ? parti[parti.length - 2] : '';
        }
        gruppi.putIfAbsent(sotto, () => []).add(f);
      }
    } else {
      for (final k in ArchivioVisure.sottocartelle.keys) {
        final g = a[k];
        if (g is List) gruppi[k] = g.cast<Map<String, dynamic>>();
      }
    }
    return gruppi;
  }

  String _data(Map<String, dynamic> f) {
    final v = f['data'] ?? f['modificato_il'] ?? f['scaricato_il'];
    final ora = oraDa(v);
    return v == null ? '' : '${formatData(v)}${ora != null && '$v'.length > 10 ? ' $ora' : ''}';
  }

  @override
  Widget build(BuildContext context) {
    super.build(context);
    final tema = Theme.of(context);
    final gruppi = _perSottocartella();
    return ListView(padding: const EdgeInsets.all(16), children: [
      Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        DropdownMenu<String>(
          key: ValueKey('aa$_ambito${_ambiti.length}'),
          width: 220,
          initialSelection: _ambito,
          label: const Text('Ambito'),
          dropdownMenuEntries: [
            const DropdownMenuEntry(value: '', label: 'Tutti'),
            for (final a in _ambiti) DropdownMenuEntry(value: '${a.id}', label: a.etichetta),
          ],
          onSelected: (v) {
            setState(() {
              _ambito = v ?? '';
              _sede = null;
              _archivio = null;
            });
            _cercaSedi();
          },
        ),
        DropdownMenu<int>(
          key: ValueKey('as$_ambito${_sedi.length}'),
          width: 420,
          initialSelection: _sede,
          label: const Text('Sede'),
          enableFilter: true,
          requestFocusOnTap: true,
          dropdownMenuEntries: [
            const DropdownMenuEntry(value: ArchivioVisure.prove, label: 'Le mie prove (Consultazione personale)'),
            for (final s in _sedi) DropdownMenuEntry(value: s['id'] as int, label: '${s['etichetta']}'),
          ],
          onSelected: (v) {
            setState(() {
              _sede = v;
              _archivio = null;
            });
            _leggi();
          },
        ),
        ScaricaTabella.mappe(
          titolo: 'Documenti catastali archiviati',
          elenco: [for (final g in gruppi.values) ...g],
          colonne: {
            'Cartella': (f) => ArchivioVisure.sottocartelle[f['sottocartella']] ?? f['sottocartella'],
            'File': (f) => f['nome'] ?? '${f['percorso']}'.split('/').last,
            'Data': (f) => _data(f.cast()),
            'Byte': 'byte',
            'Percorso': 'percorso',
          },
        ),
        IconButton(
          tooltip: 'Rileggi la cartella',
          onPressed: _sede == null || _carica ? null : _leggi,
          icon: const Icon(Icons.refresh),
        ),
      ]),
      const SizedBox(height: 12),
      if (_sede == null)
        const Text('Scegli una sede (o «Le mie prove») per vedere i documenti archiviati.')
      else if (_carica && _archivio == null)
        const Center(child: CircularProgressIndicator())
      else if (_archivio != null) ...[
        if (_archivio!['cartella'] != null) Text('Cartella: ${_archivio!['cartella']}', style: tema.textTheme.bodySmall),
        if (_archivio!['messaggio'] != null) Text('${_archivio!['messaggio']}'),
        for (final g in gruppi.entries) ...[
          const SizedBox(height: 12),
          Text('${ArchivioVisure.sottocartelle[g.key] ?? g.key} (${g.value.length})', style: tema.textTheme.titleSmall),
          if (g.value.isEmpty)
            Padding(
              padding: const EdgeInsets.only(top: 4),
              child: Text('Nessun file.', style: tema.textTheme.bodySmall),
            ),
          for (final f in g.value)
            ListTile(
              dense: true,
              leading: Icon('${f['nome'] ?? f['percorso']}'.toLowerCase().endsWith('.pdf')
                  ? Icons.picture_as_pdf_outlined
                  : Icons.description_outlined),
              title: Text('${f['nome'] ?? '${f['percorso']}'.split('/').last}'),
              subtitle: Text([_data(f), if (f['byte'] != null) dimensioneFile(f['byte'])].where((t) => t.isNotEmpty).join(' · ')),
              trailing: IconButton(
                tooltip: 'Scarica il file',
                icon: const Icon(Icons.download_outlined),
                onPressed: () => _scarica(f),
              ),
              onTap: () => _scarica(f),
            ),
        ],
      ],
    ]);
  }
}
