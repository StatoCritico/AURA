import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/atti/versioni_dialog.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

// R2 (MikeOSS): finestra «Versioni» del documento di un atto (elenco, verifica, confronto).

http.Response _json(Object corpo, [int stato = 200]) =>
    http.Response(jsonEncode(corpo), stato, headers: {'content-type': 'application/json'});

const _sha = 'abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789';

Map<String, dynamic> _versione(int numero, {bool cancellata = false, String origine = 'utente', String? percorso}) => {
      'id': 'v$numero',
      'numero': numero,
      'nome_file': 'atto.odt',
      'percorso': percorso,
      'formato': 'odt',
      'formati': ['odt', 'pdf'],
      'sha256': _sha,
      'verificabile': true,
      'ripristinabile': !cancellata,
      'dimensione': 2048,
      'origine': origine,
      'autore': 'Mario Rossi',
      'nota': null,
      'created_at': '2026-12-10T10:15:00',
      'cancellata': cancellata,
      'cancellata_il': cancellata ? '2026-12-10T11:00:00' : null,
    };

void main() {
  final richieste = <String>[];

  MockClient client() => MockClient((r) async {
        richieste.add('${r.method} ${r.url.path}');
        final p = r.url.path;
        if (p.endsWith('/verifica')) {
          return _json({'numero': 2, 'esito': 'modificato fuori da AURA', 'messaggio': 'Il file è stato modificato'});
        }
        if (p.endsWith('/confronto')) {
          return _json({
            'da': 1, 'a': 2, 'identici': false, 'aggiunte': 1, 'tolte': 1, 'troncato': false,
            'righe': [
              {'tipo': 'uguale', 'testo': 'Uno'},
              {'tipo': 'tolta', 'testo': 'Tre'},
              {'tipo': 'aggiunta', 'testo': 'Tre bis'},
            ],
          });
        }
        return _json({
          'oggetto': 'bozza',
          'oggetto_id': 'b1',
          'versioni': [
            _versione(3, cancellata: true),
            _versione(2, origine: 'sistema', percorso: '/mnt/CONTRATTI/x/atto.odt'),
            _versione(1),
          ],
        });
      });

  testWidgets('elenco, verifica e confronto con la precedente', (tester) async {
    tester.view.physicalSize = const Size(1600, 1000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final api = ApiClient('http://localhost', client: client());
    await tester.pumpWidget(Provider<ApiClient>.value(
      value: api,
      child: MaterialApp(
        home: Scaffold(
          body: Builder(
            builder: (context) => TextButton(
              onPressed: () => mostraVersioni(context, oggetto: 'bozza', oggettoId: 'b1'),
              child: const Text('Versioni'),
            ),
          ),
        ),
      ),
    ));
    await tester.tap(find.text('Versioni'));
    await tester.pumpAndSettle();

    expect(richieste, contains('GET /api/v1/versioni/bozza/b1'));
    expect(find.text('Versioni del documento'), findsOneWidget);
    expect(find.text('abcdef012345'), findsNWidgets(3)); // impronta abbreviata
    expect(find.text('Sistema'), findsOneWidget);
    expect(find.text('cancellata'), findsOneWidget);
    expect(find.text('ODT · PDF'), findsNWidgets(3)); // stesso contenuto in più formati
    expect(find.text('2.0 KB'), findsNWidgets(3));
    expect(find.text('10/12/2026 10:15'), findsNWidgets(3));

    // verifica della versione 2 (seconda riga): l'esito accanto all'impronta
    // (nei test i caratteri sono larghi: la tabella scorre in orizzontale)
    await tester.ensureVisible(find.byTooltip('Verifica l\'impronta').at(1));
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('Verifica l\'impronta').at(1));
    await tester.pumpAndSettle();
    expect(richieste, contains('GET /api/v1/versioni/bozza/b1/2/verifica'));
    expect(find.text('modificato fuori da AURA'), findsOneWidget);

    // confronto con la precedente (la versione 1 non ha precedenti: pulsante spento)
    final confronti = find.byTooltip('Confronta con la precedente');
    await tester.ensureVisible(confronti.at(1));
    await tester.pumpAndSettle();
    await tester.tap(confronti.at(1));
    await tester.pumpAndSettle();
    expect(find.text('Versione 1 → versione 2'), findsOneWidget);
    expect(find.text('+ Tre bis'), findsOneWidget);
    expect(find.text('- Tre'), findsOneWidget);
  });
}
