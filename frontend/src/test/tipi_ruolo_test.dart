import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/stato/auth_state.dart';
import 'package:atti_pa/ui/contratti/tabelle_riferimento.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// Contratti → Tipi di ruolo: tabella dell'archivio, tipi usati nei ruoli ed elenco di riferimento;
/// «Importa i tipi di ruolo» solo per l'amministratore, con anteprima, scelta e conferma.
void main() {
  final voci = {
    'voci': [
      {'id': 1, 'codice': 'CSE', 'nome': 'Coordinatore per la sicurezza in esecuzione', 'nomi_bitrix': '', 'ruoli': 2,
       'dove': 'archivio', 'stato': "Tabella dell'archivio", 'fonte': null, 'in_archivio': true},
      {'id': -2, 'codice': 'DLL', 'nome': 'Direttore dei lavori', 'nomi_bitrix': 'DL', 'ruoli': 1,
       'dove': 'riferimento', 'stato': 'Da importare (elenco di riferimento)', 'fonte': 'Piano di sviluppo D74',
       'in_archivio': false},
    ],
    'sola_lettura': true,
    'tabella_presente': true,
    'da_importare': 1,
  };
  final anteprima = {
    'importabile': true,
    'motivo': null,
    'colonne': {'nome': 'denominazione', 'codice': 'codice', 'alias': 'nomi_bitrix', 'fonte': null},
    'voci': [
      {'id': -1, 'codice': 'DLL', 'nome': 'Direttore dei lavori', 'ruoli': 1, 'stato': 'Da importare', 'fonte': 'D74'},
      {'id': -2, 'codice': 'PROG', 'nome': 'Progettista', 'ruoli': 0, 'stato': 'Da importare', 'fonte': 'D74'},
    ],
    'gia_presenti': 1,
  };

  Future<List<Map<String, dynamic>>> apri(WidgetTester tester, {required bool admin}) async {
    tester.view.physicalSize = const Size(2400, 1200);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final inviati = <Map<String, dynamic>>[];
    final api = ApiClient('', client: MockClient((r) async {
      Object corpo = voci;
      if (r.method == 'POST') {
        final dati = jsonDecode(r.body) as Map<String, dynamic>;
        inviati.add(dati);
        corpo = dati['conferma'] == true ? {'aggiunti': (dati['nomi'] as List).length, 'nomi': dati['nomi']} : anteprima;
      }
      return http.Response.bytes(utf8.encode(jsonEncode(corpo)), 200, headers: {'content-type': 'application/json'});
    }));
    final auth = AuthState(api)
      ..utente = Utente.daJson({
        'id': 'u1',
        'username': admin ? 'admin' : 'tecnico',
        'nome_completo': 'Prova',
        'ruoli': [admin ? 'ADMIN' : 'REDATTORE'],
        'ente': {'codice': 'prova', 'nome': 'Ente di prova', 'moduli': []},
      })
      ..stato = StatoAuth.autenticato;
    await tester.pumpWidget(MultiProvider(
      providers: [
        Provider<ApiClient>.value(value: api),
        ChangeNotifierProvider<AuthState>.value(value: auth),
      ],
      child: const MaterialApp(
        home: Scaffold(body: TabellaRiferimento(tabella: 'tipi-ruolo', titolo: 'Tipi di ruolo')),
      ),
    ));
    await tester.pumpAndSettle();
    return inviati;
  }

  testWidgets('elenco con le colonne e importazione dell\'amministratore', (tester) async {
    final inviati = await apri(tester, admin: true);
    expect(find.text('Direttore dei lavori'), findsOneWidget);
    expect(find.text('Nomi in Bitrix24'), findsOneWidget);
    expect(find.text('Da importare (elenco di riferimento)'), findsOneWidget);
    await tester.tap(find.text('Importa i tipi di ruolo…'));
    await tester.pumpAndSettle();
    expect(find.text('DLL – Direttore dei lavori'), findsOneWidget);
    expect(find.text('Aggiungi 2 tipi di ruolo'), findsOneWidget);
    await tester.tap(find.text('PROG – Progettista'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Aggiungi 1 tipi di ruolo'));
    await tester.pumpAndSettle();
    expect(inviati.last, {
      'conferma': true,
      'nomi': ['Direttore dei lavori'],
    });
    expect(find.text('Tipi di ruolo aggiunti: 1'), findsOneWidget);
  });

  testWidgets('senza amministratore niente importazione', (tester) async {
    await apri(tester, admin: false);
    expect(find.text('Direttore dei lavori'), findsOneWidget);
    expect(find.text('Importa i tipi di ruolo…'), findsNothing);
  });
}
