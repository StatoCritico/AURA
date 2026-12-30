import 'dart:async';
import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/stato/auth_state.dart';
import 'package:atti_pa/ui/chat_ai.dart';
import 'package:atti_pa/ui/comuni.dart';
import 'package:atti_pa/ui/home_shell.dart';
import 'package:atti_pa/ui/navigazione.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

const _moduli = ['redazione', 'assistente', 'trasparenza', 'anticorruzione', 'performance'];

http.Response _json(Object corpo, [int stato = 200]) =>
    http.Response(jsonEncode(corpo), stato, headers: {'content-type': 'application/json; charset=utf-8'});

Utente _utente({List<String> ruoli = const ['ADMIN'], List<String> moduli = _moduli, Map<String, String>? voci}) => Utente.daJson({
      'id': 'u1',
      'username': 'prova',
      'nome_completo': 'Utente di prova',
      'ruoli': ruoli,
      'voci': ?voci,
      'ente': {'codice': 'prova', 'nome': 'Ente di prova', 'moduli': moduli},
    });

Finder _nelMenu(String voce) => find.descendant(of: find.byType(MenuLaterale), matching: find.text(voce));
final _pulsante = find.byType(PulsanteChatAi).hitTestable();
final _pannello = find.byType(PannelloChatAi);

Future<void> _attendi(WidgetTester tester) async {
  for (var i = 0; i < 8; i++) {
    await tester.pump(const Duration(milliseconds: 150)); // non pumpAndSettle: alcune pagine hanno indicatori sempre in moto
  }
}

Future<void> _apri(WidgetTester tester, Utente utente,
    {Size misura = const Size(1600, 900), FutureOr<http.Response> Function(http.Request)? messaggi, Object info = const {'attiva': true, 'motivo': null}}) async {
  tester.view.physicalSize = misura;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final api = ApiClient('http://api.test', client: MockClient((r) async {
    if (r.url.path == '/api/v1/chat-ai') return _json(info);
    if (r.url.path == '/api/v1/chat-ai/messaggi') return await messaggi!(r);
    if (r.url.path == '/api/v1/home') return _json(const {'da_fare': []});
    return _json(const []);
  }));
  final auth = AuthState(api)
    ..utente = utente
    ..stato = StatoAuth.autenticato;
  await tester.pumpWidget(MultiProvider(
    providers: [Provider<ApiClient>.value(value: api), ChangeNotifierProvider<AuthState>.value(value: auth)],
    child: MaterialApp(home: HomeShell(utente: utente)),
  ));
  await _attendi(tester);
}

