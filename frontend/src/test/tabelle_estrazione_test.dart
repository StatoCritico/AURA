// Atti → Tabelle: elenco, tabella con celle da controllare, finestra della cella con l'estratto, correzione.
import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/atti/tabelle_estrazione.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

http.Response _json(Object? corpo) => http.Response.bytes(utf8.encode(jsonEncode(corpo)), 200, headers: {'content-type': 'application/json'});

Map<String, Object?> _cella(String id, String esito, Object? valore, {String? motivo}) => {
      'id': id, 'stato': 'fatta', 'esito': esito, 'valore': valore, 'frase': 'frase', 'pagina': 2, 'motivo': motivo, 'corretta': false, 'valore_corretto': null, 'controllata': false,
    };

final _tabella = {
  'id': 't1', 'titolo': 'Polizze', 'stato': 'completata',
  'colonne': [
    {'id': 'a', 'titolo': 'Garante', 'domanda': 'Chi?', 'tipo': 'testo', 'opzioni': <String>[]},
    {'id': 'b', 'titolo': 'Importo', 'domanda': 'Quanto?', 'tipo': 'importo', 'opzioni': <String>[]},
  ],
  'righe': [
    {'id': 'r1', 'nome': 'polizza.pdf', 'stato': 'letto', 'errore': null, 'celle': {'a': _cella('c1', 'verificata', 'Compagnia Esempio'), 'b': _cella('c2', 'da_controllare', '15000.00', motivo: 'Frase non trovata')}},
    {'id': 'r2', 'nome': 'altra.pdf', 'stato': 'letto', 'errore': null, 'celle': {'a': _cella('c3', 'verificata', 'Banca Prova'), 'b': _cella('c4', 'vuota', null)}},
  ],
  'conteggi': {'totale': 4, 'fatte': 4, 'in_lavorazione': 0, 'errori': 0, 'da_fare': 0, 'da_controllare': 1},
  'registri': [{'codice': 'garanzie', 'titolo': 'Garanzie e polizze'}],
};

Future<List<String>> _apri(WidgetTester tester, {Size misura = const Size(1600, 1000)}) async {
  tester.view.physicalSize = misura;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final richieste = <String>[];
  await tester.pumpWidget(Provider<ApiClient>.value(
    value: ApiClient('http://prova', client: MockClient((r) async {
      richieste.add('${r.method} ${r.url.path} ${r.body}'.trim());
      final p = r.url.path;
      if (p.endsWith('/celle/c2')) {
        return _json({..._cella('c2', 'da_controllare', '15000.00', motivo: 'Frase non trovata'), 'documento': 'polizza.pdf',
          'colonna': {'titolo': 'Importo', 'domanda': 'Quanto?', 'tipo': 'importo', 'opzioni': <String>[]},
          'estratto': {'prima': 'La somma ', 'frase': 'è di 15.000,00', 'dopo': ' euro'}});
      }
      if (p.endsWith('/t1')) return _json(_tabella);
      return _json({'tabelle': [{'id': 't1', 'titolo': 'Polizze', 'stato': 'completata', 'documenti': 2, 'colonne': 2, 'celle': 4, 'fatte': 4, 'da_controllare': 1, 'creata_il': '2026-12-31T10:00:00'}]});
    })),
    child: const MaterialApp(home: Scaffold(body: TabelleEstrazionePagina())),
  ));
  await tester.pumpAndSettle();
  return richieste;
}

void main() {
  testWidgets('tabella, filtro delle celle incerte, cella con l\'estratto e correzione', (tester) async {
    final richieste = await _apri(tester);
    expect(find.text('4 su 4'), findsOneWidget);
    await tester.tap(find.text('Apri'));
    await tester.pumpAndSettle();
    expect(find.text('Compagnia Esempio'), findsOneWidget);
    expect(find.text('15.000 €'), findsOneWidget);
    expect(find.text('Per Garanzie e polizze'), findsOneWidget);
    await tester.tap(find.text('1 da controllare'));
    await tester.pumpAndSettle();
    expect(find.text('altra.pdf'), findsNothing);
    await tester.tap(find.text('15.000 €'));
    await tester.pumpAndSettle();
    expect(find.text('Pagina 2'), findsOneWidget);
    expect(find.textContaining('è di 15.000,00', findRichText: true), findsWidgets);
    await tester.enterText(find.byType(TextField), '16.000,00');
    await tester.tap(find.text('Correggi'));
    await tester.pumpAndSettle();
    expect(richieste.where((r) => r.startsWith('PUT')).single, 'PUT /api/v1/tabelle-estrazione/t1/celle/c2 {"valore":"16.000,00"}');
    expect(tester.takeException(), isNull);
  });

  testWidgets('sul telefono non esce dallo schermo', (tester) async {
    await _apri(tester, misura: const Size(390, 800));
    await tester.ensureVisible(find.text('Apri'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Apri'));
    await tester.pumpAndSettle();
    expect(find.text('Domande'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}
