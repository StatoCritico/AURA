import 'package:flutter/material.dart';

import '../comuni.dart';
import '../patrimonio/pagina_tabella.dart';
import 'sottoschede.dart';

/// GSE: convenzioni (SSP, RID, Conto energia, Conto termico, CER), domande di Conto termico e pratiche annuali CAR.
class GsePagina extends StatefulWidget {
  const GsePagina({super.key});

  @override
  State<GsePagina> createState() => _GsePaginaState();
}

class _GsePaginaState extends State<GsePagina> {
  String _attivita = ''; // '' = tutte
  bool _soloAttive = true;

  static const _sede = FiltroSuperiore('sede_id', 'sedi', 'Sede');
  static const _impianto = FiltroSuperiore('impianto_id', 'energia_impianti', 'Impianto');

  /// Riga dei filtri sopra la tabella: attività e, per le convenzioni, solo quelle attive.
  Widget _filtri({required bool convenzioni}) => Padding(
        padding: const EdgeInsets.fromLTRB(12, 6, 12, 0),
        child: Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
          const Text('Attività:'),
          for (final (valore, nome) in const [
            ('', 'Tutte'),
            ('istituzionale', 'Istituzionale'),
            ('commerciale', 'Commerciale'),
            ('_vuoto', 'Da indicare'),
          ])
            ChoiceChip(
              label: Text(nome),
              selected: _attivita == valore,
              onSelected: (_) => setState(() => _attivita = valore),
            ),
          if (convenzioni)
            FilterChip(
              label: const Text('Solo attive'),
              selected: _soloAttive,
              onSelected: (v) => setState(() => _soloAttive = v),
            ),
        ]),
      );

  @override
  Widget build(BuildContext context) => SottoschedeEnergia(voci: [
        Sottoscheda(
          const Scheda.testo('Convenzioni', suggerimento: 'SSP, RID, Conto energia II-V, Conto termico, CER'),
          (schede, c) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            _filtri(convenzioni: true),
            Expanded(
              child: PaginaTabella(
                tabella: 'energia_gse_convenzioni',
                schede: schede,
                controllerSchede: c,
                filtriSuperiori: const [_sede, _impianto],
                filtriFissi: {
                  if (_attivita.isNotEmpty) 'attivita': _attivita,
                  if (_soloAttive) 'stato': 'attiva',
                },
              ),
            ),
          ]),
        ),
        Sottoscheda(
          const Scheda.testo('Conto termico', suggerimento: 'Domande di incentivo, versioni 2.0 e 3.0'),
          (schede, c) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            _filtri(convenzioni: false),
            Expanded(
              child: PaginaTabella(
                tabella: 'energia_gse_conto_termico',
                schede: schede,
                controllerSchede: c,
                filtriSuperiori: const [_sede],
                filtriFissi: {if (_attivita.isNotEmpty) 'attivita': _attivita},
              ),
            ),
          ]),
        ),
        Sottoscheda(
          const Scheda.testo('CAR', suggerimento: 'Cogenerazione ad Alto Rendimento: una pratica per impianto e anno'),
          (schede, c) => PaginaTabella(
            tabella: 'energia_gse_car',
            schede: schede,
            controllerSchede: c,
            filtriSuperiori: const [_impianto],
          ),
        ),
      ]);
}
