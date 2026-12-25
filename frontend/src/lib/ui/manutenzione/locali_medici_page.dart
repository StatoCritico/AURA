import 'package:flutter/material.dart';

import '../comuni.dart';
import '../patrimonio/pagina_tabella.dart';
import 'documenti_cartella.dart';
import 'schede_registro.dart';

/// Manutenzione → Locali medici (25/12/2026): solo i documenti. I gruppi dei locali (CEI 64-8, sez. 710) sono tracciati nelle planimetrie
/// DWG e le verifiche le fanno ditte esterne: qui stanno planimetrie e verbali, una riga ciascuno, e il contenuto della cartella.
class LocaliMediciPage extends StatelessWidget {
  const LocaliMediciPage({super.key});

  @override
  Widget build(BuildContext context) => SchedeRegistro(voci: [
        (
          const Scheda.testo('Planimetrie e verbali', suggerimento: 'Planimetrie con i gruppi dei locali e verbali delle verifiche'),
          (schede, c) => PaginaTabella(
              tabella: 'mt_locali_medici', schede: schede, controllerSchede: c, filtriSuperiori: const [FiltroSuperiore('sede_id', 'sedi', 'Sede')]),
        ),
        schedaDocumenti('locali_medici'),
      ]);
}
