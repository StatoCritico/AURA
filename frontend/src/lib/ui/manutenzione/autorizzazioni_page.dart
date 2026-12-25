import 'package:flutter/material.dart';

import '../comuni.dart';
import 'aua_page.dart';
import 'scarichi_page.dart';

/// Manutenzione → Autorizzazioni (24/12/2026): AUA ed emissioni, scarichi fosse e pozzi. Un solo permesso per tutte e due,
/// perché uno scarico può stare dentro l'AUA.
class AutorizzazioniPage extends StatefulWidget {
  const AutorizzazioniPage({super.key});

  @override
  State<AutorizzazioniPage> createState() => _AutorizzazioniPageState();
}

class _AutorizzazioniPageState extends State<AutorizzazioniPage> with SingleTickerProviderStateMixin {
  late final _schede = TabController(length: 2, vsync: this, animationDuration: Duration.zero);

  @override
  void dispose() {
    _schede.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Column(children: [
        BarraSchede(controller: _schede, schede: const [
          Scheda.testo('AUA ed emissioni'),
          Scheda.testo('Scarichi, fosse e pozzi'),
        ]),
        Expanded(
          child: TabBarView(
            controller: _schede,
            physics: const NeverScrollableScrollPhysics(),
            children: const [AuaEmissioniPage(), ScarichiPage()],
          ),
        ),
      ]);
}
