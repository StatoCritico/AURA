import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../comuni.dart';
import 'da_associare.dart';
import 'mappa_impianti.dart';
import 'sottoschede.dart' show TabControllerGuardato;
import 'tabella_energia.dart';

/// Autoproduzione: gli impianti di produzione delle sedi (dallo studio alla dismissione), la loro mappa e quelli
/// importati senza la sede, da associare.
class AutoproduzionePagina extends StatefulWidget {
  const AutoproduzionePagina({super.key});

  @override
  State<AutoproduzionePagina> createState() => _AutoproduzionePaginaState();
}

class _AutoproduzionePaginaState extends State<AutoproduzionePagina> with SingleTickerProviderStateMixin {
  late final TabController _sotto = TabControllerGuardato(length: 3, vsync: this, animationDuration: Duration.zero);

  int _daAssociare = 0; // nel nome della sottoscheda
  int _versione = 0; // dopo un'associazione l'elenco degli impianti si ricarica

  @override
  void initState() {
    super.initState();
    _conta();
  }

  Future<void> _conta() async {
    try {
      final r = await context.read<ApiClient>().get('$percorsoImpianti/da_associare');
      if (mounted) setState(() => _daAssociare = (r is Map ? r['totale'] as int? : null) ?? 0);
    } catch (_) {
      // il numero è solo un'indicazione: l'errore si vede aprendo la sottoscheda
    }
  }

  @override
  void dispose() {
    _sotto.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final schede = [
      const Scheda.testo('Impianti'),
      const Scheda.testo('Mappa', suggerimento: 'Posizione e disegno degli impianti sull\'edificio'),
      Scheda.testo(_daAssociare == 0 ? 'Da associare' : 'Da associare ($_daAssociare)',
          suggerimento: 'Impianti importati senza la sede, per ambito'),
    ];
    return TabBarView(controller: _sotto, physics: const NeverScrollableScrollPhysics(), children: [
      TabellaEnergia(
        key: ValueKey('impianti-$_versione'),
        suImportato: _conta,
        tabella: 'energia_impianti',
        schede: schede,
        controllerSchede: _sotto,
        importa: true,
        percorso: 'cartella_documenti',
        spiegazione: 'Fotovoltaico, cogenerazione e altri impianti: studio, progetto, lavori, allacciamento, esercizio, dismesso.',
      ),
      Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        BarraSecondaria(schede: schede, controller: _sotto),
        const Expanded(child: MappaImpiantiPagina()),
      ]),
      Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        BarraSecondaria(schede: schede, controller: _sotto),
        Expanded(
          child: ImpiantiDaAssociare(
            suCambiati: (n) => setState(() {
              if (n < _daAssociare) _versione++;
              _daAssociare = n;
            }),
          ),
        ),
      ]),
    ]);
  }
}

/// Officine elettriche: licenze dell'Agenzia delle Dogane, collegate agli impianti.
class OfficinePagina extends StatelessWidget {
  const OfficinePagina({super.key});

  @override
  Widget build(BuildContext context) => const TabellaEnergia(
        tabella: 'energia_officine',
        percorso: 'cartella_documenti',
        spiegazione: 'Un impianto si collega alla sua officina in Autoproduzione, colonna «Officina elettrica».',
      );
}
