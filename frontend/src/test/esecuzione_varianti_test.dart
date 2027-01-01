import 'dart:convert';
import 'dart:io';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/permessi.dart';
import 'package:atti_pa/ui/procedimento/esecuzione/varianti.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:intl/date_symbol_data_local.dart';
import 'package:provider/provider.dart';

/// Risposte vere dell'API sui dati di prova (api/tests/test_esecuzione_varianti_api.py).
final Map<String, dynamic> dati = jsonDecode(File('test/dati/esecuzione_varianti.json').readAsStringSync()) as Map<String, dynamic>;
const base = '/api/v1/esecuzione/varianti/1';

Future<List<http.Request>> apri(WidgetTester tester, {Size misura = const Size(1300, 2400), String registro = 'registro', bool sola = false, http.Response? Function(http.Request)? altro}) async {
  await initializeDateFormatting('it');
  tester.view.physicalSize = misura;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final richieste = <http.Request>[];
  http.Response json(Object? v) => http.Response(jsonEncode(v), 200, headers: {'content-type': 'application/json; charset=utf-8'});
  await tester.pumpWidget(Provider<ApiClient>.value(
    value: ApiClient('http://prova', client: MockClient((r) async {
      richieste.add(r);
      if (altro?.call(r) case final risposta?) return risposta;
      return switch (r.url.path) {
        base when r.method == 'GET' => json(dati[registro]),
        '$base/opzioni' => json(dati['opzioni']),
        '$base/raffronto' => json(dati['raffronto']),
        _ => json(dati['modifica']),
      };
    })),
    child: MaterialApp(
      localizationsDelegates: GlobalMaterialLocalizations.delegates,
      supportedLocales: const [Locale('it')],
      home: Scaffold(body: PermessoScheda(soloConsultazione: sola, voce: 'procedimento.esecuzione', child: const VariantiEsecuzione(contrattoId: '1'))),
    ),
  ));
  await tester.pumpAndSettle();
  return richieste;
}

void main() {
  testWidgets('vuota: dice che cosa fare', (tester) async {
    await apri(tester, registro: 'vuoto');
    expect(find.textContaining('Con «Nuova modifica» scrivi tipo, motivo e importi'), findsOneWidget);
    expect(find.textContaining('100.000,00'), findsWidgets);
    expect(find.textContaining('voce scritta a mano'), findsOneWidget);
  });

  testWidgets('registro: verifiche, confronto con la Contabilità, proroga e atti', (tester) async {
    await apri(tester);
    expect(find.textContaining('n. 1 – Rinvenimento'), findsOneWidget);
    expect(find.text('Un limite è superato'), findsWidgets); // 25% oltre il quinto
    expect(find.textContaining('15 giorni in più che nei verbali non ci sono'), findsOneWidget);
    expect(find.text('Vai a Verbali e ordini'), findsOneWidget);
    await tester.tap(find.textContaining('n. 1 – Rinvenimento'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Quinto dell\'importo, tutte le modifiche insieme: superata'), findsOneWidget);
    expect(find.textContaining('art. 120, comma 2'), findsWidgets);
    expect(find.text('Perizia.pdf'), findsOneWidget);
    expect(find.text('Quadro di raffronto'), findsOneWidget);
    expect(find.textContaining('Nel quadro economico collegato la differenza è'), findsOneWidget);
  });

  testWidgets('modifica: il modulo conserva tutto e manda la versione; gli importi vengono dal raffronto', (tester) async {
    Map<String, dynamic>? mandato;
    await apri(tester, altro: (r) {
      if (r.method != 'PUT') return null;
      mandato = jsonDecode(r.body) as Map<String, dynamic>;
      return http.Response(jsonEncode({'detail': 'La modifica è stata salvata da un\'altra finestra'}), 409, headers: {'content-type': 'application/json; charset=utf-8'});
    });
    await tester.tap(find.textContaining('n. 1 – Rinvenimento'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Cambia').first);
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('Calcola gli importi'));
    await tester.tap(find.text('Calcola gli importi'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Voci nuove: 1'), findsOneWidget);
    await tester.ensureVisible(find.text('Usa questi importi'));
    await tester.tap(find.text('Usa questi importi'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Salva'));
    await tester.pumpAndSettle();
    final m = dati['modifica'] as Map;
    expect((mandato!['in_piu'], mandato!['in_meno'], mandato!['versione'], mandato!['giorni']), ('5130.00', '0.00', 1, 20));
    for (final campo in ['tipo', 'titolo', 'motivo', 'stato', 'data_approvazione', 'quadro_id', 'prima_tipo', 'prima_id', 'dopo_id']) {
      expect(mandato![campo], m[campo], reason: campo);
    }
    expect(mandato!['atti'], [
      {'tipo': 'atto', 'id': (m['atti'] as List).first['id']},
      {'tipo': 'file', 'percorso': '43_Varianti/Perizia.pdf'},
    ]);
    expect(mandato!['nuovi_prezzi'], hasLength(1));
    expect(find.textContaining('salvata da un\'altra finestra'), findsOneWidget); // la finestra resta aperta con i dati
  });

  testWidgets('nuova: senza tipo o con un importo sbagliato non parte niente', (tester) async {
    final richieste = await apri(tester, registro: 'vuoto');
    await tester.tap(find.text('Nuova modifica'));
    await tester.pumpAndSettle();
    await tester.enterText(find.widgetWithText(TextField, 'Titolo'), 'Prova');
    await tester.tap(find.text('Salva'));
    await tester.pumpAndSettle();
    expect(find.text('Scegli il tipo di modifica'), findsOneWidget);
    expect(richieste.where((r) => r.method == 'POST'), isEmpty);
  });

  testWidgets('sola consultazione: si legge e non si scrive', (tester) async {
    final richieste = await apri(tester, sola: true);
    await tester.tap(find.text('Nuova modifica'), warnIfMissed: false);
    await tester.pumpAndSettle();
    expect(find.text('Nuova modifica del contratto'), findsNothing);
    expect(richieste, hasLength(1));
  });

  testWidgets('telefono da 360 px: pagina e modulo', (tester) async {
    await apri(tester, misura: const Size(360, 740));
    expect(tester.takeException(), isNull);
    await tester.scrollUntilVisible(find.textContaining('n. 1 – Rinvenimento'), 200, scrollable: find.byType(Scrollable).first);
    await tester.ensureVisible(find.textContaining('n. 1 – Rinvenimento'));
    await tester.pumpAndSettle();
    await tester.tap(find.textContaining('n. 1 – Rinvenimento'));
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
    await tester.scrollUntilVisible(find.text('Cambia'), 200, scrollable: find.byType(Scrollable).first);
    await tester.ensureVisible(find.text('Cambia').first);
    await tester.pumpAndSettle();
    await tester.tap(find.text('Cambia').first);
    await tester.pumpAndSettle();
    expect(find.text('Modifica del contratto'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('«Scarica» manda i numeri come numeri', (tester) async {
    Map<String, dynamic>? foglio;
    await apri(tester, altro: (r) {
      if (r.url.path != '/api/v1/tabelle/scarica') return null;
      foglio = jsonDecode(r.body) as Map<String, dynamic>;
      return http.Response('x', 200);
    });
    await tester.tap(find.text('Scarica').first);
    await tester.pumpAndSettle();
    await tester.tap(find.text('CSV'));
    await tester.pump(const Duration(milliseconds: 500));
    expect(foglio!['voce'], 'procedimento.esecuzione');
    expect((foglio!['righe'] as List).first[5], 25130.0);
  });
}
