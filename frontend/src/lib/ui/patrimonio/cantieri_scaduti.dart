import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../../stato/percorso.dart';
import '../comuni.dart';
import '../scarica_tabella.dart';

const _percorso = '/api/v1/patrimonio/cantieri';

/// All'apertura di AURA (30/12/2026): i cantieri di cui l'utente è RUP con la fine lavori prevista passata. Il server decide i giorni
/// (1, 2, 3 dopo la data, poi ogni 30 dalla data; una volta al giorno) e manda l'elenco intero, con gli avvisi saltati. [suChiudi] avvia la procedura «Chiudi il cantiere» sulla voce scelta;
/// null: l'utente non ha le procedure guidate. Un errore non disturba: l'avviso torna alla prossima apertura.
Future<void> avvisaCantieriScaduti(BuildContext context, ApiClient api, {void Function(String cantiere)? suChiudi}) async {
  final List<Map<String, dynamic>> cantieri;
  try {
    final r = await api.get('$_percorso/scadenze');
    cantieri = ((r as Map)['cantieri'] as List).cast<Map<String, dynamic>>();
    if (cantieri.isEmpty || !context.mounted) return;
    // comparso: si ricorda subito, anche se l'utente chiude il browser senza toccare la finestra
    await api.post('$_percorso/visti', {
      'cantieri': [for (final c in cantieri) {'oggetto': c['oggetto'], 'id': c['id']}],
    });
  } catch (_) {
    return;
  }
  if (!context.mounted) return;
  await showDialog<void>(context: context, builder: (_) => CantieriScadutiDialog(cantieri: cantieri, suChiudi: suChiudi));
}

class CantieriScadutiDialog extends StatefulWidget {
  const CantieriScadutiDialog({super.key, required this.cantieri, this.suChiudi});

  final List<Map<String, dynamic>> cantieri;
  final void Function(String cantiere)? suChiudi;

  @override
  State<CantieriScadutiDialog> createState() => _CantieriScadutiDialogState();
}

class _CantieriScadutiDialogState extends State<CantieriScadutiDialog> {
  final Map<String, String> _nuove = {}; // chiave del cantiere -> data nuova

  static String _chiave(Map<String, dynamic> c) => '${c['oggetto']}-${c['id']}';

  Future<void> _aggiorna(Map<String, dynamic> c) async {
    final d = await scegliData(context, DateTime.now().add(const Duration(days: 30)));
    if (d == null || !mounted) return;
    final iso = d.toIso8601String().substring(0, 10);
    try {
      await apiDi(context).put('/api/v1/patrimonio/${c['tabella']}/${c['id']}', {'fine_lavori_prevista': iso});
      if (mounted) setState(() => _nuove[_chiave(c)] = iso);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  /// «Avvisi non visti: 02/03/2026, 03/03/2026»: i giorni in cui l'avviso doveva comparire e AURA non è stata aperta.
  static String _arretrati(List<Object?> giorni) {
    final ultimi = [for (final g in giorni.skip(giorni.length > 6 ? giorni.length - 6 : 0)) formatData(g)].join(', ');
    return giorni.length > 6 ? 'Avvisi non visti: ${giorni.length}, gli ultimi il $ultimi' : 'Avvisi non visti: $ultimi';
  }

  void _scheda(Map<String, dynamic> c) {
    Navigator.pop(context);
    PercorsoAura.istanza.vai(Arrivo('patrimonio', ['${c['tabella']}'], c['id'] as int));
  }

  void _chiudi(Map<String, dynamic> c) {
    Navigator.pop(context);
    widget.suChiudi!(_chiave(c));
  }

  Widget _riga(BuildContext context, Map<String, dynamic> c) {
    final tema = Theme.of(context), k = _chiave(c), nuova = _nuove[k], giorni = c['giorni'] as int;
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 8),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text('${c['oggetto'] == 'padiglione' ? 'Padiglione ' : ''}${c['etichetta']}', style: tema.textTheme.titleSmall),
        Text(nuova != null
            ? 'Fine lavori spostata al ${formatData(nuova)}'
            : 'Fine lavori prevista il ${formatData(c['fine_lavori_prevista'])}, passata da $giorni ${giorni == 1 ? 'giorno' : 'giorni'}'),
        Text('${c['motivo']}', style: tema.textTheme.bodySmall),
        if (c['arretrati'] case final List<Object?> a when a.isNotEmpty) Text(_arretrati(a), style: tema.textTheme.bodySmall),
        Wrap(spacing: 8, children: [
          TextButton(key: Key('scheda-$k'), onPressed: () => _scheda(c), child: const Text('Vai a scheda')),
          if (c['modifica'] == true) ...[
            TextButton(key: Key('data-$k'), onPressed: () => _aggiorna(c), child: const Text('Aggiorna la data')),
            if (widget.suChiudi != null) TextButton(key: Key('chiudi-$k'), onPressed: () => _chiudi(c), child: const Text('Chiudi il cantiere')),
          ] else
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 8),
              child: Text('Per cambiarla serve il permesso di modifica in Patrimonio', style: tema.textTheme.bodySmall),
            ),
        ]),
      ]),
    );
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: const Text('Fine lavori passata'),
        content: SizedBox(
          width: 560,
          child: SingleChildScrollView(child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
            const Text('Finché restano in costruzione non entrano nelle rendicontazioni.'),
            for (final c in widget.cantieri) _riga(context, c),
          ])),
        ),
        actions: [
          ScaricaTabella.mappe(titolo: 'Cantieri con la fine lavori passata', voce: 'patrimonio.sedi', elenco: widget.cantieri, colonne: const {
            'Cantiere': 'etichetta', 'Fine lavori prevista': 'fine_lavori_prevista', 'Giorni passati': 'giorni', 'Avviso': 'motivo',
          }),
          TextButton(key: const Key('chiudi-cantieri-scaduti'), onPressed: () => Navigator.pop(context), child: const Text('Chiudi')),
        ],
      );
}
