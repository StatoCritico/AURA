import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/manutenzione/acqua_page.dart';
import 'package:atti_pa/ui/manutenzione/aua_page.dart';
import 'package:atti_pa/ui/manutenzione/locali_medici_page.dart';
import 'package:atti_pa/ui/manutenzione/scarichi_page.dart';
import 'package:atti_pa/ui/patrimonio/navigazione.dart';
import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:trina_grid/trina_grid.dart';
import 'package:provider/provider.dart';

/// AUA ed emissioni, scarichi, locali medici, acqua: sotto-schede e riepiloghi.
void main() {
  Map<String, dynamic> colonna(String campo, String tipo, {String? rif}) =>
      {'campo': campo, 'etichetta': campo, 'tipo': tipo, 'sola_lettura': campo == 'id', 'obbligatoria': false, 'rif': ?rif};
  final tabelle = {
    for (final t in [
      'mt_autorizzazioni', 'mt_emissioni_impianti', 'mt_emissioni_controlli', 'mt_scarichi', 'mt_scarichi_interventi', 'mt_pozzi',
      'mt_pozzi_prelievi', 'mt_locali_medici', 'mt_acqua_impianti',
      'mt_acqua_valutazioni', 'mt_acqua_campagne', 'mt_acqua_campioni', 'mt_acqua_misure', //
    ])
      t: {
        'colonne': [colonna('id', 'intero'), colonna('sede_id', 'rif', rif: 'sedi'), colonna('materia', 'testo'), colonna('durata_mesi', 'intero')],
      },
  };

  Future<List<String>> apri(WidgetTester tester, Widget pagina, {Size misura = const Size(1800, 1000)}) async {
    tester.view.physicalSize = misura;
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final chiamate = <String>[];
    final client = MockClient((r) async {
      chiamate.add('${r.method} ${r.url.path}?${Uri.decodeQueryComponent(r.url.query)}${r.body.isEmpty ? '' : ' ${r.body}'}');
      final p = r.url.path;
      final Object corpo = p.endsWith('/tabelle')
          ? tabelle
          : p.endsWith('/voci')
              ? {'voci': [{'id': 7, 'etichetta': '1ABC – Ospedale'}]}
              : r.method == 'POST'
                  ? {'id': 1}
                  : p.endsWith('/emissioni/riepilogo')
                          ? {'sedi': [{'sede_id': 7, 'sede': '1ABC – Ospedale', 'impianti': 3, 'medi': 1, 'senza_potenza': 0, 'potenza_mw': 5.4,
                                       'aggregazione_da_valutare': true, 'prossima_scadenza': '2028-01-01'}]}
                          : {'righe': <Object>[], 'totale': 0, 'etichette': <String, Object>{}}; // fmt: skip
      return http.Response(jsonEncode(corpo), 200, headers: {'content-type': 'application/json'});
    });
    await tester.pumpWidget(MultiProvider(
      providers: [
        Provider<ApiClient>.value(value: ApiClient('http://prova', client: client)),
        ChangeNotifierProvider(create: (_) => NavigatorePatrimonio()),
      ],
      child: MaterialApp(home: Scaffold(body: pagina)),
    ));
    await tester.pumpAndSettle();
    return chiamate;
  }

  Iterable<String> righe(List<String> c, String tabella) => c.where((x) => x.startsWith('GET /api/v1/patrimonio/$tabella?'));

  testWidgets('Locali medici: solo planimetrie e verbali', (tester) async {
    final chiamate = await apri(tester, const LocaliMediciPage());
    expect(find.text('Planimetrie e verbali'), findsOneWidget);
    expect(righe(chiamate, 'mt_locali_medici'), isNotEmpty);
  });

  testWidgets('AUA: titoli della materia con i valori delle righe nuove, aggregazione segnalata', (tester) async {
    final chiamate = await apri(tester, const AuaEmissioniPage());
    expect(righe(chiamate, 'mt_autorizzazioni').single, contains('f.materia=aua'));
    await tester.tap(find.text('Nuovo'));
    await tester.pumpAndSettle();
    expect(chiamate.where((x) => x.startsWith('POST')), isEmpty); // non si salva finché non si scrive
    await tester.enterText(find.descendant(of: find.byType(TrinaGrid), matching: find.byType(EditableText)), 'ospedale');
    await tester.pumpAndSettle(const Duration(milliseconds: 300));
    await tester.tapAt(tester.getCenter(find.byType(TrinaGrid)), kind: PointerDeviceKind.mouse);
    await tester.pumpAndSettle();
    final nuova = chiamate.singleWhere((x) => x.startsWith('POST'));
    expect(nuova, allOf(contains('"materia":"aua"'), contains('"durata_mesi":"180"')));
    await tester.tap(find.text('Potenza per sede'));
    await tester.pumpAndSettle();
    expect(find.textContaining('3 impianti, 5,4 MW'), findsOneWidget);
    expect(find.textContaining('Aggregazione da valutare con l\'ente'), findsOneWidget);
    await tester.tap(find.text('1ABC – Ospedale'));
    await tester.pumpAndSettle();
    expect(righe(chiamate, 'mt_emissioni_impianti').single, contains('f.sede_id=7'));
  });

  testWidgets('Scarichi e acqua: ogni sotto-scheda apre la sua tabella; le campagne dicono chi decide', (tester) async {
    var chiamate = await apri(tester, const ScarichiPage());
    expect(righe(chiamate, 'mt_autorizzazioni').single, contains('f.materia=scarichi'));
    for (final (voce, tabella) in [('Scarichi e fosse', 'mt_scarichi'), ('Autocontrolli', 'mt_scarichi_interventi'), ('Pozzi', 'mt_pozzi'), ('Prelievi', 'mt_pozzi_prelievi')]) {
      await tester.tap(find.text(voce));
      await tester.pumpAndSettle();
      expect(righe(chiamate, tabella), isNotEmpty, reason: voce);
    }
    await tester.pumpWidget(const SizedBox());
    chiamate = await apri(tester, const AcquaLegionellaPage(), misura: const Size(2400, 1000));
    for (final (voce, tabella) in [('Valutazioni', 'mt_acqua_valutazioni'), ('Campagne', 'mt_acqua_campagne'), ('Campioni', 'mt_acqua_campioni'), ('Misure', 'mt_acqua_misure')]) {
      await tester.tap(find.text(voce));
      await tester.pumpAndSettle();
      expect(righe(chiamate, tabella), isNotEmpty, reason: voce);
      expect(find.textContaining('non AURA'), voce == 'Campagne' || voce == 'Campioni' ? findsOneWidget : findsNothing, reason: voce);
    }
  });

  testWidgets('Sul telefono le pagine si aprono senza errori di spazio', (tester) async {
    for (final p in const <Widget>[AuaEmissioniPage(), ScarichiPage(), LocaliMediciPage(), AcquaLegionellaPage()]) {
      await apri(tester, p, misura: const Size(400, 800));
      expect(tester.takeException(), isNull);
      await tester.pumpWidget(const SizedBox());
    }
  });
}
