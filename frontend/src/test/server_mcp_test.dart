import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/archivi/server_mcp.dart';
import 'package:atti_pa/ui/comuni.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// Archivi → Server MCP: una sottoscheda per server; la chiave si invia solo se scritta e non si
/// rilegge; la prova mostra gli strumenti. In fondo, il riconoscimento ad atti-pa.
void main() {
  testWidgets('server MCP: sottoschede, chiave e prova della connessione', (tester) async {
    tester.view.physicalSize = const Size(1400, 1400);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final server = [
      {'id': 'n', 'codice': 'normattiva', 'nome': 'Normattiva (normattiva-mcp)', 'url': 'http://mcp-normattiva-adellorto:8000/mcp',
       'licenza': 'MIT', 'sorgente': 'https://github.com/adellorto/normattiva-mcp', 'attivo': false, 'chiave_impostata': false,
       'strumenti': []},
      {'id': 'z', 'codice': 'zornade', 'nome': 'Dati catastali (Zornade)', 'url': 'https://mcp.zornade.com/mcp',
       'intestazione': 'x-api-key', 'licenza': 'MIT', 'attivo': false, 'chiave_impostata': false, 'strumenti': []},
      {'id': 's', 'codice': 'specialistica', 'nome': 'Assistente specialistico', 'url': 'http://mcp-specialistica:8000/mcp',
       'intestazione': 'Authorization', 'licenza': 'AGPL-3.0', 'attivo': true, 'esterno': false, 'chiave_impostata': false,
       'strumenti': []},
    ];
    final inviati = <Map<String, dynamic>>[];
    final client = MockClient((r) async {
      Object? corpo = {'server': server};
      if (r.method == 'PUT' && r.url.path == '/api/v1/archivi/mcp/z') {
        final d = jsonDecode(r.body) as Map<String, dynamic>;
        inviati.add(d);
        if (d['chiave'] != null) server[1]['chiave_impostata'] = true;
        if (d['esterno'] != null) server[1]['esterno'] = d['esterno'];
        corpo = server[1];
      } else if (r.url.path == '/api/v1/archivi/mcp/z/prova') {
        server[1]
          ..['ultimo_esito'] = 'OK'
          ..['ultima_prova'] = '2026-11-29T21:00:00'
          ..['ultimo_messaggio'] = 'zornade: 1 strumenti'
          ..['strumenti'] = [{'nome': 'zornade_parcel_search', 'descrizione': 'Particelle per comune e foglio'}];
        corpo = server[1];
      }
      return http.Response(jsonEncode(corpo), 200, headers: {'content-type': 'application/json'});
    });
    await tester.pumpWidget(Provider<ApiClient>.value(
      value: ApiClient('http://prova', client: client),
      child: const MaterialApp(home: Scaffold(body: ServerMcpPanel())),
    ));
    await tester.pumpAndSettle();
    expect(find.text('Licenza: MIT'), findsOneWidget);
    expect(find.byIcon(Icons.school_outlined), findsOneWidget); // assistente specialistico (0112)
    await tester.tap(find.text('Dati catastali (Zornade)').first);
    await tester.pumpAndSettle();
    expect(find.text('Nessuna chiave salvata'), findsOneWidget);
    await tester.enterText(find.widgetWithText(TextField, 'Chiave API'), 'zrn_prova');
    await tester.tap(find.text('Salva'));
    await tester.pumpAndSettle();
    expect(inviati.single['chiave'], 'zrn_prova');
    expect(find.text('Chiave salvata (cifrata): scrivine una nuova per sostituirla'), findsOneWidget);
    await tester.tap(find.text('Prova connessione'));
    await tester.pumpAndSettle();
    expect(find.text('zornade_parcel_search'), findsOneWidget);
    // interno o esterno (riservatezza): i server senza indicazione sono esterni
    await tester.tap(find.text('Interno').last);
    await tester.pumpAndSettle();
    expect(inviati.last, {'esterno': false});
  });

  testWidgets('riconoscimento ad atti-pa con il link al progetto originale', (tester) async {
    await tester.pumpWidget(const MaterialApp(home: Scaffold(body: CreditiAttiPa())));
    expect(find.textContaining('atti-pa – Francesco Bertozzi'), findsOneWidget);
    expect(find.byTooltip(urlAttiPa), findsOneWidget);
  });
}
