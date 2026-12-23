import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/stato/auth_state.dart';
import 'package:atti_pa/ui/home_shell.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// Avviso all'accesso dell'amministratore: gli Amministrativi senza la sigla per i contratti (23/12/2026).
void main() {
  const mancanti = '/api/v1/contratti/proposte/sigle/mancanti';

  Map<String, dynamic> utente(String ruolo) => {
        'id': 'u1', 'username': 'prova', 'nome_completo': 'Utente di prova', 'ruoli': [ruolo],
        'ente': {'codice': 'prova', 'nome': 'Ente di prova', 'moduli': ['redazione']},
      }; // fmt: skip

  Future<(List<String>, AuthState)> monta(WidgetTester tester, String ruolo, {bool accesso = true}) async {
    tester.view.physicalSize = const Size(1400, 900);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final richieste = <String>[];
    final api = ApiClient('http://api.test', client: MockClient((r) async {
      richieste.add('${r.method} ${r.url.path} ${r.body}'.trim());
      final corpo = r.url.path == mancanti
          ? {'utenti': [{'id': 'a1', 'username': 'amm.uno', 'nome_completo': 'Amministrativa di prova', 'email': 'a1@esempio.it'}]}
          : <Object>[];
      return http.Response(jsonEncode(corpo), 200, headers: {'content-type': 'application/json'});
    }));
    final auth = AuthState(api);
    if (accesso) {
      await auth.entra({'utente': utente(ruolo)});
    } else {
      auth
        ..utente = Utente.daJson(utente(ruolo))
        ..stato = StatoAuth.autenticato;
    }
    await tester.pumpWidget(MultiProvider(
      providers: [Provider<ApiClient>.value(value: api), ChangeNotifierProvider<AuthState>.value(value: auth)],
      child: MaterialApp(home: HomeShell(utente: auth.utente!)),
    ));
    await tester.pumpAndSettle();
    return (richieste, auth);
  }

  testWidgets('amministratore: elenco dopo l\'accesso e sigla assegnata subito', (tester) async {
    final (richieste, auth) = await monta(tester, 'ADMIN');
    expect(find.text('Amministrativi senza sigla'), findsOneWidget);
    expect(find.text('Amministrativa di prova'), findsOneWidget);
    await tester.tap(find.byKey(const Key('assegna-sigla-a1')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('sigla')), 'ap');
    await tester.tap(find.byKey(const Key('salva-sigla')));
    await tester.pumpAndSettle();
    expect(richieste, contains('PUT /api/v1/contratti/proposte/sigle/a1 {"sigla":"AP"}'));
    expect(find.text('Sigla: AP'), findsOneWidget);
    await tester.tap(find.byKey(const Key('chiudi-sigle')));
    await tester.pumpAndSettle();
    expect(find.text('Amministrativi senza sigla'), findsNothing);
    expect(auth.prendiAppenaEntrato(), isFalse); // una volta per accesso
  });

  testWidgets('chi non è amministratore e chi ricarica la pagina non vedono l\'avviso', (tester) async {
    var (richieste, _) = await monta(tester, 'REDATTORE');
    expect(richieste.where((x) => x.contains(mancanti)), isEmpty);
    await tester.pumpWidget(const SizedBox());
    (richieste, _) = await monta(tester, 'ADMIN', accesso: false);
    expect(richieste.where((x) => x.contains(mancanti)), isEmpty);
  });
}
