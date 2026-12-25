import 'package:flutter/material.dart';

import '../comuni.dart';
import '../patrimonio/pagina_tabella.dart';

/// Manutenzione → CRITER (23/12/2026): impianti termici nel catasto regionale. Impianti (targa, responsabile o terzo
/// responsabile, potenza complessiva), generatori (cadenza calcolata) e storico dei controlli.
class CriterPage extends StatefulWidget {
  const CriterPage({super.key});

  @override
  State<CriterPage> createState() => _CriterPageState();
}

class _CriterPageState extends State<CriterPage> with SingleTickerProviderStateMixin {
  late final TabController _sotto = TabController(length: 3, vsync: this, animationDuration: Duration.zero);

  @override
  void dispose() {
    _sotto.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final schede = [
      const Scheda.testo('Impianti', suggerimento: 'Una riga per targa, con il prossimo termine e ciò che manca'),
      const Scheda.testo('Generatori', suggerimento: 'Caldaie, gruppi frigoriferi, scambiatori: le potenze si sommano per impianto'),
      const Scheda.testo('Controlli', suggerimento: 'Efficienza energetica e manutenzione: spostano in avanti la scadenza'),
    ];
    return TabBarView(controller: _sotto, physics: const NeverScrollableScrollPhysics(), children: [
      PaginaTabella(
        tabella: 'mt_criter_impianti',
        schede: schede,
        controllerSchede: _sotto,
        filtriSuperiori: const [FiltroSuperiore('sede_id', 'sedi', 'Sede')],
      ),
      PaginaTabella(
        tabella: 'mt_criter_generatori',
        schede: schede,
        controllerSchede: _sotto,
        filtriSuperiori: const [FiltroSuperiore('impianto_id', 'mt_criter_impianti', 'Impianto')],
      ),
      PaginaTabella(
        tabella: 'mt_criter_controlli',
        schede: schede,
        controllerSchede: _sotto,
        filtriSuperiori: const [FiltroSuperiore('generatore_id', 'mt_criter_generatori', 'Generatore')],
      ),
    ]);
  }
}
