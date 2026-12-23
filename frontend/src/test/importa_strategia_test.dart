import 'dart:convert';
import 'dart:typed_data';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/prevenzione_incendi/importa_strategia.dart';
import 'package:atti_pa/util/scelta_file.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

Map<String, dynamic> _esito(bool applicata, {int nuove = 2}) => {
      'applicata': applicata,
      'conteggi': {'nuove': nuove, 'aggiornate': 0, 'invariate': 1, 'scartate': 1, 'sede_da_indicare': 1},
      'fogli': [
        {'foglio': 'Strutture', 'nuove': nuove, 'aggiornate': 0, 'invariate': 1, 'scartate': 0, 'sede_da_indicare': 1},
        {'foglio': 'Lotti', 'nuove': 0, 'aggiornate': 0, 'invariate': 0, 'scartate': 1, 'sede_da_indicare': 0},
      ],
      'righe': [
        {'foglio': 'Strutture', 'riga': 4, 'nome': 'Ospedale Sud', 'esito': 'sede_da_indicare', 'motivo': 'sede da indicare', 'avvisi': []},
        {'foglio': 'Lotti', 'riga': 3, 'nome': 'Lotto B', 'esito': 'scartate', 'motivo': 'sede da indicare (struttura «Ospedale Sud»)', 'avvisi': []},
      ],
      'sedi_da_indicare': [
        {'foglio': 'Strutture', 'riga': 4, 'nome': 'Ospedale Sud', 'codice': '9ZZZ', 'proposte': ['1AAA – Ospedale Sud']},
      ],
      'fogli_ignorati': ['Appunti'],
      'colonne_ignorate': [],
    };

void main() {
  for (final larghezza in [400.0, 1200.0]) {
    testWidgets('Importa la strategia: anteprima, conferma e aggiornamento (${larghezza.toInt()} px)', (tester) async {
      tester.view.physicalSize = Size(larghezza, 900);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      final invii = <String>[];
      var importato = 0, scaricato = 0;
      await tester.pumpWidget(Provider<ApiClient>.value(
        value: ApiClient('http://prova', client: MockClient((r) async {
          final corpo = latin1.decode(r.bodyBytes);
          final conferma = RegExp(r'name="conferma"\r\n\r\n(\d)').firstMatch(corpo)!.group(1)!;
          invii.add('${r.url.path} $conferma');
          return http.Response(jsonEncode(_esito(conferma == '1')), 200, headers: {'content-type': 'application/json; charset=utf-8'});
        })),
        child: MaterialApp(
          home: Scaffold(
            body: BottoneImportaStrategia(
              suImportato: () => importato++,
              scegli: () async => FileScelto('strategia.xlsx', Uint8List.fromList([1])),
              scarica: () async => scaricato++,
            ),
          ),
        ),
      ));
      await tester.tap(find.byKey(const ValueKey('modello-strategia')));
      expect(scaricato, 1);
      await tester.tap(find.byKey(const ValueKey('importa-strategia')));
      await tester.pumpAndSettle();
      expect(invii, ['/api/v1/prevenzione-incendi/strategia/importa 0']);
      expect(find.text('2 nuove · 1 uguale · 1 con la sede da indicare · 1 scartata'), findsOneWidget);
      expect(find.text('Strutture riga 4: Ospedale Sud (codice «9ZZZ» inesistente) – forse 1AAA – Ospedale Sud'), findsOneWidget);
      expect(find.text('Lotti riga 3, Lotto B: scartata, sede da indicare (struttura «Ospedale Sud»)'), findsOneWidget);
      expect(find.text('Appunti'), findsOneWidget);
      expect(importato, 0);
      await tester.tap(find.text('Importa 2 righe'));
      await tester.pumpAndSettle();
      expect(invii.last, '/api/v1/prevenzione-incendi/strategia/importa 1');
      expect(find.text('Importazione completata'), findsOneWidget);
      await tester.tap(find.text('Chiudi'));
      await tester.pumpAndSettle();
      expect(importato, 1);
      expect(tester.takeException(), isNull);
    });
  }
}
