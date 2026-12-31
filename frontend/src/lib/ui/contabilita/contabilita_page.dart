import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../comuni.dart';
import '../energia/sottoschede.dart' show TabControllerGuardato;
import '../permessi.dart';
import '../procedimento/prezzi.dart';
import 'certificati.dart';
import 'collegamento.dart';
import 'computi.dart';
import 'comune.dart';
import 'fatture.dart';
import 'incentivi.dart';
import 'liquidazione.dart';
import 'prezzari.dart';
import 'riepilogo.dart';

/// Voce «Contabilità» (23/12/2026, progettazione/aura_contabilita.md): riepilogo dei contratti, documenti dai file
/// XPWE di PriMus, fatture, prezzari. AURA non tiene la contabilità dei lavori: la legge. Riepilogo e Revisione prezzi sono le stesse
/// schede di Procedimento; i prezzari stanno solo qui, il quadro economico si scrive in Procedimento.
class ContabilitaPage extends StatefulWidget {
  const ContabilitaPage({super.key});

  static const voci = <(IconData, String, Widget)>[
    (Icons.account_balance_wallet_outlined, 'Riepilogo', RiepilogoPagina()),
    (Icons.receipt_long_outlined, 'Fatture', FatturePagina()),
    (Icons.draw_outlined, 'Liquidazione', LiquidazionePagina()),
    (Icons.calculate_outlined, 'Computi e SAL', ComputiPagina()),
    (Icons.verified_outlined, 'Certificati di pagamento', CertificatiPagina()),
    (Icons.trending_up, 'Revisione prezzi', PrezziPagina()),
    (Icons.menu_book_outlined, 'Prezzari', PrezzariPagina()),
    (Icons.cable_outlined, 'Gestionale contabile', CollegamentoContabilePagina()),
    (Icons.groups_outlined, 'Incentivi tecnici', IncentiviPagina()),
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
    _schede = TabControllerGuardato(length: _visibili.length, vsync: this, initialIndex: VoceAttiva.primaScheda(context, [for (final v in _visibili) v.$2]));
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
