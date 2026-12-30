import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/comune/avviso_costruzione.dart';
import 'package:atti_pa/ui/patrimonio/patrimonio_page.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// «N sedi in costruzione escluse» sopra le rendicontazioni (26/12/2026), con sedi inventate.
void main() {
  const escluse = {
    'numero': 2,
    'codici': ['4AAA', '4BBB'],
    'testo': '2 sedi in costruzione escluse: 4AAA, 4BBB',
  };

  testWidgets('avviso: solo quando il server dice che ha escluso qualcosa', (tester) async {
    Future<void> mostra(Object? dati) => tester.pumpWidget(MaterialApp(home: Scaffold(body: AvvisoCostruzione(dati))));
    await mostra(escluse);
    expect(find.text('2 sedi in costruzione escluse: 4AAA, 4BBB'), findsOneWidget);
    for (final niente in [null, {'numero': 0, 'codici': <String>[], 'testo': ''}, 'altro']) {
      await mostra(niente);
      expect(find.byIcon(Icons.construction_outlined), findsNothing);
    }
  });

  testWidgets('Patrimonio → Rendicontazioni: sedi fuori e uscite; un errore non rompe la pagina', (tester) async {
    Future<void> apri(int stato) async {
      final client = MockClient((r) async => http.Response.bytes(
          utf8.encode(jsonEncode({
            ...escluse,
            'rendicontazioni': [
              {'nome': 'Uscita di prova', 'decisione': 'esclusa', 'motivo': 'perché sì'},
            ],
          })),
          stato,
          headers: {'content-type': 'application/json'}));
      await tester.pumpWidget(Provider<ApiClient>.value(
        key: ValueKey(stato),
        value: ApiClient('', client: client),
        child: const MaterialApp(home: Scaffold(body: RendicontazioniPatrimonio())),
      ));
      await tester.pumpAndSettle();
    }

    await apri(200);
    expect(find.text('2 sedi in costruzione escluse: 4AAA, 4BBB'), findsOneWidget);
    await tester.tap(find.text('Sedi e padiglioni in costruzione: quali uscite li escludono'));
    await tester.pumpAndSettle();
    expect(find.text('Uscita di prova: esclusa'), findsOneWidget);
    await apri(500);
    expect(find.text('Lavori in corso'), findsOneWidget);
    expect(find.byType(AvvisoCostruzione), findsNothing);
  });
}
