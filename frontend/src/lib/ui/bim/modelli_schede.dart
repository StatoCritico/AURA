import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../comuni.dart';
import 'approvazioni.dart';
import 'correzioni.dart';
import 'cronologia.dart';
import 'modelli.dart';
import 'nuvole.dart';
import 'piante_dxf.dart';
import 'stato_bim.dart';

/// BIM → Modelli: modelli, cronologia, approvazioni, rilievi, piante DXF, correzioni dei dati.
class ModelliSchede extends StatefulWidget {
  const ModelliSchede({super.key});

  static const voci = <(String, Widget)>[
    ('Modelli', ModelliBim()),
    ('Cronologia', CronologiaBim()),
    ('Approvazioni', ApprovazioniBim()),
    ('Rilievi', NuvoleBim()),
    ('Piante DXF', PianteDxfBim()),
    ('Correzioni', CorrezioniBim()),
  ];

  static const approvazioni = 2; // posto in [voci]

  @override
  State<ModelliSchede> createState() => _ModelliSchedeState();
}

class _ModelliSchedeState extends State<ModelliSchede> with SingleTickerProviderStateMixin {
  late final TabController _sotto;

  @override
  void initState() {
    super.initState();
    // senza animazione: il visualizzatore è un iframe, che non scorre con la pagina
    _sotto = TabController(length: ModelliSchede.voci.length, vsync: this, animationDuration: Duration.zero);
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    // da un'e-mail: l'oggetto lo prende la sottoscheda
    if (context.watch<StatoBim>().daAprire('approvazione') != null) _sotto.index = ModelliSchede.approvazioni;
  }

  @override
  void dispose() {
    _sotto.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Column(children: [
        BarraSchede(controller: _sotto, aiuto: false, schede: [for (final v in ModelliSchede.voci) Scheda.testo(v.$1)]),
        Expanded(
          child: TabBarView(
            controller: _sotto,
            physics: const NeverScrollableScrollPhysics(),
            children: [for (final v in ModelliSchede.voci) v.$2],
          ),
        ),
      ]);
}
