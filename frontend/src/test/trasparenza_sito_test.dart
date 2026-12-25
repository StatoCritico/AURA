import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/permessi.dart';
import 'package:atti_pa/ui/trasparenza_sito/contratti_pubblicati_page.dart';
import 'package:atti_pa/ui/trasparenza_sito/obblighi_page.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

http.Response _json(Object? corpo, [int stato = 200]) =>
    http.Response(jsonEncode(corpo), stato, headers: {'content-type': 'application/json; charset=utf-8'});

Future<List<String>> _apri(WidgetTester tester, Widget pagina, Future<http.Response> Function(http.Request) server,
    {Size misura = const Size(1400, 1600)}) async {
  tester.view.physicalSize = misura;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final richieste = <String>[];
  await tester.pumpWidget(Provider<ApiClient>.value(
    value: ApiClient('http://prova', client: MockClient((r) {
      richieste.add('${r.method} ${r.url.path}${r.body.isEmpty ? '' : ' ${r.body}'}');
      return server(r);
    })),
    child: MaterialApp(home: Scaffold(body: pagina)),
  ));
  await tester.pumpAndSettle();
  return richieste;
}

Map<String, dynamic> _obbligo(int id, String codice, String titolo, String stato, [Map<String, dynamic> altro = const {}]) => {
      'id': id, 'codice': codice, 'titolo': titolo, 'stato': stato, 'frequenza': 'tempestivo', 'attivo': true,
      'in_attesa': false, ...altro, //
    };

