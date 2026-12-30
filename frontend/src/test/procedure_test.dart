// Procedure guidate (progettazione/aura_macro.md, 26/12/2026): pulsante, riquadro, esecuzione, richieste, proposte della Chat AI.
import 'dart:async';
import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/stato/auth_state.dart';
import 'package:atti_pa/ui/chat_ai.dart';
import 'package:atti_pa/ui/comuni.dart';
import 'package:atti_pa/ui/home_shell.dart';
import 'package:atti_pa/ui/procedure/modelli.dart';
import 'package:atti_pa/ui/procedure/pannello_procedure.dart';
import 'package:atti_pa/ui/procedure/pulsante_procedure.dart';
import 'package:atti_pa/ui/procedure/richiesta_macro.dart';
import 'package:atti_pa/ui/procedure/stato_procedure.dart';
import 'package:atti_pa/ui/scarica_tabella.dart';
import 'package:atti_pa/util/scelta_file.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

http.Response _json(Object corpo, [int stato = 200]) =>
    http.Response(jsonEncode(corpo), stato, headers: {'content-type': 'application/json; charset=utf-8'});

Utente _utente({List<String> ruoli = const ['ADMIN'], Map<String, String>? voci}) => Utente.daJson({
      'id': 'u1',
      'username': 'prova',
      'nome_completo': 'Utente di prova',
      'ruoli': ruoli,
      'voci': ?voci,
      'ente': {'codice': 'prova', 'nome': 'Ente di prova', 'moduli': ['redazione', 'assistente', 'trasparenza', 'anticorruzione', 'performance']},
    });

Map<String, dynamic> _procedura(String codice, String titolo, List<String> pagine, {Map<String, dynamic> altro = const {}}) => {
      'codice': codice, 'titolo': titolo, 'descrizione': 'Descrizione di $titolo', 'pagine': pagine, 'permesso': 'usa', 'durata': 3,
      'origine': 'predefinita', 'eseguibile': true, 'motivo': null, 'conferme': 0, 'a_mano': 0, ...altro,
    }; // fmt: skip

/// L'API delle macro: gli elenchi, e una risposta di `avanza` alla volta da [passi].
class _Api {
  _Api({this.passi = const [], this.procedure = const [], this.sospese = const [], this.altro});

  final List<Object> passi; // Map: Esecuzione; http.Response: errore
  final List<Map<String, dynamic>> procedure;
  final List<Map<String, dynamic>> sospese;
  final FutureOr<http.Response?> Function(http.Request r)? altro;
  final richieste = <http.Request>[];
  int _passo = 0;

  List<Map<String, dynamic>> corpi(String fine) =>
      [for (final r in richieste) if (r.method == 'POST' && r.url.path.endsWith(fine)) jsonDecode(r.body) as Map<String, dynamic>];

  Future<http.Response> rispondi(http.Request r) async {
    richieste.add(r);
    final p = r.url.path;
    if (await altro?.call(r) case final risposta?) return risposta;
    if (p == '/api/v1/home') return _json(const {'da_fare': []});
    if (p == '/api/v1/chat-ai') return _json(const {'attiva': true, 'motivo': null});
    if (p == '$apiMacro/procedure') {
      final pagina = r.url.queryParameters['pagina'];
      return _json({'procedure': [for (final x in procedure) if (pagina == null || (x['pagine'] as List).contains(pagina)) x]});
    }
    if (p.startsWith('$apiMacro/procedure/')) {
      final codice = p.split('/').last;
      return _json({...procedure.firstWhere((x) => x['codice'] == codice), 'passi': [{'riga': 1, 'testo': 'Legge gli ambiti', 'livello': 0}]});
    }
    if (p == '$apiMacro/esecuzioni') return r.method == 'POST' ? _json(_esecuzione(stato: 'pronta')) : _json({'esecuzioni': sospese});
    if (p.endsWith('/avanza')) {
      final x = passi[_passo++];
      return x is http.Response ? x : _json(x);
    }
    if (p.endsWith('/annulla')) return _json(_esecuzione(stato: 'annullata'));
    return _json(const []);
  }
}

