import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/stato/auth_state.dart';
import 'package:atti_pa/ui/bim/automazioni.dart';
import 'package:atti_pa/ui/bim/ids_archivio.dart';
import 'package:atti_pa/ui/bim/stato_bim.dart';
import 'package:atti_pa/ui/bim/verifiche_riquadro.dart';
import 'package:atti_pa/ui/permessi.dart';
import 'package:atti_pa/ui/scarica_tabella.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// BIM → Verifica progetto → IDS e Automazioni (25/12/2026) con l'API finta (campi di api/src/routers/bim_automazioni.py), sul
/// computer e su un telefono largo 360 px.

http.Response _json(Object? corpo, [int stato = 200]) =>
    http.Response.bytes(utf8.encode(jsonEncode(corpo)), stato, headers: {'content-type': 'application/json'});

const _sede = {'id': 7, 'codice': '1ABC', 'nome': 'Edificio di prova'};

const _specifiche = [
  {'nome': 'Muri REI', 'descrizione': 'Resistenza al fuoco', 'versioni_ifc': ['IFC4'], 'obbligo_testo': 'Deve esserci almeno un elemento',
    'si_applica_a': ['Classe Muro (IfcWall)'], 'richiede': ['Proprietà «FireRating» del gruppo «Pset_WallCommon» compilata'],
    'istruzioni': <String>[], 'problemi': <String>[], 'requisiti': ''},
  {'nome': 'Vincolo strano', 'descrizione': '', 'versioni_ifc': ['IFC4'], 'obbligo_testo': 'Vale per gli elementi che ci sono',
    'si_applica_a': ['Classe Porta (IfcDoor)'], 'richiede': <String>[], 'istruzioni': <String>[],
    'problemi': ['vincolo «totalDigits» non previsto'], 'requisiti': ''},
]; // fmt: skip

class _Server {
  final richieste = <String>[];
  final corpi = <String, Object?>{};
  bool vuoto = false;
  bool matrici = true;
  String statoEsecuzione = 'finita';

  Map<String, Object?> get esecuzione => {
        'id': 'e1', 'automazione_id': 'a1', 'versione_id': 'v2', 'origine': 'versione', 'stato': statoEsecuzione, 'problemi': 5, 'nuovi': 2,
        'errore': null, 'creato_da': null, 'creato_il': '2026-12-25T10:00:00', 'finita_il': '2026-12-25T10:05:00',
        'automazione': 'Ogni consegna', 'modello_id': 'm1', 'modello': 'Architettonico', 'versione': 2,
        'segnalazioni': [{'id': 's1', 'numero': 12, 'titolo': 'x', 'interferenze': 3}],
        'passi': [
          {'tipo': 'confronto', 'titolo': 'Confronto con la versione precedente', 'stato': 'fatto', 'esito': '1 aggiunti', 'verifiche': ['q0']},
          {'tipo': 'ids', 'titolo': 'IDS: Fuoco', 'stato': 'fatto', 'esito': '1 specifica superata', 'verifiche': ['q1']},
          {'tipo': 'matrice', 'titolo': 'Interferenze: matrice eliminata', 'stato': 'saltato', 'esito': 'La matrice è stata eliminata',
            'verifiche': <String>[]},
        ],
      }; // fmt: skip

