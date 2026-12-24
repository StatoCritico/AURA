import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../comuni.dart';
import '../energia/sottoschede.dart' show TabControllerGuardato;
import '../permessi.dart';
import 'certificati.dart';
import 'collegamento.dart';
import 'computi.dart';
import 'comune.dart';
import 'fatture.dart';
import 'liquidazione.dart';
import 'prezzari.dart';
import 'quadro.dart';
import 'revisione.dart';

/// Voce «Contabilità» (23/12/2026, progettazione/aura_contabilita.md): documenti dai file XPWE di PriMus, fatture e
/// quadro economico dei contratti. AURA non tiene la contabilità dei lavori: la legge.
class ContabilitaPage extends StatefulWidget {
  const ContabilitaPage({super.key});

  static const voci = <(IconData, String, Widget)>[
    (Icons.account_balance_wallet_outlined, 'Quadro economico', QuadroPagina()),
    (Icons.receipt_long_outlined, 'Fatture', FatturePagina()),
    (Icons.draw_outlined, 'Liquidazione', LiquidazionePagina()),
    (Icons.calculate_outlined, 'Computi e SAL', ComputiPagina()),
    (Icons.verified_outlined, 'Certificati di pagamento', CertificatiPagina()),
    (Icons.trending_up, 'Revisione prezzi', RevisionePagina()),
    (Icons.menu_book_outlined, 'Prezzari', PrezzariPagina()),
    (Icons.cable_outlined, 'Gestionale contabile', CollegamentoContabilePagina()),
  ];

  @override
  State<ContabilitaPage> createState() => _ContabilitaPageState();
}

class _ContabilitaPageState extends State<ContabilitaPage> with SingleTickerProviderStateMixin {
  late final List<(IconData, String, Widget)> _visibili;
  late final TabController _schede;
  final _contratto = ContrattoScelto();

  @override
  void initState() {
    super.initState();
    _visibili = [for (final v in ContabilitaPage.voci) if (vedeScheda(context, 'contabilita', v.$2)) v];
    _schede = TabControllerGuardato(length: _visibili.length, vsync: this);
  }

  @override
  void dispose() {
    _schede.dispose();
    _contratto.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => ChangeNotifierProvider<ContrattoScelto>.value(
        value: _contratto,
        child: Column(children: [
        BarraSchede(controller: _schede, schede: [for (final v in _visibili) Scheda(Icon(v.$1), v.$2)]),
        Expanded(
          child: TabBarView(controller: _schede, physics: const NeverScrollableScrollPhysics(), children: [
            for (final v in _visibili) PermessoScheda.di(context, 'contabilita', v.$2, child: v.$3),
          ]),
        ),
      ]),
      );
}
