import 'package:flutter/material.dart';

import '../comuni.dart';
import '../patrimonio/pagina_tabella.dart';
import 'documenti_cartella.dart';
import 'rapporti_legionella.dart';
import 'schede_registro.dart';

const _impianto = [FiltroSuperiore('impianto_id', 'mt_acqua_impianti', 'Impianto idrico')];

/// Manutenzione → Sanità → Acque a uso umano, legionella compresa (23/12/2026): impianti idrici con le scadenze, valutazioni del rischio, campagne e
/// campioni con l'indicazione delle linee guida e misure correttive.
class AcquaLegionellaPage extends StatelessWidget {
  const AcquaLegionellaPage({super.key});

  static Widget _tabella(String tabella, List<Scheda> schede, TabController c, List<FiltroSuperiore> filtri) =>
      PaginaTabella(tabella: tabella, schede: schede, controllerSchede: c, filtriSuperiori: filtri);

  @override
  Widget build(BuildContext context) => SchedeRegistro(voci: [
        (
          const Scheda.testo('Impianti idrici', suggerimento: 'Classe dell\'edificio, GIDI e prossime scadenze'),
          (s, c) => _tabella('mt_acqua_impianti', s, c, const [FiltroSuperiore('sede_id', 'sedi', 'Sede')]),
        ),
        (
          const Scheda.testo('Valutazioni', suggerimento: 'Valutazioni del rischio legionella e della distribuzione interna'),
          (s, c) => _tabella('mt_acqua_valutazioni', s, c, _impianto),
        ),
        (
          const Scheda.testo('Campagne', suggerimento: 'Campionamenti, indicazione delle linee guida e decisione del gruppo'),
          (s, c) => _ConAvviso(child: _tabella('mt_acqua_campagne', s, c, _impianto)),
        ),
        (
          const Scheda.testo('Campioni', suggerimento: 'Risultati per punto di prelievo'),
          (s, c) => _ConAvviso(
              child: _tabella('mt_acqua_campioni', s, c, const [FiltroSuperiore('campagna_id', 'mt_acqua_campagne', 'Campagna')])),
        ),
        (
          const Scheda.testo('Misure', suggerimento: 'Misure correttive con il termine e la chiusura'),
          (s, c) => _tabella('mt_acqua_misure', s, c, _impianto),
        ),
        (
          const Scheda.testo('Importa rapporti', suggerimento: 'Legge i PDF del laboratorio dalla cartella e propone i valori'),
          (s, c) => RapportiLegionella(schede: s, controller: c),
        ),
        schedaDocumenti('acqua'),
      ]);
}

/// Sotto la tabella dei risultati: AURA riporta le linee guida, non decide.
class _ConAvviso extends StatelessWidget {
  const _ConAvviso({required this.child});

  final Widget child;

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Expanded(child: child),
        Padding(
          padding: const EdgeInsets.fromLTRB(12, 0, 12, 6),
          child: Text(
            'Indicazione dalle linee guida della Regione Emilia-Romagna (D.G.R. 828/2017). '
            'Decidono il responsabile della struttura e il team locale legionella (TLL), non AURA.',
            style: Theme.of(context).textTheme.bodySmall,
          ),
        ),
      ]);
}
