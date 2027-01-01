import 'package:flutter/material.dart';

import '../../comuni.dart';
import 'cronoprogramma.dart';
import 'materiali.dart';
import 'sicurezza.dart';
import 'varianti.dart';
import 'verbali.dart';

/// Procedimento → Esecuzione (31/12/2026, progettazione/aura_esecuzione.md): ciò che succede fra la consegna e l'ultimazione dei lavori.
/// Un solo permesso (`procedimento.esecuzione`) per tutte le sottoschede.
class EsecuzioneProcedimento extends StatefulWidget {
  const EsecuzioneProcedimento({super.key, required this.contrattoId});

  final String contrattoId;

  static const voci = <String>['Verbali e ordini', 'Cronoprogramma', 'Varianti', 'Materiali e CAM', 'Sicurezza di cantiere'];

  @override
  State<EsecuzioneProcedimento> createState() => _EsecuzioneProcedimentoState();
}

class _EsecuzioneProcedimentoState extends State<EsecuzioneProcedimento> with SingleTickerProviderStateMixin {
  late final TabController _sotto;

  @override
  void initState() {
    super.initState();
    _sotto = TabController(length: EsecuzioneProcedimento.voci.length, vsync: this);
  }

  @override
  void dispose() {
    _sotto.dispose();
    super.dispose();
  }

  Widget _pagina(String voce) => switch (voce) {
        'Cronoprogramma' => CronoprogrammaEsecuzione(contrattoId: widget.contrattoId),
        'Varianti' => VariantiEsecuzione(contrattoId: widget.contrattoId),
        'Materiali e CAM' => MaterialiEsecuzione(contrattoId: widget.contrattoId),
        'Sicurezza di cantiere' => SicurezzaEsecuzione(contrattoId: widget.contrattoId),
        _ => VerbaliEsecuzione(contrattoId: widget.contrattoId),
      };

  @override
  Widget build(BuildContext context) => Column(children: [
        BarraSchede(controller: _sotto, aiuto: false, schede: [for (final v in EsecuzioneProcedimento.voci) Scheda.testo(v)]),
        Expanded(
          child: TabBarView(controller: _sotto, physics: const NeverScrollableScrollPhysics(), children: [
            for (final v in EsecuzioneProcedimento.voci) _pagina(v),
          ]),
        ),
      ]);
}
