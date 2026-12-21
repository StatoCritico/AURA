import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/contratti/aggiungi_contratto.dart';
import 'package:atti_pa/ui/contratti/contratti_api.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

/// «Aggiungi contratto» (21/12/2026): niente affidamento diretto (nasce dal modulo RUP), accordo quadro per i
/// contratti applicativi, codice solo per utenze e global service, cartella creata con ?cartella=1.
void main() {
  final riferimenti = {
    'tipi': [
      {'id': 1, 'sigla': 'AQ', 'nome': 'Accordo quadro', 'macro': 'accordo_quadro'},
      {'id': 2, 'sigla': 'CA', 'nome': 'Contratto applicativo', 'macro': 'contratto_applicativo'},
      {'id': 3, 'sigla': 'AD', 'nome': 'Affidamento diretto', 'macro': 'affidamento'},
      {'id': 5, 'sigla': 'GS', 'nome': 'Global service', 'macro': 'global'},
    ],
    'categorie': [
      {'codice': 'S', 'nome': 'Servizi'},
      {'codice': 'L', 'nome': 'Lavori'},
      {'codice': 'U', 'nome': 'Utenze'},
    ],
    'rup': [
      {'id': 1, 'nome': 'Paolo Bianco', 'email': 'paolo.bianco@ausl.example.it', 'attivo': true},
    ],
    'max_oggetto_compatto': 25,
  };

  Future<(List<http.Request>, Future<Map<String, dynamic>?>)> apri(WidgetTester tester, {String? macro}) async {
    tester.view.physicalSize = const Size(1800, 1400);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final richieste = <http.Request>[];
    final client = MockClient((r) async {
      richieste.add(r);
      final Object corpo = switch (r.url.path) {
        '/api/v1/contratti/contratti' when r.method == 'POST' => {
            'id': 9, 'codice': 'AQ12', 'cartella': 'AQ12_AS_ManutenzioneVerde', 'avvisi': <Object>[]},
        '/api/v1/contratti/contratti' => {
            'contratti': [
              {'id': 7, 'codice': 'AQ11', 'titolo': 'Manutenzione impianti'},
            ],
          },
        _ => <String, Object>{},
      };
      return http.Response.bytes(utf8.encode(jsonEncode(corpo)), r.method == 'POST' ? 201 : 200,
          headers: {'content-type': 'application/json'});
    });
    late Future<Map<String, dynamic>?> esito;
    await tester.pumpWidget(MaterialApp(home: Scaffold(body: Builder(builder: (context) => TextButton(
          onPressed: () => esito = apriAggiungiContratto(context, ContrattiApi(ApiClient('', client: client)), riferimenti,
              macro: macro),
          child: const Text('apri'),
        ))))); // fmt: skip
    await tester.tap(find.text('apri'));
    await tester.pumpAndSettle();
    return (richieste, esito);
  }

  Future<void> scegli(WidgetTester tester, String chiave, String voce) async {
    await tester.tap(find.byKey(Key(chiave)));
    await tester.pumpAndSettle();
    await tester.tap(find.text(voce).last);
    await tester.pumpAndSettle();
  }

  testWidgets('accordo quadro con la cartella; l\'affidamento diretto non c\'è', (tester) async {
    final (richieste, esito) = await apri(tester, macro: 'accordo_quadro');
    // il tipo della sottovoce è già scelto; l'AD non si offre
    expect(find.text('AQ – Accordo quadro'), findsOneWidget);
    await tester.tap(find.byKey(const Key('nuovo-tipo')));
    await tester.pumpAndSettle();
    expect(find.text('AD – Affidamento diretto'), findsNothing);
    await tester.tap(find.text('AQ – Accordo quadro').last);
    await tester.pumpAndSettle();
    // senza categoria: messaggio, nessuna chiamata
    await tester.tap(find.byKey(const Key('nuovo-crea')));
    await tester.pumpAndSettle();
    expect(find.text('Scegli la categoria'), findsOneWidget);
    expect(richieste.where((r) => r.method == 'POST'), isEmpty);
    await scegli(tester, 'nuovo-categoria', 'S – Servizi');
    await tester.enterText(find.byKey(const Key('nuovo-sigla')), 'as');
    await tester.enterText(find.byKey(const Key('nuovo-esteso')), 'Manutenzione del verde delle sedi');
    await scegli(tester, 'nuovo-rup', 'Paolo Bianco');
    expect(find.byKey(const Key('nuovo-codice')), findsNothing);
    await tester.tap(find.byKey(const Key('nuovo-crea')));
    await tester.pumpAndSettle();
    final post = richieste.singleWhere((r) => r.method == 'POST');
    expect(post.url.query, 'cartella=1');
    expect(jsonDecode(post.body), {
      'anno': DateTime.now().year, 'categoria': 'S', 'tipo_contratto_id': 1, 'sigla_operatore': 'AS',
      'oggetto_esteso': 'Manutenzione del verde delle sedi', 'rup_email': 'paolo.bianco@ausl.example.it',
      'stato': 'istruttoria'}); // fmt: skip
    expect((await esito)?['codice'], 'AQ12');
  });

  testWidgets('contratto applicativo: serve l\'accordo quadro; utenze con il codice', (tester) async {
    final (richieste, _) = await apri(tester);
    await scegli(tester, 'nuovo-tipo', 'CA – Contratto applicativo');
    expect(find.byKey(const Key('nuovo-padre')), findsOneWidget);
    expect(richieste.any((r) => r.url.queryParameters['macro'] == 'accordo_quadro'), isTrue);
    await scegli(tester, 'nuovo-categoria', 'U – Utenze');
    expect(find.byKey(const Key('nuovo-codice')), findsOneWidget);
    await tester.enterText(find.byKey(const Key('nuovo-sigla')), 'AS');
    await tester.enterText(find.byKey(const Key('nuovo-esteso')), 'Fornitura di energia elettrica');
    await tester.tap(find.byKey(const Key('nuovo-crea')));
    await tester.pumpAndSettle();
    expect(find.text('Scegli l\'accordo quadro'), findsOneWidget);
    await scegli(tester, 'nuovo-padre', 'AQ11 – Manutenzione impianti');
    await tester.tap(find.byKey(const Key('nuovo-crea')));
    await tester.pumpAndSettle();
    expect(find.textContaining('Utenze: scrivi il codice'), findsOneWidget);
    // senza cartella: nessun ?cartella=1
    await tester.tap(find.byKey(const Key('nuovo-cartella')));
    await tester.enterText(find.byKey(const Key('nuovo-codice')), '27umt');
    await tester.tap(find.byKey(const Key('nuovo-crea')));
    await tester.pumpAndSettle();
    final post = richieste.singleWhere((r) => r.method == 'POST');
    expect(post.url.query, isEmpty);
    final corpo = jsonDecode(post.body) as Map<String, dynamic>;
    expect((corpo['padre_id'], corpo['codice'], corpo['categoria']), (7, '27UMT', 'U'));
  });
}