  Future<http.Response> call(http.Request r) async {
    final p = r.url.path.replaceFirst('/api/v1/bim', '');
    final chiave = '${r.method} $p';
    richieste.add('$chiave${r.url.hasQuery ? '?${Uri.decodeQueryComponent(r.url.query)}' : ''}');
    if (r.body.isNotEmpty) corpi[chiave] = jsonDecode(r.body);
    Map<String, Object?> v(String id, int n, [String stato = 'pronto']) => {'id': id, 'numero': n, 'stato': stato, 'nome_file': 'a.ifc'};
    switch (chiave) {
      case 'GET /modelli':
        return _json([
          {'id': 'm1', 'titolo': 'Architettonico', 'disciplina': 'architettonico', 'versioni': [v('v3', 3, 'in_corso'), v('v2', 2), v('v1', 1)]},
          {'id': 'm2', 'titolo': 'Impianti', 'disciplina': 'meccanico', 'versioni': [v('w1', 1)]},
        ]); // fmt: skip
      case 'GET /ids':
        return _json(vuoto ? <Object>[] : [
          {'id': 'ontologia', 'titolo': 'Requisiti dell\'ontologia dell\'ente', 'ontologia': true, 'numero': null, 'specifiche': 4,
            'con_problemi': 0, 'versioni_ifc': ['IFC4']},
          {'id': 'i1', 'titolo': 'Fuoco', 'ontologia': false, 'numero': 2, 'versioni': 2, 'specifiche': 2, 'con_problemi': 1,
            'versioni_ifc': ['IFC4'], 'nome_file': 'f.ids', 'caricato_il': '2026-12-20T10:00:00', 'note': 'Per i bandi', 'creato_da': 'tecnico'},
        ]); // fmt: skip
      case 'GET /ids/i1':
        return _json({'id': 'i1', 'titolo': 'Fuoco', 'numero': 2,
          'info': {'titolo': 'Fuoco', 'autore': 'a@example.org', 'data': '2026-01-01', 'descrizione': ''},
          'elenco_specifiche': _specifiche, 'elenco_versioni': [
            {'numero': 2, 'creato_il': '2026-12-20T10:00:00', 'nota': 'corretto'}, {'numero': 1, 'creato_il': '2026-12-01T10:00:00', 'nota': null}]}); // fmt: skip
      case 'GET /matrici':
        return matrici ? _json([{'id': 'x1', 'titolo': 'Impianti e strutture'}]) : _json({'detail': 'Non trovato'}, 404);
      case 'GET /automazioni':
        return _json(vuoto ? <Object>[] : [
          {'id': 'a1', 'titolo': 'Ogni consegna', 'sede_id': 7, 'sede': '1ABC – Edificio di prova', 'modello_id': 'm1', 'modello': 'Architettonico',
            'attiva': true, 'segnalazioni': false, 'segui': null, 'creato_da': 'tecnico', 'ultima': esecuzione,
            'passi': {'confronto': true, 'ontologia': false, 'codici': true, 'solo_cambiati': true, 'matrici': ['x9'], 'ids': ['i1']},
            'nomi': {'matrici': [{'id': 'x9', 'titolo': null}], 'ids': [{'id': 'i1', 'titolo': 'Fuoco'}]}},
        ]); // fmt: skip
      case 'GET /esecuzioni':
        return _json(vuoto ? <Object>[] : [esecuzione]);
      case 'GET /verifiche/q1':
        return _json({'id': 'q1', 'tipo': 'ids', 'titolo': 'Fuoco – Architettonico (v2)', 'versioni': ['v2'], 'stato': 'pronto',
          'riepilogo': {'titolo': 'Fuoco', 'superate': 0, 'non_superate': 1, 'non_eseguite': 1, 'elementi_falliti': 1, 'specifiche': [
            {'nome': 'Muri REI', 'esito': 'non_superata', 'applicabili': 3, 'superati': 2, 'falliti': 1},
            {'nome': 'Vincolo strano', 'esito': 'non_eseguita', 'applicabili': 0, 'superati': 0, 'falliti': 0,
              'nota': 'Non eseguita: vincolo «totalDigits» non previsto.'}]},
          'esiti': [{'chiave': 's0.G', 'specifica': 'Muri REI', 'versione': 'v2', 'guid': 'G', 'classe': 'IfcWall', 'nome': 'Muro 1',
            'superato': false, 'motivi': ['Manca la proprietà FireRating'], 'motivo': 'Manca la proprietà FireRating', 'stato': 'nuovo'}],
          'totale': 1}); // fmt: skip
      case 'POST /ids/esegui' || 'POST /automazioni/a1/esegui':
        return _json({'verifiche': ['q9'], 'esecuzioni': ['e9']}, 202);
      case 'POST /automazioni':
        return _json({'id': 'nuova'}, 201);
    }
    return _json(<String, Object?>{});
  }
}

const _computer = Size(1400, 1000);
const _telefono = Size(360, 760);

Future<(_Server, StatoBim)> _apri(WidgetTester tester, Widget pagina,
    {Size misura = _computer, _Server? server, String permesso = 'usa', bool conSede = true, bool fermo = true}) async {
  tester.view.physicalSize = misura;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  addTearDown(PermessoScheda.azzera);
  final s = server ?? _Server();
  final api = ApiClient('http://prova', client: MockClient(s.call));
  final stato = StatoBim();
  if (conSede) stato.scegliSede(Map<String, dynamic>.from(_sede));
  await tester.pumpWidget(MultiProvider(
    providers: [
      Provider<ApiClient>.value(value: api),
      ChangeNotifierProvider<AuthState>(create: (_) => AuthState(api)),
      ChangeNotifierProvider<StatoBim>.value(value: stato),
    ],
    child: MaterialApp(key: UniqueKey(), home: Scaffold(body: PermessoScheda(soloConsultazione: permesso == 'mostra', child: pagina))),
  ));
  if (fermo) await tester.pumpAndSettle();
  return (s, stato);
}

Finder _k(String k) => find.byKey(ValueKey(k));

Future<void> _tocca(WidgetTester tester, Finder f) async {
  await tester.ensureVisible(f);
  await tester.pumpAndSettle();
  await tester.tap(f);
  await tester.pumpAndSettle();
}

