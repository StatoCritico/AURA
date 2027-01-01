import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../comuni.dart';
import 'bozza.dart';
import 'comune.dart';
import 'prezzari_comune.dart';

/// Una modifica di un computo proposta dalla Chat AI: si vede prima e dopo, calcolati da AURA, e si applica solo premendo «Conferma».
/// Il computo di partenza non cambia mai: si lavora su una copia. L'esito resta in [modifica], così la scheda lo ricorda.
class SchedaModificaComputo extends StatefulWidget {
  const SchedaModificaComputo({super.key, required this.api, required this.modifica, required this.fatta, this.attiva = true});

  final ApiClient api;
  final Dati modifica;

  /// Dopo la conferma: la frase da aggiungere alla conversazione, che dice anche alla Chat AI su quale copia continuare.
  final ValueChanged<String> fatta;
  final bool attiva;

  @override
  State<SchedaModificaComputo> createState() => _SchedaModificaComputoState();
}

class _SchedaModificaComputoState extends State<SchedaModificaComputo> {
  bool _lavoro = false;

  Dati get _m => widget.modifica;
  Dati? get _esito => _m['esito'] as Dati?;

  Future<void> _conferma() async {
    setState(() => _lavoro = true);
    try {
      final r = await widget.api.post('/api/v1/chat-ai/computo', {'proposta': _m['proposta'], 'firma': _m['firma']}) as Dati;
      _m['esito'] = r;
      widget.fatta('Fatto nella copia «${r['titolo']}» (${r['codice']}): il totale ora è ${euro(r['totale'])} €. Il computo di partenza non è cambiato.');
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  Future<void> _apri() async {
    try {
      final b = await widget.api.get('$baseBozze/${_esito!['id']}') as Dati;
      if (mounted) await showDialog<bool>(context: context, builder: (_) => FinestraBozza(api: widget.api, bozza: b));
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) {
    final m = _m, testi = Theme.of(context).textTheme, um = m['um'] ?? '';
    final annullata = m['annullata'] == true;
    String coppia(String k, String Function(Object?) f, [String coda = '']) =>
        m['${k}_prima'] == null ? '${f(m['${k}_dopo'])}$coda' : m['${k}_dopo'] == null ? 'ora ${f(m['${k}_prima'])}$coda' : '${f(m['${k}_prima'])} → ${f(m['${k}_dopo'])}$coda';
    return Card(
      key: const ValueKey('modifica-computo'),
      margin: const EdgeInsets.only(top: 8),
      child: Padding(
        padding: const EdgeInsets.all(10),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('${m['titolo']}', style: testi.titleSmall),
          Text('${m['computo']}', style: testi.bodySmall),
          const SizedBox(height: 6),
          Text('${m['codice'] ?? ''} · ${m['descrizione'] ?? ''}', maxLines: 4, overflow: TextOverflow.ellipsis),
          Text('${prezzo(m['prezzo'])} €/$um · ${m['categoria']}', style: testi.bodySmall),
          const SizedBox(height: 6),
          if (m['misura_prima'] != null || m['misura_dopo'] != null) Text('Misura: ${[m['misura_prima'], m['misura_dopo']].nonNulls.join(' → ')}'),
          Text('Quantità: ${coppia('quantita', (v) => euro(v), ' $um')}'),
          Text('Importo: ${coppia('importo', (v) => euro(v), ' €')}'),
          Text('Totale del computo: ${coppia('totale', (v) => euro(v), ' €')}'),
          for (final a in (m['avvisi'] as List?) ?? const []) Padding(padding: const EdgeInsets.only(top: 6), child: Text('$a', style: TextStyle(color: Theme.of(context).colorScheme.error))),
          const SizedBox(height: 8),
          if (_esito != null)
            Wrap(spacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
              const Text('Confermata'),
              TextButton(key: const ValueKey('modifica-apri'), onPressed: _apri, child: const Text('Apri la copia')),
            ])
          else if (annullata)
            const Text('Annullata: nulla è cambiato')
          else ...[
            Text(m['in_copia'] == true ? 'Si fa su una copia: il computo resta com\'è.' : 'Si fa nella copia di lavoro.', style: testi.bodySmall),
            const SizedBox(height: 4),
            Wrap(spacing: 8, children: [
              FilledButton(key: const ValueKey('modifica-conferma'), onPressed: _lavoro || !widget.attiva ? null : _conferma, child: const Text('Conferma')),
              TextButton(onPressed: _lavoro ? null : () => setState(() => m['annullata'] = true), child: const Text('Annulla')),
            ]),
          ],
        ]),
      ),
    );
  }
}
