import 'package:flutter/widgets.dart';

import '../comuni.dart';
import 'comuni_bim.dart';
import 'stato_bim.dart';

/// Apre l'oggetto di un avviso (common/bim/avvisi.py, `collegamento`): sceglie la sua sede e lascia detto alla scheda che cosa
/// mostrare. Sulle schede senza un oggetto da aprire basta la scheda.
Future<void> apriCollegamento(BuildContext context, StatoBim stato, String? scheda, String oggetto) async {
  final (percorso, cosa) = switch (scheda) {
    'Cantiere e BCF' => ('$percorsoBim/segnalazioni/${Uri.encodeComponent(oggetto)}', 'segnalazione'),
    'Modelli' when oggetto.contains(':') => ('$percorsoBim/approvazioni/${oggetto.split(':').map(Uri.encodeComponent).join('/')}', 'approvazione'),
    'Tavole' when oggetto.startsWith('serie:') => ('$percorsoBim/approvazioni/serie/${Uri.encodeComponent(oggetto.substring(6))}', 'approvazione-serie'),
    _ => ('', ''),
  };
  if (percorso.isEmpty) return;
  try {
    final r = oggettoDi(await apiDi(context).get(percorso));
    if (!context.mounted) return;
    if (r['sede'] is Map) {
      stato.scegliSede(oggettoDi(r['sede']));
      stato.chiediApertura(cosa, oggetto);
    } else {
      mostraMessaggio(context, '«${testoDi(r['titolo'])}» non è collegata a una sede: assegnagliene una per vederla qui.');
    }
  } catch (e) {
    if (context.mounted) mostraErrore(context, e);
  }
}
