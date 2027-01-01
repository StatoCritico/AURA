import 'dart:async';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../util/download.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'api_bim.dart';
import 'archivio.dart';
import 'caricamento.dart';
import 'comuni_bim.dart';
import 'file_grande.dart';
import 'sedi.dart';
import 'stato_bim.dart';
import 'visualizzatore.dart';

/// BIM → Modelli → Piante DXF (api/src/routers/bim_piante.py): i disegni della sede da vedere sotto il modello, alla quota del loro piano.
/// Layer, colore e posizione si scelgono nel visualizzatore, dove si vedono.
class PianteDxfBim extends StatefulWidget {
  const PianteDxfBim({super.key});

  @override
  State<PianteDxfBim> createState() => _PianteDxfBimState();
}

const unitaPianta = <String, String>{'mm': 'Millimetri', 'cm': 'Centimetri', 'dm': 'Decimetri', 'm': 'Metri', 'in': 'Pollici', 'ft': 'Piedi'};

String _virgola(Object? n, [int cifre = 2]) => n is num ? n.toStringAsFixed(cifre).replaceAll('.', ',') : '';

/// Com'è posizionata rispetto al modello.
String posizionePianta(Riga p) => p['posizione'] is Map ? 'Posizionata con due punti, girata di ${_virgola((p['posizione'] as Map)['rotazione'])}°' : 'Coordinate del file';

class _PianteDxfBimState extends State<PianteDxfBim> {
  String? _sede;
  List<Riga>? _righe;
  Object? _errore;
  Timer? _timer;
  bool _attesa = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final sede = context.watch<StatoBim>().sedeId;
    if (sede != _sede) {
      _sede = sede;
      _righe = null;
      _carica();
    }
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  Future<void> _carica() async {
    _timer?.cancel();
    final sede = _sede;
    if (sede == null) return;
    try {
      final r = elencoDi(await apiDi(context).get('$percorsoBim/piante', query: {'sede_id': sede}));
      if (!mounted || sede != _sede) return;
      setState(() {
        _righe = r;
        _errore = null;
      });
      if (r.any(inLavorazione)) {
        _attesa = true;
        _timer = Timer(const Duration(seconds: 4), _carica);
      } else if (_attesa) {
        _attesa = false;
        CaricamentoBim.tuttoPronto();
      }
    } catch (e) {
      if (mounted && sede == _sede) setState(() => _errore = e);
    }
  }

