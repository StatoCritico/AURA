import 'package:flutter/material.dart';

import '../comuni.dart';
import '../patrimonio/pagina_tabella.dart';
import 'schede_registro.dart';

const _sede = [FiltroSuperiore('sede_id', 'sedi', 'Sede')];

/// Manutenzione → Autorizzazioni → Scarichi, fosse e pozzi (23/12/2026): titoli (mt_autorizzazioni, materia «scarichi»), punti di scarico
/// con gli autocontrolli, pozzi con i prelievi di ogni anno e la loro comunicazione.
class ScarichiPage extends StatelessWidget {
  const ScarichiPage({super.key});

  @override
  Widget build(BuildContext context) => SchedeRegistro(voci: [
        (
          const Scheda.testo('Titoli', suggerimento: 'Autorizzazioni allo scarico e concessioni dei pozzi, con scadenza e rinnovo'),
          (schede, c) => PaginaTabella(
                tabella: 'mt_autorizzazioni',
                schede: schede,
                controllerSchede: c,
                filtriSuperiori: _sede,
                filtriFissi: const {'materia': 'scarichi'},
                valoriNuove: const {'materia': 'scarichi'},
              ),
        ),
        (
          const Scheda.testo('Scarichi e fosse'),
          (schede, c) => PaginaTabella(tabella: 'mt_scarichi', schede: schede, controllerSchede: c, filtriSuperiori: _sede),
        ),
        (
          const Scheda.testo('Autocontrolli', suggerimento: 'Analisi degli scarichi previste dall\'autorizzazione'),
          (schede, c) => PaginaTabella(
                tabella: 'mt_scarichi_interventi',
                schede: schede,
                controllerSchede: c,
                filtriSuperiori: const [FiltroSuperiore('scarico_id', 'mt_scarichi', 'Scarico')],
              ),
        ),
        (
          const Scheda.testo('Pozzi'),
          (schede, c) => PaginaTabella(tabella: 'mt_pozzi', schede: schede, controllerSchede: c, filtriSuperiori: _sede),
        ),
        (
          const Scheda.testo('Prelievi', suggerimento: 'Volumi prelevati ogni anno e comunicazione all\'ente'),
          (schede, c) => PaginaTabella(
                tabella: 'mt_pozzi_prelievi',
                schede: schede,
                controllerSchede: c,
                filtriSuperiori: const [FiltroSuperiore('pozzo_id', 'mt_pozzi', 'Pozzo')],
              ),
        ),
      ]);
}
