import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../../util/scelta_file.dart';
import 'curve_grafico.dart' show numeroIt;
import 'scheda_sede.dart' show percorsoEnergia;

/// Curve di molti punti in un file: ZIP di CSV con il POD nel nome, o Excel con un POD per colonna. Prima l'anteprima, poi
/// la conferma. Con tanti mesi il server risponde a pezzi (`restanti`): qui si rimanda il file finché ha finito.
class FinestraArchivioCurve extends StatefulWidget {
  const FinestraArchivioCurve({super.key, required this.api, required this.file, required this.grandezze});

  final ApiClient api;
  final FileScelto file;
  final List<Map<String, dynamic>> grandezze;

  @override
  State<FinestraArchivioCurve> createState() => _FinestraArchivioCurveState();
}

class _FinestraArchivioCurveState extends State<FinestraArchivioCurve> {
  String _grandezza = 'attiva_prelevata';
  final _punti = <Map<String, dynamic>>[];
  var _scartati = <Map<String, dynamic>>[];
  int _mancano = 0;
  String? _errore;
  bool _lavoro = false, _pronta = false, _applicata = false, _fermato = false;

  @override
  void initState() {
    super.initState();
    _invia();
  }

  Future<void> _invia({bool conferma = false}) async {
    setState(() {
      _lavoro = true;
      _errore = null;
      _punti.clear();
      _pronta = _fermato = false;
      if (!conferma) _scartati = [];
    });
    var solo = <String>[];
    try {
      do {
        final r = await widget.api.postMultipart('$percorsoEnergia/curve/importa-archivio',
            campi: {'grandezza': _grandezza, 'conferma': conferma ? '1' : '0', 'solo': solo.join(',')},
            campoFile: 'file',
            nomeFile: widget.file.name,
            bytes: widget.file.bytes) as Map<String, dynamic>;
        if (!mounted) return;
        final resta = (r['restanti'] as List).cast<String>();
        setState(() {
          if (solo.isEmpty) _scartati = (r['scartati'] as List).cast<Map<String, dynamic>>();
          _punti.addAll((r['punti'] as List).cast<Map<String, dynamic>>());
          _applicata = _applicata || r['applicata'] == true;
          _mancano = resta.length;
        });
        solo = resta;
      } while (solo.isNotEmpty && !_fermato);
      if (mounted) setState(() => _pronta = !_fermato);
    } catch (e) {
      if (mounted) setState(() => _errore = '$e');
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final finita = _applicata && !_lavoro && _errore == null && !_fermato;
    int somma(String k) => _punti.fold(0, (n, p) => n + (p[k] as int? ?? 0));
    return AlertDialog(
      title: Text(finita ? 'Curve archiviate' : 'Importa le curve di più punti'),
      content: SizedBox(
        width: 760,
        child: SingleChildScrollView(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisSize: MainAxisSize.min, children: [
            if (_lavoro) ...[
              const LinearProgressIndicator(),
              const SizedBox(height: 6),
              Text(_punti.isEmpty
                  ? 'Lettura di ${widget.file.name}: con molti anni di misure serve qualche minuto.'
                  : 'Fatti ${_punti.length} punti su ${_punti.length + _mancano}.'),
            ],
            Row(children: [
              const Text('Grandezza: '),
              DropdownButton<String>(
                value: _grandezza,
                items: [
                  for (final g in widget.grandezze)
                    if (g['chiave'] != 'produzione') DropdownMenuItem(value: g['chiave'] as String, child: Text('${g['etichetta']}')),
                ],
                onChanged: _lavoro || _applicata
                    ? null
                    : (v) {
                        _grandezza = v!;
                        _invia();
                      },
              ),
            ]),
            if (_errore != null) Text(_errore!, style: TextStyle(color: tema.colorScheme.error)),
            if (_punti.isNotEmpty) ...[
              const SizedBox(height: 8),
              Text('${_punti.length} punti: ${numeroIt(somma('nuovi'))} mesi nuovi, ${numeroIt(somma('aggiornati'))} aggiornati, '
                  '${numeroIt(somma('invariati'))} invariati${somma('da_registrare') == 0 ? '' : ', ${numeroIt(somma('da_registrare'))} da registrare'}', style: tema.textTheme.titleSmall),
              const SizedBox(height: 8),
              for (final p in _punti)
                Padding(
                  padding: const EdgeInsets.only(bottom: 6),
                  child: Text.rich(TextSpan(children: [
                    TextSpan(
                        text: [p['codice'], if (p['tensione'] != null) p['tensione'], if (p['sede'] != null) p['sede']].join(' · '),
                        style: const TextStyle(fontWeight: FontWeight.w600)),
                    TextSpan(
                        text: '  ${p['dal'] == null ? 'nessuna misura' : '${p['dal']} – ${p['al']}'}, ${p['nuovi']} nuovi, ${p['aggiornati']} aggiornati, '
                            '${p['invariati']} invariati'
                            '${(p['da_registrare'] ?? 0) == 0 ? '' : ', ${p['da_registrare']} da registrare (il file c\'è, manca l\'indice)'}'
                            '${p['orari'] == 0 ? '' : ', ${p['orari']} con misure orarie'}'
                            '${p['incompleti'] == 0 ? '' : ', ${p['incompleti']} incompleti'}'),
                    if ((p['avvisi'] as List).isNotEmpty)
                      TextSpan(text: '\n${(p['avvisi'] as List).join('\n')}', style: TextStyle(color: tema.colorScheme.tertiary)),
                  ])),
                ),
            ],
            if (_scartati.isNotEmpty)
              ExpansionTile(
                key: const ValueKey('scartati-curve'),
                tilePadding: EdgeInsets.zero,
                title: Text('${_scartati.length} file non usati'),
                expandedCrossAxisAlignment: CrossAxisAlignment.start,
                children: [for (final x in _scartati) Text('${x['file']}: ${x['motivo']}', style: tema.textTheme.bodySmall)],
              ),
          ]),
        ),
      ),
      actions: [
        if (_lavoro && _punti.isNotEmpty)
          TextButton(onPressed: _fermato ? null : () => setState(() => _fermato = true), child: Text(_fermato ? 'Mi fermo…' : 'Ferma')),
        TextButton(
          onPressed: _lavoro ? null : () => Navigator.pop(context, _applicata),
          child: Text(_applicata ? 'Chiudi' : 'Annulla'),
        ),
        if (!finita)
          FilledButton(
            key: const ValueKey('conferma-archivio'),
            onPressed: _lavoro || _punti.isEmpty || !(_pronta || _applicata) ? null : () => _invia(conferma: true),
            child: Text(_applicata ? 'Riprendi' : 'Archivia'),
          ),
      ],
    );
  }
}
