import 'dart:convert';
import 'dart:typed_data';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/comuni.dart';
import 'package:atti_pa/ui/manutenzione/rapporti_legionella.dart';
import 'package:atti_pa/ui/manutenzione/registro_eventi_page.dart';
import 'package:atti_pa/ui/scarica_tabella.dart';
import 'package:atti_pa/util/scelta_file.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// Legionella (25/12/2026): lettura dei rapporti dalla cartella, correzione e conferma; registro in Excel; «Scarica» chiede se tutte.
void main() {
  late List<(String, Object?)> chiamate;

  Future<void> apri(WidgetTester tester, Widget pagina, Object Function(http.Request r) risposta) async {
    tester.view.physicalSize = const Size(1500, 1000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    chiamate = [];
    final client = MockClient((r) async {
      final json = (r.headers['content-type'] ?? '').startsWith('application/json') && r.body.isNotEmpty;
      chiamate.add(('${r.method} ${r.url.path.replaceFirst('/api/v1', '')}', json ? jsonDecode(r.body) : null));
      return http.Response.bytes(utf8.encode(jsonEncode(risposta(r))), 200, headers: {'content-type': 'application/json'});
    });
    await tester.pumpWidget(Provider<ApiClient>.value(value: ApiClient('', client: client), child: MaterialApp(home: Scaffold(body: pagina))));
    await tester.pumpAndSettle();
  }

  test('il risultato scritto', () {
    expect(leggiUfc('<50'), (0, 50));
    expect(leggiUfc(' < 1.000 '), (0, 1000));
    expect(leggiUfc('2.100'), (2100, null));
    expect(leggiUfc(''), (null, null));
    expect(leggiUfc('circa 100'), isNull);
    expect(leggiUfc('-5'), isNull);
    expect(leggiUfc('2,5'), isNull);
  });

  testWidgets('leggi, correggi, importa', (tester) async {
    Map<String, dynamic> riga(String nome, Object? ufc, Object? limite, {String? acqua = 'calda'}) => {
          'percorso': 'G/$nome', 'nome': nome, 'rapporto': '26X1', 'data': '2026-02-12', 'punto': 'Lavabo $nome', 'acqua': acqua, 'temperatura': 48.5, 'ufc_l': ufc,
          'limite': limite, 'specie': null, 'letto': 'Legionella spp', 'dubbi': [if (acqua == null) 'acqua calda o fredda?'], 'importato': false,
        };
    final barra = TabController(length: 1, vsync: tester);
    addTearDown(barra.dispose);
    await apri(tester, RapportiLegionella(schede: const [Scheda.testo('Importa rapporti')], controller: barra), (r) {
      final p = r.url.path;
      if (p.endsWith('/ambiti/voci')) return {'voci': [{'id': 1, 'etichetta': 'Zona'}]};
      if (p.endsWith('/sedi/voci')) return {'voci': [{'id': 9, 'etichetta': '1ABC – Ospedale'}]};
      if (p.endsWith('/mt_acqua_impianti/voci')) return {'voci': [{'id': 5, 'etichetta': 'Rete'}]};
      if (p.endsWith('/rapporti/leggi')) return {'righe': [riga('a.pdf', 2100, null), riga('b.pdf', 0, 50, acqua: null)]};
      if (p.endsWith('/rapporti/importa')) return {'campioni': 1, 'campagne': [3], 'eventi': [8]};
      return {'cartella': 'G', 'cartelle': <Object>[], 'altri': 0, 'per_volta': 10, 'file': [
        {'nome': 'a.pdf', 'percorso': 'G/a.pdf', 'importato': false}, {'nome': 'b.pdf', 'percorso': 'G/b.pdf', 'importato': false},
        {'nome': 'c.pdf', 'percorso': 'G/c.pdf', 'importato': true},
      ]};
    });
    expect(find.text('già importato'), findsOneWidget);
    await tester.tap(find.text('Leggi 2 rapporti'));
    await tester.pumpAndSettle();
    expect(chiamate.last.$2, {'ambito_id': 1, 'file': ['G/a.pdf', 'G/b.pdf']});
    expect(find.text('oltre 100 UFC/L'), findsOneWidget);
    expect(find.textContaining('acqua calda o fredda?'), findsOneWidget);
    await tester.tap(find.text('Importa 2 campioni'));
    await tester.pumpAndSettle();
    expect(chiamate.where((c) => c.$1.endsWith('/importa')), isEmpty); // manca l'impianto
    await tester.pump(const Duration(seconds: 10)); // l'avviso dell'errore se ne va
    await tester.pumpAndSettle();
    // la sede ha un solo impianto: si propone a tutti; il secondo rapporto si lascia fuori
    await tester.enterText(find.descendant(of: find.byType(DropdownMenu<int>), matching: find.byType(TextField)), '1ABC');
    await tester.pumpAndSettle();
    await tester.tap(find.text('1ABC – Ospedale').last);
    await tester.pumpAndSettle();
    await tester.tap(find.descendant(of: find.byKey(const ValueKey('rapporto-b.pdf')), matching: find.byType(Checkbox)));
    await tester.enterText(find.byKey(const ValueKey('ufc-a.pdf')), '<50');
    await tester.pumpAndSettle();
    expect(find.text('oltre 100 UFC/L'), findsNothing);
    await tester.tap(find.byKey(const ValueKey('importa-rapporti')));
    await tester.pumpAndSettle();
    final inviato = chiamate.firstWhere((c) => c.$1.endsWith('/rapporti/importa')).$2 as Map;
    final righe = (inviato['righe'] as List).cast<Map>();
    expect([righe.length, righe[0]['impianto_id'], righe[0]['ufc_l'], righe[0]['limite'], righe[0]['data'], inviato['evento']], [1, 5, 0, 50, '2026-02-12', true]);
    expect(find.textContaining('1 evento aperto'), findsOneWidget);
  });

  testWidgets('registro in Excel: prima l\'anteprima', (tester) async {
    await apri(tester, RegistroExcel(scegli: (_) async => FileScelto('r.xlsx', Uint8List(3))), (r) {
      if (r.url.path.endsWith('/voci')) return {'voci': [{'id': 9, 'etichetta': '1ABC – Ospedale'}]};
      return {
        'avvisi': ['Riga 6: data nel futuro'],
        if (r.body.contains('conferma')) 'creati': 1,
        'eventi': [
          {'numero': 1, 'tipo': 'cluster', 'periodo': '2025', 'descrizione': 'Uno', 'presente': true, 'azioni': <Object>[]},
          {'numero': 2, 'tipo': 'caso sospetto', 'periodo': null, 'descrizione': 'Due', 'presente': false, 'azioni': [{'periodo': null, 'tipo': 'esito', 'descrizione': 'x'}]},
        ],
      };
    });
    await tester.enterText(find.descendant(of: find.byType(DropdownMenu<int>), matching: find.byType(TextField)), '1ABC');
    await tester.pumpAndSettle();
    await tester.tap(find.text('1ABC – Ospedale').last);
    await tester.pumpAndSettle();
    await tester.tap(find.text('Importa un registro…'));
    await tester.pumpAndSettle();
    expect(find.text('Riga 6: data nel futuro'), findsOneWidget);
    expect(find.textContaining('già presente'), findsOneWidget);
    await tester.tap(find.text('Conferma: importa 1 eventi'));
    await tester.pumpAndSettle();
    expect(find.text('Importati 1 eventi'), findsOneWidget);
  });

  testWidgets('«Scarica» chiede se solo le righe a video o tutte', (tester) async {
    Future<void> scegli(String risposta) async {
      await tester.tap(find.byTooltip('Scarica la tabella'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('CSV'));
      await tester.pumpAndSettle();
      await tester.tap(find.text(risposta));
      await tester.pumpAndSettle();
    }

    final due = [{'a': 1}, {'a': 2}];
    await apri(
        tester,
        ScaricaTabella.mappe(titolo: 'T', elenco: due, colonne: const {'A': 'a'}, totale: 3, tutte: () async => [...due, {'a': 3}]),
        (r) => <String, Object>{});
    await scegli('Annulla');
    expect(chiamate, isEmpty);
    await scegli('Solo le 2 a video');
    expect((chiamate.last.$2 as Map)['righe'], [[1], [2]]);
    await scegli('Tutte');
    expect((chiamate.last.$2 as Map)['righe'], [[1], [2], [3]]);
  });

  test('tutte le pagine, con un massimo', () async {
    final lette = <int>[];
    final r = await ScaricaTabella.tutteLePagine(5, (n) async {
      lette.add(n);
      return [for (var i = n; i < n + 2 && i < 5; i++) {'i': i}];
    });
    expect(r.length, 5);
    expect(lette, [0, 2, 4]);
    await expectLater(ScaricaTabella.tutteLePagine(11, (_) async => [], massimo: 10), throwsA(contains('restringi')));
  });
}
