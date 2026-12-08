import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/stato/auth_state.dart';
import 'package:atti_pa/ui/admin/admin_page.dart';
import 'package:atti_pa/ui/comuni.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// In fondo ad Amministrazione i riconoscimenti ad atti-pa e a BetterCallClaude Italia, con i link.
void main() {
  testWidgets('Amministrazione: riconoscimenti ad atti-pa e a BetterCallClaude Italia', (tester) async {
    tester.view.physicalSize = const Size(2400, 1200);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final api = ApiClient(
      '',
      client: MockClient(
        (r) async => http.Response(
          jsonEncode({'detail': 'non disponibile nel test'}),
          503,
          headers: {'content-type': 'application/json'},
        ),
      ),
    );
    final utente = Utente.daJson({
      'id': 'u1',
      'username': 'admin',
      'nome_completo': 'Amministratore',
      'ruoli': ['ADMIN'],
      'ente': {'codice': 'prova', 'nome': 'Ente di prova', 'moduli': []},
    });
    final auth = AuthState(api)
      ..utente = utente
      ..stato = StatoAuth.autenticato;
    await tester.pumpWidget(
      MultiProvider(
        providers: [
          Provider<ApiClient>.value(value: api),
          ChangeNotifierProvider<AuthState>.value(value: auth),
        ],
        child: const MaterialApp(home: Scaffold(body: AdminPage())),
      ),
    );
    await tester.pump(const Duration(milliseconds: 500));
    expect(find.textContaining('atti-pa – Francesco Bertozzi'), findsOneWidget);
    expect(find.textContaining('BetterCallClaude Italia – Federico Cesconi'), findsOneWidget);
    expect(find.text('bettercallclaude.it'), findsOneWidget);
    expect(find.byTooltip(urlBetterCallClaude), findsOneWidget);
    expect(find.byTooltip(urlBetterCallClaudeGitHub), findsOneWidget);
    expect(find.byTooltip(urlAttiPa), findsOneWidget);
  });
}
