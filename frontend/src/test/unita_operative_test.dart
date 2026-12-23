import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/admin/dati_atti.dart';
import 'package:atti_pa/ui/contratti/contratti_api.dart';
import 'package:atti_pa/ui/contratti/contratti_page.dart';
import 'package:atti_pa/ui/contratti/rup.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// 23/12/2026: operatore non censito dopo «Crea contratto», unità operative del RUP (anche ad interim), formato dei documenti.
void main() {
  http.Response json(Object? corpo, [int stato = 200]) =>
      http.Response.bytes(utf8.encode(jsonEncode(corpo)), stato, headers: {'content-type': 'application/json'});

  final unita = [
    {'id': 'a', 'nome': 'U.O. Prima', 'codice': 'A', 'interim': false},
    {'id': 'b', 'nome': 'U.O. Seconda', 'codice': 'B', 'interim': true},
  ];

  Future<Map<String, Object?>> monta(WidgetTester tester, Widget pagina, {String stato = 'presa_in_carico', bool rup = false}) async {
    tester.view.physicalSize = const Size(2400, 4000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final inviati = <String, Object?>{};
    final modulo = {
      'id': 'p1', 'stato': stato, 'modificabile': rup, 'categoria': 'S', 'natura': 'servizi', 'allegati': <Object>[],
      'errori': <String, String>{}, 'struttura_nome': 'U.O. Seconda',
    }; // fmt: skip
    const p = '/api/v1/contratti';
    final client = MockClient((r) async {
      if (r.method != 'GET') inviati['${r.method} ${r.url.path}'] = r.body.isEmpty ? null : jsonDecode(r.body);
      return switch ((r.method, r.url.path)) {
        ('GET', '$p/proposte/riferimenti') => json({
          'categorie': [{'codice': 'S', 'nome': 'Servizi', 'nature': ['servizi']}],
          'nature': [{'codice': 'servizi', 'nome': 'Servizi', 'campi': ['dec_nome']}],
          'finanziamenti': [{'codice': 'aziendale', 'nome': 'Azienda'}],
          'sono_rup': rup, 'amministrativo': !rup, 'unita_operative': rup ? unita : <Object>[],
        }),
        ('GET', '$p/proposte') => json({'proposte': [modulo], 'conteggi': rup ? null : {'inviata': 1}}),
        ('GET', '$p/proposte/p1') => json(modulo),
        ('POST', '$p/proposte/p1/crea-contratto') => json({
          'contratto': {'codice': '26S01'}, 'proposta': {...modulo, 'stato': 'creata'}, 'avvisi': <String>[],
          'operatore_da_censire': {'proposta_id': 'p1', 'denominazione': 'Ditta Mai Vista', 'partita_iva': '00743110157', 'tipo': 'impresa'},
        }, 201),
        ('POST', '$p/operatori') => json({'id': 7, 'denominazione': 'Ditta Mai Vista'}, 201),
        ('POST', '$p/proposte/p1/operatore') => json({'operatore_id': 7, 'denominazione': 'Ditta Mai Vista', 'contratto_codice': '26S01'}),
        ('GET', '/api/v1/ente/strutture') => json([
          for (final u in unita) {'id': u['id'], 'codice': u['codice'], 'descrizione': u['nome'], 'attiva': true},
        ]),
        ('GET', '/api/v1/ente') => json({
          'campi': <Object>[], 'valori': <String, Object>{}, 'carta_intestata': null, 'segnaposto_carta': ['intestazione'],
          'segnaposto_unita': ['uo_nome'], 'formato_documenti': 'docx', 'formati_documenti': ['docx', 'odt', 'pdf'],
        }),
        ('GET', '$p/operatori') => json({'operatori': <Object>[], 'per_tipo': <String, int>{}}),
        _ => json(<String, Object>{}),
      };
    });
    await tester.pumpWidget(Provider<ApiClient>(
      create: (_) => ApiClient('', client: client),
      child: MaterialApp(home: Scaffold(body: pagina)),
    ));
    await tester.pumpAndSettle();
    return inviati;
  }

  testWidgets('Crea contratto con un operatore non censito: apre Operatori, lo crea e lo collega', (tester) async {
    final inviati = await monta(tester, const ContrattiPage(scheda: 'Nuovi affidamenti'));
    await tester.tap(find.byKey(const Key('voce-p1')));
    await tester.pumpAndSettle();
    expect(find.text('U.O. Seconda'), findsOneWidget); // unità operativa in sola lettura
    await tester.tap(find.byKey(const Key('crea-contratto')));
    await tester.pumpAndSettle();
    expect(find.text('Operatore non censito'), findsOneWidget);
    await tester.tap(find.byKey(const Key('apri-operatori')));
    await tester.pumpAndSettle();
    expect(find.text('Operatore dell\'affidamento'), findsOneWidget);
    expect(find.widgetWithText(TextField, 'Ditta Mai Vista'), findsOneWidget);
    await tester.tap(find.byKey(const Key('crea-operatore')));
    await tester.pumpAndSettle();
    expect(inviati['POST /api/v1/contratti/operatori'],
        {'denominazione': 'Ditta Mai Vista', 'partita_iva': '00743110157', 'tipo': 'impresa'});
    expect(inviati['POST /api/v1/contratti/proposte/p1/operatore'], {'operatore_id': 7});
  });

  testWidgets('RUP con un incarico ad interim: sceglie l\'unità operativa', (tester) async {
    final inviati = await monta(tester, const ContrattiPage(scheda: 'Nuovi affidamenti'), stato: 'bozza', rup: true);
    await tester.tap(find.byKey(const Key('voce-p1')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Unità operativa dell\'affidamento'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('U.O. Seconda (ad interim)').last);
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('salva')));
    await tester.pumpAndSettle();
    expect((inviati['PUT /api/v1/contratti/proposte/p1'] as Map)['struttura_id'], 'b');
  });

  testWidgets('unità operative del RUP: una sola principale', (tester) async {
    final inviati = await monta(tester, Builder(builder: (context) => TextButton(
        onPressed: () => showDialog<bool>(context: context, builder: (_) => UnitaRupDialog(
            api: ContrattiApi(context.read<ApiClient>()), rup: {'id': 5, 'nome_rup': 'Rup di prova', 'unita_operative': [unita.first]})),
        child: const Text('apri')))); // fmt: skip
    await tester.tap(find.text('apri'));
    await tester.pumpAndSettle();
    Finder scelta(String id, String testo) => find.descendant(of: find.byKey(Key('unita-$id')), matching: find.text(testo));
    await tester.tap(scelta('b', 'Principale'));
    await tester.pump();
    await tester.tap(scelta('a', 'Ad interim'));
    await tester.pump();
    await tester.tap(find.byKey(const Key('salva-unita')));
    await tester.pumpAndSettle();
    expect(inviati['PUT /api/v1/contratti/rup/5'], {
      'unita': [{'struttura_id': 'b', 'interim': false}, {'struttura_id': 'a', 'interim': true}],
    });
  });

  testWidgets('Dati per gli atti: formato dei documenti', (tester) async {
    final inviati = await monta(tester, const DatiAttiPage());
    expect(find.text('Word (.docx)'), findsOneWidget);
    await tester.tap(find.text('PDF'));
    await tester.pumpAndSettle();
    expect(inviati['PUT /api/v1/ente'], {'formato_documenti': 'pdf'});
  });
}
