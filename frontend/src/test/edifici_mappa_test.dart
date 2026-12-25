import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/patrimonio/edifici_mappa_page.dart';
import 'package:atti_pa/ui/patrimonio/mappa_page.dart';
import 'package:atti_pa/ui/patrimonio/navigazione.dart';
import 'package:atti_pa/ui/patrimonio/modo_mappa.dart';
import 'package:atti_pa/ui/patrimonio/vista_mappa.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// Manutenzione ed Energia (11/12/2026): elenco degli edifici (ricerca su codice, comune,
/// indirizzo e denominazione, filtro per ambito, ordinamento) con la mappa 3D che vola
/// sull'edificio scelto; viste 2D / 3D / Modello (tetti e finestre dal 18/12/2026). La vista 3D Tiles (Cesium ion)
/// è stata tolta il 17/12/2026.
void main() {
  late List<String> chiamate;
  late List<Object?> corpi;

  final sedi = [
    {'id': 1, 'codice': '4BUF', 'denominazione': 'Ospedale Bufalini', 'lat': 44.14, 'lon': 12.24, 'tipo': 'edificio',
      'comune': 'Cesena', 'indirizzo': 'Viale Ghirotti 286', 'ambito': 'Cesena', 'categoria': 'ospedale'},
    {'id': 2, 'codice': '1RAV', 'denominazione': 'Ospedale Santa Maria delle Croci', 'lat': 44.4067, 'lon': 12.1862,
      'tipo': 'edificio', 'comune': 'Ravenna', 'indirizzo': 'Viale Randi 5', 'ambito': 'Ravenna'},
    {'id': 3, 'codice': '1FAE', 'denominazione': 'Poliambulatorio Faenza', 'lat': null, 'lon': null, 'tipo': 'edificio',
      'comune': 'Faenza', 'indirizzo': 'Via Zaccagnini', 'ambito': 'Ravenna'},
    {'id': 4, 'codice': '4TER', 'denominazione': 'Terreno', 'lat': 44.1, 'lon': 12.2, 'tipo': 'terreno', 'comune': 'Cesena',
      'ambito': 'Cesena'},
    {'id': 5, 'codice': '6VEC', 'denominazione': 'Vecchia sede', 'lat': 44.06, 'lon': 12.57, 'tipo': 'edificio',
      'dismessa': true, 'comune': 'Rimini', 'ambito': 'Rimini'},
  ];

  Future<ControlloVistaMappa> apri(WidgetTester tester) async {
    tester.view.physicalSize = const Size(1600, 1000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    chiamate = [];
    corpi = [];
    final client = MockClient((r) async {
      chiamate.add('${r.method} ${r.url.path}${r.url.hasQuery ? '?${r.url.query}' : ''}');
      if (r.body.isNotEmpty) corpi.add(jsonDecode(r.body));
      final p = r.url.path;
      Object corpo;
      if (p.endsWith('/mappa/config')) {
        corpo = {'fonti': <Object>[], 'riquadro': [[43.7, 11.4], [44.8, 12.85]], 'zoom_dettaglio': 16, 'edifici3d': ''};
      } else if (p.endsWith('/mappa/sedi')) {
        corpo = {'sedi': sedi, 'diagnosi': {'totale': 5, 'con_coordinate': 4, 'messaggio': ''}};
      } else {
        corpo = <String, Object>{};
      }
      return http.Response.bytes(utf8.encode(jsonEncode(corpo)), 200, headers: {'content-type': 'application/json'});
    });
    final controllo = ControlloVistaMappa();
    await tester.pumpWidget(MultiProvider(
      providers: [
        Provider<ApiClient>.value(value: ApiClient('', client: client)),
        ChangeNotifierProvider(create: (_) => NavigatorePatrimonio()),
      ],
      child: MaterialApp(home: Scaffold(body: EdificiMappaPage(titolo: 'Manutenzione', controllo: controllo))),
    ));
    await tester.pumpAndSettle();
    return controllo;
  }

  List<String> codiciInElenco(WidgetTester tester) => [
        for (final e in tester.widgetList<InkWell>(find.byWidgetPredicate(
            (w) => w is InkWell && w.key is ValueKey<String> && '${(w.key as ValueKey<String>).value}'.startsWith('edificio-'))))
          '${(e.key as ValueKey<String>).value}',
      ];

  testWidgets('elenco degli edifici: ricerca, ambito, ordinamento, dismessi', (tester) async {
    await apri(tester);
    // anche le sedi senza coordinate (elenco completo); niente terreni né dismessi
    expect(chiamate, contains('GET /api/v1/patrimonio/mappa/sedi?anche_senza_posizione=1'));
    expect(codiciInElenco(tester), ['edificio-3', 'edificio-2', 'edificio-1']); // per codice: 1FAE, 1RAV, 4BUF
    expect(find.text('3 edifici (1 senza coordinate)'), findsOneWidget);
    expect(find.byIcon(Icons.location_off_outlined), findsOneWidget);
    // ricerca su comune, indirizzo e denominazione, senza accenti né maiuscole
    await tester.enterText(find.byKey(const ValueKey('edifici-ricerca')), 'ghirotti');
    await tester.pump();
    expect(codiciInElenco(tester), ['edificio-1']);
    await tester.enterText(find.byKey(const ValueKey('edifici-ricerca')), 'OSPEDALE ravenna');
    await tester.pump();
    expect(codiciInElenco(tester), ['edificio-2']);
    await tester.enterText(find.byKey(const ValueKey('edifici-ricerca')), '');
    await tester.pump();
    // ambito
    await tester.tap(find.byKey(const ValueKey('edifici-ambito')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Ravenna').last);
    await tester.pumpAndSettle();
    expect(codiciInElenco(tester), ['edificio-3', 'edificio-2']);
    await tester.tap(find.byKey(const ValueKey('edifici-ambito')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Tutti').last);
    await tester.pumpAndSettle();
    // ordinamento per comune, poi al contrario
    await tester.tap(find.byKey(const ValueKey('ordina-comune')));
    await tester.pump();
    expect(codiciInElenco(tester), ['edificio-1', 'edificio-3', 'edificio-2']); // Cesena, Faenza, Ravenna
    await tester.tap(find.byKey(const ValueKey('ordina-comune')));
    await tester.pump();
    expect(codiciInElenco(tester), ['edificio-2', 'edificio-3', 'edificio-1']);
    // dismessi
    await tester.tap(find.byKey(const ValueKey('edifici-dismessi')));
    await tester.pump();
    expect(codiciInElenco(tester), contains('edificio-5'));
  });

  testWidgets('elenco degli edifici: comune e categorie', (tester) async {
    await apri(tester);
    Future<void> tocca(Finder f) async {
      await tester.tap(f);
      await tester.pumpAndSettle();
    }

    // Territorio comprende chi non ha categoria: spento, resta solo l'ospedale
    await tocca(find.byKey(const ValueKey('edifici-categoria-3')));
    expect(codiciInElenco(tester), ['edificio-1']);
    await tocca(find.byKey(const ValueKey('edifici-categoria-1')));
    expect(codiciInElenco(tester), isEmpty);
    await tocca(find.byKey(const ValueKey('edifici-categoria-3')));
    expect(codiciInElenco(tester), ['edificio-3', 'edificio-2']);
    await tocca(find.byKey(const ValueKey('edifici-categoria-1')));
    await tocca(find.byKey(const ValueKey('edifici-comune')));
    await tocca(find.text('Faenza').last);
    expect(codiciInElenco(tester), ['edificio-3']);
    // cambiando ambito il comune che non c'entra si toglie
    await tocca(find.byKey(const ValueKey('edifici-ambito')));
    await tocca(find.text('Cesena').last);
    expect(codiciInElenco(tester), ['edificio-1']);
  });

  testWidgets('mappa: 3D all\'apertura, vola sull\'edificio scelto, clic sulla mappa sceglie la riga', (tester) async {
    final vista = await apri(tester);
    final conf = vista.ultimo('configura')!;
    expect(conf['contorni'], endsWith('/api/v1/patrimonio/mappa/contorni'));
    expect((conf['livelli'] as Map)['ortofoto'], isTrue);
    expect((conf['livelli'] as Map)['terreno'], isFalse);
    // alla mappa solo gli edifici con le coordinate
    expect([for (final s in vista.ultimo('sedi')!['sedi'] as List) (s as Map)['id']], [1, 2, 5]);
    expect(vista.ultimo('modo'), {'tipo': 'modo', 'modo': '3d'});
    expect(tester.widget<SegmentedButton<String>>(find.byKey(const ValueKey('modo-mappa'))).selected, {'3d'});

    await tester.tap(find.byKey(const ValueKey('edificio-1')));
    await tester.pump();
    expect(vista.inviati.last, {'tipo': 'vai', 'id': 1});
    expect(find.text('4BUF · Ospedale Bufalini'), findsOneWidget);
    // senza coordinate: nessun volo, un avviso
    final prima = vista.inviati.length;
    await tester.tap(find.byKey(const ValueKey('edificio-3')));
    await tester.pump();
    expect(vista.inviati.length, prima);
    expect(find.textContaining('senza coordinate, non è sulla mappa'), findsOneWidget);
    // clic su una sede della mappa: la riga diventa la scelta
    vista.ricevi({'tipo': 'sede', 'id': 2});
    await tester.pumpAndSettle();
    expect(find.text('1RAV · Ospedale Santa Maria delle Croci'), findsOneWidget);
    // «Torna all'edificio»
    await tester.tap(find.byKey(const ValueKey('torna-edificio')));
    await tester.pump();
    expect(vista.inviati.last, {'tipo': 'vai', 'id': 2});
  });

  testWidgets('viste 2D / 3D / Modello, niente 3D Tiles', (tester) async {
    final vista = await apri(tester);
    final segmenti = tester.widget<SegmentedButton<String>>(find.byKey(const ValueKey('modo-mappa'))).segments;
    expect(segmenti.map((s) => s.value), ['2d', '3d', 'modello']);
    expect(segmenti.firstWhere((s) => s.value == 'modello').enabled, isTrue); // tetti e finestre (18/12/2026)
    expect(find.text('3D Tiles'), findsNothing);
    expect(find.byIcon(Icons.key_outlined), findsNothing);
    await tester.tap(find.text('3D'));
    await tester.pump();
    expect(vista.inviati.last, {'tipo': 'modo', 'modo': '3d'});
    await tester.tap(find.text('Modello'));
    await tester.pump();
    expect(vista.inviati.last, {'tipo': 'modo', 'modo': 'modello'});
    await tester.tap(find.text('2D'));
    await tester.pump();
    expect(vista.inviati.last, {'tipo': 'modo', 'modo': '2d'});
    expect(chiamate.where((c) => c.contains('3dtiles')), isEmpty);
  });

  testWidgets('Patrimonio → Mappa: stessa scelta delle viste', (tester) async {
    tester.view.physicalSize = const Size(1600, 1200);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final client = MockClient((r) async {
      final p = r.url.path;
      final Object corpo = p.endsWith('/mappa/config')
          ? {'fonti': <Object>[], 'riquadro': [[43.7, 11.4], [44.8, 12.85]], 'zoom_dettaglio': 16, 'edifici3d': ''}
          : p.endsWith('/mappa/sedi')
          ? {'sedi': <Object>[], 'diagnosi': {'totale': 0, 'con_coordinate': 0, 'messaggio': ''}}
          : p.endsWith('/ambiti/voci')
          ? {'voci': <Object>[]}
          : <String, Object>{};
      return http.Response.bytes(utf8.encode(jsonEncode(corpo)), 200, headers: {'content-type': 'application/json'});
    });
    final vista = ControlloVistaMappa();
    await tester.pumpWidget(MultiProvider(
      providers: [
        Provider<ApiClient>.value(value: ApiClient('', client: client)),
        ChangeNotifierProvider(create: (_) => NavigatorePatrimonio()),
      ],
      child: MaterialApp(home: Scaffold(body: MappaPatrimonio(controllo: vista))),
    ));
    await tester.pumpAndSettle();
    expect(find.byType(SceltaModoMappa), findsOneWidget);
    expect(find.text('3D Tiles'), findsNothing);
    await tester.tap(find.text('3D'));
    await tester.pump();
    expect(vista.ultimo('modo'), {'tipo': 'modo', 'modo': '3d'});
  });
}
