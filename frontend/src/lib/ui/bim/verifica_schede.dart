import 'package:flutter/material.dart';

import '../comuni.dart';
import 'automazioni.dart';
import 'codici.dart';
import 'ids_archivio.dart';
import 'matrici.dart';
import 'qualita.dart';
import 'verifica.dart';

/// BIM → Verifica progetto: verifiche, gruppi e matrici, IDS, codici, automazioni, qualità.
class VerificaSchede extends StatefulWidget {
  const VerificaSchede({super.key});

  static const voci = <(String, Widget, String)>[
    ('Verifiche', VerificaBim(), 'Interferenze, confronti, IDS e controlli già eseguiti, con i loro esiti'),
    ('Gruppi e matrici', MatriciBim(), 'Gruppi di elementi da riusare e controlli di interferenza fra molte coppie insieme'),
    ('IDS', IdsArchivioBim(), 'Requisiti informativi: che cosa devono contenere i modelli (standard IDS)'),
    ('Codici', CodiciBim(), 'Codici di locali e impianti nei modelli: formati, controllo, confronto con il gestionale'),
    ('Automazioni', AutomazioniBim(), 'Controlli che partono da soli a ogni versione nuova di un modello'),
    ('Qualità', QualitaBim(), 'Per ogni modello: dati mancanti, IDS, codici, interferenze e segnalazioni aperte'),
  ];

  @override
  State<VerificaSchede> createState() => _VerificaSchedeState();
}

class _VerificaSchedeState extends State<VerificaSchede> with SingleTickerProviderStateMixin {
  late final TabController _sotto;

  @override
  void initState() {
    super.initState();
    // senza animazione: il visualizzatore è un iframe, che non scorre con la pagina
    _sotto = TabController(length: VerificaSchede.voci.length, vsync: this, animationDuration: Duration.zero);
  }

  @override
  void dispose() {
    _sotto.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Column(children: [
        BarraSchede(controller: _sotto, aiuto: false, schede: [for (final v in VerificaSchede.voci) Scheda.testo(v.$1, suggerimento: v.$3)]),
        Expanded(
          child: TabBarView(
            controller: _sotto,
            physics: const NeverScrollableScrollPhysics(),
            children: [for (final v in VerificaSchede.voci) v.$2],
          ),
        ),
      ]);
}
