import 'dart:convert';
import 'dart:typed_data';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/procedimento/esecuzione/verbali.dart';
import 'package:atti_pa/ui/procedimento/esecuzione/verbali_dettaglio.dart';
import 'package:atti_pa/ui/procedimento/esecuzione/verbali_finestra.dart';
import 'package:atti_pa/ui/scarica_tabella.dart';
import 'package:atti_pa/util/scelta_file.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:intl/date_symbol_data_local.dart';
import 'package:provider/provider.dart';

const base = '/api/v1/esecuzione/verbali/1';

Map<String, dynamic> verbale(String id, {String tipo = 'consegna', String nome = 'Consegna', String? modalita = 'totale', String stato = 'registrato', Map<String, dynamic> altro = const {}}) => {
      'id': id, 'tipo': tipo, 'tipo_nome': nome, 'modalita': modalita, 'modalita_nome': modalita == null ? null : 'Totale', 'numero': 1, 'data': '2026-01-07',
      'oggetto': 'Verbale di prova', 'testo': null, 'motivo': null, 'riferimento': null, 'giorni': null, 'nuovo_termine': null, 'sospensione_id': null, 'firmatari': <dynamic>[],
      'fase': '47', 'stato': stato, 'stato_nome': '${stato[0].toUpperCase()}${stato.substring(1)}', 'motivo_annullamento': null, 'ordine_id': null, 'ordine': null,
      'firmato': null, 'firme': <dynamic>[], 'documento': null, 'giornale_id': null, 'giornale': null, 'norma': null, 'da_completare': 0, 'versione': 1, ...altro,
    };

Map<String, dynamic> pagina({List<Map<String, dynamic>> verbali = const [], Map<String, dynamic> termini = const {}, Map<String, dynamic> altro = const {}}) => {
      'contratto': {'id': '1', 'codice': '26L01', 'titolo': 'Prova', 'lavori': true}, 'termini_ordini': <String, dynamic>{}, 'verbali': verbali, 'controlli': <dynamic>[],
      'termini': {
        'consegna': null, 'durata_giorni': null, 'giorni_sospensione': 0, 'giorni_proroga': 0, 'sospeso_dal': null, 'parziale_dal': null, 'scadenza': null, 'ultimazione': null,
        'avvisi': ['Manca la consegna: senza, la scadenza non si calcola'], 'fonti': <String, dynamic>{}, 'giorni': null, 'finiti': false, 'scadenza_provvisoria': null, ...termini,
      },
      'da_riportare': <dynamic>[], 'puo_riportare': true, 'ordini': <dynamic>[], 'durata_scrivibile': true, 'cartella_trovata': true, 'avvisi': <dynamic>[], 'modificabile': true,
      'tipi': [
        {'codice': 'consegna', 'nome': 'Consegna', 'fase': '47', 'norma': null, 'modalita': [{'codice': 'totale', 'nome': 'Totale'}, {'codice': 'parziale', 'nome': 'Parziale'}]},
        {'codice': 'sospensione', 'nome': 'Sospensione', 'fase': '53', 'norma': 'art. 121', 'modalita': [{'codice': 'totale', 'nome': 'Totale'}]},
        {'codice': 'ripresa', 'nome': 'Ripresa', 'fase': '53', 'norma': null, 'modalita': <dynamic>[]},
        {'codice': 'ordine_servizio', 'nome': 'Ordine di servizio', 'fase': '48', 'norma': null, 'modalita': <dynamic>[]},
      ],
      ...altro,
    };

/// Apre [widget]; restituisce le richieste fatte («POST /percorso corpo»).
Future<List<String>> apri(WidgetTester tester, Widget Function(ApiClient) widget, Object? Function(http.Request) risposta, {Size misura = const Size(1300, 1400)}) async {
  await initializeDateFormatting('it');
  tester.view.physicalSize = misura;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final richieste = <String>[];
  final api = ApiClient('http://prova', client: MockClient((r) async {
    final multipart = r.headers['content-type']?.startsWith('multipart') ?? false;
    richieste.add('${r.method} ${r.url.path}${multipart ? ' (file)' : r.body.isEmpty ? '' : ' ${r.body}'}');
    if (r.url.path.endsWith('/giornale')) return http.Response('{"pagina": null}', 200, headers: {'content-type': 'application/json'});
    final corpo = risposta(r);
    return http.Response(jsonEncode(corpo ?? {'detail': 'Errore di prova'}), corpo == null ? 422 : 200, headers: {'content-type': 'application/json; charset=utf-8'});
  }));
  await tester.pumpWidget(Provider<ApiClient>.value(
    value: api,
    child: MaterialApp(
      localizationsDelegates: GlobalMaterialLocalizations.delegates,
      supportedLocales: const [Locale('it')],
      home: Scaffold(body: widget(api)),
    ),
  ));
  await tester.pumpAndSettle();
  return richieste;
}

