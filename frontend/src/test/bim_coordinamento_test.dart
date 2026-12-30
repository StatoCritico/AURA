import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/stato/auth_state.dart';
import 'package:atti_pa/ui/bim/matrici.dart';
import 'package:atti_pa/ui/bim/segnalazioni.dart';
import 'package:atti_pa/ui/bim/stato_bim.dart';
import 'package:atti_pa/ui/bim/verifica.dart';
import 'package:atti_pa/ui/bim/vista_bim.dart';
import 'package:atti_pa/ui/permessi.dart';
import 'package:atti_pa/ui/scarica_tabella.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// BIM, coordinamento (25/12/2026): interferenze raggruppate, gruppi e matrici, ricontrollo, solo ciò che è cambiato, con
/// l'API finta (campi di api/src/routers/bim_coordinamento.py), sul computer e a 360 px.

http.Response _json(Object? corpo, [int stato = 200]) =>
    http.Response.bytes(utf8.encode(jsonEncode(corpo)), stato, headers: {'content-type': 'application/json'});

Map<String, Object?> _lato(int modello, String versione, String guid, String classe, String nome) =>
    {'modello': modello, 'versione': versione, 'guid': guid, 'classe': classe, 'nome': nome};

class _Server {
  final richieste = <String>[];
  final corpi = <String, Object?>{};
  bool vuoto = false;
  String versioneVecchia = 'v2';
  String ricontrollo = 'assente'; // poi in_coda, pronto
  int letture = 0;

  final esiti = [
    for (var i = 0; i < 3; i++)
      {'chiave': 'k$i', 'tipo': 'rigido', 'distanza_mm': -30 - i, 'stato': 'nuovo', 'nota': null, 'segnalazione_id': null,
        'a': _lato(0, 'v2', 'M$i'.padRight(22, 'm'), 'IfcWall', 'Parete $i'), 'b': _lato(1, 'v3', 'T'.padRight(22, 't'), 'IfcPipeSegment', 'Tubo')},
    {'chiave': 'k9', 'tipo': 'rigido', 'distanza_mm': -5, 'stato': 'accettato', 'nota': null, 'segnalazione_id': null, 'riportata': true,
      'a': _lato(0, 'v2', 'M9'.padRight(22, 'm'), 'IfcWall', 'Parete 9'), 'b': _lato(1, 'v3', 'U'.padRight(22, 't'), 'IfcPipeSegment', 'Tubo 2')},
  ]; // fmt: skip

  final gruppi = <Map<String, Object?>>[
    {'id': 'g1', 'titolo': 'Pareti REI 120', 'modelli': ['m1'], 'titoli_modelli': ['Architettonico'], 'modo': 'tutti', 'condivisa': true, 'mia': true,
      'modificabile': true, 'creato_da': 'tecnico', 'sede_id': 7, 'filtri': [{'campo': 'pset.Pset_WallCommon.FireRating', 'op': '=', 'valore': 'REI 120'}]},
    {'id': 'g2', 'titolo': 'Tubi', 'modelli': ['m2'], 'titoli_modelli': [null], 'modo': 'tutti', 'condivisa': true, 'mia': false, 'modificabile': false,
      'creato_da': 'collega', 'sede_id': 7, 'filtri': <Object>[]},
  ]; // fmt: skip

  Map<String, Object?> get matrice => {
        'id': 'x1', 'titolo': 'Coordinamento', 'sede_id': 7, 'condivisa': true, 'mia': true, 'modificabile': true, 'creato_da': 'tecnico',
        'tipo': 'rigido', 'tolleranza_mm': 10.0, 'distanza_mm': 0.0, 'coppie': [
          {'id': 'c1', 'a': 'g1', 'b': 'g2', 'tipo': null, 'tolleranza_mm': null, 'distanza_mm': null, 'titolo_a': 'Pareti REI 120', 'titolo_b': 'Tubi',
            'controllo': {'stato': 'pronto', 'errore': null, 'controlli': 2, 'ultimo': {'verifica_id': 'q1', 'data': '2026-12-25T10:00:00',
              'trovati': 40, 'nuovi': 3, 'da_guardare': 12, 'spariti': 1, 'parziale': false, 'versioni': ['v2', 'v3']}}},
          {'id': 'c2', 'a': 'g2', 'b': 'g2', 'tipo': 'distanza', 'tolleranza_mm': null, 'distanza_mm': 50.0, 'titolo_a': 'Tubi', 'titolo_b': 'Tubi',
            'controllo': null},
        ],
      }; // fmt: skip

