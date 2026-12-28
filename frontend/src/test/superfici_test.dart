import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/patrimonio/navigazione.dart';
import 'package:atti_pa/ui/patrimonio/scheda_singola.dart';
import 'package:atti_pa/ui/patrimonio/schema_superfici.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// Patrimonio → Sedi → Superfici (28/12/2026): accanto alla scheda generale, tutte le superfici con la loro definizione e lo
/// schema numerato; quelle della sede si modificano qui.
void main() {
  Map<String, Object?> voce(String chiave, String nome, String gruppo, num? valore, {String? campo, int? righe}) => {
        'chiave': chiave, 'nome': nome, 'gruppo': gruppo, 'misura': 'Misura di $nome.', 'comprende': 'questo', 'esclude': 'quello',
        'fonte': 'Patrimonio', 'campo': campo, 'valore': valore, 'righe': righe, 'senza_dato': 0,
      };

  testWidgets('Generale e Superfici: schema, definizioni, controlli e modifica', (tester) async {
    tester.view.physicalSize = const Size(1600, 1200);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final scritture = <String>[];
    num interna = 1200.5;
    final client = MockClient((r) async {
      final p = r.url.path;
      Object corpo = <String, Object>{};
      if (r.method == 'PUT') {
        scritture.add('$p ${r.body}');
        interna = 1300;
        corpo = {'id': 5, 'superficie_interna_mq': 1300};
      } else if (p.endsWith('/tabelle')) {
        corpo = {
          'sedi': {
            'colonne': [
              {'campo': 'id', 'etichetta': 'ID', 'tipo': 'intero', 'sola_lettura': true, 'obbligatoria': false},
              {'campo': 'denominazione', 'etichetta': 'Nome', 'tipo': 'testo', 'sola_lettura': false, 'obbligatoria': false},
            ],
          },
        };
      } else if (p.endsWith('/voci')) {
        corpo = {'voci': [{'id': 5, 'etichetta': 'Sede cinque'}]};
      } else if (p.endsWith('/sedi/5')) {
        corpo = {'riga': {'id': 5, 'denominazione': 'Poliambulatorio'}, 'etichetta': 'Sede cinque', 'etichette': {}, 'collegati': {}};
      } else if (p.endsWith('/sedi/5/superfici')) {
        corpo = {
          'gruppi': [{'chiave': 'edificio', 'nome': 'Dell\'edificio'}, {'chiave': 'catasto', 'nome': 'Al catasto'}],
          'voci': [
            voce('interna', 'Superficie interna', 'edificio', interna, campo: 'superficie_interna_mq'),
            voce('catastale', 'Superficie catastale', 'catasto', 1400, righe: 2),
          ],
          'controlli': ['La lorda è più piccola della interna.'],
        };
      }
      return http.Response.bytes(utf8.encode(jsonEncode(corpo)), 200, headers: {'content-type': 'application/json'});
    });
    await tester.pumpWidget(MultiProvider(
      providers: [
        Provider<ApiClient>.value(value: ApiClient('', client: client)),
        ChangeNotifierProvider(create: (_) => NavigatorePatrimonio()),
      ],
      child: MaterialApp(home: Scaffold(body: SchedaSingola(tabella: 'sedi', id: 5, onScegli: (_) {}))),
    ));
    await tester.pumpAndSettle();
    expect(find.widgetWithText(TextField, 'Poliambulatorio'), findsOneWidget);
    await tester.tap(find.text('Superfici'));
    await tester.pumpAndSettle();
    expect(find.byType(SchemaSuperfici), findsOneWidget);
    expect(find.text('1.400 m²'), findsOneWidget);
    expect(find.textContaining('2 righe sommate'), findsOneWidget);
    expect(find.text('La lorda è più piccola della interna.'), findsOneWidget);

    // la voce scelta spiega che cosa misura; un altro clic la lascia
    await tester.tap(find.byKey(const ValueKey('superficie-catastale')));
    await tester.pump();
    String spiegazione() => tester.widget<Text>(find.byKey(const ValueKey('superfici-spiegazione'))).data!;
    expect(spiegazione(), 'Misura di Superficie catastale.');
    expect(tester.widget<SchemaSuperfici>(find.byType(SchemaSuperfici)).scelta, 'catastale');
    // dal disegno: il numero 1 è la interna
    final disegno = tester.getRect(find.descendant(of: find.byType(SchemaSuperfici), matching: find.byType(CustomPaint)));
    await tester.tapAt(disegno.topLeft + zoneSchema['interna']!.numero * (disegno.width / SchemaSuperfici.misura.width));
    await tester.pump();
    expect(spiegazione(), 'Misura di Superficie interna.');

    await tester.enterText(find.widgetWithText(TextField, '1200,5'), '1300');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();
    expect(scritture.single, '/api/v1/patrimonio/sedi/5 {"superficie_interna_mq":"1300"}');
    expect(find.widgetWithText(TextField, '1300'), findsOneWidget);
  });

  test('ogni voce del server ha il suo posto nello schema', () {
    // le stesse chiavi di VOCI in common/patrimonio/superfici.py (le confronta common/tests/test_superfici.py)
    expect(zoneSchema.length, 14);
  });
}
