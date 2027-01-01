import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/bim/qualita.dart';
import 'package:atti_pa/ui/bim/stato_bim.dart';
import 'package:atti_pa/ui/permessi.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// BIM → Verifica progetto → Qualità (31/12/2026) con l'API finta (campi di api/src/routers/bim_qualita.py), sul computer e su un telefono
/// largo 360 px.

http.Response _json(Object? corpo, [int stato = 200]) =>
    http.Response.bytes(utf8.encode(jsonEncode(corpo)), stato, headers: {'content-type': 'application/json'});

class _Server {
  _Server({this.vuoto = false});

  final bool vuoto;
  final corpi = <String, Object?>{};

  Future<http.Response> call(http.Request r) async {
    final chiave = '${r.method} ${r.url.path.replaceFirst('/api/v1/bim', '')}';
    if (r.body.isNotEmpty) corpi[chiave] = jsonDecode(r.body);
    switch (chiave) {
      case 'GET /qualita':
        Map<String, Object?> q(String s, [int? v, List<Object>? andamento, List<Object>? verifiche]) => {
              'stato': s, 'valore': v, 'data': v == null ? null : '2026-06-01T10:00:00', 'numero': v == null ? null : 2, 'almeno': false, 'note': v == 3 ? ['1 specifica non eseguita: X'] : <String>[],
              'errore': null, 'andamento': andamento ?? <Object>[], 'verifiche': verifiche ?? <Object>[]}; // fmt: skip
        Map<String, Object?> v(String id, int n) => {'id': id, 'titolo': 'Verifica $id', 'data': '2026-06-01T10:00:00', 'valore': n, 'modelli': 1};
        return _json({
          'nomi': {'ontologia': 'Dati mancanti (ontologia)', 'ids': 'IDS non rispettati', 'codici': 'Codici da correggere', 'interferenze': 'Interferenze da guardare'},
          'stati': {'mai': 'Mai controllato', 'vecchio': 'Da ripetere', 'fatto': 'Controllato', 'errore': 'Non riuscito', 'in_corso': 'In corso'},
          'segnalazioni_senza_modello': 2, 'andamento_parziale': false,
          'modelli': vuoto ? <Object>[] : [
            {'id': 'm1', 'titolo': 'Architettonico', 'segnalazioni': 4, 'ultima_versione': {'id': 'v2', 'numero': 2, 'stato': 'pronto', 'creato_il': '2026-06-01T09:00:00'},
              'ultima_pronta': {'id': 'v2', 'numero': 2},
              'controlli': {
                'ontologia': q('fatto', 0, [{'numero': 2, 'valore': 0, 'almeno': false}, {'numero': 1, 'valore': 7, 'almeno': false}], [v('q1', 0)]),
                'ids': q('vecchio', 3, null, [v('q2', 2), v('q3', 1)]), 'codici': q('mai'), 'interferenze': q('errore')}},
          ],
        }); // fmt: skip
      case 'GET /qualita/possibili':
        return _json({'ids': [{'id': 'ontologia', 'titolo': 'Requisiti dell\'ontologia'}], 'matrici': <Object>[],
          'impedimenti': {'codici': 'I formati non sono configurati', 'interferenze': 'Nessuna matrice'}}); // fmt: skip
      case 'POST /qualita/controlla':
        return _json({'verifiche': ['q9'], 'saltati': <Object>[]}, 202);
    }
    return _json(<String, Object?>{});
  }
}

const _computer = Size(1400, 2400);
const _telefono = Size(360, 2400);

Future<(_Server, StatoBim)> _apri(WidgetTester tester, Widget pagina, {Size misura = _computer, _Server? server, bool conSede = true}) async {
  tester.view.physicalSize = misura;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  addTearDown(PermessoScheda.azzera);
  final s = server ?? _Server();
  final stato = StatoBim();
  if (conSede) stato.scegliSede({'id': 7, 'codice': '1ABC', 'nome': 'Edificio di prova'});
  await tester.pumpWidget(MultiProvider(
    providers: [Provider<ApiClient>.value(value: ApiClient('http://prova', client: MockClient(s.call))), ChangeNotifierProvider<StatoBim>.value(value: stato)],
    child: MaterialApp(home: Scaffold(body: PermessoScheda(soloConsultazione: false, voce: 'bim.verifica', child: pagina))),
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

void main() {
  testWidgets('qualità: «mai controllato» non è zero, andamento, dettaglio, controlli in coda', (tester) async {
    final (s, stato) = await _apri(tester, const QualitaBim());
    expect(find.text('Mai controllato'), findsOneWidget);
    expect(find.text('Non riuscito'), findsOneWidget);
    expect(find.widgetWithText(TextButton, '0'), findsOneWidget);
    expect(find.text('v1: 7 → v2: 0'), findsOneWidget);
    expect(find.textContaining('Da ripetere · v2'), findsOneWidget);
    // il numero di più verifiche: prima si sceglie quale aprire
    await _tocca(tester, find.widgetWithText(TextButton, '3'));
    expect(find.text('Verifica q2'), findsOneWidget);
    expect(find.text('Verifica q3'), findsOneWidget);
    await _tocca(tester, find.text('Chiudi'));
    String? vista;
    stato.vaiA = (x) => vista = x;
    await _tocca(tester, find.widgetWithText(TextButton, '4'));
    expect(vista, 'Cantiere e BCF');
    await _tocca(tester, find.byKey(const ValueKey('qualita-controlla')));
    expect(find.text('I formati non sono configurati'), findsOneWidget);
    await _tocca(tester, find.byKey(const ValueKey('controlla-ids-ontologia')));
    await _tocca(tester, find.byKey(const ValueKey('modulo-salva')));
    expect(s.corpi['POST /qualita/controlla'], {'sede_id': 7, 'controlli': ['ontologia', 'ids'], 'ids': ['ontologia'], 'matrici': <Object>[], 'rifai': false});
  });

  testWidgets('qualità: senza sede, senza modelli, sul telefono', (tester) async {
    await _apri(tester, const QualitaBim(), conSede: false);
    expect(find.byKey(const ValueKey('bim-scegli-sede')), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
    await _apri(tester, const QualitaBim(), server: _Server(vuoto: true));
    expect(find.textContaining('Nessun modello per questa sede'), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
    await _apri(tester, const QualitaBim(), misura: _telefono);
    expect(tester.takeException(), isNull);
    expect(find.text('Mai controllato'), findsOneWidget);
  });
}