  Map<String, Object?> _ricontrollo() => {
        'id': 'r1', 'stato': ricontrollo, 'errore': null, 'finita_il': '2026-12-25T11:00:00', 'versioni': ['v2', 'v3'],
        'riepilogo': ricontrollo != 'pronto' ? null : {'interferenze': 2, 'risolte': 2, 'presenti': 0, 'assenti': 0, 'non_verificabili': 0, 'proposta': 'chiudi',
          'versioni_nuove': true, 'modelli': [{'versione': 'v3', 'titolo': 'Impianti', 'da': 1, 'a': 2}]},
        'esiti': ricontrollo != 'pronto' ? <Object>[] : [
          for (final k in ['k0', 'k1'])
            {'chiave': k, 'esito': 'risolta', 'testo': 'non c\'è più', 'prima_mm': -30, 'distanza_mm': null, 'a': {'nome': 'Parete $k'}, 'b': {'nome': 'Tubo'}},
        ],
      }; // fmt: skip

  Future<http.Response> call(http.Request r) async {
    final p = r.url.path.replaceFirst('/api/v1/bim', '');
    final chiave = '${r.method} $p';
    richieste.add('$chiave${r.url.hasQuery ? '?${Uri.decodeQueryComponent(r.url.query)}' : ''}');
    if (r.method != 'GET' && r.body.isNotEmpty) corpi[chiave] = jsonDecode(r.body);
    Map<String, Object?> versione(String id, int n) => {'id': id, 'numero': n, 'stato': 'pronto', 'creato_il': '2026-12-20T10:00:00',
      'statistiche': {'classi': {'IfcWall': 3}}}; // fmt: skip
    switch (chiave) {
      case 'GET /modelli':
        return _json([
          {'id': 'm1', 'titolo': 'Architettonico', 'disciplina': 'architettonico', 'sede_id': 7, 'versioni': [versione('v2', 2), versione('v1', 1)]},
          {'id': 'm2', 'titolo': 'Impianti', 'disciplina': 'meccanico', 'sede_id': 7, 'versioni': [versione('v3', 1)]},
        ]);
      case 'GET /versioni/v2/campi':
        return _json({'classi': {'IfcWall': 3}, 'piani': {'Piano terra': 3}, 'materiali': <String, Object>{},
          'pset': {'Pset_WallCommon': ['FireRating', 'IsExternal']}, 'quantita': ['NetVolume']}); // fmt: skip
      case 'GET /gruppi':
        return _json(vuoto ? <Object>[] : gruppi);
      case 'GET /matrici':
        return _json(vuoto ? <Object>[] : [matrice]);
      case 'GET /matrici/x1/coppie/c1/controlli':
        return _json([
          {'id': 'q1', 'stato': 'pronto', 'versioni': ['v2', 'v3'], 'finita_il': '2026-12-25T10:00:00', 'origine': 'automazione', 'creato_da': null,
            'riepilogo': {'trovati': 40, 'nuovi': 3, 'spariti': 1}},
          {'id': 'q7', 'stato': 'errore', 'errore': 'servizio fermo', 'versioni': ['v2', 'v3'], 'creato_il': '2026-12-24T10:00:00', 'origine': 'utente'},
          {'id': 'q8', 'stato': 'pronto', 'versioni': ['v1', 'v3'], 'finita_il': '2026-12-23T10:00:00', 'origine': 'utente', 'riepilogo': {'trovati': 38}},
        ]); // fmt: skip
      case 'GET /verifiche/q8':
        return _json({'id': 'q8', 'tipo': 'clash', 'titolo': 'Vecchio controllo', 'versioni': ['v1', 'v3'], 'stato': 'pronto', 'esiti': esiti, 'riepilogo': <String, Object>{}});
      case 'POST /gruppi/anteprima':
        return _json({'totale': 2, 'con_geometria': 1, 'classi': [{'classe': 'IfcWall', 'conteggio': 2}], 'esempi': <Object>[],
          'modelli': [{'id': 'm1', 'titolo': 'Architettonico', 'versione': 'v2', 'numero': 2, 'elementi': 2}]}); // fmt: skip
      case 'POST /matrici/x1/controlla':
        return _json({'verifiche': ['q5'], 'saltate': [{'coppia': 'c2', 'nome': 'Tubi / Tubi', 'motivo': 'niente di cambiato dall\'ultimo controllo'}]}, 202);
      case 'GET /verifiche':
        return _json([
          {'id': 'q1', 'tipo': 'clash', 'titolo': 'Pareti e tubi', 'sede_id': 7, 'versioni': ['v1', 'v3'], 'stato': 'pronto',
            'parametri': {'tipo': 'rigido', 'riprende': 'q0', 'cambiate_da': {'v1': 'v0'}}, 'riepilogo': {'trovati': 4}},
        ]); // fmt: skip
      case 'GET /verifiche/q1':
        return _json({'id': 'q1', 'tipo': 'clash', 'titolo': 'Pareti e tubi', 'versioni': [versioneVecchia, 'v3'], 'stato': 'pronto', 'esiti': esiti,
          'parametri': {'tipo': 'rigido', 'riprende': 'q0', 'cambiate_da': {'v1': 'v0'}},
          'riepilogo': {'trovati': 4, 'riprovate': 3, 'riportate': 1, 'elementi_cambiati': 2, 'avvisi': ['1 modelli dei gruppi non hanno una versione pronta']}}); // fmt: skip
      case 'GET /verifiche/q1/gruppi':
        final stato = r.url.queryParameters['stato'];
        return _json({'criterio': r.url.queryParameters['criterio'], 'totale': 4, 'gruppi': [
          {'id': 'gr1', 'titolo': 'IfcPipeSegment Tubo', 'conteggio': 3, 'chiavi': ['k0', 'k1', 'k2'], 'stati': {'nuovo': 3}, 'segnalazioni': <Object>[],
            'peggiore_mm': -32, 'elemento': {'guid': 'T'.padRight(22, 't')}},
          if (stato == null)
            {'id': 'gr2', 'titolo': 'IfcWall Parete 9', 'conteggio': 1, 'chiavi': ['k9'], 'stati': {'accettato': 1}, 'segnalazioni': ['s1'], 'peggiore_mm': -5,
              'elemento': {'guid': 'M9'.padRight(22, 'm')}},
        ]}); // fmt: skip
      case 'POST /verifiche/q1/segnalazioni':
        return _json({'create': [{'id': 's9', 'numero': 9}], 'gia_presenti': <Object>[]}, 201);
      case 'GET /segnalazioni':
        return _json([{'id': 's1', 'numero': 1, 'titolo': '2 interferenze: Tubo', 'stato': 'Aperta', 'origine': 'clash', 'versioni': ['v3']}]);
      case 'GET /segnalazioni/s1' || 'PATCH /segnalazioni/s1':
        return _json({'id': 's1', 'numero': 1, 'titolo': '2 interferenze: Tubo', 'stato': 'Aperta', 'origine': 'clash', 'versioni': ['v3'],
          'viste': <Object>[], 'commenti': <Object>[]}); // fmt: skip
      case 'GET /segnalazioni/s1/ricontrolla':
        letture++;
        if (letture > 2 && ricontrollo == 'in_coda') ricontrollo = 'pronto';
        return _json({'interferenze': 2, 'ultimo': ricontrollo == 'assente' ? null : _ricontrollo()});
      case 'POST /segnalazioni/s1/ricontrolla' || 'POST /verifiche/q1/ricontrolla':
        ricontrollo = 'in_coda';
        return _json(_ricontrollo(), 202);
      case 'GET /ricontrolli/r1':
        ricontrollo = 'pronto';
        return _json(_ricontrollo());
      default:
        return r.url.path.endsWith('index.html') ? http.Response('<!doctype html>', 200) : _json(<String, Object?>{}, r.method == 'POST' ? 201 : 200);
    }
  }
}

