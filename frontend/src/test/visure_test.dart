import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/patrimonio/visure_page.dart';
import 'package:atti_pa/ui/patrimonio/visure_sessione.dart';
import 'package:atti_pa/ui/permessi.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// Patrimonio → Visure (19/12/2026, progettazione/aura_visure_sister.md): schede Accedi · Scarica ·
/// Archivio · Allinea dati, barra della sessione, accesso assistito (schermata remota, clic convertiti
/// in coordinate 1280×800, tastiera inoltrata), «Scarica» solo con la sessione pronta, avanzamento del
/// lavoro, archivio della sede.
void main() {
  // PNG 1×1: il riquadro mostra i byte della schermata così come arrivano
  final schermata = base64Decode(
      'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==');

  late List<String> chiamate;
  late List<Map<String, dynamic>> input;
  late Map<String, Object?> corpi;
  Map<String, dynamic>? sessione;
  late int interrogazioniLavoro;
  Map<String, dynamic>? elencoEnte;

  Map<String, dynamic> sessioneIn(String stato, String canale) => {
        'sessione_id': 's1',
        'utente': '3',
        'canale': canale,
        'stato': stato,
        'pagina': 'iampe.agenziaentrate.gov.it — Area riservata',
        'messaggio': null,
        'scade_il': '2026-12-19T11:30:00',
      };

  Future<void> apri(WidgetTester tester, {bool mostra = false}) async {
    tester.view.physicalSize = const Size(1600, 2600); // 21/12/2026: in Scarica c'è anche l'elenco dell'ente
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    addTearDown(PermessoScheda.azzera);
    chiamate = [];
    input = [];
    corpi = {};
    interrogazioniLavoro = 0;
    elencoEnte = null;
    final client = MockClient((r) async {
      final p = r.url.path.replaceFirst('/api/v1/patrimonio', '');
      chiamate.add('${r.method} $p${r.url.hasQuery ? '?${Uri.decodeQueryComponent(r.url.query)}' : ''}');
      final corpo = r.body.isEmpty ? null : jsonDecode(r.body);
      if (corpo != null) corpi['${r.method} $p'] = corpo;
      http.Response json(Object? o, [int stato = 200]) =>
          http.Response.bytes(utf8.encode(jsonEncode(o)), stato, headers: {'content-type': 'application/json'});
      switch ('${r.method} $p') {
        case 'GET /ambiti/voci':
          return json({
            'voci': [
              {'id': 1, 'etichetta': '1 – Ravenna'},
            ],
          });
        case 'GET /comuni/voci':
          return json({'voci': <Object>[]});
        case 'GET /visure/servizio':
          return json({
            'servizio': {'configurato': true, 'raggiungibile': true, 'sessioni': 0, 'browser': true},
            'cartella': '/archivio/VISURE',
            'scrivibile': true,
          });
        case 'GET /visure/accesso':
          return json({'sessione': sessione});
        case 'POST /visure/accesso':
          sessione = sessioneIn('accesso', (corpo as Map)['canale'] as String);
          return json({'sessione': sessione}, 201);
        case 'GET /visure/accesso/schermo':
          final dopo = int.parse(r.url.queryParameters['dopo'] ?? '0');
          if (dopo >= 1) return http.Response('', 204);
          return http.Response.bytes(schermata, 200, headers: {'content-type': 'image/jpeg', 'x-schermo-n': '1'});
        case 'POST /visure/accesso/input':
          input.add(corpo as Map<String, dynamic>);
          return http.Response('', 204);
        case 'POST /visure/accesso/esci':
          sessione = {...?sessione, 'stato': 'chiusa'};
          return json({'stato': 'chiusa'});
        case 'GET /visure/sedi':
          return json({
            'sedi': [
              {'id': 7, 'etichetta': '1A23 – Ospedale di Ravenna', 'comune': 'Ravenna', 'ambito': '1_Ravenna',
                'particelle': ['12/345'], 'righe_catasto': 3, 'ultimi_documenti': {'attuale_pdf': '2026-12-01'}},
              {'id': 8, 'etichetta': '1A24 – Poliambulatorio', 'comune': 'Ravenna', 'particelle': <Object>[]},
            ],
          });
        case 'POST /visure/lavori':
        case 'POST /visure/lavori/personale':
          return json({'id': 5, 'stato': 'in_coda', 'totale': 4}, 202);
        case 'GET /visure/lavori':
          return json({'lavori': <Object>[]});
        case 'GET /visure/lavori/5':
          interrogazioniLavoro++;
          final finito = interrogazioniLavoro >= 2;
          return json({
            'id': 5,
            'stato': finito ? 'completato' : 'in_corso',
            'totale': 4,
            'fatti': finito ? 4 : 2,
            'risultati': [
              {'chiave': '1', 'documento': 'attuale_pdf', 'esito': 'ok', 'immobile': {'catasto': 'F', 'comune': 'RAVENNA',
                'foglio': '12', 'particella': '345', 'subalterno': '7'}, 'file': {'nome': 'H199_F12_P345_S7_F_attuale_20261219.pdf', 'byte': 20480}},
              {'chiave': '1', 'documento': 'attuale_xml', 'esito': 'non_disponibile', 'messaggio': 'XML non offerto dal canale'},
              if (finito) ...[
                {'chiave': '1', 'documento': 'planimetria', 'esito': 'ok'},
                {'chiave': '1', 'documento': 'mappa', 'esito': 'errore', 'messaggio': 'pagina non riconosciuta'},
              ],
            ],
          });
        case 'DELETE /visure/lavori/5':
          return http.Response('', 204);
        case 'GET /visure/archivio':
          return json({
            'cartella': 'VISURE/1_Ravenna/1A23_Ospedale di Ravenna',
            'file': [
              {'sottocartella': 'aggiornata', 'nome': 'H199_F12_P345_S7_F_attuale_20261219.pdf',
                'percorso': '1_Ravenna/1A23_Ospedale di Ravenna/aggiornata/H199_F12_P345_S7_F_attuale_20261219.pdf',
                'byte': 20480, 'data': '2026-12-19T10:05:00'},
              {'sottocartella': 'mappe', 'nome': 'H199_F12_P345_F_mappa_20261219.pdf',
                'percorso': '1_Ravenna/1A23_Ospedale di Ravenna/mappe/H199_F12_P345_F_mappa_20261219.pdf', 'byte': 3000000},
            ],
          });
        case 'GET /visure/elenco_ente':
          return json({'elenco': elencoEnte});
        case 'POST /visure/lavori/elenco_ente':
          return json({'id': 6, 'stato': 'in_coda', 'totale': 0, 'solo_elenco': true}, 201);
        case 'GET /visure/lavori/6':
          elencoEnte = {
            'creato_il': '2026-12-21T17:30:00', 'utente': 'Tecnico', 'per_conto_di': 'AZIENDA USL DI ESEMPIO',
            'riepilogo': {'abbinati': 1, 'da_abbinare': 2, 'con_proposta': 1, 'solo_aura': 1, 'differenze': 1},
            'ricognizione': {'xml': false}, 'note': <Object>[], 'file_csv': '_elenco_ente/elenco.csv',
            'file_pdf': '_elenco_ente/elenco_visure_per_soggetto.pdf',
            'visure_per_soggetto': [{'numero': 'T1', 'provincia': 'RAVENNA', 'soggetto': 'AZIENDA USL DI ESEMPIO', 'unita': 3, 'avvisi': <Object>[]}],
            'errori_visure': [{'soggetto': 'AUSL DI ESEMPIO', 'provincia': 'RIMINI', 'messaggio': 'pagina inattesa'}],
            'differenze': [{'sede': '1A23 – Ospedale di Ravenna', 'comune': 'RAVENNA', 'catasto': 'F', 'foglio': '12', 'particella': '345',
              'subalterno': '7', 'campo': 'categoria', 'aura': 'B/2', 'agenzia': 'B/4'}],
            'da_abbinare': [
              {'catasto': 'F', 'comune': 'RAVENNA', 'foglio': '99', 'particella': '7', 'subalterno': '3', 'indirizzo': 'VIALE RANDI 5',
                'proposta': {'sede': '1A23 – Ospedale di Ravenna', 'motivo': 'indirizzo simile: Viale Randi, 5'}},
              {'catasto': 'T', 'comune': 'RAVENNA', 'foglio': '1', 'particella': '1', 'proposta': null},
            ],
            'solo_aura': [{'sede': '1A24 – Poliambulatorio', 'foglio': '30', 'particella': '210'}],
          };
          return json({'id': 6, 'stato': 'completato', 'totale': 4, 'fatti': 4, 'solo_elenco': true,
            'messaggio': '4 immobili nell\'elenco', 'file_elenco': '_elenco_ente/elenco.json', 'risultati': <Object>[]});
        case 'GET /visure/archivio/file':
          return http.Response.bytes(utf8.encode('%PDF-1.4'), 200, headers: {'content-type': 'application/pdf'});
      }
      return json({'detail': 'non previsto: ${r.method} $p'}, 404);
    });
    await tester.pumpWidget(Provider<ApiClient>.value(
      value: ApiClient('', client: client),
      child: MaterialApp(
        home: Scaffold(body: PermessoScheda(soloConsultazione: mostra, child: const VisurePatrimonio())),
      ),
    ));
    await tester.pumpAndSettle();
  }

  Finder pulsante(String testo) => find.ancestor(of: find.text(testo), matching: find.byWidgetPredicate((w) => w is ButtonStyleButton));

  bool attivo(WidgetTester tester, String testo) => tester.widget<ButtonStyleButton>(pulsante(testo).first).onPressed != null;

  testWidgets('schede, barra della sessione e accesso assistito: canale, schermata, clic e tasti', (tester) async {
    sessione = null;
    await apri(tester);
    for (final s in ['Accedi', 'Scarica', 'Archivio', 'Allinea dati']) {
      expect(find.text(s), findsWidgets);
    }
    expect(find.text('Scarica aggiornate'), findsNothing);
    expect(find.textContaining('Sessione: nessun accesso aperto'), findsOneWidget);
    expect(find.textContaining('AURA non salva le credenziali'), findsOneWidget);
    expect(find.text('Le visure si archiviano in: /archivio/VISURE'), findsOneWidget);

    await tester.tap(find.text('Consultazione personale'));
    await tester.pump();
    await tester.tap(find.text('Apri l\'accesso'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 50));
    expect(corpi['POST /visure/accesso'], {'canale': 'personale'});
    expect(find.textContaining('Sessione: in attesa dell\'accesso con SPID o CIE'), findsOneWidget);
    expect(find.textContaining('Consultazione personale'), findsWidgets);
    expect(find.textContaining('scade alle'), findsOneWidget);
    expect(find.byType(Image), findsOneWidget, reason: '$chiamate');
    expect(chiamate.where((c) => c.startsWith('GET /visure/accesso/schermo?dopo=0')), isNotEmpty);
    await tester.pump(const Duration(milliseconds: 400));
    expect(chiamate.where((c) => c.startsWith('GET /visure/accesso/schermo?dopo=1')), isNotEmpty);

    // clic nel riquadro → coordinate della pagina remota 1280×800
    final riquadro = tester.getRect(find.byKey(const ValueKey('schermata-remota')));
    expect(riquadro.width / riquadro.height, closeTo(1.6, 0.01));
    await tester.tapAt(riquadro.topLeft + Offset(riquadro.width / 2, riquadro.height / 4));
    await tester.pump(const Duration(milliseconds: 400)); // il clic singolo aspetta il doppio clic
    expect(input, [
      {'tipo': 'clic', 'x': 640, 'y': 200},
    ]);

    // doppio clic in basso a destra
    final doppio = riquadro.topLeft + Offset(riquadro.width * 0.75, riquadro.height * 0.5);
    await tester.tapAt(doppio);
    await tester.pump(const Duration(milliseconds: 60));
    await tester.tapAt(doppio);
    await tester.pump(const Duration(milliseconds: 400));
    expect(input.last, {'tipo': 'doppio_clic', 'x': 960, 'y': 400});
    expect(input.where((e) => e['tipo'] == 'clic').length, 1);

    // tastiera: il riquadro ha il fuoco dopo il clic
    input.clear();
    await tester.sendKeyEvent(LogicalKeyboardKey.keyA, character: 'a');
    await tester.sendKeyEvent(LogicalKeyboardKey.digit1, character: '1');
    await tester.sendKeyEvent(LogicalKeyboardKey.tab);
    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    await tester.sendKeyEvent(LogicalKeyboardKey.backspace);
    await tester.pump(const Duration(milliseconds: 50));
    expect(input, [
      {'tipo': 'testo', 'testo': 'a'},
      {'tipo': 'testo', 'testo': '1'},
      {'tipo': 'tasto', 'tasto': 'Tab'},
      {'tipo': 'tasto', 'tasto': 'Enter'},
      {'tipo': 'tasto', 'tasto': 'Backspace'},
    ]);

    // pulsanti della pagina remota
    input.clear();
    await tester.tap(find.text('Indietro'));
    await tester.tap(find.text('Ricarica'));
    await tester.pump(const Duration(milliseconds: 50));
    expect(input, [
      {'tipo': 'indietro'},
      {'tipo': 'ricarica'},
    ]);

    // Esci: la sessione si chiude e il ciclo delle schermate si ferma
    await tester.tap(find.text('Esci'));
    await tester.pump(const Duration(milliseconds: 50));
    expect(chiamate, contains('POST /visure/accesso/esci'));
    expect(find.textContaining('Sessione: chiusa'), findsOneWidget);
    await tester.pump(const Duration(seconds: 1));
    final schermate = chiamate.where((c) => c.contains('/schermo')).length;
    await tester.pump(const Duration(seconds: 5));
    expect(chiamate.where((c) => c.contains('/schermo')).length, schermate);
    expect(find.text('Apri l\'accesso'), findsOneWidget);
  });

  testWidgets('Scarica: attivo solo con la sessione pronta; avanzamento ogni 3 s e Ferma', (tester) async {
    sessione = sessioneIn('accesso', 'personale');
    await apri(tester);
    await tester.tap(find.text('Scarica').first);
    await tester.pumpAndSettle();
    expect(find.text('1A23 – Ospedale di Ravenna'), findsOneWidget);
    expect(find.textContaining('3 righe catasto'), findsOneWidget);
    // documenti tutti scelti di partenza
    for (final d in documentiVisure.values) {
      expect(tester.widget<FilterChip>(find.widgetWithText(FilterChip, d)).selected, isTrue, reason: d);
    }
    await tester.tap(find.byKey(const ValueKey('tutte-sedi')));
    await tester.pump();
    expect(find.text('2 di 2 sedi scelte'), findsOneWidget);
    expect(attivo(tester, 'Scarica (2 sedi)'), isFalse);
    expect(find.textContaining('Prima entra nell\'area riservata'), findsWidgets); // anche nell'elenco dell'ente

    // l'utente finisce l'accesso: la sessione diventa pronta
    sessione = sessioneIn('pronta', 'personale');
    await tester.pump(const Duration(seconds: 5));
    expect(find.textContaining('Sessione: pronta'), findsOneWidget);
    expect(attivo(tester, 'Scarica (2 sedi)'), isTrue);
    expect(attivo(tester, 'Scarica tutti i miei immobili'), isTrue);

    // senza documenti non si avvia
    await tester.tap(find.widgetWithText(FilterChip, 'Mappa vettoriale'));
    await tester.tap(find.widgetWithText(FilterChip, 'Estratto di mappa'));
    await tester.pump();
    await tester.tap(find.text('Fabbricati').last);
    await tester.pump();

    await tester.tap(pulsante('Scarica (2 sedi)'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 50));
    expect(corpi['POST /visure/lavori'], {
      'sede_ids': [7, 8],
      'documenti': ['attuale_pdf', 'attuale_xml', 'storica_pdf', 'storica_xml', 'planimetria', 'elaborato'],
      'catasto': 'F',
    });
    expect(find.text('Scarico in corso: 2 di 4 documenti · 1 immobile'), findsOneWidget);
    expect(find.text('ok 1 · non disponibili 1 · errori 0'), findsOneWidget);
    expect(find.textContaining('XML non offerto dal canale'), findsOneWidget);
    expect(find.byType(LinearProgressIndicator), findsOneWidget);
    expect(find.text('Ferma'), findsOneWidget);
    expect(attivo(tester, 'Scarica (2 sedi)'), isFalse);

    await tester.pump(const Duration(seconds: 3));
    await tester.pump(const Duration(milliseconds: 50));
    expect(interrogazioniLavoro, 2);
    expect(find.text('Scarico completato: 4 di 4 documenti · 1 immobile'), findsOneWidget);
    expect(find.text('ok 2 · non disponibili 1 · errori 1'), findsOneWidget);
    expect(find.text('Ferma'), findsNothing);
    // concluso: niente altre interrogazioni
    await tester.pump(const Duration(seconds: 10));
    expect(interrogazioniLavoro, 2);
  });

  testWidgets('Elenco degli immobili dell\'ente: solo per conto dell\'ente, poi il confronto con il Catasto', (tester) async {
    sessione = {...sessioneIn('pronta', 'personale'), 'per_conto_di': {'nome': 'MARIO ROSSI', 'ente': false}};
    await apri(tester);
    await tester.tap(find.text('Scarica').first);
    await tester.pumpAndSettle();
    expect(find.textContaining('per conto di MARIO ROSSI'), findsOneWidget); // barra della sessione
    expect(find.text('Nessun elenco letto finora.'), findsOneWidget);
    expect(attivo(tester, 'Leggi l\'elenco degli immobili dell\'ente'), isFalse);
    expect(find.textContaining('scegli «Cambia utenza»'), findsOneWidget);
    // 21/12/2026: su schermo largo due colonne (a sinistra elenco e scarico, a destra sedi e documenti)
    expect(find.byKey(const ValueKey('colonna-scarico')), findsOneWidget);
    expect(find.byKey(const ValueKey('colonna-sedi')), findsOneWidget);
    expect(find.byKey(const ValueKey('avvia-personale')), findsOneWidget); // non per conto dell'ente: c'è

    sessione = {...sessioneIn('pronta', 'personale'), 'per_conto_di': {'nome': 'AZIENDA USL DI ESEMPIO', 'ente': true}};
    await tester.pump(const Duration(seconds: 21));
    await tester.pump();
    expect(attivo(tester, 'Leggi l\'elenco degli immobili dell\'ente'), isTrue);
    expect(find.byKey(const ValueKey('avvia-personale')), findsNothing); // per conto dell'ente: solo «Leggi l'elenco»
    await tester.tap(pulsante('Leggi l\'elenco degli immobili dell\'ente'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 50));
    await tester.pump();
    expect(corpi['POST /visure/lavori/elenco_ente'], <String, dynamic>{'popola': true}); // con il Catasto popolato (22/12/2026)
    expect(chiamate, contains('POST /visure/lavori/elenco_ente'));
    expect(find.text('Lettura dell\'elenco degli immobili completato'), findsOneWidget);
    expect(find.byKey(const ValueKey('riepilogo-elenco-ente')), findsOneWidget);
    expect(find.text('3 immobili dell\'Agenzia: 1 già nel Catasto di AURA, 2 da abbinare (1 con una sede proposta); 1 unità solo in AURA; 1 differenze da validare'),
        findsOneWidget);
    expect(find.textContaining('solo in PDF'), findsOneWidget);
    expect(find.textContaining('1 differenze da validare'), findsOneWidget);
    expect(find.text('Visure per soggetto lette: 1 (3 unità)'), findsOneWidget);
    expect(find.textContaining('non ottenuta: AUSL DI ESEMPIO – RIMINI'), findsOneWidget);
    expect(find.text('Scarica tutte le visure (PDF unico)'), findsOneWidget);
    await tester.tap(find.text('Differenze da validare (1)'));
    await tester.pumpAndSettle();
    expect(find.textContaining('categoria: AURA B/2 · Agenzia B/4'), findsOneWidget);
    await tester.tap(find.text('Da abbinare (2)'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Proposta: 1A23 – Ospedale di Ravenna'), findsOneWidget);
    expect(find.text('Nessuna proposta: va abbinato a mano'), findsOneWidget);
    await tester.pump(const Duration(seconds: 30));
  });

  testWidgets('Ferma il lavoro in corso', (tester) async {
    sessione = sessioneIn('pronta', 'sister');
    await apri(tester);
    await tester.tap(find.text('Scarica').first);
    await tester.pumpAndSettle();
    expect(find.text('Scarica tutti i miei immobili'), findsNothing); // solo con il canale personale
    await tester.tap(find.widgetWithText(CheckboxListTile, '1A23 – Ospedale di Ravenna'));
    await tester.pump();
    await tester.tap(pulsante('Scarica (1 sedi)'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 50));
    expect((corpi['POST /visure/lavori'] as Map)['documenti'], documentiVisure.keys.toList());
    await tester.tap(find.text('Ferma'));
    await tester.pump(const Duration(milliseconds: 50));
    expect(chiamate, contains('DELETE /visure/lavori/5'));
  });

  testWidgets('Archivio: file della sede per sottocartella, con data e dimensione', (tester) async {
    sessione = null;
    await apri(tester);
    await tester.tap(find.text('Archivio').first);
    await tester.pumpAndSettle();
    expect(find.text('Scegli una sede (o «Le mie prove») per vedere i documenti archiviati.'), findsOneWidget);
    await tester.tap(find.byType(DropdownMenu<int>));
    await tester.pumpAndSettle();
    await tester.tap(find.text('1A23 – Ospedale di Ravenna').last);
    await tester.pumpAndSettle();
    expect(chiamate, contains('GET /visure/archivio?sede_id=7'));
    expect(find.text('Visura aggiornata (1)'), findsOneWidget);
    expect(find.text('Visura storica (0)'), findsOneWidget);
    expect(find.text('Mappe e planimetrie (1)'), findsOneWidget);
    expect(find.text('19/12/2026 10:05 · 20 kB'), findsOneWidget);
    expect(find.text('2,9 MB'), findsOneWidget);
    await tester.tap(find.byTooltip('Scarica il file').first);
    await tester.pump();
    expect(chiamate.any((c) => c.startsWith('GET /visure/archivio/file?percorso=1_Ravenna/1A23_Ospedale di Ravenna/aggiornata/')),
        isTrue, reason: '$chiamate');
  });

  testWidgets('pagina nascosta: schermate e sessione non si interrogano più, poi riprendono', (tester) async {
    sessione = sessioneIn('accesso', 'sister');
    await apri(tester);
    await tester.pump(const Duration(seconds: 1));
    expect(chiamate.where((c) => c.contains('/schermo')), isNotEmpty);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.hidden);
    await tester.pump(const Duration(seconds: 1));
    final prima = chiamate.length;
    await tester.pump(const Duration(seconds: 30));
    expect(chiamate.length, prima, reason: '${chiamate.skip(prima)}');
    expect(find.textContaining('in pausa'), findsOneWidget);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await tester.pump(const Duration(seconds: 1));
    expect(chiamate.skip(prima).where((c) => c.contains('/schermo')), isNotEmpty);
    expect(chiamate.skip(prima), contains('GET /visure/accesso'));
  });

  testWidgets('con «Mostra» l\'accesso non si interroga né si apre', (tester) async {
    sessione = null;
    await apri(tester, mostra: true);
    expect(chiamate.where((c) => c.startsWith('GET /visure/accesso')), isEmpty);
    expect(find.textContaining('serve il permesso Usa'), findsWidgets);
    expect(find.text('Apri l\'accesso'), findsNothing);
  });

  test('coordinate della pagina remota', () {
    expect(puntoRemoto(const Offset(320, 200), const Size(640, 400)), (x: 640, y: 400));
    expect(puntoRemoto(Offset.zero, const Size(640, 400)), (x: 0, y: 0));
    expect(puntoRemoto(const Offset(640, 400), const Size(640, 400)), (x: 1279, y: 799));
    expect(puntoRemoto(const Offset(100, 50), const Size(1280, 800)), (x: 100, y: 50));
  });

  test('tasti: stampabili come testo, speciali come tasto, Ctrl+V incolla', () {
    KeyEvent giu(LogicalKeyboardKey k, {String? c}) =>
        KeyDownEvent(physicalKey: PhysicalKeyboardKey.keyA, logicalKey: k, character: c, timeStamp: Duration.zero);
    Map<String, Object?>? evento(KeyEvent e, {bool ctrl = false, bool shift = false}) =>
        switch (azioneTastiera(e, controllo: ctrl, maiuscolo: shift)) {
          InoltraTastiera(:final evento) => evento,
          _ => null,
        };
    expect(evento(giu(LogicalKeyboardKey.keyA, c: 'à')), {'tipo': 'testo', 'testo': 'à'});
    expect(evento(giu(LogicalKeyboardKey.space, c: ' ')), {'tipo': 'testo', 'testo': ' '});
    expect(evento(giu(LogicalKeyboardKey.escape, c: '\u001b')), {'tipo': 'tasto', 'tasto': 'Escape'});
    expect(evento(giu(LogicalKeyboardKey.arrowLeft)), {'tipo': 'tasto', 'tasto': 'ArrowLeft'});
    expect(evento(giu(LogicalKeyboardKey.delete)), {'tipo': 'tasto', 'tasto': 'Delete'});
    expect(evento(giu(LogicalKeyboardKey.tab), shift: true), {'tipo': 'tasto', 'tasto': 'Shift+Tab'});
    expect(azioneTastiera(giu(LogicalKeyboardKey.keyV, c: 'v'), controllo: true, maiuscolo: false), isA<IncollaTastiera>());
    expect(azioneTastiera(giu(LogicalKeyboardKey.keyC, c: 'c'), controllo: true, maiuscolo: false), isA<IgnoraTastiera>());
    expect(azioneTastiera(giu(LogicalKeyboardKey.shiftLeft), controllo: false, maiuscolo: true), isA<IgnoraTastiera>());
    expect(
        azioneTastiera(
            const KeyUpEvent(physicalKey: PhysicalKeyboardKey.keyA, logicalKey: LogicalKeyboardKey.keyA, timeStamp: Duration.zero),
            controllo: false,
            maiuscolo: false),
        isA<IgnoraTastiera>());
  });
}
