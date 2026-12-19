import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/archivi/siseps.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// Archivi → Server MCP → Dati ospedalieri SISEPS (19/12/2026): stato della copia per fonte, «Aggiorna ora»,
/// stabilimenti sotto il presidio con le sedi abbinate, conferma di una proposta, nuova sede dalla casella di ricerca.
void main() {
  testWidgets('SISEPS: stato, aggiorna ora e abbinamenti', (tester) async {
    tester.view.physicalSize = const Size(1400, 2000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final stato = {
      'attivo': true, 'azienda': 'ROMAGNA', 'azienda_codice': '080114', 'azienda_impostata': 'ROMAGNA',
      'anni_da_tenere': 5, 'ultima_verifica': '2026-12-19T03:00:00', 'ultima_variazione': null,
      'ultimo_scaricamento': '2026-12-19T03:20:00', 'esito': 'SCARICATO', 'richiesto_il': null,
      'fonti': {
        'posti_letto': {'esito': 'SCARICATO', 'data_aggiornamento': '11/12/2026', 'scaricato_il': '2026-12-19T03:01:00',
                        'anni': [2026, 2025], 'righe': 585},
        'degenze': {'esito': 'INVARIATO'},
        'ospedali': {'esito': 'ERRORE', 'messaggio': 'ReportER non raggiungibile'},
      },
    };
    var strutture = [
      {'id': 'p1', 'livello': 'presidio', 'nome': 'PRESIDIO OSPEDALIERO RICCIONE-CATTOLICA', 'sedi': []},
      {'id': 's1', 'livello': 'stabilimento', 'nome': 'OSPEDALE CATTOLICA', 'presidio': 'PRESIDIO OSPEDALIERO RICCIONE-CATTOLICA',
       'comune': 'CATTOLICA', 'distretto': 'DISTR. RICCIONE', 'pubblica': true,
       'sedi': [{'id': 'a1', 'sede_id': 51, 'codice': '5CAT', 'denominazione': 'Ospedale Cervesi', 'confermato': false,
                 'motivo': 'stesso comune; stessa via'}]},
    ];
    final richieste = <String>[];
    final client = MockClient((r) async {
      richieste.add('${r.method} ${r.url.path} ${r.body}');
      Object corpo = stato;
      if (r.url.path.endsWith('/strutture') && r.method == 'GET') corpo = {'strutture': strutture};
      if (r.url.path.endsWith('/sedi') && r.method == 'GET') {
        corpo = {'sedi': [{'id': 51, 'codice': '5CAT', 'denominazione': 'Ospedale Cervesi', 'comune': 'Cattolica'},
                          {'id': 60, 'codice': '5CDS', 'denominazione': 'Casa della salute', 'comune': 'Cattolica'}]};
      }
      if (r.url.path.startsWith('/api/v1/siseps/abbinamenti/')) {
        (strutture[1]['sedi'] as List).first['confermato'] = true;
        corpo = {'strutture': strutture};
      }
      if (r.url.path.endsWith('/s1/sedi') && r.method == 'POST') {
        (strutture[1]['sedi'] as List).add({'id': 'a2', 'sede_id': 60, 'codice': '5CDS', 'denominazione': 'Casa della salute',
                                            'confermato': true});
        corpo = {'strutture': strutture};
      }
      return http.Response(jsonEncode(corpo), 200, headers: {'content-type': 'application/json'});
    });
    await tester.pumpWidget(Provider<ApiClient>.value(
      value: ApiClient('http://prova', client: client),
      child: const MaterialApp(home: Scaffold(body: SingleChildScrollView(child: SisepsPanel()))),
    ));
    await tester.pumpAndSettle();
    expect(find.textContaining('ROMAGNA (080114)'), findsOneWidget);
    expect(find.textContaining('aggiornata da ReportER il 11/12/2026'), findsOneWidget);
    expect(find.textContaining('ReportER non raggiungibile'), findsOneWidget);
    expect(find.text('OSPEDALE CATTOLICA'), findsOneWidget);
    expect(find.text('CATTOLICA · DISTR. RICCIONE'), findsOneWidget);
    // conferma della proposta
    await tester.tap(find.text('5CAT Ospedale Cervesi'));
    await tester.pumpAndSettle();
    expect(richieste.any((x) => x.startsWith('PUT /api/v1/siseps/abbinamenti/a1')), isTrue);
    // aggiorna ora
    await tester.tap(find.text('Aggiorna ora'));
    await tester.pumpAndSettle();
    expect(richieste.any((x) => x.startsWith('POST /api/v1/siseps/aggiorna')), isTrue);
    // nuova sede dalla casella di ricerca dello stabilimento
    await tester.tap(find.byType(DropdownMenu<int>).last);
    await tester.pumpAndSettle();
    await tester.tap(find.text('5CDS Casa della salute – Cattolica').last);
    await tester.pumpAndSettle();
    expect(richieste.any((x) => x.startsWith('POST /api/v1/siseps/strutture/s1/sedi {"sede_id":60}')), isTrue);
    expect(find.text('5CDS Casa della salute'), findsOneWidget);
  });
}
