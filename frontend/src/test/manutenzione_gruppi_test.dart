import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/stato/voci_menu.dart';
import 'package:atti_pa/ui/comuni.dart';
import 'package:atti_pa/ui/manutenzione/manutenzione_page.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// Manutenzione (24/12/2026): i sette gruppi con le loro schede, il riepilogo di tutte le scadenze, «Vai al fascicolo»
/// di una sede.
void main() {
  late List<String> chiamate;
  const sede = {'id': 9, 'codice': '1ABC', 'denominazione': 'Ospedale', 'lat': 44.1, 'lon': 12.2, 'tipo': 'edificio', 'categoria': 'ospedale', 'comune': 'Città', 'ambito': 'Nord'};
  const conti = {'stato': 'rosso', 'testo': '1 scaduta', 'righe': 0, 'documenti': 0, 'byte': 0, 'senza_documento': 0, 'mancanti': 0};

  Future<void> apri(WidgetTester tester, {Size misura = const Size(2200, 1000)}) async {
    tester.view.physicalSize = misura;
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    chiamate = [];
    final client = MockClient((r) async {
      chiamate.add('${r.url.path.replaceFirst('/api/v1', '')}${r.url.hasQuery ? '?${r.url.query}' : ''}');
      final p = r.url.path;
      final Object corpo = p.endsWith('/mappa/config')
          ? {'fonti': <Object>[], 'riquadro': [[43.7, 11.4], [44.8, 12.85]], 'zoom_dettaglio': 16, 'edifici3d': ''}
          : p.endsWith('/mappa/sedi')
              ? {'sedi': [sede], 'diagnosi': {'totale': 1, 'con_coordinate': 1, 'messaggio': ''}}
              : p.endsWith('/fascicolo/opzioni')
                  ? {'materie': <Object>[], 'enti': <Object>[]}
                  : p.endsWith('/scadenze')
                      ? {'entro': 365, 'preavviso': 180, 'nascosti': ['Prevenzione incendi'], 'scadenze': [
                          {'tabella': 'mt_autorizzazioni', 'registro': 'Autorizzazioni', 'scheda': 'manutenzione.autorizzazioni', 'id': 3, 'materia': 'aua',
                            'etichetta_materia': 'AUA ed emissioni', 'etichetta': 'AUA n. 7', 'sede_id': 9, 'sede': '1ABC – Ospedale', 'padiglione': null,
                            'che_cosa': null, 'scadenza': '2026-12-01', 'giorni': -23, 'esito': 'scaduta'},
                          {'tabella': 'mt_criter_impianti', 'registro': 'CRITER', 'scheda': 'manutenzione.criter', 'id': 4, 'materia': 'criter',
                            'etichetta_materia': 'CRITER', 'etichetta': 'Targa 1', 'sede_id': 8, 'sede': '2DEF – Poliambulatorio', 'padiglione': 'A',
                            'che_cosa': 'efficienza energetica', 'scadenza': '2027-02-01', 'giorni': 39, 'esito': 'in_scadenza'},
                        ]}
                      : p.endsWith('/manutenzione/fascicolo')
                          ? {...conti, 'sede': sede, 'padiglione': null, 'nascosti': <Object>[], 'max_byte': 10, 'troppo_grande': false, 'materie': <Object>[]}
                          : p.endsWith('/voci')
                              ? {'voci': [{'id': 9, 'etichetta': '1ABC – Ospedale'}]}
                              : p.endsWith('/tabelle')
                                  ? {for (final t in ['sedi', 'padiglioni', 'mt_ascensori', 'mt_terra']) t: {'colonne': <Object>[]}}
                                  : {'righe': <Object>[], 'totale': 0, 'etichette': <String, Object>{}, 'altre': <Object>[], 'avvisi': <Object>[]};
      return http.Response.bytes(utf8.encode(jsonEncode(corpo)), 200, headers: {'content-type': 'application/json'});
    });
    await tester.pumpWidget(Provider<ApiClient>.value(
        value: ApiClient('', client: client), child: const MaterialApp(home: Scaffold(body: ManutenzionePage()))));
    await tester.pumpAndSettle();
  }

  test('ogni scheda dei gruppi ha la sua voce dei permessi, nello stesso ordine', () {
    final schede = [for (final g in ManutenzionePage.gruppi) for (final v in g.$3) v.$2];
    expect(schede, [for (final v in vociMenu) if (v.principale == 'manutenzione' && !v.rigaMacro) v.etichetta]);
    expect([for (final g in ManutenzionePage.gruppi) g.$2],
        ['Sedi', 'Fascicolo', 'Nuovi impianti', 'Autorizzazioni', 'Impianti elettrici', 'Impianti meccanici', 'Sanità', 'Referenti']);
  });

  testWidgets('gruppi, schede e riepilogo delle scadenze', (tester) async {
    await apri(tester, misura: const Size(2600, 1000)); // otto schede: più strette diventano un elenco
    await tester.tap(find.text('Impianti elettrici'));
    await tester.pumpAndSettle();
    expect(find.widgetWithText(BarraSchede, 'Ascensori'), findsOneWidget);
    expect(find.widgetWithText(BarraSchede, 'ATEX'), findsOneWidget);
    await tester.tap(find.text('Impianti di terra'));
    await tester.pumpAndSettle();
    expect(chiamate, contains(startsWith('/patrimonio/mt_terra')));
    await tester.tap(find.text('Fascicolo').first);
    await tester.pumpAndSettle();
    expect(find.textContaining('Scadute: 1 · entro 180 giorni: 1'), findsOneWidget);
    expect(find.text('1ABC – Ospedale · AUA n. 7'), findsOneWidget);
    expect(find.textContaining('Prevenzione incendi'), findsOneWidget);
    await tester.enterText(find.byKey(const ValueKey('scadenze-cerca')), 'poliamb');
    await tester.pumpAndSettle();
    expect(find.text('1ABC – Ospedale · AUA n. 7'), findsNothing);
    expect(find.text('2DEF – Poliambulatorio · A · Targa 1'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('«Vai al fascicolo» di una sede, poi di nuovo tutte le scadenze', (tester) async {
    await apri(tester);
    final riga = find.byKey(const ValueKey('edificio-9'));
    await tester.tap(riga);
    await tester.pumpAndSettle();
    await tester.tap(find.text('Vai al fascicolo'));
    await tester.pumpAndSettle();
    expect(chiamate, containsAll(['/manutenzione/fascicolo?sede_id=9', '/manutenzione/scadenze?entro=0&sede_id=9']));
    expect(find.textContaining('Scadenze della sede'), findsOneWidget);
    await tester.tap(find.text('Tutte le scadenze'));
    await tester.pumpAndSettle();
    expect(chiamate, contains('/manutenzione/scadenze?entro=365'));
    // il doppio clic non apre più niente (28/12/2026)
    await tester.tap(find.text('Sedi').first);
    await tester.pumpAndSettle();
    chiamate.clear();
    await tester.tap(riga);
    await tester.pump(const Duration(milliseconds: 100));
    await tester.tap(riga);
    await tester.pumpAndSettle();
    expect(chiamate.where((c) => c.contains('fascicolo')), isEmpty);
  });
}
