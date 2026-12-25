import 'package:flutter/material.dart';

import 'bozza.dart';
import 'lavori_comune.dart';
import 'prezzari_comune.dart';

/// Descrizione a parole di un intervento, da scomporre in lavorazioni.
class FinestraIntervento extends StatefulWidget {
  const FinestraIntervento({super.key});

  @override
  State<FinestraIntervento> createState() => _FinestraInterventoState();
}

class _FinestraInterventoState extends State<FinestraIntervento> {
  final _testo = TextEditingController();

  @override
  void dispose() {
    _testo.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: const Text('Descrivi un intervento'),
        content: SizedBox(
          width: 520,
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
            TextField(
              key: const ValueKey('intervento'),
              controller: _testo,
              autofocus: true,
              maxLines: 6,
              maxLength: 4000,
              decoration: const InputDecoration(hintText: 'Es. rifacimento di due bagni per il pubblico con impianto idrico, piastrelle e controsoffitto', border: OutlineInputBorder()),
            ),
            Text('AURA propone le lavorazioni e le voci del prezzario; quantità e scelte restano tue. Non scrivere dati personali.', style: Theme.of(context).textTheme.bodySmall),
          ]),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
          ListenableBuilder(
            listenable: _testo,
            builder: (_, _) => FilledButton(onPressed: _testo.text.trim().length < 5 ? null : () => Navigator.pop(context, _testo.text.trim()), child: const Text('Proponi')),
          ),
        ],
      );
}

/// Lavorazioni con le voci candidate: si sceglie la voce di ognuna e si spuntano quelle da aggiungere. Niente è spuntato da solo,
/// tranne le voci con lo stesso codice.
class FinestraProposte extends StatefulWidget {
  const FinestraProposte({super.key, required this.risposta});

  final Dati risposta;

  @override
  State<FinestraProposte> createState() => _FinestraProposteState();
}

class _FinestraProposteState extends State<FinestraProposte> {
  late final List<Dati> _proposte = elencoDi(widget.risposta['proposte']);
  late final List<int?> _scelta = [for (final p in _proposte) elencoDi(p['candidati']).isEmpty ? null : 0];
  late final List<bool> _presa = [for (final p in _proposte) p['esito'] == 'codice'];

  List<Dati> _scelte() => [
        for (final (i, p) in _proposte.indexed)
          if (_presa[i])
            {
              if (_scelta[i] == null) ...{'voce_id': null, 'codice': '', 'descrizione': p['descrizione'], 'um': p['um'], 'categoria': vuoto('${p['categoria'] ?? ''}'), 'misure': <Dati>[]}
              else
                ...daPrezzario(elencoDi(p['candidati'])[_scelta[i]!], categoria: vuoto('${p['categoria'] ?? ''}')),
              'quantita': p['quantita'],
              'misure': [for (final m in elencoDi(p['misure'])) {...m}],
              if (_scelta[i] == null || elencoDi(p['candidati'])[_scelta[i]!]['um_uguale'] != true) ...{
                'da_verificare': true,
                'motivo': _scelta[i] == null ? 'Nessuna voce del prezzario scelta: serve un nuovo prezzo' : 'Unità di misura diversa dalla richiesta (${p['um']}): controlla la quantità',
              },
            },
      ];

  @override
  Widget build(BuildContext context) {
    final esiti = (widget.risposta['esiti'] as Map?) ?? const {};
    final prese = _presa.where((x) => x).length;
    return FinestraLavori(
      titolo: 'Lavorazioni proposte',
      corpo: ListView.builder(
        padding: const EdgeInsets.all(16),
        itemCount: _proposte.length + 1,
        itemBuilder: (context, n) {
          if (n == 0) return const Padding(padding: EdgeInsets.only(bottom: 8), child: Text('Controlla la voce di ogni lavorazione e spunta quelle giuste.'));
          final i = n - 1, p = _proposte[i], candidati = elencoDi(p['candidati']);
          return Card(
            child: Padding(
              padding: const EdgeInsets.all(8),
              child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Checkbox(key: ValueKey('proposta-$i'), value: _presa[i], onChanged: (v) => setState(() => _presa[i] = v ?? false)),
                Expanded(
                  child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Text('${p['descrizione']}', style: Theme.of(context).textTheme.titleSmall),
                    Text([
                      '${esiti[p['esito']] ?? p['esito']}',
                      if (elencoDi(p['misure']).isNotEmpty) '${elencoDi(p['misure']).length} righe di misura, ${p['um'] ?? ''}' else if (p['quantita'] != null) '${numero(p['quantita'])} ${p['um'] ?? ''}' else if ('${p['um'] ?? ''}'.isNotEmpty) '${p['um']}, quantità da misurare',
                    ].join(' · '), style: Theme.of(context).textTheme.bodySmall),
                    if ('${p['note'] ?? ''}'.isNotEmpty) Text('${p['note']}', style: Theme.of(context).textTheme.bodySmall),
                    const SizedBox(height: 6),
                    DropdownButtonFormField<int?>(
                      key: ValueKey('voce-proposta-$i'),
                      initialValue: _scelta[i],
                      isExpanded: true,
                      itemHeight: null,
                      decoration: const InputDecoration(labelText: 'Voce del prezzario', isDense: true),
                      selectedItemBuilder: (_) => [
                        for (final c in candidati) Text('${c['codice']} · ${breve(c)}', overflow: TextOverflow.ellipsis),
                        const Text('Nessuna: nuovo prezzo'),
                      ],
                      items: [
                        for (final (j, c) in candidati.indexed)
                          DropdownMenuItem(
                            value: j,
                            child: Padding(
                              padding: const EdgeInsets.symmetric(vertical: 6),
                              child: Text('${c['codice']} · ${prezzo(c['prezzo'])} €/${c['um'] ?? '–'}${c['um_uguale'] == true ? '' : ' (unità diversa)'}\n${breve(c)}', maxLines: 4, overflow: TextOverflow.ellipsis),
                            ),
                          ),
                        const DropdownMenuItem(value: null, child: Text('Nessuna: nuovo prezzo')),
                      ],
                      onChanged: (v) => setState(() {
                        _scelta[i] = v;
                        _presa[i] = true;
                      }),
                    ),
                    if (_scelta[i] != null)
                      Padding(padding: const EdgeInsets.only(top: 6), child: Text('${candidati[_scelta[i]!]['descrizione']}', maxLines: 4, overflow: TextOverflow.ellipsis)),
                  ]),
                ),
              ]),
            ),
          );
        },
      ),
      azioni: [
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
        FilledButton(key: const ValueKey('proposte-ok'), onPressed: prese == 0 ? null : () => Navigator.pop(context, _scelte()), child: Text('Aggiungi ($prese)')),
      ],
    );
  }

  /// La parte che distingue la voce: l'ultima riga della descrizione.
  static String breve(Dati v) => '${v['descrizione_ridotta'] ?? v['descrizione']}'.trim().split('\n').last;
}
