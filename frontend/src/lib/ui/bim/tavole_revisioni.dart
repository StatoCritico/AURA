import 'dart:typed_data';

import 'package:flutter/material.dart';

import '../../util/download.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'comuni_bim.dart';
import 'tavole_comuni.dart';

/// Le revisioni emesse di una tavola: guardarle, scaricarne il PDF, confrontarne due.
Future<void> mostraRevisioni(BuildContext context, Riga tavola) => apriModulo(
      context,
      titolo: 'Revisioni di ${tavola['numero']} – ${tavola['titolo']}',
      larghezza: 760,
      contenuto: (_, _) => RevisioniTavola(tavola: tavola),
    );

class RevisioniTavola extends StatefulWidget {
  const RevisioniTavola({super.key, required this.tavola});

  final Riga tavola;

  @override
  State<RevisioniTavola> createState() => _RevisioniTavolaState();
}

class _RevisioniTavolaState extends State<RevisioniTavola> {
  late Future<List<Riga>> _revisioni = _leggi();

  /// Le due da confrontare (la più vecchia prima), o una sola da guardare.
  final List<String> _scelte = [];
  Future<Uint8List>? _immagine;
  String _spiega = '';

  Future<List<Riga>> _leggi() async => elencoDi(await apiDi(context).get('$percorsoTavole/${widget.tavola['id']}/revisioni'));

  void _guarda(Riga r) => setState(() {
        _spiega = 'Revisione ${r['indice']} del ${formatData(r['data'])}';
        _immagine = apiDi(context).getBytes('$percorsoTavole/revisioni/${r['id']}/immagine', query: const {'larga': '2000'});
      });

  void _confronta(List<Riga> tutte) {
    final due = [for (final r in tutte.reversed) if (_scelte.contains('${r['id']}')) r]; // dalla più vecchia
    setState(() {
      _spiega = 'Rosso: solo nella ${due[0]['indice']} (tolto). Blu: solo nella ${due[1]['indice']} (aggiunto). Nero: uguale.';
      _immagine = apiDi(context)
          .getBytes('$percorsoTavole/revisioni/confronto', query: {'prima': '${due[0]['id']}', 'dopo': '${due[1]['id']}', 'larga': '2400'});
    });
  }

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        FutureBuilder<List<Riga>>(
          future: _revisioni,
          builder: (context, s) {
            if (s.hasError) {
              return Column(children: [
                Text('${s.error}'),
                TextButton(
                    onPressed: () => setState(() {
                          _revisioni = _leggi();
                        }),
                    child: const Text('Riprova')),
              ]);
            }
            if (!s.hasData) return const Center(child: Padding(padding: EdgeInsets.all(24), child: CircularProgressIndicator()));
            final r = s.data!;
            if (r.isEmpty) return const Padding(padding: EdgeInsets.all(16), child: Text('La tavola non è ancora stata emessa.'));
            return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
                FilledButton.tonalIcon(
                  key: const ValueKey('revisioni-confronta'),
                  onPressed: _scelte.length == 2 ? () => _confronta(r) : null,
                  icon: const Icon(Icons.compare, size: 18),
                  label: Text(_scelte.length == 2 ? 'Confronta le due scelte' : 'Scegline due da confrontare'),
                ),
                ScaricaTabella.mappe(titolo: 'Revisioni ${widget.tavola['numero']}', elenco: r, colonne: const {
                  'Indice': 'indice', 'Data': 'data', 'Descrizione': 'descrizione', 'Autore': 'autore', 'Emessa da': 'emessa_da', 'Emessa il': 'emessa_il',
                  'Formato': 'formato', 'Scala': 'scale', 'SHA-256 del PDF': 'sha256',
                }),
              ]),
              for (final x in r)
                Row(children: [
                  if (r.length > 1)
                    Checkbox(
                      key: ValueKey('scegli-rev-${x['indice']}'),
                      semanticLabel: 'Scegli la revisione ${x['indice']}',
                      value: _scelte.contains('${x['id']}'),
                      onChanged: (v) => setState(() {
                        _scelte.remove('${x['id']}');
                        if (v == true) _scelte.add('${x['id']}');
                        if (_scelte.length > 2) _scelte.removeAt(0);
                      }),
                    ),
                  Expanded(
                    child: InkWell(
                      onTap: () => _guarda(x),
                      child: Padding(
                        padding: const EdgeInsets.symmetric(vertical: 8),
                        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                          Text('${x['indice']} – ${x['descrizione']}', style: Theme.of(context).textTheme.titleSmall),
                          Text([formatData(x['data']), testoDi(x['autore']), statiSerie[x['stato_serie']] ?? '', dimensioneFile(x['dimensione'])]
                              .where((y) => y.isNotEmpty)
                              .join(' · ')),
                        ]),
                      ),
                    ),
                  ),
                  IconButton(tooltip: 'Guarda la ${x['indice']}', icon: const Icon(Icons.visibility_outlined), onPressed: () => _guarda(x)),
                  AzioneModifica(
                    child: IconButton(
                      key: ValueKey('pdf-rev-${x['indice']}'),
                      tooltip: 'PDF della ${x['indice']}',
                      icon: const Icon(Icons.picture_as_pdf_outlined),
                      onPressed: () => salvaFile(apiDi(context), '$percorsoTavole/revisioni/${x['id']}/pdf', '${x['numero']}_rev${x['indice']}.pdf'),
                    ),
                  ),
                ]),
            ]);
          },
        ),
        if (_immagine != null) ...[
          const Divider(),
          Semantics(liveRegion: true, child: Text(_spiega)),
          const SizedBox(height: 8),
          SizedBox(
            height: 420,
            child: FutureBuilder<Uint8List>(
              key: ValueKey(_spiega),
              future: _immagine,
              builder: (context, s) => s.hasError
                  ? Center(child: Text('${s.error}'))
                  : !s.hasData || s.connectionState != ConnectionState.done
                      ? const Center(child: CircularProgressIndicator())
                      : ColoredBox(
                          color: Colors.white,
                          child: InteractiveViewer(
                            maxScale: 12,
                            child: Image.memory(s.data!, fit: BoxFit.contain, errorBuilder: (_, _, _) => const Center(child: Text('Immagine non leggibile'))),
                          ),
                        ),
            ),
          ),
          const Text('Con la rotella o con due dita si ingrandisce.'),
        ],
      ]);
}
