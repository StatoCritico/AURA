import 'package:flutter/material.dart';

import '../lavori_in_corso.dart';

/// Voce "Contratti" del menu principale (chiave `contratti`).
///
/// SEGNAPOSTO dell'agente generale: la pagina vera la scrive l'agente contratti (stesso nome e
/// percorso, COORDINAMENTO_AGENTI.md); il menu (home_shell.dart) la collega già.
class ContrattiPage extends StatelessWidget {
  const ContrattiPage({super.key});

  @override
  Widget build(BuildContext context) => const LavoriInCorsoPage(
        titolo: 'Contratti',
        dettaglio: 'Qui saranno gestiti i contratti: affidamenti diretti, accordi quadro e gare.',
      );
}