Finder _k(String chiave) => find.byKey(ValueKey(chiave));

Future<(_Server, StatoBim)> _apri(WidgetTester tester, Widget pagina, {Size misura = const Size(1400, 1100), String permesso = 'usa', _Server? server}) async {
  tester.view.physicalSize = misura;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  addTearDown(PermessoScheda.azzera);
  final s = server ?? _Server();
  final api = ApiClient('http://prova', client: MockClient(s.call));
  final stato = StatoBim()
    ..scegliSede({'id': 7, 'codice': '1ABC', 'nome': 'Edificio'})
    ..apri(const [
      ModelloAperto(versione: 'v2', modello: 'm1', titolo: 'Architettonico', numero: 2),
      ModelloAperto(versione: 'v3', modello: 'm2', titolo: 'Impianti', numero: 1),
    ]);
  final utente = Utente.daJson({
    'id': 'u1', 'username': 'tecnico', 'nome_completo': 'Tecnico', 'ruoli': <String>[], 'voci': {for (final x in schedeDi('bim')) x.chiave: permesso},
    'ente': {'codice': 'prova', 'nome': 'Ente di prova', 'moduli': <String>[]},
  }); // fmt: skip
  await tester.pumpWidget(MultiProvider(
    providers: [
      Provider<ApiClient>.value(value: api),
      ChangeNotifierProvider<AuthState>(create: (_) => AuthState(api)..utente = utente),
      ChangeNotifierProvider<StatoBim>.value(value: stato),
    ],
    child: MaterialApp(home: Scaffold(body: PermessoScheda(soloConsultazione: permesso == 'mostra', child: pagina))),
  ));
  await tester.pumpAndSettle();
  return (s, stato);
}

