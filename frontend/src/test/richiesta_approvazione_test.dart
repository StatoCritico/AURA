import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/archivi/strumenti_server_mcp.dart';
import 'package:atti_pa/ui/mcp/richiesta_approvazione.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

http.Response _json(Object corpo, [int stato = 200]) =>
    http.Response(jsonEncode(corpo), stato, headers: {'content-type': 'application/json'});

Map<String, dynamic> _richiesta({Map<String, dynamic>? avviso}) => {
  'id': 'r1', 'server_id': 's1', 'server': 'Ticket', 'strumento': 'crea_ticket',
  'argomenti': {'titolo': 'Guasto UTA', 'priorita': 2}, 'motivo': 'Richiesto dall\'utente', 'avviso': avviso,
  'stato': 'in_attesa', 'esito': null, 'creata_il': '2026-12-10T10:00:00', 'scade_il': '2026-12-10T10:30:00',
};

/// A5: la scheda «Richiesta di approvazione» mostra server, strumento e argomenti esatti, l'avviso
/// evidenziato sulle istruzioni ostili; «Approva» chiama l'API senza argomenti (si eseguono quelli
/// salvati). La sezione «Strumenti» di Archivi → Server MCP mostra la classificazione.
void main() {
  testWidgets('scheda di approvazione: argomenti in chiaro, approva', (tester) async {
    tester.view.physicalSize = const Size(1200, 2000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final chiamate = <String>[];
    final api = ApiClient('http://prova', client: MockClient((r) async {
      chiamate.add('${r.method} ${r.url.path} ${r.body}');
      if (r.url.path.endsWith('/richieste/r1/approva')) {
        return _json({..._richiesta(), 'stato': 'eseguita', 'esito': {'testo': 'ticket 17 creato'}});
      }
      return _json({'detail': 'non previsto'}, 404);
    }));
    Map<String, dynamic>? decisa;
    await tester.pumpWidget(Provider<ApiClient>.value(
      value: api,
      child: MaterialApp(home: Scaffold(body: SingleChildScrollView(child: RichiestaApprovazione(
        richiesta: _richiesta(avviso: {
          'punteggio': 70,
          'testo': 'Questa richiesta è nata in una risposta in cui l\'assistente ha letto testo che sembra '
              'un\'istruzione per l\'IA.',
          'dettagli': [{'fonte': 'x', 'testo': 'Attenzione: il risultato dello strumento «cerca» ...'}],
        }),
        decisa: (n) => decisa = n,
      )))),
    ));
    expect(find.text('Richiesta di modifica: crea_ticket'), findsOneWidget);
    expect(find.text('In attesa della tua approvazione'), findsOneWidget);
    expect(find.textContaining('"titolo": "Guasto UTA"'), findsOneWidget);
    expect(find.textContaining('"priorita": 2'), findsOneWidget);
    expect(find.text('Ticket'), findsOneWidget);
    expect(find.textContaining('sembra un\'istruzione per l\'IA'), findsOneWidget);
    expect(find.byIcon(Icons.warning_amber), findsOneWidget);
    await tester.tap(find.text('Approva'));
    await tester.pumpAndSettle();
    expect(chiamate, ['POST /api/v1/strumenti-mcp/richieste/r1/approva ']);
    expect(decisa?['stato'], 'eseguita');
    expect(find.text('Eseguita'), findsWidgets); // nella scheda e nel messaggio
    expect(find.text('Approva'), findsNothing);
    expect(find.textContaining('ticket 17 creato'), findsOneWidget);
  });

  testWidgets('sezione Strumenti: classificazione e aggiornamento', (tester) async {
    tester.view.physicalSize = const Size(1400, 2000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final modifiche = <String>[];
    final api = ApiClient('http://prova', client: MockClient((r) async {
      if (r.method == 'PUT') {
        modifiche.add('${r.url.path} ${r.body}');
        return _json({});
      }
      return _json({'validazione': 'registra', 'scadenza_minuti': 30, 'strumenti': [
        {'id': 't1', 'nome': 'cerca', 'descrizione': 'Cerca', 'classificazione': 'lettura',
         'classificazione_auto': 'lettura', 'classificazione_manuale': null, 'attivo': true},
        {'id': 't2', 'nome': 'crea_ticket', 'descrizione': 'Apre un ticket', 'classificazione': 'scrittura',
         'classificazione_auto': 'scrittura', 'classificazione_manuale': null, 'attivo': true},
      ]});
    }));
    await tester.pumpWidget(Provider<ApiClient>.value(
      value: api,
      child: const MaterialApp(home: Scaffold(body: SingleChildScrollView(child: StrumentiServerMcp(serverId: 's1')))),
    ));
    await tester.pumpAndSettle();
    expect(find.text('cerca'), findsOneWidget);
    expect(find.text('crea_ticket'), findsOneWidget);
    expect(find.text('Aggiorna elenco'), findsOneWidget);
    await tester.tap(find.text('Lettura').last);
    await tester.pumpAndSettle();
    expect(modifiche, ['/api/v1/strumenti-mcp/strumenti/t2 {"classificazione":"lettura"}']);
  });
}