/// Porta in vista una riga di un elenco lungo, che fuori dallo schermo non esiste ancora.
Future<void> _scorri(WidgetTester tester, Finder f) async {
  await tester.scrollUntilVisible(f, 200, scrollable: find.byType(Scrollable).first);
  await tester.pumpAndSettle();
}

/// Le tabelle in vista hanno righe lunghe quanto i titoli; i titoli di quelle non vuote.
Future<Set<String>> _scaricabili(WidgetTester tester) async {
  final titoli = <String>{};
  for (final t in tester.widgetList<ScaricaTabella>(find.byType(ScaricaTabella))) {
    final righe = await t.righe!();
    for (final r in righe) {
      expect(r.length, t.intestazioni!.length, reason: t.titolo);
    }
    if (righe.isNotEmpty) titoli.add(t.titolo);
  }
  return titoli;
}

void main() {
  for (final (nome, misura) in [('computer', _computer), ('telefono 360 px', _telefono)]) {
    testWidgets('IDS: elenco, specifiche in italiano, versioni ($nome)', (tester) async {
      final (s, _) = await _apri(tester, const IdsArchivioBim(), misura: misura);
      expect(await _scaricabili(tester), {'Archivio degli IDS'});
      expect(_k('ids-elimina-ontologia'), findsNothing); // quello dell'ontologia non si tocca da qui
      await _scorri(tester, _k('ids-specifiche-i1'));
      expect(find.textContaining('1 specifica non si può eseguire'), findsOneWidget);
      await _tocca(tester, _k('ids-specifiche-i1'));
      expect(find.text('•  Classe Muro (IfcWall)'), findsOneWidget);
      expect(find.textContaining('vincolo «totalDigits»'), findsOneWidget);
      expect(await _scaricabili(tester), contains('Specifiche Fuoco'));
      await _tocca(tester, _k('Versione del file-2-2'));
      await _tocca(tester, find.textContaining('Versione 1').last);
      expect(s.richieste.last, 'GET /ids/i1?versione=1');
      expect(tester.takeException(), isNull);
    });

    testWidgets('Automazioni: elenco, registro, esiti ($nome)', (tester) async {
      final (s, stato) = await _apri(tester, const AutomazioniBim(), misura: misura);
      expect(s.richieste, containsAll(['GET /automazioni?sede_id=7', 'GET /esecuzioni?sede_id=7']));
      expect(await _scaricabili(tester), contains('Automazioni BIM'));
      expect(find.text('Modello «Architettonico»'), findsOneWidget);
      expect(find.textContaining('matrice eliminata, solo ciò che è cambiato'), findsOneWidget);
      expect(find.textContaining('Codici di locali e asset'), findsOneWidget);
      await _scorri(tester, _k('esecuzione-e1'));
      expect(await _scaricabili(tester), contains('Registro delle automazioni BIM'));
      await _tocca(tester, _k('esecuzione-e1'));
      await _scorri(tester, find.textContaining('n. 12'));
      expect(find.textContaining('non eseguito · La matrice è stata eliminata'), findsOneWidget);
      // gli esiti: le specifiche non eseguite si vedono, un elemento porta al Visualizzatore
      await _tocca(tester, _k('passo-q1'));
      expect(find.byType(EsitiVerifica), findsOneWidget);
      expect(find.textContaining('1 non eseguita'), findsWidgets);
      await _tocca(tester, _k('esito-specifiche'));
      expect(find.textContaining('Non eseguita: vincolo', skipOffstage: false), findsOneWidget);
      expect(tester.takeException(), isNull);
      await _tocca(tester, _k('esito-specifiche'));
      String? scheda;
      stato
        ..vaiA = ((x) => scheda = x)
        ..apri(const [ModelloAperto(versione: 'v2', modello: 'm1', titolo: 'Architettonico')]);
      await _tocca(tester, _k('esito-s0.G'));
      expect((scheda, find.byType(EsitiVerifica).evaluate().length), ('Visualizzatore', 0));
      expect(stato.prendiDaMostrare().single['elementi'], [{'versione': 'v2', 'guid': 'G'}]);
    });

    testWidgets('modulo dell\'automazione ($nome)', (tester) async {
      final (s, _) = await _apri(tester, const AutomazioniBim(), misura: misura);
      await _tocca(tester, _k('automazione-nuova'));
      expect(_k('automazione-segnala'), findsNothing); // solo con una matrice, e spento
      await tester.enterText(_k('automazione-titolo'), 'Consegne');
      await _tocca(tester, _k('passo-codici'));
      await _tocca(tester, _k('matrice-x1'));
      expect(tester.widget<CheckboxListTile>(_k('automazione-segnala')).value, isFalse);
      await _tocca(tester, _k('solo-cambiati'));
      await _tocca(tester, _k('passo-ids-ontologia'));
      await _tocca(tester, _k('modulo-salva'));
      expect(s.corpi['POST /automazioni'], {
        'titolo': 'Consegne', 'sede_id': 7, 'modello_id': null, 'segnalazioni': false,
        'passi': {'confronto': true, 'ontologia': false, 'codici': true, 'matrici': ['x1'], 'solo_cambiati': true, 'ids': ['ontologia']},
      }); // fmt: skip
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('IDS: esegue più IDS sull\'ultima versione pronta dei modelli scelti', (tester) async {
    final (s, _) = await _apri(tester, const IdsArchivioBim());
    await _tocca(tester, _k('ids-esegui-i1'));
    await _tocca(tester, _k('ids-modello-m2'));
    await _tocca(tester, _k('ids-scelto-ontologia'));
    await _tocca(tester, _k('modulo-salva'));
    expect(s.corpi['POST /ids/esegui'], {'ids': ['i1', 'ontologia'], 'versioni': ['v2'], 'sede_id': 7});
    expect(find.textContaining('Controllo avviato'), findsOneWidget);
  });

  testWidgets('IDS: senza sede lo dice; eliminare chiede conferma', (tester) async {
    final (s, _) = await _apri(tester, const IdsArchivioBim(), conSede: false);
    await _tocca(tester, _k('ids-esegui-i1'));
    expect(find.textContaining('Scegli prima la sede'), findsOneWidget);
    await _tocca(tester, _k('ids-elimina-i1'));
    expect(find.textContaining('salteranno questo controllo'), findsOneWidget);
    await _tocca(tester, find.text('Annulla'));
    expect(s.richieste.where((r) => r.startsWith('DELETE')), isEmpty);
  });

  testWidgets('modifica: ciò che è stato eliminato si vede e si toglie; senza matrici lo dice', (tester) async {
    final (s, _) = await _apri(tester, const AutomazioniBim(), server: _Server()..matrici = false);
    await _tocca(tester, _k('automazione-modifica-a1'));
    expect(find.text('Eliminato'), findsOneWidget);
    await _tocca(tester, _k('matrice-x9'));
    await _tocca(tester, _k('modulo-salva'));
    expect(s.corpi['PATCH /automazioni/a1'], {
      'titolo': 'Ogni consegna', 'sede_id': 7, 'modello_id': 'm1', 'segnalazioni': false,
      'passi': {'confronto': true, 'ontologia': false, 'codici': true, 'matrici': <String>[], 'solo_cambiati': false, 'ids': ['i1']},
    }); // fmt: skip
    await _tocca(tester, _k('automazione-nuova'));
    expect(find.textContaining('Nessuna matrice'), findsOneWidget);
  });

  testWidgets('accendi, esegui adesso; con «Mostra» si può solo seguire', (tester) async {
    final (s, _) = await _apri(tester, const AutomazioniBim());
    await _tocca(tester, _k('automazione-accesa-a1'));
    expect(s.corpi['PATCH /automazioni/a1'], {'attiva': false});
    await _tocca(tester, _k('automazione-esegui-a1'));
    expect(s.richieste, contains('POST /automazioni/a1/esegui'));
    await _apri(tester, const AutomazioniBim(), server: s, permesso: 'mostra');
    s.richieste.clear();
    for (final k in ['automazione-esegui-a1', 'automazione-elimina-a1', 'automazione-nuova']) {
      await tester.tap(_k(k), warnIfMissed: false);
      await tester.pumpAndSettle();
    }
    expect(s.richieste, isEmpty);
    await _tocca(tester, _k('automazione-segui-a1'));
    await _tocca(tester, find.text('Avvisami solo con problemi nuovi'));
    expect(s.corpi['PUT /automazioni/a1/segui'], {'quando': 'problemi'});
  });

  testWidgets('il registro si rilegge da solo finché il server lavora', (tester) async {
    final server = _Server()..statoEsecuzione = 'in_corso';
    await _apri(tester, const AutomazioniBim(), server: server, fermo: false); // l'indicatore gira: mai fermo
    await tester.pump(const Duration(milliseconds: 100));
    int letture() => server.richieste.where((r) => r.startsWith('GET /esecuzioni')).length;
    expect(letture(), 1);
    await tester.pump(const Duration(seconds: 6));
    await tester.pump(const Duration(milliseconds: 100));
    expect(letture(), 2);
    server.statoEsecuzione = 'finita';
    await tester.pump(const Duration(seconds: 6));
    await tester.pumpAndSettle();
    await tester.pump(const Duration(minutes: 1));
    expect(letture(), 3);
  });

  testWidgets('archivi vuoti', (tester) async {
    final server = _Server()..vuoto = true;
    await _apri(tester, const IdsArchivioBim(), server: server);
    expect(find.textContaining('L\'archivio è vuoto'), findsOneWidget);
    await _apri(tester, const AutomazioniBim(), server: server);
    expect(find.text('Nessuna automazione.'), findsOneWidget);
  });
}