Future<void> _tocca(WidgetTester tester, Finder f) async {
  await tester.ensureVisible(f);
  await tester.pumpAndSettle();
  await tester.tap(f);
  await tester.pumpAndSettle();
}

/// Chiude la pagina, così i timer di chi aspetta il worker si fermano.
Future<void> _fine(WidgetTester tester) => tester.pumpWidget(const SizedBox());

void main() {
  group('interferenze raggruppate', () {
    testWidgets('per elemento: si vedono, si aprono, si evidenziano a due colori, una segnalazione sola', (tester) async {
      final c = ControlloVistaBim();
      final (server, _) = await _apri(tester, VerificaBim(controllo: c));
      await _tocca(tester, _k('verifica-q1'));
      expect(find.textContaining('1 riportate dal controllo di prima'), findsOneWidget);
      expect(find.textContaining('non hanno una versione pronta'), findsOneWidget);
      await _tocca(tester, _k('esiti-raggruppa'));
      await _tocca(tester, find.text('Per elemento in comune').last);
      expect(server.richieste.last, 'GET /verifiche/q1/gruppi?criterio=elemento&stato=nuovo');
      expect(find.text('IfcPipeSegment Tubo'), findsOneWidget);
      expect(find.text('3 interferenze · fino a 32 mm'), findsOneWidget);
      final tabelle = tester.widgetList<ScaricaTabella>(find.byType(ScaricaTabella)).map((t) => t.titolo);
      expect(tabelle, contains('Gruppi di interferenze'));
      await _tocca(tester, _k('gruppo-gr1'));
      final m = c.ultimo('evidenzia')!;
      expect((m['elementi'] as List).length, 4);
      expect([for (final g in m['gruppi']! as List) (g as List).length], [1, 3]);
      expect(((m['gruppi']! as List).first as List).single, {'versione': 'v3', 'guid': 'T'.padRight(22, 't')});
      expect(_k('esito-k1'), findsNothing);
      await _tocca(tester, _k('gruppo-apri-gr1'));
      expect(_k('esito-k1'), findsOneWidget);
      await _tocca(tester, _k('gruppo-azioni-gr1'));
      await _tocca(tester, find.text('Crea una segnalazione per il gruppo'));
      expect(server.corpi['POST /verifiche/q1/segnalazioni'], {
        'gruppi': [{'titolo': 'IfcPipeSegment Tubo', 'chiavi': ['k0', 'k1', 'k2']}],
      }); // fmt: skip
      // stato a tutto il gruppo, con una richiesta sola
      await _tocca(tester, _k('gruppo-azioni-gr1'));
      await _tocca(tester, find.text('Accetta tutte'));
      await tester.enterText(_k('esito-nota'), 'Fori previsti');
      await _tocca(tester, _k('modulo-salva'));
      expect(server.corpi['PUT /verifiche/q1/esiti'], {'chiavi': ['k0', 'k1', 'k2'], 'stato': 'accettato', 'nota': 'Fori previsti'}); // fmt: skip
      await _fine(tester);
    });

    testWidgets('vicinanza: la distanza si cambia; più esiti scelti si segnano e si ricontrollano insieme', (tester) async {
      final (server, _) = await _apri(tester, const VerificaBim());
      await _tocca(tester, _k('verifica-q1'));
      await _tocca(tester, _k('esiti-raggruppa'));
      await _tocca(tester, find.text('Per vicinanza').last);
      await tester.enterText(_k('gruppi-distanza'), '2,5');
      await tester.testTextInput.receiveAction(TextInputAction.done);
      await tester.pumpAndSettle();
      expect(server.richieste.last, contains('criterio=vicinanza&distanza_m=2.5'));
      await _tocca(tester, _k('esiti-raggruppa'));
      await _tocca(tester, find.text('Senza gruppi').last);
      for (final k in ['k0', 'k1']) {
        await _tocca(tester, find.descendant(of: _k('esito-$k'), matching: find.byType(Checkbox)));
      }
      await tester.tap(_k('esiti-ricontrolla'));
      // la rotellina gira: pumpAndSettle aspetterebbe la fine
      for (var i = 0; i < 5; i++) {
        await tester.pump(const Duration(milliseconds: 100));
      }
      expect(server.corpi['POST /verifiche/q1/ricontrolla'], {'chiavi': ['k0', 'k1']}); // fmt: skip
      expect(find.text('Ricontrollo in corso…'), findsOneWidget);
      await tester.pump(const Duration(seconds: 3));
      await tester.pumpAndSettle();
      expect(find.text('2 non ci sono più'), findsOneWidget);
      expect(server.corpi.containsKey('PUT /verifiche/q1/esiti'), isFalse); // non lo fa da solo
      await _tocca(tester, find.text('Segna come risolte'));
      expect(server.corpi['PUT /verifiche/q1/esiti'], {'chiavi': ['k0', 'k1'], 'stato': 'risolto'}); // fmt: skip
      await _fine(tester);
    });
  });

  group('solo ciò che è cambiato', () {
    testWidgets('ripeti: dalle versioni di quella verifica, con gli esiti di prima', (tester) async {
      final (server, _) = await _apri(tester, const VerificaBim(), server: _Server()..versioneVecchia = 'v1');
      await _tocca(tester, _k('verifica-q1'));
      await _tocca(tester, _k('esiti-cambiati'));
      final corpo = server.corpi['POST /verifiche']! as Map;
      expect(corpo['versioni'], ['v2', 'v3']);
      expect(corpo['riprende'], 'q1');
      expect(corpo['parametri'], {'tipo': 'rigido', 'cambiate_da': {'v2': 'v1'}}); // fmt: skip
      await _fine(tester);
    });

    testWidgets('verifica nuova: rispetto a quale versione', (tester) async {
      final (server, _) = await _apri(tester, const VerificaBim());
      await _tocca(tester, _k('verifica-nuova'));
      await _tocca(tester, find.text('Interferenze fra elementi'));
      await _tocca(tester, _k('clash-cambiati'));
      expect(find.text('Architettonico: confronta la v2 con'), findsOneWidget);
      await _tocca(tester, _k('modulo-salva'));
      expect(((server.corpi['POST /verifiche']! as Map)['parametri'] as Map)['cambiate_da'], {'v2': 'v1'});
      await _fine(tester);
    });
  });

  group('gruppi e matrici', () {
    testWidgets('la matrice: numeri, controlla tutto, coppie saltate, esiti di una casella', (tester) async {
      final (server, _) = await _apri(tester, const MatriciBim());
      expect(_k('matrice-griglia'), findsOneWidget);
      expect(find.text('3 nuove / 40'), findsOneWidget);
      expect(find.text('12 da guardare'), findsOneWidget);
      expect(find.text('non eseguito'), findsOneWidget);
      expect(find.text('Elementi troppo vicini, a meno di 50 mm'), findsOneWidget);
      final t = tester.widgetList<ScaricaTabella>(find.byType(ScaricaTabella)).singleWhere((t) => t.titolo == 'Matrice Coordinamento');
      expect((await t.righe!()).first.sublist(0, 6), ['Pareti REI 120', 'Tubi', 'Elementi che si compenetrano, tolleranza 10 mm', 40, 3, 12]);
      await _tocca(tester, _k('matrice-cambiate'));
      expect(server.corpi['POST /matrici/x1/controlla'], {'cambiate': true});
      expect(find.text('Un controllo avviato, 1 no'), findsOneWidget);
      expect(find.text('Niente di cambiato dall\'ultimo controllo'), findsOneWidget);
      await _tocca(tester, find.text('Chiudi'));
      await _tocca(tester, _k('matrice-controlla'));
      expect(server.corpi['POST /matrici/x1/controlla'], {'cambiate': false});
      await _tocca(tester, find.text('Chiudi'));
      await _tocca(tester, _k('coppia-c1'));
      expect(server.richieste.last, startsWith('GET /verifiche/q1'));
      expect(_k('esito-k0'), findsOneWidget);
      await _tocca(tester, find.byTooltip('Torna alle verifiche'));
      expect(_k('matrice-griglia'), findsOneWidget);
      await _fine(tester);
    });

    testWidgets('modifica: una coppia tiene il suo id e i suoi criteri, un gruppo nuovo si prova con gli altri', (tester) async {
      final server = _Server();
      server.gruppi.add({...server.gruppi.first, 'id': 'g3', 'titolo': 'Travi'});
      await _apri(tester, const MatriciBim(), server: server);
      await _tocca(tester, _k('matrice-modifica'));
      await _tocca(tester, _k('matrice-gruppo-g3'));
      expect(find.text('4 controlli'), findsOneWidget);
      await _tocca(tester, _k('coppia-g1-g3'));
      await _tocca(tester, _k('modulo-salva'));
      expect((server.corpi['PATCH /matrici/x1']! as Map)['coppie'], [
        {'id': 'c1', 'a': 'g1', 'b': 'g2'},
        {'id': 'c2', 'a': 'g2', 'b': 'g2', 'tipo': 'distanza', 'distanza_mm': 50.0},
        {'a': 'g2', 'b': 'g3'},
      ]);
      await _fine(tester);
    });

    for (final (nome, misura) in [('computer', const Size(1400, 1100)), ('360 px', const Size(360, 760))]) {
      testWidgets('storico di una coppia: numeri, scarica, apre un controllo vecchio ($nome)', (tester) async {
        final (server, stato) = await _apri(tester, const MatriciBim(), misura: misura);
        expect(_k('storico-c2'), findsNothing); // mai controllata
        await _tocca(tester, _k('storico-c1'));
        expect(tester.takeException(), isNull);
        expect(find.text('40 in tutto · 3 nuove · 1 non ci sono più · avviato da solo'), findsOneWidget);
        expect(find.text('non riuscito: servizio fermo'), findsOneWidget);
        expect(find.text('38 in tutto · 38 nuove'), findsOneWidget);
        final t = tester.widgetList<ScaricaTabella>(find.byType(ScaricaTabella)).singleWhere((t) => t.titolo.startsWith('Storico'));
        expect((await t.righe!()).first.sublist(1, 4), [40, 3, 1]);
        await _tocca(tester, _k('controllo-q7')); // non riuscito: niente da aprire
        expect(find.text('Storico dei controlli'), findsOneWidget);
        await _tocca(tester, _k('controllo-q8'));
        expect(server.richieste, contains('GET /verifiche/q8'));
        expect([for (final m in stato.aperti) m.versione], ['v1', 'v3']);
        expect(find.text('Vecchio controllo'), findsOneWidget);
        expect(tester.takeException(), isNull);
        await _fine(tester);
      });

      testWidgets('la stessa coppia con due controlli diversi ($nome)', (tester) async {
        final (server, _) = await _apri(tester, const MatriciBim(), misura: misura);
        await _tocca(tester, _k('matrice-modifica'));
        await _tocca(tester, _k('altro-g1-g2'));
        await tester.enterText(find.widgetWithText(TextField, 'Distanza (mm)'), '80');
        await _tocca(tester, find.text('Fatto'));
        expect(find.text('Elementi troppo vicini, a meno di 80 mm'), findsOneWidget);
        expect(tester.takeException(), isNull);
        // lo stesso controllo due volte non si salva
        await _tocca(tester, _k('criteri-g1-g2-1'));
        await _tocca(tester, find.text('Elementi troppo vicini').last);
        await _tocca(tester, find.text('Come la matrice').last);
        await _tocca(tester, find.text('Fatto'));
        await _tocca(tester, _k('modulo-salva'));
        expect(find.textContaining('ci sono due controlli «Elementi che si compenetrano»'), findsOneWidget);
        await _tocca(tester, _k('criteri-g1-g2-1'));
        await _tocca(tester, find.text('Come la matrice').last);
        await _tocca(tester, find.text('Elementi troppo vicini').last);
        await _tocca(tester, find.text('Fatto'));
        await _tocca(tester, _k('modulo-salva'));
        expect((server.corpi['PATCH /matrici/x1']! as Map)['coppie'], [
          {'id': 'c1', 'a': 'g1', 'b': 'g2'},
          {'a': 'g1', 'b': 'g2', 'tipo': 'distanza', 'distanza_mm': 80.0},
          {'id': 'c2', 'a': 'g2', 'b': 'g2', 'tipo': 'distanza', 'distanza_mm': 50.0},
        ]);
        await _fine(tester);
      });

      testWidgets('verifica nuova con un gruppo salvato ($nome)', (tester) async {
        final (server, _) = await _apri(tester, const VerificaBim(), misura: misura);
        await _tocca(tester, _k('verifica-nuova'));
        await _tocca(tester, find.text('Interferenze fra elementi'));
        await _tocca(tester, _k('clash-salvato-A'));
        await _tocca(tester, find.text('Pareti REI 120').last);
        expect(find.text('Architettonico: Pset_WallCommon.FireRating è REI 120'), findsOneWidget);
        expect(_k('clash-A-0'), findsNothing);
        expect(_k('clash-B-0'), findsOneWidget);
        expect(tester.takeException(), isNull);
        await _tocca(tester, _k('modulo-salva'));
        final corpo = server.corpi['POST /verifiche']! as Map;
        expect(corpo['titolo'], 'Pareti REI 120 / Impianti');
        expect(corpo['versioni'], ['v2', 'v3']);
        expect((corpo['parametri'] as Map)['gruppi'], {
          'a': {'modelli': [0], 'filtro': {'classi': <Object>[]}, 'gruppo_id': 'g1', 'titolo': 'Pareti REI 120', 'modo': 'tutti',
            'filtri': [{'campo': 'pset.Pset_WallCommon.FireRating', 'op': '=', 'valore': 'REI 120'}]},
          'b': {'modelli': [1], 'filtro': {'classi': <Object>[]}},
        }); // fmt: skip
        await _fine(tester);
      });
    }

    testWidgets('gruppo nuovo: proprietà suggerite, quanti elementi prende, salva', (tester) async {
      final (server, _) = await _apri(tester, const MatriciBim());
      await _tocca(tester, find.text('Gruppi (2)'));
      expect(find.text('Architettonico · Pset_WallCommon.FireRating è REI 120'), findsOneWidget);
      expect(find.text('modello eliminato · tutti gli elementi'), findsOneWidget);
      await _tocca(tester, _k('gruppo-nuovo'));
      await tester.enterText(_k('gruppo-titolo'), 'Pareti');
      await _tocca(tester, _k('gruppo-modello-m1'));
      await _tocca(tester, find.text('Classe IFC'));
      await _tocca(tester, find.text('Proprietà').last);
      await tester.enterText(find.descendant(of: _k('filtro-nome-0-pset'), matching: find.byType(TextField)), 'fire');
      await tester.pumpAndSettle();
      await _tocca(tester, find.text('Pset_WallCommon.FireRating').last);
      await _tocca(tester, _k('gruppo-conta'));
      expect(find.textContaining('Scrivi il valore'), findsOneWidget);
      await tester.enterText(find.descendant(of: _k('filtro-valore-0-pset'), matching: find.byType(TextField)), 'REI 120');
      await _tocca(tester, _k('gruppo-conta'));
      expect(find.text('2 elementi'), findsOneWidget);
      expect(find.text('1 senza geometria: non entrano nei controlli.'), findsOneWidget);
      await _tocca(tester, _k('modulo-salva'));
      expect(server.corpi['POST /gruppi'], {
        'titolo': 'Pareti', 'condivisa': false, 'sede_id': 7, 'modelli': ['m1'], 'modo': 'tutti',
        'filtri': [{'campo': 'pset.Pset_WallCommon.FireRating', 'op': '=', 'valore': 'REI 120'}],
      }); // fmt: skip
      await _fine(tester);
    });

    for (final vuoto in [true, false]) {
      testWidgets('telefono da 360 px${vuoto ? ', ancora vuoto' : ''}', (tester) async {
        await _apri(tester, const MatriciBim(), misura: const Size(360, 760), server: _Server()..vuoto = vuoto);
        expect(tester.takeException(), isNull);
        expect(_k('matrice-griglia'), findsNothing);
        if (!vuoto) {
          expect(find.text('Pareti REI 120 / Tubi'), findsOneWidget);
          await _tocca(tester, _k('matrice-modifica'));
          expect(tester.takeException(), isNull);
          await _tocca(tester, find.text('Annulla'));
        }
        await _tocca(tester, find.textContaining('Gruppi ('));
        if (!vuoto) await _tocca(tester, _k('gruppo-salvato-g1'));
        expect(tester.takeException(), isNull);
        await _fine(tester);
      });
    }

    testWidgets('con «Mostra» si guarda e basta', (tester) async {
      final (server, _) = await _apri(tester, const MatriciBim(), permesso: 'mostra');
      expect(find.text('3 nuove / 40'), findsOneWidget);
      await tester.tap(_k('matrice-controlla'), warnIfMissed: false);
      await tester.pumpAndSettle();
      expect(server.corpi, isEmpty);
      await _fine(tester);
    });
  });

  testWidgets('segnalazione: ricontrolla, poi propone di chiudere e non lo fa da sola', (tester) async {
    final (server, _) = await _apri(tester, const SegnalazioniBim());
    await _tocca(tester, _k('segnalazione-s1'));
    expect(_k('ricontrolla'), findsOneWidget);
    await tester.tap(_k('ricontrolla-avvia'));
    for (var i = 0; i < 3; i++) {
      await tester.pump(const Duration(milliseconds: 100));
    }
    expect(find.text('Ricontrollo in corso…'), findsOneWidget);
    for (var i = 0; i < 3; i++) {
      await tester.pump(const Duration(seconds: 3));
      await tester.pumpAndSettle();
    }
    expect(find.text('2 non ci sono più'), findsOneWidget);
    expect(find.textContaining('Impianti v1 → v2'), findsOneWidget);
    expect(find.textContaining('chiudere la segnalazione?'), findsOneWidget);
    expect(server.corpi.containsKey('PATCH /segnalazioni/s1'), isFalse);
    await _tocca(tester, _k('ricontrolla-chiudi'));
    expect(server.corpi['PATCH /segnalazioni/s1'], {'stato': 'Chiusa'});
    await _fine(tester);
  });
}
