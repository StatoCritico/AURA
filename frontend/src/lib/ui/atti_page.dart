import 'package:flutter/material.dart';

import '../stato/auth_state.dart';
import 'bozze/bozze_page.dart';
import 'comuni.dart';
import 'configurazione/configurazione_page.dart';
import 'controllo/controlli_page.dart';
import 'libreria/libreria_page.dart';

/// Voce "Atti" del menu (modulo redazione): bozze, libreria normativa, controllo e modelli,
/// una scheda per ognuna secondo i ruoli dell'utente, come le altre voci dei moduli. Con una
/// sola scheda la pagina è direttamente quella.
class AttiPage extends StatelessWidget {
  const AttiPage({super.key, required this.utente, this.scheda});

  final Utente utente;

  /// Scheda da aprire, per nome (es. "Controllo atti" dalla Home); altrimenti la prima.
  final String? scheda;

  /// Le schede che l'utente vede: nessuna, niente voce "Atti" nel menu.
  static List<(String, IconData, Widget)> schede(Utente u) => [
        if (u.isRedattore) ('Le mie bozze', Icons.edit_document, const BozzePage()),
        if (u.isRedattore || u.isControllore || u.isGestoreModelli)
          ('Libreria normativa', Icons.menu_book, const LibreriaPage()),
        if (u.isControllore) ('Controllo atti', Icons.fact_check, const ControlliPage()),
        if (u.isGestoreModelli) ('Modelli e checklist', Icons.architecture, const ConfigurazionePage()),
      ];

  @override
  Widget build(BuildContext context) {
    final elenco = schede(utente);
    if (elenco.length == 1) return elenco.first.$3;
    final iniziale = elenco.indexWhere((s) => s.$1 == scheda);
    return DefaultTabController(
      length: elenco.length,
      initialIndex: iniziale < 0 ? 0 : iniziale,
      child: Column(children: [
        TabBar(isScrollable: true, tabs: [for (final s in elenco) Scheda(Icon(s.$2), s.$1)]),
        // senza trascinamento tra le schede: dentro ci sono tabelle, editor e altre schede
        Expanded(
          child: TabBarView(physics: const NeverScrollableScrollPhysics(), children: [for (final s in elenco) s.$3]),
        ),
      ]),
    );
  }
}
