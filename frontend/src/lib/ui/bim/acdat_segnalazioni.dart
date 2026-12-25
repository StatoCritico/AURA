import 'package:flutter/material.dart';

import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'acdat.dart';
import 'acdat_invio.dart';
import 'comuni_bim.dart';

const _stati = {
  'conflitto': ('In conflitto', Icons.warning_amber_outlined),
  'modificata_qui': ('Cambiata in AURA', Icons.edit_outlined),
  'solo_qui': ('Solo in AURA', Icons.home_outlined),
  'allineata': ('Allineata', Icons.check),
  'eliminata_qui': ('Eliminata in AURA', Icons.delete_outline),
  'sparita': ('Non più nell\'ACDat', Icons.cloud_off_outlined),
};

/// Le voci di un menu con i progetti; ricorda quello scelto.
class ScegliProgetto extends StatelessWidget {
  const ScegliProgetto({super.key, required this.progetti, required this.valore, required this.onCambia, this.tutti});

  final List<Riga> progetti;
  final String? valore;
  final ValueChanged<String?> onCambia;
  final String? tutti;

  @override
  Widget build(BuildContext context) => ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 480),
        child: SceltaBim(
          etichetta: 'Progetto',
          valore: valore,
          tutti: tutti,
          voci: {for (final p in progetti) '${p['id']}': '${p['nome']} (${p['collegamento']})'},
          onCambia: onCambia,
        ),
      );
}

/// ACDat → Segnalazioni: confronto fra AURA e ACDat, conflitti da risolvere, invio con anteprima.
class SegnalazioniAcdat extends StatefulWidget {
  const SegnalazioniAcdat({super.key});

  @override
  State<SegnalazioniAcdat> createState() => _SegnalazioniAcdatState();
}

class _SegnalazioniAcdatState extends State<SegnalazioniAcdat> {
  late Future<List<Riga>> _progetti = _leggiProgetti();
  Future<List<Riga>>? _elenco;
  String? _progetto;
  final _scelte = <String>{};
  bool _attendo = false;

  Future<List<Riga>> _leggiProgetti() async {
    final r = [for (final p in elencoDi(await apiDi(context).get('$percorsoAcdat/progetti'))) if (testoDi(p['esterno_id']).isNotEmpty) p];
    if (r.isNotEmpty) {
      _progetto = '${r.first['id']}';
      _elenco = _leggi();
    }
    return r;
  }

  Future<List<Riga>> _leggi() async =>
      elencoDi(await apiDi(context).get('$percorsoAcdat/segnalazioni', query: {'progetto_id': _progetto!}), 'segnalazioni');

  void _carica() => setState(() {
        _scelte.clear();
        _elenco = _leggi();
      });

  Future<void> _invia() async {
    setState(() => _attendo = true);
    final r = await anteprimaInvio(context, 'segnalazioni', {'progetto_id': _progetto, 'segnalazioni': _scelte.toList()});
    if (!mounted) return;
    setState(() => _attendo = false);
    if (r == null) return;
    final esito = oggettoDi(r['esito']);
    final fallite = [for (final s in elencoDi(esito['segnalazioni'])) if (testoDi(s['errore']).isNotEmpty) 'n. ${s['numero']}: ${s['errore']}'];
    final riuscite = (esito['riuscite'] as num?)?.toInt() ?? 0;
    fallite.isEmpty
        ? mostraMessaggio(context, riuscite == 1 ? 'Inviata 1 segnalazione' : 'Inviate $riuscite segnalazioni')
        : mostraErrore(context, 'Inviate $riuscite, non riuscite ${fallite.length}. ${fallite.take(3).join(' ')}');
    _carica();
  }

  Future<void> _risolvi(Riga s, String tieni) async {
    if (tieni == 'acdat' &&
        !await conferma(context, 'Prendi i valori dell\'ACDat', 'In AURA i valori mostrati a sinistra si perdono e restano quelli dell\'ACDat.')) {
      return;
    }
    if (!mounted) return;
    try {
      await apiDi(context).post('$percorsoAcdat/segnalazioni/${s['id']}/risolvi', {'tieni': tieni, 'impronta': s['impronta']});
      if (!mounted) return;
      mostraMessaggio(context, tieni == 'aura' ? 'Restano i valori di AURA: per mandarli all\'ACDat sceglila e usa «Invia»' : 'Presi i valori dell\'ACDat');
      _carica();
    } catch (e) {
      if (!mounted) return;
      mostraErrore(context, e);
      _carica(); // il confronto può essere cambiato
    }
  }

