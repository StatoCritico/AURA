import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../../util/scelta_file.dart';
import '../comuni.dart';
import '../contabilita/comune.dart';
import '../contabilita/prezzari_comune.dart';

const basePrezzi = '/api/v1/procedimento/prezzi';
const formatiLavori = ['xpwe', 'xlsx', 'xlsm', 'xls', 'ods', 'csv', 'zip'];

/// Il file di contabilità o di computo da cui partono adeguamento e revisione: scelta, colonne, avvisi.
/// [cambia] riceve la risposta dell'API ({nome_file, righe, totale, avvisi, colonne, fogli, campi}).
class PannelloFile extends StatefulWidget {
  const PannelloFile({super.key, required this.api, required this.letto, required this.cambia, this.scegli = scegliFile});

  final ApiClient api;
  final Dati? letto;
  final ValueChanged<Dati> cambia;
  final ScegliFile scegli;

  @override
  State<PannelloFile> createState() => _PannelloFileState();
}

class _PannelloFileState extends State<PannelloFile> {
  FileScelto? _file;
  bool _lavoro = false;
  String? _errore;

  Future<void> _leggi({Map<String, String?>? mappa, String? foglio}) async {
    setState(() {
      _lavoro = true;
      _errore = null;
    });
    try {
      final r = await widget.api.postMultipart('$basePrezzi/file',
          campi: {'opzioni': opzioniJson({'mappa': ?mappa, 'foglio': ?foglio})}, campoFile: 'file', bytes: _file!.bytes, nomeFile: _file!.name) as Dati;
      if (mounted) widget.cambia(r);
    } catch (e) {
      if (mounted) _errore = '$e';
    }
    if (mounted) setState(() => _lavoro = false);
  }

  Future<void> _scegli() async {
    final f = await widget.scegli(formatiLavori);
    if (f == null || !mounted) return;
    _file = f;
    await _leggi();
  }

  @override
  Widget build(BuildContext context) {
    final r = widget.letto;
    final testi = Theme.of(context).textTheme;
    final righe = (r?['righe'] as List?) ?? const [];
    final colonne = ((r?['colonne'] as List?) ?? const []).cast<Dati>();
    final fogli = ((r?['fogli'] as List?) ?? const []).cast<Dati>();
    final campi = ((r?['campi'] as Map?) ?? const {}).cast<String, String>();
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        FilledButton.tonalIcon(
            key: const ValueKey('carica-file'),
            onPressed: _lavoro ? null : _scegli,
            icon: const Icon(Icons.upload_file_outlined),
            label: Text(r == null ? 'Carica il file di contabilità' : 'Cambia file')),
        if (r != null) Text('${r['nome_file']}: ${righe.length} voci, ${euro(r['totale'])} €', key: const ValueKey('file-letto')),
        if (r == null) Text('Excel (.xlsx, .xls), CSV, OpenOffice (.ods) o XPWE di PriMus', style: testi.bodySmall),
      ]),
      if (_lavoro) const Padding(padding: EdgeInsets.only(top: 8), child: LinearProgressIndicator()),
      if (_errore != null) Text(_errore!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
      for (final a in (r?['avvisi'] as List?) ?? const []) Avviso('$a'),
      if (colonne.isNotEmpty && _file != null)
        ExpansionTile(
          key: ValueKey('colonne-${righe.isEmpty}'),
          tilePadding: EdgeInsets.zero,
          initiallyExpanded: righe.isEmpty,
          title: const Text('Colonne del file'),
          children: [
            if (fogli.length > 1)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 8),
                child: DropdownButtonFormField<String>(
                  initialValue: '${fogli.firstWhere((f) => f['scelto'] == true, orElse: () => fogli.first)['nome']}',
                  isExpanded: true,
                  decoration: const InputDecoration(labelText: 'Foglio', isDense: true, border: OutlineInputBorder()),
                  items: [for (final f in fogli) DropdownMenuItem(value: '${f['nome']}', child: Text('${f['nome']}'))],
                  onChanged: (v) => _leggi(foglio: v),
                ),
              ),
            Wrap(spacing: 12, runSpacing: 12, children: [
              for (final c in colonne)
                SizedBox(
                  width: 240,
                  child: DropdownButtonFormField<String?>(
                    key: ValueKey('colonna-${c['titolo']}-${c['campo']}'),
                    initialValue: c['campo'] as String?,
                    isExpanded: true,
                    decoration: InputDecoration(
                        labelText: '${c['titolo']}', helperText: (c['esempi'] as List).join(' · '), helperMaxLines: 1, isDense: true, border: const OutlineInputBorder()),
                    items: [
                      const DropdownMenuItem(child: Text('Non usare')),
                      for (final x in campi.entries) DropdownMenuItem(value: x.key, child: Text(x.value, overflow: TextOverflow.ellipsis)),
                    ],
                    onChanged: (v) => setState(() {
                      for (final altra in colonne) {
                        if (v != null && altra['campo'] == v) altra['campo'] = null; // un dato viene da una colonna sola
                      }
                      c['campo'] = v;
                    }),
                  ),
                ),
            ]),
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 8),
              child: OutlinedButton(
                  key: const ValueKey('rileggi'),
                  onPressed: _lavoro
                      ? null
                      : () => _leggi(
                          mappa: {for (final c in colonne) '${c['titolo']}': c['campo'] as String?},
                          foglio: fogli.where((f) => f['scelto'] == true).map((f) => '${f['nome']}').firstOrNull),
                  child: const Text('Rileggi con questo abbinamento')),
            ),
          ],
        ),
    ]);
  }
}

