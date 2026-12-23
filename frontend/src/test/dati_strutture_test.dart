import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/admin/dati_strutture.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// Dati strutture (23/12/2026): tabella con l'albero nella prima colonna, ricerca, passaggio alla scheda.
void main() {
  Map<String, dynamic> s(String id, String? padre, {String? responsabile}) => {
        'id': id, 'codice': id, 'descrizione': 'Struttura $id', 'padre_id': padre, 'ordine': 0, 'attiva': true, 'responsabile': responsabile,
        'peo': '$id@ente.example.it', 'orari': [{'giorni': 'lun', 'ora_inizio': '09:00', 'ora_fine': '12:00'}],
      }; // fmt: skip
  final strutture = [s('D', null), s('A', 'D', responsabile: 'Anna Prova'), s('A1', 'A'), s('B', 'D', responsabile: 'Ugo Esempio')];

  test('rami, rami chiusi e ricerca con le strutture superiori', () {
    List<String> righe(List<RigaAlbero> l) => [for (final r in l) '${r.struttura['id']} ${r.continua.map((c) => c ? 1 : 0).join()}'];
    expect(righe(righeAlbero(strutture)), ['D 0', 'A 01', 'A1 010', 'B 00']);
    expect(righe(righeAlbero(strutture, chiusi: {'A'})), ['D 0', 'A 01', 'B 00']);
    expect(righe(righeAlbero(strutture, chiusi: {'D'}, cerca: 'a1@ente')), ['D 0', 'A 00', 'A1 000']);
    expect(righeAlbero(strutture, cerca: 'assente'), isEmpty);
  });

  for (final larghezza in [1500.0, 390.0]) {
    testWidgets('tabella e scheda, larghezza $larghezza', (tester) async {
      tester.view.physicalSize = Size(larghezza, 900);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      final client = MockClient((r) async => http.Response.bytes(
          utf8.encode(jsonEncode(r.url.path.endsWith('/strutture')
              ? strutture
              : [{'id': 'u', 'nome_completo': 'Mario Rossi', 'struttura_id': 'A'}])),
          200,
          headers: {'content-type': 'application/json'})); // fmt: skip
      await tester.pumpWidget(Provider<ApiClient>.value(
        value: ApiClient('', client: client),
        child: const MaterialApp(home: Scaffold(body: DatiStrutturePage())),
      ));
      await tester.pumpAndSettle();
      expect(find.text('Anna Prova'), findsOneWidget);
      expect(find.text('A1 - Struttura A1'), findsOneWidget);
      await tester.tap(find.byTooltip('Chiudi il ramo').last);
      await tester.pumpAndSettle();
      expect(find.text('A1 - Struttura A1'), findsNothing);
      // il secondo clic sulla riga scelta apre la scheda; l'albero si vede ancora
      await tester.tap(find.text('B - Struttura B'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('B - Struttura B'));
      await tester.pumpAndSettle();
      expect(find.text('Struttura superiore'), findsOneWidget);
      expect(find.text('Ugo Esempio'), findsOneWidget);
      await tester.tap(find.text('A - Struttura A'));
      await tester.pumpAndSettle();
      expect(find.text('Anna Prova'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  }
}
