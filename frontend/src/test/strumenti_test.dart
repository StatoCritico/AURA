import 'dart:convert';
import 'dart:typed_data';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/strumenti/strumenti_page.dart';
import 'package:atti_pa/util/scelta_file.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

http.Response _json(Object corpo, [int stato = 200]) =>
    http.Response(jsonEncode(corpo), stato, headers: {'content-type': 'application/json'});

/// Strumenti, da PDF a documento modificabile: si sceglie il formato e il PDF, la conversione
/// va in coda e la pagina la segue finché è pronta; poi si elimina con conferma.
void main() {
  testWidgets('conversione avviata, seguita fino a pronta ed eliminata', (tester) async {
    tester.view.physicalSize = const Size(1400, 1600);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final conversioni = <Map<String, dynamic>>[
      {'id': 'v1', 'nome_file': 'vecchio.pdf', 'formato': 'docx', 'stato': 'errore', 'errore': 'PDF non leggibile'},
    ];
    final inviati = <http.Request>[];
    var controlli = 0;
    final api = ApiClient('http://prova', client: MockClient((r) async {
      final p = r.url.path;
      if (r.method == 'GET' && p.endsWith('/strumenti/conversioni')) {
        controlli++;
        // al secondo controllo dopo l'invio la conversione è pronta
        if (controlli >= 3 && conversioni.first['stato'] == 'in_coda') {
          conversioni.first = {
            ...conversioni.first,
            'stato': 'completata',
            'risultato': {'nome': 'Delibera.odt', 'dimensione': 1000, 'pagine': 3, 'pagine_ocr': 1, 'immagini': 2},
          };
        }
        return _json({'conversioni': conversioni, 'max_mb': 20});
      }
      if (r.method == 'POST') {
        inviati.add(r);
        conversioni.insert(0, {'id': 'n1', 'nome_file': 'Delibera.pdf', 'formato': 'odt', 'stato': 'in_coda'});
        return _json(conversioni.first, 202);
      }
      if (r.method == 'DELETE') {
        conversioni.removeWhere((c) => p.endsWith('/${c['id']}'));
        return http.Response('', 204);
      }
      return _json({'detail': 'non previsto'}, 404);
    }));
    Future<FileScelto?> scegli(List<String> estensioni) async {
      expect(estensioni, ['pdf', 'p7m']);
      return FileScelto('Delibera.pdf', Uint8List.fromList(utf8.encode('%PDF-1.4')));
    }

    await tester.pumpWidget(Provider<ApiClient>.value(
      value: api,
      child: MaterialApp(home: Scaffold(body: StrumentiPage(scegli: scegli))),
    ));
    await tester.pumpAndSettle();
    expect(find.text('Da PDF a documento modificabile'), findsOneWidget);
    expect(find.textContaining('fino a 20 MB'), findsOneWidget);
    expect(find.text('Non riuscita · Word (.docx) · PDF non leggibile'), findsOneWidget);

    await tester.tap(find.text('OpenDocument (.odt)'));
    await tester.tap(find.text('Scegli il PDF e converti'));
    await tester.pump();
    await tester.pump();
    expect(inviati.single.headers['content-type'], startsWith('multipart/form-data'));
    expect(utf8.decode(inviati.single.bodyBytes, allowMalformed: true), contains('odt'));
    expect(find.text('In coda · OpenDocument (.odt)'), findsOneWidget);

    // la pagina ricontrolla da sola finché la conversione è in coda
    await tester.pump(const Duration(seconds: 3));
    await tester.pump();
    expect(find.text('Pronto · OpenDocument (.odt) · 3 pagine · 1 letta con OCR · 2 immagini'), findsOneWidget);
    expect(find.byTooltip('Scarica Delibera.odt'), findsOneWidget);
    await tester.pump(const Duration(seconds: 5));
    final dopo = controlli;
    await tester.pump(const Duration(seconds: 5));
    expect(controlli, dopo); // niente più in attesa: non si ricontrolla

    await tester.tap(find.byTooltip('Elimina la conversione di vecchio.pdf'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Conferma'));
    await tester.pumpAndSettle();
    expect(find.textContaining('vecchio.pdf'), findsNothing);
  });
}
