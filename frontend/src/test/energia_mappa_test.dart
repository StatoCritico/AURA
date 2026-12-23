import 'dart:convert';
import 'dart:io';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/energia/conferma_disegno.dart';
import 'package:atti_pa/ui/energia/fv_calcoli.dart';
import 'package:atti_pa/ui/energia/mappa_impianti.dart';
import 'package:atti_pa/ui/energia/sottoschede.dart';
import 'package:atti_pa/ui/patrimonio/vista_mappa.dart';
import 'package:atti_pa/ui/permessi.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// Energia → Autoproduzione → Mappa: elenco e filtri, disegno di una superficie e di un punto (messaggi della mappa
/// simulati), posa, campi, conferma della potenza, disegno nuovo (impianto creato o associato), salvataggio, cancellazione, sola consultazione.
void main() {
  late List<String> chiamate;
  late List<Object?> corpi;
  late ControlloVistaMappa mappa;

  Map<String, Object?> impianto(int id, String tipo, String stato, {Object? geometria, String? tipologia, int sede = 1, double? kw = 50}) => {
        'id': id, 'codice': null, 'nome': 'Impianto $id', 'tipo': tipo,
        'forma': tipo == 'Fotovoltaico' ? 'superfici' : 'punto', 'fv_tipologia': tipologia, 'stato': stato, 'potenza_kw': kw, 'stima_kw': null,
        'sede': {'id': sede, 'codice': '1ABC', 'denominazione': 'Sede di prova $sede', 'lat': sede == 1 ? 42.0 : null, 'lon': sede == 1 ? 12.0 : null},
        'geometria': geometria,
      };

  // circa 20 × 20 m
  const anello = [[12.0, 42.0], [12.00024151, 42.0], [12.00024151, 42.00018006], [12.0, 42.00018006]];
  Map<String, Object?> superficie({Object? quota, String posa = 'piano', double? inclinazione = 0, double? azimut}) =>
      {'anello': anello, 'quota_m': quota, 'altezza_m': 0.3, 'posa': posa, 'inclinazione': inclinazione, 'azimut': azimut};

  Future<void> apri(WidgetTester tester, {bool modificabile = true, bool mostra = false, bool altri = false}) async {
    tester.view.physicalSize = const Size(1600, 1400);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    addTearDown(PermessoScheda.azzera);
    chiamate = [];
    corpi = [];
    var impianti = [
      impianto(1, 'Fotovoltaico', 'studio'),
      impianto(2, 'Cogenerazione', 'esercizio',
          geometria: {'tipo': 'punto', 'lon': 12.0, 'lat': 42.0, 'livello': 'terra', 'quota_m': 0.0}),
      impianto(3, 'Fotovoltaico', 'esercizio', tipologia: 'terra', sede: 2),
      if (altri) impianto(4, 'Fotovoltaico', 'studio', kw: null),
    ];
    final client = MockClient((r) async {
      chiamate.add('${r.method} ${r.url.path}');
      if (r.body.isNotEmpty) corpi.add(jsonDecode(r.body));
      final p = r.url.path;
      Object corpo = <String, Object>{};
      if (p.endsWith('/patrimonio/mappa/config')) {
        corpo = {'fonti': <Object>[], 'riquadro': [[41.9, 11.9], [42.1, 12.1]], 'zoom_dettaglio': 16, 'edifici3d': ''};
      } else if (p.endsWith('/patrimonio/mappa/sedi')) {
        corpo = {'sedi': [
          {'id': 9, 'codice': '1XYZ', 'denominazione': 'Sede lontana', 'lat': 42.01, 'lon': 12.0, 'tipo': 'edificio'},
          {'id': 1, 'codice': '1ABC', 'denominazione': 'Sede di prova 1', 'lat': 42.0, 'lon': 12.0, 'tipo': 'edificio'},
          {'id': 2, 'codice': '1DEF', 'denominazione': 'Sede senza punto', 'lat': null, 'lon': null, 'tipo': 'edificio'},
        ]};
      } else if (p.endsWith('/impianti/mappa')) {
        corpo = {'impianti': impianti, 'da_disegnare': 2, 'modificabile': modificabile};
      } else if (p.endsWith('/impianti/disegna')) {
        final c = jsonDecode(r.body) as Map<String, dynamic>;
        corpo = {'impianto': {...impianto(7, '${c['tipo']}', '${c['stato']}', kw: c['potenza_kw'] as double?), 'nome': c['denominazione'],
          'geometria': c['geometria']}, 'avvisi': <String>[]};
      } else if (r.method == 'PUT') {
        final id = int.parse(p.split('/')[p.split('/').length - 2]);
        final c = jsonDecode(r.body) as Map<String, dynamic>;
        final i = {...impianti.firstWhere((x) => x['id'] == id), 'geometria': {...(c['geometria'] as Map), 'area_m2': 400.0}, 'fv_tipologia': c['fv_tipologia'],
          if (c['potenza_kw'] != null) 'potenza_kw': c['potenza_kw']};
        corpo = {'impianto': i, 'avvisi': ['Avviso del server']};
      } else if (r.method == 'DELETE') {
        impianti = [for (final x in impianti) p.contains('/${x['id']}/') ? {...x, 'geometria': null} : x];
      }
      return http.Response.bytes(utf8.encode(jsonEncode(corpo)), 200, headers: {'content-type': 'application/json'});
    });
    mappa = ControlloVistaMappa();
    await tester.pumpWidget(Provider<ApiClient>.value(
      value: ApiClient('', client: client),
      child: MaterialApp(
        home: Scaffold(body: PermessoScheda(soloConsultazione: mostra, child: MappaImpiantiPagina(controllo: mappa))),
      ),
    ));
    await tester.pumpAndSettle();
  }

  Finder pulsante(String chiave) => find.byKey(ValueKey(chiave));
  bool attivo(WidgetTester t, String chiave) => t.widget<ButtonStyleButton>(pulsante(chiave)).onPressed != null;
  Future<void> tocca(WidgetTester t, String chiave) async {
    await t.ensureVisible(pulsante(chiave));
    await t.tap(pulsante(chiave));
    await t.pumpAndSettle();
  }

  test('area in pianta come il server', () {
    expect(areaInPianta(anello), closeTo(400, 0.2));
    expect(areaInPianta(anello.sublist(0, 2)), 0);
  });

  test('posa, aree e stima come il server e la mappa', () {
    final casi = jsonDecode(File('test/dati/fv_posa.json').readAsStringSync()) as List;
    for (final c in casi.cast<Map<String, dynamic>>()) {
      final s = c['superficie'] as Map<String, dynamic>, t = c['tipologia'] as String, nome = '${c['nome']}';
      expect(posaDi(s, t), c['posa'], reason: nome);
      expect(areaInPianta(s['anello'] as List), closeTo(c['area_m2'] as num, 0.01), reason: nome);
      expect(areaModuli(s, t), closeTo(c['area_moduli_m2'] as num, 0.01), reason: nome);
      expect(stimaKw([s], t), c['stima_kw'], reason: nome);
    }
    expect(azimutLatoLungo([[12.0, 42.0], [12.001, 42.0], [12.001, 42.0001], [12.0, 42.0001]]), 180);
  });

  test('cambio di scheda con un lavoro non salvato', () async {
    final c = TabControllerGuardato(length: 3, vsync: const TestVSync(), animationDuration: Duration.zero);
    var si = false, chieste = 0;
    TabControllerGuardato.guardia = (serve: () => true, chiedi: () async {
      chieste++;
      return si;
    });
    addTearDown(() => TabControllerGuardato.guardia = null);
    c.animateTo(1);
    await Future<void>.delayed(Duration.zero);
    expect((c.index, chieste), (0, 1));
    si = true;
    c.animateTo(1);
    await Future<void>.delayed(Duration.zero);
    expect((c.index, chieste), (1, 2));
    TabControllerGuardato.guardia = null;
    c.animateTo(2);
    expect(c.index, 2);
    c.dispose();
  });

  testWidgets('elenco, filtri e scelta', (tester) async {
    await apri(tester);
    expect((mappa.ultimo('impianti')!['impianti'] as List).length, 3);
    expect(mappa.ultimo('modo')!['modo'], '3d');
    expect(find.text('da disegnare (2)'), findsOneWidget);
    await tocca(tester, 'stato-esercizio');
    expect([for (final i in mappa.ultimo('impianti')!['impianti'] as List) i['id']], [2, 3]);
    await tocca(tester, 'da-disegnare');
    expect([for (final i in mappa.ultimo('impianti')!['impianti'] as List) i['id']], [3]);
    await tocca(tester, 'impianto-3'); // la sua sede non ha coordinate
    expect(find.textContaining('La sede non ha coordinate'), findsOneWidget);
    expect(mappa.ultimo('imp_vai'), isNull);
    await tocca(tester, 'da-disegnare');
    await tocca(tester, 'impianto-2');
    expect(mappa.ultimo('imp_vai')!['id'], 2);
    // clic su una sede della mappa: filtro sulla sede
    mappa.ricevi({'tipo': 'sede', 'id': 1.0});
    await tester.pumpAndSettle();
    expect([for (final i in mappa.ultimo('impianti')!['impianti'] as List) i['id']], [2]);
  });

  testWidgets('superficie: disegno, quota, potenza e salvataggio', (tester) async {
    await apri(tester);
    mappa.ricevi({'tipo': 'imp_scelto', 'id': 1.0});
    await tester.pumpAndSettle();
    expect(attivo(tester, 'sposta'), isFalse);
    await tocca(tester, 'disegna');
    expect(mappa.ultimo('imp_disegna')!['posa'], isNull); // la decide la mappa dal tetto cliccato
    expect(find.textContaining('Senza scelta: aderente'), findsOneWidget);
    expect(attivo(tester, 'salva'), isFalse);
    expect(attivo(tester, 'chiudi-superficie'), isFalse);
    mappa.ricevi({'tipo': 'imp_misura', 'area_m2': 300.0, 'vertici': 3.0, 'disegno': true});
    await tester.pumpAndSettle();
    expect(find.textContaining('Area in pianta 300 m²', findRichText: true), findsOneWidget);
    expect(find.textContaining('60,0 kWp', findRichText: true), findsOneWidget);
    await tocca(tester, 'chiudi-superficie');
    expect(mappa.ultimo('imp_comando')!['comando'], 'chiudi');

    // la mappa non ha trovato la quota: si scrive
    mappa.ricevi({'tipo': 'imp_bozza', 'superfici': [superficie()], 'punto': null, 'indice': 0.0, 'motivo': 'chiusa'});
    mappa.ricevi({'tipo': 'imp_fine', 'motivo': 'chiusa'});
    mappa.ricevi({'tipo': 'imp_avviso', 'testo': 'Altezza del tetto non trovata'});
    await tester.pumpAndSettle();
    expect(find.text('Altezza del tetto non trovata'), findsOneWidget);
    expect(find.textContaining('Scrivi la quota del tetto (superficie 1)'), findsOneWidget);
    expect(attivo(tester, 'salva'), isFalse);
    final quota = find.widgetWithText(TextFormField, 'Quota del tetto (m)');
    await tester.enterText(quota, '7,5');
    await tester.pumpAndSettle();
    expect(((mappa.ultimo('imp_bozza')!['bozza'] as Map)['superfici'] as List)[0]['quota_m'], 7.5);
    Map<String, dynamic> inviata() => (((mappa.ultimo('imp_bozza')!['bozza'] as Map)['superfici'] as List)[0] as Map).cast<String, dynamic>();
    expect(find.textContaining('80,0 kWp', findRichText: true), findsOneWidget);
    // tetto piano con un'inclinazione: file su supporti, verso sud
    await tester.enterText(find.widgetWithText(TextFormField, 'Inclinazione (°)'), '15');
    await tester.pumpAndSettle();
    expect((inviata()['posa'], inviata()['inclinazione'], inviata()['azimut']), ('file', 15.0, 180.0));
    expect(find.textContaining('40,0 kWp', findRichText: true), findsOneWidget);
    // aderente: inclinazione e azimut li legge la mappa dalla falda
    await tocca(tester, 'posa-aderente');
    expect((inviata()['posa'], inviata()['inclinazione'], inviata()['altezza_m']), ('aderente', null, 0.15));
    expect(mappa.ultimo('imp_comando')!['comando'], 'falda');
    mappa.ricevi({'tipo': 'imp_bozza', 'superfici': [superficie(quota: 7.5, posa: 'aderente', inclinazione: 60, azimut: 90)], 'punto': null,
      'indice': 0.0, 'motivo': 'falda'});
    await tester.pumpAndSettle();
    expect(find.textContaining('moduli 800 m²', findRichText: true), findsOneWidget);
    expect(find.textContaining('160,1 kWp', findRichText: true), findsOneWidget);
    // pensilina: altezza 3 m, fuori da 2,5-5 non passa; 5° sul lato lungo
    await tocca(tester, 'posa-pensilina');
    expect((inviata()['posa'], inviata()['inclinazione']), ('piano', 5.0));
    expect(quota, findsNothing);
    final altezza = find.widgetWithText(TextFormField, 'Altezza pensilina (m)');
    await tester.enterText(altezza, '9');
    await tester.pumpAndSettle();
    expect(find.text('Da 2,5 a 5'), findsOneWidget);
    expect(((mappa.ultimo('imp_bozza')!['bozza'] as Map)['superfici'] as List)[0]['altezza_m'], 3.0);
    await tester.enterText(altezza, '4');
    await tester.pumpAndSettle();
    // la stima è cambiata: si conferma la potenza; quella in archivio (50 kW) resta, se non si sostituisce
    await tocca(tester, 'salva');
    expect(find.text('Tieni la potenza in archivio: 50 kW'), findsOneWidget);
    expect(chiamate.last, isNot(startsWith('PUT')));
    await tester.tap(find.text('Torna al disegno'));
    await tester.pumpAndSettle();
    await tocca(tester, 'salva');
    await tocca(tester, 'conferma-sostituisci');
    expect(find.widgetWithText(TextField, '80,3'), findsOneWidget);
    await tester.enterText(pulsante('conferma-potenza'), '-1');
    await tester.pumpAndSettle();
    expect(attivo(tester, 'conferma-salva'), isFalse);
    await tester.enterText(pulsante('conferma-potenza'), '78,5');
    await tester.pumpAndSettle();
    await tocca(tester, 'conferma-salva');
    expect(chiamate.last, 'PUT /api/v1/energia/impianti/1/geometria');
    final c = corpi.last! as Map;
    expect(c['potenza_kw'], 78.5);
    expect((c['fv_tipologia'], c['geometria']['superfici'][0]['altezza_m']), ('pensilina', 4.0));
    expect(mappa.ultimo('imp_bozza')!['bozza'], isNull);
    expect(find.text('Avviso del server'), findsOneWidget);
    expect(find.text('da disegnare (1)'), findsOneWidget);
  });

  Future<void> disegnaNuovo(WidgetTester tester, String voce, Map<String, Object?> bozza) async {
    await tocca(tester, 'nuovo-disegno');
    await tester.tap(find.byKey(ValueKey('nuovo-$voce')));
    await tester.pumpAndSettle();
    expect((mappa.ultimo('imp_bozza')!['bozza'] as Map)['id'], isNull);
    expect(mappa.ultimo('imp_disegna'), isNotNull);
    mappa.ricevi({'tipo': 'imp_bozza', 'superfici': <Object>[], 'punto': null, 'indice': null, 'motivo': 'chiusa', ...bozza});
    mappa.ricevi({'tipo': 'imp_fine', 'motivo': 'chiusa'});
    await tester.pumpAndSettle();
    await tocca(tester, 'salva');
  }

  testWidgets('disegno nuovo: impianto creato', (tester) async {
    await apri(tester);
    await disegnaNuovo(tester, 'Fotovoltaico su tetto', {'superfici': [superficie(quota: 9)], 'indice': 0.0});
    // sede più vicina, nome proposto, potenza stimata
    expect(find.widgetWithText(TextField, 'Fotovoltaico su tetto – Sede di prova 1'), findsOneWidget);
    expect(find.widgetWithText(TextField, '80'), findsOneWidget);
    await tester.enterText(pulsante('conferma-potenza'), '75');
    await tester.pumpAndSettle();
    await tocca(tester, 'conferma-salva');
    expect(chiamate.last, 'POST /api/v1/energia/impianti/disegna');
    final c = corpi.last! as Map;
    expect((c['tipo'], c['fv_tipologia'], c['sede_id'], c['stato'], c['potenza_kw']), ('Fotovoltaico', 'tetto', 1, 'studio', 75.0));
    expect(((c['geometria'] as Map)['superfici'] as List)[0]['posa'], 'piano');
    expect(pulsante('impianto-7'), findsOneWidget);
  });

  testWidgets('disegno nuovo: associato a un impianto', (tester) async {
    await apri(tester, altri: true);
    await disegnaNuovo(tester, 'Fotovoltaico a terra', {'superfici': [superficie(quota: 0, posa: 'file', inclinazione: 30, azimut: 180)], 'indice': 0.0});
    await tester.tap(find.text('Impianto esistente'));
    await tester.pumpAndSettle();
    expect(find.descendant(of: find.byType(ConfermaDisegno), matching: find.byType(ListTile)), findsNWidgets(3)); // niente cogenerazione
    expect(attivo(tester, 'conferma-salva'), isFalse);
    // prima quelli della sede: 1 e 4, poi il 3
    double y(int id) => tester.getTopLeft(pulsante('associa-$id')).dy;
    expect(y(1) < y(4) && y(4) < y(3), isTrue);
    // ha già una potenza: si tiene se non si dice altro
    await tocca(tester, 'associa-1');
    expect(find.text('Tieni la potenza in archivio: 50 kW'), findsOneWidget);
    expect(pulsante('conferma-potenza'), findsNothing);
    // vuota: si compila con quella confermata
    await tester.enterText(pulsante('conferma-cerca'), 'impianto 4');
    await tester.pumpAndSettle();
    expect(pulsante('associa-1'), findsNothing);
    await tocca(tester, 'associa-4');
    expect(find.widgetWithText(TextField, '40'), findsOneWidget);
    await tocca(tester, 'conferma-salva');
    expect(chiamate.last, 'PUT /api/v1/energia/impianti/4/geometria');
    expect(((corpi.last! as Map)['potenza_kw'], (corpi.last! as Map)['fv_tipologia']), (40.0, 'terra'));
  });

  testWidgets('disegno nuovo: punto senza potenza', (tester) async {
    await apri(tester);
    await disegnaNuovo(tester, 'Cogenerazione', {'punto': {'lon': 12.0, 'lat': 42.0, 'livello': 'terra', 'quota_m': 0.0}});
    expect(find.text('Se non la sai lascia vuoto'), findsOneWidget);
    await tocca(tester, 'conferma-salva');
    final c = corpi.last! as Map;
    expect((c['tipo'], c.containsKey('potenza_kw'), (c['geometria'] as Map)['tipo']), ('Cogenerazione', false, 'punto'));
  });

  testWidgets('punto: livello, quota, annulla e cancella', (tester) async {
    await apri(tester);
    await tocca(tester, 'impianto-2');
    await tocca(tester, 'sposta');
    await tester.tap(find.text('In copertura'));
    await tester.pumpAndSettle();
    expect(find.text('Scrivi la quota della copertura'), findsOneWidget);
    mappa.ricevi({'tipo': 'imp_bozza', 'superfici': [], 'indice': null, 'motivo': 'punto',
      'punto': {'lon': 12.0001, 'lat': 42.0, 'livello': 'copertura', 'quota_m': 12.0}});
    await tester.pumpAndSettle();
    expect(attivo(tester, 'salva'), isTrue);
    // un altro impianto: chiede conferma perché il disegno non è salvato
    await tocca(tester, 'impianto-1');
    expect(find.text('Disegno non salvato'), findsOneWidget);
    await tester.tap(find.text('Annulla'));
    await tester.pumpAndSettle();
    await tocca(tester, 'salva');
    expect((corpi.last! as Map)['geometria'], {'lon': 12.0001, 'lat': 42.0, 'livello': 'copertura', 'quota_m': 12.0, 'tipo': 'punto'});
    expect((corpi.last! as Map).containsKey('fv_tipologia'), isFalse);
    await tocca(tester, 'cancella');
    await tester.tap(find.text('Conferma'));
    await tester.pumpAndSettle();
    expect(chiamate, contains('DELETE /api/v1/energia/impianti/2/geometria'));
    expect(find.text('da disegnare (3)'), findsOneWidget);
  });

  testWidgets('sola consultazione', (tester) async {
    await apri(tester, mostra: true, modificabile: false);
    await tocca(tester, 'impianto-2');
    final prima = mappa.inviati.length;
    await tester.tap(pulsante('sposta'), warnIfMissed: false);
    await tester.tap(pulsante('disegna'), warnIfMissed: false);
    await tester.pumpAndSettle();
    expect(mappa.inviati.length, prima);
    expect(pulsante('salva'), findsNothing);
  });
}
