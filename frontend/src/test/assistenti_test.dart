import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/contratti/assistenti.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// Contratti → Assistenti (assistenti al RUP, 19/12/2026): elenco delle associazioni con le
/// segnalazioni, nuova associazione con le due caselle a discesa ricercabili, contratti di cui
/// l'utente è assistente in sola lettura, messaggio senza la migrazione 0116. Dati inventati.
void main() {
  http.Response json(Object corpo) =>
      http.Response.bytes(utf8.encode(jsonEncode(corpo)), 200, headers: {'content-type': 'application/json'});

  Map<String, dynamic> dati() => {
        'disponibile': true, 'admin': false, 'io': {'email': 'paolo@esempio.it', 'nome': 'Paolo Bianco'},
        'messaggio': null,
        'associazioni': [
          {
            'contratto_id': 1, 'codice': '25L07', 'titolo': 'Caldaia Riccione', 'rup': 'Luca Soprani',
            'assistente_email': 'mario@esempio.it', 'assistente': 'Mario Verdi', 'confermato_da': 'paolo@esempio.it',
            'avvisi': ['il RUP del contratto è cambiato dopo l\'associazione: da confermare o cambiare'],
          },
        ],
        'come_assistente': [
          {'contratto_id': 9, 'codice': '26L01', 'titolo': 'Tetto Cesena', 'rup': 'Anna Neri', 'assistente': 'Paolo Bianco',
           'avvisi': []},
        ],
        'contratti': [
          {'id': 1, 'codice': '25L07', 'titolo': 'Caldaia Riccione', 'assistente_email': 'mario@esempio.it'},
          {'id': 2, 'codice': '24S05', 'titolo': 'Verde', 'assistente_email': null},
        ],
        'rup': [
          {'email': 'mario@esempio.it', 'nome': 'Mario Verdi'},
          {'email': 'luca@esempio.it', 'nome': 'Luca Soprani'},
        ],
      };

  Future<List<http.Request>> monta(WidgetTester tester, Map<String, dynamic> risposta, {bool solaLettura = false}) async {
    tester.view.physicalSize = const Size(2000, 1400);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final richieste = <http.Request>[];
    final client = MockClient((r) async {
      richieste.add(r);
      if (r.method == 'PUT') return json({'contratto_id': 2, 'avvisi': []});
      return json(risposta);
    });
    await tester.pumpWidget(Provider<ApiClient>.value(
      value: ApiClient('', client: client),
      child: MaterialApp(home: Scaffold(body: AssistentiPage(solaLettura: solaLettura))),
    ));
    await tester.pumpAndSettle();
    return richieste;
  }

  testWidgets('elenco, segnalazioni e contratti di cui sono assistente', (tester) async {
    await monta(tester, dati());
    expect(find.text('Associazioni dei tuoi contratti'), findsOneWidget);
    expect(find.text('Mario Verdi'), findsOneWidget);
    expect(find.textContaining('da confermare'), findsOneWidget);
    expect(find.text('Conferma'), findsOneWidget); // solo per le righe con segnalazioni
    expect(find.text('26L01'), findsOneWidget);
    expect(find.text('Contratti di cui sei assistente al RUP'), findsOneWidget);
  });

  testWidgets('nuova associazione con le caselle a discesa ricercabili', (tester) async {
    final richieste = await monta(tester, dati());
    final associa = find.widgetWithText(FilledButton, 'Associa');
    expect(tester.widget<FilledButton>(associa).onPressed, isNull); // niente scelto
    await tester.tap(find.byType(DropdownMenu<Object?>));
    await tester.pumpAndSettle();
    await tester.tap(find.text('24S05 – Verde').last);
    await tester.pumpAndSettle();
    await tester.tap(find.byType(DropdownMenu<String?>));
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField).last, 'Luca'); // casella ricercabile
    await tester.pumpAndSettle();
    expect(find.descendant(of: find.byType(MenuItemButton), matching: find.text('Mario Verdi')), findsNothing);
    await tester.tap(find.descendant(of: find.byType(MenuItemButton), matching: find.text('Luca Soprani')));
    await tester.pumpAndSettle();
    await tester.tap(associa);
    await tester.pumpAndSettle();
    final put = richieste.firstWhere((r) => r.method == 'PUT');
    expect(put.url.path, '/api/v1/contratti/assistenti/2');
    expect(jsonDecode(put.body), {'assistente_email': 'luca@esempio.it'});
  });

  testWidgets('senza la migrazione 0116 lo dice', (tester) async {
    await monta(tester, {'disponibile': false, 'messaggio': 'eseguire la migrazione 0116'});
    expect(find.textContaining('0116'), findsOneWidget);
    expect(find.text('Associa'), findsNothing);
  });
}
