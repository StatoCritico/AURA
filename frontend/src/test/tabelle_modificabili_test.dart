import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/comune/tabella_scheda.dart';
import 'package:atti_pa/ui/contratti/tabelle_riferimento.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// Contratti → tabelle di riferimento modificabili in AURA (18/12/2026: «nocobase va lasciato fuori,
/// quindi le tabelle devono essere tutte modificabili in AURA»): «Nuova voce» ed «Elimina» nei tipi,
/// codici, classificazioni e tipi di ruolo; le categorie restano fisse.
void main() {
  final voci = <String, Object>{
    'tipi': {
      'voci': [
        {'id': 1, 'sigla': 'AQ', 'denominazione': 'Accordo quadro', 'macro': 'accordo_quadro', 'attivo': true},
        {'id': 3, 'sigla': 'AD', 'denominazione': 'Affidamento diretto', 'macro': 'affidamento', 'attivo': true},
      ],
      'sola_lettura': false,
    },
    'categorie': {
      'voci': [
        {'id': 'L', 'codice': 'L', 'nome': 'Lavori'},
      ],
      'sola_lettura': true,
    },
  };

  Future<List<http.Request>> apri(WidgetTester tester, String tabella, {bool solaLettura = false}) async {
    tester.view.physicalSize = const Size(2400, 1200);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final richieste = <http.Request>[];
    final api = ApiClient('', client: MockClient((r) async {
      richieste.add(r);
      final Object corpo = r.method == 'GET' ? voci[tabella]! : {'id': 9, 'sigla': 'PN', 'denominazione': 'Procedura'};
      return http.Response.bytes(utf8.encode(jsonEncode(corpo)), r.method == 'POST' ? 201 : 200,
          headers: {'content-type': 'application/json'});
    }));
    await tester.pumpWidget(Provider<ApiClient>.value(
      value: api,
      child: MaterialApp(
        home: Scaffold(body: TabellaRiferimento(tabella: tabella, titolo: 'Prova', solaLettura: solaLettura)),
      ),
    ));
    await tester.pumpAndSettle();
    return richieste;
  }

  testWidgets('tipi di contratto: colonne modificabili e «Nuova voce» con sigla e denominazione', (tester) async {
    final richieste = await apri(tester, 'tipi');
    expect(find.textContaining('Valori fissi del database', findRichText: true), findsNothing);
    final griglia = tester.widget<TabellaScheda>(find.byType(TabellaScheda));
    final modificabili = {for (final c in griglia.colonne) c.campo: c.modificabile};
    expect(modificabili, {'sigla': true, 'denominazione': true, 'macro': false, 'attivo': true, 'note': true});
    expect(griglia.onSalvaCampo, isNotNull);
    await tester.tap(find.text('Nuova voce'));
    await tester.pumpAndSettle();
    await tester.enterText(find.widgetWithText(TextField, 'Sigla *'), 'PN');
    await tester.enterText(find.widgetWithText(TextField, 'Denominazione *'), 'Procedura negoziata');
    await tester.tap(find.text('Crea'));
    await tester.pumpAndSettle();
    final post = richieste.firstWhere((r) => r.method == 'POST');
    expect(post.url.path, '/api/v1/contratti/tabelle/tipi');
    expect(jsonDecode(post.body), {'sigla': 'PN', 'denominazione': 'Procedura negoziata'});
  });

  testWidgets('categorie: valori fissi del database, senza pulsanti', (tester) async {
    await apri(tester, 'categorie');
    expect(find.textContaining('Valori fissi del database', findRichText: true), findsOneWidget);
    expect(find.text('Nuova voce'), findsNothing);
    expect(tester.widget<TabellaScheda>(find.byType(TabellaScheda)).onSalvaCampo, isNull);
  });

  testWidgets('«Mostra»: nessuna modifica', (tester) async {
    await apri(tester, 'tipi', solaLettura: true);
    final griglia = tester.widget<TabellaScheda>(find.byType(TabellaScheda));
    expect(griglia.onSalvaCampo, isNull);
    expect(griglia.colonne.every((c) => !c.modificabile), isTrue);
  });
}
