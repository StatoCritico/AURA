import 'dart:async';

import 'package:flutter/material.dart';
import 'package:pointer_interceptor/pointer_interceptor.dart';
import 'package:provider/provider.dart';

import '../../util/download.dart';
import '../comuni.dart';
import '../crediti.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'api_bim.dart';
import 'caricamento.dart';
import 'comuni_bim.dart';
import 'modulo_nuvola.dart';
import 'sedi.dart';
import 'stato_bim.dart';
import 'visualizzatore.dart';

/// BIM → Modelli → Rilievi: le nuvole di punti della sede (LAS, LAZ, PLY, E57), da vedere sopra i modelli nel
/// visualizzatore. Le prepara il worker; ogni riga dice quanto spazio occupa e come lo si libera.
class NuvoleBim extends StatefulWidget {
  const NuvoleBim({super.key});

  @override
  State<NuvoleBim> createState() => _NuvoleBimState();
}

String numeroPunti(Object? n) {
  if (n is! num) return '';
  if (n >= 1e6) return '${(n / 1e6).toStringAsFixed(1).replaceAll('.', ',')} milioni di punti';
  final cifre = '${n.toInt()}';
  return '${cifre.replaceAllMapped(RegExp(r'(\d)(?=(\d{3})+$)'), (m) => '${m[1]}.')} punti';
}

/// Com'è posizionato il rilievo rispetto al modello.
String posizioneNuvola(Riga n) {
  final a = n['allineamento'];
  if (a is! Map) return 'Coordinate del file';
  if (a['modo'] != 'punti') return 'Posizione scritta a mano';
  return 'Allineata con ${vociDi(a['coppie']).length} coppie di punti, errore ${testoDi(a['errore_mm']).replaceAll('.', ',')} mm';
}

String _dimensione(Object? byte) => byte == 0 || byte == null ? '0 MB' : dimensioneFile(byte);

class _NuvoleBimState extends State<NuvoleBim> {
  String? _sede;
  List<Riga> _righe = const [];
  List<Riga> _eliminate = const [];
  Riga _limiti = const {};
  bool _carico = false;
  Object? _errore;
  Timer? _timer;
  bool _attesa = false; // qualcosa era in lavorazione al giro prima

