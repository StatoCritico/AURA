import 'package:flutter/material.dart';

import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';

/// AURA – percorsi dell'archivio: la cartella CONTRATTI montata sul server
/// (AURA_ARCHIVIO_CONTRATTI): i contratti stanno nella radice stessa (regole v04; accordi quadro AQNN nella radice) e catasto ed
/// energia hanno una sottocartella configurabile. Riutilizzabile: in Amministrazione → Configurazione → Percorsi
/// (modificabile) e in Archivi (`PercorsiPanel(modificabile: false)`).
class PercorsiPanel extends StatefulWidget {
  const PercorsiPanel({super.key, this.modificabile = false});

  /// Con true (solo l'amministratore dell'ente) le sottocartelle si cambiano e si creano.
  final bool modificabile;

  @override
  State<PercorsiPanel> createState() => _PercorsiPanelState();
}

class _PercorsiPanelState extends State<PercorsiPanel> {
  late Future<Map<String, dynamic>> _dati;
  final Map<String, TextEditingController> _campi = {};
  bool _invio = false;

  @override
  void initState() {
    super.initState();
    _carica();
  }

  @override
  void dispose() {
    for (final c in _campi.values) {
      c.dispose();
    }
    super.dispose();
  }

  void _aggiorna(Map<String, dynamic> d) {
    for (final p in (d['percorsi'] as List).cast<Map<String, dynamic>>()) {
      _campi.putIfAbsent(p['chiave'] as String, TextEditingController.new).text = p['sottocartella'] as String;
    }
  }

  void _carica() => setState(() {
        _dati = apiDi(context).get('/api/v1/amministrazione/percorsi').then((v) {
          final d = v as Map<String, dynamic>;
          _aggiorna(d);
          return d;
        });
      });

  Future<void> _esegui(Future<dynamic> Function() azione, String messaggio) async {
    setState(() => _invio = true);
    try {
      final d = await azione() as Map<String, dynamic>;
      if (!mounted) return;
      _aggiorna(d);
      setState(() => _dati = Future.value(d));
      final create = (d['create'] as List?)?.length;
      mostraMessaggio(context, create == null ? messaggio : '$messaggio: $create');
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _invio = false);
    }
  }

  Future<void> _salva() => _esegui(
        () => apiDi(context).put('/api/v1/amministrazione/percorsi', {
          'sottocartelle': {for (final e in _campi.entries) e.key: e.value.text.trim()},
        }),
        'Percorsi salvati',
      );

  Future<void> _creaCartelle() => _esegui(
        () => apiDi(context).post('/api/v1/amministrazione/percorsi/crea-cartelle'),
        'Cartelle create',
      );

  @override
  Widget build(BuildContext context) {
    final colori = Theme.of(context).colorScheme;
    return Caricamento<Map<String, dynamic>>(
      future: _dati,
      riprova: _carica,
      builder: (context, d) {
        final percorsi = (d['percorsi'] as List).cast<Map<String, dynamic>>();
        final radiceEsiste = d['radice_esiste'] == true;
        return Sezione(
          titolo: 'Percorsi dell\'archivio',
          azioni: [
            ScaricaTabella.mappe(titolo: 'Percorsi dell\'archivio', elenco: percorsi, colonne: const {
              'Funzione': 'etichetta', 'Percorso': 'percorso', 'Predefinita': 'predefinita', 'Personalizzata': 'personalizzata', 'Presente': 'esiste',
            }),
          ],
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            const Text('I file delle funzioni di AURA si archiviano nella cartella CONTRATTI montata sul '
                'server, ognuna nella sua sottocartella.'),
            const SizedBox(height: 8),
            Row(children: [
              Icon(radiceEsiste ? Icons.folder : Icons.folder_off_outlined,
                  color: radiceEsiste ? null : colori.error, semanticLabel: radiceEsiste ? 'presente' : 'mancante'),
              const SizedBox(width: 8),
              Expanded(
                child: SelectableText('Cartella CONTRATTI: ${d['radice']}', style: const TextStyle(fontWeight: FontWeight.bold)),
              ),
            ]),
            if (!radiceEsiste)
              Padding(
                padding: const EdgeInsets.only(top: 4),
                child: Text('La cartella non è raggiungibile dal server: la condivisione non è montata o la '
                    'variabile ${d['variabile']} indica un percorso sbagliato.',
                    style: TextStyle(color: colori.error)),
              ),
            const SizedBox(height: 12),
            for (final p in percorsi)
              Padding(
                padding: const EdgeInsets.only(bottom: 12),
                child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  SizedBox(
                    width: 180,
                    child: Padding(
                      padding: const EdgeInsets.only(top: 12),
                      child: Text(p['etichetta'] as String, style: Theme.of(context).textTheme.titleSmall),
                    ),
                  ),
                  Expanded(
                    child: widget.modificabile
                        ? TextField(
                            controller: _campi[p['chiave']],
                            decoration: InputDecoration(
                              labelText: 'Sottocartella',
                              hintText: p['predefinita'] as String,
                              helperText: '${p['percorso']}${p['esiste'] == true ? '' : ' (non esiste ancora)'}'
                                  '${p['personalizzata'] == true ? '' : ' · nome predefinito'}',
                              helperMaxLines: 2,
                              border: const OutlineInputBorder(),
                            ),
                          )
                        : ListTile(
                            dense: true,
                            contentPadding: EdgeInsets.zero,
                            title: SelectableText(p['percorso'] as String),
                            subtitle: Text(p['esiste'] == true ? 'Presente' : 'Non esiste ancora'),
                          ),
                  ),
                  Padding(
                    padding: const EdgeInsets.only(left: 8, top: 12),
                    child: Icon(
                      p['esiste'] == true ? Icons.check_circle_outline : Icons.help_outline,
                      color: p['esiste'] == true ? Colors.green : colori.onSurfaceVariant,
                      semanticLabel: p['esiste'] == true ? 'cartella presente' : 'cartella mancante',
                    ),
                  ),
                ]),
              ),
            if (widget.modificabile) ...[
              Text('Nome relativo alla cartella CONTRATTI, anche su più livelli (es. GARE/2026). '
                  'Vuoto: torna il nome predefinito. Cambiare un nome non sposta i file già archiviati.',
                  style: TextStyle(color: colori.onSurfaceVariant)),
              const SizedBox(height: 12),
              Wrap(spacing: 8, runSpacing: 8, children: [
                AzioneModifica(child: FilledButton.icon(
                  onPressed: _invio ? null : _salva,
                  icon: const Icon(Icons.save),
                  label: const Text('Salva'),
                )),
                AzioneModifica(child: OutlinedButton.icon(
                  onPressed: (_invio || !radiceEsiste) ? null : _creaCartelle,
                  icon: const Icon(Icons.create_new_folder_outlined),
                  label: const Text('Crea le cartelle mancanti'),
                )),
              ]),
            ],
          ]),
        );
      },
    );
  }
}

/// Scheda Percorsi di Amministrazione.
class PercorsiPage extends StatelessWidget {
  const PercorsiPage({super.key});

  @override
  Widget build(BuildContext context) =>
      ListView(padding: const EdgeInsets.all(16), children: const [PercorsiPanel(modificabile: true)]);
}
