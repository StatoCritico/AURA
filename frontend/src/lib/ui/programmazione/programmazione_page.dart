import 'package:flutter/material.dart';

import '../comuni.dart';
import '../energia/sottoschede.dart' show TabControllerGuardato;
import '../permessi.dart';
import 'cruscotto.dart';
import 'finanziamenti.dart';

/// Voce «Programmazione» (31/12/2026): cruscotto dei contratti per la direzione e finanziamenti.
class ProgrammazionePage extends StatefulWidget {
  const ProgrammazionePage({super.key});

  static const voci = <(IconData, String, Widget)>[
    (Icons.speed_outlined, 'Cruscotto', CruscottoPagina()),
    (Icons.savings_outlined, 'Finanziamenti', FinanziamentiPagina()),
  ];

  @override
  State<ProgrammazionePage> createState() => _ProgrammazionePageState();
}

class _ProgrammazionePageState extends State<ProgrammazionePage> with SingleTickerProviderStateMixin {
  late final List<(IconData, String, Widget)> _visibili;
  late final TabController _schede;

  @override
  void initState() {
    super.initState();
    _visibili = [for (final v in ProgrammazionePage.voci) if (vedeScheda(context, 'programmazione', v.$2)) v];
    _schede = TabControllerGuardato(length: _visibili.length, vsync: this, initialIndex: VoceAttiva.primaScheda(context, [for (final v in _visibili) v.$2]));
  }

  @override
  void dispose() {
    _schede.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Column(children: [
        BarraSchede(controller: _schede, schede: [for (final v in _visibili) Scheda(Icon(v.$1), v.$2)]),
        Expanded(
          child: TabBarView(controller: _schede, physics: const NeverScrollableScrollPhysics(), children: [
            for (final v in _visibili) PermessoScheda.di(context, 'programmazione', v.$2, child: v.$3),
          ]),
        ),
      ]);
}