  static const _ogni = Duration(seconds: 5);

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final sede = context.watch<StatoBim>().sedeId;
    if (sede != _sede) {
      _sede = sede;
      _righe = _eliminate = const [];
      _carica(attesa: true);
    }
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  Future<void> _carica({bool attesa = false}) async {
    _timer?.cancel();
    final sede = _sede;
    if (sede == null) return;
    if (attesa) {
      _carico = true;
      _errore = null;
    }
    final api = apiDi(context);
    try {
      final r = await Future.wait([
        api.get('$percorsoBim/nuvole', query: {'sede_id': sede}),
        api.get('$percorsoBim/nuvole', query: {'sede_id': sede, 'eliminate': '1'}),
        api.get('$percorsoBim/nuvole/limiti'),
      ]);
      if (!mounted || sede != _sede) return;
      setState(() {
        _righe = elencoDi(r[0]);
        _eliminate = elencoDi(r[1]);
        _limiti = oggettoDi(r[2]);
        _carico = false;
        _errore = null;
      });
      if (_righe.any(inLavorazione)) {
        _timer = Timer(_ogni, _carica);
        _attesa = true;
      } else if (_attesa) {
        _attesa = false;
        CaricamentoBim.tuttoPronto();
      }
    } catch (e) {
      if (!mounted || sede != _sede) return;
      setState(() {
        _carico = false;
        if (_righe.isEmpty) _errore = e;
      });
      if (_righe.isNotEmpty) _timer = Timer(_ogni * 2, _carica);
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
    final r = await apriNuovaNuvola(context, sede: context.read<StatoBim>().sede!, limiti: _limiti);
    if (r == null || !mounted) return;
    final file = r.file;
    if (file == null) {
      await _esegui(() => api.post('$percorsoBim/nuvole', r.dati), 'Rilievo preso dall\'archivio: la preparazione parte da sola');
      return;
    }
    CaricamentoBim.avvia(api, file, tipo: 'nuvola', (caricamento) async {
      await api.post('$percorsoBim/nuvole', {...r.dati, 'caricamento_id': caricamento});
      if (mounted) _carica();
    });
  }

  /// Nel visualizzatore, con i modelli già aperti; se non ce ne sono si chiede.
  Future<void> _apri(Riga n) async {
    final stato = context.read<StatoBim>();
    if (stato.aperti.isEmpty) {
      final soli = await showDialog<bool>(
        context: context,
        builder: (c) => PointerInterceptor(
          child: AlertDialog(
            title: Text('Apri «${testoDi(n['titolo'])}»'),
            content: const Text('Nel visualizzatore non c\'è nessun modello aperto. Vuoi vedere il rilievo sopra i modelli della sede, o da solo?'),
            actions: [
              TextButton(onPressed: () => Navigator.pop(c), child: const Text('Annulla')),
              TextButton(key: const ValueKey('nuvola-da-sola'), onPressed: () => Navigator.pop(c, true), child: const Text('Da solo')),
              FilledButton(onPressed: () => Navigator.pop(c, false), child: const Text('Scegli i modelli')),
            ],
          ),
        ),
      );
      if (soli == null || !mounted) return;
      if (!soli) {
        await scegliModelli(context);
        if (!mounted || stato.aperti.isEmpty) return;
      }
    }
    stato.mostraNuvola('${n['id']}', testoDi(n['titolo']));
  }

  Future<void> _elimina(Riga n) async {
    if (!await conferma(context, 'Eliminare «${n['titolo']}»?',
        'Il rilievo non compare più nell\'elenco e nel visualizzatore. I file restano (${_dimensione(n['spazio'])}): si può ripristinare, '
        'o liberare lo spazio, da «Eliminati» in fondo alla pagina.')) {
      return;
    }
    if (!mounted) return;
    final stato = context.read<StatoBim>();
    final api = apiDi(context);
    await _esegui(() async {
      await api.delete('$percorsoBim/nuvole/${n['id']}');
      stato.togliNuvola('${n['id']}');
    }, 'Rilievo eliminato');
  }

  Future<void> _libera(Riga n, String cosa) async {
    final tutto = cosa == 'tutto';
    final ok = await conferma(
      context,
      tutto ? 'Liberare lo spazio di «${n['titolo']}»?' : 'Togliere il file originale di «${n['titolo']}»?',
      tutto
          ? 'Si cancellano per sempre ${_dimensione(n['spazio'])}: il rilievo non si potrà più ripristinare.'
              '${n['originale'] == 'archivio' ? ' Il file di partenza, che sta in un\'altra cartella dell\'archivio, non si tocca.' : ''}'
          : 'Si cancellano per sempre ${_dimensione(n['spazio_originale'])}. Il rilievo si continua a vedere, ma non si potrà più '
              'scaricare il file né prepararlo di nuovo con un altro dettaglio.',
    );
    if (!ok || !mounted) return;
    final api = apiDi(context);
    await _esegui(() async {
      await api.post('$percorsoBim/nuvole/${n['id']}/libera', {'cosa': cosa, 'conferma': n['titolo']});
    }, 'Spazio liberato');
  }

