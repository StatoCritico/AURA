import 'package:flutter/material.dart';

import '../comuni.dart';
import 'contratti_api.dart';
import 'contratti_elenco.dart';
import 'operatori.dart';
import 'tabelle_riferimento.dart';

/// Voce "Contratti" del menu (chiave `contratti`): una scheda per ogni tabella (come in
/// NocoBase) più le categorie: Tipi di contratto, Codici, Tipi di ruolo, Classificazione
/// interventi, Categorie, Contratti (con le sottovoci Affidamenti, Accordi quadro, Contratti
/// applicativi, Incarichi professionali), Operatori. Contratti e operatori hanno la vista doppia
/// Elenco/Scheda.
///
/// Collegamento nel menu (home_shell.dart, agente generale): `ContrattiPage(scheda: _scheda)`;
/// [solaLettura] true per i gruppi con la voce `contratti` a "mostra".
class ContrattiPage extends StatefulWidget {
  const ContrattiPage({super.key, this.scheda, this.solaLettura = false});

  /// Scheda da aprire per nome (es. 'Operatori'); altrimenti Contratti.
  final String? scheda;
  final bool solaLettura;

  static const schede = [
    'Tipi di contratto',
    'Codici',
    'Tipi di ruolo',
    'Classificazione interventi',
    'Categorie',
    'Contratti',
    'Operatori',
  ];

  @override
  State<ContrattiPage> createState() => _ContrattiPageState();
}

class _ContrattiPageState extends State<ContrattiPage> {
  late Future<Map<String, dynamic>> _riferimenti = ContrattiApi(apiDi(context)).riferimenti();

  /// Le tabelle di riferimento cambiate in una scheda valgono anche nei filtri dei contratti.
  void _ricaricaRiferimenti() => setState(() => _riferimenti = ContrattiApi(apiDi(context)).riferimenti());

  @override
  Widget build(BuildContext context) {
    final ro = widget.solaLettura;
    final iniziale = ContrattiPage.schede.indexOf(widget.scheda ?? 'Contratti');
    final contenuti = <(IconData, Widget)>[
      (Icons.category_outlined, TabellaRiferimento(tabella: 'tipi', titolo: 'Tipi di contratto', solaLettura: ro,
          descrizione: 'La famiglia decide la sottovoce di Contratti; i tipi della stessa famiglia sono i sottotipi (es. per gli incarichi: Energy, Occasionale).')),
      (Icons.gavel_outlined, TabellaRiferimento(tabella: 'codici', titolo: 'Codici', solaLettura: ro,
          descrizione: 'Le evoluzioni del codice dei contratti pubblici dal D.Lgs. 50/2016. Il CCNN vigente alla nascita del contratto gli resta assegnato: i modelli di atto lo seguono.')),
      (Icons.badge_outlined, TabellaRiferimento(tabella: 'tipi-ruolo', titolo: 'Tipi di ruolo', solaLettura: ro)),
      (Icons.label_outline, TabellaRiferimento(tabella: 'classificazioni', titolo: 'Classificazione interventi', solaLettura: ro)),
      (Icons.view_list_outlined, TabellaRiferimento(tabella: 'categorie', titolo: 'Categorie', solaLettura: ro,
          descrizione: 'Lavori, forniture, servizi, servizi di ingegneria e architettura, concessioni...')),
      (Icons.handshake_outlined, Caricamento<Map<String, dynamic>>(
        future: _riferimenti,
        riprova: _ricaricaRiferimenti,
        builder: (context, rif) => _Contratti(riferimenti: rif, solaLettura: ro),
      )),
      (Icons.business_outlined, OperatoriPage(solaLettura: ro)),
    ];
    return DefaultTabController(
      length: contenuti.length,
      initialIndex: iniziale < 0 ? 5 : iniziale,
      child: Builder(builder: (context) {
        final controller = DefaultTabController.of(context);
        return Column(children: [
          BarraSchede(
            schede: [for (final (i, c) in contenuti.indexed) Scheda(Icon(c.$1), ContrattiPage.schede[i])],
            onTap: (i) {
              if (i == 5) _ricaricaRiferimenti();
            },
            controller: controller,
          ),
          Expanded(
            child: TabBarView(
              physics: const NeverScrollableScrollPhysics(),
              children: [for (final c in contenuti) c.$2],
            ),
          ),
        ]);
      }),
    );
  }
}

/// Scheda "Contratti" con le sottovoci, ciascuna già filtrata per famiglia.
class _Contratti extends StatelessWidget {
  const _Contratti({required this.riferimenti, required this.solaLettura});

  final Map<String, dynamic> riferimenti;
  final bool solaLettura;

  @override
  Widget build(BuildContext context) {
    final sottovoci = [
      ('Affidamenti', Icons.assignment_turned_in_outlined,
          ElencoContratti(riferimenti: riferimenti, macro: 'affidamento', filtroRapido: 'categoria', solaLettura: solaLettura)),
      ('Accordi quadro', Icons.account_tree_outlined,
          ElencoContratti(riferimenti: riferimenti, macro: 'accordo_quadro', solaLettura: solaLettura)),
      ('Contratti applicativi', Icons.subdirectory_arrow_right,
          ElencoContratti(riferimenti: riferimenti, macro: 'contratto_applicativo', solaLettura: solaLettura)),
      ('Incarichi professionali', Icons.engineering_outlined,
          ElencoContratti(riferimenti: riferimenti, macro: 'incarico_professionale', filtroRapido: 'tipo', solaLettura: solaLettura)),
    ];
    return DefaultTabController(
      length: sottovoci.length,
      child: Column(children: [
        BarraSchede(schede: [for (final s in sottovoci) Scheda(Icon(s.$2), s.$1)]),
        Expanded(
          child: TabBarView(physics: const NeverScrollableScrollPhysics(), children: [for (final s in sottovoci) s.$3]),
        ),
      ]),
    );
  }
}
