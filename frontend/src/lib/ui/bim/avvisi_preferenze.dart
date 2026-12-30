import 'package:flutter/material.dart';

import '../comuni.dart';
import 'comuni_bim.dart';

/// La campana: ognuno accende o spegne i propri avvisi per e-mail della voce BIM (`/avvisi/preferenze`).
class PulsanteAvvisi extends StatelessWidget {
  const PulsanteAvvisi({super.key});

  Future<void> _apri(BuildContext context) async {
    final api = apiDi(context);
    try {
      var p = oggettoDi(await api.get('$percorsoBim/avvisi/preferenze'));
      if (!context.mounted) return;
      await apriModulo(
        context,
        titolo: 'I miei avvisi per e-mail',
        larghezza: 460,
        contenuto: (context, aggiorna) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          SwitchListTile(
            key: const ValueKey('avvisi-attivi'),
            contentPadding: EdgeInsets.zero,
            title: const Text('Avvisami per e-mail'),
            subtitle: const Text('Segnalazioni che mi assegnano o che seguo (stato, commenti, scadenze) e approvazioni che mi riguardano. '
                'Mai per quello che faccio io; più avvisi vicini arrivano in una sola e-mail.'),
            value: p['attivi'] != false,
            onChanged: (v) async {
              try {
                final nuove = oggettoDi(await api.put('$percorsoBim/avvisi/preferenze', {'attivi': v}));
                if (context.mounted) aggiorna(() => p = nuove);
              } catch (e) {
                if (context.mounted) mostraErrore(context, e);
              }
            },
          ),
          if (testoDi(p['email']).isEmpty)
            const Text('Il tuo utente non ha un indirizzo e-mail: gli avvisi non possono arrivare. Lo aggiunge l\'amministratore.')
          else
            Text('Arrivano a ${p['email']}.'),
          if (p['posta'] == false)
            const Padding(
              padding: EdgeInsets.only(top: 8),
              child: Text('La posta in uscita dell\'ente non è ancora configurata: finché non lo è non parte nessun avviso.'),
            ),
        ]),
      );
    } catch (e) {
      if (context.mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) => IconButton(
        key: const ValueKey('avvisi-preferenze'),
        tooltip: 'I miei avvisi per e-mail',
        icon: const Icon(Icons.notifications_outlined),
        onPressed: () => _apri(context),
      );
}
