import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/patrimonio/identifica_page.dart';
import 'package:atti_pa/ui/patrimonio/navigazione.dart';
import 'package:atti_pa/ui/patrimonio/vista_mappa.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// Patrimonio → Identifica (18/12/2026): scelta della sede, particelle caricate attorno alla sede e mandate alla
/// mappa, colori (della sede, da aggiungere, da togliere, di un'altra sede), clic e rettangolo dalla mappa,
/// subalterni, anteprima con le caselle e conferma, contorno mandato alla mappa.
void main() {
  late List<String> chiamate;
  late List<Object?> corpi;

  Map<String, Object?> particella(String rif, int foglio, String numero, {List<Object> sedi = const []}) => {
        'type': 'Feature',
        'id': rif,
        'geometry': {
          'type': 'Polygon',
          'coordinates': [
            [[12.185, 44.406], [12.186, 44.406], [12.186, 44.407], [12.185, 44.406]],
          ],
        },
        'properties': {'rif': rif, 'belfiore': 'H199', 'sezione': 'A', 'foglio': foglio, 'numero': numero, 'comune': 'Ravenna',
          'sedi': sedi},
      };

  final stato = {
    'sede': {'id': 9, 'codice': '1RAV', 'denominazione': 'Ospedale di Ravenna', 'tipo': 'edificio', 'lat': 44.4067, 'lon': 12.1862,
      'comune': 'Ravenna', 'belfiore': 'H199', 'indirizzo': 'Viale Randi, 5'},
    'particelle': [
      {'belfiore': 'H199', 'comune': 'Ravenna', 'foglio': 120, 'numero': '1450', 'righe': [], 'subalterni': ['1'],
        'testo': 'Ravenna fg 120 part 1450'},
    ],
    'identificate': <Object>[],
    'contorno': {'esito': 'parziale', 'particelle': [{'rif': 'H199A012000.1450', 'comune': 'H199', 'foglio': 120, 'numero': '1450'}],
      'mancanti': ['fg 121 part 3 (H199)']},
    'codici_comuni': {'comuni': 7896, 'aggiornato': '2026-12-18T04:00:00', 'fonte': 'https://www.istat.it/x.csv'},
    'installata': true,
  };

  Future<ControlloVistaMappa> apri(WidgetTester tester) async {
    tester.view.physicalSize = const Size(1800, 1200);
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
        corpo = {
          'sedi': [
            {'id': 9, 'codice': '1RAV', 'denominazione': 'Ospedale di Ravenna', 'lat': 44.4067, 'lon': 12.1862, 'tipo': 'edificio',
              'comune': 'Ravenna'},
            {'id': 77, 'codice': '6OCA', 'denominazione': 'Ospedale Cervesi Cattolica', 'lat': null, 'lon': null, 'tipo': 'edificio',
              'comune': 'Cattolica'},
          ],
          'diagnosi': {'totale': 2, 'con_coordinate': 1, 'messaggio': ''},
        };
      } else if (p.endsWith('/identifica/stato')) {
        corpo = stato;
      } else if (p.endsWith('/identifica/particelle')) {
        corpo = {
          'type': 'FeatureCollection',
          'features': [
            particella('H199A012000.1450', 120, '1450', sedi: [{'id': 9, 'codice': '1RAV', 'denominazione': 'Ospedale'}]),
            particella('H199A012100.3', 121, '3'),
            particella('H199A012100.4', 121, '4', sedi: [{'id': 50, 'codice': '1RAU', 'denominazione': 'Altra'}]),
          ],
        };
      } else if (p.endsWith('/identifica/anteprima')) {
        corpo = {
          'sede': {'id': 9, 'codice': '1RAV', 'denominazione': 'Ospedale di Ravenna'},
          'operazioni': [
            {'id': 'catasto+H199A012100.3', 'tipo': 'aggiungi_catasto', 'testo': 'Catasto: nuove righe Ravenna fg 121 part 3 sub 1, 2'},
            {'id': 'mappa+H199A012100.3', 'tipo': 'includi', 'testo': 'Mappa: Ravenna fg 121 part 3 nel contorno della sede'},
            {'id': 'chiudi-H199A012000.1450', 'tipo': 'chiudi_catasto', 'testo': 'Catasto: chiudi 1 riga di Ravenna fg 120 part 1450'},
            {'id': 'mappa-H199A012000.1450', 'tipo': 'escludi', 'testo': 'Mappa: Ravenna fg 120 part 1450 fuori dal contorno'},
          ],
          'avvisi': ['Ravenna fg 121 part 4 è anche di: 1RAU Altra'],
        };
      } else if (p.endsWith('/identifica/conferma')) {
        corpo = {
          'fatto': {'righe_create': 2, 'righe_chiuse': 0, 'incluse': 1, 'escluse': 1, 'punto': false},
          'visure': {'richieste': 0, 'errori': <Object>[]},
          'avvisi': <Object>[],
          'contorno': {'esito': 'catasto', 'geometria': null, 'particelle': <Object>[], 'mancanti': <Object>[]},
          'errore_contorno': null,
        };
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
      child: MaterialApp(home: Scaffold(body: IdentificaPatrimonio(controllo: controllo))),
    ));
    await tester.pumpAndSettle();
    controllo.ricevi({'tipo': 'pronto'});
    await tester.pumpAndSettle();
    return controllo;
  }

  testWidgets('sede, particelle, clic, rettangolo, anteprima e conferma', (tester) async {
    final vista = await apri(tester);
    expect(chiamate, contains('GET /api/v1/patrimonio/mappa/sedi?anche_senza_posizione=1'));
    expect(find.textContaining('Scegli una sede in alto'), findsOneWidget);

    // scelta della sede (anche quelle senza punto compaiono nell'elenco)
    await tester.enterText(find.byType(TextField).first, 'osped');
    await tester.pumpAndSettle();
    expect(find.text('senza punto'), findsNothing);
    expect(find.textContaining('Cattolica'), findsWidgets);
    await tester.tap(find.text('1RAV – Ospedale di Ravenna'));
    await tester.pumpAndSettle();
    expect(chiamate, contains('GET /api/v1/patrimonio/identifica/stato?sede_id=9'));
    expect(chiamate.where((c) => c.startsWith('GET /api/v1/patrimonio/identifica/particelle?lat=44.4067&lon=12.1862')), hasLength(1));
    final attiva = vista.ultimo('identifica')!;
    expect((attiva['sede'] as Map)['codice'], '1RAV');
    expect((vista.ultimo('id_particelle')!['features'] as List).length, 3);
    expect(vista.ultimo('id_stati')!['stati'], {'H199A012000.1450': 'sede', 'H199A012100.4': 'altra'});
    expect(find.textContaining('Contorno: parziale'), findsOneWidget);
    expect(find.textContaining('fg 121 part 3 (H199)'), findsOneWidget);
    expect(find.text('3 particelle caricate'), findsOneWidget);

    // clic sulla mappa: una nuova da aggiungere, una della sede da togliere
    vista.ricevi({'tipo': 'id_particella', 'rif': 'H199A012100.3', 'proprieta': {'rif': 'H199A012100.3', 'belfiore': 'H199',
      'foglio': 121, 'numero': '3', 'comune': 'Ravenna', 'sedi': <Object>[]}, 'geometria': {'type': 'Polygon', 'coordinates': <Object>[]}});
    vista.ricevi({'tipo': 'id_particella', 'rif': 'H199A012000.1450', 'proprieta': {'rif': 'H199A012000.1450', 'belfiore': 'H199',
      'foglio': 120, 'numero': '1450', 'comune': 'Ravenna', 'sedi': <Object>[]}, 'geometria': null});
    await tester.pumpAndSettle();
    expect(vista.ultimo('id_stati')!['stati'],
        {'H199A012000.1450': 'togli', 'H199A012100.3': 'aggiungi', 'H199A012100.4': 'altra'});
    expect(find.text('Da aggiungere (1)'), findsOneWidget);
    await tester.enterText(find.byKey(const ValueKey('subalterni-H199A012100.3')), '1-2');

    // rettangolo: solo le particelle non della sede
    vista.ricevi({'tipo': 'id_rettangolo', 'particelle': [
      {'rif': 'H199A012100.4', 'proprieta': {'rif': 'H199A012100.4', 'belfiore': 'H199', 'foglio': 121, 'numero': '4', 'sedi': <Object>[]},
        'geometria': null},
    ]});
    await tester.pumpAndSettle();
    expect(find.text('Da aggiungere (2)'), findsOneWidget);
    await tester.tap(find.byTooltip('Non aggiungere').last);
    await tester.pumpAndSettle();
    expect(find.text('Da aggiungere (1)'), findsOneWidget);

    // anteprima e conferma (senza la chiusura delle righe del catasto)
    await tester.tap(find.byKey(const ValueKey('identifica-anteprima')));
    await tester.pumpAndSettle();
    final anteprima = corpi.last as Map;
    expect(anteprima['sede_id'], 9);
    expect((anteprima['aggiungi'] as List).single, containsPair('subalterni', '1-2'));
    expect(anteprima['togli'], [{'rif': 'H199A012000.1450'}]);
    expect(find.textContaining('è anche di: 1RAU'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('op-chiudi-H199A012000.1450')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('identifica-conferma')));
    await tester.pumpAndSettle();
    final conferma = corpi.last as Map;
    expect(conferma['scelte'], ['catasto+H199A012100.3', 'mappa+H199A012100.3', 'mappa-H199A012000.1450']);
    expect(conferma['visure'], isFalse);
    expect(vista.ultimo('contorno')!['id'], 9);
    expect(find.text('Da aggiungere (0)'), findsOneWidget);
    expect(chiamate.where((c) => c == 'GET /api/v1/patrimonio/identifica/stato?sede_id=9'), hasLength(2));
  });

  testWidgets('sede senza punto: la mappa va sul comune, il punto si mette al centro della mappa', (tester) async {
    final vista = await apri(tester);
    stato['sede'] = {...stato['sede']! as Map, 'id': 77, 'codice': '6OCA', 'lat': null, 'lon': null, 'comune': 'Cattolica'};
    addTearDown(() => stato['sede'] = {...stato['sede']! as Map, 'id': 9, 'codice': '1RAV', 'lat': 44.4067, 'lon': 12.1862,
      'comune': 'Ravenna'});
    await tester.enterText(find.byType(TextField).first, '6OCA');
    await tester.pumpAndSettle();
    await tester.tap(find.text('6OCA – Ospedale Cervesi Cattolica'));
    await tester.pumpAndSettle();
    expect(vista.ultimo('id_vai_comune'), {'tipo': 'id_vai_comune', 'nome': 'Cattolica'});
    expect(chiamate.where((c) => c.contains('/identifica/particelle')), isEmpty);
    expect(find.textContaining('La sede non ha il punto'), findsOneWidget);
    vista.ricevi({'tipo': 'id_vista', 'lat': 43.9612, 'lon': 12.7389, 'zoom': 17});
    await tester.pumpAndSettle();
    expect(chiamate.where((c) => c.contains('/identifica/particelle?lat=43.9612')), hasLength(1)); // carica lì
    await tester.tap(find.byKey(const ValueKey('punto-centro')));
    await tester.pumpAndSettle();
    expect(vista.ultimo('id_punto'), {'tipo': 'id_punto', 'lat': 43.9612, 'lon': 12.7389});
    expect(find.textContaining('Nuovo punto: 43.961200'), findsOneWidget);
  });
}
