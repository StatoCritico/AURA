import 'dart:convert';
import 'dart:io';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/permessi.dart';
import 'package:atti_pa/ui/procedimento/fascicolo.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:intl/date_symbol_data_local.dart';
import 'package:provider/provider.dart';

/// Risposte vere dell'API sui dati di prova (api/tests/test_fascicolo_opera_api.py).
final Map<String, dynamic> dati = jsonDecode(File('test/dati/fascicolo_opera.json').readAsStringSync()) as Map<String, dynamic>;
const base = '/api/v1/fascicolo';

Future<List<http.Request>> apri(WidgetTester tester, {Size misura = const Size(1300, 6000), bool sola = false, Object? fascicolo, http.Response? Function(http.Request)? altro}) async {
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
        '$base/1' => json(fascicolo ?? dati[r.url.queryParameters.containsKey('incarichi') ? 'incarichi' : 'fascicolo']),
        '$base/1/pacchetti' => json(dati['pacchetti']),
        '$base/attesi' => json(dati['attesi']),
        '$base/1/firme' => json({'file': [for (final p in (jsonDecode(r.body) as Map)['percorsi'] as List) {'percorso': p, 'testo': 'Una firma nel file: MARIO ROSSI'}], 'avvertenza': ''}),
        _ => json({}),
      };
    })),
    child: MaterialApp(
      localizationsDelegates: GlobalMaterialLocalizations.delegates,
      supportedLocales: const [Locale('it')],
      home: Scaffold(body: PermessoScheda(soloConsultazione: sola, voce: 'procedimento.fascicolo', child: const FascicoloProcedimento(contrattoId: '1'))),
    ),
  ));
  await tester.pumpAndSettle();
  return richieste;
}

Finder menu(String codice) => find.descendant(of: find.byKey(Key('atteso-1-$codice')), matching: find.byType(PopupMenuButton<String>));

