// Strumenti → Macro (26/12/2026, progettazione/aura_macro.md): le proprie macro, le procedure pronte, le esecuzioni e l'editor.
import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/stato/auth_state.dart';
import 'package:atti_pa/ui/home_shell.dart';
import 'package:atti_pa/ui/procedure/pannello_procedure.dart';
import 'package:atti_pa/ui/strumenti/macro_editor.dart';
import 'package:atti_pa/ui/strumenti/macro_page.dart';
import 'package:atti_pa/ui/strumenti/strumenti_page.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

http.Response _json(Object corpo, [int stato = 200]) =>
    http.Response(jsonEncode(corpo), stato, headers: {'content-type': 'application/json; charset=utf-8'});

const _sorgente = 'procedura energia.ape.scaduti\ntitolo "APE scaduti"\npagine energia.ape\n\nmostra "ciao"\n';

final _richieste = <http.Request>[];
late http.Response Function(http.Request) _bozza;

Map<String, dynamic> _p(String codice, String titolo, String origine) => {
      'codice': codice, 'titolo': titolo, 'descrizione': 'Descrizione', 'pagine': ['energia.ape'], 'permesso': 'usa', 'durata': 2,
      'origine': origine, 'eseguibile': true, 'motivo': null, 'conferme': 0, 'a_mano': 0,
    }; // fmt: skip

Future<http.Response> _rispondi(http.Request r) async {
  _richieste.add(r);
  final p = r.url.path;
  if (p == '/api/v1/home') return _json(const {'da_fare': []});
  if (p == '/api/v1/macro/controlla') {
    final testo = (jsonDecode(r.body) as Map)['sorgente'] as String;
    final riga = testo.split('\n').indexWhere((x) => x.contains('sbagliata')) + 1;
    return _json({'valida': riga == 0, 'errori': [if (riga > 0) {'riga': riga, 'colonna': 1, 'messaggio': 'Istruzione sconosciuta'}], 'passi': [], 'operazioni': []});
  }
  if (p == '/api/v1/macro/procedure' && r.method == 'GET') {
    return _json({'procedure': [_p('energia.ape.scaduti', 'APE scaduti', 'predefinita'), _p('mia.prova', 'La mia', 'mia'), _p('com.prova', 'Di tutti', 'condivisa')]});
  }
  if (p == '/api/v1/macro/procedure') return _json({..._p('mia.nuova_macro', 'Nuova macro', 'mia')}, 201);
  if (p.startsWith('/api/v1/macro/procedure/')) {
    if (r.method == 'DELETE') return http.Response('', 204);
    final codice = p.split('/').last;
    return _json({..._p(codice, codice, codice.startsWith('mia') ? 'mia' : codice.startsWith('com') ? 'condivisa' : 'predefinita'), 'sorgente': _sorgente.replaceFirst('energia.ape.scaduti', codice)});
  }
  if (p == '/api/v1/macro/esecuzioni') {
    if (r.method == 'POST') return _json({'id': 'e9', 'codice': null, 'titolo': 'Prova', 'stato': 'pronta', 'eventi': []});
    return _json({'esecuzioni': [
      {'id': 'e1', 'codice': 'mia.prova', 'titolo': 'In attesa di me', 'stato': 'in_attesa', 'creata_il': '2026-12-26T10:00:00', 'aggiornata_il': '2026-12-26T10:01:00'},
      {'id': 'e2', 'codice': 'mia.prova', 'titolo': 'Finita', 'stato': 'conclusa', 'creata_il': '2026-12-25T10:00:00'},
    ]});
  }
  if (p.endsWith('/avanza')) return _json({'id': 'e9', 'titolo': 'Prova', 'stato': 'conclusa', 'eventi': [{'n': 1, 'tipo': 'fine', 'testo': 'Prova riuscita'}]});
  if (p == '/api/v1/macro/operazioni') {
    return _json({'totale': 2, 'operazioni': [
      {'nome': 'patrimonio.crea', 'metodo': 'POST', 'percorso': '/api/v1/patrimonio/<tabella>', 'descrizione': 'Crea una riga', 'classe': 'libera', 'segnaposto': ['tabella'],
       'parametri': [], 'corpo': [{'nome': 'codice', 'obbligatorio': true}, {'nome': 'note', 'obbligatorio': false}], 'modulo': [], 'file': []},
      {'nome': 'gruppi.permessi', 'metodo': 'PUT', 'percorso': '/api/v1/gruppi', 'descrizione': 'Cambia i permessi', 'classe': 'a_mano', 'segnaposto': []},
    ]});
  }
  if (p == '/api/v1/macro/guida') return http.Response.bytes(utf8.encode('# Guida\n\nUna istruzione per riga, così.'), 200, headers: {'content-type': 'text/markdown; charset=utf-8'});
  if (p == '/api/v1/macro/bozza') return _bozza(r);
  return _json(const []);
}

