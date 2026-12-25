import 'package:flutter/material.dart';

import '../comuni.dart';
import '../patrimonio/pagina_tabella.dart';
import 'documenti_cartella.dart';
import 'schede_registro.dart';

const _sede = [FiltroSuperiore('sede_id', 'sedi', 'Sede')];

/// Ascensori, terra, illuminazione di emergenza, IRAI, quadri, UPS e gruppi elettrogeni, PED, sollevamento, F-gas, UTA (common/manutenzione/
/// tecnici.py e fgas.py) e pratiche INAIL: l'elenco e i documenti della cartella dell'ambito. Verifiche e controlli stanno
/// nel gestionale tecnico.
class ImpiantiTecniciPage extends StatelessWidget {
  const ImpiantiTecniciPage({super.key, required this.tabella, required this.materia, this.nome = 'Impianti', this.altre = const []});

  final String tabella;
  final String materia;
  final String nome;

  /// Altre tabelle della stessa voce: (scheda, tabella).
  final List<(String, String)> altre;

  @override
  Widget build(BuildContext context) => SchedeRegistro(voci: [
        (
          Scheda.testo(nome),
          (schede, c) =>
              PaginaTabella(tabella: tabella, sottopagina: tabella, schede: schede, controllerSchede: c, filtriSuperiori: _sede),
        ),
        for (final (titolo, altra) in altre)
          (
            Scheda.testo(titolo),
            (schede, c) => PaginaTabella(tabella: altra, sottopagina: altra, schede: schede, controllerSchede: c, filtriSuperiori: _sede),
          ),
        schedaDocumenti(materia),
      ]);
}

/// Scariche atmosferiche (23/12/2026): valutazioni del rischio, impianti di protezione e documenti.
class ScaricheAtmosfericePage extends StatelessWidget {
  const ScaricheAtmosfericePage({super.key});

  @override
  Widget build(BuildContext context) => SchedeRegistro(voci: [
        (
          const Scheda.testo('Valutazioni', suggerimento: 'Valutazione del rischio (CEI EN 62305-2) di ogni edificio'),
          (schede, c) =>
              PaginaTabella(tabella: 'mt_fulmini_valutazioni', schede: schede, controllerSchede: c, filtriSuperiori: _sede),
        ),
        (
          const Scheda.testo('Impianti di protezione'),
          (schede, c) => PaginaTabella(tabella: 'mt_fulmini_impianti', schede: schede, controllerSchede: c, filtriSuperiori: _sede),
        ),
        schedaDocumenti('scariche_atm'),
      ]);
}