  Future<void> _esegui(Future<void> Function() azione, [String? fatto]) async {
    try {
      await azione();
      if (mounted && fatto != null) mostraMessaggio(context, fatto);
      await _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _nuova() async {
    if (!caricamentoLibero(context)) return;
    final api = apiDi(context);
    final r = await apriPianta(context, sede: context.read<StatoBim>().sede!);
    if (r == null || !mounted) return;
    final file = r.file;
    if (file == null) {
      await _esegui(() => api.post('$percorsoBim/piante', r.dati), 'Pianta presa dall\'archivio: fra poco si potrà aprire');
      return;
    }
    CaricamentoBim.avvia(api, file, tipo: 'dxf', (caricamento) async {
      await api.post('$percorsoBim/piante', {...r.dati, 'caricamento_id': caricamento});
      if (mounted) _carica();
    });
  }

  Future<void> _modifica(Riga p) async {
    final api = apiDi(context);
    final r = await apriPianta(context, sede: context.read<StatoBim>().sede!, pianta: p);
    if (r != null && mounted) await _esegui(() => api.patch('$percorsoBim/piante/${p['id']}', {...r.dati, 'revisione': p['revisione']}), 'Salvata');
  }

  Future<void> _apri(Riga p) async {
    final stato = context.read<StatoBim>();
    if (stato.aperti.isEmpty) {
      await scegliModelli(context);
      if (!mounted || stato.aperti.isEmpty) return;
    }
    stato.mostraNelModello([
      {'tipo': 'piante', 'piante': ['${p['id']}']},
    ]);
  }

  Future<void> _elimina(Riga p) async {
    if (!await conferma(context, 'Eliminare «${p['titolo']}»?', 'La pianta non compare più nell\'elenco e nel visualizzatore. Il file resta nell\'archivio.')) return;
    if (!mounted) return;
    final api = apiDi(context);
    await _esegui(() => api.delete('$percorsoBim/piante/${p['id']}'), 'Pianta eliminata');
  }

  @override
  Widget build(BuildContext context) {
    final stato = context.watch<StatoBim>();
    if (stato.sede == null) return const ServeLaSede(perche: 'Le piante si guardano e si caricano sede per sede.');
    final righe = _righe;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      const BarraCaricamento(),
      Padding(
        padding: const EdgeInsets.fromLTRB(12, 10, 12, 4),
        child: Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
          AzioneModifica(
            child: FilledButton.icon(key: const ValueKey('pianta-nuova'), onPressed: _nuova, icon: const Icon(Icons.add), label: const Text('Nuova pianta')),
          ),
          IconButton(tooltip: 'Aggiorna', icon: const Icon(Icons.refresh), onPressed: _carica),
          ScaricaTabella.mappe(titolo: 'Piante DXF', compatto: true, elenco: righe ?? const [], colonne: {
            'Titolo': 'titolo',
            'Piano': 'piano',
            'Quota (m)': 'quota',
            'Padiglione': 'padiglione',
            'File': 'nome_file',
            'Unità di misura': (p) => unitaPianta[p['unita']],
            'Posizione': (p) => posizionePianta(Map<String, dynamic>.from(p)),
            'Stato': (p) => testoDi(p['stato']).replaceAll('_', ' '),
            'Note': 'note',
          }),
        ]),
      ),
      Expanded(
        child: _errore != null
            ? RiquadroAvviso(
                icona: Icons.error_outline,
                errore: true,
                titolo: 'Elenco delle piante non disponibile',
                righe: ['$_errore'],
                azioni: [TextButton.icon(onPressed: _carica, icon: const Icon(Icons.refresh), label: const Text('Riprova'))],
              )
            : righe == null
                ? const Center(child: CircularProgressIndicator(semanticsLabel: 'Caricamento in corso'))
                : righe.isEmpty
                    ? const RiquadroAvviso(
                        icona: Icons.layers_outlined,
                        titolo: 'Nessuna pianta per questa sede',
                        righe: ['Con «Nuova pianta» si carica un disegno DXF e lo si vede nel visualizzatore sotto il modello, alla quota del suo piano.'],
                      )
                    : ListView(padding: const EdgeInsets.fromLTRB(12, 4, 12, 12), children: [for (final p in righe) _scheda(p)]),
      ),
    ]);
  }

  Widget _scheda(Riga p) {
    final tema = Theme.of(context);
    final id = '${p['id']}';
    final (testo, colore, icona) = switch (p['stato']) {
      'pronto' => ('Pronta', Colors.green.shade800, Icons.check),
      'errore' => ('Lettura non riuscita', tema.colorScheme.error, Icons.error_outline),
      _ => ('In lettura', tema.colorScheme.primary, Icons.sync),
    };
    final misura = vociDi(p['misura_m']);
    return Card(
      key: ValueKey('pianta-$id'),
      margin: const EdgeInsets.only(bottom: 10),
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 8, 4, 8),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Expanded(
              child: Padding(
                padding: const EdgeInsets.only(top: 8),
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text(testoDi(p['titolo']), style: tema.textTheme.titleMedium),
                  const SizedBox(height: 6),
                  Wrap(spacing: 6, runSpacing: 4, children: [
                    EtichettaStato(testo, colore: colore, icona: icona),
                    EtichettaStato([testoDi(p['piano']), 'quota ${_virgola(p['quota'])} m'].where((x) => x.isNotEmpty).join(', '), icona: Icons.layers_outlined),
                    if (testoDi(p['padiglione']).isNotEmpty) EtichettaStato(testoDi(p['padiglione']), icona: Icons.domain_outlined),
                  ]),
                ]),
              ),
            ),
            AzioneModifica(
              child: PopupMenuButton<String>(
                key: ValueKey('pianta-azioni-$id'),
                tooltip: 'Azioni sulla pianta',
                onSelected: (v) => switch (v) {
                  'modifica' => _modifica(p),
                  'rileggi' => _esegui(() => apiDi(context).post('$percorsoBim/piante/$id/rileggi'), 'Lettura rimessa in coda'),
                  _ => _elimina(p),
                },
                itemBuilder: (_) => [voceMenu('modifica', 'Modifica i dati'), voceMenu('rileggi', 'Leggi di nuovo il file'), voceMenu('elimina', 'Elimina')],
              ),
            ),
          ]),
          const SizedBox(height: 6),
          Text(
            [
              testoDi(p['nome_file']),
              if (unitaPianta[p['unita']] case final u?) '${u.toLowerCase()}${p['unita_file'] == null ? ' (il file non lo dice)' : ''}',
              if (misura.length == 2) 'largo ${_virgola(misura[0])} m, alto ${_virgola(misura[1])} m',
              posizionePianta(p),
            ].where((x) => x.isNotEmpty).join(' · '),
            style: tema.textTheme.bodySmall,
          ),
          if (testoDi(p['avviso_scala']).isNotEmpty) Text('${testoDi(p['avviso_scala'])}.', style: TextStyle(color: tema.colorScheme.error)),
          for (final a in vociDi(oggettoDi(p['statistiche'])['avvisi'])) Text('$a', style: tema.textTheme.bodySmall),
          if (p['stato'] != 'pronto' && testoDi(p['errore']).isNotEmpty)
            Text(testoDi(p['errore']), style: p['stato'] == 'errore' ? TextStyle(color: tema.colorScheme.error) : null),
          if (testoDi(p['note']).isNotEmpty) Padding(padding: const EdgeInsets.only(top: 6), child: Text(testoDi(p['note']))),
          Wrap(spacing: 4, children: [
            if (p['impronta'] != null)
              TextButton.icon(
                key: ValueKey('pianta-apri-$id'),
                onPressed: () => _apri(p),
                icon: const Icon(Icons.threed_rotation, size: 18),
                label: const Text('Apri sotto il modello'),
              ),
            AzioneModifica(
              child: TextButton.icon(
                onPressed: () => salvaFile(apiDi(context), '$percorsoBim/piante/$id/originale', testoDi(p['nome_file'])),
                icon: const Icon(Icons.download_outlined, size: 18),
                label: const Text('DXF'),
              ),
            ),
          ]),
        ]),
      ),
    );
  }
}