Widget registro(ApiClient _) => const VerbaliEsecuzione(contrattoId: '1');

void main() {
  testWidgets('vuota: dice che cosa fare e chiede la durata', (tester) async {
    final r = await apri(tester, registro, (r) => pagina(termini: r.method == 'PUT' ? {'durata_giorni': 120} : const {}));
    expect(find.textContaining('Non c\'è ancora nessun verbale'), findsOneWidget);
    expect(find.text('Non calcolabile'), findsOneWidget);
    await tester.enterText(find.byKey(const Key('durata')), 'tanti');
    await tester.tap(find.text('Scrivi nel contratto'));
    await tester.pumpAndSettle();
    expect(r.where((x) => x.startsWith('PUT')), isEmpty);
    await tester.enterText(find.byKey(const Key('durata')), '120');
    await tester.tap(find.text('Scrivi nel contratto'));
    await tester.pumpAndSettle();
    expect(r.last, 'PUT $base/durata {"giorni":120}');
    expect(find.text('120 giorni'), findsOneWidget);
    expect(find.byKey(const Key('durata')), findsNothing);
  });

  for (final misura in const [Size(1300, 1400), Size(360, 740)]) {
    testWidgets('con dati a ${misura.width.toInt()} px: termini, avvisi, date da riportare, elenco e scarica', (tester) async {
      Map<String, dynamic> dati(bool riportate) => pagina(
            verbali: [verbale('a'), verbale('b', tipo: 'ordine_servizio', nome: 'Ordine di servizio', modalita: null, stato: 'bozza')],
            termini: {'consegna': '2026-01-07', 'durata_giorni': 100, 'scadenza': '2026-04-17', 'giorni': -3, 'fonti': {'consegna': 'verbale'}, 'avvisi': <dynamic>[]},
            altro: {
              'controlli': [{'livello': 'errore', 'testo': 'Ripresa n. 1: non c\'è una sospensione aperta', 'verbale_id': 'a', 'norma': null}],
              'da_riportare': riportate ? <dynamic>[] : [{'campo': 'data_consegna', 'nome': 'Consegna', 'attuale': null, 'proposto': '2026-01-07'}],
            },
          );
      final r = await apri(tester, registro, (r) => dati(r.method == 'POST'), misura: misura);
      expect(find.text('In ritardo di'), findsOneWidget);
      expect(find.text('3 giorni'), findsOneWidget);
      await tester.scrollUntilVisible(find.text('Riporta le date scelte'), 100, scrollable: find.byType(Scrollable).first);
      await tester.tap(find.text('Riporta le date scelte'));
      await tester.pumpAndSettle();
      expect(r.last, 'POST $base/riporta {"campi":[{"campo":"data_consegna","attuale":null,"proposto":"2026-01-07"}]}');
      expect(find.text('Riporta le date scelte'), findsNothing);
      expect(find.textContaining('non c\'è una sospensione aperta'), findsOneWidget);
      await tester.scrollUntilVisible(find.byKey(const Key('verbale-b')), 200, scrollable: find.byType(Scrollable).first);
      expect(find.byType(ScaricaTabella), findsWidgets);
      await tester.tap(find.byKey(const Key('verbale-b')));
      await tester.pumpAndSettle();
      expect(find.text('Registra'), findsOneWidget);
      expect(find.textContaining('file firmato non c\'è'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('solo lettura: contratto di un altro', (tester) async {
    await apri(tester, registro, (r) => pagina(altro: {'modificabile': false}));
    expect(tester.widget<FilledButton>(find.byKey(const Key('registra-verbale'))).onPressed, isNull);
    expect(find.textContaining('modifichi solo quelli dei tuoi contratti'), findsOneWidget);
    expect(find.byKey(const Key('durata')), findsNothing);
  });

  for (final misura in const [Size(1300, 1400), Size(360, 740)]) {
    testWidgets('registra a ${misura.width.toInt()} px: bozza, file e registrazione in fila', (tester) async {
      final r = await apri(
          tester,
          (api) => FinestraVerbale(
              api: VerbaliApi(api, '1'), pagina: pagina(), compila: false, scegli: () async => FileScelto('v.pdf', Uint8List.fromList([37, 80])), verbale: null),
          (r) => pagina(verbali: [verbale('n')])..['verbale'] = verbale('n', altro: {'versione': r.url.path.endsWith('/file') ? 2 : 1}),
          misura: misura);
      expect(find.text('Compila un verbale'), findsNothing);
      await tester.enterText(find.widgetWithText(TextField, 'Data'), '99/99/2026');
      await tester.tap(find.text('Registra'));
      await tester.pumpAndSettle();
      expect(find.textContaining('Scrivi la data'), findsOneWidget);
      await tester.enterText(find.widgetWithText(TextField, 'Data'), '07/01/2026');
      await tester.ensureVisible(find.text('Scegli il file firmato'));
      await tester.tap(find.text('Scegli il file firmato'));
      await tester.pumpAndSettle();
      expect(find.text('v.pdf'), findsOneWidget);
      await tester.tap(find.text('Registra'));
      await tester.pumpAndSettle();
      final scritture = [for (final x in r) if (x.startsWith('POST')) x];
      expect(scritture.length, 3);
      expect(scritture[0], contains('"tipo":"consegna","modalita":"totale"'));
      expect(scritture[0], contains('"data":"2026-01-07"'));
      expect(scritture[1], 'POST $base/verbali/n/file (file)');
      expect(scritture[2], 'POST $base/verbali/n/registra {"versione":2}');
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('compila: il testo arriva da AURA e dice che cosa manca; un errore resta nella finestra', (tester) async {
    await apri(
        tester,
        (api) => FinestraVerbale(api: VerbaliApi(api, '1'), pagina: pagina(), compila: true),
        (r) => r.url.path.endsWith('/componi')
            ? {'titolo': 'T', 'testo': 'Il giorno 07/01/2026 presso [[luogo]]', 'mancanti': ['luogo'], 'chiave': 'consegna.totale', 'partenza': 'x {{luogo}}', 'testo_ente': false}
            : null);
    expect(find.text('Registra'), findsNothing); // prima si firma
    await tester.tap(find.text('Scrivi il testo'));
    await tester.pumpAndSettle();
    expect(find.text('Da completare, fra doppie parentesi quadre: luogo.'), findsOneWidget);
    expect(find.text('Il giorno 07/01/2026 presso [[luogo]]'), findsOneWidget);
    await tester.tap(find.text('Salva la bozza'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Errore di prova'), findsOneWidget);
    expect(find.text('Il giorno 07/01/2026 presso [[luogo]]'), findsOneWidget);
  });

  testWidgets('ripresa: propone la sospensione aperta e chiede i giorni solo per quella parziale', (tester) async {
    final p = pagina(
        verbali: [verbale('s', tipo: 'sospensione', nome: 'Sospensione', modalita: 'parziale')],
        termini: {'fonti': {'consegna': 'verbale'}, 'parziale_dal': '2026-01-07'});
    await apri(tester, (api) => FinestraVerbale(api: VerbaliApi(api, '1'), pagina: p, compila: false), (r) => null);
    expect(find.text('Sospensione che finisce'), findsOneWidget);
    expect(find.text('Giorni che spostano il termine'), findsOneWidget);
    expect(find.text('Motivo'), findsNothing);
  });

  testWidgets('annullare chiede il motivo e manda la versione', (tester) async {
    final p = pagina(verbali: [verbale('a', altro: {'versione': 4})]);
    final r = await apri(tester, (api) => DettaglioVerbale(api: VerbaliApi(api, '1'), pagina: p, id: 'a', modificabile: true, cambiata: (_) {}),
        (r) => pagina(verbali: [verbale('a', stato: 'annullato', altro: {'motivo_annullamento': 'Data sbagliata'})]));
    await tester.tap(find.text('Annulla il verbale'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField), 'Data sbagliata');
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(FilledButton, 'Annulla il verbale'));
    await tester.pumpAndSettle();
    expect(r.last, 'POST $base/verbali/a/annulla {"versione":4,"motivo":"Data sbagliata"}');
    expect(find.textContaining('Data sbagliata'), findsOneWidget);
    expect(find.text('Registra'), findsNothing);
  });
}
