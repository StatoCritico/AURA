import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/mcp/chiavi_mcp.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

http.Response _json(Object corpo, [int stato = 200]) =>
    http.Response(jsonEncode(corpo), stato, headers: {'content-type': 'application/json'});

/// Chiavi per strumenti MCP: la chiave nuova si vede una volta sola, l'elenco mostra nome, inizio e
/// ultimo uso, la revoca chiede conferma; per le proprie chiavi compaiono gli strumenti permessi.
void main() {
  testWidgets('crea, mostra una volta e revoca una chiave', (tester) async {
    tester.view.physicalSize = const Size(1400, 2400);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final chiavi = <Map<String, dynamic>>[
      {'id': 'k1', 'nome': 'LibreChat', 'prefisso': 'aura_mcp_AbCdE', 'creata_il': '2026-12-01T10:00',
       'creata_da_admin': false, 'ultimo_uso': '2026-12-05T09:00', 'revocata_il': null, 'attiva': true},
    ];
    final eliminate = <String>[];
    final api = ApiClient('http://prova', client: MockClient((r) async {
      final p = r.url.path;
      if (p.endsWith('/mcp/chiavi') && r.method == 'GET') {
        return _json({'chiavi': chiavi, 'indirizzo': 'https://aura.example/api/v1/mcp', 'attivo': true});
      }
      if (p.endsWith('/mcp/chiavi') && r.method == 'POST') {
        final nome = (jsonDecode(r.body) as Map)['nome'];
        chiavi.insert(0, {'id': 'k2', 'nome': nome, 'prefisso': 'aura_mcp_ZzZzZ', 'creata_il': '2026-12-06T10:00',
                          'creata_da_admin': false, 'ultimo_uso': null, 'revocata_il': null, 'attiva': true});
        return _json({...chiavi.first, 'chiave': 'aura_mcp_ZzZzZsegreta'}, 201);
      }
      if (p.contains('/mcp/chiavi/') && r.method == 'DELETE') {
        eliminate.add(p.split('/').last);
        chiavi.firstWhere((k) => k['id'] == p.split('/').last)
          ..['attiva'] = false
          ..['revocata_il'] = '2026-12-06T11:00';
        return http.Response('', 204);
      }
      if (p.endsWith('/mcp/info')) {
        return _json({
          'attivo': true, 'indirizzo': 'https://aura.example/api/v1/mcp',
          'limite': {'chiamate': 300, 'minuti': 15},
          'strumenti': [
            {'nome': 'calcola_termine', 'titolo': 'Calcolo di un termine', 'descrizione': 'Scadenza', 'esterno': false},
            {'nome': 'eurlex_atto', 'titolo': 'EUR-Lex: atto per CELEX', 'descrizione': 'Metadati', 'esterno': true},
          ],
        });
      }
      return _json({'detail': 'non previsto'}, 404);
    }));
    await tester.pumpWidget(Provider<ApiClient>.value(
      value: api,
      child: MaterialApp(home: Builder(builder: (context) => Scaffold(body: Center(
        child: TextButton(onPressed: () => mostraChiaviMcp(context), child: const Text('apri')),
      )))),
    ));
    await tester.tap(find.text('apri'));
    await tester.pumpAndSettle();

    expect(find.text('Le tue chiavi per strumenti MCP'), findsOneWidget);
    expect(find.textContaining('LibreChat  ·  aura_mcp_AbCdE'), findsOneWidget);
    expect(find.textContaining('ultimo uso 05/12/2026'), findsOneWidget);
    expect(find.text('Strumenti che puoi usare (2)'), findsOneWidget);
    expect(find.textContaining('https://aura.example/api/v1/mcp'), findsOneWidget);

    await tester.enterText(find.widgetWithText(TextField, 'Nome della nuova chiave'), 'Claude');
    await tester.tap(find.text('Crea chiave'));
    await tester.pumpAndSettle();
    expect(find.text('aura_mcp_ZzZzZsegreta'), findsOneWidget);
    expect(find.text('Nuova chiave: copiala ora, non sarà più mostrata.'), findsOneWidget);
    expect(find.textContaining('Claude  ·  aura_mcp_ZzZzZ'), findsOneWidget);

    await tester.tap(find.byTooltip('Revoca la chiave').last);
    await tester.pumpAndSettle();
    await tester.tap(find.text('Conferma'));
    await tester.pumpAndSettle();
    expect(eliminate, ['k1']);
    expect(find.textContaining('revocata il 06/12/2026'), findsOneWidget);
  });
}
