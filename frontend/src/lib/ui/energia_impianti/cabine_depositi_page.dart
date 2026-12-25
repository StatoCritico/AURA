import 'package:flutter/material.dart';

import '../comuni.dart';
import '../patrimonio/pagina_tabella.dart';

/// Energia → Cabine e depositi (23/12/2026): cabine di media tensione con protezioni e dichiarazione di adeguatezza, e
/// depositi di carburante con i serbatoi e gli adempimenti verso le dogane (art. 25 del testo unico accise).
class CabineDepositiPage extends StatefulWidget {
  const CabineDepositiPage({super.key});

  @override
  State<CabineDepositiPage> createState() => _CabineDepositiPageState();
}

class _CabineDepositiPageState extends State<CabineDepositiPage> with SingleTickerProviderStateMixin {
  late final TabController _sotto = TabController(length: 3, vsync: this, animationDuration: Duration.zero);

  @override
  void dispose() {
    _sotto.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final schede = [
      const Scheda.testo('Cabine MT', suggerimento: 'POD, protezioni e dichiarazione di adeguatezza'),
      const Scheda.testo('Depositi', suggerimento: 'Depositi di carburante: capacità complessiva e adempimento verso le dogane'),
      const Scheda.testo('Serbatoi', suggerimento: 'Serbatoi di ogni deposito e prove di tenuta'),
    ];
    Widget pagina(String tabella, FiltroSuperiore filtro) =>
        PaginaTabella(tabella: tabella, schede: schede, controllerSchede: _sotto, filtriSuperiori: [filtro]);
    return TabBarView(controller: _sotto, physics: const NeverScrollableScrollPhysics(), children: [
      pagina('mt_cabine', const FiltroSuperiore('sede_id', 'sedi', 'Sede')),
      pagina('mt_depositi', const FiltroSuperiore('sede_id', 'sedi', 'Sede')),
      pagina('mt_depositi_serbatoi', const FiltroSuperiore('deposito_id', 'mt_depositi', 'Deposito')),
    ]);
  }
}
