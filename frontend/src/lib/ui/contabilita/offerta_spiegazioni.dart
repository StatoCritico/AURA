import 'package:flutter/material.dart';

import 'lavori_comune.dart';
import 'prezzari_comune.dart';

/// Le spiegazioni da chiedere: si spuntano, si cambiano, se ne aggiungono. Restituisce le scelte per la lettera.
class FinestraSpiegazioni extends StatefulWidget {
  const FinestraSpiegazioni({super.key, required this.spiegazioni, required this.scelte});

  final List<Dati> spiegazioni;

  /// {giorni, escluse, testi, aggiunte}
  final Dati scelte;

  @override
  State<FinestraSpiegazioni> createState() => _FinestraSpiegazioniState();
}

class _FinestraSpiegazioniState extends State<FinestraSpiegazioni> {
  late final Set<String> _escluse = {for (final x in (widget.scelte['escluse'] as List? ?? const [])) '$x'};
  late final Map<String, TextEditingController> _testi = {
    for (final s in widget.spiegazioni) '${s['codice']}': TextEditingController(text: '${(widget.scelte['testi'] as Map? ?? const {})[s['codice']] ?? s['testo']}'),
  };
  late final List<TextEditingController> _aggiunte = [for (final x in (widget.scelte['aggiunte'] as List? ?? const [])) TextEditingController(text: '$x')];
  late final _giorni = TextEditingController(text: '${widget.scelte['giorni'] ?? 15}');

  @override
  void dispose() {
    for (final c in [..._testi.values, ..._aggiunte, _giorni]) {
      c.dispose();
    }
    super.dispose();
  }

  bool get _valido {
    final g = int.tryParse(_giorni.text.trim());
    return g != null && g >= 1 && g <= 15 && (_testi.keys.any((k) => !_escluse.contains(k)) || _aggiunte.any((c) => c.text.trim().isNotEmpty));
  }

  Dati _risultato() => {
        'giorni': int.parse(_giorni.text.trim()), 'escluse': _escluse.toList(), //
        'testi': {for (final s in widget.spiegazioni) if (vuoto(_testi['${s['codice']}']!.text) case final t? when t != s['testo']) '${s['codice']}': t},
        'aggiunte': [for (final c in _aggiunte) if (c.text.trim().isNotEmpty) c.text.trim()],
      };

  @override
  Widget build(BuildContext context) => FinestraLavori(
        titolo: 'Richiesta di spiegazioni',
        corpo: ListView(padding: const EdgeInsets.all(16), children: [
          const Text('Scegli che cosa chiedere. La lettera esce in bozza sulla carta intestata: si completa, si protocolla e si firma fuori da AURA.'),
          const SizedBox(height: 12),
          if (widget.spiegazioni.isEmpty) const Text('Dai dati inseriti non risultano spiegazioni da chiedere: puoi aggiungerne.'),
          for (final s in widget.spiegazioni)
            Padding(
              padding: const EdgeInsets.only(bottom: 12),
              child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Checkbox(
                  key: ValueKey('chiedi-${s['codice']}'),
                  semanticLabel: '${s['titolo']}',
                  value: !_escluse.contains(s['codice']),
                  onChanged: (v) => setState(() => v == true ? _escluse.remove(s['codice']) : _escluse.add('${s['codice']}')),
                ),
                Expanded(
                  child: TextField(
                    controller: _testi['${s['codice']}'],
                    enabled: !_escluse.contains(s['codice']),
                    minLines: 1,
                    maxLines: 8,
                    decoration: InputDecoration(
                        labelText: '${s['titolo']}', helperText: ['${s['perche']}', if ('${s['norma'] ?? ''}'.isNotEmpty) '${s['norma']} D.Lgs. 36/2023'].join(' · '), helperMaxLines: 2, border: const OutlineInputBorder()),
                  ),
                ),
              ]),
            ),
          for (final (i, c) in _aggiunte.indexed)
            Padding(
              padding: const EdgeInsets.only(bottom: 12, left: 48),
              child: TextField(key: ValueKey('aggiunta-$i'), controller: c, onChanged: (_) => setState(() {}), minLines: 1, maxLines: 6, decoration: const InputDecoration(labelText: 'Altra spiegazione', border: OutlineInputBorder())),
            ),
          Align(
            alignment: Alignment.centerLeft,
            child: TextButton.icon(
                key: const ValueKey('spiegazione-aggiungi'), onPressed: () => setState(() => _aggiunte.add(TextEditingController())), icon: const Icon(Icons.add), label: const Text('Aggiungi una spiegazione')),
          ),
          SizedBox(
            width: 260,
            child: TextField(
              key: const ValueKey('spiegazioni-giorni'),
              controller: _giorni,
              keyboardType: TextInputType.number,
              onChanged: (_) => setState(() {}),
              decoration: const InputDecoration(labelText: 'Giorni per rispondere', helperText: 'Al massimo 15 (art. 110, c. 2)', isDense: true),
            ),
          ),
        ]),
        azioni: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
          FilledButton(key: const ValueKey('spiegazioni-ok'), onPressed: _valido ? () => Navigator.pop(context, _risultato()) : null, child: const Text('Prepara la lettera')),
        ],
      );
}
