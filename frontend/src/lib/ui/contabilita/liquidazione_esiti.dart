import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'liquidazione_comuni.dart';
import 'liquidazione_trasmetti.dart';

/// Passo 4: le fatture trasmesse e liquidate e il registro degli invii.
class PassoEsiti extends StatefulWidget {
  const PassoEsiti({super.key, required this.situazione, required this.apri});

  final Riga situazione;
  final Future<bool> Function(String id) apri;

  @override
  State<PassoEsiti> createState() => _PassoEsitiState();
}

class _PassoEsitiState extends State<PassoEsiti> {
  bool _invii = false;

  bool get _firma => widget.situazione['ruolo'] == 'rup' || widget.situazione['admin'] == true;

  Future<void> _copia(List<Riga> scelte) async {
    final r = await prova(context, () async => await context.read<ApiClient>().post(
        '$baseLiquidazione/fatture/salva-nel-contratto', {'fatture': [for (final x in scelte) x['id']]}) as Riga);
    if (r == null || !mounted) return;
    await showDialog<void>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('Copia nella cartella del contratto'),
        content: SizedBox(
          width: 480,
          child: SingleChildScrollView(
            child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, spacing: 6, children: [
              Text((r['salvati'] as List).isEmpty ? 'Nessuna copia nuova: i documenti ci sono già.' : 'Copie fatte:'),
              for (final p in r['salvati'] as List) SelectableText('$p'),
              for (final a in r['avvisi'] as List) Text('$a', style: TextStyle(color: Theme.of(c).colorScheme.error)),
            ]),
          ),
        ),
        actions: [TextButton(onPressed: () => Navigator.pop(c), child: const Text('Chiudi'))],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final scelta = SegmentedButton<bool>(
      segments: const [ButtonSegment(value: false, label: Text('Fatture')), ButtonSegment(value: true, label: Text('Invii'))],
      selected: {_invii},
      onSelectionChanged: (v) => setState(() => _invii = v.first),
    );
    if (_invii) return RegistroInvii(testata: scelta, risolvi: _firma);
    return ElencoLiquidazione(
      stati: const ['trasmessa', 'liquidata'],
      sceltaStati: const {'trasmessa': 'Trasmesse', 'liquidata': 'Liquidate'},
      rup: righe(widget.situazione['rup']),
      testata: Align(alignment: Alignment.centerLeft, child: scelta),
      apri: widget.apri,
      vuoto: 'Nessuna fattura trasmessa.',
      azioni: !_firma
          ? null
          : (scelte, ricarica) => [
                if (scelte.every((r) => r['stato'] == 'trasmessa'))
                  AzioneModifica(
                    child: OutlinedButton.icon(
                        key: const ValueKey('invia-di-nuovo'),
                        onPressed: () async {
                          if (await trasmetti(context, widget.situazione, scelte, nuovoInvio: true)) await ricarica();
                        },
                        icon: const Icon(Icons.forward_to_inbox_outlined),
                        label: const Text('Invia di nuovo')),
                  ),
                AzioneModifica(
                  child: OutlinedButton.icon(
                      onPressed: () => _copia(scelte), icon: const Icon(Icons.drive_file_move_outlined), label: const Text('Copia nella cartella del contratto')),
                ),
              ],
    );
  }
}

class RegistroInvii extends StatefulWidget {
  const RegistroInvii({super.key, required this.testata, required this.risolvi});

  final Widget testata;
  final bool risolvi;

  @override
  State<RegistroInvii> createState() => _RegistroInviiState();
}

class _RegistroInviiState extends State<RegistroInvii> {
  List<Riga>? _invii;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addPostFrameCallback((_) => mounted ? _carica() : null);
  }

  Future<void> _carica() async {
    final r = await prova(context, () async => await context.read<ApiClient>().get('$baseLiquidazione/trasmissioni') as Riga);
    if (mounted) setState(() => _invii = righe(r?['trasmissioni']));
  }

  Future<void> _esito(Riga t, bool arrivata) async {
    await prova(context, () => context.read<ApiClient>().post('$baseLiquidazione/trasmissioni/${t['id']}/esito', {'arrivata': arrivata}));
    if (mounted) await _carica();
  }

  @override
  Widget build(BuildContext context) {
    final invii = _invii;
    return ListView(padding: const EdgeInsets.all(16), children: [
      Align(alignment: Alignment.centerLeft, child: widget.testata),
      const SizedBox(height: 12),
      if (invii == null) const LinearProgressIndicator(),
      if (invii != null && invii.isEmpty) const Text('Nessun invio.'),
      if (invii != null && invii.isNotEmpty)
        Align(
          alignment: Alignment.centerLeft,
          child: ScaricaTabella.mappe(
            titolo: 'Invii agli amministrativi',
            elenco: invii,
            limite: 200,
            tutte: () async => righe((await context.read<ApiClient>().get('$baseLiquidazione/trasmissioni', query: {'righe': 'tutte'}) as Map)['trasmissioni']),
            colonne: {
              'Quando': 'quando', 'Mittente': (t) => t['mittente'] ?? t['utente'], 'Nuovo invio': 'nuovo_invio', 'Incerta': 'incerta',
              'Allegati': (t) => [for (final m in righe(t['messaggi'])) for (final a in righe(m['allegati'])) a['nome']].join('; '),
            },
          ),
        ),
      for (final t in invii ?? const <Riga>[])
        Card(
          child: Padding(
            padding: const EdgeInsets.all(12),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, spacing: 6, children: [
              Text('${quandoOra(t['quando'])}, ${t['mittente'] ?? t['utente']}${t['nuovo_invio'] == true ? ' (nuovo invio)' : ''}', style: Theme.of(context).textTheme.bodySmall),
              EsitoTrasmissione(t),
              if (t['incerta'] == true) ...[
                const Text('L\'invio si è interrotto: AURA non sa se l\'e-mail è partita e non la rimanda da sola. Chiedi agli amministrativi se è arrivata.'),
                if (widget.risolvi)
                  Wrap(spacing: 8, children: [
                    AzioneModifica(child: OutlinedButton(onPressed: () => _esito(t, true), child: const Text('È arrivata'))),
                    AzioneModifica(child: OutlinedButton(onPressed: () => _esito(t, false), child: const Text('Non è arrivata'))),
                  ]),
              ],
              for (final m in righe(t['messaggi']))
                for (final a in righe(m['allegati'])) SelectableText('${a['nome']} · SHA-256 ${a['sha256']}', style: Theme.of(context).textTheme.labelSmall),
            ]),
          ),
        ),
    ]);
  }
}
