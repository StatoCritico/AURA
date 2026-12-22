import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/stato/voci_menu.dart';
import 'package:atti_pa/ui/archivi/argomenti.dart';
import 'package:atti_pa/ui/archivi/ricerca_web.dart';
import 'package:atti_pa/ui/crediti.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// Archivi → Argomenti e Ricerca web (assistente specialistico, 10/12/2026).
http.Response _json(Object? corpo, [int stato = 200]) =>
    http.Response(jsonEncode(corpo), stato, headers: {'content-type': 'application/json; charset=utf-8'});

Future<void> _apri(WidgetTester tester, http.Client client, Widget pagina) async {
  tester.view.physicalSize = const Size(1600, 1200);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(Provider<ApiClient>.value(
    value: ApiClient('http://prova', client: client),
    child: MaterialApp(home: Scaffold(body: pagina)),
  ));
  await tester.pumpAndSettle();
}

void main() {
  test('voci del menu: Argomenti e Ricerca web dopo Server MCP', () {
    final chiavi = [for (final v in vociMenu) v.chiave];
    final i = chiavi.indexOf('archivi.server_mcp');
    expect(chiavi.sublist(i + 1, i + 3), ['archivi.argomenti', 'archivi.ricerca_web']);
    expect(chiaveScheda('archivi', 'Argomenti'), 'archivi.argomenti');
    expect(chiaveScheda('archivi', 'Ricerca web'), 'archivi.ricerca_web');
  });

  testWidgets('argomenti: conteggi, fonti con filtri, conferma delle novità', (tester) async {
    final richieste = <http.Request>[];
    final fonti = [
      {'id': 1, 'chiave': 'dlgs-2005-192', 'tipo': 'decreto_legislativo', 'estremi': 'D.Lgs. 19 agosto 2005, n. 192',
       'titolo': 'Rendimento energetico nell\'edilizia', 'stato': 'vigente', 'origine': 'pacchetto', 'confermata': true,
       'url': null, 'testo_aggiornato_il': '2026-12-10T02:00:00'},
      {'id': 2, 'chiave': 'gse-ct3', 'tipo': 'regola_tecnica_gse', 'estremi': 'GSE – Regole applicative Conto Termico 3.0',
       'stato': 'da_verificare', 'origine': 'notturno', 'confermata': false, 'url': 'https://www.gse.it/'},
    ];
    final client = MockClient((r) async {
      richieste.add(r);
      switch (r.url.path) {
        case '/api/v1/specialistica/argomenti':
          return _json([
            {'codice': 'energia', 'nome': 'Energia', 'ordine': 5,
             'conteggi': {'norme': 40, 'vigenti': 38, 'abrogate': 2, 'documenti': 6, 'da_verificare': 1, 'passaggi': 900}},
            {'codice': 'ambiente', 'nome': 'Ambiente', 'ordine': 1, 'conteggi': {'vigenti': 20, 'documenti': 3}},
          ]);
        case '/api/v1/specialistica/argomenti/ambiente/fonti':
        case '/api/v1/specialistica/argomenti/energia/fonti':
          final stato = r.url.queryParameters['stato'];
          return _json([for (final f in fonti) if (stato == null || f['stato'] == stato) f]);
        case '/api/v1/specialistica/fonti/2':
          return _json({...fonti[1], ...jsonDecode(r.body) as Map<String, dynamic>});
      }
      return _json({});
    });
    await _apri(tester, client, const ArgomentiPanel());
    // il primo argomento secondo l'ordine è Ambiente
    expect(find.text('20 vigenti · 3 documenti'), findsOneWidget);
    expect(richieste.any((r) => r.url.path.endsWith('/argomenti/ambiente/fonti')), isTrue);
    await tester.tap(find.text('Energia'));
    await tester.pumpAndSettle();
    expect(find.text('38 vigenti · 2 abrogate · 6 documenti · 900 passaggi'), findsOneWidget);
    expect(find.text('D.Lgs. 19 agosto 2005, n. 192'), findsOneWidget);

    // la conferma vale solo per le novità del notturno
    await tester.tap(find.text('GSE – Regole applicative Conto Termico 3.0'));
    await tester.pump(const Duration(milliseconds: 400)); // il clic singolo attende il doppio clic
    await tester.pumpAndSettle();
    await tester.tap(find.text('Conferma'));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(FilledButton, 'Conferma'));
    await tester.pumpAndSettle();
    final put = richieste.lastWhere((r) => r.method == 'PUT');
    expect(put.url.path, '/api/v1/specialistica/fonti/2');
    expect(jsonDecode(put.body), {'confermata': true, 'stato': 'vigente'});
  });

  testWidgets('argomenti: stato del giro notturno e server di distribuzione', (tester) async {
    final richieste = <http.Request>[];
    final client = MockClient((r) async {
      richieste.add(r);
      if (r.url.path == '/api/v1/specialistica/stato') {
        return _json({
          'ultimo_giro': {'inizio': '2026-12-10T02:00:00', 'fine': '2026-12-10T02:20:00', 'esito': 'PARZIALE',
                          'dettagli': {'energia': {'norme': 40, 'errori': 1}, 'corte_conti': 'sito non raggiungibile'}},
          'server': {'url': 'https://distribuzione.example/specialistica/', 'ultimo_controllo': '2026-12-10T02:20:00',
                     'versione_installata': '2026.12.1', 'versione_disponibile': '2026.12.2',
                     'aggiornamento_disponibile': true, 'errore': null},
          'ricerca_web': {'provider': 'brave', 'configurata': true},
        });
      }
      return _json(r.url.path.endsWith('/argomenti') ? [] : {});
    });
    await _apri(tester, client, const ArgomentiPanel());
    expect(find.textContaining('Nessun argomento'), findsOneWidget);
    await tester.tap(find.text('Aggiornamento e distribuzione'));
    await tester.pumpAndSettle();
    expect(find.textContaining('completato con errori'), findsOneWidget);
    expect(find.text('Versione disponibile: 2026.12.2'), findsOneWidget);
    await tester.tap(find.text('Applica aggiornamento'));
    await tester.pumpAndSettle();
    expect(find.textContaining('2026.12.2'), findsWidgets);
    await tester.tap(find.widgetWithText(FilledButton, 'Conferma'));
    await tester.pumpAndSettle();
    expect(richieste.any((r) => r.method == 'POST' && r.url.path == '/api/v1/specialistica/server/applica'), isTrue);
    await tester.tap(find.text('Aggiorna ora'));
    await tester.pumpAndSettle();
    expect(richieste.any((r) => r.method == 'POST' && r.url.path == '/api/v1/specialistica/aggiorna'), isTrue);
  });

  testWidgets('«Aggiorna ora»: in coda, poi passo, contatore, atto in corso e tempo che manca', (tester) async {
    var letture = 0;
    final client = MockClient((r) async {
      if (r.url.path != '/api/v1/specialistica/stato') return _json(r.url.path.endsWith('/argomenti') ? [] : {});
      letture++;
      return _json({
        'ultimo_giro': letture == 1
            ? {'stato': 'IN_CODA', 'inizio': null, 'fine': null, 'dettagli': {}}
            : letture == 2
                ? {'inizio': '2026-12-22T17:00:00', 'fine': null, 'dettagli': {
                    'fase': 'testi', 'battito': '2026-12-22T17:10:00',
                    'avanzamento': {'passo': 2, 'passi': 5, 'nome': 'Testi delle norme', 'fatti': 100, 'totale': 400,
                        'dettaglio': 'Energia: D.Lgs. 199/2021', 'inizio_passo': '2026-12-22T17:00:00',
                        'conti': {'aggiornate': 7, 'invariate': 92, 'errori': 1}}}}
                : {'inizio': '2026-12-22T17:00:00', 'fine': '2026-12-22T17:40:00', 'esito': 'OK', 'dettagli': {}},
        'server': {}, 'ricerca_web': null,
      }); // fmt: skip
    });
    await _apri(tester, client, const ArgomentiPanel());
    await tester.tap(find.text('Aggiornamento e distribuzione'));
    for (var i = 0; i < 5; i++) {
      await tester.pump(const Duration(milliseconds: 200));
    }
    expect(find.textContaining('Giro in coda'), findsOneWidget);
    await tester.pump(const Duration(seconds: 5));
    await tester.pump(const Duration(milliseconds: 100));
    expect(find.text('Passo 2 di 5 · Testi delle norme · 100 di 400 (25%)'), findsOneWidget);
    expect(find.text('Ora: Energia: D.Lgs. 199/2021'), findsOneWidget);
    expect(find.text('7 aggiornate · 92 invariate · 1 con errori'), findsOneWidget);
    expect(find.textContaining('mancano circa 30 minuti'), findsOneWidget);
    expect(tester.widget<LinearProgressIndicator>(find.byType(LinearProgressIndicator)).value, 0.25);
    await tester.pump(const Duration(seconds: 5));
    await tester.pumpAndSettle();
    expect(find.textContaining('Ultimo giro:'), findsOneWidget);
  });

  testWidgets('ricerca web: provider, chiave solo in scrittura, domini e prova', (tester) async {
    final inviati = <Map<String, dynamic>>[];
    var config = <String, dynamic>{'provider': 'nessuno', 'chiave_impostata': false, 'domini_preferiti': ['normattiva.it'], 'max_risultati': 5};
    final client = MockClient((r) async {
      if (r.method == 'PUT') {
        final d = jsonDecode(r.body) as Map<String, dynamic>;
        inviati.add(d);
        config = {...config, ...Map.of(d)..remove('chiave'), 'chiave_impostata': true};
        return _json(config);
      }
      if (r.url.path.endsWith('/prova')) {
        return _json({
          'domanda_inviata': 'conto termico per [ENTE_1]',
          'risultati': [{'titolo': 'Conto Termico 3.0', 'url': 'https://www.gse.it/ct', 'estratto': 'Regole applicative'}],
        });
      }
      return _json(config);
    });
    await _apri(tester, client, const RicercaWebPanel());
    expect(find.text('normattiva.it'), findsOneWidget);
    expect(find.textContaining('Chiave API'), findsNothing); // «Nessuno»: niente chiave
    await tester.tap(find.text('Brave Search'));
    await tester.pumpAndSettle();
    expect(find.text('Nessuna chiave impostata'), findsOneWidget);
    await tester.enterText(find.widgetWithText(TextField, 'Chiave API di Brave Search'), 'bsa_prova');
    await tester.enterText(find.widgetWithText(TextField, 'Nuovo dominio'), 'https://www.gse.it/pagina');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();
    expect(find.text('www.gse.it'), findsOneWidget);
    await tester.tap(find.text('Salva'));
    await tester.pumpAndSettle();
    expect(inviati.single, {
      'provider': 'brave',
      'domini_preferiti': ['normattiva.it', 'www.gse.it'],
      'max_risultati': 5,
      'chiave': 'bsa_prova',
    });
    expect(find.text('Chiave impostata (cifrata): scrivine una nuova per sostituirla'), findsOneWidget);
    expect(find.textContaining('pseudonimizzate'), findsWidgets);

    await tester.enterText(find.widgetWithText(TextField, 'Domanda di prova'), 'conto termico');
    await tester.tap(find.widgetWithText(OutlinedButton, 'Prova'));
    await tester.pumpAndSettle();
    expect(find.text('Conto Termico 3.0'), findsOneWidget);
    expect(find.textContaining('[ENTE_1]'), findsOneWidget);
  });

  testWidgets('ricerca web: SearXNG con l\'indirizzo al posto della chiave', (tester) async {
    final inviati = <Map<String, dynamic>>[];
    var config = <String, dynamic>{'provider': 'nessuno', 'chiave_impostata': false, 'indirizzo': '',
        'chiave_searxng_impostata': false, 'domini_preferiti': <String>[], 'max_risultati': 5};
    final client = MockClient((r) async {
      if (r.method == 'PUT') {
        final d = jsonDecode(r.body) as Map<String, dynamic>;
        inviati.add(d);
        config = {...config, ...Map.of(d)..remove('chiave_searxng'), 'chiave_searxng_impostata': d.containsKey('chiave_searxng')};
        return _json(config);
      }
      return _json(config);
    });
    await _apri(tester, client, const RicercaWebPanel());
    expect(find.textContaining('1.000 ricerche al mese, senza carta di credito'), findsOneWidget); // Tavily
    expect(find.textContaining('SearXNG: gratuito e senza chiave'), findsOneWidget);
    await tester.tap(find.text('SearXNG (gratuito, sul server dell\'ente)'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Chiave API'), findsNothing); // nessuna chiave API: l'indirizzo
    final indirizzo = find.widgetWithText(TextField, 'Indirizzo del server SearXNG');
    expect(indirizzo, findsOneWidget);
    expect(tester.widget<TextField>(indirizzo).controller!.text, indirizzoSearxngPredefinito);
    await tester.enterText(indirizzo, 'searxng:8080');
    await tester.tap(find.text('Salva'));
    await tester.pumpAndSettle();
    expect(inviati, isEmpty); // indirizzo senza http://
    await tester.enterText(indirizzo, 'http://searxng:8080');
    await tester.tap(find.text('Salva'));
    await tester.pumpAndSettle();
    expect(inviati.single, {
      'provider': 'searxng',
      'domini_preferiti': <String>[],
      'max_risultati': 5,
      'indirizzo': 'http://searxng:8080',
    });
    expect(find.text('Solo se il server è protetto (intestazione Authorization)'), findsOneWidget);
    expect(find.byType(CreditiPagina), findsOneWidget);
  });

  testWidgets('argomenti: fonti regionali, filtri per ambito e regione, bando nel modulo', (tester) async {
    final richieste = <http.Request>[];
    final fonti = [
      {'id': 1, 'chiave': 'lr-er-2004-26', 'tipo': 'legge_regionale', 'estremi': 'L.R. 23 dicembre 2004, n. 26',
       'stato': 'vigente', 'origine': 'pacchetto', 'confermata': true, 'ambito': 'regionale', 'regione': 'emilia_romagna',
       'url': 'https://demetra.regione.emilia-romagna.it/'},
      {'id': 2, 'chiave': 'bando-fesr', 'tipo': 'bando', 'estremi': 'Bando FESR efficienza energetica',
       'stato': 'vigente', 'origine': 'notturno', 'confermata': true, 'ambito': 'regionale', 'regione': 'emilia_romagna',
       'scadenza': '2027-03-31', 'stato_bando': 'aperto', 'destinatari': ['enti_pubblici'],
       'programma': 'PR FESR 2021-2027', 'url': 'https://fesr.regione.emilia-romagna.it/'},
    ];
    final client = MockClient((r) async {
      richieste.add(r);
      switch (r.url.path) {
        case '/api/v1/specialistica/argomenti':
          return _json([
            {'codice': 'energia', 'nome': 'Energia', 'ordine': 5,
             'conteggi': {'vigenti': 38, 'documenti': 6, 'regionali': 12, 'bandi_aperti': 2}},
          ]);
        case '/api/v1/specialistica/regioni':
          return _json([
            {'codice': 'emilia_romagna', 'nome': 'Emilia-Romagna', 'elenchi': true, 'fonti': []},
            {'codice': 'lombardia', 'nome': 'Lombardia', 'elenchi': false, 'fonti': []},
          ]);
        case '/api/v1/specialistica/impostazioni':
          return _json({'regione': 'emilia_romagna'});
        case '/api/v1/specialistica/argomenti/energia/fonti':
          if (r.method == 'POST') return _json({'id': 3, ...jsonDecode(r.body) as Map<String, dynamic>}, 201);
          final ambito = r.url.queryParameters['ambito'];
          return _json([for (final f in fonti) if (ambito == null || f['ambito'] == ambito) f]);
      }
      return _json({});
    });
    await _apri(tester, client, const ArgomentiPanel());
    expect(find.text('38 vigenti · 6 documenti · 12 regionali · 2 bandi aperti'), findsOneWidget);
    // colonne: ambito, regione (nome), scadenza, stato del bando, destinatari
    expect(find.text('Regionale'), findsWidgets);
    expect(find.text('Emilia-Romagna'), findsWidgets);
    expect(find.text('31/03/2027'), findsOneWidget);
    expect(find.text('Aperto'), findsOneWidget);
    expect(find.text('Enti pubblici'), findsOneWidget);

    // filtri per ambito e regione
    await tester.tap(find.widgetWithText(DropdownButtonFormField<String?>, 'Ambito'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('UE').last);
    await tester.pumpAndSettle();
    expect(richieste.last.url.queryParameters['ambito'], 'ue');
    expect(find.text('Nessuna fonte con questi filtri'), findsOneWidget);
    await tester.tap(find.widgetWithText(DropdownButtonFormField<String?>, 'Regione'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Lombardia').last);
    await tester.pumpAndSettle();
    expect(richieste.last.url.queryParameters, {'ambito': 'ue', 'regione': 'lombardia'});

    // nuova fonte di tipo bando: ambito regionale con la regione del filtro, campi del bando
    await tester.tap(find.text('Aggiungi'));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(DropdownButtonFormField<String>, 'Tipo'));
    await tester.pumpAndSettle();
    // l'ultima voce del menu: si scorre fino a vederla
    await tester.scrollUntilVisible(find.text('Documento – Bando'), 200, scrollable: find.byType(Scrollable).last);
    await tester.tap(find.text('Documento – Bando').last);
    await tester.pumpAndSettle();
    final dialogo = find.byType(AlertDialog);
    expect(find.descendant(of: dialogo, matching: find.text('Stato del bando')), findsOneWidget);
    await tester.enterText(find.descendant(of: dialogo, matching: find.widgetWithText(TextField, 'Estremi')), 'Bando FESR 2027');
    await tester.enterText(
        find.descendant(of: dialogo, matching: find.widgetWithText(TextField, 'Collegamento')), 'https://fesr.regione.emilia-romagna.it/bando');
    await tester.enterText(find.descendant(of: dialogo, matching: find.widgetWithText(TextField, 'Scadenza')), '31/03/2027');
    await tester.tap(find.descendant(of: dialogo, matching: find.widgetWithText(FilledButton, 'Aggiungi')));
    await tester.pumpAndSettle();
    expect(find.textContaining('AAAA-MM-GG'), findsWidgets); // data non valida: il modulo resta
    expect(richieste.any((r) => r.method == 'POST'), isFalse);
    await tester.enterText(find.descendant(of: dialogo, matching: find.widgetWithText(TextField, 'Scadenza')), '2027-03-31');
    await tester.tap(find.widgetWithText(FilterChip, 'Imprese'));
    await tester.pumpAndSettle();
    // l'ambito diventa regionale: la regione è quella scelta nel filtro
    await tester.tap(find.descendant(of: dialogo, matching: find.widgetWithText(DropdownButtonFormField<String>, 'Ambito')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Regionale').last);
    await tester.pumpAndSettle();
    await tester.tap(find.descendant(of: dialogo, matching: find.widgetWithText(FilledButton, 'Aggiungi')));
    await tester.pumpAndSettle();
    final post = richieste.lastWhere((r) => r.method == 'POST');
    final corpo = jsonDecode(post.body) as Map<String, dynamic>;
    expect(corpo['tipo'], 'bando');
    expect(corpo['ambito'], 'regionale');
    expect(corpo['regione'], 'lombardia');
    expect(corpo['scadenza'], '2027-03-31');
    expect(corpo['stato_bando'], 'aperto');
    expect(corpo['destinatari'], ['enti_pubblici', 'imprese']);
  });

  testWidgets('argomenti: regione dell\'ente in Aggiornamento e distribuzione', (tester) async {
    final richieste = <http.Request>[];
    var regione = 'emilia_romagna';
    final client = MockClient((r) async {
      richieste.add(r);
      switch (r.url.path) {
        case '/api/v1/specialistica/regioni':
          return _json([
            {'codice': 'emilia_romagna', 'nome': 'Emilia-Romagna', 'elenchi': true},
            {'codice': 'marche', 'nome': 'Marche', 'elenchi': false},
          ]);
        case '/api/v1/specialistica/impostazioni':
          if (r.method == 'PUT') regione = (jsonDecode(r.body) as Map)['regione'] as String;
          return _json({'regione': regione});
        case '/api/v1/specialistica/stato':
          return _json({'ultimo_giro': null, 'server': {}, 'ricerca_web': null});
      }
      return _json(r.url.path.endsWith('/argomenti') ? [] : {});
    });
    await _apri(tester, client, const ArgomentiPanel());
    await tester.tap(find.text('Aggiornamento e distribuzione'));
    await tester.pumpAndSettle();
    expect(find.text('Regione dell\'ente'), findsWidgets);
    expect(find.text('Emilia-Romagna'), findsOneWidget);
    final salva = find.widgetWithText(FilledButton, 'Salva la regione');
    expect(tester.widget<FilledButton>(salva).onPressed, isNull); // nessuna modifica
    await tester.tap(find.text('Emilia-Romagna'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Marche').last);
    await tester.pumpAndSettle();
    await tester.tap(salva);
    await tester.pumpAndSettle();
    final put = richieste.lastWhere((r) => r.method == 'PUT');
    expect(put.url.path, '/api/v1/specialistica/impostazioni');
    expect(jsonDecode(put.body), {'regione': 'marche'});
    expect(find.text('Marche'), findsOneWidget);
  });
}
