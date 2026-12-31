// Atti → Linee guida: approvazione a mano, controllo di un documento con gli esiti e la copia Word.
import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/atti/linee_guida.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

http.Response _json(Object? corpo) => http.Response.bytes(utf8.encode(jsonEncode(corpo)), 200, headers: {'content-type': 'application/json'});

const _regola = {
  'id': 'r1', 'tema': 'Pagamento', 'posizione': '30 giorni', 'accettabile': '', 'inaccettabile': 'oltre 30', 'perche': '', 'frase': 'in 30 giorni', 'pagina': 4, 'trovata': true,
};

Map<String, Object?> _linea(String stato) => {
      'id': 'l1', 'titolo': 'Capitolati', 'stato': stato, 'regole': 1, 'versione': stato == 'approvata' ? 1 : 0, 'errore': null, 'avanzamento': null,
      'approvata_da': stato == 'approvata' ? 'Mario Prova' : null, 'approvata_il': stato == 'approvata' ? '2026-12-31T10:00:00' : null,
    };

Future<List<String>> _apri(WidgetTester tester, {Size misura = const Size(1600, 1200), String stato = 'bozza'}) async {
  tester.view.physicalSize = misura;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final richieste = <String>[];
  final conteggi = {'conforme': 0, 'accettabile': 0, 'non_conforme': 1, 'assente': 0, 'da_controllare': 0};
  final revisione = {'id': 'x1', 'documento': 'offerta.docx', 'linea_guida': 'Capitolati', 'versione': 1, 'stato': 'completata', 'errore': null, 'fatte': 1, 'regole': 1,
    'conteggi': conteggi, 'creata_il': '2026-12-31T10:00:00', 'word': true};
  await tester.pumpWidget(Provider<ApiClient>.value(
    value: ApiClient('http://prova', client: MockClient((r) async {
      richieste.add('${r.method} ${r.url.path} ${r.body}'.trim());
      final p = r.url.path;
      if (p.endsWith('/l1/approva')) return _json({..._linea('approvata'), 'regole': [_regola], 'versioni': [{'numero': 1, 'regole': 1, 'approvata_da': 'Mario Prova', 'approvata_il': '2026-12-31T10:00:00'}]});
      if (p.endsWith('/l1')) return _json({..._linea(stato), 'regole': [_regola], 'versioni': <Object>[]});
      if (p.endsWith('/revisioni')) return _json({'revisioni': [revisione]});
      if (p.contains('/revisioni/x1')) {
        return _json({...revisione, 'esiti': [{'regola': _regola, 'stato': 'fatta', 'esito': 'non_conforme', 'frase': 'in 60 giorni', 'pagina': null, 'motivo': '60 giorni invece di 30',
          'testo_proposto': 'in 30 giorni', 'scartata': p.contains('/esiti/'), 'nel_word': 'revisione'}]});
      }
      return _json({'linee': [_linea(stato)]});
    })),
    child: const MaterialApp(home: Scaffold(body: LineeGuidaPagina())),
  ));
  await tester.pumpAndSettle();
  return richieste;
}

void main() {
  testWidgets('una bozza si approva dopo la conferma; solo l\'approvata controlla i documenti', (tester) async {
    final richieste = await _apri(tester);
    expect(find.text('Controlla un documento'), findsNothing);
    await tester.tap(find.text('Apri').first);
    await tester.pumpAndSettle();
    expect(find.textContaining('Pag. 4: «in 30 giorni»'), findsOneWidget);
    await tester.tap(find.text('Approva'));
    await tester.pumpAndSettle();
    expect(richieste.any((r) => r.contains('/approva')), isFalse); // prima si conferma
    await tester.tap(find.text('Conferma'));
    await tester.pumpAndSettle();
    expect(richieste.last, 'POST /api/v1/linee-guida/l1/approva');
    expect(find.text('Versione 1, 1 regole'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('documento controllato: esito, testo proposto da scartare, Word', (tester) async {
    final richieste = await _apri(tester, stato: 'approvata');
    expect(find.text('Controlla un documento'), findsOneWidget);
    await tester.tap(find.text('Apri').last);
    await tester.pumpAndSettle();
    expect(find.text('Non conforme'), findsOneWidget);
    expect(find.text('Word con le revisioni'), findsOneWidget);
    await tester.tap(find.text('Scarta la proposta'));
    await tester.pumpAndSettle();
    expect(richieste.last, 'PUT /api/v1/linee-guida/revisioni/x1/esiti/r1 {"scartata":true}');
    expect(find.text('Rimetti la proposta'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('sul telefono non esce dallo schermo', (tester) async {
    await _apri(tester, misura: const Size(390, 800), stato: 'approvata');
    expect(tester.takeException(), isNull);
  });
}