/// Dati di una pianta, nuova (con il file) o da modificare.
Future<({Riga dati, FileGrande? file})?> apriPianta(BuildContext context, {required Riga sede, Riga? pianta}) async {
  final api = apiDi(context);
  List<Riga> piani = const [], padiglioni = const [];
  try {
    piani = elencoDi(await api.get('$percorsoBim/piante/piani', query: {'sede_id': '${sede['id']}'}));
  } catch (_) {
    // la quota si scrive a mano
  }
  try {
    padiglioni = await ApiBim(api).padiglioni('${sede['id']}');
  } catch (_) {
    // senza il permesso su Patrimonio resta quello che è
  }
  if (!context.mounted) return null;
  final titolo = TextEditingController(text: testoDi(pianta?['titolo'])),
      quota = TextEditingController(text: _virgola(pianta?['quota'] ?? 0)),
      note = TextEditingController(text: testoDi(pianta?['note']));
  String? piano = pianta?['piano'] as String?, unita = pianta?['unita'] as String?, percorso;
  Object? padiglione = pianta?['padiglione_id'];
  FileGrande? file;
  Riga dati = const {};
  const spazio = SizedBox(height: 12);
  void titoloDa(String nome) {
    if (titolo.text.trim().isEmpty) titolo.text = nome.split('/').last.replaceFirst(RegExp(r'\.[^.]+$'), '');
  }

  String voce(Riga p) => '${testoDi(p['nome'])} (${_virgola(p['quota'])} m)';
  final voci = {for (final p in piani) voce(p): p};
  final ok = await apriModulo(
    context,
    titolo: pianta == null ? 'Nuova pianta DXF' : 'Modifica la pianta',
    etichettaSalva: pianta == null ? 'Crea e carica' : 'Salva',
    contenuto: (context, aggiorna) => LiberaAllaFine([titolo, quota, note],
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          if (pianta == null) ...[
            Wrap(spacing: 8, runSpacing: 8, children: [
              OutlinedButton.icon(
                key: const ValueKey('pianta-file'),
                onPressed: () async {
                  final f = await scegliFileGrande(const ['dxf']);
                  if (f == null) return;
                  aggiorna(() {
                    file = f;
                    percorso = null;
                    titoloDa(f.nome);
                  });
                },
                icon: const Icon(Icons.upload_file),
                label: const Text('Dal computer'),
              ),
              OutlinedButton.icon(
                key: const ValueKey('pianta-archivio'),
                onPressed: () async {
                  final p = await scegliDallArchivio(context, elenco: '$percorsoBim/piante/archivio', tipi: 'file DXF');
                  if (p == null) return;
                  aggiorna(() {
                    percorso = p;
                    file = null;
                    titoloDa(p);
                  });
                },
                icon: const Icon(Icons.folder_open_outlined),
                label: const Text('Prendi dall\'archivio'),
              ),
            ]),
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 8),
              child: Text(file != null ? '${file!.nome} (${dimensioneFile(file!.dimensione)})' : (percorso ?? 'Nessun file scelto. Un DWG si apre nel CAD e si salva in DXF.')),
            ),
          ],
          TextField(key: const ValueKey('pianta-titolo'), controller: titolo, decoration: const InputDecoration(labelText: 'Titolo', isDense: true)),
          spazio,
          if (voci.isNotEmpty) ...[
            SceltaBim(
              etichetta: 'Piano del modello',
              tutti: 'Nessuno: scrivo la quota',
              valore: voci.entries.where((v) => v.value['nome'] == piano && _virgola(v.value['quota']) == quota.text.trim()).firstOrNull?.key,
              voci: {for (final v in voci.keys) v: v},
              onCambia: (v) => aggiorna(() {
                piano = v == null ? null : testoDi(voci[v]!['nome']);
                if (v != null) quota.text = _virgola(voci[v]!['quota']);
              }),
            ),
            spazio,
          ],
          TextField(
            key: const ValueKey('pianta-quota'),
            controller: quota,
            keyboardType: const TextInputType.numberWithOptions(decimal: true, signed: true),
            onChanged: (_) => aggiorna(() {}),
            decoration: const InputDecoration(labelText: 'Quota (metri)', helperText: 'Quella del modello: il disegno si vede a questa altezza.', isDense: true),
          ),
          spazio,
          SceltaBim(
            etichetta: 'Unità di misura del disegno',
            tutti: pianta == null ? 'Quella scritta nel file' : null,
            valore: unita,
            voci: unitaPianta,
            onCambia: (v) => aggiorna(() => unita = v),
          ),
          if (padiglioni.isNotEmpty) ...[
            spazio,
            SceltaBim(
              etichetta: 'Padiglione',
              tutti: 'Tutta la sede',
              valore: padiglione == null ? null : '$padiglione',
              voci: {for (final p in padiglioni) '${p['id']}': testoDi(p['etichetta'])},
              onCambia: (v) => aggiorna(() => padiglione = v == null ? null : int.tryParse(v) ?? v),
            ),
          ],
          spazio,
          TextField(controller: note, minLines: 1, maxLines: 4, decoration: const InputDecoration(labelText: 'Note', isDense: true)),
        ])),
    salva: () async {
      if (pianta == null && file == null && percorso == null) throw 'Scegli il file DXF.';
      if (titolo.text.trim().isEmpty) throw 'Scrivi il titolo della pianta.';
      final q = double.tryParse(quota.text.trim().replaceAll(',', '.'));
      if (q == null) throw 'La quota è un numero, in metri: per esempio 3,50.';
      final p = piani.where((x) => x['nome'] == piano).toList();
      dati = {
        'titolo': titolo.text.trim(),
        // se la quota non è più quella del piano scelto, il nome non vale
        'piano': p.isEmpty || p.any((x) => _virgola(x['quota']) == _virgola(q)) ? piano : null,
        'quota': q,
        'unita': ?unita,
        'padiglione_id': padiglione,
        'note': note.text.trim().isEmpty ? null : note.text.trim(),
        if (pianta == null) ...{'sede_id': sede['id'], 'percorso': ?percorso},
      };
    },
  );
  return ok ? (dati: dati, file: file) : null;
}
