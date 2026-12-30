import 'package:flutter/material.dart';

import '../comuni.dart';
import 'tavole_cartigli.dart';
import 'tavole_serie.dart';
import 'tavole_stampe.dart';

/// BIM → Tavole (25/12/2026, progettazione/aura_bim_2.md): serie di tavole con lo spazio carta e le revisioni, stampa massiva in PDF,
/// cartigli dell'ente.
class TavoleBim extends StatefulWidget {
  const TavoleBim({super.key});

  static const voci = <(String, Widget)>[
    ('Serie', SerieTavole()),
    ('Stampe', StampeTavole()),
    ('Cartigli', CartigliBim()),
  ];

  @override
  State<TavoleBim> createState() => _TavoleBimState();
}

class _TavoleBimState extends State<TavoleBim> with SingleTickerProviderStateMixin {
  late final TabController _sotto;

  @override
  void initState() {
    super.initState();
    // senza animazione: l'editor è un iframe, che non scorre con la pagina
    _sotto = TabController(length: TavoleBim.voci.length, vsync: this, animationDuration: Duration.zero);
  }

  @override
  void dispose() {
    _sotto.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Column(children: [
        BarraSchede(controller: _sotto, aiuto: false, schede: [for (final v in TavoleBim.voci) Scheda.testo(v.$1)]),
        Expanded(
          child: TabBarView(
            controller: _sotto,
            physics: const NeverScrollableScrollPhysics(),
            children: [for (final v in TavoleBim.voci) v.$2],
          ),
        ),
      ]);
}
