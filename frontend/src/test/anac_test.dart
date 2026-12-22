import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/archivi/anac.dart';
import 'package:atti_pa/ui/archivi/popola_banche_dati.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// Contratti pubblici da ANAC (22/12/2026): pannello della copia locale (conferma del primo scaricamento) e anteprima
/// dei contratti con dati mancanti, valori diversi (mai «Tutti») e CIG nuovi non preselezionati.
Widget _app(MockClient client, Widget figlio) => Provider<ApiClient>.value(
      value: ApiClient('http://prova', client: client),
      child: MaterialApp(home: Scaffold(body: figlio)),
    );

http.Response _json(Object corpo) => http.Response(jsonEncode(corpo), 200, headers: {'content-type': 'application/json'});

void main() {
  testWidgets('ANAC: primo scaricamento con conferma', (tester) async {
    tester.view.physicalSize = const Size(1400, 1600);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final richieste = <String>[];
    final client = MockClient((r) async {
      richieste.add('${r.method} ${r.url.path} ${r.body}');
      return _json({
        'attivo': true, 'dal_anno': 2019, 'codice_fiscale': '01234567890', 'scaricata': false,
        'richiesto_il': r.url.path.endsWith('/aggiorna') ? '2026-12-22T10:00:00' : null,
        'avviso': 'micro-affidamenti',
      });
    });
    await tester.pumpWidget(_app(client, const SingleChildScrollView(child: AnacPanel())));
    await tester.pumpAndSettle();
    expect(find.textContaining('Nessun dato scaricato'), findsOneWidget);
    await tester.tap(find.text('Aggiorna ora'));
    await tester.pumpAndSettle();
    expect(find.textContaining('6,5 GB'), findsOneWidget);
    expect(richieste.where((x) => x.startsWith('POST')), isEmpty);
    await tester.tap(find.descendant(of: find.byType(AlertDialog), matching: find.byType(FilledButton)));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 500));
    expect(richieste.any((x) => x.startsWith('POST /api/v1/anac/aggiorna')), isTrue);
    expect(find.textContaining('parte entro un minuto'), findsWidgets);
    await tester.pumpWidget(const SizedBox()); // ferma il timer
  });

  testWidgets('Popola → Contratti dalla copia', (tester) async {
    tester.view.physicalSize = const Size(1600, 2400);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    Map<String, dynamic>? importati;
    final client = MockClient((r) async {
      if (r.method == 'GET') {
        return _json({
          'tipologie': {'CONTRATTI': {'righe': 0}}, 'predefiniti': {'anno': 2025, 'codice_fiscale': '01234567890'},
          'copia_anac': {'cig': 1200, 'aggiornata_il': '2026-12-22T10:00:00', 'in_corso': false}, 'attribuzioni': {},
        });
      }
      final corpo = jsonDecode(r.body) as Map<String, dynamic>;
      if (corpo['conferma'] == true) importati = corpo;
      return _json({
        'da_copia': true, 'messaggio': 'esito', 'uguali': [],
        'nuovi': [{'chiave': 'B000000003', 'descrizione': 'CIG B000000003 – Fornitura', 'aggiudicatari': []}],
        'mancanti': [{'chiave': 'B000000001', 'descrizione': 'CIG B000000001', 'presente': '25L01 – Tetto', 'note': [],
                      'differenze': {'data di inizio': [null, '2025-03-01']}}],
        'diversi': [{'chiave': 'B000000002|importo', 'descrizione': 'CIG B000000002 – importo contrattuale €',
                     'presente': '25L02 – Porte', 'note': [], 'differenze': {'importo contrattuale €': [5000000, 500000]}}],
      });
    });
    await tester.pumpWidget(_app(client, const PannelloAnacProva()));
    await tester.pumpAndSettle();
    expect(find.text('Scarica da ANAC'), findsNothing);
    await tester.tap(find.text('Anteprima'));
    await tester.pumpAndSettle();
    expect(find.textContaining('data di inizio: (vuoto) → 2025-03-01'), findsOneWidget);
    expect(find.text('Importa (0)'), findsOneWidget); // niente di preselezionato
    expect(find.text('Tutti'), findsNWidgets(2)); // mancanti e nuovi, non i valori diversi
    await tester.tap(find.text('CIG B000000001'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Importa (1)'));
    await tester.pumpAndSettle();
    await tester.tap(find.descendant(of: find.byType(AlertDialog), matching: find.byType(FilledButton)));
    await tester.pumpAndSettle();
    expect(importati?['aggiorna'], ['B000000001']);
    expect(importati?['nuovi'], isEmpty);
  });
}
