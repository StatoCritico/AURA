import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/energia/curve.dart';
import 'package:atti_pa/ui/energia/curve_grafico.dart';
import 'package:atti_pa/ui/energia/portali.dart';
import 'package:atti_pa/ui/patrimonio/navigazione.dart';
import 'package:atti_pa/ui/permessi.dart';
import 'package:atti_pa/util/scelta_file.dart';
import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// Energia → Curve di carico: consulta (grafico, copertura, importazione), accesso al portale con la pagina remota,
/// scarico con la pausa per il CAPTCHA, sola consultazione. Dati inventati.
const pod = 'IT001E00000001';
final png = base64Decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==');

class Finto {
  final richieste = <String>[];
  final input = <Map<String, dynamic>>[];
  final archivio = <String>[];
  Map<String, dynamic>? sessione;
  Map<String, dynamic>? lavoro;
  bool configurato = true;

  Future<http.Response> call(http.Request r) async {
    final p = r.url.path.replaceFirst('/api/v1/energia', '');
    richieste.add('${r.method} $p${r.url.hasQuery ? '?${r.url.query}' : ''}');
    http.Response json(Object? o, [int stato = 200]) =>
        http.Response.bytes(utf8.encode(jsonEncode(o)), stato, headers: {'content-type': 'application/json'});
    final multipart = (r.headers['content-type'] ?? '').startsWith('multipart');
    final corpo = r.body.isEmpty || multipart ? null : jsonDecode(r.body) as Map<String, dynamic>;
    switch ('${r.method} $p') {
      case 'GET /curve/punti':
        return json({
          'punti': [
            {'codice': pod, 'tipo': 'pod', 'descrizione': '', 'sede_id': 1, 'sede': '1ABC – Sede di prova', 'impianto_id': null, 'immette': true, 'tensione': 'MT',
              'grandezze': {'attiva_prelevata': {'primo': '2026-09', 'ultimo': '2026-10', 'mesi': 2, 'incompleti': 1}}},
            {'codice': 'IMP7', 'tipo': 'impianto', 'descrizione': 'Tetto di prova', 'sede_id': 1, 'sede': '1ABC – Sede di prova',
              'impianto_id': 7, 'grandezze': <String, Object>{}},
          ],
          'grandezze': [
            {'chiave': 'attiva_prelevata', 'etichetta': 'Attiva prelevata', 'unita': 'kWh'},
            {'chiave': 'attiva_immessa', 'etichetta': 'Attiva immessa', 'unita': 'kWh'},
            {'chiave': 'reattiva_prelevata', 'etichetta': 'Reattiva prelevata', 'unita': 'kvarh'},
            {'chiave': 'produzione', 'etichetta': 'Produzione', 'unita': 'kWh'},
          ],
          'ultimo_mese_chiuso': '2026-11',
        });
      case 'GET /curve/serie':
        return json({
          'unita': 'kWh', 'passo': 'ora', 'presenti': 92, 'attesi': 96, 'totale': 1234.5,
          'punti': [for (var h = 0; h < 24; h++) ['2026-10-01T${'$h'.padLeft(2, '0')}:00+02:00', h == 5 ? null : 10 + h]],
        });
      case 'GET /curve/copertura':
        return json({
          'mesi': [
            {'mese': '2026-09', 'stato': 'completo', 'presenti': 2880, 'attesi': 2880, 'totale': 5000.5, 'massimo': 12.5, 'potenza': 50, 'passo': 15, 'f1': 1.0,
              'f2': 2.0, 'f3': 3.0, 'fonte': 'e_distribuzione'},
            {'mese': '2026-10', 'stato': 'incompleto', 'presenti': 92, 'attesi': 2980, 'totale': 10, 'massimo': 1, 'f1': 1, 'f2': 1,
              'f3': 1, 'fonte': 'file'},
            {'mese': '2026-11', 'stato': 'mancante'},
          ],
        });
      case 'POST /curve/importa':
        final conferma = RegExp('name="conferma"\r\n\r\n1').hasMatch(utf8.decode(r.bodyBytes, allowMalformed: true));
        return json({
          'file': [{'file': 'ExportData_ottobre.csv', 'avvisi': <String>[]}],
          'mesi': [{'mese': '2026-10', 'esito': 'aggiornato', 'presenti': 2980, 'attesi': 2980, 'totale': 99.5, 'rettificati': 4}],
          'applicata': conferma,
        });
      case 'POST /curve/importa-archivio':
        final testo = utf8.decode(r.bodyBytes, allowMalformed: true);
        String campo(String n) => RegExp('name="$n"\r\n\r\n([^\r]*)').firstMatch(testo)?.group(1) ?? '';
        archivio.add('${campo('conferma')}|${campo('solo')}');
        Map<String, Object?> punto(String c, String? sede) => {'codice': c, 'sede': sede, 'tensione': sede == null ? null : 'MT', 'dal': '2018-01',
              'al': '2025-12', 'nuovi': 96, 'aggiornati': 0, 'invariati': 0, 'incompleti': 1, 'orari': 96,
              'avvisi': [if (sede == null) 'POD senza contatore in AURA']};
        final primo = campo('solo').isEmpty;
        return json({
          'punti': [primo ? punto(pod, '1ABC – Sede di prova') : punto('IT001E00000002', null)],
          'restanti': primo ? ['IT001E00000002'] : <String>[],
          'scartati': primo ? [{'file': 'x/letture.csv', 'motivo': 'letture mensili'}] : <Object>[],
          'applicata': campo('conferma') == '1',
        });
      case 'GET /portali/servizio':
        return json({
          'servizio': {'configurato': configurato, 'raggiungibile': configurato},
          'canali': [
            {'chiave': 'e_distribuzione', 'etichetta': 'e-distribuzione', 'automatico': true},
            {'chiave': 'acquirente_unico', 'etichetta': 'Portale Consumi', 'automatico': false},
          ],
        });
      case 'GET /portali/accesso':
        return json({'sessione': sessione});
      case 'POST /portali/accesso':
        sessione = {'canale': corpo!['canale'], 'stato': 'accesso', 'messaggio': 'Entra', 'raccolti': <Object>[]};
        return json({'sessione': sessione});
      case 'GET /portali/accesso/schermo':
        if (r.url.queryParameters['dopo'] == '1') return http.Response('', 204);
        return http.Response.bytes(png, 200, headers: {'content-type': 'image/jpeg', 'x-schermo-n': '1'});
      case 'POST /portali/accesso/input':
        input.add(corpo!);
        return http.Response('', 204);
      case 'GET /portali/lavori':
        return json({'lavori': <Object>[]});
      case 'POST /portali/lavori':
        lavoro = {'id': 3, 'stato': 'in_corso', 'fatti': 1, 'totale': 4, 'risultati': <Object>[], 'concluso': false, 'corpo': corpo};
        return json({...lavoro!, 'avvisi': <String>[]}, 201);
      case 'GET /portali/lavori/3':
        return json(lavoro);
      case 'POST /portali/lavori/3/riprendi':
        lavoro = {...lavoro!, 'stato': 'completato', 'fatti': 4, 'concluso': true, 'messaggio': null, 'risultati': [
          {'pod': pod, 'grandezza': 'attiva_prelevata', 'mese': '2026-10', 'esito': 'ok', 'presenti': 2980, 'attesi': 2980,
            'messaggio': 'in archivio c\'è Ento, fonte che prevale: 3 valori diversi non sostituiti'},
          {'pod': pod, 'grandezza': 'attiva_immessa', 'mese': '2026-11', 'esito': 'non_disponibile', 'messaggio': 'misure non disponibili'},
        ]};
        return json(lavoro);
    }
    return json({'detail': 'non previsto $p'}, 404);
  }
}

