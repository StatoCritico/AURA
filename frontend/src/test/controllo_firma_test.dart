// Controllo prima della firma: esito con la nota, rilievi in ordine, ignorare chiede il motivo, correzioni solo dopo la conferma.
import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/atti/controllo_firma.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

http.Response _json(Object? corpo) => http.Response.bytes(utf8.encode(jsonEncode(corpo)), 200, headers: {'content-type': 'application/json'});

Map<String, Object?> _rilievo(String id, String gravita, String titolo, {String decisione = 'aperto', String? da, String? a}) => {
      'id': id, 'controllo': 'codici', 'gravita': gravita, 'titolo': titolo, 'dettaglio': 'dettaglio', 'frase': 'x', 'inizio': 1, 'fine': 2, 'pagina': null, 'atteso': a,
      'da': da, 'a': a, 'decisione': decisione, 'motivo': null, 'applicato': false,
    };

void main() {
  testWidgets('esito, decisioni e correzioni', (tester) async {
    tester.view.physicalSize = const Size(1200, 1600);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final richieste = <String>[];
    var accettato = false, cambiato = 0;
    Map<String, Object?> controllo() => {
          'id': 'k1', 'stato': 'completato', 'passo': 4, 'passi': 4, 'esito': 'non_firmare', 'esito_testo': 'Non firmare prima di aver risolto', 'nota': 'Non è un giudizio.',
          'atto_cambiato': false, 'non_fatti': ['Norme citate'], 'da_applicare': accettato ? 1 : 0, 'errore': null,
          'gravita': {'bloccante': 'Da risolvere prima della firma', 'da_valutare': 'Da valutare'},
          'controlli': [{'codice': 'norme', 'titolo': 'Norme citate', 'stato': 'non_fatto', 'nota': 'Normattiva non risponde'}],
          'rilievi': [
            _rilievo('a', 'bloccante', 'CIG diverso', da: 'A1', a: 'A2', decisione: accettato ? 'accettato' : 'aperto'),
            _rilievo('b', 'da_valutare', 'Dato personale'),
          ],
        };
    await tester.pumpWidget(Provider<ApiClient>.value(
      value: ApiClient('http://prova', client: MockClient((r) async {
        richieste.add('${r.method} ${r.url.path} ${r.body}'.trim());
        if (r.method == 'PUT') accettato = r.body.contains('accettato');
        if (r.url.path.endsWith('/applica')) return _json({'applicato': r.body.contains('true'), 'cambi': [{'dove': 'CIG', 'prima': 'A1', 'dopo': 'A2'}], 'a_mano': <Object>[]});
        if (r.url.path.endsWith('/controllo-firma')) return _json({'controlli': [controllo()]});
        return _json(controllo());
      })),
      child: MaterialApp(home: Scaffold(body: ControlloFirmaVista(bozzaId: 'b1', suCambiato: () => cambiato++))),
    ));
    await tester.pumpAndSettle();
    expect(find.text('Non firmare prima di aver risolto'), findsOneWidget);
    expect(find.text('Non è un giudizio.'), findsOneWidget);
    expect(find.text('Controlli non fatti: Norme citate'), findsOneWidget);
    expect(tester.getTopLeft(find.text('CIG diverso')).dy, lessThan(tester.getTopLeft(find.text('Dato personale')).dy));

    await tester.tap(find.text('Ignora').last);
    await tester.pumpAndSettle();
    await tester.enterText(find.widgetWithText(TextField, 'Perché si può ignorare'), 'Dato già pubblico');
    await tester.tap(find.text('OK'));
    await tester.pumpAndSettle();
    expect(richieste.last, 'PUT /api/v1/controllo-firma/k1/rilievi/b {"decisione":"ignorato","motivo":"Dato già pubblico"}');

    await tester.tap(find.text('Accetta').first);
    await tester.pumpAndSettle();
    await tester.tap(find.text('OK'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Correggi l\'atto (1)'));
    await tester.pumpAndSettle();
    expect(find.text('CIG: «A1» diventa «A2»'), findsOneWidget);
    expect(richieste.last, 'POST /api/v1/controllo-firma/k1/applica {}'); // finora solo l'anteprima
    await tester.tap(find.text('Applica'));
    await tester.pumpAndSettle();
    expect(richieste, contains('POST /api/v1/controllo-firma/k1/applica {"conferma":true}'));
    expect(cambiato, 1);
    expect(tester.takeException(), isNull);
  });
}
