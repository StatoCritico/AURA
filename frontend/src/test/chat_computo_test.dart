import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/contabilita/bozza.dart';
import 'package:atti_pa/ui/contabilita/chat_computo.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// La scheda con cui l'utente conferma una modifica di un computo proposta dalla Chat AI.
typedef Dati = Map<String, dynamic>;

Dati _modifica([Dati altro = const {}]) => {
      'azione': 'cambia_misura', 'titolo': 'Cambia una misura', 'computo': 'Ambulatori', 'voce': 1, 'codice': 'A05.001', 'descrizione': 'Intonaco', 'um': 'mq', 'prezzo': '10', //
      'categoria': 'Finiture', 'misura_prima': '5 × 3', 'misura_dopo': '6', 'quantita_prima': '15.00', 'quantita_dopo': '6.00', 'importo_prima': '150.00', 'importo_dopo': '60.00', //
      'totale_prima': '1150.00', 'totale_dopo': '1060.00', 'in_copia': true, 'avvisi': [], 'proposta': {'bozza_id': 'b1'}, 'firma': 'f', ...altro, //
    };

Future<(List<http.Request>, List<String>)> _apri(WidgetTester tester, Dati m, {int stato = 200, bool attiva = true}) async {
  tester.view.physicalSize = const Size(360, 780);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final richieste = <http.Request>[], frasi = <String>[];
  final api = ApiClient('http://x', client: MockClient((r) async {
    richieste.add(r);
    final corpo = stato != 200
        ? {'detail': 'La proposta è scaduta'}
        : r.method == 'POST'
            ? {'id': 'c1', 'codice': 'b-c1c1c1c1', 'titolo': 'Ambulatori (copia Chat AI)', 'versione': 1, 'totale': '1060.00'}
            : {'id': 'c1', 'titolo': 'Ambulatori (copia Chat AI)', 'prezzario_id': 'p', 'versione': 1, 'totale': '1060.00', 'voci': [], 'importi': [], 'avvisi': []};
    return http.Response(jsonEncode(corpo), stato, headers: {'content-type': 'application/json; charset=utf-8'});
  }));
  await tester.pumpWidget(Provider<ApiClient>.value(
    value: api,
    child: MaterialApp(home: Scaffold(body: SingleChildScrollView(child: SchedaModificaComputo(api: api, modifica: m, fatta: frasi.add, attiva: attiva)))),
  ));
  return (richieste, frasi);
}

void main() {
  final conferma = find.byKey(const ValueKey('modifica-conferma'));

  testWidgets('prima e dopo, conferma e apertura della copia', (tester) async {
    final m = _modifica();
    final (r, frasi) = await _apri(tester, m);
    expect(find.text('Misura: 5 × 3 → 6'), findsOneWidget);
    expect(find.text('Quantità: 15,00 → 6,00 mq'), findsOneWidget);
    expect(find.text('Totale del computo: 1.150,00 → 1.060,00 €'), findsOneWidget);
    expect(r, isEmpty); // niente prima della conferma
    await tester.tap(conferma);
    await tester.pumpAndSettle();
    expect(jsonDecode(r.single.body), {'proposta': {'bozza_id': 'b1'}, 'firma': 'f'});
    expect(frasi.single, contains('b-c1c1c1c1'));
    expect(conferma, findsNothing);
    await tester.tap(find.byKey(const ValueKey('modifica-apri')));
    await tester.pumpAndSettle();
    expect(find.byType(FinestraBozza), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('annulla, errore e sola consultazione', (tester) async {
    var (r, frasi) = await _apri(tester, _modifica({'avvisi': ['Istruzioni sospette']}));
    expect(find.text('Istruzioni sospette'), findsOneWidget);
    await tester.tap(find.text('Annulla'));
    await tester.pumpAndSettle();
    expect((r.length, find.textContaining('nulla è cambiato').evaluate().length), (0, 1));
    await tester.pumpWidget(const SizedBox());
    (r, frasi) = await _apri(tester, _modifica(), stato: 409);
    await tester.tap(conferma);
    await tester.pumpAndSettle();
    expect(frasi, isEmpty);
    expect(find.textContaining('scaduta'), findsOneWidget);
    expect(conferma, findsOneWidget);
    await tester.pumpWidget(const SizedBox());
    await _apri(tester, _modifica(), attiva: false);
    expect(tester.widget<FilledButton>(conferma).onPressed, isNull);
  });
}