void main() {
  testWidgets('documenti per fase, filtro per stato, incarichi collegati', (tester) async {
    final richieste = await apri(tester);
    expect(find.text('47_Consegna'), findsOneWidget);
    expect(find.byKey(const Key('atteso-1-47-consegna')), findsOneWidget); // manca: la fase è già aperta
    expect(find.text('05_Indizione'), findsNothing); // non necessaria
    await tester.tap(find.textContaining('Non necessario: '));
    await tester.pumpAndSettle();
    expect(find.text('05_Indizione'), findsOneWidget);
    expect(find.text('47_Consegna'), findsNothing);
    await tester.tap(find.textContaining('Con gli incarichi collegati'));
    await tester.pumpAndSettle();
    expect(richieste.last.url.query, 'incarichi=tutti');
  });

  testWidgets('«Non è necessario» vuole il motivo', (tester) async {
    Map<String, dynamic>? mandato;
    await apri(tester, altro: (r) {
      if (r.method != 'PUT') return null;
      expect(r.url.path, '$base/1/attesi/47-consegna');
      mandato = jsonDecode(r.body) as Map<String, dynamic>;
      return null;
    });
    await tester.tap(menu('47-consegna'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Non è necessario'));
    await tester.pumpAndSettle();
    expect(tester.widget<FilledButton>(find.widgetWithText(FilledButton, 'Salva')).onPressed, isNull);
    await tester.enterText(find.byType(TextField), 'Consegna in via d\'urgenza');
    await tester.pump();
    await tester.tap(find.text('Salva'));
    await tester.pumpAndSettle();
    expect(mandato, {'non_necessario': true, 'motivo': 'Consegna in via d\'urgenza', 'versione': null});
  });

  testWidgets('«Abbina un file» propone i file della cartella', (tester) async {
    Map<String, dynamic>? mandato;
    await apri(tester, altro: (r) {
      if (r.method == 'PUT') mandato = jsonDecode(r.body) as Map<String, dynamic>;
      return null;
    });
    await tester.tap(menu('47-consegna'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Abbina un file'));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(CheckboxListTile, 'scansione.pdf'));
    await tester.pump();
    await tester.tap(find.text('Abbina'));
    await tester.pumpAndSettle();
    expect(mandato, {'abbinati': ['54_Ultimazione/scansione.pdf'], 'versione': null});
  });

  testWidgets('firme: dice se ci sono, non che sono valide', (tester) async {
    await apri(tester);
    await tester.tap(find.text('54_Ultimazione'));
    await tester.pumpAndSettle();
    if (find.text('Cerca le firme digitali').evaluate().isEmpty) {
      await tester.tap(find.text('54_Ultimazione')); // era già aperta
      await tester.pumpAndSettle();
    }
    await tester.tap(find.text('Cerca le firme digitali').last);
    await tester.pumpAndSettle();
    expect(find.text('Una firma nel file: MARIO ROSSI'), findsOneWidget);
    expect(find.textContaining('non se è valida'), findsOneWidget);
  });

  testWidgets('pacchetto: fasi del destinatario, esclusi e registro', (tester) async {
    Map<String, dynamic>? mandato;
    await apri(tester, misura: const Size(1300, 1400), altro: (r) {
      if (r.method != 'POST') return null;
      mandato = jsonDecode(r.body) as Map<String, dynamic>;
      return http.Response('zip', 200);
    });
    await tester.tap(find.text('Prepara un pacchetto'));
    await tester.pumpAndSettle();
    expect(find.textContaining('2 file, '), findsOneWidget); // senza 99_Archivio
    await tester.tap(find.descendant(of: find.byKey(const Key('pacchetto-54')), matching: find.text('54_Ultimazione')));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(CheckboxListTile, 'scansione.pdf'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Prepara e scarica'));
    await tester.pump(const Duration(milliseconds: 600));
    expect(mandato!['destinatario'], 'collaudatore');
    expect(mandato!['fasi'], containsAll(['29', '54'])); // con file
    expect(mandato!['fasi'], contains('47')); // senza file: i documenti che mancano si contano lo stesso
    expect(mandato!['fasi'], isNot(contains('99'))); // non è del collaudatore
    expect(mandato!['esclusi'], [{'contratto_id': '1', 'percorso': '54_Ultimazione/scansione.pdf'}]);
    await tester.pumpAndSettle();
    await tester.tap(find.text('Pacchetti fatti'));
    await tester.pumpAndSettle();
    expect(find.textContaining('SHA-256 ${(dati['pacchetti']['pacchetti'] as List).first['sha256']}'), findsOneWidget);
  });

  testWidgets('documenti attesi: l\'amministratore ne aggiunge uno', (tester) async {
    Map<String, dynamic>? mandato;
    await apri(tester, misura: const Size(1300, 1400), altro: (r) {
      if (r.method == 'POST') mandato = jsonDecode(r.body) as Map<String, dynamic>;
      return null;
    });
    await tester.tap(find.text('Documenti attesi'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Aggiungi'));
    await tester.pumpAndSettle();
    await tester.enterText(find.widgetWithText(TextField, 'Nome del documento'), 'Patto di integrità');
    await tester.pump();
    await tester.tap(find.widgetWithText(DropdownButtonFormField<String>, 'Fase'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('01_Istruttoria').last);
    await tester.pumpAndSettle();
    await tester.tap(find.text('Salva'));
    await tester.pumpAndSettle();
    expect((mandato!['fase'], mandato!['nome'], mandato!['obbligo'], mandato!['attivo']), ('01', 'Patto di integrità', 'regola', true));
  });

  testWidgets('cartella vuota e sola consultazione', (tester) async {
    final vuoto = jsonDecode(jsonEncode(dati['fascicolo'])) as Map<String, dynamic>;
    final s = (vuoto['sezioni'] as List).first as Map;
    s['documenti'] = 0;
    for (final f in s['fasi'] as List) {
      f['file'] = [];
    }
    await apri(tester, fascicolo: vuoto, sola: true);
    expect(find.textContaining('non ci sono documenti: mettili nelle cartelle delle fasi'), findsOneWidget);
    expect(tester.widget<FilledButton>(find.widgetWithText(FilledButton, 'Prepara un pacchetto')).onPressed, isNull);
  });

  testWidgets('telefono da 360 px: pagina e finestre', (tester) async {
    await apri(tester, misura: const Size(360, 740));
    expect(tester.takeException(), isNull);
    for (final pulsante in const ['Prepara un pacchetto', 'Pacchetti fatti', 'Documenti attesi']) {
      await tester.ensureVisible(find.text(pulsante).first);
      await tester.tap(find.text(pulsante).first);
      await tester.pumpAndSettle();
      expect(find.byType(AlertDialog), findsOneWidget, reason: pulsante);
      expect(tester.takeException(), isNull, reason: pulsante);
      await tester.tap(find.text(pulsante == 'Prepara un pacchetto' ? 'Annulla' : 'Chiudi'));
      await tester.pumpAndSettle();
    }
  });
}
