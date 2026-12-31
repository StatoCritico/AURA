import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/stato/auth_state.dart';
import 'package:atti_pa/ui/home_shell.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// Avviso all'apertura di AURA: i cantieri del RUP con la fine lavori prevista passata (30/12/2026).
void main() {
  const percorso = '/api/v1/patrimonio/cantieri';
  const cantieri = [
    {'oggetto': 'sede', 'tabella': 'sedi', 'id': 7, 'sede_id': 7, 'etichetta': '1ABC – Nuovo ospedale', 'fine_lavori_prevista': '2026-03-01', 'giorni': 1,
      'modifica': true, 'motivo': 'Sei il RUP: 26L01', 'arretrati': <String>[]},
    {'oggetto': 'padiglione', 'tabella': 'padiglioni', 'id': 9, 'sede_id': 8, 'etichetta': '12ABC001 – Corpo B', 'fine_lavori_prevista': '2026-01-27',
      'giorni': 33, 'modifica': false, 'motivo': 'Nessun contratto di lavori collegato dice chi è il RUP', 'arretrati': ['2026-01-30', '2026-02-26']},
  ]; // fmt: skip

  Future<List<String>> monta(WidgetTester tester, Object elenco) async {
    tester.view.physicalSize = const Size(1400, 900);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final richieste = <String>[];
    final api = ApiClient('http://api.test', client: MockClient((r) async {
      richieste.add('${r.method} ${r.url.path} ${r.body}'.trim());
      final corpo = r.url.path == '$percorso/scadenze' ? {'cantieri': elenco} : r.method == 'GET' ? <Object>[] : <String, Object>{};
      return http.Response.bytes(utf8.encode(jsonEncode(corpo)), 200, headers: {'content-type': 'application/json'});
    }));
    final auth = AuthState(api)
      ..utente = Utente.daJson({
        'id': 'u1', 'username': 'prova', 'nome_completo': 'Utente di prova', 'ruoli': ['ADMIN'],
        'ente': {'codice': 'prova', 'nome': 'Ente di prova', 'moduli': ['redazione']},
      })
      ..stato = StatoAuth.autenticato;
    await tester.pumpWidget(MultiProvider(
      providers: [Provider<ApiClient>.value(value: api), ChangeNotifierProvider<AuthState>.value(value: auth)],
      child: MaterialApp(locale: const Locale('it'), supportedLocales: const [Locale('it')], localizationsDelegates: GlobalMaterialLocalizations.delegates,
          home: HomeShell(utente: auth.utente!)),
    ));
    await tester.pumpAndSettle();
    return richieste;
  }

  testWidgets('elenco, visto e data nuova', (tester) async {
    final richieste = await monta(tester, cantieri);
    expect(find.text('Fine lavori passata'), findsOneWidget);
    expect(find.text('Fine lavori prevista il 01/03/2026, passata da 1 giorno'), findsOneWidget);
    expect(find.text('Padiglione 12ABC001 – Corpo B'), findsOneWidget);
    expect(find.text('Nessun contratto di lavori collegato dice chi è il RUP'), findsOneWidget);
    expect(find.text('Avvisi non visti: 30/01/2026, 26/02/2026'), findsOneWidget);
    expect(richieste, contains('POST $percorso/visti {"cantieri":[{"oggetto":"sede","id":7},{"oggetto":"padiglione","id":9}]}'));
    expect(find.byKey(const Key('data-padiglione-9')), findsNothing); // senza il permesso di modifica
    await tester.tap(find.byKey(const Key('data-sede-7')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('OK'));
    await tester.pumpAndSettle();
    expect(richieste.where((x) => x.startsWith('PUT /api/v1/patrimonio/sedi/7 {"fine_lavori_prevista":"')), hasLength(1));
    expect(find.textContaining('Fine lavori spostata al'), findsOneWidget);
  });

  testWidgets('«Chiudi il cantiere» propone la procedura', (tester) async {
    await monta(tester, cantieri);
    await tester.tap(find.byKey(const Key('chiudi-sede-7')));
    await tester.pumpAndSettle();
    expect(find.text('Fine lavori passata'), findsNothing);
    expect(find.text('Chiudi il cantiere di una sede o di un padiglione'), findsOneWidget);
  });

  testWidgets('niente da dire: nessuna finestra e niente «visto»', (tester) async {
    final richieste = await monta(tester, const []);
    expect(find.text('Fine lavori passata'), findsNothing);
    expect(richieste.where((x) => x.contains('/visti')), isEmpty);
  });
}
