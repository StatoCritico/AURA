import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/admin/stato_servizi.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// Stato dei servizi: righe raggruppate con stato, impatto e cosa fare, dettaglio che si apre con
/// un clic, «Controlla di nuovo» che chiede di rifare i controlli (forza=1).
void main() {
  testWidgets('elenco dei servizi e nuovo controllo', (tester) async {
    tester.view.physicalSize = const Size(1400, 1600);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final richieste = <Uri>[];
    final client = MockClient((r) async {
      richieste.add(r.url);
      final corpo = {
        'controllato_il': '2026-12-06T10:15:30+01:00',
        'durata_ms': 1234,
        'dalla_cache': false,
        'riepilogo': {'ok': 1, 'avviso': 0, 'errore': 1, 'non_configurato': 1},
        'servizi': [
          {'codice': 'database', 'nome': 'Database di AURA', 'gruppo': 'Servizi di base', 'stato': 'ok',
           'durata_ms': 3, 'dettaglio': 'Il database risponde', 'impatto': 'Senza database AURA non funziona.',
           'rimedio': null},
          {'codice': 'rag', 'nome': 'RAG dell\'ente', 'gruppo': 'Documenti', 'stato': 'errore', 'durata_ms': 8000,
           'dettaglio': 'Nessuna risposta entro 8 secondi',
           'impatto': 'Senza RAG l\'assistente non accetta documenti e le scansioni non si leggono.',
           'rimedio': 'Controlla in Amministrazione → Configurazione → Collegamento al RAG.'},
          {'codice': 'posta', 'nome': 'Posta in uscita', 'gruppo': 'Servizi di base', 'stato': 'non_configurato',
           'durata_ms': 0, 'dettaglio': 'Posta in uscita non configurata',
           'impatto': 'Senza posta in uscita le notifiche email non partono.',
           'rimedio': 'Configura il server di posta.'},
        ],
      };
      return http.Response(jsonEncode(corpo), 200, headers: {'content-type': 'application/json; charset=utf-8'});
    });
    await tester.pumpWidget(Provider<ApiClient>.value(
      value: ApiClient('http://prova', client: client),
      child: const MaterialApp(home: Scaffold(body: StatoServiziPage())),
    ));
    await tester.pumpAndSettle();

    expect(find.text('Servizi di base'), findsOneWidget);
    expect(find.text('Documenti'), findsOneWidget);
    expect(find.text('RAG dell\'ente'), findsOneWidget);
    expect(find.text('Non funziona'), findsOneWidget);
    expect(find.text('Non configurato'), findsOneWidget);
    expect(find.textContaining('le scansioni non si leggono'), findsOneWidget);
    expect(find.textContaining('Ultimo controllo: 06/12/2026'), findsOneWidget);
    // il dettaglio tecnico si vede solo aprendo la riga
    expect(find.text('Nessuna risposta entro 8 secondi'), findsNothing);
    await tester.tap(find.text('RAG dell\'ente'));
    await tester.pumpAndSettle();
    expect(find.text('Nessuna risposta entro 8 secondi'), findsOneWidget);

    expect(richieste.single.queryParameters['forza'], isNull);
    await tester.tap(find.text('Controlla di nuovo'));
    await tester.pumpAndSettle();
    expect(richieste.last.queryParameters['forza'], '1');
  });
}
