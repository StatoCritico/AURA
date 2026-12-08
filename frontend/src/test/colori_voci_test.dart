import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/main.dart' show temaApp;
import 'package:atti_pa/stato/auth_state.dart';
import 'package:atti_pa/stato/configurazione_voci.dart';
import 'package:atti_pa/ui/admin/gruppi.dart';
import 'package:atti_pa/ui/colori_voci.dart';
import 'package:atti_pa/ui/comuni.dart';
import 'package:atti_pa/ui/guida.dart' show chiudiGuida;
import 'package:atti_pa/ui/home_shell.dart';
import 'package:atti_pa/ui/permessi.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// AURA – colori dei pulsanti dei menu (8/12/2026): Usa blu come prima, Mostra verde, funzione
/// non configurata arancio; il «?» comincia con lo stato e all'amministratore dice che cosa
/// configurare; la pagina dei Gruppi usa gli stessi colori.

/// Il tema dell'app senza lo sfondo con il logo dell'ente (vuole l'utente collegato).
ThemeData _tema() => temaApp().copyWith(pageTransitionsTheme: const PageTransitionsTheme());

const _schede = ['Pacchetti', 'Monitor convenzioni', 'Server MCP'];

/// Configurazione come la manda l'API all'amministratore: Server MCP non configurato.
Map<String, dynamic> _configurazione({bool dettagli = true}) => {
      'archivi.pacchetti': {'configurata': true, 'limitata': false},
      'archivi.monitor_convenzioni': {'configurata': true, 'limitata': false},
      'archivi.server_mcp': {
        'configurata': false,
        'limitata': false,
        if (dettagli)
          'mancanti': [
            {'cosa': 'Almeno un server MCP attivo', 'dove': 'Archivi → Server MCP: aggiungi e attiva un server'},
          ],
      },
    };

Utente _utente({bool admin = false}) => Utente.daJson({
      'id': 'u1',
      'username': 'prova',
      'nome_completo': 'Utente di prova',
      'ruoli': admin ? ['ADMIN'] : ['REDATTORE'],
      'ente': {'codice': 'prova', 'nome': 'Ente di prova', 'moduli': <String>[]},
      'voci': {
        for (final v in vociMenu)
          if (!v.isPrincipale || schedeDi(v.chiave).isEmpty) v.chiave: 'inattivo',
        'archivi.pacchetti': 'usa',
        'archivi.monitor_convenzioni': 'mostra',
        'archivi.server_mcp': 'usa',
      },
    });

Future<void> _barra(WidgetTester tester, Utente utente) async {
  tester.view.physicalSize = const Size(1200, 800);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final api = ApiClient('http://prova', client: MockClient((_) async => http.Response('{}', 200)));
  final auth = AuthState(api)
    ..utente = utente
    ..stato = StatoAuth.autenticato;
  await tester.pumpWidget(MultiProvider(
    providers: [Provider<ApiClient>.value(value: api), ChangeNotifierProvider<AuthState>.value(value: auth)],
    child: MaterialApp(
      theme: _tema(),
      home: Scaffold(
        body: VoceAttiva(
          chiave: 'archivi',
          child: DefaultTabController(
            length: _schede.length,
            child: Column(children: [
              BarraSchede(schede: [for (final n in _schede) Scheda(const Icon(Icons.folder_outlined), n)]),
              Expanded(child: TabBarView(children: [for (final n in _schede) Text('Contenuto di $n')])),
            ]),
          ),
        ),
      ),
    ),
  ));
  await tester.pumpAndSettle();
}

/// Colore del testo della scheda [nome] (null: quello della TabBar, cioè il blu di sempre).
Color? _coloreTesto(WidgetTester tester, String nome) =>
    tester.widget<Text>(find.descendant(of: find.byType(Tab), matching: find.text(nome))).style?.color;

Future<List<String>> _guidaDi(WidgetTester tester, String nome) async {
  await tester.tap(find.byTooltip(PulsanteGuida.suggerimento));
  await tester.pumpAndSettle();
  await tester.tap(find.descendant(of: find.byType(Tab), matching: find.text(nome)), warnIfMissed: false);
  await tester.pumpAndSettle();
  expect(find.byTooltip('Chiudi la guida'), findsOneWidget);
  final testi = [
    for (final t in tester.widgetList<Text>(find.descendant(of: find.byType(ListView), matching: find.byType(Text))))
      t.data ?? '',
  ];
  await tester.tap(find.byTooltip('Chiudi la guida'));
  await tester.pumpAndSettle();
  return testi;
}

