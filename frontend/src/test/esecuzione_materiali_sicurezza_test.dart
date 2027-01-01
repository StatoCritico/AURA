import 'dart:convert';
import 'dart:io';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/permessi.dart';
import 'package:atti_pa/ui/procedimento/esecuzione/documenti_comune.dart';
import 'package:atti_pa/ui/procedimento/esecuzione/materiali.dart';
import 'package:atti_pa/ui/procedimento/esecuzione/sicurezza.dart';
import 'package:atti_pa/ui/scarica_tabella.dart';
import 'package:atti_pa/util/scelta_file.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:intl/date_symbol_data_local.dart';
import 'package:provider/provider.dart';

/// Risposte vere dell'API sui dati di prova (api/tests/test_esecuzione_materiali_sicurezza_api.py con AURA_SCRIVI_DATI=1).
final Map<String, dynamic> dati = jsonDecode(File('test/dati/esecuzione_materiali_sicurezza.json').readAsStringSync()) as Map<String, dynamic>;

const m = '/api/v1/esecuzione/materiali', s = '/api/v1/esecuzione/sicurezza';

Object? _risposta(String p) => switch (p) {
      '$m/1' => dati['materiali'],
      '$m/5' => dati['materiali_vuoto'],
      '$m/1/cam' => dati['cam'],
      '$m/5/cam' => dati['cam_vuoto'],
      '$m/1/voci' => dati['voci'],
      '$s/1' => dati['sicurezza'],
      '$s/5' => dati['sicurezza_vuoto'],
      '$s/1/operatori' => dati['operatori'],
      _ => null,
    };

