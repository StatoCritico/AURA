import 'dart:convert';
import 'dart:io';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/archivi/protocollo.dart';
import 'package:atti_pa/ui/procedimento/corrispondenza.dart';
import 'package:atti_pa/ui/procedimento/procedimento_api.dart';
import 'package:atti_pa/ui/procedimento/procedimento_page.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:intl/date_symbol_data_local.dart';
import 'package:provider/provider.dart';

/// Risposte vere dell'API sui dati di prova (api/tests/test_procedimento_api.py).
final Map<String, dynamic> dati = jsonDecode(File('test/dati/procedimento.json').readAsStringSync()) as Map<String, dynamic>;

Object? _risposta(http.Request r) {
  final p = r.url.path;
  if (p == '/api/v1/procedimento/contratti') return dati['contratti'];
  if (p == '/api/v1/corrispondenza') return dati[r.url.queryParameters.containsKey('contratto_id') ? 'corrispondenza' : 'corrispondenza_tutti'];
  if (p == '/api/v1/protocollo/stato') return dati['protocollo_stato'];
  if (p == '/api/v1/protocollo/impostazioni') return dati['protocollo_impostazioni'];
  if (p == '/api/v1/procedimento/4/collegamenti') return dati['incarico'];
  return dati[p.replaceFirst('/api/v1/procedimento/1/', '')];
}

Future<List<String>> apri(WidgetTester tester, Widget pagina, {Size misura = const Size(1500, 1100), Object? Function(http.Request)? altro}) async {
  await initializeDateFormatting('it');
  tester.view.physicalSize = misura;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final richieste = <String>[];
  await tester.pumpWidget(Provider<ApiClient>.value(
    value: ApiClient('http://prova', client: MockClient((r) async {
      richieste.add('${r.method} ${r.url.path}${r.url.hasQuery ? '?${r.url.query}' : ''}${r.body.isEmpty ? '' : ' ${r.body}'}');
      final corpo = altro?.call(r) ?? _risposta(r);
      return http.Response(jsonEncode(corpo ?? {'detail': 'manca ${r.url}'}), corpo == null ? 404 : 200, headers: {'content-type': 'application/json; charset=utf-8'});
    })),
    child: MaterialApp(
      localizationsDelegates: GlobalMaterialLocalizations.delegates,
      supportedLocales: const [Locale('it')],
      home: Scaffold(body: pagina),
    ),
  ));
  await tester.pumpAndSettle();
  return richieste;
}