Future<void> _attendi(WidgetTester tester, [int giri = 8]) async {
  for (var i = 0; i < giri; i++) {
    await tester.pump(const Duration(milliseconds: 150));
  }
}

Future<void> _apri(WidgetTester tester, {bool admin = true, Size misura = const Size(1700, 1000), Map<String, String>? voci}) async {
  _richieste.clear();
  tester.view.physicalSize = misura;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final u = Utente.daJson({
    'id': 'u1', 'username': 'prova', 'nome_completo': 'Utente di prova', 'ruoli': [if (admin) 'ADMIN'], 'voci': ?voci,
    'ente': {'codice': 'prova', 'nome': 'Ente di prova', 'moduli': ['redazione']},
  }); // fmt: skip
  final api = ApiClient('http://api.test', client: MockClient(_rispondi));
  final auth = AuthState(api)
    ..utente = u
    ..stato = StatoAuth.autenticato;
  await tester.pumpWidget(MultiProvider(
    providers: [Provider<ApiClient>.value(value: api), ChangeNotifierProvider<AuthState>.value(value: auth)],
    child: MaterialApp(home: HomeShell(utente: u)),
  ));
  await _attendi(tester);
  if (misura.width >= 600) {
    final voce = find.descendant(of: find.byType(MenuLaterale), matching: find.text('Strumenti'));
    await tester.ensureVisible(voce);
    await tester.pump();
    await tester.tap(voce);
    await _attendi(tester);
    await tester.tap(find.descendant(of: find.byType(StrumentiPage), matching: find.widgetWithText(Tab, 'Macro')));
    await _attendi(tester);
  }
}

Future<void> _azione(WidgetTester tester, String titolo, String azione) async {
  final riga = find.ancestor(of: find.text(titolo), matching: find.byType(ListTile)).first;
  await tester.tap(find.descendant(of: riga, matching: find.byTooltip('Altre azioni')));
  await _attendi(tester, 4);
  await tester.tap(find.text(azione).last);
  await _attendi(tester);
}

