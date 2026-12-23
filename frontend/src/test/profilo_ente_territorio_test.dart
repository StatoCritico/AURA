import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/admin/profilo_ente.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// Amministrazione → Organizzazione → Profilo dell'ente → Territorio (versione generale, migrazione 0118): codice
/// fiscale, nome breve del territorio e vista d'apertura della mappa del Patrimonio.
void main() {
  testWidgets('territorio: lettura, salvataggio e riquadro incompleto', (tester) async {
    tester.view.physicalSize = const Size(1200, 3000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final profilo = <String, Object?>{
      'nome': 'Ente di prova', 'caratteristiche': null, 'assistenza': null, 'benvenuto': null,
      'dichiarazione_accessibilita': null, 'logo': false, 'codice_fiscale': '01234567890', 'territorio': null,
      'mappa_riquadro': [[43.5, 10.0], [44.3, 10.9]],
    };
    final inviati = <Object?>[];
    final client = MockClient((r) async {
      if (r.method == 'PUT') {
        final corpo = jsonDecode(r.body) as Map<String, dynamic>;
        inviati.add(corpo);
        profilo.addAll(corpo);
      }
      return http.Response(jsonEncode(profilo), 200, headers: {'content-type': 'application/json; charset=utf-8'});
    });
    await tester.pumpWidget(Provider<ApiClient>.value(
      value: ApiClient('http://prova', client: client),
      child: const MaterialApp(home: Scaffold(body: ProfiloEntePage())),
    ));
    await tester.pumpAndSettle();

    expect(find.text('Territorio'), findsOneWidget);
    expect(find.widgetWithText(TextField, '01234567890'), findsOneWidget);
    expect(find.widgetWithText(TextField, '43.5'), findsOneWidget);
    expect(find.widgetWithText(TextField, '10.9'), findsOneWidget);

    await tester.enterText(find.widgetWithText(TextField, 'Nome breve del territorio'), 'Provincia');
    await tester.enterText(find.byKey(const ValueKey('riquadro-0')), '43,6');
    final salva = find.widgetWithText(FilledButton, 'Salva').at(3); // caratteristiche, assistenza, messaggio, territorio
    await tester.ensureVisible(salva);
    await tester.tap(salva);
    await tester.pumpAndSettle();
    expect(inviati.last, {
      'codice_fiscale': '01234567890',
      'territorio': 'Provincia',
      'mappa_riquadro': [
        [43.6, 10.0],
        [44.3, 10.9],
      ],
    });

    expect(find.text('Profilo dell\'ente salvato'), findsOneWidget);
    await tester.pump(const Duration(seconds: 5)); // il messaggio se ne va
    await tester.pumpAndSettle();

    // riquadro incompleto: niente salvataggio
    await tester.enterText(find.byKey(const ValueKey('riquadro-3')), '');
    await tester.tap(salva);
    await tester.pumpAndSettle();
    expect(inviati.length, 1);
    expect(find.textContaining('sud, ovest, nord ed est'), findsOneWidget);
  });
}