Future<void> apri(WidgetTester tester, Finto f, {String permesso = 'usa', List<FileScelto> file = const []}) async {
  tester.view.physicalSize = const Size(1500, 1300);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  addTearDown(PermessoScheda.azzera);
  final nav = NavigatorePatrimonio();
  addTearDown(nav.dispose);
  await tester.pumpWidget(MultiProvider(
    providers: [
      Provider<ApiClient>.value(value: ApiClient('http://prova', client: MockClient(f.call))),
      ChangeNotifierProvider<NavigatorePatrimonio>.value(value: nav),
    ],
    child: MaterialApp(
      locale: const Locale('it'),
      supportedLocales: const [Locale('it')],
      localizationsDelegates: GlobalMaterialLocalizations.delegates,
      home: Scaffold(body: PermessoScheda(soloConsultazione: permesso == 'mostra', child: CurvePagina(scegli: () async => file, scegliArchivio: () async => file.first))),
    ),
  ));
  await tester.pumpAndSettle();
}

Future<void> chiudi(WidgetTester tester) async {
  await tester.pumpWidget(const SizedBox());
  await tester.pump(const Duration(seconds: 5));
}

void main() {
  test('periodi, mesi e scala', () {
    expect(intervallo('settimana', DateTime(2026, 10, 25)), (DateTime(2026, 10, 19), DateTime(2026, 10, 25)));
    expect(intervallo('mese', DateTime(2026, 2, 10)), (DateTime(2026, 2, 1), DateTime(2026, 2, 28)));
    expect(ultimiMesi('2026-02', 4), ['2025-11', '2025-12', '2026-01', '2026-02']);
    expect([passoTondo(93), passoTondo(0.7), passoTondo(0)], [20, 0.2, 1]);
    final p = PuntoCurva.da(['2026-10-25T02:00+01:00', 1.5]);
    expect((p.inizio, p.solare), (DateTime(2026, 10, 25, 2), true)); // l'ora resta quella italiana, non del computer
  });

  testWidgets('Consulta: ultimo mese in archivio, grafico con i buchi, copertura, clic su un mese', (tester) async {
    final f = Finto();
    await apri(tester, f);
    expect(f.richieste, contains('GET /curve/serie?codice=$pod&grandezza=attiva_prelevata&dal=2026-10-01&al=2026-10-31'));
    expect(find.textContaining('Totale 1.234,5 kWh · mancano 4 intervalli su 96'), findsOneWidget);
    expect(find.byKey(const ValueKey('grafico-curva')), findsOneWidget);
    expect(find.text('Mancante'), findsOneWidget);
    expect(find.text('50'), findsOneWidget); // punta: 12,5 kWh in 15 minuti = 50 kW
    final mouse = await tester.createGesture(kind: PointerDeviceKind.mouse);
    await mouse.addPointer();
    addTearDown(mouse.removePointer);
    await mouse.moveTo(tester.getCenter(find.byKey(const ValueKey('grafico-curva'))));
    await tester.pump();
    expect(find.textContaining('kW medi'), findsOneWidget);
    await tester.tap(find.text('2026-09'));
    await tester.pumpAndSettle();
    expect(f.richieste, contains('GET /curve/serie?codice=$pod&grandezza=attiva_prelevata&dal=2026-09-01&al=2026-09-30'));
    await chiudi(tester);
  });

  testWidgets('uscire prima che arrivino i dati (o dopo un errore) non dà errori', (tester) async {
    // le sottoschede si costruiscono solo con i dati: il loro controllo non deve nascere nel dispose
    await tester.pumpWidget(MultiProvider(
      providers: [
        Provider<ApiClient>.value(value: ApiClient('http://api.test', client: MockClient((_) async => http.Response('', 503)))),
      ],
      child: const MaterialApp(home: Scaffold(body: CurvePagina())),
    ));
    await tester.pump();
    await tester.pump();
    expect(find.text('Riprova'), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
    expect(tester.takeException(), isNull);
  });

  testWidgets('Importa: anteprima, cambio del punto la annulla, conferma', (tester) async {
    final f = Finto();
    await apri(tester, f, file: [FileScelto('ExportData_ottobre.csv', Uint8List.fromList([1]))]);
    await tester.tap(find.byKey(const ValueKey('importa-curve')));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('conferma-curve')), findsNothing);
    await tester.tap(find.byKey(const ValueKey('anteprima-curve')));
    await tester.pumpAndSettle();
    expect(find.textContaining('4 valori già in archivio sostituiti'), findsOneWidget);
    await tester.enterText(find.byKey(const ValueKey('codice-curva')), 'IT001E00000009');
    await tester.pump();
    expect(find.byKey(const ValueKey('conferma-curve')), findsNothing);
    await tester.tap(find.byKey(const ValueKey('anteprima-curve')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('conferma-curve')));
    await tester.pumpAndSettle();
    expect(find.text('Curve archiviate'), findsOneWidget);
    await tester.tap(find.text('Chiudi'));
    await tester.pumpAndSettle();
    expect(f.richieste.where((r) => r == 'GET /curve/punti').length, 2);
    await chiudi(tester);
  });

  testWidgets('Importa più punti: il server risponde a pezzi, anteprima e poi conferma', (tester) async {
    final finto = Finto();
    await apri(tester, finto, file: [FileScelto('curve.zip', utf8.encode('PK'))]);
    await tester.tap(find.byKey(const ValueKey('importa-archivio')));
    await tester.pumpAndSettle();
    expect(finto.archivio, ['0|', '0|IT001E00000002']);
    expect(find.text('2 punti: 192 mesi nuovi, 0 aggiornati, 0 invariati'), findsOneWidget);
    expect(find.textContaining('POD senza contatore in AURA', findRichText: true), findsOneWidget);
    expect(find.text('1 file non usati'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('conferma-archivio')));
    await tester.pumpAndSettle();
    expect(finto.archivio.sublist(2), ['1|', '1|IT001E00000002']);
    expect(find.text('Curve archiviate'), findsOneWidget);
    await tester.tap(find.text('Chiudi'));
    await tester.pumpAndSettle();
    expect(finto.richieste.where((r) => r == 'GET /curve/punti').length, 2);
    // copertura di tutto l'archivio
    await tester.scrollUntilVisible(find.byKey(const ValueKey('tutti-mesi')), 200, scrollable: find.byType(Scrollable).first);
    await tester.tap(find.byKey(const ValueKey('tutti-mesi')));
    await tester.pumpAndSettle();
    expect(finto.richieste.last, contains('dal=2026-09'));
  });

  testWidgets('Accedi e scarica: pagina remota, clic e tasti, pausa per il CAPTCHA, ripresa', (tester) async {
    final f = Finto();
    await apri(tester, f);
    await tester.tap(find.text('Accedi'));
    await tester.pumpAndSettle();
    expect(find.textContaining('AURA non li chiede, non li salva'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('apri-e_distribuzione')));
    await tester.pumpAndSettle();
    final pagina = find.byKey(const ValueKey('pagina-portale'));
    await tester.tapAt(tester.getCenter(pagina));
    await tester.pump(const Duration(milliseconds: 400));
    await tester.sendKeyEvent(LogicalKeyboardKey.keyA, character: 'a');
    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    await tester.pump(const Duration(milliseconds: 50));
    expect(f.input, [
      {'tipo': 'clic', 'x': 640, 'y': 400},
      {'tipo': 'testo', 'testo': 'a'},
      {'tipo': 'tasto', 'tasto': 'Enter'},
    ]);
    f.sessione = {...f.sessione!, 'stato': 'pronta'};
    await tester.pump(const Duration(seconds: 4));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Scarica'));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('grandezza-produzione')), findsNothing);
    await tester.tap(find.byKey(const ValueKey('grandezza-attiva_immessa')));
    await tester.pump();
    await tester.tap(find.byKey(const ValueKey('solo-impianti'))); // suggerimento: solo i POD di sedi con impianti
    await tester.pump();
    expect(find.text('Scarica (1 POD)'), findsOneWidget);
    expect(find.textContaining('Attiva immessa: niente in archivio'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('scarica-curve')));
    await tester.pumpAndSettle();
    expect(f.lavoro!['corpo'], {
      'codici': [pod], 'grandezze': ['attiva_prelevata', 'attiva_immessa'], 'dal': '2025-06', 'al': '2026-11', 'solo_mancanti': true,
    });
    f.lavoro = {...f.lavoro!, 'stato': 'in_pausa', 'messaggio': 'Il portale chiede di confermare che sei una persona'};
    f.sessione = {...f.sessione!, 'stato': 'attesa'};
    await tester.pump(const Duration(seconds: 4));
    await tester.pumpAndSettle();
    expect(find.textContaining('sei una persona'), findsWidgets);
    expect(find.text('Vai alla pagina'), findsOneWidget);
    await tester.tap(find.text('Riprendi'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Completato: 4 di 4 mesi · 1 archiviati · 1 non ottenuti'), findsOneWidget);
    expect(find.text('$pod attiva immessa 2026-11: non disponibile – misure non disponibili'), findsOneWidget);
    expect(find.textContaining('3 valori diversi non sostituiti'), findsOneWidget);
    expect(f.richieste.where((r) => r == 'GET /curve/punti').length, 2); // a fine scarico l'archivio si rilegge
    await chiudi(tester);
  });

  testWidgets('Con «Mostra» si consulta soltanto; servizio non attivo spiegato', (tester) async {
    final f = Finto();
    await apri(tester, f, permesso: 'mostra');
    await tester.tap(find.byKey(const ValueKey('importa-curve')), warnIfMissed: false);
    await tester.pumpAndSettle();
    expect(find.byType(AlertDialog), findsNothing);
    expect(f.richieste.where((r) => r.contains('/portali/accesso')), isEmpty);
    await tester.tap(find.text('Accedi'));
    await tester.pumpAndSettle();
    expect(find.textContaining('serve il permesso «Usa»'), findsOneWidget);
    await chiudi(tester);
    PermessoScheda.azzera();
    await apri(tester, Finto()..configurato = false);
    await tester.tap(find.text('Accedi'));
    await tester.pumpAndSettle();
    expect(find.textContaining('non è attivo'), findsOneWidget);
    await chiudi(tester);
  });
}
