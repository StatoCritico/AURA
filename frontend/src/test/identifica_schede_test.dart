import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/patrimonio/identifica_schede.dart';
import 'package:atti_pa/ui/patrimonio/navigazione.dart';
import 'package:atti_pa/ui/patrimonio/vista_mappa.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// Patrimonio → Identifica in tre schede (22/12/2026): filtri (tipo, possesso, area) sulle sedi e sulle particelle del
/// catasto mandate alla mappa, clic su una particella del catasto → scheda con associa, tabelle sedi/unità con
/// «Associa alla sede», nuova sede da una particella, controlli con «Apri sulla mappa» e «Conferma la proposta».
void main() {
  late List<String> chiamate;
  late Map<String, Object?> corpi;

  Map<String, Object?> sede(int id, String codice, String nome, String comune, String prov, int ambito,
          {String tipo = 'edificio', String? possesso = 'proprieta', bool reddito = false, bool ambitoSede = false}) =>
      {'id': id, 'codice': codice, 'denominazione': nome, 'tipo': tipo, 'categoria': null, 'possesso': possesso,
        'da_reddito': reddito, 'dismessa': false, 'indirizzo': null, 'lat': ambitoSede ? null : 44.4, 'lon': ambitoSede ? null : 12.2,
        'sede_ambito': ambitoSede, 'comune_id': 1, 'comune': comune, 'provincia': prov, 'regione': 'Emilia-Romagna',
        'ambito': ambito, 'ambito_nome': 'X', 'belfiore': null};

  Map<String, Object?> unita(int id, int? sedeId, bool associata, String comune, String prov, int ambito, String bel,
          {String tipo = 'F', int? proposta, String fg = '1', String part = '1', String? sub = '1', bool forma = true}) =>
      {'id': id, 'sede_id': sedeId, 'associata': associata, 'sede_proposta_id': proposta,
        'proposta_motivo': proposta == null ? null : 'il punto della sede è nella particella', 'tipo': tipo, 'comune': comune,
        'provincia': prov, 'regione': 'Emilia-Romagna', 'ambito': ambito, 'belfiore': bel, 'sezione': null, 'foglio': fg,
        'particella': part, 'subalterno': tipo == 'T' ? null : sub, 'categoria': tipo == 'T' ? null : 'B/2', 'classe': null,
        'consistenza': null, 'rendita': 100.5, 'superficie': null, 'qualita': tipo == 'T' ? 'SEMINATIVO' : null,
        'superficie_terreno': null, 'reddito_dominicale': null, 'indirizzo': 'VIA ROMA 1', 'piano': null, 'origine': 'agenzia',
        'visto_il': '2026-12-22', 'rif': null, 'lat': forma ? 44.4 : null, 'lon': forma ? 12.2 : null, 'forma': forma, 'documenti': {}};

  final dati = {
    'installata': true,
    'ricerche': {'H199': {'stato': 'fatta', 'trovate': 3, 'mancanti': 1, 'errore': null}},
    'ambiti': [{'numero': 1, 'nome': 'Ravenna'}, {'numero': 6, 'nome': 'Rimini'}],
    'possessi': ['indisponibile', 'proprieta', 'locazione', 'comodato', 'concessione'],
    'sedi': [
      sede(9, '1RAV', 'Ospedale di Ravenna', 'Ravenna', 'RA', 1),
      sede(8, '1RAU', 'Casa Circondariale', 'Ravenna', 'RA', 1, possesso: 'locazione'),
      sede(30, '1XXX', 'Ambito Ravenna – da associare', 'Ravenna', 'RA', 1, tipo: 'raggruppamento', ambitoSede: true),
      sede(70, '6TER', 'Terreno di Rimini', 'Rimini', 'RN', 6, tipo: 'terreno'),
      sede(71, '6RED', 'Appartamento a reddito', 'Rimini', 'RN', 6, reddito: true),
    ],
    'unita': [
      unita(1, 9, true, 'Ravenna', 'RA', 1, 'H199', fg: '120', part: '1450'),
      unita(2, 30, false, 'Ravenna', 'RA', 1, 'H199', fg: '120', part: '1450', sub: '2', proposta: 9),
      unita(3, 30, false, 'Ravenna', 'RA', 1, 'H199', fg: '98', part: '8'),
      unita(4, null, false, 'Rimini', 'RN', 6, 'H294', tipo: 'T', forma: false),
    ],
  };
  Map<String, Object?> forma(String rif, String stato, List<int> ids) => {
        'type': 'Feature',
        'id': rif,
        'geometry': {'type': 'Polygon', 'coordinates': [[[12.1, 44.4], [12.2, 44.4], [12.2, 44.5], [12.1, 44.4]]]},
        'properties': {'rif': rif, 'belfiore': 'H199', 'foglio': 120, 'numero': '1450', 'unita': ids, 'sedi': [9, 30],
          'stato': stato, 'lat': 44.4, 'lon': 12.2},
      };
  final forme = {'type': 'FeatureCollection', 'features': [forma('H199A012000.1450', 'mista', [1, 2]), forma('H199A009800.8', 'da_associare', [3])]};
  final controlli = {
    'controlli': [
      {'tipo': 'sede_senza_catasto', 'gravita': 'alta', 'testo': '1RAU Casa Circondariale: nessuna unità catastale associata',
        'sede_id': 8, 'catasto_ids': [], 'lat': 44.4, 'lon': 12.2, 'comune': 'Ravenna', 'provincia': 'RA', 'regione': 'Emilia-Romagna',
        'ambito': 1, 'tipo_sede': 'edificio', 'possesso': 'locazione', 'da_reddito': false, 'tipo_catasto': null},
      {'tipo': 'proposta', 'gravita': 'bassa', 'testo': 'H199 fg 120 part 1450 sub 2: da associare, proposta 1RAV',
        'sede_id': null, 'catasto_ids': [2], 'lat': 44.4, 'lon': 12.2, 'comune': 'Ravenna', 'provincia': 'RA',
        'regione': 'Emilia-Romagna', 'ambito': 1, 'tipo_sede': null, 'possesso': null, 'da_reddito': null, 'tipo_catasto': 'F'},
      {'tipo': 'fuori_ente', 'gravita': 'media', 'testo': 'H294 fg 1 part 1: comune fuori dall\'area dell\'ente', 'sede_id': null,
        'catasto_ids': [4], 'lat': null, 'lon': null, 'comune': 'Rimini', 'provincia': 'RN', 'regione': 'Emilia-Romagna',
        'ambito': 6, 'tipo_sede': null, 'possesso': null, 'da_reddito': null, 'tipo_catasto': 'T'},
    ],
    'conteggi': {'sede_senza_catasto': 1, 'proposta': 1, 'fuori_ente': 1},
    'ultimo_elenco': '2026-12-22',
  };

  Future<ControlloVistaMappa> apri(WidgetTester tester) async {
    tester.view.physicalSize = const Size(1900, 1300);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    chiamate = [];
    corpi = {};
    final client = MockClient((r) async {
      chiamate.add('${r.method} ${r.url.path.split('/patrimonio').last}');
      if (r.body.isNotEmpty) corpi['${r.method} ${r.url.path.split('/patrimonio').last}'] = jsonDecode(r.body);
      final p = r.url.path;
      Object corpo;
      if (p.endsWith('/mappa/config')) {
        corpo = {'fonti': <Object>[], 'riquadro': [[43.7, 11.4], [44.8, 12.85]], 'zoom_dettaglio': 16, 'edifici3d': ''};
      } else if (p.endsWith('/mappa/sedi')) {
        corpo = {'sedi': [for (final s in dati['sedi'] as List) s], 'diagnosi': {'totale': 5}};
      } else if (p.endsWith('/identifica/dati')) {
        corpo = dati;
      } else if (p.endsWith('/identifica/forme')) {
        corpo = forme;
      } else if (p.endsWith('/identifica/stato')) {
        corpo = {
          'sede': {'id': 8, 'codice': '1RAU', 'denominazione': 'Casa Circondariale', 'tipo': 'edificio', 'lat': 44.4, 'lon': 12.2,
            'comune': 'Ravenna', 'belfiore': 'H199', 'indirizzo': null},
          'particelle': <Object>[], 'identificate': <Object>[], 'contorno': null, 'codici_comuni': {'comuni': 7896}, 'installata': true,
        };
      } else if (p.endsWith('/identifica/particelle')) {
        corpo = {'type': 'FeatureCollection', 'features': <Object>[]};
      } else if (p.endsWith('/identifica/controlli')) {
        corpo = controlli;
      } else if (p.endsWith('/identifica/nuova_sede') && r.method == 'GET') {
        corpo = {'codice': '1RAA', 'denominazione': 'Fabbricato Via Roma 1, Ravenna', 'tipo': 'edificio', 'categoria': null,
          'possesso': 'proprieta', 'comune_id': 1, 'comune': 'Ravenna', 'ambito': 1, 'indirizzo': 'VIA ROMA 1', 'lat': 44.4,
          'lon': 12.2, 'catasto_ids': [3]};
      } else if (p.endsWith('/identifica/documento/3')) {
        return http.Response('{"detail": {"messaggio": "Nessuna planimetria", "richiedibile": true}}', 404,
            headers: {'content-type': 'application/json'});
      } else {
        corpo = {'associate': 1, 'contorno': 1, 'documenti': 0};
      }
      return http.Response.bytes(utf8.encode(jsonEncode(corpo)), 200, headers: {'content-type': 'application/json'});
    });
    final controllo = ControlloVistaMappa();
    await tester.pumpWidget(MultiProvider(
      providers: [
        Provider<ApiClient>.value(value: ApiClient('', client: client)),
        ChangeNotifierProvider(create: (_) => NavigatorePatrimonio()),
      ],
      child: MaterialApp(home: Scaffold(body: IdentificaSchede(controllo: controllo))),
    ));
    await tester.pumpAndSettle();
    controllo.ricevi({'tipo': 'pronto'});
    await tester.pumpAndSettle();
    return controllo;
  }

  List<String> rifMandati(ControlloVistaMappa c) {
    final m = c.inviati.lastWhere((x) => x['tipo'] == 'id_catasto');
    return [for (final f in m['features'] as List) '${((f as Map)['properties'] as Map)['rif']}'];
  }

  List<Object?> sediMandate(ControlloVistaMappa c) =>
      [for (final s in c.inviati.lastWhere((x) => x['tipo'] == 'sedi')['sedi'] as List) (s as Map)['id']];

  testWidgets('mappa: catasto e sedi filtrati, clic su una particella del catasto e associazione', (tester) async {
    final c = await apri(tester);
    expect(rifMandati(c), ['H199A012000.1450', 'H199A009800.8']);
    expect(c.inviati.any((m) => m['tipo'] == 'identifica' && m['attiva'] == true && m['sede'] == null), isTrue);
    expect(find.text('Tabelle (3 da associare)'), findsOneWidget);
    expect(find.textContaining('1 unità senza forma'), findsOneWidget);

    // tipo «Terreni»: niente particelle di fabbricati, solo la sede terreno
    await tester.tap(find.byKey(const ValueKey('tipo-terreni')));
    await tester.pumpAndSettle();
    expect(rifMandati(c), isEmpty);
    expect(sediMandate(c), [70]);
    await tester.tap(find.byKey(const ValueKey('tipo-terreni')));
    await tester.tap(find.byKey(const ValueKey('tipo-da_reddito')));
    await tester.pumpAndSettle();
    expect(sediMandate(c), [71]);
    await tester.tap(find.byKey(const ValueKey('azzera-filtri')));
    await tester.pumpAndSettle();
    // livello «Da associare» spento
    await tester.tap(find.byKey(const ValueKey('livello-da_associare')));
    await tester.pumpAndSettle();
    expect(rifMandati(c), ['H199A012000.1450']);

    // clic su una particella del catasto: scheda con le due unità, proposta 1RAV preselezionata
    c.ricevi({'tipo': 'id_catasto_clic', 'rif': 'H199A012000.1450', 'unita': [1, 2], 'stato': 'mista'});
    await tester.pumpAndSettle();
    expect(find.text('Particella H199A012000.1450'), findsOneWidget);
    expect(find.textContaining('proposta: 1RAV'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('scheda-unita-1'))); // solo la sub 2
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('scheda-associa')));
    await tester.pumpAndSettle();
    expect(corpi['POST /identifica/associa'], {'catasto_ids': [2], 'sede_id': 9});
  });

  testWidgets('tabelle: sede a sinistra, unità della sede e da associare a destra; nuova sede da una particella',
      (tester) async {
    await apri(tester);
    await tester.tap(find.byKey(const ValueKey('scheda-tabelle')));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('sede-30')), findsNothing); // la sede di ambito non è fra le sedi
    await tester.tap(find.byKey(const ValueKey('sede-9')));
    await tester.pumpAndSettle();
    expect(find.text('Associate alla sede (1)'), findsOneWidget);
    expect(find.text('Proposte per questa sede (1)'), findsOneWidget);
    expect(find.text('Da associare nello stesso comune (1)'), findsOneWidget);
    await tester.tap(find.descendant(of: find.byKey(const ValueKey('unita-2')), matching: find.byType(Checkbox)));
    await tester.tap(find.descendant(of: find.byKey(const ValueKey('unita-3')), matching: find.byType(Checkbox)));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('associa-scelte')));
    await tester.pumpAndSettle();
    expect(corpi['POST /identifica/associa'], {'catasto_ids': [2, 3], 'sede_id': 9});

    await tester.tap(find.byKey(const ValueKey('sede-9')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('nuova-sede-3')));
    await tester.pumpAndSettle();
    expect(find.text('Nuova sede da questa particella'), findsOneWidget);
    await tester.enterText(find.byKey(const ValueKey('nuova-nome')), 'Uffici in via Roma');
    await tester.tap(find.byKey(const ValueKey('nuova-crea')));
    await tester.pumpAndSettle();
    final n = corpi['POST /identifica/nuova_sede'] as Map;
    expect((n['codice'], n['denominazione'], n['tipo'], n['lat']), ('1RAA', 'Uffici in via Roma', 'edificio', 44.4));
    expect(n['catasto_ids'], [3]);
  });

  testWidgets('controlli: filtri per tipo e area, apri sulla mappa, conferma la proposta', (tester) async {
    final c = await apri(tester);
    await tester.tap(find.byKey(const ValueKey('scheda-controlli')));
    await tester.pumpAndSettle();
    expect(chiamate, contains('GET /identifica/controlli'));
    expect(find.text('Controlli (3)'), findsOneWidget);
    expect(find.textContaining('nessuna unità catastale associata'), findsOneWidget);
    // filtro possesso «Locazione»: resta solo la sede in locazione
    await tester.tap(find.byKey(const ValueKey('filtro-possesso')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Locazione').last);
    await tester.pumpAndSettle();
    expect(find.textContaining('nessuna unità catastale associata'), findsOneWidget);
    expect(find.textContaining('proposta 1RAV'), findsNothing);
    await tester.tap(find.byKey(const ValueKey('azzera-filtri')));
    await tester.pumpAndSettle();
    // conferma della proposta
    final i = 1; // ordine del server: alta, bassa, media
    await tester.tap(find.byKey(ValueKey('conferma-$i')));
    await tester.pumpAndSettle();
    expect(corpi['POST /identifica/associa'], {'catasto_ids': [2], 'sede_id': 9});
    // apri sulla mappa: torna alla mappa e vola sul punto
    await tester.tap(find.byKey(const ValueKey('scheda-controlli')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('apri-mappa-0')));
    await tester.pumpAndSettle(const Duration(milliseconds: 400));
    expect(c.inviati.any((m) => m['tipo'] == 'id_vola' && m['lat'] == 44.4), isTrue);
    expect(chiamate, contains('GET /identifica/stato')); // la sede del controllo scelta sulla mappa
  });
}
