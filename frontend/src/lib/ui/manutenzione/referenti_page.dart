import 'package:flutter/material.dart';

import '../comuni.dart';
import '../patrimonio/pagina_tabella.dart';
import 'schede_registro.dart';

/// Manutenzione → Referenti (25/12/2026): chi firma per ogni sede e le richieste di sottoscrizione dei locali medici, mandate per e-mail
/// alla data scritta nella riga del referente (worker/src/sottoscrizioni.py).
class ReferentiPage extends StatelessWidget {
  const ReferentiPage({super.key});

  static Widget _conNota(String nota, Widget tabella) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Expanded(child: tabella),
        Padding(
          padding: const EdgeInsets.fromLTRB(12, 0, 12, 6),
          child: Builder(builder: (context) => Text(nota, style: Theme.of(context).textTheme.bodySmall)),
        ),
      ]);

  @override
  Widget build(BuildContext context) => SchedeRegistro(voci: [
        (
          const Scheda.testo('Referenti', suggerimento: 'Chi firma o decide per una sede o un padiglione'),
          (s, c) => _conNota(
              'Con «Prossima richiesta il» AURA manda da sola l\'e-mail con il modulo da firmare e le planimetrie dei locali medici, dalle 7 di quel giorno. Senza data non parte niente.',
              PaginaTabella(tabella: 'mt_referenti', schede: s, controllerSchede: c, filtriSuperiori: const [FiltroSuperiore('sede_id', 'sedi', 'Sede')])),
        ),
        (
          const Scheda.testo('Richieste di sottoscrizione', suggerimento: 'Inviate, sollecitate e sottoscritte'),
          (s, c) => _conNota(
              'Quando arriva il modulo firmato scrivi «Sottoscritta il» e il protocollo: le planimetrie che non sono cambiate dopo l\'invio risultano sottoscritte.',
              PaginaTabella(
                  tabella: 'mt_sottoscrizioni', schede: s, controllerSchede: c, filtriSuperiori: const [FiltroSuperiore('sede_id', 'sedi', 'Sede')])),
        ),
      ]);
}
