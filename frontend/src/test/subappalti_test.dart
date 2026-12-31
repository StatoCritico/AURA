import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/contabilita/certificati_finestra.dart';
import 'package:atti_pa/ui/contratti/subappalti.dart';
import 'package:atti_pa/ui/contratti/subappalti_documenti.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

http.Response _json(Object? corpo) => http.Response.bytes(utf8.encode(jsonEncode(corpo)), 200, headers: {'content-type': 'application/json'});

final _colonne = {
  'colonne': [
    {'campo': 'id', 'etichetta': 'ID', 'tipo': 'intero', 'sola_lettura': true},
    {'campo': 'impresa', 'etichetta': 'Impresa', 'tipo': 'testo', 'sola_lettura': false},
  ],
};

http.Response _server(http.Request r) {
  final p = r.url.path;
  if (p.endsWith('/patrimonio/tabelle')) return _json({for (final t in ['subappalti', 'subappalti_documenti', 'subappalti_tipi_documento']) t: _colonne});
  if (p.endsWith('/voci')) return _json({'voci': <Object>[]});
  if (p.endsWith('/subappalti/istanze')) {
    return _json({'messaggio': 'Da istruire: 1', 'colonne': [{'campo': 'scadenza', 'etichetta': 'Rispondere entro', 'tipo': 'data'}, {'campo': 'impresa', 'etichetta': 'Impresa', 'tipo': 'testo'}],
      'righe': [{'id': 5, 'tabella': 'subappalti', 'scadenza': '2026-05-19', 'giorni': 3, 'impresa': 'Alfa Prova'}]});
  }
  if (p.endsWith('/subappalti/5/documenti')) {
    return _json({'impresa': 'Alfa Prova', 'contratto': '26L99 – Tetto', 'termine': {'scadenza': '2026-05-19', 'rimasti': 3, 'nota': '15 giorni (c. 16)'},
      'documenti': [{'tipo_id': 2, 'nome': 'Contratto di subappalto', 'momento': 'Autorizzazione', 'obbligatorio': true, 'ricevuto_il': null}],
      'lettere': [{'codice': 'SUBAPPALTI_DINIEGO', 'titolo': 'Diniego motivato', 'installato': false}]});
  }
  if (RegExp(r'/patrimonio/subappalti/\d+$').hasMatch(p)) {
    return _json({'riga': {'id': 5, 'impresa': 'Alfa Prova'}, 'etichetta': 'Alfa Prova', 'etichette': <String, Object>{}, 'collegati': <String, Object>{}});
  }
  if (p.contains('/api/v1/subappalti/')) return _json({'messaggio': 'Niente', 'colonne': <Object>[], 'righe': <Object>[]});
  return _json({'righe': <Object>[], 'totale': 0, 'etichette': <String, Object>{}});
}

void main() {
  testWidgets('dalle istanze alla scheda e ai documenti da spuntare', (tester) async {
    tester.view.physicalSize = const Size(2400, 1200);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final richieste = <String>[];
    await tester.pumpWidget(Provider<ApiClient>.value(
      value: ApiClient('http://prova', client: MockClient((r) async {
        richieste.add('${r.method} ${r.url.path} ${r.body}'.trim());
        return _server(r);
      })),
      child: const MaterialApp(home: Scaffold(body: SubappaltiPagina())),
    ));
    await tester.pumpAndSettle();
    for (final (scheda, atteso) in [('Somme', 'Nessun subappalto autorizzato.'), ('Controlli', 'Nessuna segnalazione.'), ('Istanze', 'Alfa Prova')]) {
      await tester.tap(find.text(scheda).first);
      await tester.pumpAndSettle();
      expect(find.text(atteso), findsOneWidget);
    }
    await tester.tap(find.text('Alfa Prova'));
    await tester.pumpAndSettle();
    await tester.tap(find.byType(PulsanteDocumentiSubappalto));
    await tester.pumpAndSettle();
    expect(find.textContaining('Risposta entro il 19/05/2026 (3 giorni)'), findsOneWidget);
    await tester.tap(find.text('Contratto di subappalto'));
    await tester.pumpAndSettle();
    expect(richieste.where((r) => r.startsWith('PUT /api/v1/subappalti/5/documenti')).single, contains('"tipo_id":2'));
    expect(tester.widget<OutlinedButton>(find.ancestor(of: find.text('Diniego motivato'), matching: find.byWidgetPredicate((w) => w is OutlinedButton))).onPressed, isNull);
  });

  testWidgets('certificato di pagamento: i subappaltatori si propongono, l\'importo resta da scrivere', (tester) async {
    tester.view.physicalSize = const Size(1600, 3000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    for (final permesso in [true, false]) {
      await tester.pumpWidget(MaterialApp(
        key: ValueKey(permesso),
        home: Scaffold(
          body: FinestraCertificato(
            contratto: 901,
            api: ApiClient('http://prova', client: MockClient((r) async => permesso
                ? _json({'imprese': [{'id': 5, 'nome': 'Alfa Prova', 'manca': ['DURC']}]})
                : http.Response('{"detail":"no"}', 403, headers: {'content-type': 'application/json'}))),
            elenco: const {'sal': <Object>[], 'certificati': <Object>[], 'proposta': {'numero': 1, 'scelte': <String, Object>{}}},
          ),
        ),
      ));
      await tester.pumpAndSettle();
      expect(find.widgetWithText(ActionChip, 'Alfa Prova'), permesso ? findsOneWidget : findsNothing);
      if (!permesso) continue;
      expect(find.widgetWithText(TextField, 'Alfa Prova'), findsNothing); // solo una proposta
      await tester.tap(find.widgetWithText(ActionChip, 'Alfa Prova'));
      await tester.pumpAndSettle();
      expect(find.widgetWithText(TextField, 'Alfa Prova'), findsOneWidget);
      expect(find.byType(ActionChip), findsNothing);
    }
  });
}
