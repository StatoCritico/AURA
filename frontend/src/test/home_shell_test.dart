import 'dart:convert';
import 'dart:io';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/stato/auth_state.dart';
import 'package:atti_pa/ui/admin/ente_accesso.dart';
import 'package:atti_pa/ui/assistente/assistente_page.dart';
import 'package:atti_pa/ui/comuni.dart';
import 'package:atti_pa/ui/home_shell.dart';
import 'package:atti_pa/ui/lavori_in_corso.dart';
import 'package:atti_pa/ui/patrimonio/edifici_mappa_page.dart';
import 'package:atti_pa/ui/logo_ente.dart';
import 'package:atti_pa/ui/navigazione.dart';
import 'package:atti_pa/ui/performance/performance_page.dart';
import 'package:atti_pa/ui/libreria/libreria_page.dart';
import 'package:atti_pa/ui/ricerche/ricerche_page.dart';
import 'package:atti_pa/ui/trasparenza/trasparenza_page.dart';
import 'package:atti_pa/ui/trasparenza_sito/obblighi_page.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// Una voce del menu laterale (la Home ripete i nomi dei moduli).
Finder _nelMenu(String voce) => find.descendant(of: find.byType(MenuLaterale), matching: find.text(voce));

void main() {
  testWidgets('ogni selezione di una voce del menu ricarica la pagina', (tester) async {
    tester.view.physicalSize = const Size(1400, 900); // menu laterale
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);

    final richieste = <String>[];
    final api = ApiClient(
      'http://api.test',
      client: MockClient((r) async {
        richieste.add(r.url.path);
        return http.Response(jsonEncode([]), 200, headers: {'content-type': 'application/json'});
      }),
    );
    final utente = Utente.daJson({
      'id': 'u1',
      'username': 'prova',
      'nome_completo': 'Utente di prova',
      'ruoli': ['CONTROLLORE'],
      'ente': {'codice': 'prova', 'nome': 'Ente di prova', 'moduli': ['redazione']},
    });

    final auth = AuthState(api)
      ..utente = utente
      ..stato = StatoAuth.autenticato;
    await tester.pumpWidget(MultiProvider(
      providers: [
        Provider<ApiClient>.value(value: api),
        ChangeNotifierProvider<AuthState>.value(value: auth),
      ],
      child: MaterialApp(home: HomeShell(utente: utente)),
    ));
    await tester.pumpAndSettle();
    int elenchi() => richieste.where((p) => p == '/api/v1/controllo/controlli').length;
    expect(elenchi(), 0); // all'avvio è aperta la Home
    expect(richieste, contains('/api/v1/home'));

    // la Redazione è una voce sola, "Atti", con una scheda per ruolo
    await tester.tap(_nelMenu('Atti'));
    await tester.pumpAndSettle();
    expect(find.widgetWithText(Tab, 'Libreria normativa'), findsOneWidget);
    expect(find.widgetWithText(Tab, 'Le mie bozze'), findsNothing); // non è redattore
    await tester.tap(find.widgetWithText(Tab, 'Controllo atti'));
    await tester.pumpAndSettle();
    expect(elenchi(), 1);

    await tester.tap(_nelMenu('Atti'));
    await tester.pumpAndSettle();
    expect(elenchi(), 1); // riaperta sulla prima scheda
    await tester.tap(find.widgetWithText(Tab, 'Controllo atti'));
    await tester.pumpAndSettle();
    expect(elenchi(), 2); // riselezionando la voce i dati vengono richiesti di nuovo
  });

  testWidgets('le pagine aperte lasciano il menu visibile e chiedono prima di uscire', (tester) async {
    tester.view.physicalSize = const Size(1400, 900);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final api = ApiClient(
      'http://api.test',
      client: MockClient((r) async => http.Response(jsonEncode([]), 200, headers: {'content-type': 'application/json'})),
    );
    final utente = Utente.daJson({
      'id': 'u1',
      'username': 'prova',
      'nome_completo': 'Utente di prova',
      'ruoli': ['CONTROLLORE'],
      'ente': {'codice': 'prova', 'nome': 'Ente di prova', 'moduli': ['redazione']},
    });
    final auth = AuthState(api)
      ..utente = utente
      ..stato = StatoAuth.autenticato;
    await tester.pumpWidget(MultiProvider(
      providers: [
        Provider<ApiClient>.value(value: api),
        ChangeNotifierProvider<AuthState>.value(value: auth),
      ],
      child: MaterialApp(home: HomeShell(utente: utente)),
    ));
    await tester.pumpAndSettle();

    await tester.tap(_nelMenu('Atti')); // AURA: la prima scheda è Fasi, si apre la libreria normativa
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(Tab, 'Libreria normativa'));
    await tester.pumpAndSettle();
    var richieste = 0;
    Navigator.of(tester.element(find.byType(LibreriaPage))).push(MaterialPageRoute(
      builder: (_) => PopScope(
        canPop: false,
        onPopInvokedWithResult: (_, _) => richieste++,
        child: const Scaffold(body: Text('Dettaglio')),
      ),
    ));
    await tester.pumpAndSettle();
    expect(find.text('Dettaglio'), findsOneWidget);
    expect(_nelMenu('AURA-Home'), findsOneWidget); // il menu resta

    await tester.tap(_nelMenu('AURA-Home'));
    await tester.pumpAndSettle();
    expect(find.text('Dettaglio'), findsOneWidget); // non si perde nulla senza conferma
    expect(richieste, 1);
  });

  testWidgets('la struttura si sceglie nel profilo una sola volta', (tester) async {
    tester.view.physicalSize = const Size(1400, 900);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    Map<String, dynamic>? inviato;
    final strutture = [
      {'id': 's1', 'codice': 'SETTORE 2', 'descrizione': 'Risorse umane', 'attiva': true},
      {'id': 's2', 'codice': 'SETTORE 9', 'descrizione': 'Soppresso', 'attiva': false},
    ];
    Map<String, dynamic> utente(String? struttura) => {
          'id': 'u1', 'username': 'referente', 'nome_completo': 'Referente', 'ruoli': ['ANTICORRUZIONE_REFERENTE'],
          'struttura_id': struttura, 'ente': {'codice': 'prova', 'nome': 'Ente di prova', 'moduli': <String>[]},
        };
    final api = ApiClient('http://api.test', client: MockClient((r) async {
      if (r.method == 'PUT') {
        inviato = jsonDecode(r.body) as Map<String, dynamic>;
        return http.Response(jsonEncode(utente(inviato!['struttura_id'] as String?)), 200,
            headers: {'content-type': 'application/json'});
      }
      return http.Response(jsonEncode(r.url.path.endsWith('/strutture') ? strutture : []), 200,
          headers: {'content-type': 'application/json'});
    }));
    final auth = AuthState(api)
      ..utente = Utente.daJson(utente(null))
      ..stato = StatoAuth.autenticato;
    await tester.pumpWidget(MultiProvider(
      providers: [
        Provider<ApiClient>.value(value: api),
        ChangeNotifierProvider<AuthState>.value(value: auth),
      ],
      child: MaterialApp(home: HomeShell(utente: auth.utente!)),
    ));
    await tester.pumpAndSettle();

    Future<void> apriProfilo() async {
      await tester.tap(find.byType(CircleAvatar));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Il mio profilo'));
      await tester.pumpAndSettle();
    }

    await apriProfilo();
    await tester.tap(find.text('Non indicata'));
    await tester.pumpAndSettle();
    expect(find.text('SETTORE 9 - Soppresso'), findsNothing); // le disattivate non si scelgono
    await tester.tap(find.text('SETTORE 2 - Risorse umane').last);
    await tester.pumpAndSettle();
    await tester.tap(find.text('Salva'));
    await tester.pumpAndSettle();
    expect(inviato?['struttura_id'], 's1');
    expect(auth.utente!.strutturaId, 's1');

    // assegnata: si vede ma non si cambia (prima sparisce il messaggio sopra l'avatar)
    await tester.pump(const Duration(seconds: 5));
    await tester.pumpAndSettle();
    await apriProfilo();
    expect(find.text('SETTORE 2 - Risorse umane'), findsOneWidget);
    expect(find.text('Per cambiarla rivolgiti all\'amministratore.'), findsOneWidget);
    expect(find.byType(DropdownButtonFormField<String?>), findsNothing);
  });

  testWidgets('la Home: saluto, messaggio dell\'ente, cose da fare che portano al modulo', (tester) async {
    tester.view.physicalSize = const Size(1400, 1100);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final richieste = <String>[];
    final api = ApiClient('http://api.test', client: MockClient((r) async {
      richieste.add(r.url.path);
      final corpo = r.url.path.endsWith('/home')
          ? {
              'benvenuto': 'Entro il 31/01 il monitoraggio delle misure',
              'da_fare': [
                {'voce': 'Atti', 'dove': 'Controllo atti', 'numero': 2, 'testo': '2 sessioni di controllo aperte'},
              ],
            }
          : <dynamic>[];
      return http.Response(jsonEncode(corpo), 200, headers: {'content-type': 'application/json; charset=utf-8'});
    }));
    final utente = Utente.daJson({
      'id': 'u1', 'username': 'prova', 'nome_completo': 'Maria Rossi', 'ruoli': ['CONTROLLORE'],
      'ente': {'codice': 'prova', 'nome': 'Comune di Prova', 'moduli': ['redazione']},
    });
    final auth = AuthState(api)
      ..utente = utente
      ..stato = StatoAuth.autenticato;
    await tester.pumpWidget(MultiProvider(
      providers: [Provider<ApiClient>.value(value: api), ChangeNotifierProvider<AuthState>.value(value: auth)],
      child: MaterialApp(home: HomeShell(utente: utente)),
    ));
    await tester.pumpAndSettle();
    expect(find.textContaining(', Maria Rossi'), findsOneWidget);
    expect(find.text('Entro il 31/01 il monitoraggio delle misure', findRichText: true), findsOneWidget);
    expect(find.text('I tuoi moduli'), findsOneWidget);
    expect(find.text('Atti › Controllo atti'), findsOneWidget);
    await tester.tap(find.text('2 sessioni di controllo aperte'));
    await tester.pumpAndSettle();
    expect(richieste, contains('/api/v1/controllo/controlli')); // aperta la scheda del controllo
  });

  testWidgets('la voce Assistenza del menu mostra il testo dell\'ente', (tester) async {
    tester.view.physicalSize = const Size(1400, 1100);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final api = ApiClient(
      'http://api.test',
      client: MockClient((r) async => http.Response(jsonEncode([]), 200, headers: {'content-type': 'application/json'})),
    );
    Utente utenteCon(String? assistenza) => Utente.daJson({
          'id': 'u1', 'username': 'prova', 'nome_completo': 'Utente di prova', 'ruoli': ['CONTROLLORE'],
          'ente': {'codice': 'prova', 'nome': 'Ente di prova', 'moduli': ['redazione'], 'assistenza': assistenza},
        });
    Future<void> apri(Utente utente) async {
      final auth = AuthState(api)
        ..utente = utente
        ..stato = StatoAuth.autenticato;
      await tester.pumpWidget(MultiProvider(
        providers: [
          Provider<ApiClient>.value(value: api),
          ChangeNotifierProvider<AuthState>.value(value: auth),
        ],
        child: MaterialApp(home: HomeShell(key: UniqueKey(), utente: utente)),
      ));
      await tester.pumpAndSettle();
      await tester.tap(find.byTooltip('Utente di prova'));
      await tester.pumpAndSettle();
    }

    await apri(utenteCon('Chiama l\'interno 1234 o scrivi a help@ente.it'));
    await tester.tap(find.text('Assistenza'));
    await tester.pumpAndSettle();
    expect(find.textContaining('interno 1234'), findsOneWidget);
    expect(find.text('help@ente.it'), findsOneWidget);
    await tester.tap(find.text('Chiudi'));
    await tester.pumpAndSettle();

    await apri(utenteCon('  '));
    expect(find.text('Assistenza'), findsNothing); // non configurato: niente voce
  });

  group('menu principale secondo lo spazio', () {
    // amministratore di un ente con tutti i moduli: 10 voci (Assistente in Atti; Verifiche ANAC,
    // Anticorruzione e Performance in Trasparenza; Ricerche e feedback in Strumenti)
    const ordine = [
      'AURA-Home', 'Patrimonio', 'Programmazione', 'Contratti', 'Atti', 'Procedimento', 'Contabilità', 'BIM', 'Affitti', 'Manutenzione', 'Prev. incendi', 'Energia', 'Archivi',
      'Trasparenza', 'Strumenti', 'Amministrazione',
    ];
    const tuttiIModuli = ['redazione', 'trasparenza', 'anticorruzione', 'performance', 'assistente'];
    Map<String, dynamic> utenteCon(List<String> ruoli, List<String> moduli) => {
          'id': 'u1', 'username': 'utente', 'nome_completo': 'Amministratore', 'ruoli': ruoli,
          'ente': {'codice': 'prova', 'nome': 'Ente di prova', 'moduli': moduli},
        };

    Future<void> apri(WidgetTester tester, Size misura,
        {List<String> ruoli = const ['ADMIN'], List<String> moduli = tuttiIModuli}) async {
      // il font vero dell'app: le misure delle barre dipendono dal testo
      await tester.runAsync(() async {
        final roboto = FontLoader('Roboto');
        for (final f in ['Regular', 'Medium', 'Bold']) {
          roboto.addFont(File('assets/fonts/Roboto-$f.ttf').readAsBytes().then(ByteData.sublistView));
        }
        await roboto.load();
      });
      tester.view.physicalSize = misura;
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      final api = ApiClient(
        'http://api.test',
        client: MockClient((r) async => http.Response(
            jsonEncode(r.url.path.endsWith('/performance/contesto')
                ? {'amministratore': true, 'approvatore': true, 'misure': true, 'da_decidere': 0}
                : r.url.path == '/api/v1/archivi/fonti'
                ? {
                    'fonti': [
                      {'id': 'normattiva', 'codice': 'normattiva', 'nome': 'Normattiva', 'pianificazione': 'ogni notte'}
                    ],
                    'tipi': {'NORMATTIVA': 'Normattiva'},
                  }
                : r.url.path.endsWith('/patrimonio/mappa/config')
                ? {'fonti': <Object>[], 'riquadro': [[43.7, 11.4], [44.8, 12.85]], 'zoom_dettaglio': 16, 'edifici3d': ''}
                : r.url.path.endsWith('/patrimonio/mappa/sedi')
                ? {
                    'sedi': [
                      {'id': 7, 'codice': '4BUF', 'denominazione': 'Ospedale Bufalini', 'tipo': 'edificio', 'categoria': 'ospedale', 'lat': 44.14,
                        'lon': 12.24, 'comune': 'Cesena', 'indirizzo': 'Viale Ghirotti 286', 'ambito': 'Cesena'},
                    ],
                    'diagnosi': {'totale': 1, 'con_coordinate': 1, 'messaggio': ''},
                  }
                : []),
            200,
            headers: {'content-type': 'application/json'})),
      );
      final utente = Utente.daJson(utenteCon(ruoli, moduli));
      final auth = AuthState(api)
        ..utente = utente
        ..stato = StatoAuth.autenticato;
      await tester.pumpWidget(MultiProvider(
        providers: [Provider<ApiClient>.value(value: api), ChangeNotifierProvider<AuthState>.value(value: auth)],
        child: MaterialApp(home: HomeShell(utente: utente)),
      ));
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull); // niente overflow
    }

    test('la scelta segue le misure: sempre a sinistra, hamburger solo sul telefono', () {
      expect(MenuPrincipale.scegli(const Size(1920, 1000)), MenuPrincipale.laterale);
      expect(MenuPrincipale.scegli(const Size(1366, 450)), MenuPrincipale.laterale);
      expect(MenuPrincipale.scegli(const Size(800, 900)), MenuPrincipale.lateraleIcone);
      expect(MenuPrincipale.scegli(const Size(390, 800)), MenuPrincipale.hamburger);
    });

    testWidgets('portatile: menu a sinistra nell\'ordine di AURA, le voci scorrono, il menu utente resta', (tester) async {
      await apri(tester, const Size(1366, 650));
      expect(find.byType(MenuLaterale), findsOneWidget);
      expect(find.byIcon(Icons.menu), findsNothing);
      expect(find.byIcon(Icons.gavel), findsNothing);
      expect(tester.getRect(find.byType(CircleAvatar)).bottom, lessThanOrEqualTo(650));
      // le voci superano l'altezza: la fascia si allarga e la barra di scorrimento resta di fianco alle icone
      final fascia = find.byType(MenuLaterale);
      expect(tester.getSize(fascia).width, 96 + MenuLaterale.larghezzaBarra);
      expect(tester.getRect(_nelMenu('Patrimonio')).right, lessThanOrEqualTo(tester.getRect(fascia).left + 96));
      expect(tester.widget<Scrollbar>(find.descendant(of: fascia, matching: find.byType(Scrollbar))).thumbVisibility, isTrue);
      expect([for (final v in tester.widget<MenuLaterale>(find.byType(MenuLaterale)).voci) v.etichetta], ordine);
      // le voci che non ci stanno si raggiungono scorrendo il menu (rotella o trascinamento)
      final elenco = find.descendant(of: find.byType(MenuLaterale), matching: find.byType(Scrollable));
      await tester.scrollUntilVisible(_nelMenu('Amministrazione'), 40, scrollable: elenco);
      await tester.ensureVisible(_nelMenu('Amministrazione'));
      await tester.pumpAndSettle();
      await tester.tap(_nelMenu('Amministrazione'));
      await tester.pumpAndSettle();
      // la prima scheda è aperta (con molte schede la barra può mostrare le sole icone)
      expect(find.byType(AccessoEntePage), findsOneWidget);
      expect(find.text('Aggiornamenti Normattiva'), findsNothing); // spostati in Archivi
      // la barra fissa in alto con il nome della macrovoce
      expect(find.descendant(of: find.byType(Column), matching: find.text('Amministrazione')), findsWidgets);
    });

    testWidgets('Manutenzione, Prev. incendi ed Energia: elenco degli edifici con la mappa; Archivi con gli aggiornamenti Normattiva', (tester) async {
      await apri(tester, const Size(1400, 1100));
      final elenco = find.descendant(of: find.byType(MenuLaterale), matching: find.byType(Scrollable));
      for (final voce in ['Manutenzione', 'Prev. incendi', 'Energia']) {
        await tester.scrollUntilVisible(_nelMenu(voce), 40, scrollable: elenco);
        await tester.tap(_nelMenu(voce));
        await tester.pumpAndSettle();
        // (11/12/2026) elenco degli edifici a sinistra, mappa a destra (non più «lavori in corso»)
        expect(find.byType(EdificiMappaPage), findsOneWidget);
        expect(find.byType(SegnaleLavoriInCorso), findsNothing);
        expect(find.byKey(const ValueKey('edificio-7')), findsOneWidget);
      }
      await tester.scrollUntilVisible(_nelMenu('Archivi'), 40, scrollable: elenco);
      await tester.tap(_nelMenu('Archivi'));
      await tester.pumpAndSettle();
      await tester.tap(find.widgetWithText(Tab, 'Aggiornamenti'));
      await tester.pumpAndSettle();
      // fonti degli aggiornamenti (Normattiva), mai aggiornate
      expect(find.text('Normattiva'), findsWidgets);
      expect(find.text('Mai aggiornata.'), findsOneWidget);
    });

    testWidgets('niente logo in alto: il primo pulsante è AURA-Home, con la casetta', (tester) async {
      await apri(tester, const Size(1400, 1100));
      final menu = find.byType(MenuLaterale);
      expect(find.descendant(of: menu, matching: find.byType(SimboloAura)), findsNothing);
      expect(find.descendant(of: menu, matching: find.byType(IconaEnte)), findsNothing);
      final casetta = find.descendant(of: menu, matching: find.byIcon(Icons.home_outlined));
      expect(casetta, findsOneWidget);
      // la casetta è la prima cosa del menu, con sotto il nome
      expect(tester.getRect(casetta).top, lessThan(tester.getRect(_nelMenu('Patrimonio')).top));
      expect(tester.getRect(_nelMenu('AURA-Home')).top, greaterThan(tester.getRect(casetta).bottom));
      expect(tester.getRect(casetta).top, lessThan(40));
    });

    testWidgets('Trasparenza: Obblighi, Contratti pubblicati e le aree di attiPA con le loro schede sotto', (tester) async {
      await apri(tester, const Size(1400, 1100));
      for (final voce in ['Assistente', 'Anticorruzione', 'Performance', 'Ricerche e feedback', 'Verifiche ANAC']) {
        expect(_nelMenu(voce), findsNothing); // non più voci del menu principale
      }
      await tester.tap(_nelMenu('Trasparenza'));
      await tester.pumpAndSettle();
      expect([for (final t in tester.widgetList<Scheda>(find.byType(Scheda))) t.testo],
          ['Obblighi', 'Contratti pubblicati', 'Verifiche ANAC', 'Anticorruzione', 'Performance']);
      expect(find.byType(ObblighiPage), findsOneWidget); // aperta la prima (22/12/2026)
      await tester.tap(find.widgetWithText(Tab, 'Verifiche ANAC'));
      await tester.pumpAndSettle();
      expect(find.widgetWithText(Tab, 'Anticorruzione'), findsOneWidget);
      expect(find.widgetWithText(Tab, 'Performance'), findsOneWidget);
      expect(find.byType(TrasparenzaPage), findsOneWidget);
      // le schede della performance sono un livello sotto, con la stessa barra
      await tester.tap(find.widgetWithText(Tab, 'Performance'));
      await tester.pumpAndSettle();
      expect(find.byType(PerformancePage), findsOneWidget);
      expect(find.byType(TrasparenzaPage), findsNothing);
      expect(find.byType(BarraSchede), findsNWidgets(2));
      expect(find.widgetWithText(Tab, 'Obiettivi'), findsOneWidget);

      // Atti: l'Assistente è la seconda scheda, dopo «I miei atti» (19/12/2026)
      await tester.tap(_nelMenu('Atti'));
      await tester.pumpAndSettle();
      final schedeAtti = [for (final t in tester.widgetList<Scheda>(find.byType(Scheda))) t.testo];
      expect(schedeAtti.take(2).toList(), ['I miei atti', 'Assistente']);
      await tester.tap(find.widgetWithText(Tab, 'Assistente'));
      await tester.pumpAndSettle();
      expect(find.byType(AssistentePage), findsOneWidget);

      // Strumenti: Ricerche e feedback è una scheda
      await tester.tap(_nelMenu('Strumenti'));
      await tester.pumpAndSettle();
      await tester.tap(find.widgetWithText(Tab, 'Ricerche e feedback'));
      await tester.pumpAndSettle();
      expect(find.byType(RicerchePage), findsOneWidget);
    });

    testWidgets('i collegamenti alle vecchie voci aprono la nuova posizione', (tester) async {
      await apri(tester, const Size(1400, 1100));
      NavigazioneAura.istanza.vai('assistente');
      await tester.pumpAndSettle();
      expect(find.byType(AssistentePage), findsOneWidget);
      expect(find.descendant(of: find.byType(Column), matching: find.text('Atti')), findsWidgets);

      NavigazioneAura.istanza.vai('performance', scheda: 'Riepilogo');
      await tester.pumpAndSettle();
      expect(find.byType(PerformancePage), findsOneWidget);
      final barre = find.byType(TabBar);
      expect(tester.widget<TabBar>(barre.last).controller?.index ?? DefaultTabController.of(tester.element(barre.last)).index,
          2); // Obiettivi, Proposte, Riepilogo

      NavigazioneAura.istanza.vai('feedback');
      await tester.pumpAndSettle();
      expect(find.byType(RicerchePage), findsOneWidget);

      NavigazioneAura.istanza.vai('trasparenza');
      // senza pumpAndSettle: gli schemi ANAC sono in una cache statica, rimasta in attesa dalla prova
      // precedente (la barra di avanzamento non si ferma)
      await tester.pump();
      await tester.pump(const Duration(seconds: 1));
      expect(find.byType(TrasparenzaPage), findsOneWidget);
    });

    testWidgets('Performance e Ricerche e feedback visibili ma disattivate per chi non è amministratore', (tester) async {
      await apri(tester, const Size(1400, 1100), ruoli: ['PERFORMANCE_AMMINISTRATORE', 'ANALISI_RICERCHE']);
      // Trasparenza: Obblighi e Contratti pubblicati si aprono, Performance è disattivata
      await tester.tap(_nelMenu('Trasparenza'));
      await tester.pumpAndSettle();
      expect(find.byType(ObblighiPage), findsOneWidget);
      await tester.tap(find.widgetWithText(Tab, 'Performance'));
      await tester.pumpAndSettle();
      expect(find.byType(PerformancePage), findsNothing);
      expect(find.text(motivoInAttesaDiVerifica), findsOneWidget);
      // Strumenti: la scheda Ricerche e feedback c'è, ma al posto della pagina il motivo
      await tester.tap(_nelMenu('Strumenti'));
      await tester.pumpAndSettle();
      await tester.tap(find.widgetWithText(Tab, 'Ricerche e feedback'));
      await tester.pumpAndSettle();
      expect(find.byType(RicerchePage), findsNothing);
      expect(find.text(motivoInAttesaDiVerifica), findsOneWidget);
      expect(_nelMenu('Atti'), findsOneWidget); // solo l'Assistente: il modulo c'è
    });

    testWidgets('senza i ruoli di attiPA in Trasparenza restano Obblighi e Contratti pubblicati', (tester) async {
      await apri(tester, const Size(1400, 1100), ruoli: ['CONTROLLORE']);
      await tester.tap(_nelMenu('Trasparenza'));
      await tester.pumpAndSettle();
      expect([for (final t in tester.widgetList<Scheda>(find.byType(Scheda))) t.testo], ['Obblighi', 'Contratti pubblicati']);
      expect(_nelMenu('Strumenti'), findsOneWidget);
      await tester.tap(_nelMenu('Strumenti'));
      await tester.pumpAndSettle();
      expect(find.widgetWithText(Tab, 'Ricerche e feedback'), findsNothing); // non è analista
    });

    testWidgets('Trasparenza con la sola Performance attiva per l\'amministratore senza gli altri moduli', (tester) async {
      await apri(tester, const Size(1400, 1100), moduli: ['performance']);
      await tester.tap(_nelMenu('Trasparenza'));
      await tester.pumpAndSettle();
      expect(find.byType(PerformancePage), findsOneWidget); // una sola scheda: la pagina direttamente
      expect(find.widgetWithText(Tab, 'Verifiche ANAC'), findsNothing);
      expect(_nelMenu('Atti'), findsNothing); // né redazione né assistente
    });

    testWidgets('tablet: menu a sinistra con le sole icone', (tester) async {
      await apri(tester, const Size(800, 900));
      expect(find.byType(MenuLaterale), findsOneWidget);
      expect(find.byType(NavigationBar), findsNothing);
      expect(find.byTooltip('Patrimonio'), findsOneWidget);
    });

    testWidgets('telefono: menu hamburger con tutte le voci', (tester) async {
      await apri(tester, const Size(390, 800));
      expect(find.byType(MenuLaterale), findsNothing);
      await tester.tap(find.byIcon(Icons.menu));
      await tester.pumpAndSettle();
      final pannello = find.byType(Drawer);
      final elenco = find.descendant(of: pannello, matching: find.byType(Scrollable));
      for (final voce in ordine) {
        await tester.scrollUntilVisible(find.descendant(of: pannello, matching: find.text(voce)), 40, scrollable: elenco);
      }
      await tester.ensureVisible(find.descendant(of: pannello, matching: find.text('Amministrazione')));
      await tester.pumpAndSettle();
      await tester.tap(find.descendant(of: pannello, matching: find.text('Amministrazione')));
      await tester.pumpAndSettle();
      expect(pannello, findsNothing); // si chiude da solo
      expect(find.descendant(of: find.byType(AppBar), matching: find.text('Amministrazione')), findsOneWidget);
    });
  });
}
