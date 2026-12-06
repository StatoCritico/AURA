import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/archivi/temi_sorvegliati.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// Archivi → Aggiornamenti: sottoschede del monitoraggio normativo. Temi sorvegliati con le novità
/// classificate (correzione «Non è materiale»), iscrizione; i miei avvisi con la preferenza.
void main() {
  Map<String, dynamic> tema({bool iscritto = false}) => {
        'id': 't1',
        'nome': 'Revisione prezzi',
        'descrizione': 'Clausole di revisione nei contratti',
        'parole_chiave': 'revisione prezzi',
        'frequenza_giorni': 7,
        'attivo': true,
        'da_controllare': false,
        'ultimo_giro': '2026-12-07T05:00:00',
        'ultimo_esito': 'FONTE_NON_RAGGIUNTA',
        'ultimo_messaggio': 'Fonte non raggiunta: nessuna verifica fatta',
        'norme': [
          {
            'urn': 'urn:nir:stato:decreto.legislativo:2023-03-31;36',
            'articolo': '60',
            'citazione': 'art. 60, del D.Lgs. 31 marzo 2023, n. 36',
            'link': 'https://www.normattiva.it/uri-res/N2Ls?urn:nir:stato:decreto.legislativo:2023-03-31;36~art60',
          },
        ],
        'iscritti': iscritto ? 2 : 1,
        'iscritto': iscritto,
        'ultime_novita': [
          {
            'id': 'n1',
            'tipo': 'ATTO_NUOVO',
            'tipo_testo': 'Atto nuovo',
            'titolo': 'Decreto sugli indici',
            'data': '2026-12-03',
            'materiale': true,
            'motivazione': 'Cambia gli indici',
            'classificata_da': 'LLM',
          },
        ],
      };

  testWidgets('temi sorvegliati: stato, iscrizione e correzione della classificazione', (tester) async {
    tester.view.physicalSize = const Size(1400, 1000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final richieste = <String>[];
    var iscritto = false;
    final client = MockClient((r) async {
      richieste.add('${r.method} ${r.url.path}${r.body.isEmpty ? '' : ' ${r.body}'}');
      Object corpo = {};
      if (r.url.path == '/api/v1/monitoraggio/temi') {
        corpo = {'temi': [tema(iscritto: iscritto)], 'ora_giro': '05:00', 'classificazione': 'modello linguistico interno'};
      } else if (r.url.path.endsWith('/iscrizione')) {
        iscritto = r.method == 'POST';
        corpo = tema(iscritto: iscritto);
      }
      return http.Response(jsonEncode(corpo), 200, headers: {'content-type': 'application/json'});
    });
    await tester.pumpWidget(Provider<ApiClient>.value(
      value: ApiClient('http://prova', client: client),
      child: const MaterialApp(home: Scaffold(body: TemiSorvegliatiPanel())),
    ));
    await tester.pumpAndSettle();
    expect(find.text('Revisione prezzi'), findsOneWidget);
    expect(find.textContaining('fonte non raggiunta: nessuna verifica fatta'), findsOneWidget);
    expect(find.textContaining('art. 60, del D.Lgs. 31 marzo 2023, n. 36'), findsOneWidget);
    expect(find.textContaining('materiale · Cambia gli indici'), findsOneWidget);

    await tester.tap(find.text('Iscriviti'));
    await tester.pumpAndSettle();
    expect(richieste, contains('POST /api/v1/monitoraggio/temi/t1/iscrizione'));
    expect(find.text('Segui'), findsOneWidget);

    await tester.tap(find.byTooltip('Correggi la classificazione'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Non è materiale'));
    await tester.pumpAndSettle();
    expect(richieste, contains('PUT /api/v1/monitoraggio/novita/n1 {"materiale":false}'));
  });

  testWidgets('i miei avvisi normativi: preferenza e lettura', (tester) async {
    tester.view.physicalSize = const Size(1400, 1000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final richieste = <String>[];
    var ricevi = true;
    final client = MockClient((r) async {
      richieste.add('${r.method} ${r.url.path}${r.body.isEmpty ? '' : ' ${r.body}'}');
      Object corpo = {};
      if (r.url.path == '/api/v1/monitoraggio/avvisi') {
        corpo = {
          'avvisi': [
            {
              'id': 'a1',
              'tipo': 'NORMA',
              'oggetto': '[AURA] Norma cambiata: art. 60',
              'testo': 'Nuovo testo in vigore dal 01/12/2026',
              'letto_il': null,
              'created_at': '2026-12-06T03:40:00',
            },
          ],
          'da_leggere': 1,
          'preferenze': {'avvisi_normativi': ricevi},
        };
      } else if (r.url.path == '/api/v1/monitoraggio/preferenze') {
        ricevi = (jsonDecode(r.body) as Map)['avvisi_normativi'] as bool;
        corpo = {'avvisi_normativi': ricevi};
      }
      return http.Response(jsonEncode(corpo), 200, headers: {'content-type': 'application/json'});
    });
    await tester.pumpWidget(Provider<ApiClient>.value(
      value: ApiClient('http://prova', client: client),
      child: const MaterialApp(home: Scaffold(body: AvvisiNormativiPanel())),
    ));
    await tester.pumpAndSettle();
    expect(find.textContaining('da leggere'), findsOneWidget);

    await tester.tap(find.text('[AURA] Norma cambiata: art. 60'));
    await tester.pumpAndSettle();
    expect(richieste, contains('POST /api/v1/monitoraggio/avvisi/a1/letto'));
    expect(find.text('Nuovo testo in vigore dal 01/12/2026'), findsOneWidget);

    await tester.tap(find.byType(Switch));
    await tester.pumpAndSettle();
    expect(richieste, contains('PUT /api/v1/monitoraggio/preferenze {"avvisi_normativi":false}'));
    expect(tester.widget<Switch>(find.byType(Switch)).value, isFalse);
  });
}
