import 'dart:convert';

import 'package:flutter/gestures.dart';
import 'package:flutter/services.dart';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/stato/auth_state.dart';
import 'package:atti_pa/ui/admin/gruppi.dart';
import 'package:atti_pa/ui/contratti/contratti_page.dart';
import 'package:atti_pa/ui/home_shell.dart';
import 'package:atti_pa/ui/patrimonio/patrimonio_page.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

http.Response _json(Object? corpo, [int stato = 200]) =>
    http.Response(jsonEncode(corpo), stato, headers: {'content-type': 'application/json'});

/// Le voci memorizzate: schede e principali senza schede.
final _foglie = [
  for (final v in vociMenu)
    if (!v.isPrincipale || schedeDi(v.chiave).isEmpty) v.chiave,
];

Map<String, dynamic> _gruppo(String id, String codice, String nome, String permesso, {int utenti = 0}) => {
      'id': id, 'codice': codice, 'nome': nome, 'ordine': 0, 'predefinito': true,
      'bloccato': codice == 'ADMIN', 'ruoli_fissi': codice == 'ADMIN' || codice == 'VISITATORI',
      'eliminabile': codice != 'ADMIN' && codice != 'VISITATORI',
      'ruoli': codice == 'ADMIN' ? ['ADMIN'] : <String>[], 'utenti': utenti,
      'voci': {for (final k in _foglie) k: permesso},
    }; // fmt: skip

/// Server finto della pagina Gruppi: applica i PUT come l'API (una principale vale per tutte
/// le sue schede) e registra le richieste.
class _Server {
  final gruppi = [
    _gruppo('g-admin', 'ADMIN', 'Admin', 'usa', utenti: 1),
    _gruppo('g-tec', 'TECNICI', 'Tecnici', 'mostra', utenti: 2),
    _gruppo('g-vis', 'VISITATORI', 'Visitatori', 'mostra', utenti: 3),
  ];
  final richieste = <String>[];
  final corpi = <Map<String, dynamic>>[];

  Future<http.Response> call(http.Request r) async {
    richieste.add('${r.method} ${r.url.path}${r.url.hasQuery ? '?${r.url.query}' : ''}');
    if (r.method == 'GET' && r.url.path == '/api/v1/amministrazione/gruppi') {
      return _json({
        'voci': [for (final v in vociMenu) {'chiave': v.chiave, 'etichetta': v.etichetta, 'principale': v.principale}],
        'permessi': ['usa', 'mostra', 'inattivo'],
        'ruoli': ['REDATTORE', 'ADMIN'],
        'gruppi': gruppi,
      });
    }
    if (r.method == 'POST' && r.url.path == '/api/v1/amministrazione/gruppi') {
      final corpo = jsonDecode(r.body) as Map<String, dynamic>;
      corpi.add(corpo);
      final da = gruppi.firstWhere((g) => g['id'] == corpo['copia_da'], orElse: () => gruppi.last);
      final nuovo = _gruppo('g-nuovo', 'NUOVO', corpo['nome'] as String, 'mostra')
        ..['predefinito'] = false
        ..['eliminabile'] = true
        ..['ruoli_fissi'] = false
        ..['voci'] = Map<String, dynamic>.from(da['voci'] as Map);
      gruppi.insert(gruppi.length - 1, nuovo);
      return _json(nuovo, 201);
    }
    final id = r.url.pathSegments.last;
    final g = gruppi.firstWhere((g) => g['id'] == id);
    if (r.method == 'PUT') {
      final corpo = jsonDecode(r.body) as Map<String, dynamic>;
      corpi.add(corpo);
      final voci = Map<String, dynamic>.from(g['voci'] as Map);
      for (final e in (corpo['voci'] as Map<String, dynamic>).entries) {
        final schede = schedeDi(e.key);
        // come l'API: una principale porta con sé le schede e la sua riga «Macro»
        for (final k in schede.isEmpty ? [e.key] : [for (final v in vociMenu) if (v.principale == e.key) v.chiave]) {
          voci[k] = e.value;
        }
      }
      g['voci'] = voci;
      return _json(g);
    }
    if (r.method == 'DELETE') {
      gruppi.remove(g);
      return http.Response('', 204);
    }
    return _json(null, 404);
  }
}