  @override
  Widget build(BuildContext context) {
    final stato = context.watch<StatoBim>();
    if (stato.sede == null) return const ServeLaSede(perche: 'I rilievi si guardano e si caricano sede per sede.');
    final limiti = oggettoDi(_limiti['limiti']);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      const BarraCaricamento(),
      Padding(
        padding: const EdgeInsets.fromLTRB(12, 10, 12, 4),
        child: Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
          AzioneModifica(
            child: FilledButton.icon(
              key: const ValueKey('nuvola-nuova'),
              onPressed: _nuova,
              icon: const Icon(Icons.add),
              label: const Text('Nuovo rilievo'),
            ),
          ),
          IconButton(tooltip: 'Aggiorna', icon: const Icon(Icons.refresh), onPressed: _carica),
          ScaricaTabella.mappe(titolo: 'Rilievi BIM', elenco: _righe, colonne: {
            'Sede': (r) => r['sede'],
            'Padiglione': (r) => r['padiglione'],
            'Titolo': (r) => r['titolo'],
            'Data del rilievo': (r) => r['data_rilievo'],
            'Eseguito da': (r) => r['eseguito_da'],
            'Punti': (r) => r['punti'],
            'Punti nel file': (r) => r['punti_originali'],
            'Spazio (byte)': (r) => r['spazio'],
            'Stato': (r) => testoDi(r['stato']).replaceAll('_', ' '),
            'File': (r) => r['nome_file'],
            'Posizione': posizioneNuvola,
            'Note': (r) => r['note'],
          }),
          if (vedeScheda(context, 'bim', 'Configurazione') && !solaLetturaScheda(context, 'bim', 'Configurazione'))
            TextButton.icon(
              key: const ValueKey('nuvole-limiti'),
              onPressed: _limiti.isEmpty
                  ? null
                  : () async {
                      if (await apriLimitiNuvole(context, _limiti) && mounted) _carica();
                    },
              icon: const Icon(Icons.tune, size: 18),
              label: const Text('Limiti'),
            ),
          if (_limiti.isNotEmpty)
            Text(
              [
                'I rilievi di tutte le sedi occupano ${_dimensione(_limiti['occupato'])}'
                    '${limiti['spazio_totale_mb'] is num && limiti['spazio_totale_mb'] != 0 ? ' su ${dimensioneFile((limiti['spazio_totale_mb'] as num) * 1048576)}' : ''}',
                if (_limiti['libero'] is num) '${dimensioneFile(_limiti['libero'])} liberi nell\'archivio',
              ].join(', '),
              style: Theme.of(context).textTheme.bodySmall,
            ),
        ]),
      ),
      Expanded(child: _corpo()),
      if (!schermoPiccolo(context)) const CreditiPagina(['numpy', 'lazrs', 'pye57']),
    ]);
  }

  Widget _corpo() {
    if (_carico) return const Center(child: CircularProgressIndicator(semanticsLabel: 'Caricamento in corso'));
    if (_errore != null) {
      return RiquadroAvviso(
        icona: Icons.error_outline,
        errore: true,
        titolo: 'Elenco dei rilievi non disponibile',
        righe: ['$_errore'],
        azioni: [TextButton.icon(onPressed: () => _carica(), icon: const Icon(Icons.refresh), label: const Text('Riprova'))],
      );
    }
    return ListView(padding: const EdgeInsets.fromLTRB(12, 4, 12, 12), children: [
      if (_righe.isEmpty)
        const RiquadroAvviso(
          icona: Icons.blur_on,
          titolo: 'Nessun rilievo per questa sede',
          righe: [
            'Con «Nuovo rilievo» si carica la nuvola di punti di un laser scanner o di un drone (LAS, LAZ, PLY o E57) e la si vede sopra il modello.',
          ],
        ),
      for (final n in _righe) _scheda(n),
      if (_eliminate.isNotEmpty) _eliminati(),
    ]);
  }

  Widget _scheda(Riga n) {
    final tema = Theme.of(context);
    final api = apiDi(context);
    final id = '${n['id']}';
    final pronto = n['visibile'] == true;
    final statistiche = oggettoDi(n['statistiche']);
    final (testo, colore, icona) = switch (n['stato']) {
      'pronto' => ('Pronto', Colors.green.shade800, Icons.check),
      'in_corso' => ('Preparazione ${n['avanzamento'] ?? 0}%', tema.colorScheme.primary, Icons.sync),
      'in_coda' => ('In coda', tema.colorScheme.primary, Icons.schedule),
      'errore' => ('Preparazione non riuscita', tema.colorScheme.error, Icons.error_outline),
      final altro => (testoDi(altro), tema.colorScheme.onSurfaceVariant, Icons.help_outline),
    };
    final data = daIso(n['data_rilievo'] as String?);
    final sfoltito = n['punti'] is num && n['punti_originali'] is num && (n['punti'] as num) < (n['punti_originali'] as num);
    return Card(
      key: ValueKey('nuvola-$id'),
      margin: const EdgeInsets.only(bottom: 10),
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 8, 4, 8),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Expanded(
              child: Padding(
                padding: const EdgeInsets.only(top: 8),
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text(testoDi(n['titolo']), style: tema.textTheme.titleMedium),
                  const SizedBox(height: 6),
                  Wrap(spacing: 6, runSpacing: 4, children: [
                    EtichettaStato(testo, colore: colore, icona: icona),
                    if (data != null) EtichettaStato('Rilievo del ${giornoNuvola(data)}', icona: Icons.event_outlined),
                    if (testoDi(n['eseguito_da']).isNotEmpty) EtichettaStato(testoDi(n['eseguito_da']), icona: Icons.engineering_outlined),
                    if (testoDi(n['padiglione']).isNotEmpty) EtichettaStato(testoDi(n['padiglione']), icona: Icons.domain_outlined),
                  ]),
                ]),
              ),
            ),
            AzioneModifica(
              child: PopupMenuButton<String>(
                key: ValueKey('nuvola-azioni-$id'),
                tooltip: 'Azioni sul rilievo',
                onSelected: (v) async {
                  switch (v) {
                    case 'modifica':
                      if (await apriModificaNuvola(context, n) && mounted) _carica();
                    case 'posizione':
                      if (await apriPosizioneNuvola(context, n) && mounted) _carica();
                    case 'riprepara':
                      if (await apriRipreparaNuvola(context, n) && mounted) _carica();
                    case 'libera':
                      _libera(n, 'originale');
                    case 'elimina':
                      _elimina(n);
                  }
                },
                itemBuilder: (_) => [
                  voceMenu('modifica', 'Modifica i dati'),
                  if (pronto) voceMenu('posizione', 'Scrivi la posizione'),
                  if (n['originale'] != null && n['stato'] != 'in_corso')
                    voceMenu('riprepara', 'Prepara di nuovo'),
                  if (n['originale'] == 'copia' && n['stato'] == 'pronto')
                    voceMenu('libera', 'Togli l\'originale (${_dimensione(n['spazio_originale'])})'),
                  voceMenu('elimina', 'Elimina'),
                ],
              ),
            ),
          ]),
          const SizedBox(height: 6),
          Text(
            [
              if (n['punti'] is num) numeroPunti(n['punti']) else if (n['punti_originali'] is num) numeroPunti(n['punti_originali']),
              if (sfoltito) 'nel file ${numeroPunti(n['punti_originali'])}',
              if (statistiche['passo_mm'] is num && statistiche['passo_mm'] != 0) 'al più un punto ogni ${testoDi(statistiche['passo_mm']).replaceAll('.', ',')} mm',
              testoDi(n['nome_file']),
            ].where((x) => x.isNotEmpty).join(' · '),
            style: tema.textTheme.bodySmall,
          ),
          Text(
            'Occupa ${_dimensione(n['spazio'])}${switch (n['originale']) {
              'copia' => ' (di cui ${_dimensione(n['spazio_originale'])} il file originale)',
              'archivio' => ' (il file originale resta dov\'è, nell\'archivio)',
              _ => ' (file originale non conservato)',
            }}',
            style: tema.textTheme.bodySmall,
          ),
          Text(posizioneNuvola(n), style: tema.textTheme.bodySmall),
          if (n['stato'] != 'pronto' && testoDi(n['errore']).isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(top: 4),
              child: Text(testoDi(n['errore']), style: n['stato'] == 'errore' ? TextStyle(color: tema.colorScheme.error) : null),
            ),
          for (final a in vociDi(statistiche['avvisi']))
            Padding(padding: const EdgeInsets.only(top: 4), child: Text('$a', style: tema.textTheme.bodySmall)),
          if (testoDi(n['note']).isNotEmpty) Padding(padding: const EdgeInsets.only(top: 6), child: Text(testoDi(n['note']))),
          Wrap(spacing: 4, children: [
            if (pronto)
              TextButton.icon(
                key: ValueKey('nuvola-apri-$id'),
                onPressed: () => _apri(n),
                icon: const Icon(Icons.threed_rotation, size: 18),
                label: const Text('Apri nel visualizzatore'),
              ),
            if (n['originale'] != null)
              AzioneModifica(
                child: TextButton.icon(
                  key: ValueKey('nuvola-originale-$id'),
                  onPressed: () => salvaFile(api, '$percorsoBim/nuvole/$id/originale', testoDi(n['nome_file'])),
                  icon: const Icon(Icons.download_outlined, size: 18),
                  label: const Text('Originale'),
                ),
              ),
          ]),
        ]),
      ),
    );
  }

  Widget _eliminati() {
    final spazio = _eliminate.fold<num>(0, (s, n) => s + ((n['spazio'] as num?) ?? 0));
    return ExpansionTile(
      key: const ValueKey('nuvole-eliminate'),
      shape: const Border(),
      title: Text('Eliminati (${_eliminate.length}): occupano ancora ${_dimensione(spazio)}'),
      children: [
        for (final n in _eliminate)
          ListTile(
            title: Text(testoDi(n['titolo'])),
            subtitle: Text('${_dimensione(n['spazio'])}, eliminato il ${dataOra(n['eliminato_il'])}'),
            trailing: AzioneModifica(
              child: Row(mainAxisSize: MainAxisSize.min, children: [
                IconButton(
                  tooltip: 'Ripristina',
                  icon: const Icon(Icons.restore),
                  onPressed: () => _esegui(() => apiDi(context).post('$percorsoBim/nuvole/${n['id']}/ripristina'), 'Rilievo ripristinato'),
                ),
                IconButton(
                  key: ValueKey('nuvola-libera-${n['id']}'),
                  tooltip: 'Libera lo spazio',
                  icon: const Icon(Icons.delete_forever_outlined),
                  onPressed: () => _libera(n, 'tutto'),
                ),
              ]),
            ),
          ),
      ],
    );
  }
}
