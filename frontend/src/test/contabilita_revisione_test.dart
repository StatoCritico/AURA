import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/contabilita/comune.dart';
import 'package:atti_pa/ui/contabilita/revisione.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

http.Response _json(Object o, [int stato = 200]) =>
    http.Response.bytes(utf8.encode(jsonEncode(o)), stato, headers: {'content-type': 'application/json'});

void main() {
  test('numeri e importi in forma italiana', () {
    expect([for (final x in ['1.234,56', '1.234', '12.5', ' 3 € ', '']) numeroApi(x)], ['1234.56', '1234', '12.5', '3', '']);
    expect([euro('1234567.8'), euro('-12'), euro(null), giorno('2026-12-23')], ['1.234.567,80', '-12,00', '–', '23/12/2026']);
  });

  for (final larghezza in [360.0, 1280.0]) {
    testWidgets('nuova revisione a ${larghezza.toInt()} px', (t) async {
      t.view.physicalSize = Size(larghezza, 900);
      t.view.devicePixelRatio = 1;
      addTearDown(t.view.reset);
      final inviati = <String, dynamic>{};
      final api = ApiClient('', client: MockClient((r) async {
        final p = r.url.path;
        if (p.endsWith('/regole')) {
          return _json({'regole': [{'codice': 'lavori', 'nome': 'Lavori: 3% e 90%', 'soglia': '3', 'quota': '90', 'solo_eccedenza': true}]});
        }
        if (r.method == 'POST') inviati[p.split('/').last] = jsonDecode(r.body);
        if (p.endsWith('/calcola')) {
          return _json({'indice_base': '100', 'indice_periodo': '108', 'variazione': '0.08', 'variazione_applicata': '0.05', 'quota': '90',
            'importo_periodo': '100000', 'revisione': '4500.00', 'messaggio': 'ok'});
        }
        if (r.method == 'POST') return _json({'id': 'r1'}, 201);
        return _json({'revisioni': [], 'totale': '0'});
      }));
      final scelto = ContrattoScelto()..scegli({'id': 7, 'codice': '26L01', 'titolo': 'Prova'});
      await t.pumpWidget(MultiProvider(
        providers: [Provider<ApiClient>.value(value: api), ChangeNotifierProvider<ContrattoScelto>.value(value: scelto)],
        child: const MaterialApp(home: Scaffold(body: RevisionePagina())),
      ));
      await t.pumpAndSettle();
      expect(find.textContaining('Nessuna revisione'), findsOneWidget);
      await t.tap(find.byKey(const ValueKey('nuova-revisione')));
      await t.pumpAndSettle();
      await t.enterText(find.byKey(const ValueKey('titolo')), 'Primo semestre');
      await t.enterText(find.byKey(const ValueKey('importo')), '100.000,00');
      await t.tap(find.text('Lavori: 3% e 90%'));
      await t.pumpAndSettle();
      await t.ensureVisible(find.byKey(const ValueKey('base-0')));
      await t.enterText(find.byKey(const ValueKey('base-0')), '100');
      await t.enterText(find.byKey(const ValueKey('periodo-0')), '107; 109');
      await t.tap(find.byKey(const ValueKey('calcola')));
      await t.pumpAndSettle();
      expect(find.textContaining('4.500,00'), findsOneWidget);
      expect(inviati['calcola']['importo_periodo'], '100000.00');
      expect(inviati['calcola']['indici'][0]['periodo'], ['107', '109']);
      await t.tap(find.byKey(const ValueKey('salva')));
      await t.pumpAndSettle();
      expect(inviati['7']['titolo'], 'Primo semestre');
      expect(t.takeException(), isNull);
    });
  }
}
