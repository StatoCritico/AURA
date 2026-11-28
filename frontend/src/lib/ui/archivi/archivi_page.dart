import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../stato/auth_state.dart';
import '../comuni.dart';
import '../lavori_in_corso.dart';
import 'aggiornamenti_normattiva.dart';

/// Voce "Archivi" del menu principale (chiave `archivi`).
///
/// SEGNAPOSTO dell'agente generale: la pagina vera la scrive l'agente pacchetti/archivi
/// (stesso nome e percorso, COORDINAMENTO_AGENTI.md). Chi la sostituisce deve mantenere la
/// scheda "Aggiornamenti" con [AggiornamentiNormattivaPage] (spostata qui da Amministrazione)
/// per gli amministratori degli enti con la redazione degli atti.
class ArchiviPage extends StatelessWidget {
  const ArchiviPage({super.key});

  /// Le schede che vede l'utente: gli archivi per tutti, gli aggiornamenti Normattiva per gli
  /// amministratori (l'API li riserva a loro) se l'ente usa la redazione degli atti.
  static List<(Scheda, Widget)> schede(Utente? u) => [
        const (
          Scheda(Icon(Icons.folder_open_outlined), 'Archivi'),
          LavoriInCorsoPage(
            titolo: 'Archivi',
            dettaglio: 'Qui saranno consultabili gli archivi dei documenti (affidamenti diretti, accordi '
                'quadro, gare, visure catastali, energia) e i relativi percorsi.',
          ),
        ),
        if (u != null && u.isAdmin && u.modulo('redazione'))
          const (Scheda(Icon(Icons.sync), 'Aggiornamenti'), AggiornamentiNormattivaPage()),
      ];

  @override
  Widget build(BuildContext context) {
    final elenco = schede(context.read<AuthState>().utente);
    return DefaultTabController(
      length: elenco.length,
      child: Column(children: [
        BarraSchede(schede: [for (final s in elenco) s.$1]),
        Expanded(
          child: TabBarView(physics: const NeverScrollableScrollPhysics(), children: [for (final s in elenco) s.$2]),
        ),
      ]),
    );
  }
}