  @override
  Widget build(BuildContext context) => Caricamento<List<Riga>>(
        future: _progetti,
        riprova: () => setState(() => _progetti = _leggiProgetti()),
        builder: (context, progetti) {
          if (progetti.isEmpty) {
            return const RiquadroAvviso(
              icona: Icons.forum_outlined,
              titolo: 'Nessun progetto con le segnalazioni',
              righe: ['Serve un ACDat che offre la BCF API e un suo progetto associato nella scheda Progetti. Le segnalazioni si scambiano anche '
                  'con i file .bcfzip, da Cantiere e BCF.'],
            );
          }
          return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 12, 16, 4),
              child: Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
                ScegliProgetto(
                  progetti: progetti,
                  valore: _progetto,
                  onCambia: (v) {
                    _progetto = v;
                    _carica();
                  },
                ),
                AzioneModifica(
                  child: FilledButton.icon(
                    key: const ValueKey('acdat-invia'),
                    onPressed: _scelte.isEmpty || _attendo ? null : _invia,
                    icon: const Icon(Icons.north_east),
                    label: Text(_attendo ? 'Attendi…' : _scelte.isEmpty ? 'Invia' : 'Invia (${_scelte.length})'),
                  ),
                ),
                IconButton(tooltip: 'Rileggi', icon: const Icon(Icons.refresh), onPressed: _carica),
              ]),
            ),
            Expanded(
              child: Caricamento<List<Riga>>(
                future: _elenco!,
                riprova: _carica,
                builder: (context, righe) => righe.isEmpty
                    ? const Center(child: Text('Nessuna segnalazione: usa «Aggiorna dall\'ACDat» nella scheda Progetti.'))
                    : ListView(padding: const EdgeInsets.fromLTRB(16, 4, 16, 16), children: [
                        Align(
                          alignment: Alignment.centerRight,
                          child: ScaricaTabella.mappe(titolo: 'Segnalazioni ACDat', elenco: righe, colonne: {
                            'Numero': 'numero',
                            'Titolo': 'titolo',
                            'Confronto': (s) => _stati[s['stato']]?.$1 ?? s['stato'],
                            'Stato': 'stato_bcf',
                            'Numero nell\'ACDat': 'id_server',
                          }),
                        ),
                        for (final s in righe) _riga(s),
                      ]),
              ),
            ),
          ]);
        },
      );

  Widget _riga(Riga s) {
    final id = testoDi(s['segnalazione_id']);
    final conflitto = s['stato'] == 'conflitto';
    final inviabile = id.isNotEmpty && const {'solo_qui', 'modificata_qui', 'allineata'}.contains(s['stato']) && !soloConsultazione(context);
    final (detto, icona) = _stati[s['stato']] ?? ('${s['stato']}', Icons.help_outline);
    return Card(
      key: ValueKey('acdat-segnalazione-${s['guid']}'),
      child: Padding(
        padding: const EdgeInsets.all(8),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Checkbox(
              semanticLabel: 'Scegli la segnalazione ${s['numero'] ?? ''}',
              value: _scelte.contains(id),
              onChanged: inviabile ? (v) => setState(() => v == true ? _scelte.add(id) : _scelte.remove(id)) : null,
            ),
            Expanded(
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text([if (s['numero'] != null) 'n. ${s['numero']}', testoDi(s['titolo'])].join(' – '), style: Theme.of(context).textTheme.titleSmall),
                const SizedBox(height: 4),
                Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
                  EtichettaStato(detto, icona: icona, colore: coloreEsito(context, s['stato'])),
                  Text(testoDi(s['stato_bcf'])),
                  if (testoDi(s['id_server']).isNotEmpty) Text('nell\'ACDat: ${s['id_server']}'),
                ]),
              ]),
            ),
          ]),
          if (conflitto) _conflitto(s),
        ]),
      ),
    );
  }

  Widget _conflitto(Riga s) {
    String v(Object? x) => x is List ? (x.isEmpty ? 'vuoto' : x.join(', ')) : testoDi(x).isEmpty ? 'vuoto' : '$x';
    return Padding(
      padding: const EdgeInsets.all(8),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        const Text('È cambiata da tutte e due le parti: AURA non ha toccato niente. Scegli quali valori tenere.'),
        for (final c in elencoDi(s['confronto'])) ...[
          const SizedBox(height: 8),
          Text('${c['nome']}', style: const TextStyle(fontWeight: FontWeight.w600)),
          Text('AURA: ${v(c['aura'])}'),
          Text('ACDat: ${v(c['acdat'])}'),
        ],
        const SizedBox(height: 8),
        Wrap(spacing: 8, runSpacing: 8, children: [
          AzioneModifica(
            child: OutlinedButton(
              key: ValueKey('acdat-tieni-aura-${s['id']}'),
              onPressed: () => _risolvi(s, 'aura'),
              child: const Text('Tieni AURA'),
            ),
          ),
          AzioneModifica(
            child: OutlinedButton(
              key: ValueKey('acdat-tieni-acdat-${s['id']}'),
              onPressed: () => _risolvi(s, 'acdat'),
              child: const Text('Prendi l\'ACDat'),
            ),
          ),
        ]),
      ]),
    );
  }
}
