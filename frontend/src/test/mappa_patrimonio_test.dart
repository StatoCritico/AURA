import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/crediti.dart';
import 'package:atti_pa/ui/navigazione.dart';
import 'package:atti_pa/ui/patrimonio/mappa_page.dart';
import 'package:atti_pa/ui/patrimonio/navigazione.dart';
import 'package:atti_pa/ui/patrimonio/vista_mappa.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// Mappa del Patrimonio: la pagina tiene comandi e livelli e parla con la mappa web (web/mappa3d,
/// MapLibre ripresa da EuGEnio) con messaggi. Livelli predefiniti (ortofoto AGEA accesa; dismesse,
/// particelle e contorni spenti, questi ultimi solo da zoom 16), apertura sulle tre province
/// romagnole, filtro per ambito, 2D/3D, clic su una sede → scheda, riepilogo delle coordinate;
/// categorie (legenda), nomi e codici delle sedi fino a un livello, nomi dei comuni, contorni.
void main() {
  late List<String> chiamate;

  final fonti = [
    {'id': 'mappa', 'nome': 'Mappa', 'tipo': 'xyz', 'attribuzione': 'OSM', 'zoom_min': 0, 'zoom_max': 19,
      'sovrapposta': false, 'diretta': {'url': 'https://tile.openstreetmap.org/{z}/{x}/{y}.png'}},
    {'id': 'ortofoto', 'nome': 'Ortofoto AGEA', 'tipo': 'xyz', 'attribuzione': 'AGEA {anni} (CC BY 4.0)', 'zoom_min': 6,
      'zoom_max': 18, 'sovrapposta': false, 'anni': [2024, 2023, 2022],
      'diretta': {'url': 'https://geoportale.agea.gov.it/image/rest/services/AgEA/Ortofoto_AgEA_{anno}/ImageServer/tile/{z}/{y}/{x}'}},
    {'id': 'catasto', 'nome': 'Particelle catastali', 'tipo': 'wms', 'attribuzione': 'AdE', 'zoom_min': 16,
      'zoom_max': 19, 'sovrapposta': true},
    {'id': 'fabbricati', 'nome': 'Contorni degli edifici', 'tipo': 'wms', 'attribuzione': 'AdE', 'zoom_min': 16,
      'zoom_max': 19, 'sovrapposta': true},
  ];
  final sedi = [
    {'id': 1, 'codice': '1RAV', 'denominazione': 'Ospedale', 'lat': 44.4067, 'lon': 12.1862, 'tipo': 'edificio', 'dismessa': false,
      'categoria': 'ospedale'},
    {'id': 2, 'codice': '4TER', 'denominazione': 'Terreno', 'lat': 44.14, 'lon': 12.24, 'tipo': 'terreno', 'dismessa': false, 'categoria': 'terreno'},
    {'id': 3, 'codice': '6VEC', 'denominazione': 'Vecchia sede', 'lat': 44.06, 'lon': 12.57, 'tipo': 'edificio', 'dismessa': true},
  ];
  final riquadroEnte = [
    [43.70, 11.40],
    [44.80, 12.85],
  ];

  Future<ControlloVistaMappa> apri(WidgetTester tester, {List<Object>? elencoSedi, Map<String, Object>? diagnosi}) async {
    tester.view.physicalSize = const Size(1600, 1200);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    chiamate = [];
    final client = MockClient((r) async {
      chiamate.add('${r.url.path}${r.url.hasQuery ? '?${r.url.query}' : ''}');
      final p = r.url.path;
      Object corpo;
      if (p.endsWith('/mappa/config')) {
        corpo = {'fonti': fonti, 'riquadro': riquadroEnte, 'territorio': 'Provincia', 'centro': [44.25, 12.125], 'zoom': 9,
          'zoom_dettaglio': 16,
          'edifici3d': 'https://eugenio.statocritico.it'};
      } else if (p.endsWith('/mappa/sedi')) {
        final ambito = r.url.queryParameters['f.ambito_id'];
        corpo = {
          'sedi': ambito == '2' ? [sedi[1]] : (elencoSedi ?? sedi),
          'diagnosi': diagnosi ?? {'totale': 3, 'con_coordinate': 3, 'messaggio': '3 sedi, 3 con coordinate'},
        };
      } else if (p.endsWith('/ambiti/voci')) {
        corpo = {'voci': [{'id': 2, 'etichetta': 'Forlì'}]};
      } else if (p.endsWith('/sedi/2')) {
        corpo = {
          'etichetta': '4TER – Terreno',
          'riga': {'id': 2, 'codice': '4TER', 'denominazione': 'Terreno', 'tipo': 'terreno'},
          'etichette': <String, Object>{},
          'collegati': <String, Object>{},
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
      child: MaterialApp(home: Scaffold(body: MappaPatrimonio(controllo: controllo))),
    ));
    await tester.pumpAndSettle();
    return controllo;
  }

  bool acceso(WidgetTester tester, String id) =>
      tester.widget<CheckboxListTile>(find.byKey(ValueKey('livello-$id'))).value == true;

  testWidgets('sedi in costruzione: livello acceso, conteggio e spegnimento', (tester) async {
    final vista = await apri(tester, elencoSedi: [
      ...sedi.take(2),
      {...sedi.first, 'id': 7, 'codice': '4CAN', 'in_costruzione': true},
    ]);
    expect(acceso(tester, 'costruzione'), isTrue);
    expect(find.text('Sedi in costruzione (1)'), findsOneWidget);
    expect(find.text('3 sedi sulla mappa'), findsOneWidget);
    expect((vista.ultimo('sedi')!['sedi'] as List).cast<Map>().last['in_costruzione'], isTrue);
    await tester.tap(find.byKey(const ValueKey('livello-costruzione')));
    await tester.pumpAndSettle();
    expect((vista.ultimo('livelli')!['livelli'] as Map)['costruzione'], isFalse);
    expect(find.text('2 sedi sulla mappa'), findsOneWidget);
  });

  testWidgets('modelli BIM: filtro, conteggio e «Apri nel BIM» con la sede scelta', (tester) async {
    final vista = await apri(tester, elencoSedi: [
      {...sedi[0], 'modelli_bim': 0},
      {...sedi[1], 'modelli_bim': 2},
    ]);
    expect(find.text('Solo con modello BIM (1)'), findsOneWidget);
    expect(acceso(tester, 'solo_bim'), isFalse);
    // la riga dei comandi non cambia: la scelta sta fra i livelli
    expect(find.descendant(of: find.byType(Wrap).first, matching: find.textContaining('BIM')), findsNothing);
    await tester.tap(find.byKey(const ValueKey('livello-solo_bim')));
    await tester.pumpAndSettle();
    expect((vista.ultimo('livelli')!['livelli'] as Map)['solo_bim'], isTrue);
    expect(find.text('1 sedi sulla mappa'), findsOneWidget);
    vista.suMessaggio!({'tipo': 'sede', 'id': 2});
    await tester.pumpAndSettle();
    await tester.tap(find.text('Apri nel BIM (2 modelli)'));
    await tester.pumpAndSettle();
    expect(NavigazioneAura.istanza.richiesta!.voce, 'bim');
    expect(NavigazioneAura.istanza.prendiParametri('bim')!['sede'], {'id': 2, 'codice': '4TER', 'nome': 'Terreno'});
  });

  testWidgets('senza il permesso sul BIM (dato assente) niente filtro né pulsante', (tester) async {
    final vista = await apri(tester);
    expect(find.byKey(const ValueKey('livello-solo_bim')), findsNothing);
    vista.suMessaggio!({'tipo': 'sede', 'id': 2});
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('apri-nel-bim')), findsNothing);
  });

  testWidgets('livelli predefiniti, configurazione e sedi mandate alla mappa', (tester) async {
    final vista = await apri(tester);
    expect(find.byKey(const ValueKey('vista-mappa')), findsOneWidget);
    // nessun widget Flutter sopra la mappa: rotella e trascinamento arrivano all'iframe
    expect(find.byKey(const ValueKey('vista-mappa')).hitTestable(), findsOneWidget);
    expect(acceso(tester, 'ortofoto'), isTrue);
    expect(acceso(tester, 'mappa'), isFalse);
    expect(acceso(tester, 'confini'), isTrue);
    expect(find.text('Confini amministrativi'), findsOneWidget);
    expect(acceso(tester, 'edificio'), isTrue);
    expect(acceso(tester, 'terreno'), isTrue);
    expect(find.byKey(const ValueKey('livello-raggruppamento')), findsNothing);
    expect(MappaPatrimonio.livelliPredefiniti.containsKey('raggruppamento'), isFalse);
    expect(acceso(tester, 'dismesse'), isFalse);
    expect(acceso(tester, 'catasto'), isFalse);
    expect(acceso(tester, 'fabbricati'), isFalse);
    expect(find.text('visibile da zoom 16'), findsNWidgets(2));
    expect(MappaPatrimonio.livelliPredefiniti['ortofoto'], isTrue);
    expect(MappaPatrimonio.riquadroItalia, [
      [36.6, 6.6],
      [47.1, 18.6],
    ]);

    // la mappa, pronta, riceve la configurazione (fonti AGEA, territorio dell'ente, archivi 3D), i livelli e le sedi
    final conf = vista.ultimo('configura')!;
    expect((conf['config'] as Map)['riquadro'], riquadroEnte);
    expect((conf['config'] as Map)['edifici3d'], 'https://eugenio.statocritico.it');
    expect(conf['tessere'], endsWith('/api/v1/patrimonio/mappa/tessere'));
    expect(conf['prova'], endsWith('/api/v1/patrimonio/mappa/prova-tessere'));
    expect(conf['livelli'], MappaPatrimonio.livelliPredefiniti);
    expect(conf['contorni'], endsWith('/api/v1/patrimonio/mappa/contorni'));
    expect(conf['etichette'], {'nomi': 1, 'codici': 2}); // nomi degli ospedali, codici fino al distretto
    expect(acceso(tester, 'comuni'), isTrue);
    expect(acceso(tester, 'contorni'), isTrue);
    expect(find.textContaining('visibile da zoom 15'), findsOneWidget);
    expect(find.text('Ospedali: più grandi e più chiari (1)'), findsOneWidget);
    expect(find.text('Distretto (0)'), findsOneWidget);
    expect(find.textContaining('più piccoli e più scuri (1)'), findsOneWidget); // terreno (la dismessa non conta)
    final ortofoto = ((conf['config'] as Map)['fonti'] as List).cast<Map>().firstWhere((f) => f['id'] == 'ortofoto');
    expect((ortofoto['diretta'] as Map)['url'], contains('geoportale.agea.gov.it'));
    final inviate = vista.ultimo('sedi')!;
    expect((inviate['sedi'] as List).length, 3);
    expect(inviate['inquadra'], isFalse); // senza ambito resta il territorio dell'ente
    expect(find.text('2 sedi sulla mappa'), findsOneWidget);

    // livelli: ogni cambio va alla mappa
    await tester.tap(find.byKey(const ValueKey('livello-confini')));
    await tester.pumpAndSettle();
    expect((vista.ultimo('livelli')!['livelli'] as Map)['confini'], isFalse);
    await tester.tap(find.byKey(const ValueKey('livello-confini')));
    await tester.pumpAndSettle();
    expect((vista.ultimo('livelli')!['livelli'] as Map)['confini'], isTrue);
    await tester.tap(find.byKey(const ValueKey('livello-dismesse')));
    await tester.pumpAndSettle();
    expect((vista.ultimo('livelli')!['livelli'] as Map)['dismesse'], isTrue);
    expect(find.text('3 sedi sulla mappa'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('livello-terreno')));
    await tester.pumpAndSettle();
    expect((vista.ultimo('livelli')!['livelli'] as Map)['terreno'], isFalse);
    expect(find.text('2 sedi sulla mappa'), findsOneWidget);

    // particelle accese da lontano: si dice da che zoom si vedono (lo zoom arriva dalla mappa)
    await tester.ensureVisible(find.byKey(const ValueKey('livello-catasto')));
    await tester.tap(find.byKey(const ValueKey('livello-catasto')));
    vista.ricevi({'tipo': 'stato', 'zoom': 9.5, 'modo': '2d', 'avvisi': <Object>[]});
    await tester.pumpAndSettle();
    expect(find.textContaining('visibile da zoom 16 (ora'), findsOneWidget);
    vista.ricevi({'tipo': 'stato', 'zoom': 17.0, 'modo': '2d', 'avvisi': <Object>[]});
    await tester.pumpAndSettle();
    expect(find.textContaining('(ora'), findsNothing);

    // territorio dell'ente (nome dal profilo), inquadra, 2D/3D
    await tester.tap(find.text('Provincia'));
    expect(vista.inviati.last, {'tipo': 'territorio'});
    await tester.tap(find.text('Inquadra le sedi'));
    expect(vista.inviati.last, {'tipo': 'inquadra'});
    await tester.tap(find.text('3D'));
    await tester.pumpAndSettle();
    expect(vista.inviati.last, {'tipo': 'modo', 'modo': '3d'});
    // la mappa torna al 2D da sola (vista d'apertura): il pulsante la segue
    vista.ricevi({'tipo': 'stato', 'zoom': 9.0, 'modo': '2d', 'avvisi': <Object>[]});
    await tester.pumpAndSettle();
    expect(tester.widget<SegmentedButton<String>>(find.byKey(const ValueKey('modo-mappa'))).selected, {'2d'});

    // crediti in fondo: EuGEnio, AGEA, MapLibre; niente più ortofoto RER né flutter_map
    final crediti = tester.widget<CreditiPagina>(find.byType(CreditiPagina));
    expect(crediti.chiavi, containsAll(['eugenio', 'ortofoto-agea', 'maplibre', 'pmtiles', 'openstreetmap', 'catasto-ade']));
    for (final k in crediti.chiavi) {
      expect(componentiEsterni.containsKey(k), isTrue, reason: k);
    }
    expect(componentiEsterni.keys, isNot(contains('ortofoto-rer')));
    expect(componentiEsterni.keys, isNot(contains('flutter_map')));
  });

  testWidgets('avvisi della mappa sulle tessere e clic su una sede', (tester) async {
    final vista = await apri(tester);
    vista.ricevi({'tipo': 'stato', 'zoom': 12.0, 'modo': '2d', 'avvisi': ['«Ortofoto AGEA»: ora passano dal server di AURA.']});
    await tester.pumpAndSettle();
    expect(find.textContaining('ora passano dal server di AURA'), findsOneWidget);
    vista.ricevi({'tipo': 'sede', 'id': 2});
    await tester.pumpAndSettle();
    expect(chiamate.any((c) => c.startsWith('/api/v1/patrimonio/sedi/2')), isTrue, reason: '$chiamate');
    expect(find.byType(Dialog), findsOneWidget);
    expect(find.text('4TER – Terreno'), findsOneWidget);
    // la X chiude la scheda (sopra la mappa il clic fuori dalla finestra va all'iframe)
    expect(find.byTooltip('Apri la scheda della sede'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('chiudi-scheda-sintetica')));
    await tester.pumpAndSettle();
    expect(find.byType(Dialog), findsNothing);
  });

  testWidgets('filtro per ambito: sedi ricaricate e inquadrate', (tester) async {
    final vista = await apri(tester);
    await tester.tap(find.byKey(const ValueKey('scelta-ambito')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Forlì').last);
    await tester.pumpAndSettle();
    expect(chiamate.any((c) => c.contains('/mappa/sedi') && c.contains('f.ambito_id=2')), isTrue, reason: '$chiamate');
    final inviate = vista.ultimo('sedi')!;
    expect((inviate['sedi'] as List).single, containsPair('codice', '4TER'));
    expect(inviate['inquadra'], isTrue);
  });

  testWidgets('nomi e codici delle sedi: da nessuno a territorio, sulla riga dei comandi', (tester) async {
    final vista = await apri(tester);
    expect(MappaPatrimonio.livelliEtichette, ['Nessuno', 'Ospedali', 'Distretto', 'Territorio (tutti)']);
    final nomi = find.byKey(const ValueKey('scelta-nomi')), codici = find.byKey(const ValueKey('scelta-codici'));
    expect(find.descendant(of: nomi, matching: find.text('Ospedali')), findsOneWidget);
    expect(find.descendant(of: codici, matching: find.text('Distretto')), findsOneWidget);
    bool prima(Finder a, Finder b) {
      final pa = tester.getTopLeft(a), pb = tester.getTopLeft(b);
      return pa.dy < pb.dy - 1 || ((pa.dy - pb.dy).abs() <= 1 && pa.dx < pb.dx);
    }

    // una riga: pulsanti, 2D/3D, conteggio, poi le tre caselle filtro a larghezza fissa
    final ambito = find.byKey(const ValueKey('scelta-ambito'));
    expect(prima(find.byKey(const ValueKey('modo-mappa')), ambito), isTrue);
    expect(prima(ambito, nomi), isTrue);
    expect(prima(nomi, codici), isTrue);
    expect(tester.getSize(ambito).width, MappaPatrimonio.larghezzaAmbito);
    expect(tester.getSize(nomi).width, MappaPatrimonio.larghezzaEtichette);
    expect(tester.getSize(codici).width, MappaPatrimonio.larghezzaEtichette);
    await tester.tap(nomi);
    await tester.pumpAndSettle();
    await tester.tap(find.text('Territorio (tutti)').last);
    await tester.pumpAndSettle();
    expect(vista.inviati.last, {'tipo': 'etichette', 'nomi': 3, 'codici': 2});
    await tester.tap(codici);
    await tester.pumpAndSettle();
    await tester.tap(find.text('Nessuno').last);
    await tester.pumpAndSettle();
    expect(vista.inviati.last, {'tipo': 'etichette', 'nomi': 3, 'codici': 0});
    expect(MappaPatrimonioLivelli.categoria({'categoria': 'Ospedale'}), 1);
    expect(MappaPatrimonioLivelli.categoria({'categoria': 'distretto'}), 2);
    expect(MappaPatrimonioLivelli.categoria({'categoria': 'supporto'}), 3);
    expect(MappaPatrimonioLivelli.categoria({}), 3);
  });

  testWidgets('nessuna sede con coordinate: riepilogo chiaro', (tester) async {
    await apri(tester, elencoSedi: const [], diagnosi: {
      'totale': 319,
      'con_coordinate': 0,
      'messaggio': '319 sedi, 0 con coordinate (319 con latitudine e longitudine vuote)',
    });
    expect(find.byKey(const ValueKey('diagnosi-mappa')), findsOneWidget);
    expect(find.text('319 sedi, 0 con coordinate (319 con latitudine e longitudine vuote)'), findsOneWidget);
    expect(find.text('0 sedi sulla mappa'), findsOneWidget);
  });
}

