import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/patrimonio/navigazione.dart';
import 'package:atti_pa/ui/patrimonio/patrimonio_page.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';
import 'package:trina_grid/trina_grid.dart';

/// Patrimonio: voci del menu, griglia con tutte le colonne, doppio clic → scheda singola,
/// navigazione interna ("Vai a scheda…" / catasto della sede) con il filtro già scelto, sottomenu
/// delle sedi sulle colonne reali (tipo, possesso, dismessa).
void main() {
  late List<String> chiamate;

  Map<String, dynamic> colonna(String campo, String etichetta, String tipo, {bool sola = false, String? rif}) => {
        'campo': campo,
        'etichetta': etichetta,
        'tipo': tipo,
        'sola_lettura': sola,
        'obbligatoria': false,
        'rif': ?rif,
      };

  final tabelle = {
    for (final t in ['ambiti', 'comuni', 'sedi', 'padiglioni', 'catasto', 'visure'])
      t: {
        'colonne': [
          colonna('id', 'ID', 'intero', sola: true),
          colonna(t == 'ambiti' || t == 'comuni' ? 'nome' : 'denominazione', 'Nome', 'testo'),
          if (t == 'catasto' || t == 'padiglioni') colonna('sede_id', 'Sede', 'rif', rif: 'sedi'),
        ],
      },
  };

  Future<void> apri(WidgetTester tester) async {
    // il carattere dei test (Ahem) è circa il doppio di Roboto: serve una finestra larga per i nomi delle voci
    tester.view.physicalSize = const Size(2000, 1200);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    chiamate = [];
    final client = MockClient((r) async {
      chiamate.add('${r.method} ${r.url.path}${r.url.query.isEmpty ? '' : '?${Uri.decodeQueryComponent(r.url.query)}'}');
      final p = r.url.path;
      Object corpo;
      if (p.endsWith('/tabelle')) {
        corpo = tabelle;
      } else if (p.endsWith('/voci')) {
        corpo = {
          'voci': [
            {'id': 7, 'etichetta': 'H01 – Ospedale'},
          ],
        };
      } else if (p.endsWith('/mappa/config')) {
        corpo = {'fonti': <Object>[], 'centro': [44.2, 12.1], 'zoom': 9};
      } else if (p.endsWith('/mappa/sedi')) {
        corpo = {'sedi': <Object>[]};
      } else if (RegExp(r'/patrimonio/\w+/\d+$').hasMatch(p)) {
        corpo = {
          'riga': {'id': 1, 'nome': 'Ravenna', 'denominazione': 'Ospedale'},
          'etichetta': 'Ravenna',
          'etichette': <String, Object>{},
          'collegati': {
            'sedi': [
              {'id': 7, 'etichetta': 'H01 – Ospedale'},
            ],
          },
        };
      } else {
        corpo = {
          'righe': [
            {'id': 1, 'nome': 'Ravenna', 'denominazione': 'Ospedale'},
          ],
          'totale': 1,
          'etichette': <String, Object>{},
        };
      }
      return http.Response.bytes(utf8.encode(jsonEncode(corpo)), 200, headers: {'content-type': 'application/json'});
    });
    await tester.pumpWidget(Provider<ApiClient>.value(
      value: ApiClient('', client: client),
      child: const MaterialApp(home: Scaffold(body: PatrimonioPage())),
    ));
    await tester.pumpAndSettle();
  }

  testWidgets('voci del menu e griglia degli ambiti', (tester) async {
    await apri(tester);
    for (final v in ['Mappa', 'Ambiti', 'Comuni', 'Sedi', 'Padiglioni', 'Catasto', 'Visure', 'Rendicontazioni']) {
      expect(find.text(v), findsWidgets);
    }
    await tester.tap(find.text('Ambiti'));
    await tester.pumpAndSettle();
    expect(find.text('Elenco'), findsOneWidget);
    expect(find.text('Scheda singola'), findsOneWidget);
    expect(find.text('Ravenna'), findsWidgets);
    expect(chiamate.any((c) => c.startsWith('GET /api/v1/patrimonio/ambiti?')), isTrue);
    await tester.tap(find.text('Rendicontazioni'));
    await tester.pumpAndSettle();
    expect(find.text('Lavori in corso'), findsOneWidget);
  });

  testWidgets('navigazione interna: catasto della sede con il filtro già scelto', (tester) async {
    await apri(tester);
    final nav = Provider.of<NavigatorePatrimonio>(tester.element(find.byType(TabBarView).first), listen: false);
    nav.vai('catasto', filtri: {'sede_id': '7'});
    await tester.pumpAndSettle();
    expect(chiamate.any((c) => c.contains('/patrimonio/catasto?') && c.contains('f.sede_id=7')), isTrue, reason: '$chiamate');
    expect(nav.richiesta, isNull); // consumata dalla pagina
    nav.vai('ambiti', id: 1);
    await tester.pumpAndSettle();
    expect(chiamate.contains('GET /api/v1/patrimonio/ambiti/1'), isTrue);
    expect(find.text('Sedi (1)'), findsOneWidget);
  });

  testWidgets('sottomenu delle sedi: filtri su tipo, dismessa e da_reddito', (tester) async {
    await apri(tester);
    await tester.tap(find.text('Sedi').first);
    await tester.pumpAndSettle();
    expect(chiamate.any((c) => c.contains('/patrimonio/sedi?') && c.contains('f.tipo=edificio') && c.contains('f.dismessa=0')),
        isTrue, reason: '$chiamate');
    await tester.tap(find.text('Immobili da reddito'));
    await tester.pumpAndSettle();
    expect(chiamate.any((c) => c.contains('/patrimonio/sedi?') && c.contains('f.da_reddito=1')), isTrue,
        reason: '$chiamate');
  });

  testWidgets('sedi: filtro in uso o in costruzione', (tester) async {
    await apri(tester);
    await tester.tap(find.text('Sedi').first);
    await tester.pumpAndSettle();
    expect(chiamate.any((c) => c.contains('f.in_costruzione')), isFalse); // di partenza tutte
    await tester.tap(find.widgetWithText(DropdownMenu<String>, 'Lavori').first);
    await tester.pumpAndSettle();
    await tester.tap(find.text('In costruzione').last);
    await tester.pumpAndSettle();
    expect(chiamate.any((c) => c.contains('/patrimonio/sedi?') && c.contains('f.in_costruzione=1')), isTrue);
    expect(chiamate.any((c) => c.contains('//')), isFalse); // le voci fisse non si chiedono al server
  });

  testWidgets('Vai a scheda: con una riga selezionata apre direttamente la sua scheda', (tester) async {
    await apri(tester);
    await tester.tap(find.text('Ambiti'));
    await tester.pumpAndSettle();
    // barre di scorrimento della griglia sempre visibili
    final griglia = tester.widget<TrinaGrid>(find.byType(TrinaGrid));
    expect(griglia.configuration.scrollbar.isAlwaysShown, isTrue);
    expect(griglia.configuration.scrollbar.showTrack, isTrue);
    // senza selezione chiede quale
    expect(find.text('Vai a scheda…'), findsOneWidget);
    await tester.tap(find.text('Ravenna').first);
    await tester.pump(const Duration(milliseconds: 400)); // il clic singolo attende il doppio clic
    await tester.pumpAndSettle();
    expect(find.text('Vai a scheda'), findsOneWidget);
    await tester.tap(find.text('Vai a scheda'));
    await tester.pumpAndSettle();
    expect(chiamate.contains('GET /api/v1/patrimonio/ambiti/1'), isTrue, reason: '$chiamate');
    expect(find.byType(AlertDialog), findsNothing);
  });

  test('sottopagina di una sede', () {
    expect(sottopaginaSede({'tipo': 'terreno', 'dismessa': true}), 'terreni');
    expect(sottopaginaSede({'tipo': 'edificio', 'dismessa': true}), 'dismessi');
    expect(sottopaginaSede({'tipo': 'edificio', 'dismessa': false, 'da_reddito': true}), 'reddito');
    expect(sottopaginaSede({'tipo': 'edificio', 'dismessa': false, 'possesso': 'proprieta'}), 'immobili');
  });
}