Future<_Server> _apri(WidgetTester tester) async {
  tester.view.physicalSize = const Size(1600, 2400);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final server = _Server();
  await tester.pumpWidget(Provider<ApiClient>.value(
    value: ApiClient('http://prova', client: MockClient(server.call)),
    child: const MaterialApp(home: Scaffold(body: GruppiPage())),
  ));
  await tester.pumpAndSettle();
  return server;
}

Future<void> _scegli(WidgetTester tester, String cella, String valore) async {
  await tester.tap(find.byKey(Key(cella)));
  await tester.pumpAndSettle();
  await tester.tap(find.text(valore).last);
  await tester.pumpAndSettle();
}

String _testoCella(WidgetTester tester, String cella) {
  final testi = find.descendant(of: find.byKey(Key(cella)), matching: find.byType(Text));
  return tester.widget<Text>(testi.first).data!;
}

void main() {
  testWidgets('riga «Macro» in fondo a ogni voce: si cambia da sola, segue la voce e non la fa diventare «Misto»', (tester) async {
    final server = await _apri(tester);
    await tester.tap(find.text('Espandi tutto'));
    await tester.pumpAndSettle();
    for (final p in vociMenu.where((v) => v.isPrincipale && v.chiave != 'home')) {
      expect(find.byKey(Key('riga-${p.chiave}.macro')), findsOneWidget, reason: p.chiave);
      expect(vociMenu.where((v) => v.principale == p.chiave).last.chiave, '${p.chiave}.macro');
    }
    expect(find.byKey(const Key('riga-home.macro')), findsNothing);
    expect(find.text('Patrimonio (${schedeDi('patrimonio').length})'), findsOneWidget);
    final prima = _testoCella(tester, 'cella-TECNICI-patrimonio');
    await _scegli(tester, 'cella-TECNICI-patrimonio.macro', 'Inattivo');
    expect(server.corpi.last, {'voci': {'patrimonio.macro': 'inattivo'}});
    expect(_testoCella(tester, 'cella-TECNICI-patrimonio.macro'), 'Inattivo');
    expect(_testoCella(tester, 'cella-TECNICI-patrimonio'), prima);
    await _scegli(tester, 'cella-TECNICI-patrimonio', 'Usa');
    expect(_testoCella(tester, 'cella-TECNICI-patrimonio.macro'), 'Usa');
    expect(tester.takeException(), isNull);
  });

  testWidgets('gruppi in colonna, voci principali in riga, espandi e comprimi tutto', (tester) async {
    await _apri(tester);
    // colonne: i gruppi, nell'ordine
    final x = [for (final c in ['ADMIN', 'TECNICI', 'VISITATORI']) tester.getTopLeft(find.byKey(Key('gruppo-$c'))).dx];
    expect(x[0] < x[1] && x[1] < x[2], isTrue);
    // righe: le voci del menu verticale, compresse
    for (final p in vociMenu.where((v) => v.isPrincipale)) {
      expect(find.byKey(Key('riga-${p.chiave}')), findsOneWidget, reason: p.chiave);
    }
    expect(find.byKey(const Key('riga-patrimonio.sedi')), findsNothing);
    expect(find.text('Guida'), findsNothing); // non è una funzione
    expect(find.textContaining('Guida'), findsNothing);

    await tester.tap(find.text('Espandi tutto'));
    await tester.pumpAndSettle();
    for (final s in vociMenu.where((v) => !v.isPrincipale)) {
      expect(find.byKey(Key('riga-${s.chiave}')), findsOneWidget, reason: s.chiave);
    }
    expect(find.text('Guida'), findsNothing);

    await tester.tap(find.text('Comprimi tutto'));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('riga-patrimonio.sedi')), findsNothing);

    // una voce sola si apre con un clic sulla riga
    await tester.tap(find.text('Patrimonio (9)'));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('riga-patrimonio.sedi')), findsOneWidget);
    expect(find.byKey(const Key('riga-contratti.operatori')), findsNothing);
  });

  testWidgets('la riga principale vale per tutte le schede; schede diverse: «Misto»', (tester) async {
    final server = await _apri(tester);
    await tester.tap(find.text('Espandi tutto'));
    await tester.pumpAndSettle();

    await _scegli(tester, 'cella-TECNICI-patrimonio', 'Inattivo');
    expect(server.corpi.last, {
      'voci': {'patrimonio': 'inattivo'},
    });
    for (final s in schedeDi('patrimonio')) {
      expect(_testoCella(tester, 'cella-TECNICI-${s.chiave}'), 'Inattivo', reason: s.chiave);
    }
    expect(_testoCella(tester, 'cella-TECNICI-patrimonio'), 'Inattivo');
    expect(_testoCella(tester, 'cella-VISITATORI-patrimonio.sedi'), 'Mostra'); // solo quel gruppo

    // una scheda diversa: la principale diventa «Misto»
    await _scegli(tester, 'cella-TECNICI-patrimonio.sedi', 'Usa');
    expect(server.corpi.last, {
      'voci': {'patrimonio.sedi': 'usa'},
    });
    expect(_testoCella(tester, 'cella-TECNICI-patrimonio'), 'Misto');

    // Admin: celle fisse, senza menu
    expect(find.byKey(const Key('cella-ADMIN-patrimonio')), findsNothing);
  });

  testWidgets('un gruppo con utenti si elimina spostandoli (proposto Visitatori)', (tester) async {
    final server = await _apri(tester);
    await tester.tap(find.byKey(const Key('azioni-TECNICI')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Elimina il gruppo…'));
    await tester.pumpAndSettle();
    expect(find.textContaining('ha 2 utenti'), findsOneWidget);
    expect(find.widgetWithText(DropdownButtonFormField<String>, 'Visitatori'), findsOneWidget);
    await tester.tap(find.text('Sposta ed elimina'));
    await tester.pumpAndSettle();
    expect(server.richieste, contains('DELETE /api/v1/amministrazione/gruppi/g-tec?sposta_in=g-vis'));
    expect(find.byKey(const Key('gruppo-TECNICI')), findsNothing);

    // Admin e Visitatori non si eliminano
    await tester.tap(find.byKey(const Key('azioni-VISITATORI')));
    await tester.pumpAndSettle();
    final voce = tester.widget<PopupMenuItem<String>>(find.widgetWithText(PopupMenuItem<String>, 'Elimina (non si può: gruppo di sistema)'));
    expect(voce.enabled, isFalse);
  });

  group('il menu segue i permessi del gruppo', () {
    Utente utente({required List<String> ruoli, required Map<String, String> voci}) => Utente.daJson({
          'id': 'u1',
          'username': 'prova',
          'nome_completo': 'Utente di prova',
          'ruoli': ruoli,
          'gruppo': {'id': 'g', 'codice': 'TECNICI', 'nome': 'Tecnici'},
          'voci': voci,
          'ente': {'codice': 'prova', 'nome': 'Ente di prova', 'moduli': ['redazione']},
        });

    Map<String, String> tutte(String p) => {for (final k in _foglie) k: p};

    Future<void> apriShell(WidgetTester tester, Utente u) async {
      // larga: con Nuovi affidamenti e Assistenti le schede di Contratti nel carattere dei test
      // (Ahem, circa il doppio di Roboto) non ci starebbero e resterebbero le sole icone
      tester.view.physicalSize = const Size(2600, 1300);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      final api = ApiClient('http://api.test', client: MockClient((r) async => _json(const [])));
      final auth = AuthState(api)
        ..utente = u
        ..stato = StatoAuth.autenticato;
      await tester.pumpWidget(MultiProvider(
        providers: [
          Provider<ApiClient>.value(value: api),
          ChangeNotifierProvider<AuthState>.value(value: auth),
        ],
        child: MaterialApp(home: HomeShell(utente: u)),
      ));
      await tester.pumpAndSettle();
    }

    Finder nelMenu(String voce) => find.descendant(of: find.byType(MenuLaterale), matching: find.text(voce));

    test('permessi delle principali: il più ampio fra le schede', () {
      final u = utente(ruoli: const [], voci: {...tutte('inattivo'), 'contratti.operatori': 'mostra'});
      expect(u.permessoVoce('contratti'), 'mostra');
      expect(u.vedeVoce('patrimonio'), isFalse);
      expect(u.vedeScheda('contratti', 'Operatori'), isTrue);
      expect(u.solaLetturaScheda('contratti', 'Operatori'), isTrue);
      expect(u.vedeScheda('contratti', 'Codici'), isFalse);
      // l'amministratore vede sempre tutto
      final admin = utente(ruoli: const ['ADMIN'], voci: tutte('inattivo'));
      expect(admin.permessoVoce('patrimonio.sedi'), 'usa');
      // API precedente alle schede (solo le principali): le schede seguono la principale
      final vecchia = utente(ruoli: const [], voci: {'contratti': 'usa', 'patrimonio': 'inattivo'});
      expect((vecchia.permessoVoce('contratti.codici'), vecchia.vedeVoce('patrimonio')), ('usa', false));
    });

    testWidgets('voci e schede «Inattivo» non compaiono per un utente non amministratore', (tester) async {
      final u = utente(ruoli: const ['REDATTORE'], voci: {
        ...tutte('mostra'),
        for (final s in schedeDi('patrimonio')) s.chiave: 'inattivo', // nessuna scheda: niente voce
        'energia': 'inattivo',
        'contratti.codici': 'inattivo',
        'contratti.categorie': 'inattivo',
        'atti.fasi': 'inattivo',
        'amministrazione.rup': 'inattivo',
      });
      await apriShell(tester, u);
      expect(nelMenu('Patrimonio'), findsNothing);
      expect(nelMenu('Energia'), findsNothing);
      expect(nelMenu('Manutenzione'), findsOneWidget);
      expect(nelMenu('Amministrazione'), findsNothing); // solo admin, o chi vede la scheda RUP (23/12/2026)

      await tester.tap(nelMenu('Contratti'));
      await tester.pumpAndSettle();
      expect(find.widgetWithText(Tab, 'Operatori'), findsOneWidget);
      expect(find.widgetWithText(Tab, 'Codici'), findsNothing);
      expect(find.widgetWithText(Tab, 'Categorie'), findsNothing);

      await tester.tap(nelMenu('Atti'));
      await tester.pumpAndSettle();
      expect(find.widgetWithText(Tab, 'I miei atti'), findsOneWidget);
      expect(find.widgetWithText(Tab, 'Fasi'), findsNothing);
    });

    testWidgets('l\'amministratore vede tutto anche con le voci a «Inattivo»', (tester) async {
      await apriShell(tester, utente(ruoli: const ['ADMIN'], voci: tutte('inattivo')));
      for (final v in ['Patrimonio', 'Contratti', 'Energia', 'Archivi', 'Amministrazione']) {
        expect(nelMenu(v), findsOneWidget, reason: v);
      }
    });

    testWidgets('Patrimonio: solo le schede visibili', (tester) async {
      tester.view.physicalSize = const Size(1600, 900);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      final u = utente(ruoli: const [], voci: {
        ...tutte('inattivo'),
        'patrimonio.rendicontazioni': 'mostra',
        'patrimonio.ambiti': 'mostra',
      });
      final api = ApiClient('http://api.test', client: MockClient((r) async => _json({})));
      final auth = AuthState(api)..utente = u;
      await tester.pumpWidget(MultiProvider(
        providers: [
          Provider<ApiClient>.value(value: api),
          ChangeNotifierProvider<AuthState>.value(value: auth),
        ],
        child: const MaterialApp(home: Scaffold(body: PatrimonioPage())),
      ));
      await tester.pump();
      expect(find.widgetWithText(Tab, 'Rendicontazioni'), findsOneWidget);
      expect(find.widgetWithText(Tab, 'Ambiti'), findsOneWidget);
      expect(find.widgetWithText(Tab, 'Mappa'), findsNothing);
      expect(find.widgetWithText(Tab, 'Sedi'), findsNothing);
    });
  });

  test('le schede delle pagine sono tutte in vociMenu (una scheda nuova vuole la sua riga)', () {
    final contratti = {for (final s in schedeDi('contratti')) if (!vociSoloPermesso.contains(s.chiave)) s.etichetta};
    expect(ContrattiPage.schede.toSet(), contratti);
    expect({for (final v in PatrimonioPage.voci) v.$2}, {for (final s in schedeDi('patrimonio')) s.etichetta});
    expect(vociMenu.where((v) => v.etichetta == 'Guida'), isEmpty);
    expect({for (final v in vociMenu) v.chiave}.length, vociMenu.length);
  });

  testWidgets('pulsanti generali: clic e rettangolo trascinato su voci e gruppi; Esc per uscire', (tester) async {
    final server = await _apri(tester);
    final principali = vociMenu.where((v) => v.isPrincipale).toList();
    final (a, b) = (principali[1].chiave, principali[2].chiave);
    await tester.tap(find.byKey(const Key('pennello-inattivo')));
    await tester.pumpAndSettle();
    expect(find.textContaining('Modalità «Inattivo»'), findsOneWidget);
    // un clic su una cella
    await tester.tap(find.byKey(Key('cella-TECNICI-$a')));
    await tester.pumpAndSettle();
    expect(server.corpi.last, {
      'voci': {a: 'inattivo'},
    });
    expect(_testoCella(tester, 'cella-TECNICI-$a'), 'Inattivo');
    expect(_testoCella(tester, 'cella-VISITATORI-$a'), 'Mostra');
    // «Usa» trascinando da Admin/a a Visitatori/b: due voci per due gruppi, Admin escluso
    await tester.tap(find.byKey(const Key('pennello-usa')));
    await tester.pumpAndSettle();
    server.corpi.clear();
    final mouse = await tester.createGesture(kind: PointerDeviceKind.mouse);
    await mouse.addPointer(location: tester.getCenter(find.byKey(Key('cella-ADMIN-$a'))));
    await tester.pump();
    await mouse.down(tester.getCenter(find.byKey(Key('cella-ADMIN-$a'))));
    await tester.pump();
    await mouse.moveTo(tester.getCenter(find.byKey(Key('cella-TECNICI-$b'))));
    await tester.pump();
    await mouse.moveTo(tester.getCenter(find.byKey(Key('cella-VISITATORI-$b'))));
    await tester.pump();
    await mouse.up();
    await tester.pumpAndSettle();
    expect(server.corpi.length, 2, reason: '${server.corpi}');
    for (final c in server.corpi) {
      expect(c, {
        'voci': {a: 'usa', b: 'usa'},
      });
    }
    for (final g in ['TECNICI', 'VISITATORI']) {
      for (final v in [a, b]) {
        expect(_testoCella(tester, 'cella-$g-$v'), 'Usa', reason: '$g $v');
      }
    }
    expect(server.richieste.where((r) => r.contains('g-admin') && r.startsWith('PUT')), isEmpty);
    // Esc: di nuovo il menu a tendina
    await tester.sendKeyEvent(LogicalKeyboardKey.escape);
    await tester.pumpAndSettle();
    expect(find.textContaining('Modalità «Usa»'), findsNothing);
    expect(find.byKey(const Key('cella-ADMIN-patrimonio')), findsNothing); // Admin di nuovo senza menu
  });

  testWidgets('menu del gruppo: duplica e svuota (con conferma)', (tester) async {
    final server = await _apri(tester);
    await tester.tap(find.byKey(const Key('azioni-TECNICI')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Duplica…'));
    await tester.pumpAndSettle();
    expect(find.text('Duplica Tecnici'), findsOneWidget);
    expect(find.widgetWithText(TextField, 'Copia di Tecnici'), findsOneWidget);
    await tester.tap(find.text('Salva'));
    await tester.pumpAndSettle();
    expect(server.corpi.last, {'nome': 'Copia di Tecnici', 'copia_da': 'g-tec'});
    expect(find.byKey(const Key('gruppo-NUOVO')), findsOneWidget);
    // svuota: si annulla, poi si conferma
    await tester.tap(find.byKey(const Key('azioni-TECNICI')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Svuota…'));
    await tester.pumpAndSettle();
    expect(find.textContaining('passano a «Inattivo»'), findsOneWidget);
    await tester.tap(find.text('Annulla'));
    await tester.pumpAndSettle();
    final prima = server.corpi.length;
    expect(server.corpi.length, prima);
    await tester.tap(find.byKey(const Key('azioni-TECNICI')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Svuota…'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Conferma').last);
    await tester.pumpAndSettle();
    final voci = (server.corpi.last['voci'] as Map).cast<String, dynamic>();
    expect(voci.keys.toSet(), {for (final p in vociMenu.where((v) => v.isPrincipale)) p.chiave});
    expect(voci.values.toSet(), {'inattivo'});
    expect(_testoCella(tester, 'cella-TECNICI-patrimonio'), 'Inattivo');
    // Admin: svuota non disponibile
    await tester.tap(find.byKey(const Key('azioni-ADMIN')));
    await tester.pumpAndSettle();
    expect(find.text('Svuota (non si può: Admin ha sempre tutto)'), findsOneWidget);
  });
}
