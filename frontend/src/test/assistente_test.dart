import 'dart:convert';
import 'dart:typed_data';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/assistente/assistente_page.dart';
import 'package:atti_pa/ui/assistente/citazioni.dart';
import 'package:atti_pa/util/scelta_file.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

http.Response _json(Object corpo, [int stato = 200]) =>
    http.Response(jsonEncode(corpo), stato, headers: {'content-type': 'application/json; charset=utf-8'});

Future<void> _apri(WidgetTester tester, ApiClient api, ConversazioneAssistente c) async {
  tester.view.physicalSize = const Size(1200, 900);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(Provider<ApiClient>.value(
    value: api,
    child: MaterialApp(home: AssistentePage(conversazione: c)),
  ));
  await tester.pumpAndSettle();
}

void main() {
  const avviso = 'fornitore esterno';

  testWidgets('invia la conversazione intera; l\'avviso compare solo con un LLM esterno', (tester) async {
    final inviati = <List<dynamic>>[];
    final api = ApiClient('http://api.test', client: MockClient((r) async {
      if (r.method == 'GET') return _json({'llm_esterno': true});
      final messaggi = jsonDecode(r.body)['messaggi'] as List<dynamic>;
      inviati.add(messaggi);
      return _json({'testo': 'Risposta ${inviati.length}'});
    }));
    final c = ConversazioneAssistente();
    await _apri(tester, api, c);
    expect(find.textContaining(avviso), findsOneWidget);

    for (final testo in ['Prima domanda', 'Seconda domanda']) {
      await tester.enterText(find.byType(TextField), testo);
      await tester.tap(find.byIcon(Icons.send));
      await tester.pumpAndSettle();
    }
    expect(inviati.last.map((m) => m['content']), ['Prima domanda', 'Risposta 1', 'Seconda domanda']);
    expect(find.textContaining('Risposta 2', findRichText: true), findsOneWidget);

    await tester.tap(find.text('Nuova conversazione'));
    await tester.pumpAndSettle();
    expect(c.messaggi, isEmpty);
    expect(find.textContaining(avviso), findsOneWidget);
  });

  testWidgets('modello locale: nessun avviso; dopo un errore si può riprovare', (tester) async {
    var tentativi = 0;
    final api = ApiClient('http://api.test', client: MockClient((r) async {
      if (r.method == 'GET') return _json({'llm_esterno': false});
      return ++tentativi == 1 ? _json({'message': 'Modello non raggiungibile'}, 502) : _json({'testo': 'Ora funziona'});
    }));
    final c = ConversazioneAssistente();
    await _apri(tester, api, c);
    expect(find.textContaining(avviso), findsNothing);

    await tester.enterText(find.byType(TextField), 'Domanda');
    await tester.tap(find.byIcon(Icons.send));
    await tester.pumpAndSettle();
    expect(c.errore, isNotNull);

    await tester.tap(find.text('Riprova'));
    await tester.pumpAndSettle();
    expect(c.errore, isNull);
    expect(c.messaggi.map((m) => m['content']), ['Domanda', 'Ora funziona']);
  });

  testWidgets('la conversazione resta quando la pagina viene ricreata', (tester) async {
    final api = ApiClient('http://api.test', client: MockClient((r) async {
      if (r.method == 'GET') return _json({'llm_esterno': false});
      return _json({'testo': 'Risposta conservata'});
    }));
    final c = ConversazioneAssistente();
    await _apri(tester, api, c);
    await tester.enterText(find.byType(TextField), 'Domanda');
    await tester.tap(find.byIcon(Icons.send));
    await tester.pumpAndSettle();

    await tester.pumpWidget(const SizedBox());
    await _apri(tester, api, c);
    expect(find.text('Domanda'), findsOneWidget);
    expect(find.textContaining('Risposta conservata', findRichText: true), findsOneWidget);
  });

  testWidgets('documenti della conversazione: caricamento, domanda sui selezionati, fonti, chiusura', (tester) async {
    final richieste = <http.Request>[];
    var letture = 0;
    final id = 'd' * 32;
    final api = ApiClient('http://api.test', client: MockClient((r) async {
      richieste.add(r);
      switch (r.url.path) {
        case '/api/v1/assistente':
          return _json({'llm_esterno': false, 'formati_documenti': ['pdf', 'docx'], 'max_mb_documento': 20});
        case '/api/v1/assistente/sessione':
          if (r.method == 'DELETE') return http.Response('', 204);
          return _json({'sessione': 'token-firmato', 'limiti': {'max_documenti': 10, 'max_token': 500000}}, 201);
        case '/api/v1/assistente/sessione/documenti':
          return _json({'id': id, 'nome': 'Delibera.pdf', 'stato': 'in_coda'}, 202);
        case '/api/v1/assistente/messaggi':
          final corpo = jsonDecode(r.body) as Map<String, dynamic>;
          return _json({
            'testo': 'Il contributo è di 15.000 euro [Delibera.pdf, parte 3].',
            if (corpo['documenti'] != null) 'fonti': [{'documento': 'Delibera.pdf', 'parte': 3, 'id': id}],
          });
      }
      return _json(++letture == 1
          ? {'id': id, 'nome': 'Delibera.pdf', 'stato': 'indicizzazione'}
          : {'id': id, 'nome': 'Delibera.pdf', 'stato': 'pronto', 'token': 1200, 'parti': 3});
    }));
    final c = ConversazioneAssistente();
    await _apri(tester, api, c);
    expect(find.text('Carica'), findsOneWidget); // pannello a lato su schermo largo

    c.carica(api, FileScelto('Delibera.pdf', Uint8List.fromList([1, 2, 3])));
    await tester.pump();
    await tester.pump();
    expect(find.textContaining('in coda'), findsOneWidget);
    await tester.pump(const Duration(seconds: 3));
    await tester.pump(const Duration(seconds: 3));
    expect(find.text('3 parti · 1.200 token'), findsOneWidget);
    expect(find.textContaining('1.200 di 500.000 token'), findsOneWidget);
    final caricamento = richieste.firstWhere((r) => r.url.path.endsWith('/sessione/documenti'));
    expect(caricamento.headers['X-Assistente-Sessione'], 'token-firmato');

    await tester.enterText(find.byType(TextField), 'Di quanto è il contributo?');
    await tester.tap(find.byIcon(Icons.send));
    await tester.pumpAndSettle();
    final domanda = richieste.lastWhere((r) => r.url.path.endsWith('/messaggi'));
    expect(jsonDecode(domanda.body)['documenti'], [id]);
    expect(domanda.headers['X-Assistente-Sessione'], 'token-firmato');
    expect(find.textContaining('Passaggi consultati: Delibera.pdf (parte 3)'), findsOneWidget);

    // deselezionato: la domanda torna libera, senza documenti né sessione
    await tester.tap(find.byType(Checkbox));
    await tester.pump();
    await tester.enterText(find.byType(TextField), 'Scrivi una email');
    await tester.tap(find.byIcon(Icons.send));
    await tester.pumpAndSettle();
    final libera = richieste.lastWhere((r) => r.url.path.endsWith('/messaggi'));
    expect((jsonDecode(libera.body) as Map).containsKey('documenti'), isFalse);
    expect(libera.headers.containsKey('X-Assistente-Sessione'), isFalse);

    await tester.tap(find.text('Nuova conversazione'));
    await tester.pumpAndSettle();
    expect(c.documenti, isEmpty);
    expect(richieste.last.method, 'DELETE');
    expect(richieste.last.url.path, '/api/v1/assistente/sessione');
  });

  test('segnaposto delle citazioni: in ordine, una parentesi con più citazioni, marcatori assenti', () {
    final citazioni = leggiCitazioni(jsonEncode([
      {'indice': 0, 'marcatore': '[A.pdf, parte 1: «x»]', 'documento': 'A.pdf', 'sezione': 1, 'esito': 'verificata'},
      {'indice': 1, 'marcatore': '[A.pdf, parte 1: «x»]', 'documento': 'A.pdf', 'sezione': 1, 'esito': 'verificata'},
      {'indice': 2, 'marcatore': '', 'documento': 'B.pdf', 'sezione': 2, 'esito': 'non_verificata'},
      {'indice': 3, 'marcatore': '[C.pdf, parte 9]', 'documento': 'C.pdf', 'sezione': 9, 'esito': 'non_verificata'},
    ]));
    final testo = testoConSegnaposto('Uno [A.pdf, parte 1: «x»] due [A.pdf, parte 1: «x»] fine', citazioni);
    expect(testo, 'Uno \uE0000\uE001 due \uE0001,2\uE001 fine'); // C.pdf non c'è nel testo: resta com'è
    expect(leggiCitazioni(null), isEmpty);
    expect(leggiCitazioni('[]'), isEmpty);
  });

  testWidgets('citazioni verificate: pulsanti con l\'esito e finestra con l\'estratto evidenziato', (tester) async {
    final id = 'd' * 32;
    const testo = 'Il contributo è di 15.000 euro [Delibera.pdf, parte 3: «contributo di 15.000 euro»] '
        'e scade a dicembre [Delibera.pdf, parte 4: «entro dicembre»].';
    final api = ApiClient('http://api.test', client: MockClient((r) async {
      switch (r.url.path) {
        case '/api/v1/assistente':
          return _json({'llm_esterno': false, 'formati_documenti': ['pdf']});
        case '/api/v1/assistente/sessione':
          return _json({'sessione': 't', 'limiti': {'max_documenti': 10, 'max_token': 500000}}, 201);
        case '/api/v1/assistente/sessione/documenti':
          return _json({'id': id, 'nome': 'Delibera.pdf', 'stato': 'pronto', 'token': 100, 'parti': 4}, 202);
      }
      return _json({
        'testo': testo,
        'fonti': [{'documento': 'Delibera.pdf', 'parte': 3, 'id': id}],
        'citazioni': [
          {'indice': 0, 'marcatore': '[Delibera.pdf, parte 3: «contributo di 15.000 euro»]', 'documento': 'Delibera.pdf',
           'doc_id': id, 'sezione': 3, 'frase': 'contributo di 15.000 euro', 'esito': 'verificata', 'sezione_trovata': 3,
           'estratto': 'contributo di 15.000 euro', 'prima': 'Si concede un ', 'dopo': ' al Comune.', 'motivo': ''},
          {'indice': 1, 'marcatore': '[Delibera.pdf, parte 4: «entro dicembre»]', 'documento': 'Delibera.pdf',
           'doc_id': id, 'sezione': 4, 'frase': 'entro dicembre', 'esito': 'non_verificata', 'sezione_trovata': null,
           'estratto': '', 'prima': '', 'dopo': '', 'motivo': 'La frase non compare nel testo del documento'},
        ],
      });
    }));
    final c = ConversazioneAssistente();
    await _apri(tester, api, c);
    c.carica(api, FileScelto('Delibera.pdf', Uint8List.fromList([1])));
    await tester.pump();
    await tester.pump();
    await tester.enterText(find.byType(TextField), 'Di quanto è il contributo?');
    await tester.tap(find.byIcon(Icons.send));
    await tester.pumpAndSettle();

    expect(find.byType(PulsanteCitazione), findsNWidgets(2));
    expect(find.byIcon(Icons.verified_outlined), findsOneWidget);
    expect(find.byIcon(Icons.help_outline), findsOneWidget);
    // il marcatore non resta nel testo, il resto sì
    expect(find.textContaining('«contributo di 15.000 euro»', findRichText: true), findsNothing);
    expect(find.textContaining('Il contributo è di 15.000 euro', findRichText: true), findsOneWidget);
    // la risposta conservata e rimandata al modello resta quella originale
    expect(c.messaggi.last['content'], testo);

    await tester.tap(find.byIcon(Icons.verified_outlined));
    await tester.pumpAndSettle();
    expect(find.text('Frase trovata nel documento'), findsOneWidget);
    expect(find.textContaining('Si concede un contributo di 15.000 euro al Comune', findRichText: true), findsOneWidget);
    await tester.tap(find.text('Chiudi'));
    await tester.pumpAndSettle();

    await tester.tap(find.byIcon(Icons.help_outline));
    await tester.pumpAndSettle();
    expect(find.text('Citazione non verificata'), findsOneWidget);
    expect(find.text('La frase non compare nel testo del documento'), findsOneWidget);
  });

  testWidgets('azione Riassumi: avanzamento, risultato nella conversazione', (tester) async {
    final richieste = <http.Request>[];
    var letture = 0;
    final id = 'd' * 32;
    final api = ApiClient('http://api.test', client: MockClient((r) async {
      richieste.add(r);
      switch (r.url.path) {
        case '/api/v1/assistente':
          return _json({'llm_esterno': false, 'formati_documenti': ['pdf']});
        case '/api/v1/assistente/sessione':
          return _json({'sessione': 't', 'limiti': {'max_documenti': 10, 'max_token': 500000}}, 201);
        case '/api/v1/assistente/sessione/documenti':
          return _json({'id': id, 'nome': 'Legge.pdf', 'stato': 'pronto', 'token': 90000, 'parti': 60}, 202);
        case '/api/v1/assistente/azioni':
          return _json({'id': 'lavoro-1', 'tipo': 'riassunto', 'stato': 'in_coda', 'avanzamento': {'fatti': 0, 'totale': 0}}, 202);
      }
      return _json(++letture == 1
          ? {'stato': 'in_corso', 'avanzamento': {'fatti': 3, 'totale': 9}}
          : {'stato': 'completata', 'avanzamento': {'fatti': 9, 'totale': 9},
             'testo': 'La legge disciplina il turismo [Legge.pdf, parte 1: «disciplina il turismo»].',
             'citazioni': [{'indice': 0, 'marcatore': '[Legge.pdf, parte 1: «disciplina il turismo»]',
                            'documento': 'Legge.pdf', 'sezione': 1, 'frase': 'disciplina il turismo',
                            'esito': 'sezione_diversa', 'sezione_trovata': 2, 'estratto': 'disciplina il turismo'}]});
    }));
    final c = ConversazioneAssistente();
    await _apri(tester, api, c);
    c.carica(api, FileScelto('Legge.pdf', Uint8List.fromList([1])));
    await tester.pump();
    await tester.pump();
    expect(find.text('Confronta'), findsOneWidget);
    final confronta = tester.widget<OutlinedButton>(find.ancestor(of: find.text('Confronta'), matching: find.byType(OutlinedButton)));
    expect(confronta.onPressed, isNull); // un solo documento

    await tester.tap(find.text('Riassumi'));
    await tester.pump();
    await tester.pump(const Duration(seconds: 3));
    expect(find.text('Riassunto in corso: passo 3 di 9'), findsOneWidget);
    final avvio = richieste.firstWhere((r) => r.url.path == '/api/v1/assistente/azioni');
    expect(jsonDecode(avvio.body), {
      'tipo': 'riassunto',
      'documenti': [id],
      'istruzioni': '',
      // assistente specialistico: «Generale», nessuna integrazione
      'argomento': null,
      'regione': null,
      'fonti': {'ufficiali': false, 'rag': false, 'internet': false},
    });
    expect(avvio.headers['X-Assistente-Sessione'], 't');

    await tester.pump(const Duration(seconds: 3));
    await tester.pumpAndSettle();
    expect(find.textContaining('La legge disciplina il turismo', findRichText: true), findsOneWidget);
    expect(find.byType(PulsanteCitazione), findsOneWidget);
    expect(find.byIcon(Icons.error_outline), findsOneWidget); // giallo: trovata in un'altra parte
    expect(c.inAttesa, isFalse);
    expect(c.messaggi.first['content'], 'Riassumi: Legge.pdf');
  });

  testWidgets('sessione scaduta nel RAG: i documenti vanno ricaricati', (tester) async {
    final api = ApiClient('http://api.test', client: MockClient((r) async {
      switch (r.url.path) {
        case '/api/v1/assistente':
          return _json({'llm_esterno': false, 'formati_documenti': ['pdf']});
        case '/api/v1/assistente/sessione':
          return _json({'sessione': 't', 'limiti': {'max_documenti': 10, 'max_token': 500000}}, 201);
        case '/api/v1/assistente/sessione/documenti':
          return _json({'id': 'e' * 32, 'nome': 'Legge.pdf', 'stato': 'in_coda'}, 202);
      }
      return _json({'detail': 'La sessione dei documenti è scaduta: caricali di nuovo'}, 404);
    }));
    final c = ConversazioneAssistente();
    await _apri(tester, api, c);
    c.carica(api, FileScelto('Legge.pdf', Uint8List.fromList([1])));
    await tester.pump();
    await tester.pump(const Duration(seconds: 3));
    expect(c.documenti.single.fallito, isTrue);
    expect(find.textContaining('Sessione scaduta'), findsOneWidget);
  });

  testWidgets('senza collegamento al RAG non c\'è il pannello dei documenti', (tester) async {
    final api = ApiClient('http://api.test', client: MockClient((r) async => _json({'llm_esterno': false, 'formati_documenti': []})));
    await _apri(tester, api, ConversazioneAssistente());
    expect(find.text('Carica'), findsNothing);
    expect(find.textContaining('Documenti'), findsNothing);
  });

  testWidgets('RAG degli archivi (server MCP): «Integra con il RAG» senza documenti caricabili', (tester) async {
    final inviati = <Map<String, dynamic>>[];
    final api = ApiClient('http://api.test', client: MockClient((r) async {
      switch (r.url.path) {
        case '/api/v1/assistente':
          return _json({
            'llm_esterno': false,
            'formati_documenti': [],
            'rag_archivi': true,
            'argomenti': [
              {'codice': 'energia', 'nome': 'Energia', 'ordine': 5},
            ],
            'ricerca_web_disponibile': false,
          });
        case '/api/v1/assistente/messaggi':
          inviati.add(jsonDecode(r.body) as Map<String, dynamic>);
          return _json({'testo': 'Risposta dagli archivi.'});
      }
      return _json({});
    }));
    final c = ConversazioneAssistente();
    await _apri(tester, api, c);
    expect(c.ragArchivi, isTrue);
    expect(c.ragDisponibile, isTrue);
    expect(find.text('Carica'), findsNothing); // niente documenti da caricare
    Checkbox casella(String testo) => tester.widget<Checkbox>(
        find.descendant(of: find.ancestor(of: find.text(testo), matching: find.byType(Row)).first, matching: find.byType(Checkbox)));
    expect(casella('Integra con il RAG').onChanged, isNotNull);
    await tester.tap(find.text('Integra con il RAG'));
    await tester.pumpAndSettle();
    expect(c.integraRag, isTrue);
    await tester.enterText(find.byType(TextField), 'Quanto costa la manutenzione?');
    await tester.tap(find.byIcon(Icons.send));
    await tester.pumpAndSettle();
    expect(inviati.single['fonti'], {'ufficiali': false, 'rag': true, 'internet': false});
  });

  testWidgets('assistente specialistico: argomento, caselle, invio di argomento e fonti, fonti usate', (tester) async {
    final inviati = <Map<String, dynamic>>[];
    final api = ApiClient('http://api.test', client: MockClient((r) async {
      switch (r.url.path) {
        case '/api/v1/assistente':
          return _json({
            'llm_esterno': false,
            'formati_documenti': ['pdf'],
            'argomenti': [
              {'codice': 'energia', 'nome': 'Energia', 'ordine': 5},
              {'codice': 'ambiente', 'nome': 'Ambiente', 'ordine': 1},
            ],
            'ricerca_web_disponibile': false,
          });
        case '/api/v1/specialistica/argomenti':
          return _json([
            {'codice': 'energia', 'nome': 'Energia', 'conteggi': {'norme': 44, 'vigenti': 42, 'abrogate': 2, 'documenti': 7, 'da_verificare': 0, 'passaggi': 1234}},
          ]);
        case '/api/v1/assistente/messaggi':
          inviati.add(jsonDecode(r.body) as Map<String, dynamic>);
          return _json({
            'testo': 'Si applica il D.Lgs. 192/2005, art. 4.',
            'fonti_usate': [
              {'tipo': 'norma', 'estremi': 'D.Lgs. 19 agosto 2005, n. 192', 'riferimento': 'art. 4, comma 1', 'titolo': 'Rendimento energetico', 'url': 'https://www.normattiva.it/'},
              {'tipo': 'web', 'titolo': 'Pagina del GSE', 'url': 'https://www.gse.it/'},
            ],
          });
      }
      return _json({});
    }));
    final c = ConversazioneAssistente();
    await _apri(tester, api, c);
    // Generale e gli argomenti nell'ordine dell'API; la casella delle fonti ufficiali è spenta
    expect(find.text('Generale'), findsOneWidget);
    expect(tester.getTopLeft(find.text('Ambiente')).dx, lessThan(tester.getTopLeft(find.text('Energia')).dx));
    Checkbox casella(String testo) => tester.widget<Checkbox>(
        find.descendant(of: find.ancestor(of: find.text(testo), matching: find.byType(Row)).first, matching: find.byType(Checkbox)));
    expect(casella('Solo fonti normative ufficiali vigenti').value, isFalse);
    expect(casella('Integra con ricerche su internet').onChanged, isNull); // nessun motore configurato

    await tester.tap(find.text('Energia'));
    await tester.pumpAndSettle();
    expect(c.argomento, 'energia');
    expect(casella('Solo fonti normative ufficiali vigenti').value, isTrue);
    expect(casella('Solo fonti normative ufficiali vigenti').onChanged, isNull); // non si toglie
    expect(find.textContaining('42 norme vigenti e 7 documenti'), findsOneWidget);
    await tester.tap(find.text('Integra con il RAG'));
    await tester.pumpAndSettle();
    expect(c.integraRag, isTrue);

    await tester.enterText(find.byType(TextField), 'Quali obblighi?');
    await tester.tap(find.byIcon(Icons.send));
    await tester.pumpAndSettle();
    expect(inviati.single['argomento'], 'energia');
    expect(inviati.single['fonti'], {'ufficiali': true, 'rag': true, 'internet': false});
    expect(find.textContaining('Fonti usate (2)'), findsOneWidget);
    await tester.tap(find.textContaining('Fonti usate (2)'));
    await tester.pumpAndSettle();
    expect(find.textContaining('art. 4, comma 1', findRichText: true), findsOneWidget);
    expect(find.byIcon(Icons.public), findsOneWidget);

    // le scelte restano con una nuova conversazione
    await tester.tap(find.text('Nuova conversazione'));
    await tester.pumpAndSettle();
    expect(c.argomento, 'energia');
    expect(c.integraRag, isTrue);
  });

  testWidgets('sottoargomento: menu, richiesta, etichetta del messaggio e ritorno a tutto l\'argomento', (tester) async {
    final richieste = <http.Request>[];
    final api = ApiClient('http://api.test', client: MockClient((r) async {
      richieste.add(r);
      switch (r.url.path) {
        case '/api/v1/assistente':
          return _json({
            'llm_esterno': false,
            'formati_documenti': ['pdf'],
            'argomenti': [
              {'codice': 'sicurezza', 'nome': 'Sicurezza', 'ordine': 1, 'sottoargomenti': [
                {'codice': 'cantieri', 'nome': 'Cantieri'},
                {'codice': 'dpi', 'nome': 'Dispositivi di protezione individuale'},
              ]},
              {'codice': 'energia', 'nome': 'Energia', 'ordine': 2},
            ],
            'ricerca_web_disponibile': false,
          });
        case '/api/v1/specialistica/argomenti':
          return _json([{'codice': 'sicurezza', 'nome': 'Sicurezza', 'conteggi': {'vigenti': 4}}]);
        case '/api/v1/assistente/messaggi':
          return _json({'testo': 'Serve il PSC.', 'fonti_usate': []});
      }
      return _json({});
    }));
    final c = ConversazioneAssistente();
    await _apri(tester, api, c);
    final menu = find.byKey(const ValueKey('sottoargomento-assistente'));
    expect(menu, findsNothing); // «Generale»
    await tester.tap(find.text('Energia'));
    await tester.pumpAndSettle();
    expect(menu, findsNothing); // argomento senza sottoargomenti
    await tester.tap(find.text('Sicurezza'));
    await tester.pumpAndSettle();
    expect(find.text('Tutto l\'argomento'), findsWidgets);

    // generico: la richiesta non ha il sottoargomento
    await tester.enterText(find.byType(TextField), 'Domanda generica');
    await tester.tap(find.byIcon(Icons.send));
    await tester.pumpAndSettle();
    Map<String, dynamic> ultima() =>
        jsonDecode(richieste.lastWhere((r) => r.url.path.endsWith('/messaggi')).body) as Map<String, dynamic>;
    expect(ultima().containsKey('sottoargomento'), isFalse);

    await tester.tap(menu);
    await tester.pumpAndSettle();
    await tester.tap(find.text('Cantieri').last);
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField), 'Quando serve il PSC?');
    await tester.tap(find.byIcon(Icons.send));
    await tester.pumpAndSettle();
    expect(ultima()['argomento'], 'sicurezza');
    expect(ultima()['sottoargomento'], 'cantieri');
    expect(find.text('Sicurezza · Cantieri'), findsOneWidget);

    // cambiando argomento si torna a «Tutto l'argomento»
    await tester.tap(find.text('Energia'));
    await tester.pumpAndSettle();
    expect(c.sottoargomento, isNull);
  });

  testWidgets('normativa regionale: menu Regione, conteggi regionali, regione nei messaggi, fonti regionali e bandi',
      (tester) async {
    final richieste = <http.Request>[];
    final api = ApiClient('http://api.test', client: MockClient((r) async {
      richieste.add(r);
      switch (r.url.path) {
        case '/api/v1/assistente':
          return _json({
            'llm_esterno': false,
            'formati_documenti': ['pdf'],
            'argomenti': [{'codice': 'energia', 'nome': 'Energia', 'ordine': 5}],
            'ricerca_web_disponibile': false,
            'regioni': [
              {'codice': 'emilia_romagna', 'nome': 'Emilia-Romagna', 'elenchi': true},
              {'codice': 'lombardia', 'nome': 'Lombardia', 'elenchi': false},
            ],
            'regione_ente': 'emilia_romagna',
          });
        case '/api/v1/specialistica/argomenti':
          final er = r.url.queryParameters['regione'] == 'emilia_romagna';
          return _json([
            {'codice': 'energia', 'nome': 'Energia', 'conteggi': {
              'vigenti': 42, 'documenti': 7, 'regionali': er ? 12 : 0, 'bandi_aperti': er ? 2 : 0}},
          ]);
        case '/api/v1/assistente/messaggi':
          return _json({
            'testo': 'Si applica la L.R. 26/2004.',
            'fonti_usate': [
              {'tipo': 'norma', 'estremi': 'L.R. 23 dicembre 2004, n. 26', 'ambito': 'regionale', 'regione': 'emilia_romagna',
               'url': 'https://demetra.regione.emilia-romagna.it/'},
              {'tipo': 'documento', 'estremi': 'Bando FESR per gli enti pubblici', 'ambito': 'regionale',
               'regione': 'emilia_romagna', 'scadenza': '2027-03-31', 'url': 'https://fesr.regione.emilia-romagna.it/'},
              {'tipo': 'norma', 'estremi': 'D.Lgs. 19 agosto 2005, n. 192', 'ambito': 'nazionale'},
            ],
          });
      }
      return _json({});
    }));
    final c = ConversazioneAssistente();
    await _apri(tester, api, c);
    expect(c.regione, 'emilia_romagna');
    expect(richieste.any((r) => r.url.queryParameters['regione'] == 'emilia_romagna'), isTrue);
    // con «Generale» il menu non c'è
    expect(find.byKey(const ValueKey('regione-assistente')), findsNothing);

    await tester.tap(find.text('Energia'));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('regione-assistente')), findsOneWidget);
    expect(find.textContaining('12 norme regionali (Emilia-Romagna) e 7 documenti'), findsOneWidget);
    expect(find.textContaining('2 bandi aperti agli enti pubblici'), findsOneWidget);

    await tester.enterText(find.byType(TextField), 'Quali obblighi?');
    await tester.tap(find.byIcon(Icons.send));
    await tester.pumpAndSettle();
    final domanda = richieste.lastWhere((r) => r.url.path.endsWith('/messaggi'));
    expect(jsonDecode(domanda.body)['regione'], 'emilia_romagna');
    expect(c.messaggi.first['regione'], 'emilia_romagna');
    expect(find.text('Energia · Emilia-Romagna'), findsOneWidget);
    expect(find.textContaining('Fonti usate (3)'), findsOneWidget);
    expect(find.textContaining('(2 regionali)'), findsOneWidget);
    await tester.tap(find.textContaining('Fonti usate (3)'));
    await tester.pumpAndSettle();
    expect(find.textContaining('regionale (Emilia-Romagna)', findRichText: true), findsNWidgets(2));
    expect(find.textContaining('scadenza 31/03/2027', findRichText: true), findsOneWidget);

    // un'altra regione per la conversazione: senza elenchi, solo norme nazionali
    await tester.tap(find.byKey(const ValueKey('regione-assistente')));
    await tester.pumpAndSettle();
    expect(find.text('Lombardia (solo norme nazionali)'), findsWidgets);
    await tester.tap(find.text('Lombardia (solo norme nazionali)').last);
    await tester.pumpAndSettle();
    expect(c.regione, 'lombardia');
    expect(richieste.last.url.queryParameters['regione'], 'lombardia');
    expect(find.textContaining('Lombardia: nessun elenco regionale, solo norme nazionali'), findsOneWidget);
    await tester.enterText(find.byType(TextField), 'E in Lombardia?');
    await tester.tap(find.byIcon(Icons.send));
    await tester.pumpAndSettle();
    final seconda = richieste.lastWhere((r) => r.url.path.endsWith('/messaggi'));
    tester.view.physicalSize = const Size(1200, 1000); // le due domande e le fonti aperte insieme
    await tester.pumpAndSettle();
    expect(jsonDecode(seconda.body)['regione'], 'lombardia');
    expect(find.text('Energia · Lombardia'), findsOneWidget);
    // la prima domanda resta con la sua regione
    expect(find.text('Energia · Emilia-Romagna'), findsOneWidget);

    // «Generale»: la regione non si invia
    await tester.tap(find.text('Generale'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField), 'Scrivi una email');
    await tester.tap(find.byIcon(Icons.send));
    await tester.pumpAndSettle();
    final generale = richieste.lastWhere((r) => r.url.path.endsWith('/messaggi'));
    expect(jsonDecode(generale.body)['regione'], isNull);
    expect(c.messaggi[c.messaggi.length - 2].containsKey('regione'), isFalse);

    // nuova conversazione: si torna alla regione dell'ente
    await tester.tap(find.text('Nuova conversazione'));
    await tester.pumpAndSettle();
    expect(c.regione, 'emilia_romagna');
  });

  testWidgets('specialistico: pulsante della fonte [N1] (presente, verde) e [N9] (non ricevuta)', (tester) async {
    final presente = CitazioneVerificata.daJson({
      'indice': 0, 'marcatore': '[N1]', 'documento': 'D.Lgs. 19 agosto 2005, n. 192, art. 6',
      'esito': 'fonte_presente', 'dopo': 'Testo dell\'articolo 6.', 'motivo': 'Passaggio ricevuto dall\'assistente',
    });
    final inventata = CitazioneVerificata.daJson({'indice': 1, 'marcatore': '[N9]', 'documento': 'Fonte [N9]',
        'esito': 'fonte_inesistente'});
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: Row(children: [
        PulsanteCitazione(citazione: presente),
        PulsanteCitazione(citazione: inventata),
      ])),
    ));
    expect(presente.diFonte, isTrue);
    expect(presente.colore(ThemeData().colorScheme), Colors.green.shade700);
    expect(inventata.colore(ThemeData().colorScheme), ThemeData().colorScheme.error);
    expect(find.text('[N1] D.Lgs. 19 agosto 2005, n. 192, art. 6'), findsOneWidget);
    await tester.tap(find.byType(PulsanteCitazione).first);
    await tester.pumpAndSettle();
    expect(find.text('Citata come [N1]'), findsOneWidget);
    expect(find.text('Passaggio ricevuto'), findsOneWidget);
    expect(find.text('Fonte tra quelle ricevute dall\'assistente'), findsOneWidget);
  });
}