class Avviso extends StatelessWidget {
  const Avviso(this.testo, {super.key, this.grave = false});

  final String testo;
  final bool grave;

  @override
  Widget build(BuildContext context) {
    final colore = grave ? Theme.of(context).colorScheme.error : Theme.of(context).colorScheme.tertiary;
    return Padding(
      padding: const EdgeInsets.only(top: 6),
      child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Icon(grave ? Icons.error_outline : Icons.info_outline, size: 18, color: colore),
        const SizedBox(width: 6),
        Expanded(child: Text(testo, style: Theme.of(context).textTheme.bodySmall)),
      ]),
    );
  }
}

/// Importo di un periodo da un file, per la revisione: restituisce l'importo netto con la sicurezza (testo dell'API).
class FinestraImportoDaFile extends StatefulWidget {
  const FinestraImportoDaFile({super.key, required this.api, this.scegli = scegliFile});

  final ApiClient api;
  final ScegliFile scegli;

  @override
  State<FinestraImportoDaFile> createState() => _FinestraImportoDaFileState();
}

class _FinestraImportoDaFileState extends State<FinestraImportoDaFile> {
  final _da = TextEditingController(), _a = TextEditingController(), _ribasso = TextEditingController();
  Dati? _letto, _esito;
  bool _ribassati = false, _lavoro = false;
  String? _errore;

  Future<void> _calcola() async {
    setState(() {
      _lavoro = true;
      _errore = null;
    });
    try {
      _esito = await widget.api.post('$basePrezzi/importo', {
        'righe': _letto!['righe'], 'da_voce': int.tryParse(_da.text.trim()), 'a_voce': int.tryParse(_a.text.trim()), //
        'ribasso': numeroApiONull(_ribasso.text), 'prezzi_ribassati': _ribassati,
      }) as Dati;
    } catch (e) {
      _errore = '$e';
      _esito = null;
    }
    if (mounted) setState(() => _lavoro = false);
  }

  @override
  Widget build(BuildContext context) {
    final e = _esito;
    return LiberaAllaFine(
      [_da, _a, _ribasso],
      child: FinestraLarga(
        titolo: 'Importo del periodo da un file',
        larghezza: 760,
        azioni: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
          OutlinedButton(
              key: const ValueKey('calcola-importo'),
              onPressed: _lavoro || ((_letto?['righe'] as List?)?.isEmpty ?? true) ? null : _calcola,
              child: const Text('Calcola')),
          FilledButton(key: const ValueKey('usa-importo'), onPressed: e == null ? null : () => Navigator.pop(context, '${e['importo']}'), child: const Text('Usa l\'importo')),
        ],
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          PannelloFile(
              api: widget.api,
              letto: _letto,
              scegli: widget.scegli,
              cambia: (r) => setState(() {
                    _letto = r;
                    _esito = null;
                  })),
          const SizedBox(height: 16),
          const Text('Le voci del solo periodo, non il progressivo. I numeri sono quelli delle voci nel file.'),
          const SizedBox(height: 12),
          Wrap(spacing: 12, runSpacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
            Casella(_da, 'Dalla voce n.', larghezza: 130),
            Casella(_a, 'Alla voce n.', larghezza: 130),
            Casella(_ribasso, 'Ribasso %', larghezza: 130, attiva: !_ribassati),
            FilterChip(label: const Text('Prezzi già ribassati nel file'), selected: _ribassati, onSelected: (v) => setState(() => _ribassati = v)),
          ]),
          if (_lavoro) const Padding(padding: EdgeInsets.only(top: 8), child: LinearProgressIndicator()),
          if (_errore != null) Avviso(_errore!, grave: true),
          if (e != null) ...[
            const SizedBox(height: 12),
            Text('${e['voci']} voci: ${euro(e['importo'])} €', key: const ValueKey('importo-file'), style: Theme.of(context).textTheme.titleMedium),
            Text('Lavori lordi ${euro(e['lavori'])} €, sicurezza ${euro(e['sicurezza'])} €. Il file segna la sicurezza solo se è un XPWE: '
                'negli altri formati, se c\'è, correggi l\'importo a mano.'),
            for (final a in (e['avvisi'] as List)) Avviso('$a'),
          ],
        ]),
      ),
    );
  }
}