void main() {
  testWidgets('senza contratto: si sceglie dall\'elenco, poi la tabella delle fasi con i flag e il contenuto', (tester) async {
    final richieste = await apri(tester, const ProcedimentoPage(scheda: 'Fasi'));
    expect(find.text('Scegli un contratto per vederne il procedimento.'), findsOneWidget);
    await tester.tap(find.text('Scegli'));
    await tester.pumpAndSettle();
    expect(find.text('25L07 - Sostituzione caldaia della sede di Riccione'), findsOneWidget);
    expect(find.byType(ListTile), findsNWidgets(2)); // solo i lavori: niente servizi, utenze e incarichi
    await tester.enterText(find.byType(TextField), 'caldaia riccione');
    await tester.pumpAndSettle();
    expect(find.byType(ListTile), findsNWidgets((dati['contratti'] as List).where((c) => c['lavori'] == true && '${c['etichetta']}'.contains('caldaia')).length));
    await tester.tap(find.text('25L07 - Sostituzione caldaia della sede di Riccione'));
    await tester.pumpAndSettle();
    expect(richieste.last, 'GET /api/v1/procedimento/1/fasi');
    expect(find.text('Serve'), findsOneWidget);
    expect(find.text('Saltata'), findsWidgets);
    expect(find.textContaining('09_Atto'), findsOneWidget); // cartella che non è una fase
    await tester.scrollUntilVisible(find.byKey(const Key('fase-54')), 200, scrollable: find.byType(Scrollable).last);
    await tester.tap(find.byKey(const Key('fase-54')));
    await tester.pumpAndSettle();
    expect(find.text('Certificato ultimazione 2025-09-30.pdf'), findsOneWidget);
    expect(find.text('Segna come da fare'), findsOneWidget);
  });

  testWidgets('le fasi vuote non necessarie non compaiono finché non si chiedono', (tester) async {
    final fasi = (dati['fasi']['fasi'] as List).cast<Map<String, dynamic>>();
    final vuote = [for (final f in fasi) if (f['stato'] == 'NON_NECESSARIA' && f['documenti'] == 0 && f['atti'] == 0) f];
    expect(vuote, isNotEmpty);
    await apri(tester, const ProcedimentoPage(contrattoId: '1', scheda: 'Fasi'), misura: const Size(1500, 6000));
    for (final f in vuote) {
      expect(find.byKey(Key('fase-${f['codice']}')), findsNothing);
    }
    await tester.tap(find.text('Mostra le non necessarie'));
    await tester.pumpAndSettle();
    expect(find.byKey(Key('fase-${vuote.first['codice']}')), findsOneWidget);
  });

  testWidgets('«Non è necessaria» chiede il motivo e lo manda', (tester) async {
    Map<String, dynamic>? mandato;
    await apri(tester, const ProcedimentoPage(contrattoId: '1', scheda: 'Fasi'), altro: (r) {
      if (r.method != 'PUT') return null;
      mandato = jsonDecode(r.body) as Map<String, dynamic>;
      return dati['fasi/20'];
    });
    await tester.scrollUntilVisible(find.byKey(const Key('fase-20')), 200, scrollable: find.byType(Scrollable).last);
    await tester.tap(find.byKey(const Key('fase-20')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Non è necessaria'));
    await tester.pumpAndSettle();
    expect(tester.widget<FilledButton>(find.widgetWithText(FilledButton, 'Salva')).onPressed, isNull);
    await tester.enterText(find.byType(TextField), 'Già fatti per l\'accordo quadro');
    await tester.pump();
    await tester.tap(find.text('Salva'));
    await tester.pumpAndSettle();
    expect(mandato, {'necessaria': false, 'completata': null, 'motivo': 'Già fatti per l\'accordo quadro'});
  });

  testWidgets('Quadro economico è la prima scheda; Riepilogo e Revisione prezzi hanno la loro ricerca del contratto', (tester) async {
    expect([for (final v in ProcedimentoPage.voci) v.$2],
        ['Quadro economico', 'Collegamenti', 'Fasi', 'Attività', 'Corrispondenza', 'Protocollo', 'Revisione prezzi', 'Riepilogo', 'Esecuzione', 'CRE e collaudo', 'Fascicolo dell\'opera']);
    final richieste = await apri(tester, const ProcedimentoPage(contrattoId: '1'), altro: (r) => r.url.path.endsWith('/contratti/1/quadro')
        ? {'quadri': [], 'tipi': {'lavori': 'Lavori'}, 'fasi': {'iniziale': 'Iniziale'}, 'fonti': {}, 'tipo_predefinito': 'lavori'}
        : null);
    expect(richieste.last, 'GET /api/v1/contabilita/contratti/1/quadro');
    expect(find.textContaining('non ha ancora un quadro economico'), findsOneWidget);
    expect(find.text('Cambia'), findsNothing); // la barra del contratto sarebbe un doppione
  });

  testWidgets('tutte le schede si aprono, su schermo grande e su telefono', (tester) async {
    for (final misura in const [Size(1500, 1100), Size(390, 844)]) {
      for (final (scheda, testo) in const [
        ('Attività', 'Fasi saltate:'),
        ('Corrispondenza', 'Aggiorna ora'),
        ('Protocollo', 'Collegamento'),
        ('CRE e collaudo', 'Lo emette il direttore dei lavori'),
        ('Collegamenti', 'Scegli i ruoli da vedere'),
      ]) {
        await apri(tester, ProcedimentoPage(key: ValueKey('$scheda$misura'), contrattoId: '1', scheda: scheda), misura: misura);
        expect(find.textContaining(testo), findsWidgets, reason: '$scheda $misura');
        expect(tester.takeException(), isNull, reason: '$scheda $misura');
      }
    }
  });

  testWidgets('Attività: per fase mostra la fase saltata al suo posto', (tester) async {
    await apri(tester, const ProcedimentoPage(contrattoId: '1', scheda: 'Attività'));
    expect(find.text('Modulo RUP 2025-03-01'), findsOneWidget);
    await tester.tap(find.text('Per fase'));
    await tester.pumpAndSettle();
    expect(find.text('Saltata'), findsWidgets);
  });

  testWidgets('Corrispondenza: filtri, risposta collegata, correzione dei soli campi cambiati', (tester) async {
    final riga = (dati['corrispondenza']['righe'] as List).first as Map<String, dynamic>;
    final elenco = {
      ...dati['corrispondenza'] as Map<String, dynamic>,
      'righe': [
        riga,
        {...riga, 'id': 2, 'verso': 'E', 'data': '2026-03-05', 'data_testo': '05/03/2026', 'protocollo': '1100/2026', 'numero': 1100, 'oggetto': 'Riscontro', 'in_risposta_a': riga['id'], 'da_verificare': true},
      ],
    };
    final richieste = await apri(tester, const CorrispondenzaProcedimento(contrattoId: '1'), altro: (r) => r.method == 'PUT' ? riga : r.url.path == '/api/v1/corrispondenza' ? elenco : null);
    expect(find.text('Ingresso'), findsWidgets);
    expect(find.descendant(of: find.byKey(const Key('lettera-2')), matching: find.text('1000/2026')), findsOneWidget); // in risposta a
    await tester.tap(find.widgetWithText(ChoiceChip, 'Uscita (1)'));
    await tester.pumpAndSettle();
    expect(richieste.last, contains('verso=U'));
    await tester.tap(find.descendant(of: find.byKey(const Key('lettera-2')), matching: find.byIcon(Icons.edit_outlined)));
    await tester.pumpAndSettle();
    await tester.enterText(find.widgetWithText(TextField, 'Mittente o destinatario'), 'Edilcostruzioni');
    await tester.tap(find.text('Salva'));
    await tester.pumpAndSettle();
    expect(richieste.where((r) => r.startsWith('PUT')).single, 'PUT /api/v1/corrispondenza/2 {"corrispondente":"Edilcostruzioni"}');
  });

  testWidgets('CRE: «Redigi» crea la bozza con modello, contratto e fase', (tester) async {
    String? mandato;
    await apri(tester, const ProcedimentoPage(contrattoId: '1', scheda: 'CRE e collaudo'), misura: const Size(1500, 2600), altro: (r) {
      if (r.url.path == '/api/v1/bozze') mandato = r.body;
      return null; // 404: l'errore si mostra e la pagina resta
    });
    await tester.tap(find.textContaining('Redigi:'));
    await tester.pump();
    await tester.pump();
    expect(jsonDecode(mandato!), {'modello_id': isNotNull, 'contratto_id': '1', 'fase_id': isNotNull});
  });

  testWidgets('Collegamenti: scelta dei ruoli e nuovo collegamento; dall\'incarico si torna ai lavori', (tester) async {
    final richieste = await apri(tester, const ProcedimentoPage(contrattoId: '1', scheda: 'Collegamenti'), misura: const Size(1500, 2600), altro: (r) => r.method == 'POST' ? <String, dynamic>{} : null);
    await tester.tap(find.widgetWithText(FilterChip, 'Direttore dei lavori (1)'));
    await tester.pumpAndSettle();
    expect(find.byType(Card), findsOneWidget);
    expect(find.text('Studio Tecnico Rossi'), findsOneWidget);
    await tester.tap(find.byTooltip('Collega: Direttore dei lavori'));
    await tester.pumpAndSettle();
    final primo = (dati['collegamenti/candidati'] as List).first as Map;
    await tester.tap(find.textContaining('${primo['codice']} – ').last);
    await tester.pump();
    await tester.tap(find.widgetWithText(FilledButton, 'Collega'));
    await tester.pumpAndSettle();
    expect(richieste.where((r) => r.startsWith('POST')).single,
        'POST /api/v1/procedimento/1/collegamenti {"tipo_ruolo":"Direttore dei lavori","contratto_id":${primo['id']}}');
    await tester.tap(find.text('Studio Tecnico Rossi'));
    await tester.pumpAndSettle();
    expect(find.text('Lavori collegati a questo incarico'), findsOneWidget);
  });

  testWidgets('Server MCP → Protocollo: il CID si manda e non si rilegge', (tester) async {
    final richieste = await apri(tester, const SingleChildScrollView(child: ProtocolloPanel()), altro: (r) => r.method == 'POST' ? {'ok': false, 'errore': 'Il servizio non risponde'} : null);
    await tester.enterText(find.widgetWithText(TextField, 'Connessione (CID)'), 'segreto');
    await tester.tap(find.text('Salva e prova'));
    await tester.pumpAndSettle();
    expect(richieste.where((r) => r.startsWith('PUT')).single, contains('"cid":"segreto"'));
    expect(find.text('segreto'), findsNothing);
    expect(find.text('Il servizio non risponde'), findsOneWidget);
  });

  test('importi scritti all\'italiana', () {
    expect(leggiImporto('95.000,50 €'), 95000.5);
    expect(leggiImporto('95.000'), 95000);
    expect(leggiImporto('95000.50'), 95000.5);
    expect(leggiImporto('-1.200,00'), -1200);
    expect(leggiImporto('abc'), isNull);
  });
}