void main() {
  testWidgets('un pulsante solo in ogni voce del menu, all\'estrema destra e oltre il Guida', (tester) async {
    await _apri(tester, _utente());
    for (final v in vociMenu.where((v) => v.isPrincipale)) {
      final voce = _nelMenu(v.etichetta);
      if (voce.evaluate().isEmpty) continue;
      await tester.ensureVisible(voce);
      await tester.tap(voce);
      await _attendi(tester);
      while (tester.takeException() != null) {} // i dati finti (elenchi vuoti) possono non bastare a una pagina: qui conta la barra
      expect(_pulsante, findsOneWidget, reason: v.etichetta);
      expect(tester.getTopRight(_pulsante).dx, 1600, reason: v.etichetta);
      final guida = find.byType(PulsanteGuida).hitTestable();
      if (guida.evaluate().isNotEmpty) {
        expect(tester.getTopLeft(_pulsante).dx, greaterThanOrEqualTo(tester.getTopRight(guida.first).dx), reason: v.etichetta);
        expect(tester.getTopLeft(_pulsante).dy, closeTo(tester.getTopLeft(guida.first).dy, 1), reason: v.etichetta);
      }
    }
  });

  testWidgets('il riquadro occupa un quarto dello schermo a destra, sotto la barra, e resta cambiando voce', (tester) async {
    await _apri(tester, _utente());
    await tester.tap(_nelMenu('Atti'));
    await _attendi(tester);
    await tester.tap(_pulsante);
    await _attendi(tester);
    final r = tester.getRect(_pannello);
    expect(r.width, 400);
    expect(r.right, 1600);
    expect(r.bottom, 900);
    expect(r.top, closeTo(tester.getBottomLeft(_pulsante).dy, 1)); // il pulsante resta raggiungibile
    await tester.enterText(find.descendant(of: _pannello, matching: find.byType(TextField)), 'bozza di domanda');
    await tester.tap(_nelMenu('AURA-Home'));
    await _attendi(tester);
    expect(_pannello, findsOneWidget);
    expect(find.text('bozza di domanda'), findsOneWidget);
    expect(tester.getRect(_pannello).top, closeTo(tester.getBottomLeft(_pulsante).dy, 1)); // nella Home la barra è un'altra
    await tester.tap(find.descendant(of: _pannello, matching: find.byType(TextField)));
    await tester.pump();
    await tester.sendKeyEvent(LogicalKeyboardKey.escape);
    await _attendi(tester);
    expect(_pannello, findsNothing);
  });

  testWidgets('domanda, risposta con i dati letti, apertura della pagina', (tester) async {
    final corpi = <Map<String, dynamic>>[];
    final attesa = Completer<http.Response>();
    await _apri(tester, _utente(), messaggi: (r) {
      corpi.add(jsonDecode(r.body) as Map<String, dynamic>);
      return corpi.length == 1 ? attesa.future : _json({'testo': 'Ciao', 'dati': const [], 'avvisi': const []});
    });
    await tester.tap(_pulsante);
    await _attendi(tester);
    await tester.enterText(find.descendant(of: _pannello, matching: find.byType(TextField)), 'Quante sedi?');
    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    await tester.pump();
    expect(find.text('Leggo i dati di AURA…'), findsOneWidget);
    attesa.complete(_json({
      'testo': 'Ci sono **366** sedi.\n\n| Ambito | Sedi |\n|---|---|\n| 1 | 80 |',
      'dati': [
        {'titolo': 'Sedi', 'voci': ['patrimonio.sedi'], 'righe': 366, 'filtri': ['dismessa = no']},
      ],
      'avvisi': ['Avviso di prova'],
    }));
    await _attendi(tester);
    expect(corpi.single['messaggi'], [
      {'role': 'user', 'content': 'Quante sedi?'},
    ]);
    expect(corpi.single['pagina'], 'home');
    expect(find.textContaining('366', findRichText: true), findsWidgets);
    expect(find.text('Avviso di prova'), findsOneWidget);
    expect(find.descendant(of: _pannello, matching: find.byType(Table)), findsOneWidget);

    // una seconda domanda porta con sé la conversazione; senza dati letti lo dice
    await tester.enterText(find.descendant(of: _pannello, matching: find.byType(TextField)), 'Ciao');
    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    await _attendi(tester);
    expect((corpi.last['messaggi'] as List).map((m) => m['role']), ['user', 'assistant', 'user']);
    expect(find.text('Nessun dato di AURA letto per questa risposta'), findsOneWidget);

    await tester.ensureVisible(find.text('Sedi · 366'));
    await tester.tap(find.text('Sedi · 366'));
    await _attendi(tester);
    while (tester.takeException() != null) {}
    final barra = tester.widget<BarraSchede>(find.byType(BarraSchede).first);
    expect(barra.schede[barra.controller!.index].testo, 'Sedi'); // Patrimonio → Sedi, non la prima scheda
    expect(_pannello, findsOneWidget);

    await tester.tap(find.byTooltip('Nuova conversazione'));
    await tester.pump();
    expect(find.text('Sedi · 366'), findsNothing);
  });

  testWidgets('errore, Riprova e risposta arrivata dopo una conversazione nuova', (tester) async {
    var n = 0;
    final lenta = Completer<http.Response>();
    await _apri(tester, _utente(), messaggi: (r) {
      n++;
      if (n == 1) return _json({'detail': 'Il modello non ha risposto entro 180 secondi'}, 502);
      if (n == 2) return _json({'testo': 'Eccomi', 'dati': const [], 'avvisi': const []});
      return lenta.future;
    });
    await tester.tap(_pulsante);
    await _attendi(tester);
    final esempio = find.descendant(of: _pannello, matching: find.byType(OutlinedButton)).first;
    await tester.tap(esempio);
    await _attendi(tester);
    expect(find.textContaining('180 secondi'), findsOneWidget);
    await tester.tap(find.descendant(of: _pannello, matching: find.text('Riprova')));
    await _attendi(tester);
    expect(find.textContaining('Eccomi', findRichText: true), findsWidgets);
    await tester.enterText(find.descendant(of: _pannello, matching: find.byType(TextField)), 'Altra');
    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    await tester.pump();
    await tester.tap(find.byTooltip('Nuova conversazione'));
    lenta.complete(_json({'testo': 'In ritardo', 'dati': const [], 'avvisi': const []}));
    await _attendi(tester);
    expect(find.textContaining('In ritardo', findRichText: true), findsNothing);
  });

  testWidgets('dati dei modelli BIM: modello, versione e data sempre scritti, e gli elementi si aprono nel visualizzatore', (tester) async {
    await _apri(tester, _utente(), messaggi: (r) => _json({
      'testo': 'Ci sono 40 porte.',
      'dati': [
        {'titolo': 'Elementi dei modelli BIM', 'voci': ['bim.esplora'], 'righe': 40, 'filtri': ['classe IfcDoor'],
          'fonte': ['Architettonico, versione 2 del 03/12/2026 (stato di fatto)'],
          'bim': {'sede': {'id': 7, 'codice': '1ABC', 'nome': 'Prova'}, 'elementi': [{'versione': 'v1', 'guid': 'A'}],
            'modelli': [{'versione': 'v1', 'modello': 'm1', 'titolo': 'Architettonico', 'numero': 2}]}},
      ],
      'avvisi': const [],
    })); // fmt: skip
    await tester.tap(_pulsante);
    await _attendi(tester);
    await tester.enterText(find.descendant(of: _pannello, matching: find.byType(TextField)), 'Quante porte?');
    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    await _attendi(tester);
    expect(find.text('Modello BIM: Architettonico, versione 2 del 03/12/2026 (stato di fatto)'), findsOneWidget);
    final chip = find.text('Elementi dei modelli BIM · 40');
    await tester.ensureVisible(chip);
    await tester.tap(chip);
    await _attendi(tester);
    final r = NavigazioneAura.istanza.richiesta!;
    expect((r.voce, r.scheda), ('bim', 'Visualizzatore'));
    expect(r.parametri['elementi'], [{'versione': 'v1', 'guid': 'A'}]);
    // la voce BIM ha preso i parametri: la sede si vede in alto
    expect(tester.widget<Text>(find.byKey(const ValueKey('bim-sede'))).data, '1ABC – Prova');
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('senza modulo o permesso il pulsante non c\'è; con Mostra o senza modello non si scrive', (tester) async {
    await _apri(tester, _utente(moduli: const ['redazione']));
    expect(find.byType(PulsanteChatAi), findsNothing);
    await tester.pumpWidget(const SizedBox());
    await _apri(tester, _utente(ruoli: const [], voci: const {'atti.assistente': 'inattivo', 'home': 'mostra'}));
    expect(find.byType(PulsanteChatAi), findsNothing);
    await tester.pumpWidget(const SizedBox());
    await _apri(tester, _utente(ruoli: const [], voci: const {'atti.assistente': 'mostra', 'home': 'mostra'}));
    await tester.tap(_pulsante);
    await _attendi(tester);
    expect(tester.widget<TextField>(find.descendant(of: _pannello, matching: find.byType(TextField))).enabled, false);
    await tester.pumpWidget(const SizedBox());
    await _apri(tester, _utente(), info: const {'attiva': false, 'motivo': 'Serve un modello interno'});
    await tester.tap(_pulsante);
    await _attendi(tester);
    expect(find.text('Serve un modello interno'), findsOneWidget);
    expect(tester.widget<TextField>(find.descendant(of: _pannello, matching: find.byType(TextField))).enabled, false);
  });

  testWidgets('senza Atti → Assistente la chat c\'è solo nelle voci con «Usa»', (tester) async {
    await _apri(tester, _utente(ruoli: const [], voci: const {'atti.assistente': 'inattivo', 'home': 'mostra', 'patrimonio.sedi': 'usa', 'contratti.contratti': 'mostra'}),
        messaggi: (r) => _json({'testo': 'Eccomi', 'dati': const [], 'avvisi': const []}));
    expect(find.byType(PulsanteChatAi), findsNothing);
    Future<void> vai(String voce) async {
      await tester.tap(_nelMenu(voce));
      await _attendi(tester);
      while (tester.takeException() != null) {}
    }

    await vai('Patrimonio');
    await tester.tap(_pulsante);
    await _attendi(tester);
    await tester.enterText(find.descendant(of: _pannello, matching: find.byType(TextField)), 'Ciao');
    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    await _attendi(tester);
    expect(find.textContaining('Eccomi', findRichText: true), findsWidgets);
    await vai('Contratti'); // «Mostra»: niente pulsante né riquadro
    expect(find.byType(PulsanteChatAi), findsNothing);
    expect(_pannello, findsNothing);
    await vai('Patrimonio'); // la conversazione c'è ancora
    expect(find.textContaining('Eccomi', findRichText: true), findsWidgets);
  });

  testWidgets('sul telefono copre la pagina e si chiude', (tester) async {
    await _apri(tester, _utente(), misura: const Size(390, 844));
    expect(_pulsante, findsOneWidget); // Home: nella barra in alto
    await tester.tap(_pulsante);
    await _attendi(tester);
    expect(tester.getSize(_pannello).width, 390);
    await tester.tap(find.byTooltip('Chiudi la Chat AI'));
    await _attendi(tester);
    expect(_pannello, findsNothing);
  });

  testWidgets('una pagina di dettaglio sopra le schede: il pulsante passa alla barra con il nome', (tester) async {
    await _apri(tester, _utente());
    await tester.tap(_nelMenu('Atti'));
    await _attendi(tester);
    final contesto = tester.element(find.byType(BarraSchede).first);
    Navigator.of(contesto).push(MaterialPageRoute<void>(builder: (_) => const Scaffold(body: Text('Dettaglio'))));
    await _attendi(tester);
    expect(_pulsante, findsOneWidget);
    expect(tester.getTopLeft(_pulsante).dy, 0);
    Navigator.of(contesto).pop();
    await _attendi(tester);
    expect(_pulsante, findsOneWidget);
    expect(tester.getTopLeft(_pulsante).dy, greaterThan(40));
  });

  testWidgets('se lo spazio manca, prima si accorcia il pulsante e poi passa nella barra in alto: i nomi delle schede restano', (tester) async {
    final visti = <String>{};
    for (var w = 1700.0; w >= 1000; w -= 25) {
      await _apri(tester, _utente(), misura: Size(w, 900));
      await tester.tap(_nelMenu('Atti'));
      await _attendi(tester);
      while (tester.takeException() != null) {}
      expect(_pulsante, findsOneWidget, reason: '$w');
      expect(tester.getTopRight(_pulsante).dx, w, reason: '$w');
      final nomi = find.widgetWithText(Tab, 'Libreria normativa').evaluate().isNotEmpty;
      final scritta = find.descendant(of: _pulsante, matching: find.text('Chat AI')).evaluate().isNotEmpty;
      final inAlto = tester.getTopLeft(_pulsante).dy == 0;
      visti.add(nomi ? (scritta ? 'scritta' : inAlto ? 'in alto' : 'icona') : 'schede con le icone');
      await tester.pumpWidget(const SizedBox());
    }
    expect(visti.toList(), ['scritta', 'icona', 'in alto', 'schede con le icone']);
  });

  test('larghezza del riquadro', () {
    expect(PannelloChatAi.larghezza(1920, 1824), 480);
    expect(PannelloChatAi.larghezza(1000, 900), 340);
    expect(PannelloChatAi.larghezza(3840, 3700), 560);
    expect(PannelloChatAi.larghezza(620, 300), 300);
  });
}
