import 'package:flutter/material.dart';

import '../lavori_in_corso.dart';

/// Voce "Patrimonio" del menu principale (chiave `patrimonio`).
///
/// SEGNAPOSTO dell'agente generale: la pagina vera la scrive l'agente patrimonio (stesso nome
/// e percorso, COORDINAMENTO_AGENTI.md); il menu (home_shell.dart) la collega già.
class PatrimonioPage extends StatelessWidget {
  const PatrimonioPage({super.key});

  @override
  Widget build(BuildContext context) => const LavoriInCorsoPage(
        titolo: 'Patrimonio',
        dettaglio: 'Qui saranno gestiti gli immobili dell\'azienda: edifici, dati catastali e documenti.',
      );
}
