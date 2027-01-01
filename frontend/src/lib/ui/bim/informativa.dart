import 'package:flutter/material.dart';

import '../comuni.dart';
import 'comuni_bim.dart';
import 'informativa_capitolato.dart';
import 'informativa_obbligo.dart';
import 'informativa_offerte.dart';
import 'informativa_piano.dart';
import 'informativa_stato.dart';

/// BIM → Gestione informativa (31/12/2026, progettazione/aura_bim_informativa.md): il BIM è obbligatorio, che cosa deve fare l'ente, capitolato
/// informativo, offerte dei concorrenti, piano e consegne. Non serve una sede: si parte da un contratto o da un intervento senza contratto.
class InformativaBim extends StatefulWidget {
  const InformativaBim({super.key});

  static const voci = <(String, String)>[
    ('Obbligo e adempimenti', 'Se il BIM è obbligatorio per un intervento e che cosa deve fare la stazione appaltante'),
    ('Capitolato', 'Capitolato informativo per sezioni, livelli di fabbisogno informativo e requisiti IDS'),
    ('Offerte', 'Offerte di gestione informativa dei concorrenti a confronto, con le note dei commissari'),
    ('Piano e consegne', 'Piano di gestione informativa, approvazione e scadenze di consegna dei modelli'),
  ];

  @override
  State<InformativaBim> createState() => _InformativaBimState();
}

class _InformativaBimState extends State<InformativaBim> with SingleTickerProviderStateMixin {
  late final TabController _sotto;
  late final StatoInformativa _stato;

  @override
  void initState() {
    super.initState();
    _sotto = TabController(length: InformativaBim.voci.length, vsync: this);
    _stato = StatoInformativa(apiDi(context))..carica();
  }

  @override
  void dispose() {
    _sotto.dispose();
    _stato.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
        listenable: _stato,
        builder: (context, _) {
          final aperto = _stato.aperto;
          Widget serve(String perche, Widget Function() pagina) =>
              aperto == null ? ServeIntervento(perche: perche, scegli: () => _sotto.animateTo(0)) : pagina();
          return Column(children: [
            BarraSchede(controller: _sotto, aiuto: false, schede: [for (final v in InformativaBim.voci) Scheda.testo(v.$1, suggerimento: v.$2)]),
            if (aperto != null) _Testata(stato: _stato, tutti: () {
              _stato.chiudi();
              _sotto.animateTo(0);
            }),
            Expanded(
              child: TabBarView(controller: _sotto, children: [
                ObbligoInformativa(stato: _stato),
                serve('Il capitolato informativo è di un intervento.', () => CapitolatoInformativa(key: ValueKey(_stato.id), stato: _stato)),
                serve('Le offerte rispondono al capitolato di un intervento.', () => OfferteInformativa(key: ValueKey('${_stato.id}-${_stato.cambiCapitolato}'), stato: _stato)),
                serve('Il piano e le consegne sono di un intervento.', () => PianoInformativa(key: ValueKey('${_stato.id}-${_stato.cambiCapitolato}-${_stato.cambiOfferte}'), stato: _stato)),
              ]),
            ),
          ]);
        },
      );
}

/// L'intervento aperto, sempre in vista.
class _Testata extends StatelessWidget {
  const _Testata({required this.stato, required this.tutti});

  final StatoInformativa stato;
  final VoidCallback tutti;

  @override
  Widget build(BuildContext context) {
    final i = stato.aperto!;
    final codice = testoDi(oggettoDi(i['contratto'])['codice']);
    return Material(
      color: Theme.of(context).colorScheme.surfaceContainerLow,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 2, 8, 2),
        child: Row(children: [
          Expanded(
            child: Text([if (codice.isNotEmpty) codice, testoDi(i['oggetto'])].join(' – '),
                key: const ValueKey('informativa-aperta'), maxLines: 2, overflow: TextOverflow.ellipsis, style: Theme.of(context).textTheme.titleSmall),
          ),
          if (!stato.modificabile) const EtichettaStato('Solo lettura', icona: Icons.lock_outline),
          TextButton(key: const ValueKey('informativa-tutti'), onPressed: tutti, child: const Text('Tutti gli interventi')),
        ]),
      ),
    );
  }
}
