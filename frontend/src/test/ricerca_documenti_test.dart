import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/assistente/assistente_page.dart';
import 'package:atti_pa/ui/comune/ricerca_documenti.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// A2 - ricerca nel testo dei documenti: casella «Cerca nei documenti» (scheda del contratto) con
/// copertura, risultati, altri documenti e anteprima; «Cerca anche in:» dell'assistente.

http.Response _json(Object corpo, [int stato = 200]) =>
    http.Response(jsonEncode(corpo), stato, headers: {'content-type': 'application/json; charset=utf-8'});

const _copertura = {
  'totale': 8, 'indicizzati': 5, 'in_attesa': 1, 'falliti': 0, 'ocr_incompleto': 2, 'troppo_grandi': 0,
  'esclusi': 0, 'parziali': 0, 'completa': false,
  'avviso': 'Zero risultati non provano che un testo manchi.',
};

Map<String, dynamic> _risultato(String id, String nome, int pagina) => {
      'id': id, 'nome': nome, 'origine': 'contratti', 'contratto_id': '1', 'fase': '09_Atto', 'pagina': pagina,
      'inizio': 20, 'fine': 38, 'estratto': '…Art. 5 - Penali: penale giornaliera pari…', 'evidenza': [18, 36],
    };

Future<void> _apri(WidgetTester tester, ApiClient api, Widget pagina) async {
  tester.view.physicalSize = const Size(1200, 900);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(Provider<ApiClient>.value(value: api, child: MaterialApp(home: Scaffold(body: pagina))));
  await tester.pumpAndSettle();
}

void main() {
  test('copertura in una riga', () {
    expect(descriviCopertura(_copertura), '5 documenti cercati su 8: 1 in attesa di lettura, 2 scansioni senza testo (OCR)');
    expect(descriviCopertura({'totale': 3, 'indicizzati': 3}), '3 documenti cercati su 3');
  });

  testWidgets('cerca nei documenti del contratto, altri risultati e anteprima della pagina', (tester) async {
    final richieste = <Uri>[];
    final api = ApiClient('http://api.test', client: MockClient((r) async {
      richieste.add(r.url);
      switch (r.url.path) {
        case '/api/v1/documenti/copertura':
          return _json(_copertura);
        case '/api/v1/documenti/cerca':
          final offset = int.parse(r.url.queryParameters['offset'] ?? '0');
          return _json({
            'risultati': [offset == 0 ? _risultato('a', 'Determina.pdf', 2) : _risultato('b', 'Contratto.pdf', 1)],
            'prossimo': offset == 0 ? 10 : null,
            'copertura': _copertura,
          });
        case '/api/v1/documenti/a/testo':
          final pagina = int.parse(r.url.queryParameters['pagina'] ?? '1');
          return _json({'id': 'a', 'nome': 'Determina.pdf', 'pagina': pagina, 'pagine': 3, 'inizio': 0,
                        'testo': 'Pagina $pagina: Art. 5 - Penali: penale giornaliera pari all\'1 per mille'});
      }
      return _json({}, 404);
    }));
    await _apri(tester, api, const CercaNeiDocumenti(contrattoId: 1));
    expect(find.textContaining('5 documenti cercati su 8'), findsOneWidget);

    await tester.enterText(find.byType(TextField), 'penale giornaliera');
    await tester.tap(find.text('Cerca'));
    await tester.pumpAndSettle();
    final cerca = richieste.lastWhere((u) => u.path.endsWith('/cerca'));
    expect(cerca.queryParameters['contratto_id'], '1');
    expect(cerca.queryParameters['testo'], 'penale giornaliera');
    expect(find.text('Determina.pdf'), findsOneWidget);
    expect(find.text('09_Atto · pag. 2'), findsOneWidget);

    await tester.tap(find.text('Altri documenti'));
    await tester.pumpAndSettle();
    expect(find.text('Contratto.pdf'), findsOneWidget);
    expect(find.text('Altri documenti'), findsNothing);

    await tester.tap(find.text('Determina.pdf'));
    await tester.pumpAndSettle();
    expect(find.text('Pagina 2 di 3'), findsOneWidget);
    await tester.tap(find.byTooltip('Pagina successiva'));
    await tester.pumpAndSettle();
    expect(find.text('Pagina 3 di 3'), findsOneWidget);
    expect(richieste.last.queryParameters['pagina'], '3');
  });

  testWidgets('nessun risultato: lo dice con l\'avviso sulla copertura', (tester) async {
    final api = ApiClient('http://api.test', client: MockClient((r) async => r.url.path.endsWith('/cerca')
        ? _json({'risultati': [], 'prossimo': null, 'copertura': _copertura})
        : _json(_copertura)));
    await _apri(tester, api, const CercaNeiDocumenti(contrattoId: 1));
    await tester.enterText(find.byType(TextField), 'clausola inesistente');
    await tester.tap(find.text('Cerca'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Nessun documento contiene «clausola inesistente». Zero risultati non provano'),
        findsOneWidget);
  });

  testWidgets('assistente: «Cerca anche in:» un contratto, ambito inviato e copertura sotto la risposta',
      (tester) async {
    final corpi = <Map<String, dynamic>>[];
    final api = ApiClient('http://api.test', client: MockClient((r) async {
      switch (r.url.path) {
        case '/api/v1/assistente':
          return _json({'llm_esterno': false});
        case '/api/v1/documenti/contratti':
          return _json([{'id': '1', 'etichetta': '25L07 - Caldaia Riccione', 'documenti': 8}]);
        case '/api/v1/assistente/messaggi':
          corpi.add(jsonDecode(r.body) as Map<String, dynamic>);
          return _json({
            'testo': 'La penale è dell\'1 per mille [Determina.pdf, pag. 2].',
            'fonti': [{'documento': 'Determina.pdf', 'parte': 2, 'pagina': 2, 'id': 'a', 'origine': 'archivio'}],
            'copertura': _copertura,
          });
      }
      return _json({}, 404);
    }));
    final c = ConversazioneAssistente();
    tester.view.physicalSize = const Size(1200, 900);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(Provider<ApiClient>.value(value: api, child: MaterialApp(home: AssistentePage(conversazione: c))));
    await tester.pumpAndSettle();

    expect(find.text('Cerca anche in:'), findsOneWidget);
    await tester.tap(find.text('nessuno'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('un contratto…').last);
    await tester.pumpAndSettle();
    await tester.tap(find.text('25L07 - Caldaia Riccione'));
    await tester.pumpAndSettle();
    expect(c.ambitoRicerca, {'contratto_id': '1'});

    await tester.enterText(find.byType(TextField), 'Quali penali?');
    await tester.tap(find.byIcon(Icons.send));
    await tester.pumpAndSettle();
    expect(corpi.last['ambito_ricerca'], {'contratto_id': '1'});
    expect(find.textContaining('Passaggi consultati: Determina.pdf (pag. 2)'), findsOneWidget);
    expect(find.textContaining('Ricerca nell\'archivio: 5 documenti cercati su 8'), findsOneWidget);

    await tester.tap(find.text('25L07 - Caldaia Riccione'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('nessuno').last);
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField), 'Altro');
    await tester.tap(find.byIcon(Icons.send));
    await tester.pumpAndSettle();
    expect(corpi.last.containsKey('ambito_ricerca'), isFalse);
  });
}
