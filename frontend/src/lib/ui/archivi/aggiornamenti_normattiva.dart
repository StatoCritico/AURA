import 'package:flutter/material.dart';

import '../comuni.dart';

/// Esecuzioni del job notturno che aggiorna i testi normativi da Normattiva (normattiva-sync).
/// In AURA sta in Archivi → Aggiornamenti (prima era in Amministrazione); l'API la riserva
/// agli amministratori dell'ente (GET /api/v1/norme/aggiornamenti).
class AggiornamentiNormattivaPage extends StatelessWidget {
  const AggiornamentiNormattivaPage({super.key});

  @override
  Widget build(BuildContext context) {
    return Caricamento<dynamic>(
      future: apiDi(context).get('/api/v1/norme/aggiornamenti'),
      builder: (context, dati) {
        final lista = (dati as List).cast<Map<String, dynamic>>();
        if (lista.isEmpty) {
          return const Center(child: Text('Il job di aggiornamento non è ancora stato eseguito.'));
        }
        return ListView(padding: const EdgeInsets.all(16), children: [
          const Padding(
            padding: EdgeInsets.only(bottom: 8),
            child: Text('Aggiornamenti Normattiva: ultime esecuzioni del job notturno che aggiorna i '
                'testi normativi modificati.'),
          ),
          for (final s in lista)
            ListTile(
              leading: Icon(
                s['esito'] == 'OK' ? Icons.check_circle : Icons.warning,
                color: s['esito'] == 'OK' ? Colors.green : Colors.orange,
              ),
              title: Text('${formatData(s['eseguito_il'])} · ${s['esito']}'),
              subtitle: Text('${s['atti_modificati']} atti modificati, '
                  '${s['articoli_aggiornati']} articoli aggiornati'
                  '${s['dettaglio'] != null ? '\n${s['dettaglio']}' : ''}'),
            ),
        ]);
      },
    );
  }
}