Map<String, dynamic> _esecuzione({String stato = 'in_attesa', List<Map<String, dynamic>> eventi = const [], Map<String, dynamic>? richiesta, String? errore, int istruzione = 1}) => {
      'id': 'e1', 'codice': 'prova.uno', 'titolo': 'Prova uno', 'stato': stato, 'istruzione': istruzione, 'istruzioni': 10,
      'eventi': eventi, 'richiesta': richiesta, 'errore': errore, 'attesa': null, 'creata_il': '2026-12-26T10:00:00', 'aggiornata_il': '2026-12-26T10:01:00',
    }; // fmt: skip

Map<String, dynamic> _domanda(String tipo, {String id = 'r1', Map<String, dynamic> altro = const {}}) =>
    {'id': id, 'tipo': tipo, 'nome': 'x', 'etichetta': 'Domanda $tipo', 'aiuto': null, 'obbligatorio': true, 'predefinito': null, ...altro};

final _pulsante = find.byType(PulsanteProcedure).hitTestable();
final _pannello = find.byType(PannelloProcedure);
Finder _nelMenu(String voce) => find.descendant(of: find.byType(MenuLaterale), matching: find.text(voce));
Finder _nel(Finder f) => find.descendant(of: _pannello, matching: f);

Future<void> _attendi(WidgetTester tester, [int giri = 8]) async {
  for (var i = 0; i < giri; i++) {
    await tester.pump(const Duration(milliseconds: 150));
  }
}

void _scarta(WidgetTester tester) {
  while (tester.takeException() != null) {} // i dati finti possono non bastare a una pagina: qui conta il riquadro
}

Future<void> _apri(WidgetTester tester, _Api api, {Utente? utente, Size misura = const Size(1700, 1000)}) async {
  tester.view.physicalSize = misura;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final client = ApiClient('http://api.test', client: MockClient(api.rispondi));
  final u = utente ?? _utente();
  final auth = AuthState(client)
    ..utente = u
    ..stato = StatoAuth.autenticato;
  await tester.pumpWidget(MultiProvider(
    providers: [Provider<ApiClient>.value(value: client), ChangeNotifierProvider<AuthState>.value(value: auth)],
    child: MaterialApp(home: HomeShell(utente: u)),
  ));
  await _attendi(tester);
}

Future<void> _voceMenu(WidgetTester tester, String voce) async {
  await tester.ensureVisible(_nelMenu(voce));
  await tester.tap(_nelMenu(voce));
  await _attendi(tester);
  _scarta(tester);
}

/// Apre il riquadro nella Home e avvia la procedura «Prova uno».
Future<void> _avvia(WidgetTester tester) async {
  await tester.tap(_pulsante);
  await _attendi(tester);
  await tester.tap(find.byTooltip('Avvia: Prova uno'));
  await _attendi(tester);
}

/// La sola richiesta [r], con le risposte date.
Future<List<Object?>> _richiesta(WidgetTester tester, Map<String, dynamic> r,
    {Future<String> Function(FileScelto)? carica, Future<List<FileScelto>> Function(List<String>)? scegli}) async {
  final risposte = <Object?>[];
  await tester.pumpWidget(MaterialApp(
    locale: const Locale('it'),
    supportedLocales: const [Locale('it')],
    localizationsDelegates: GlobalMaterialLocalizations.delegates,
    home: Scaffold(
      body: SingleChildScrollView(
        child: SizedBox(
          width: 400,
          child: ModuloRichiesta(key: UniqueKey(), richiesta: RichiestaMacro(r), onRisposta: risposte.add, carica: carica, scegli: scegli ?? (_) async => const []),
        ),
      ),
    ),
  ));
  await tester.pump(const Duration(milliseconds: 50));
  return risposte;
}

final _unaProcedura = [_procedura('prova.uno', 'Prova uno', ['home'])];

