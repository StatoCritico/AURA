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

/// In fondo ad Amministrazione i riconoscimenti ad atti-pa, a BetterCallClaude Italia, a MikeOSS, a visura-api
/// a SearXNG e a That Open (libreria BIM), con i link.
void main() {
  Future<void> apri(WidgetTester tester, Size schermo) async {
    tester.view.physicalSize = schermo;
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
  }

  testWidgets('Amministrazione: riconoscimenti ad atti-pa, BetterCallClaude Italia, MikeOSS, visura-api, SearXNG e That Open', (tester) async {
    await apri(tester, const Size(2400, 1200));
    expect(find.textContaining('atti-pa – Francesco Bertozzi'), findsOneWidget);
    expect(find.textContaining('BetterCallClaude Italia – Federico Cesconi'), findsOneWidget);
    expect(find.text('bettercallclaude.it'), findsOneWidget);
    expect(find.byTooltip(urlBetterCallClaude), findsOneWidget);
    expect(find.byTooltip(urlBetterCallClaudeGitHub), findsOneWidget);
    expect(find.byTooltip(urlAttiPa), findsOneWidget);
    expect(find.textContaining('MikeOSS – open-legal-products'), findsOneWidget);
    expect(find.byTooltip(urlMikeOss), findsOneWidget);
    expect(find.byTooltip(urlMikeOssGitHub), findsOneWidget);
    expect(find.textContaining('Visura API – zornade'), findsOneWidget);
    expect(find.byTooltip(urlVisuraApi), findsOneWidget);
    expect(find.textContaining('SearXNG'), findsOneWidget);
    expect(find.textContaining('istat_mcp_server – Vincenzo Patruno'), findsOneWidget);
    expect(find.byTooltip(urlSearxng), findsOneWidget);
    expect(find.textContaining('That Open Engine e Fragments – That Open Company» (MIT)'), findsOneWidget);
    expect(find.textContaining('MPL-2.0'), findsOneWidget);
    for (final u in [urlThatOpen, urlThatOpenGitHub, urlWebIfc]) {
      expect(find.byTooltip(u), findsOneWidget);
    }
  });

  testWidgets('Amministrazione sul telefono: atti-pa per esteso, gli altri riconoscimenti in una riga', (tester) async {
    await apri(tester, const Size(390, 844));
    expect(find.textContaining('atti-pa – Francesco Bertozzi'), findsOneWidget);
    expect(find.byType(CreditiTerziCompatti), findsOneWidget);
    expect(find.text('MikeOSS'), findsOneWidget);
    expect(find.byTooltip(urlMikeOssGitHub), findsOneWidget);
    expect(find.text('Visura API – zornade'), findsOneWidget);
    expect(find.byTooltip(urlVisuraApi), findsOneWidget);
    expect(find.byTooltip(urlSearxng), findsOneWidget);
    expect(find.byTooltip(urlBetterCallClaudeGitHub), findsOneWidget);
    expect(find.text('That Open'), findsOneWidget);
    expect(find.byTooltip(urlThatOpenGitHub), findsOneWidget);
    expect(find.byTooltip(urlWebIfc), findsOneWidget);
  });
}
