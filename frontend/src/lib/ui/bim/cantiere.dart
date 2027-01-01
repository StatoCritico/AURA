import 'package:flutter/material.dart';

import 'package:provider/provider.dart';

import '../comuni.dart';
import 'giornale.dart';
import 'segnalazioni.dart';
import 'stato_bim.dart';

/// BIM → Cantiere e BCF: segnalazioni e giornale dei lavori.
class CantiereBim extends StatefulWidget {
  const CantiereBim({super.key});

  @override
  State<CantiereBim> createState() => _CantiereBimState();
}

class _CantiereBimState extends State<CantiereBim> with SingleTickerProviderStateMixin {
  late final TabController _sotto;

  @override
  void initState() {
    super.initState();
    _sotto = TabController(length: 2, vsync: this, animationDuration: Duration.zero);
  }

  /// Una segnalazione o una pagina del giornale da aprire (da un'e-mail, o l'una dall'altra): la sua sottoscheda viene davanti.
  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final stato = context.watch<StatoBim>();
    final scheda = stato.daAprire('giornale') != null ? 1 : (stato.daAprire('segnalazione') != null ? 0 : null);
    if (scheda == null || scheda == _sotto.index) return;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) _sotto.index = scheda;
    });
  }

  @override
  void dispose() {
    _sotto.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Column(children: [
        BarraSchede(controller: _sotto, aiuto: false, schede: const [
          Scheda.testo('Segnalazioni'),
          Scheda.testo('Giornale dei lavori'),
        ]),
        Expanded(
          child: TabBarView(
            controller: _sotto,
            physics: const NeverScrollableScrollPhysics(),
            children: const [SegnalazioniBim(), GiornaleBim()],
          ),
        ),
      ]);
}
