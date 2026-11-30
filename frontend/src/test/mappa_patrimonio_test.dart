import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/patrimonio/mappa_page.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:latlong2/latlong.dart';
import 'package:provider/provider.dart';

/// Mappa del Patrimonio: livelli predefiniti (ortofoto accesa, dismesse, particelle e contorni
/// degli edifici spenti, questi ultimi solo da zoom 16), apertura sulle tre province romagnole,
/// tessere dal browser con ripiego sul server, riepilogo delle sedi senza coordinate.
void main() {
  late List<String> chiamate;
  late List<String> tessere;

  final fonti = [
    {'id': 'mappa', 'nome': 'Mappa', 'tipo': 'xyz', 'attribuzione': 'OSM', 'zoom_min': 0, 'zoom_max': 19,
      'sovrapposta': false, 'diretta': {'url': 'https://tile.openstreetmap.org/{z}/{x}/{y}.png'}},
    {'id': 'ortofoto', 'nome': 'Ortofoto', 'tipo': 'wms', 'attribuzione': 'RER', 'zoom_min': 0, 'zoom_max': 19,
      'sovrapposta': false,
      'diretta': {'url': 'https://servizigis.regione.emilia-romagna.it/wms/rer2023_24_rgb', 'livello': 'RER2023_24_RGB',
        'formato': 'image/jpeg', 'versione': '1.3.0', 'trasparente': false}},
    {'id': 'catasto', 'nome': 'Particelle catastali', 'tipo': 'wms', 'attribuzione': 'AdE', 'zoom_min': 16,
      'zoom_max': 19, 'sovrapposta': true},
    {'id': 'fabbricati', 'nome': 'Contorni degli edifici', 'tipo': 'wms', 'attribuzione': 'AdE', 'zoom_min': 16,
      'zoom_max': 19, 'sovrapposta': true},
  ];
  final sedi = [
    {'id': 1, 'codice': '1RAV', 'denominazione': 'Ospedale', 'lat': 44.4067, 'lon': 12.1862, 'tipo': 'edificio', 'dismessa': false},
    {'id': 2, 'codice': '4TER', 'denominazione': 'Terreno', 'lat': 44.14, 'lon': 12.24, 'tipo': 'terreno', 'dismessa': false},
    {'id': 3, 'codice': '6VEC', 'denominazione': 'Vecchia sede', 'lat': 44.06, 'lon': 12.57, 'tipo': 'edificio', 'dismessa': true},
  ];

  Future<MapController> apri(WidgetTester tester,
      {List<Object>? elencoSedi, Map<String, Object>? diagnosi, bool browserFallisce = false}) async {
    tester.view.physicalSize = const Size(1600, 1200);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    chiamate = [];
    tessere = [];
    final client = MockClient((r) async {
      chiamate.add(r.url.path);
      final p = r.url.path;
      Object corpo;
      if (p.endsWith('/mappa/config')) {
        corpo = {
          'fonti': fonti,
          'riquadro': [
            [43.70, 11.40],
            [44.80, 12.85],
          ],
          'centro': [44.25, 12.125],
          'zoom': 9,
          'zoom_dettaglio': 16,
        };
      } else if (p.endsWith('/mappa/sedi')) {
        corpo = {
          'sedi': elencoSedi ?? sedi,
          'diagnosi': diagnosi ?? {'totale': 3, 'con_coordinate': 3, 'messaggio': '3 sedi, 3 con coordinate'},
        };
      } else if (p.endsWith('/voci')) {
        corpo = {'voci': <Object>[]};
      } else {
        corpo = <String, Object>{};
      }
      return http.Response.bytes(utf8.encode(jsonEncode(corpo)), 200, headers: {'content-type': 'application/json'});
    });
    final controllo = MapController();
    await tester.pumpWidget(Provider<ApiClient>.value(
      value: ApiClient('', client: client),
      child: MaterialApp(
        home: Scaffold(
          body: MappaPatrimonio(
            controllo: controllo,
            fornitoreTessere: () => _TessereFinte(tessere, fallisce: (u) => browserFallisce && !u.contains('/api/')),
          ),
        ),
      ),
    ));
    await tester.pumpAndSettle();
    return controllo;
  }

  bool acceso(WidgetTester tester, String id) =>
      tester.widget<CheckboxListTile>(find.byKey(ValueKey('livello-$id'))).value == true;

  testWidgets('livelli predefiniti e vista iniziale sulla Romagna', (tester) async {
    final controllo = await apri(tester);
    expect(acceso(tester, 'ortofoto'), isTrue);
    expect(acceso(tester, 'mappa'), isFalse);
    expect(acceso(tester, 'edificio'), isTrue);
    expect(acceso(tester, 'terreno'), isTrue);
    expect(acceso(tester, 'raggruppamento'), isTrue);
    expect(acceso(tester, 'dismesse'), isFalse);
    expect(acceso(tester, 'catasto'), isFalse);
    expect(acceso(tester, 'fabbricati'), isFalse);
    expect(find.text('visibile da zoom 16'), findsNWidgets(2));
    expect(MappaPatrimonio.livelliPredefiniti['ortofoto'], isTrue);

    // apertura: le tre province romagnole tutte in vista, centrate
    final camera = controllo.camera;
    expect(camera.center.latitude, closeTo(44.25, 0.05));
    expect(camera.center.longitude, closeTo(12.125, 0.05));
    for (final angolo in [MappaPatrimonio.riquadroRomagna.southWest, MappaPatrimonio.riquadroRomagna.northEast]) {
      expect(camera.visibleBounds.contains(angolo), isTrue, reason: '$angolo');
    }
    expect(camera.zoom, lessThan(16));

    // ortofoto chiesta dal browser (WMS della Regione), niente catasto né OSM
    expect(tessere.any((u) => u.startsWith('https://servizigis.regione.emilia-romagna.it/wms/rer2023_24_rgb?')), isTrue);
    expect(tessere.any((u) => u.contains('openstreetmap') || u.contains('/tessere/')), isFalse, reason: '$tessere');

    // sedi: la dismessa solo con la sua casella
    expect(find.byTooltip('1RAV – Ospedale'), findsOneWidget);
    expect(find.byTooltip('4TER – Terreno'), findsOneWidget);
    expect(find.byTooltip('6VEC – Vecchia sede · dismessa'), findsNothing);
    expect(find.text('2 sedi sulla mappa'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('livello-dismesse')));
    await tester.pumpAndSettle();
    expect(find.byTooltip('6VEC – Vecchia sede · dismessa'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('livello-terreno')));
    await tester.pumpAndSettle();
    expect(find.byTooltip('4TER – Terreno'), findsNothing);

    // particelle accese a zoom basso: si dice da che zoom si vedono, nessuna tessera chiesta
    await tester.ensureVisible(find.byKey(const ValueKey('livello-catasto')));
    await tester.tap(find.byKey(const ValueKey('livello-catasto')));
    await tester.pumpAndSettle();
    expect(find.textContaining('visibile da zoom 16 (ora'), findsOneWidget);
    expect(tessere.any((u) => u.contains('/tessere/catasto/')), isFalse);
    controllo.move(const LatLng(44.4067, 12.1862), 17);
    await tester.pumpAndSettle();
    expect(tessere.any((u) => u.contains('/mappa/tessere/catasto/17/')), isTrue);
    expect(find.textContaining('(ora'), findsNothing);
  });

  testWidgets('tessere che non arrivano al browser: si passa al server e lo si dice', (tester) async {
    await apri(tester, browserFallisce: true);
    await tester.pump(const Duration(milliseconds: 100));
    await tester.pumpAndSettle();
    expect(find.textContaining('ora passano dal server di AURA'), findsOneWidget);
    expect(tessere.any((u) => u.contains('/api/v1/patrimonio/mappa/tessere/ortofoto/')), isTrue);
  });

  testWidgets('nessuna sede con coordinate: riepilogo chiaro', (tester) async {
    await apri(tester, elencoSedi: const [], diagnosi: {
      'totale': 265,
      'con_coordinate': 0,
      'messaggio': '265 sedi, 0 con coordinate (265 con latitudine e longitudine vuote)',
    });
    expect(find.byKey(const ValueKey('diagnosi-mappa')), findsOneWidget);
    expect(find.text('265 sedi, 0 con coordinate (265 con latitudine e longitudine vuote)'), findsOneWidget);
    expect(find.text('0 sedi sulla mappa'), findsOneWidget);
  });
}

/// Tessere finte: annota gli indirizzi; quelle che "falliscono" danno un errore di caricamento.
class _TessereFinte extends TileProvider {
  _TessereFinte(this.indirizzi, {required this.fallisce});
  final List<String> indirizzi;
  final bool Function(String) fallisce;

  @override
  ImageProvider getImage(TileCoordinates coordinates, TileLayer options) {
    final url = getTileUrl(coordinates, options);
    indirizzi.add(url);
    return fallisce(url) ? _Fallita(url) : MemoryImage(TileProvider.transparentImage);
  }
}

class _Fallita extends ImageProvider<_Fallita> {
  const _Fallita(this.url);
  final String url;

  @override
  Future<_Fallita> obtainKey(ImageConfiguration configuration) => SynchronousFuture(this);

  @override
  ImageStreamCompleter loadImage(_Fallita key, ImageDecoderCallback decode) =>
      OneFrameImageStreamCompleter(Future<ImageInfo>.error(Exception('rete non raggiungibile: $url')));
}