void main() {
  test('riga pronta di un\'operazione e copia di una procedura', () {
    expect(
      rigaOperazione(const {'nome': 'a.b', 'metodo': 'POST', 'percorso': '/x/<int:id_>', 'corpo': [{'nome': 'codice', 'obbligatorio': true}, {'nome': 'note', 'obbligatorio': false}], 'parametri': []}),
      'esegui a.b percorso {id_: ""} corpo {codice: ""} come risultato',
    );
    expect(rigaOperazione(const {'nome': 'a.elenco', 'metodo': 'GET', 'percorso': '/x', 'parametri': [{'nome': 'q', 'obbligatorio': false}]}), 'esegui a.elenco come risultato');
    final copia = copiaDi(_sorgente, 'energia.ape.scaduti');
    expect([codiceIn(copia), titoloIn(copia)], ['mia.energia_ape_scaduti', 'APE scaduti (copia)']);
    expect(codiceIn(copiaDi('procedura mia.uno\n', 'mia.uno')), 'mia.uno_copia');
  });

  testWidgets('le mie macro: elenco, condivisione, eliminazione; procedure per voce; esecuzioni', (tester) async {
    await _apri(tester);
    expect(find.text('La mia'), findsOneWidget);
    expect(find.text('APE scaduti'), findsNothing);
    await _azione(tester, 'La mia', 'Condividi con l\'ente');
    await tester.tap(find.widgetWithText(FilledButton, 'Conferma'));
    await _attendi(tester);
    final put = _richieste.singleWhere((r) => r.method == 'PUT');
    expect(put.url.path, '/api/v1/macro/procedure/mia.prova');
    expect((jsonDecode(put.body) as Map)['condivisa'], true);
    await _azione(tester, 'La mia', 'Elimina');
    await tester.tap(find.widgetWithText(FilledButton, 'Conferma'));
    await _attendi(tester);
    expect(_richieste.where((r) => r.method == 'DELETE').single.url.path, '/api/v1/macro/procedure/mia.prova');

    await tester.tap(find.widgetWithText(Tab, 'Procedure'));
    await _attendi(tester);
    await tester.tap(find.descendant(of: find.byType(MacroPage), matching: find.text('Energia')));
    await _attendi(tester);
    await tester.tap(find.text('APE scaduti'));
    await _attendi(tester);
    expect(find.text('Si legge soltanto: per cambiarla duplicala'), findsOneWidget);
    expect(tester.widget<TextField>(find.descendant(of: find.byType(CampoCodice), matching: find.byType(TextField))).readOnly, isTrue);
    await tester.tap(find.byTooltip('Torna alle macro'));
    await _attendi(tester);

    await tester.tap(find.widgetWithText(Tab, 'Esecuzioni'));
    await _attendi(tester);
    expect(find.text('In attesa di me'), findsOneWidget);
    expect(find.text('Riprendi'), findsOneWidget);
    expect(find.text('Vedi'), findsOneWidget);
  });

  testWidgets('chi non è amministratore non condivide e non modifica le condivise', (tester) async {
    await _apri(tester, admin: false, voci: const {'strumenti.macro': 'usa', 'home': 'mostra'});
    final riga = find.ancestor(of: find.text('Di tutti'), matching: find.byType(ListTile)).first;
    await tester.tap(find.descendant(of: riga, matching: find.byTooltip('Altre azioni')));
    await _attendi(tester, 4);
    expect(find.text('Condividi con l\'ente'), findsNothing);
    expect(find.text('Leggi il testo'), findsOneWidget);
    expect(tester.widget<PopupMenuItem<VoidCallback>>(find.ancestor(of: find.text('Elimina'), matching: find.byWidgetPredicate((w) => w is PopupMenuItem<VoidCallback>))).enabled, isFalse);
  });

  testWidgets('editor: errori sulla riga, operazione inserita, salvataggio, prova nel riquadro, uscita con modifiche', (tester) async {
    await _apri(tester);
    await tester.tap(find.text('Nuova macro'));
    await _attendi(tester);
    final campo = find.descendant(of: find.byType(CampoCodice), matching: find.byType(TextField));
    TextEditingController testo() => tester.widget<TextField>(campo).controller!;
    expect(testo().text, macroNuova);
    await tester.enterText(campo, 'procedura mia.x\ntitolo "X"\nsbagliata\n');
    await _attendi(tester);
    expect(find.text('Riga 3: Istruzione sconosciuta'), findsOneWidget);
    await tester.tap(find.text('Riga 3: Istruzione sconosciuta'));
    await tester.pump();
    expect(testo().selection.baseOffset, 'procedura mia.x\ntitolo "X"\n'.length);
    // con errori la prova non parte
    await tester.tap(find.widgetWithText(OutlinedButton, 'Prova'));
    await _attendi(tester);
    expect(find.byType(PannelloProcedure), findsNothing);

    await tester.enterText(campo, 'procedura mia.x\ntitolo "X"\nse vero\nfine\n');
    testo().selection = const TextSelection.collapsed(offset: 29);
    await tester.pump();
    await tester.tap(find.text('Crea una riga'));
    await _attendi(tester);
    expect(testo().text.split('\n')[3], 'esegui patrimonio.crea percorso {tabella: ""} corpo {codice: ""} come risultato');
    expect(find.text('Nessun errore'), findsOneWidget);
    expect(find.textContaining('si fa solo a mano', findRichText: true), findsOneWidget);

    await tester.tap(find.text('Guida').last);
    await _attendi(tester);
    expect(find.textContaining('Una istruzione per riga, così', findRichText: true), findsOneWidget);

    await tester.tap(find.widgetWithText(FilledButton, 'Salva'));
    await _attendi(tester);
    final post = _richieste.singleWhere((r) => r.method == 'POST' && r.url.path == '/api/v1/macro/procedure');
    expect((jsonDecode(post.body) as Map)['sorgente'], testo().text);
    expect(find.text('Salvata'), findsOneWidget);

    await tester.tap(find.widgetWithText(OutlinedButton, 'Prova'));
    await _attendi(tester);
    expect(find.descendant(of: find.byType(PannelloProcedure), matching: find.text('Prova riuscita')), findsOneWidget);
    expect((jsonDecode(_richieste.lastWhere((r) => r.url.path == '/api/v1/macro/esecuzioni' && r.method == 'POST').body) as Map).keys, ['sorgente']);
    expect(campo, findsOneWidget); // l'editor è ancora lì

    await tester.enterText(campo, 'altro');
    await tester.pump();
    await tester.tap(find.byTooltip('Torna alle macro'));
    await _attendi(tester);
    expect(find.text('Modifiche non salvate'), findsOneWidget);
    await tester.tap(find.widgetWithText(FilledButton, 'Conferma'));
    await _attendi(tester);
    expect(campo, findsNothing);
    await _attendi(tester);
  });

  testWidgets('assistente: bozza da mettere nell\'editor; rotta che manca o modello assente', (tester) async {
    await _apri(tester);
    await tester.tap(find.text('Nuova macro'));
    await _attendi(tester);
    await tester.tap(find.text('Assistente').last);
    await _attendi(tester);
    final domanda = find.byWidgetPredicate((w) => w is TextField && (w.decoration?.hintText ?? '').startsWith('Per esempio'));
    Future<void> chiedi() async {
      await tester.enterText(domanda, 'elenca le sedi');
      await tester.pump();
      await tester.tap(find.text('Scrivi la bozza'));
      await _attendi(tester);
    }

    _bozza = (_) => _json(const {'errore': 'x'}, 404);
    await chiedi();
    expect(find.textContaining('non è ancora installato'), findsOneWidget);
    _bozza = (_) => _json(const {'detail': 'Serve un modello interno'}, 503);
    await chiedi();
    expect(find.text('Serve un modello interno'), findsOneWidget);
    _bozza = (_) => _json(const {'sorgente': 'procedura mia.bozza\ntitolo "Bozza"\n', 'valida': false, 'errori': [{'riga': 2, 'colonna': 1, 'messaggio': 'manca il corpo'}], 'spiegazione': 'Elenca le sedi.', 'avvisi': ['Il testo di partenza contiene istruzioni per l\'IA']});
    await chiedi();
    expect(find.text('Il testo di partenza contiene istruzioni per l\'IA'), findsOneWidget);
    expect(find.text('Elenca le sedi.'), findsOneWidget);
    expect(find.textContaining('riga 2: manca il corpo'), findsOneWidget);
    await tester.ensureVisible(find.text('Metti nell\'editor'));
    await tester.tap(find.text('Metti nell\'editor'));
    await _attendi(tester);
    await tester.tap(find.widgetWithText(FilledButton, 'Conferma'));
    await _attendi(tester);
    expect(tester.widget<TextField>(find.descendant(of: find.byType(CampoCodice), matching: find.byType(TextField))).controller!.text, startsWith('procedura mia.bozza'));
  });

  testWidgets('a capo l\'editor tiene il rientro e lo aumenta nei blocchi', (tester) async {
    final testo = ControlloreMacro(text: 'se vero');
    addTearDown(testo.dispose);
    final fuoco = FocusNode();
    addTearDown(fuoco.dispose);
    await tester.pumpWidget(MaterialApp(home: Scaffold(body: CampoCodice(controllo: testo, focus: fuoco))));
    await tester.showKeyboard(find.byType(TextField));
    tester.testTextInput.updateEditingValue(const TextEditingValue(text: 'se vero\n', selection: TextSelection.collapsed(offset: 8)));
    await tester.pump();
    expect(testo.text, 'se vero\n  ');
    expect(testo.selection.baseOffset, 10);
  });
}
