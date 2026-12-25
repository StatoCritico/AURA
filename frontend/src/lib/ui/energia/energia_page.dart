import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../comuni.dart';
import '../energia_impianti/cabine_depositi_page.dart';
import '../icone_aura.dart';
import '../patrimonio/edifici_mappa_page.dart';
import '../patrimonio/navigazione.dart';
import '../permessi.dart';
import 'arera.dart';
import 'cer.dart';
import 'collegamenti.dart';
import 'curve.dart';
import 'edifici.dart';
import 'forniture.dart';
import 'gse.dart';
import 'interventi.dart';
import 'produzione.dart';
import 'scheda_sede.dart';
import 'sottoschede.dart' show TabControllerGuardato;

/// Voce «Energia» (23/12/2026). Sedi: elenco degli edifici con la mappa; la sede scelta apre la sua scheda con tutti
/// i dati dell'energia. Le altre schede sono gli archivi dei singoli oggetti (common/energia).
class EnergiaPage extends StatefulWidget {
  const EnergiaPage({super.key});

  static const voci = <(IconData, String)>[
    (Icons.apartment_outlined, 'Sedi'),
    (Icons.eco_outlined, 'APE'),
    (Icons.fact_check_outlined, 'Diagnosi'),
    (Icons.construction_outlined, 'Interventi'),
    (Icons.solar_power_outlined, 'Autoproduzione'),
    (Icons.factory_outlined, 'Officine'),
    (Icons.storefront_outlined, 'Clienti nascosti'),
    (Icons.speed_outlined, 'Contatori'),
    (Icons.show_chart, 'Curve di carico'),
    (Icons.receipt_long_outlined, 'Utenze'),
    (Icons.electrical_services_outlined, 'Cabine e depositi'),
    (IconeAura.cer, 'CER'),
    (Icons.savings_outlined, 'GSE'),
    (Icons.account_balance_outlined, 'ARERA'),
    (Icons.outbox_outlined, 'Rendicontazioni'),
    (Icons.cable_outlined, 'Collegamenti'),
  ];

  @override
  State<EnergiaPage> createState() => _EnergiaPageState();
}

class _EnergiaPageState extends State<EnergiaPage> with SingleTickerProviderStateMixin {
  final _navigatore = NavigatorePatrimonio();
  late final List<int> _visibili = [
    for (final (i, v) in EnergiaPage.voci.indexed)
      if (vedeScheda(context, 'energia', v.$2)) i,
  ];
  late final TabController _schede = TabControllerGuardato(
    length: _visibili.length,
    vsync: this,
    initialIndex: VoceAttiva.primaScheda(context, [for (final i in _visibili) EnergiaPage.voci[i].$2]),
  );

  void _apri(String chiave) {
    final etichetta = SchedaSedeEnergia.etichette[chiave];
    final i = _visibili.indexWhere((v) => EnergiaPage.voci[v].$2 == etichetta);
    if (i >= 0) _schede.animateTo(i);
  }

  Widget _pagina(int i) => switch (EnergiaPage.voci[i].$2) {
        'Sedi' => EdificiMappaPage(titolo: 'Energia', pannello: (id) => SchedaSedeEnergia(sedeId: id, suApri: _apri)),
        'APE' => const ApePagina(),
        'Diagnosi' => const DiagnosiPagina(),
        'Interventi' => const InterventiPagina(),
        'Autoproduzione' => const AutoproduzionePagina(),
        'Officine' => const OfficinePagina(),
        'Clienti nascosti' => const ClientiNascostiPagina(),
        'Contatori' => const ContatoriPagina(),
        'Curve di carico' => const CurvePagina(),
        'Utenze' => const UtenzePagina(),
        'Cabine e depositi' => const CabineDepositiPage(),
        'CER' => const CerPagina(),
        'GSE' => const GsePagina(),
        'ARERA' => const AreraPagina(),
        'Rendicontazioni' => const RendicontazioniEnergiaPagina(),
        _ => const CollegamentiPagina(),
      };

  @override
  void dispose() {
    _schede.dispose();
    _navigatore.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return ChangeNotifierProvider<NavigatorePatrimonio>.value(
      value: _navigatore,
      child: Column(children: [
        BarraSchede(controller: _schede, schede: [
          for (final i in _visibili) Scheda(Icon(EnergiaPage.voci[i].$1), EnergiaPage.voci[i].$2),
        ]),
        Expanded(
          child: TabBarView(controller: _schede, physics: const NeverScrollableScrollPhysics(), children: [
            for (final i in _visibili) PermessoScheda.di(context, 'energia', EnergiaPage.voci[i].$2, child: _pagina(i)),
          ]),
        ),
      ]),
    );
  }
}