void main() {
  setUp(ConfigurazioneVoci.istanza.azzera);
  tearDown(() {
    ConfigurazioneVoci.istanza.azzera();
    ModalitaGuida.annulla();
    chiudiGuida();
  });

  test('i colori stanno in un punto solo: Usa è il blu del tema, Gruppi usa gli stessi', () {
    expect(ColoriVoci.usa, temaApp().colorScheme.primary);
    expect(colorePulsante(StatoPulsante.usa), isNull); // il pulsante resta com'è
    expect(colorePulsante(StatoPulsante.mostra), ColoriVoci.mostra);
    expect(colorePulsante(StatoPulsante.nonConfigurata), ColoriVoci.nonConfigurata);
    expect(permessiGruppi['usa']!.$3, ColoriVoci.usa);
    expect(permessiGruppi['mostra']!.$3, ColoriVoci.mostra);
    expect(permessiGruppi['inattivo']!.$3, ColoriVoci.inattivo);
    // l'arancio è solo per le funzioni non configurate
    for (final p in permessiGruppi.values) {
      expect(p.$3, isNot(ColoriVoci.nonConfigurata));
    }
  });

  testWidgets('barra delle schede: Usa com\'era, Mostra verde, non configurata arancio', (tester) async {
    ConfigurazioneVoci.istanza.imposta(_configurazione(dettagli: false));
    await _barra(tester, _utente());
    expect(_coloreTesto(tester, 'Pacchetti'), isNull);
    expect(_coloreTesto(tester, 'Monitor convenzioni'), ColoriVoci.mostra);
    expect(_coloreTesto(tester, 'Server MCP'), ColoriVoci.nonConfigurata); // prima del permesso Usa
    // la linea sotto la scheda aperta: il blu di sempre su «Usa», il colore dello stato sulle altre
    expect(tester.widget<TabBar>(find.byType(TabBar)).indicatorColor, isNull);
    await tester.tap(find.text('Monitor convenzioni'));
    await tester.pumpAndSettle();
    expect(tester.widget<TabBar>(find.byType(TabBar)).indicatorColor, ColoriVoci.mostra);
    // gli stessi colori della pagina Gruppi
    expect(_coloreTesto(tester, 'Monitor convenzioni'), permessiGruppi['mostra']!.$3);
  });

  testWidgets('«?»: la prima riga è lo stato; ai non amministratori «chiedi all\'amministratore»', (tester) async {
    ConfigurazioneVoci.istanza.imposta(_configurazione(dettagli: false));
    await _barra(tester, _utente());
    var testi = await _guidaDi(tester, 'Server MCP');
    expect(testi.first, 'Stato: funzione non ancora configurata');
    expect(testi[1], 'Chiedi all\'amministratore di configurarla.');
    expect(testi.join('\n'), isNot(contains('Archivi → Server MCP:')));
    testi = await _guidaDi(tester, 'Monitor convenzioni');
    expect(testi.first, 'Stato: sola consultazione (permesso Mostra)');
    testi = await _guidaDi(tester, 'Pacchetti');
    expect(testi.first, 'Stato: puoi usare questa funzione');
  });

  testWidgets('«?» per l\'amministratore: che cosa configurare e dove', (tester) async {
    ConfigurazioneVoci.istanza.imposta(_configurazione());
    await _barra(tester, _utente(admin: true));
    expect(_coloreTesto(tester, 'Monitor convenzioni'), isNull); // l'amministratore ha Usa ovunque
    expect(_coloreTesto(tester, 'Server MCP'), ColoriVoci.nonConfigurata);
    final testi = await _guidaDi(tester, 'Server MCP');
    expect(testi.first, 'Stato: funzione non ancora configurata');
    expect(testi[1], 'Da configurare:\n• Almeno un server MCP attivo: Archivi → Server MCP: aggiungi e attiva un server');
  });

  testWidgets('menu laterale: colori della voce principale e puntino per una scheda non configurata', (tester) async {
    tester.view.physicalSize = const Size(1200, 800);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final utente = _utente();
    final c = ConfigurazioneVoci()..imposta(_configurazione(dettagli: false));
    // Archivi: Usa su Pacchetti → blu; una scheda (Server MCP) non configurata → puntino
    expect(statoPrincipale(utente, 'archivi', configurazione: c), StatoPulsante.usa);
    expect(qualcheSchedaNonConfigurata(utente, 'archivi', configurazione: c), isTrue);
    // con solo Mostra sulle schede visibili: verde
    final soloMostra = Utente.daJson({
      'id': 'u2', 'username': 'v', 'ruoli': <String>[], 'ente': {'codice': 'p', 'nome': 'P'},
      'voci': {'archivi.pacchetti': 'mostra', 'archivi.monitor_convenzioni': 'mostra'},
    }); // fmt: skip
    expect(statoPrincipale(soloMostra, 'archivi', configurazione: c), StatoPulsante.mostra);
    // tutte le schede visibili non configurate: la voce non serve, arancio
    final soloServer = Utente.daJson({
      'id': 'u3', 'username': 's', 'ruoli': <String>[], 'ente': {'codice': 'p', 'nome': 'P'},
      'voci': {'archivi.server_mcp': 'usa'},
    }); // fmt: skip
    expect(statoPrincipale(soloServer, 'archivi', configurazione: c), StatoPulsante.nonConfigurata);
    expect(qualcheSchedaNonConfigurata(soloServer, 'archivi', configurazione: c), isFalse);
    // l'amministratore: Usa
    expect(statoPrincipale(_utente(admin: true), 'archivi', configurazione: c), StatoPulsante.usa);

    await tester.pumpWidget(MaterialApp(
      theme: _tema(),
      home: Scaffold(
        body: Row(children: [
          MenuLaterale(
            selezionata: 0,
            onSeleziona: (_) {},
            utente: const SizedBox(),
            voci: const [
              VoceMenu('Contratti', Icons.handshake_outlined),
              VoceMenu('Archivi', Icons.folder_copy_outlined, segno: true),
              VoceMenu('Patrimonio', Icons.location_city_outlined, stato: StatoPulsante.mostra),
              VoceMenu('Trasparenza', Icons.visibility_outlined, stato: StatoPulsante.nonConfigurata),
            ],
          ),
        ]),
      ),
    ));
    final tema = _tema();
    Color? testo(String nome) => tester.widget<Text>(find.text(nome)).style?.color;
    expect(testo('Contratti'), tema.colorScheme.onSurface); // aperta, Usa: com'era
    expect(testo('Archivi'), tema.colorScheme.onSurfaceVariant);
    expect(testo('Patrimonio'), ColoriVoci.mostra);
    expect(testo('Trasparenza'), ColoriVoci.nonConfigurata);
    expect(find.byKey(const ValueKey('segno-non-configurata')), findsOneWidget);
    // stessi colori della pagina Gruppi
    expect(testo('Patrimonio'), permessiGruppi['mostra']!.$3);
    expect(find.byTooltip('Trasparenza: funzione non ancora configurata'), findsOneWidget);
  });

  test('«?» della voce principale', () {
    final c = ConfigurazioneVoci()..imposta(_configurazione());
    final admin = paragrafiStato(_utente(admin: true), 'archivi', configurazione: c, principale: true);
    expect(admin.first, 'Stato: puoi usare questa funzione');
    expect(admin[1], startsWith('Alcune schede non sono configurate:\n• Almeno un server MCP attivo'));
    final utente = paragrafiStato(_utente(), 'archivi', configurazione: c, principale: true);
    expect(utente, ['Stato: puoi usare questa funzione']);
  });

  testWidgets('Gruppi: segno arancio sulle voci non configurate, permessi con i colori dei pulsanti', (tester) async {
    tester.view.physicalSize = const Size(1600, 2400);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    ConfigurazioneVoci.istanza.imposta(_configurazione(dettagli: false));
    final foglie = [
      for (final v in vociMenu)
        if (!v.isPrincipale || schedeDi(v.chiave).isEmpty) v.chiave,
    ];
    final api = ApiClient('http://prova', client: MockClient((r) async => http.Response(
          jsonEncode({
            'voci': [for (final v in vociMenu) {'chiave': v.chiave, 'etichetta': v.etichetta, 'principale': v.principale}],
            'permessi': ['usa', 'mostra', 'inattivo'],
            'ruoli': ['REDATTORE', 'ADMIN'],
            'gruppi': [
              {
                'id': 'g-tec', 'codice': 'TECNICI', 'nome': 'Tecnici', 'ordine': 1, 'predefinito': true,
                'bloccato': false, 'ruoli_fissi': false, 'eliminabile': true, 'ruoli': <String>[], 'utenti': 1,
                'voci': {for (final k in foglie) k: k.startsWith('archivi.') ? 'mostra' : 'usa'},
              },
            ],
          }), // fmt: skip
          200,
          headers: {'content-type': 'application/json'},
        )));
    await tester.pumpWidget(Provider<ApiClient>.value(
      value: api,
      child: MaterialApp(theme: _tema(), home: const Scaffold(body: GruppiPage())),
    ));
    await tester.pumpAndSettle();
    // la riga Archivi (chiusa) segnala la scheda non configurata
    expect(find.byKey(const Key('non-configurata-archivi')), findsOneWidget);
    expect(find.byKey(const Key('non-configurata-patrimonio')), findsNothing);
    final segno = tester.widget<Icon>(find.byKey(const Key('non-configurata-archivi')));
    expect(segno.color, ColoriVoci.nonConfigurata);
    // le celle: Mostra verde e Usa blu, come i pulsanti
    Color? coloreCella(String chiave) => tester
        .widget<Text>(find.descendant(of: find.byKey(Key('cella-TECNICI-$chiave')), matching: find.byType(Text)).first)
        .style
        ?.color;
    expect(coloreCella('archivi'), colorePulsante(StatoPulsante.mostra));
    expect(coloreCella('patrimonio'), temaApp().colorScheme.primary); // il blu delle schede aperte
  });

  testWidgets('HomeShell: legge la configurazione, colora il menu e la rilegge uscendo da Archivi', (tester) async {
    tester.view.physicalSize = const Size(1400, 900);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final richieste = <String>[];
    final api = ApiClient('http://api.test', client: MockClient((r) async {
      richieste.add(r.url.toString().replaceFirst('http://api.test', ''));
      final corpo = r.url.path == '/api/v1/configurazione/voci'
          ? {
              'amministratore': false,
              'voci': {
                'home': {'configurata': true, 'limitata': false},
                'manutenzione': {'configurata': false, 'limitata': false},
              },
            }
          : <Object>[];
      return http.Response(jsonEncode(corpo), 200, headers: {'content-type': 'application/json'});
    }));
    final utente = Utente.daJson({
      'id': 'u1', 'username': 'prova', 'nome_completo': 'Utente di prova', 'ruoli': ['REDATTORE'],
      'ente': {'codice': 'prova', 'nome': 'Ente di prova', 'moduli': <String>[]},
      'voci': {
        for (final v in vociMenu)
          if (!v.isPrincipale || schedeDi(v.chiave).isEmpty) v.chiave: 'inattivo',
        'home': 'usa',
        'manutenzione': 'usa',
        for (final s in schedeDi('patrimonio')) s.chiave: 'mostra',
        'archivi.percorsi': 'usa',
      },
    }); // fmt: skip
    final auth = AuthState(api)
      ..utente = utente
      ..stato = StatoAuth.autenticato;
    await tester.pumpWidget(MultiProvider(
      providers: [Provider<ApiClient>.value(value: api), ChangeNotifierProvider<AuthState>.value(value: auth)],
      child: MaterialApp(theme: _tema(), home: HomeShell(utente: utente)),
    ));
    await tester.pumpAndSettle();
    expect(richieste, contains('/api/v1/configurazione/voci'));
    Color? testo(String nome) =>
        tester.widget<Text>(find.descendant(of: find.byType(MenuLaterale), matching: find.text(nome))).style?.color;
    expect(testo('Patrimonio'), ColoriVoci.mostra);
    expect(testo('Manutenzione'), ColoriVoci.nonConfigurata);
    expect(testo('Archivi'), isNot(anyOf(ColoriVoci.mostra, ColoriVoci.nonConfigurata)));
    // uscendo da Archivi (dove si configura) si rilegge anche la memoria dell'API
    await tester.tap(find.descendant(of: find.byType(MenuLaterale), matching: find.text('Archivi')));
    await tester.pumpAndSettle();
    expect(richieste, isNot(contains('/api/v1/configurazione/voci?aggiorna=1')));
    await tester.tap(find.descendant(of: find.byType(MenuLaterale), matching: find.text('Patrimonio')));
    await tester.pumpAndSettle();
    expect(richieste, contains('/api/v1/configurazione/voci?aggiorna=1'));
  });
}