Future<List<http.Request>> apri(WidgetTester tester, Widget pagina, {Size misura = const Size(1200, 3000), http.Response? Function(http.Request)? altro}) async {
  await initializeDateFormatting('it');
  tester.view.physicalSize = misura;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final richieste = <http.Request>[];
  await tester.pumpWidget(Provider<ApiClient>.value(
    value: ApiClient('http://prova', client: MockClient((r) async {
      richieste.add(r);
      if (altro?.call(r) case final x?) return x;
      final corpo = r.method == 'GET' ? _risposta(r.url.path) : const {'fatto': true};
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

const telefono = Size(360, 740);

void main() {
  setUp(PermessoScheda.azzera);

  testWidgets('Materiali: vuoto spiega che cosa fare; con dati mostra che cosa manca e si scarica', (tester) async {
    await apri(tester, const MaterialiEsecuzione(contrattoId: '5'));
    expect(find.textContaining('Nessun materiale nel registro'), findsOneWidget);
    await apri(tester, const MaterialiEsecuzione(key: ValueKey(1), contrattoId: '1'));
    expect(find.textContaining('Tubo multistrato'), findsWidgets);
    expect(find.text('DoP e marcatura CE: manca'), findsOneWidget);
    expect(find.text('Decisione sull\'accettazione'), findsOneWidget);
    expect(find.byType(ScaricaTabella), findsNWidgets(2)); // registro e documenti del materiale
    expect(find.text('Da sistemare (1)'), findsOneWidget);
  });

  testWidgets('Materiali: la decisione si manda con chi, quando e la versione letta; l\'errore resta nella finestra', (tester) async {
    var conflitto = true;
    final richieste = await apri(tester, const MaterialiEsecuzione(contrattoId: '1'),
        altro: (r) => r.method == 'PUT' && conflitto ? http.Response(jsonEncode({'detail': 'ricarica la pagina'}), 409, headers: {'content-type': 'application/json'}) : null);
    await tester.tap(find.byTooltip('Azioni su Tubo multistrato'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Modifica o scrivi la decisione'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('In esame').last);
    await tester.pumpAndSettle();
    await tester.tap(find.text('Rifiutato').last);
    await tester.pumpAndSettle();
    await tester.enterText(find.widgetWithText(TextField, 'Motivo del rifiuto'), 'Manca la DoP');
    await tester.enterText(find.widgetWithText(TextField, 'Chi ha deciso'), 'Direttore dei lavori');
    await tester.tap(find.text('Salva'));
    await tester.pumpAndSettle();
    expect(find.textContaining('ricarica la pagina'), findsOneWidget);
    conflitto = false;
    await tester.tap(find.text('Salva'));
    await tester.pumpAndSettle();
    final corpo = jsonDecode(richieste.lastWhere((r) => r.method == 'PUT').body) as Map;
    expect((corpo['esito'], corpo['motivo'], corpo['deciso_da'], corpo['versione']), ('rifiutato', 'Manca la DoP', 'Direttore dei lavori', 1));
    expect(corpo.containsKey('voce'), isFalse); // la voce collegata non si tocca
    expect(find.byType(AlertDialog), findsNothing);
  });

  testWidgets('Materiali: si collega una voce di computo', (tester) async {
    final richieste = await apri(tester, const MaterialiEsecuzione(contrattoId: '1'));
    await tester.tap(find.text('Aggiungi materiale'));
    await tester.pumpAndSettle();
    expect(tester.widget<FilledButton>(find.widgetWithText(FilledButton, 'Salva')).onPressed, isNull);
    await tester.enterText(find.widgetWithText(TextField, 'Materiale o componente'), 'Valvola');
    await tester.tap(find.text('Collega una voce'));
    await tester.pumpAndSettle();
    await tester.tap(find.textContaining('B02 – ').last);
    await tester.pumpAndSettle();
    await tester.tap(find.text('Salva'));
    await tester.pumpAndSettle();
    final corpo = jsonDecode(richieste.lastWhere((r) => r.method == 'POST').body) as Map;
    expect(corpo['voce'], {'tipo': 'bozza', 'id': 'bozza-1', 'numero': 2});
  });

  testWidgets('Un documento si carica con tipo e file', (tester) async {
    final richieste = await apri(
        tester,
        Builder(
          builder: (c) => TextButton(
            onPressed: () => showDialog<bool>(
                context: c, builder: (_) => FinestraDocumento(tipi: const {'dop': 'DoP'}, indirizzo: '$m/1/registro/x/documenti', scegli: (_) async => FileScelto('dop.pdf', Uint8List.fromList([37, 80])))),
            child: const Text('apri'),
          ),
        ));
    await tester.tap(find.text('apri'));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('scegli-file')));
    await tester.pumpAndSettle();
    expect(find.text('dop.pdf'), findsOneWidget);
    await tester.tap(find.text('Salva'));
    await tester.pumpAndSettle();
    expect(richieste.single.body, allOf(contains('name="tipo"'), contains('filename="dop.pdf"'), isNot(contains('name="scadenza"'))));
  });

  testWidgets('CAM: prima si sceglie l\'edizione, poi i criteri con percentuale; il non applicabile vuole il motivo', (tester) async {
    var richieste = await apri(tester, const MaterialiEsecuzione(contrattoId: '5'));
    await tester.tap(find.text('Criteri ambientali (CAM)'));
    await tester.pumpAndSettle();
    expect(find.text('Usa questa edizione'), findsNWidgets(2));
    expect(find.textContaining('tutti confrontati con il decreto'), findsOneWidget);
    expect(find.textContaining('13 non ancora confrontati con il decreto'), findsOneWidget);
    await tester.tap(find.text('Usa questa edizione').first);
    await tester.pumpAndSettle();
    expect(jsonDecode(richieste.lastWhere((r) => r.method == 'PUT').body), {'edizione': '2025', 'motivo': null, 'versione': 0});

    richieste = await apri(tester, const MaterialiEsecuzione(key: ValueKey(1), contrattoId: '1'), misura: const Size(1200, 6000));
    await tester.tap(find.text('Criteri ambientali (CAM)'));
    await tester.pumpAndSettle();
    final a = dati['cam']['avanzamento'] as Map;
    expect(find.text('Completato ${a['percentuale']}%: ${a['fatti']} criteri su ${a['totale']}'), findsOneWidget);
    expect(find.textContaining('non sono ancora stati confrontati'), findsNothing);
    expect(find.textContaining('Letto il 31/12/2026'), findsOneWidget);
    await tester.tap(find.byKey(const Key('criterio-2.5.2')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('No'));
    await tester.pumpAndSettle();
    await tester.enterText(find.widgetWithText(TextField, 'Perché non si applica'), 'Nessuno scavo');
    await tester.tap(find.text('Salva'));
    await tester.pumpAndSettle();
    final put = richieste.lastWhere((r) => r.method == 'PUT');
    expect(put.url.path, '$m/1/cam/criteri/2.5.2');
    expect(jsonDecode(put.body), {'applicabile': false, 'motivo': 'Nessuno scavo', 'verificato': false, 'prova': null, 'prova_documento_id': null, 'versione': 0});
  });

  testWidgets('CAM: i criteri non confrontati con il decreto si dicono', (tester) async {
    final primo = (dati['cam']['criteri'] as List).first as Map;
    primo['da_verificare'] = true;
    addTearDown(() => primo['da_verificare'] = false);
    await apri(tester, const MaterialiEsecuzione(contrattoId: '1'), misura: const Size(1200, 6000));
    await tester.tap(find.text('Criteri ambientali (CAM)'));
    await tester.pumpAndSettle();
    expect(find.textContaining('1 criteri non sono ancora stati confrontati'), findsOneWidget);
  });

  testWidgets('Sicurezza: regole con motivo, imprese con problemi in evidenza, notifica con ciò che manca', (tester) async {
    await apri(tester, const SicurezzaEsecuzione(contrattoId: '5'));
    expect(find.textContaining('Non verificabile: manca un dato'), findsNWidgets(4));
    expect(find.textContaining('Nessuna impresa registrata'), findsOneWidget);
    await apri(tester, const SicurezzaEsecuzione(key: ValueKey(1), contrattoId: '1'), misura: const Size(1200, 4000));
    expect(find.text('Serve la notifica preliminare? Sì'), findsOneWidget);
    expect(find.text('POS: manca'), findsOneWidget);
    expect(find.textContaining('va aggiornata'), findsOneWidget);
    expect(find.textContaining('€'), findsWidgets);
    expect(find.byTooltip('PDF da firmare'), findsOneWidget);
  });

  testWidgets('Sicurezza: impresa dall\'archivio con esenzione dalla patente', (tester) async {
    final richieste = await apri(tester, const SicurezzaEsecuzione(contrattoId: '1'), misura: const Size(1200, 4000));
    await tester.tap(find.text('Aggiungi impresa'));
    await tester.pumpAndSettle();
    await tester.enterText(find.widgetWithText(TextField, 'Nome o partita IVA'), 'edil');
    await tester.tap(find.byTooltip('Cerca'));
    await tester.pumpAndSettle();
    await tester.tap(find.textContaining('Edilcostruzioni Romagna S.r.l., 01234567890').last);
    await tester.pumpAndSettle();
    await tester.tap(find.text('Ha la patente, o si deve controllare'));
    await tester.pumpAndSettle();
    await tester.tap(find.textContaining('Attestazione SOA in classifica').last);
    await tester.pumpAndSettle();
    expect(find.widgetWithText(TextField, 'Crediti'), findsNothing);
    await tester.tap(find.text('Salva'));
    await tester.pumpAndSettle();
    final corpo = jsonDecode(richieste.lastWhere((r) => r.method == 'POST').body) as Map;
    expect((corpo['operatore_id'], corpo['ruolo'], corpo['patente_esenzione'], corpo['patente_punteggio']), (1, 'subappaltatrice', 'soa_iii', null));
  });

  testWidgets('Sicurezza: i dati del cantiere mandano solo ciò che è scritto; un numero sbagliato si dice', (tester) async {
    final richieste = await apri(tester, const SicurezzaEsecuzione(contrattoId: '1'), misura: const Size(1200, 4000));
    await tester.tap(find.text('Dati del cantiere'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Se vuoto, dal contratto:'), findsWidgets);
    await tester.enterText(find.widgetWithText(TextField, 'Uomini-giorno presunti'), 'mille');
    await tester.tap(find.text('Salva'));
    await tester.pumpAndSettle();
    expect(find.textContaining('numero intero'), findsOneWidget);
    await tester.enterText(find.widgetWithText(TextField, 'Uomini-giorno presunti'), '1000');
    await tester.tap(find.text('Salva'));
    await tester.pumpAndSettle();
    final corpo = jsonDecode(richieste.lastWhere((r) => r.method == 'PUT').body) as Map;
    expect((corpo['uomini_giorno'], corpo['natura_opera'], corpo['versione']), (1000, null, 2));
    expect((corpo['soggetti'] as Map)['cse'], {'nome': null, 'indirizzo': null});
  });

  testWidgets('A 360 pixel tutto ci sta, finestre comprese', (tester) async {
    for (final (i, pagina) in const [
      MaterialiEsecuzione(contrattoId: '1'),
      MaterialiEsecuzione(contrattoId: '5'),
      SicurezzaEsecuzione(contrattoId: '1'),
      SicurezzaEsecuzione(contrattoId: '5'),
    ].indexed) {
      await apri(tester, KeyedSubtree(key: ValueKey(i), child: pagina), misura: telefono);
      expect(tester.takeException(), isNull, reason: '$i');
      for (var n = 0; n < 12; n++) {
        await tester.drag(find.byType(ListView).first, const Offset(0, -500));
        await tester.pumpAndSettle();
        expect(tester.takeException(), isNull, reason: '$i scorrendo');
      }
    }
    await apri(tester, const MaterialiEsecuzione(key: ValueKey('cam'), contrattoId: '1'), misura: telefono);
    await tester.tap(find.text('Aggiungi materiale'));
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
    await tester.tap(find.text('Annulla'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Criteri ambientali (CAM)'));
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
    await tester.scrollUntilVisible(find.byKey(const Key('criterio-2.1.1')), 200, scrollable: find.byType(Scrollable).last);
    await tester.ensureVisible(find.byKey(const Key('criterio-2.1.1')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('criterio-2.1.1')));
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
    await tester.tap(find.text('Annulla'));
    await tester.pumpAndSettle();
    await apri(tester, const SicurezzaEsecuzione(key: ValueKey('s'), contrattoId: '1'), misura: telefono);
    await tester.scrollUntilVisible(find.text('Dati del cantiere'), 100, scrollable: find.byType(Scrollable).first);
    await tester.ensureVisible(find.text('Dati del cantiere'));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(FilledButton, 'Dati del cantiere'));
    await tester.pumpAndSettle();
    expect(find.text('Notifica inviata il', skipOffstage: false), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('Con «Mostra» si guarda e basta', (tester) async {
    await apri(tester, const PermessoScheda(soloConsultazione: true, voce: 'procedimento.esecuzione', child: MaterialiEsecuzione(contrattoId: '1')));
    await tester.tap(find.text('Aggiungi materiale'), warnIfMissed: false);
    await tester.pumpAndSettle();
    expect(find.byType(AlertDialog), findsNothing);
  });
}