void main() {
  Future<http.Response> obblighi(http.Request r) async => r.method == 'GET'
      ? _json({
          'obblighi': [
            _obbligo(1, 'progetti_cup', 'Progetti CUP', 'scaduto', {
              'frequenza': 'annuale', 'ultima': '2026-01-08', 'scadenza': '2027-01-30', 'giorni': -3, 'url': 'https://s.it/a',
              'controllo': {'esito': 'ok', 'elementi': 1, 'titolo_ultima': 'Elenco 2025'}, //
            }),
            _obbligo(2, 'lavori', 'Procedure per lavori', 'ok', {
              'url': 'https://s.it/b', 'url_portale': 'https://p.it/b', 'controllo': {'esito': 'ok', 'elementi': 19},
              'controllo_portale': {'esito': 'vuota'}, //
            }),
            _obbligo(3, 'vecchio', 'Tolto', 'da_configurare', {'attivo': false}),
          ],
        })
      : _json({'richiesti': 2});

  testWidgets('Obblighi: stati, scadenza, portale vuoto, controllo e modifica', (tester) async {
    final richieste = await _apri(tester, const ObblighiPage(), obblighi);
    expect(find.text('1 da sistemare · 0 in scadenza · 1 a posto'), findsOneWidget);
    expect(find.textContaining('entro il 30/01/2027 (scaduto da 3 gg)'), findsOneWidget);
    expect(find.text('Portale di pubblicazione: ancora senza contenuti'), findsOneWidget);
    expect(find.textContaining('Tolto'), findsNothing);
    await tester.tap(find.byKey(const Key('controlla-tutti')));
    await tester.pumpAndSettle();
    expect(richieste, contains('POST /api/v1/trasparenza-sito/controlla {}'));
    await tester.tap(find.byKey(const Key('modifica-progetti_cup')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('campo-filtro')), 'attività tecniche');
    await tester.tap(find.byKey(const Key('salva-obbligo')));
    await tester.pumpAndSettle();
    final put = richieste.firstWhere((r) => r.startsWith('PUT /api/v1/trasparenza-sito/obblighi/1'));
    expect(put, contains('"filtro":"attività tecniche"'));
    expect(put, contains('"frequenza":"annuale"'));
    expect(find.byType(FinestraObbligo), findsNothing);
  });

  testWidgets('Obblighi in sola consultazione: niente controllo né modifica', (tester) async {
    final richieste = await _apri(
        tester, const PermessoScheda(soloConsultazione: true, child: ObblighiPage()), obblighi);
    await tester.tap(find.byKey(const Key('controlla-tutti')), warnIfMissed: false);
    await tester.tap(find.byKey(const Key('modifica-lavori')), warnIfMissed: false);
    await tester.pumpAndSettle();
    expect(richieste.where((r) => !r.startsWith('GET')), isEmpty);
    expect(find.byType(FinestraObbligo), findsNothing);
  });

  Map<String, dynamic> contratti({bool letti = true}) => {
        'conteggi': {'da_verificare': 1, 'con_segnalazioni': 0, 'senza_cig': 0, 'pubblicati': 0, 'esclusi': 0, 'righe_da_controllare': 1},
        'elenchi': [
          {'titolo': 'Affidamenti diretti', 'configurato': letti, 'controllato_il': letti ? '2026-12-22T04:00:00' : null,
            'controllo': letti ? {'esito': 'ok', 'elementi': 3020} : null}, //
        ],
        'da_verificare': [
          {'contratto_id': 7, 'codice': '26L07', 'oggetto': 'Rifacimento copertura', 'cig': ['B000001000'], 'categoria_nome': 'Lavori', 'segnalazioni': []},
        ],
        'con_segnalazioni': [], 'senza_cig': [], 'pubblicati': [], 'esclusi': [],
        'righe_da_controllare': [
          {'cig': null, 'oggetto': 'Contratto senza codice', 'elenco': 'Procedure per lavori', 'data': '2026-09-01', 'segnalazioni': ['CIG mancante']},
        ], //
      };

  testWidgets('Contratti pubblicati: conteggi, esclusione con motivo, righe del sito, ricerca', (tester) async {
    final richieste = await _apri(tester, const ContrattiPubblicatiPage(), (r) async {
      if (r.url.path.endsWith('/sito')) {
        return _json({'totale': 1, 'righe': [{'cig': 'B000002000', 'oggetto': 'Trovato', 'elenco': 'Affidamenti diretti', 'data': null}]});
      }
      return r.method == 'GET' ? _json(contratti()) : _json({'ok': true});
    });
    expect(find.text('Non trovati sul sito (1)'), findsOneWidget);
    expect(find.textContaining('3020 righe, lette il 22/12/2026'), findsOneWidget);
    expect(find.textContaining('26L07 – Rifacimento copertura'), findsOneWidget);
    await tester.tap(find.byKey(const Key('escludi-7')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('motivo')), 'Centrale di committenza');
    await tester.pump();
    await tester.tap(find.byKey(const Key('conferma-motivo')));
    await tester.pumpAndSettle();
    expect(richieste, contains('PUT /api/v1/trasparenza-sito/contratti/7/esclusione {"motivo":"Centrale di committenza"}'));
    await tester.tap(find.byKey(const Key('vista-righe_da_controllare')));
    await tester.pumpAndSettle();
    expect(find.text('CIG mancante'), findsOneWidget);
    await tester.tap(find.byKey(const Key('vista-sito')));
    await tester.pumpAndSettle();
    expect(find.textContaining('Trovato'), findsOneWidget);
  });

  testWidgets('Contratti pubblicati: finché nessun elenco è letto non si dice che mancano', (tester) async {
    await _apri(tester, const ContrattiPubblicatiPage(), (r) async => _json(contratti(letti: false)));
    expect(find.textContaining('Nessun elenco del sito è stato ancora letto'), findsOneWidget);
    expect(find.textContaining('26L07'), findsNothing);
  });

  testWidgets('Contratti pubblicati: pagina mai letta per errore, i contratti senza CIG si vedono lo stesso', (tester) async {
    final d = contratti(letti: false);
    d['elenchi'] = [
      {'titolo': 'Affidamenti diretti', 'configurato': true, 'controllato_il': '2026-12-25T04:00:00',
        'controllo': {'esito': 'errore', 'messaggio': 'Host non consentito', 'elementi': null}}, //
    ];
    d['senza_cig'] = [
      {'contratto_id': 9, 'codice': '26S09', 'oggetto': 'Senza codice', 'cig': [], 'categoria_nome': 'Servizi', 'segnalazioni': []},
    ];
    await _apri(tester, const ContrattiPubblicatiPage(), (r) async => _json(d));
    expect(find.textContaining('valgono i dati di prima'), findsNothing);
    await tester.tap(find.byKey(const Key('vista-senza_cig')));
    await tester.pumpAndSettle();
    expect(find.textContaining('26S09'), findsOneWidget);
  });

  for (final pagina in const <Widget>[ObblighiPage(), ContrattiPubblicatiPage()]) {
    testWidgets('$pagina entra nello schermo di un telefono', (tester) async {
      await _apri(tester, pagina, (r) => r.url.path.endsWith('/obblighi') ? obblighi(r) : Future.value(_json(contratti())),
          misura: const Size(390, 844));
      expect(tester.takeException(), isNull);
    });
  }
}