void main() {
  test('numeri e date scritti all\'italiana', () {
    expect([for (final t in ['1.234,5', '12,5', '1200', '1.200', '12.5', '-3', '0.125', '1.2.3', 'abc', '1,2,3', '']) numeroScritto(t)],
        [1234.5, 12.5, 1200, 1200, 12.5, -3, 0.125, null, null, null, null]);
    expect([for (final t in ['31/12/2026', '1-2-26', '2026-12-26', '31/02/2026', 'oggi']) dataScritta(t)], ['2026-12-31', '2026-02-01', '2026-12-26', null, null]);
  });

  testWidgets('un pulsante solo in ogni voce, fra il «Guida» e la Chat AI, che resta all\'estrema destra', (tester) async {
    await _apri(tester, _Api());
    for (final v in vociMenu.where((v) => v.isPrincipale)) {
      final voce = _nelMenu(v.etichetta);
      if (voce.evaluate().isEmpty) continue;
      await tester.ensureVisible(voce);
      await tester.tap(voce);
      await _attendi(tester);
      _scarta(tester);
      expect(_pulsante, findsOneWidget, reason: v.etichetta);
      final chat = find.byType(PulsanteChatAi).hitTestable();
      expect(tester.getTopRight(chat).dx, 1700, reason: v.etichetta);
      expect(tester.getTopRight(_pulsante).dx, closeTo(tester.getTopLeft(chat).dx, 1), reason: v.etichetta);
      expect(tester.getTopLeft(_pulsante).dy, closeTo(tester.getTopLeft(chat).dy, 1), reason: v.etichetta);
      final guida = find.byType(PulsanteGuida).hitTestable();
      // con poco spazio i pulsanti stanno nella barra con il nome della voce, sopra quella del «Guida»
      if (guida.evaluate().isNotEmpty && tester.getTopLeft(_pulsante).dy > 40) expect(tester.getTopRight(guida.first).dx, lessThanOrEqualTo(tester.getTopLeft(_pulsante).dx + 1), reason: v.etichetta);
    }
  });

  testWidgets('un riquadro alla volta; sul telefono copre la pagina; senza Strumenti → Macro il pulsante non c\'è', (tester) async {
    await _apri(tester, _Api());
    await tester.tap(_pulsante);
    await _attendi(tester);
    expect(_pannello, findsOneWidget);
    await tester.tap(find.byType(PulsanteChatAi).hitTestable());
    await _attendi(tester);
    expect(_pannello, findsNothing);
    expect(find.byType(PannelloChatAi), findsOneWidget);
    await tester.tap(_pulsante);
    await _attendi(tester);
    expect(_pannello, findsOneWidget);
    expect(find.byType(PannelloChatAi), findsNothing);
    await tester.sendKeyEvent(LogicalKeyboardKey.escape);
    await _attendi(tester);
    expect(_pannello, findsNothing);

    await tester.pumpWidget(const SizedBox());
    await _apri(tester, _Api(), misura: const Size(390, 844));
    await tester.tap(_pulsante);
    await _attendi(tester);
    expect(tester.getSize(_pannello).width, 390);
    await tester.tap(find.byTooltip('Chiudi le procedure'));
    await _attendi(tester);
    expect(_pannello, findsNothing);

    await tester.pumpWidget(const SizedBox());
    await _apri(tester, _Api(), utente: _utente(ruoli: const [], voci: const {'strumenti.macro': 'inattivo', 'home': 'mostra', 'patrimonio.sedi': 'usa'}));
    expect(find.byType(PulsanteProcedure), findsNothing);
  });

  testWidgets('righe «Macro»: il pulsante c\'è solo nelle voci che ce l\'hanno attiva, e in Home se ce n\'è almeno una', (tester) async {
    await _apri(tester, _Api(), utente: _utente(ruoli: const [], voci: const {'home': 'mostra', 'patrimonio.sedi': 'usa', 'patrimonio.macro': 'inattivo',
        'contratti.contratti': 'mostra', 'contratti.macro': 'mostra', 'strumenti.macro': 'inattivo'}));
    expect(find.byType(PulsanteProcedure), findsOneWidget); // AURA-Home
    await tester.tap(find.byType(PulsanteProcedure));
    await _attendi(tester);
    expect(_pannello, findsOneWidget);
    await _voceMenu(tester, 'Patrimonio');
    expect(find.byType(PulsanteProcedure), findsNothing);
    expect(_pannello, findsNothing); // il riquadro aperto altrove si chiude
    await _voceMenu(tester, 'Contratti');
    expect(find.byType(PulsanteProcedure), findsOneWidget);
  });

  testWidgets('elenco della sottoscheda, con sotto quelle della scheda se sono poche; ricerca fra tutte', (tester) async {
    final api = _Api(procedure: [
      _procedura('trasparenza.a', 'Proposta nuova', ['trasparenza.performance#Obiettivi'], altro: {'conferme': 2, 'a_mano': 1}),
      _procedura('trasparenza.b', 'Riepilogo dell\'anno', ['trasparenza.performance']),
      _procedura('trasparenza.c', 'Controlla i CIG', ['trasparenza.contratti', 'trasparenza']),
      _procedura('energia.d', 'APE scaduti', ['energia.ape']),
    ], altro: (r) => r.url.path.endsWith('/performance/contesto') ? _json(const {'piao': [], 'strutture': [], 'amministratore': true, 'da_decidere': 0, 'approvatore': true, 'misure_disponibili': false}) : null);
    await _apri(tester, api);
    await tester.ensureVisible(_nelMenu('Trasparenza'));
    await tester.pump();
    await tester.tap(_nelMenu('Trasparenza'));
    await _attendi(tester);
    _scarta(tester);
    await tester.tap(_pulsante);
    await _attendi(tester);
    // la pagina è la prima scheda (Obblighi): ha solo le procedure della voce
    expect(_nel(find.text('In Trasparenza')), findsOneWidget);
    await tester.tap(find.widgetWithText(Tab, 'Performance'));
    await _attendi(tester);
    _scarta(tester);
    expect(_nel(find.text('In questa pagina: Obiettivi')), findsOneWidget);
    expect(_nel(find.text('In Trasparenza › Performance')), findsOneWidget);
    expect(_nel(find.text('Riepilogo dell\'anno')), findsOneWidget);
    expect(_nel(find.text('Controlla i CIG')), findsOneWidget);
    expect(_nel(find.text('APE scaduti')), findsNothing);
    expect(_nel(find.text('chiede conferma')), findsOneWidget);
    expect(_nel(find.text('passi a mano')), findsOneWidget);
    expect(_nel(find.text('3 min')), findsWidgets);
    await tester.enterText(_nel(find.byType(TextField)), 'scaduti ape');
    await _attendi(tester);
    expect(_nel(find.text('APE scaduti')), findsOneWidget);
    expect(_nel(find.text('Energia › APE')), findsOneWidget);
    expect(_nel(find.text('Controlla i CIG')), findsNothing);
  });

  testWidgets('esecuzione: eventi, tabella, file, domanda, pagina aperta, fine e pagina aggiornata', (tester) async {
    var sediLette = 0;
    final api = _Api(
      procedure: _unaProcedura,
      passi: [
        _esecuzione(stato: 'in_corso', eventi: [
          {'n': 1, 'tipo': 'messaggio', 'testo': 'Comincio'},
          {'n': 2, 'tipo': 'apri', 'pagina': 'strumenti.macro#Esecuzioni'},
        ]),
        _esecuzione(istruzione: 4, eventi: [
          {'n': 3, 'tipo': 'operazione', 'testo': 'Legge le sedi', 'esito': 'ok', 'metodo': 'GET'},
          {'n': 4, 'tipo': 'tabella', 'titolo': 'Sedi senza APE', 'colonne': [{'titolo': 'Codice', 'campo': 'codice'}, {'titolo': 'Scadenza', 'campo': 'ape.scadenza'}],
           'righe': [{'codice': '1AAA', 'ape': {'scadenza': '2026-03-01'}}]},
          {'n': 5, 'tipo': 'file', 'file': 'f1', 'nome': 'elenco.xlsx', 'dimensione': 2048},
          {'n': 6, 'tipo': 'avviso', 'testo': 'Una sede è senza comune'},
        ], richiesta: _domanda('testo', altro: {'etichetta': 'Codice', 'formato': r'^[1-9][A-Z]{3}$', 'aiuto': 'Numero e tre lettere'})),
        _esecuzione(stato: 'conclusa', istruzione: 10, eventi: [
          {'n': 7, 'tipo': 'risposta', 'etichetta': 'Codice', 'testo': '1ABC'},
          {'n': 8, 'tipo': 'operazione', 'testo': 'Crea la sede', 'esito': 'ok', 'metodo': 'POST'},
          {'n': 9, 'tipo': 'fine', 'testo': 'Sede creata'},
        ]),
      ],
      altro: (r) {
        if (r.url.path == '$apiMacro/esecuzioni' && r.method == 'GET') sediLette++;
        return null;
      },
    );
    await _apri(tester, api);
    await _avvia(tester);
    await _attendi(tester);
    expect(_nel(find.text('Comincio')), findsOneWidget);
    // la macro ha cambiato voce, scheda e sottoscheda; il riquadro è rimasto
    final stato = tester.widget<PannelloProcedure>(_pannello).stato;
    expect(stato.pagina.aperta.chiave, 'strumenti.macro#Esecuzioni');
    expect(_nel(find.text('Pagina: Strumenti › Macro › Esecuzioni')), findsOneWidget);
    expect(_nel(find.text('Sedi senza APE (1)')), findsOneWidget);
    expect(_nel(find.text('01/03/2026')), findsOneWidget);
    expect(_nel(find.byType(ScaricaTabella)), findsOneWidget);
    expect(_nel(find.text('Scarica elenco.xlsx (2 kB)')), findsOneWidget);
    expect(_nel(find.text('Una sede è senza comune')), findsOneWidget);
    expect(_nel(find.text('Aspetta una risposta · passo 4 di 10')), findsOneWidget);
    // formato sbagliato: non parte
    await tester.enterText(_nel(find.byType(TextField)), 'abc');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await _attendi(tester);
    expect(api.corpi('/avanza'), hasLength(2));
    final letteDopo = sediLette;
    await tester.enterText(_nel(find.byType(TextField)), '1ABC');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await _attendi(tester, 16);
    expect(api.corpi('/avanza').last, {'richiesta_id': 'r1', 'risposta': '1ABC', 'dopo': 6});
    expect(_nel(find.text('Sede creata')), findsOneWidget);
    expect(sediLette, greaterThan(letteDopo)); // ha scritto: la pagina sotto si è riletta, sulla stessa scheda
    expect(stato.pagina.aperta.chiave, 'strumenti.macro#Esecuzioni');
    expect(stato.daAggiornare, isFalse);
  });

  testWidgets('con un dettaglio aperto la pagina non si ricarica da sola', (tester) async {
    final api = _Api(procedure: _unaProcedura, passi: [
      _esecuzione(richiesta: _domanda('istruzione', altro: {'testo': 'Firma nella pagina'})),
      _esecuzione(stato: 'conclusa', eventi: [{'n': 1, 'tipo': 'operazione', 'testo': 'Scrive', 'esito': 'ok', 'metodo': 'PUT'}]),
    ]);
    await _apri(tester, api);
    await _avvia(tester);
    final contesto = tester.element(find.byType(Text).first);
    expect(contesto.mounted, isTrue);
    final naviga = tester.state<NavigatorState>(find.descendant(of: find.byType(Procedure).first, matching: find.byType(Navigator)).first);
    naviga.push(MaterialPageRoute<void>(builder: (_) => const Scaffold(body: Text('Dettaglio aperto'))));
    await _attendi(tester);
    await tester.tap(_nel(find.text('Fatto')));
    await _attendi(tester);
    expect(find.text('Dettaglio aperto'), findsOneWidget);
    expect(_nel(find.text('Aggiorna la pagina')), findsOneWidget);
    naviga.pop();
    await _attendi(tester);
    await tester.tap(_nel(find.text('Aggiorna la pagina')));
    await _attendi(tester);
    expect(_nel(find.text('Aggiorna la pagina')), findsNothing);
  });

  testWidgets('conferma pericolosa: rossa, con i dettagli, né Invio né un doppio clic la danno per sbaglio', (tester) async {
    final r = await _richiesta(tester, _domanda('conferma', altro: {'etichetta': '', 'testo': 'Elimino 2 sedi', 'pericolo': true, 'dettagli': ['1AAA', '1BBB']}));
    expect(find.text('Controlla prima di continuare'), findsOneWidget);
    expect(find.text('• 1BBB'), findsOneWidget);
    final si = find.widgetWithText(FilledButton, 'Sì, esegui');
    expect(tester.widget<FilledButton>(si).onPressed, isNull); // appena comparsa
    await tester.pump(const Duration(seconds: 1));
    final tema = Theme.of(tester.element(si));
    expect(tester.widget<FilledButton>(si).style!.backgroundColor!.resolve({}), tema.colorScheme.error);
    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    await tester.sendKeyEvent(LogicalKeyboardKey.space);
    await tester.pump();
    expect(r, isEmpty);
    await tester.tap(si);
    expect(r, [true]);
    final no = await _richiesta(tester, _domanda('conferma', altro: {'testo': 'Continuo?', 'pericolo': false}));
    await tester.tap(find.text('Annulla'));
    expect(no, [false]);
    await tester.pump(const Duration(seconds: 1));
  });

  testWidgets('testo, testo lungo, numero, data, sì/no, istruzione', (tester) async {
    Future<Object?> scrivi(Map<String, dynamic> r, String testo) async {
      final risposte = await _richiesta(tester, r);
      await tester.enterText(find.byType(TextField), testo);
      await tester.tap(find.text('Continua'));
      await tester.pump();
      return risposte.isEmpty ? 'niente' : risposte.single;
    }

    expect(await scrivi(_domanda('testo'), ' ciao '), 'ciao');
    expect(await scrivi(_domanda('testo'), ''), 'niente');
    expect(find.text('Serve una risposta'), findsOneWidget);
    expect(await scrivi(_domanda('testo', altro: {'obbligatorio': false}), ''), null);
    expect(await scrivi(_domanda('testo_lungo'), 'una\ndue'), 'una\ndue');
    expect(await scrivi(_domanda('numero'), '1.234,5'), 1234.5);
    expect(await scrivi(_domanda('numero'), 'dieci'), 'niente');
    expect(await scrivi(_domanda('numero', altro: {'minimo': 5}), '4'), 'niente');
    expect(find.text('Al minimo 5'), findsOneWidget);
    expect(await scrivi(_domanda('data'), '1/3/2026'), '2026-03-01');
    expect(await scrivi(_domanda('data'), '31/02/2026'), 'niente');
    // predefiniti
    var r = await _richiesta(tester, _domanda('data', altro: {'predefinito': '2026-12-26'}));
    expect(find.text('26/12/2026'), findsOneWidget);
    await tester.tap(find.byTooltip('Scegli la data dal calendario'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('15'));
    await tester.tap(find.text('OK'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Continua'));
    expect(r, ['2026-12-15']);
    r = await _richiesta(tester, _domanda('numero', altro: {'predefinito': 12.5}));
    expect(find.text('12,5'), findsOneWidget);
    r = await _richiesta(tester, _domanda('si_no'));
    await tester.tap(find.text('No'));
    expect(r, [false]);
    r = await _richiesta(tester, _domanda('istruzione', altro: {'testo': 'Firma il documento'}));
    expect(find.text('Firma il documento'), findsOneWidget);
    await tester.tap(find.text('Fatto'));
    expect(r, [true]);
  });

  testWidgets('scelta: ricerca, tastiera, multipla', (tester) async {
    final opzioni = [for (final (i, e) in ['Città di prova', 'Nord', 'Sud', 'Est', 'Ovest', 'Centro', 'Collina', 'Mare', 'Montagna'].indexed) {'valore': i, 'etichetta': e}];
    var r = await _richiesta(tester, _domanda('scelta', altro: {'opzioni': opzioni, 'multiplo': false}));
    await tester.enterText(find.byType(TextField), 'citta');
    await tester.pump();
    expect(find.text('Nord'), findsNothing);
    await tester.sendKeyEvent(LogicalKeyboardKey.enter); // sceglie
    await tester.pump();
    expect(r, isEmpty);
    await tester.sendKeyEvent(LogicalKeyboardKey.enter); // continua
    expect(r, [0]);

    r = await _richiesta(tester, _domanda('scelta', altro: {'opzioni': opzioni, 'multiplo': false}));
    await tester.tap(find.text('Continua'));
    await tester.pump();
    expect(find.text('Scegli una voce'), findsOneWidget);
    await tester.sendKeyEvent(LogicalKeyboardKey.arrowDown);
    await tester.sendKeyEvent(LogicalKeyboardKey.arrowDown);
    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    expect(r, [2]);

    r = await _richiesta(tester, _domanda('scelta', altro: {'opzioni': opzioni, 'multiplo': true, 'predefinito': [1]}));
    expect(find.text('1 scelta'), findsOneWidget);
    await tester.enterText(find.byType(TextField), 'm');
    await tester.pump();
    await tester.tap(find.text('Mare'));
    await tester.pump(const Duration(milliseconds: 400));
    await tester.tap(find.text('Continua'));
    expect(r, [[1, 7]]);
  });

  testWidgets('file: tipi ammessi, caricamento, errore, risposta con i codici', (tester) async {
    FileScelto f(String nome) => FileScelto(nome, Uint8List.fromList([1]));
    var scelti = [f('a.pdf')];
    final chiesti = <List<String>>[];
    final r = await _richiesta(
      tester,
      _domanda('file', altro: {'tipi': '.xlsx, csv', 'multiplo': true}),
      scegli: (e) async {
        chiesti.add(e);
        return scelti;
      },
      carica: (x) async => x.name == 'rotto.csv' ? throw ApiException(422, 'File vuoto') : 'cod-${x.name}',
    );
    Future<void> scegli() async {
      await tester.tap(find.text('Scegli dal computer'));
      await tester.pump();
      await tester.pump();
    }

    await scegli();
    expect(chiesti.single, ['xlsx', 'csv']);
    expect(find.textContaining('a.pdf: servono file xlsx, csv'), findsOneWidget);
    await tester.tap(find.text('Continua'));
    await tester.pump();
    expect(r, isEmpty);
    scelti = [f('uno.XLSX'), f('rotto.csv'), f('due.csv')];
    await scegli();
    expect(find.text('rotto.csv: File vuoto'), findsOneWidget);
    await tester.tap(find.byTooltip('Togli due.csv'));
    await tester.pump();
    await tester.tap(find.text('Continua'));
    expect(r, [['cod-uno.XLSX']]);
  });

  testWidgets('da verificare, errore con Riprova, rete assente e richiesta superata', (tester) async {
    final api = _Api(procedure: _unaProcedura, passi: [
      _esecuzione(stato: 'da_verificare', richiesta: {'id': 'v1', 'tipo': 'verifica', 'testo': 'Stavo creando la sede', 'dettagli': ['1AAA']}),
      _esecuzione(stato: 'errore', errore: 'Codice già usato'),
      http.Response('', 503),
      _esecuzione(richiesta: _domanda('testo')),
      _json(const {'detail': 'Richiesta superata'}, 409),
    ], altro: (r) => r.url.path == '$apiMacro/esecuzioni/e1' ? _json(_esecuzione(stato: 'in_attesa', richiesta: _domanda('testo', id: 'r2', altro: {'etichetta': 'Domanda nuova'}))) : null);
    await _apri(tester, api);
    await _avvia(tester);
    expect(_nel(find.text('Stavo creando la sede')), findsOneWidget);
    expect(_nel(find.text('• 1AAA')), findsOneWidget);
    await tester.tap(_nel(find.text('Salta')));
    await _attendi(tester);
    expect(api.corpi('/avanza').last, {'richiesta_id': 'v1', 'risposta': 'salta', 'dopo': 0});
    expect(_nel(find.text('Codice già usato')), findsOneWidget);
    await tester.tap(_nel(find.text('Riprova')));
    await _attendi(tester);
    expect(api.corpi('/avanza').last, {'risposta': 'riprova', 'dopo': 0});
    expect(_nel(find.text('Errore 503')), findsOneWidget);
    await tester.tap(_nel(find.text('Riprova')).last); // rilegge lo stato
    await _attendi(tester);
    expect(_nel(find.text('Domanda nuova *')), findsWidgets);
    await tester.enterText(_nel(find.byType(TextField)), 'ciao');
    await tester.tap(_nel(find.text('Continua')));
    await _attendi(tester);
    await tester.enterText(_nel(find.byType(TextField)), 'ancora');
    await tester.tap(_nel(find.text('Continua')));
    await _attendi(tester);
    expect(tester.takeException(), isNull);
    expect(_nel(find.text('Domanda nuova *')), findsWidgets); // 409: riletta, la domanda è ancora lì
  });

  testWidgets('annullamento, procedure in sospeso, avviso sul pulsante a riquadro chiuso', (tester) async {
    final api = _Api(procedure: _unaProcedura, sospese: [
      {'id': 'e1', 'codice': 'prova.uno', 'titolo': 'Prova uno', 'stato': 'in_attesa', 'aggiornata_il': '2026-12-26T10:01:00'},
      {'id': 'e0', 'codice': 'prova.uno', 'titolo': 'Vecchia', 'stato': 'conclusa'},
    ], altro: (r) => r.url.path == '$apiMacro/esecuzioni/e1' ? _json(_esecuzione(richiesta: _domanda('testo'), eventi: [{'n': 1, 'tipo': 'messaggio', 'testo': 'Ripresa da qui'}])) : null);
    await _apri(tester, api);
    await tester.tap(_pulsante);
    await _attendi(tester);
    expect(_nel(find.text('In sospeso')), findsOneWidget);
    expect(_nel(find.text('Vecchia')), findsNothing);
    await tester.tap(_nel(find.text('Riprendi')));
    await _attendi(tester);
    expect(_nel(find.text('Ripresa da qui')), findsOneWidget);
    await tester.tap(find.byTooltip('Chiudi le procedure'));
    await _attendi(tester);
    expect(find.byTooltip('Procedure: una procedura è in corso'), findsOneWidget);
    await tester.tap(_pulsante);
    await _attendi(tester);
    await tester.tap(_nel(find.text('Annulla la procedura')));
    await _attendi(tester);
    await tester.tap(find.widgetWithText(FilledButton, 'Conferma'));
    await _attendi(tester);
    expect(_nel(find.textContaining('Procedura annullata')), findsOneWidget);
    await tester.tap(_nel(find.text('Altre procedure')));
    await _attendi(tester);
    expect(_nel(find.text('In questa pagina: AURA-Home')), findsOneWidget);
  });

  testWidgets('Chat AI: manda la sottopagina e propone procedure che avvia l\'utente, con i valori', (tester) async {
    final api = _Api(
      procedure: _unaProcedura,
      passi: [_esecuzione(richiesta: _domanda('testo', altro: {'predefinito': '1ABC'}))],
      altro: (r) => r.url.path == '/api/v1/chat-ai/messaggi'
          ? _json(const {'testo': 'Puoi farlo così.', 'dati': [], 'avvisi': [], 'procedure': [{'codice': 'prova.uno', 'titolo': 'Prova uno', 'descrizione': 'Fa la prova', 'valori': {'codice': '1ABC'}}]})
          : null,
    );
    await _apri(tester, api);
    await tester.tap(find.byType(PulsanteChatAi).hitTestable());
    await _attendi(tester);
    await tester.enterText(find.descendant(of: find.byType(PannelloChatAi), matching: find.byType(TextField)), 'Crea la sede 1ABC');
    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    await _attendi(tester);
    final messaggio = api.corpi('/chat-ai/messaggi').single;
    expect([messaggio['pagina'], messaggio['sottopagina']], ['home', 'home']);
    await tester.tap(find.text('Avvia: Prova uno'));
    await _attendi(tester);
    expect(find.byType(PannelloChatAi), findsNothing);
    expect(_nel(find.text('codice: 1ABC')), findsOneWidget);
    expect(_nel(find.text('• Legge gli ambiti')), findsOneWidget);
    expect(api.corpi('/esecuzioni'), isEmpty); // finché l'utente non fa clic non parte niente
    await tester.tap(_nel(find.widgetWithText(FilledButton, 'Avvia')));
    await _attendi(tester);
    expect(api.corpi('/esecuzioni').single, {'codice': 'prova.uno', 'valori': {'codice': '1ABC'}});
    expect(tester.widget<TextField>(_nel(find.byType(TextField))).controller!.text, '1ABC');
  });

  testWidgets('Chat AI: prima di ogni domanda fino a 10 procedure della pagina, sotto una risposta al più 3', (tester) async {
    final chat = find.byType(PannelloChatAi);
    Finder avvia() => find.descendant(of: chat, matching: find.textContaining('Avvia: '));
    final api = _Api(procedure: [
      _procedura('casa.no', 'Vietata', ['home'], altro: {'eseguibile': false, 'motivo': 'Serve il permesso'}),
      for (var i = 1; i <= 12; i++) _procedura('casa.p$i', 'Casa $i', ['home']),
      _procedura('patrimonio.a', 'Sedi doppie', ['patrimonio']),
    ], altro: (r) => r.url.path.endsWith('/chat-ai/messaggi')
        ? _json({'testo': 'Puoi usare queste.', 'dati': const [], 'avvisi': const [],
            'procedure': [for (var i = 1; i <= 5; i++) {'codice': 'casa.p$i', 'titolo': 'Casa $i', 'descrizione': '', 'valori': const {}}]})
        : null);
    await _apri(tester, api);
    await tester.tap(find.byType(PulsanteChatAi).hitTestable());
    await _attendi(tester);
    expect(find.descendant(of: chat, matching: find.text('Attività guidate in questa pagina: AURA-Home')), findsOneWidget);
    expect(avvia(), findsNWidgets(10));
    expect(find.text('Avvia: Vietata'), findsNothing);
    // cambiando voce si propongono quelle della pagina nuova
    await _voceMenu(tester, 'Patrimonio');
    expect(avvia(), findsOneWidget);
    expect(find.text('Avvia: Sedi doppie'), findsOneWidget);
    await tester.enterText(find.descendant(of: chat, matching: find.byType(TextField)), 'Che cosa posso fare?');
    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    await _attendi(tester);
    expect(avvia(), findsNWidgets(3));
    expect(find.text('Avvia: Sedi doppie'), findsNothing);
  });
}
