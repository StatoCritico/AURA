import 'dart:convert';
import 'dart:typed_data';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/contabilita/bozza.dart';
import 'package:atti_pa/ui/contabilita/computo_ifc.dart';
import 'package:atti_pa/ui/navigazione.dart';
import 'package:atti_pa/ui/permessi.dart';
import 'package:atti_pa/util/scelta_file.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// Computo dal modello IFC e dalla pianta conservata: anteprima, conferma delle differenze, origine delle righe.
typedef Dati = Map<String, dynamic>;
const _k = '/api/v1/contabilita';

const _origine = {'tipo': 'ifc', 'versione': 'v1', 'guid': 'g1', 'regola': 'r1', 'scritto': {'lunghezza': '12,5'}};

Dati _bozza({List<Dati> misure = const [], int versione = 3}) => {
      'id': 'b1', 'titolo': 'Ambulatori', 'prezzario_id': 'p1', 'prezzario': 'Elenco prezzi 2026', 'versione': versione, 'totale': '87.10', 'numero_voci': 1, //
      'voci': [
        {'voce_id': 7, 'codice': 'A05.001', 'descrizione': 'Muratura', 'um': 'mq', 'prezzo': '8.71', 'categoria': 'Muri', 'misure': misure},
      ],
      'importi': [{'quantita': '10.00', 'importo': '87.10', 'misure': []}], 'avvisi': [], 'conteggi': {}, //
    };

const _regola = {
  'id': 'r1', 'nome': 'Pareti', 'voce_codice': 'A05.001', 'voce_um': 'mq', 'raggruppa': 'elemento', 'versione': 1, 'modo': 'tutti', 'voce_descrizione': 'Muratura', //
  'filtri': [{'campo': 'classe', 'op': '=', 'valore': 'IFCWALL'}], 'misura': {'tipo': 'quantita', 'campo': 'NetSideArea'}, //
};

Dati _confronto({bool cambia = true}) => {
      'cambia': cambia, 'firma': 'f1', 'versione_bozza': 3, 'numero': 2, 'totale_prima': '87.10', 'totale_dopo': '100.00', 'differenza': '12.90', 'avvisi': ['Un avviso'], //
      'stati': {'cambiata': 'Cambia', 'corretta': 'Corretta a mano: resta com\'è', 'uguale': 'Uguale'}, 'conteggi': {'cambiata': 1, 'corretta': 1, 'uguale': 4}, //
      'voci': [
        if (cambia)
          {
            'voce': 1, 'codice': 'A05.001', 'descrizione': 'Muratura', 'um': 'mq', 'quantita_prima': '10.00', 'quantita_dopo': '11.48', 'differenza_quantita': '1.48', //
            'importo_prima': '87.10', 'importo_dopo': '100.00', 'differenza_importo': '12.90', 'senza_misure': false, 'non_mostrate': 0, //
            'righe': [
              {'stato': 'cambiata', 'descrizione': 'Muro 1', 'prima': '10', 'dopo': '11,48', 'guid': 'g1'},
              {'stato': 'corretta', 'descrizione': 'Muro 2', 'prima': '3', 'dopo': '4', 'guid': 'g2'},
            ],
          },
      ],
      'elementi': {
        'nuovi': [{'tipo': 'Locale', 'nome': 'Deposito', 'piano': '', 'misure': {'area': 4.0}}], 'tolti': [], //
        'cambiati': [{'tipo': 'Locale', 'nome': 'Atrio', 'nome_prima': 'Ingresso', 'piano': '', 'misure': [{'che': 'superficie', 'prima': 20.0, 'dopo': 25.0}]}], //
      },
      'layer': [{'nome': 'LOCALI', 'ruolo': 'locali', 'nuovo': true}], 'ruoli': {'locali': 'Contorni dei locali'}, 'unita': 'm', 'unita_prima': 'cm', //
    };

Dati _anteprima({String? blocco}) => {
      'totale': '87.10', 'elementi': 6, 'liberi': 3, 'versione_bozza': 3, 'n_doppi': 1, //
      'regole': [
        {
          'id': 'r1', 'nome': 'Pareti', 'elementi': 2, 'righe': 2, 'quantita': '10.00', 'importo': '87.10', 'voce': {'codice': 'A05.001', 'um': 'mq'}, 'blocco': blocco, 'avvisi': ['Attenzione'], //
          'misure': [{'descrizione': 'Muro 1', 'formula': '10', 'guid': 'g1', 'quanti': 1}], 'gia_nel_computo': false, 'n_senza_quantita': 1, 'n_sospetti': 0, 'sospetti': [], //
          'senza_quantita': [{'guid': 'g3', 'classe': 'IfcWall', 'nome': 'Muro 3', 'tipo': '', 'piano': '', 'motivo': 'manca la quantità «NetSideArea»'}], //
        },
      ],
      'doppi': [{'guid': 'g1', 'nome': 'Muro 1', 'voce': 'A05.001', 'regole': ['Pareti', 'Altre pareti']}], //
      'copertura': [{'classe': 'IfcSlab', 'nome': 'Solaio', 'totale': 3, 'presi': 0, 'liberi': 3, 'guid': ['g9']}], //
    };

Future<List<http.BaseRequest>> _apri(WidgetTester tester, Widget Function(ApiClient) pagina,
    {double larghezza = 1280, bool sola = false, Map<String, Object> risposte = const {}}) async {
  tester.view.physicalSize = Size(larghezza, larghezza < 500 ? 780 : 1700);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  PermessoScheda.azzera();
  final richieste = <http.BaseRequest>[];
  final client = MockClient((r) async {
    richieste.add(r);
    final Object risposta = risposte['${r.method} ${r.url.path}'] ??
        switch ('${r.method} ${r.url.path}') {
          'GET $_k/computi-ifc/modelli' => {
              'modelli': [
                {'id': 'm1', 'titolo': 'Architettonico', 'sede': '1AAA', 'del_contratto': true, 'righe': 2, 'versioni_usate': [1], //
                  'versioni': [{'id': 'v2', 'numero': 2, 'elementi': 6}, {'id': 'v1', 'numero': 1, 'elementi': 5}]},
              ],
            },
          'GET $_k/computi-ifc/regole' => {'regole': [_regola], 'grandezze': {'area': 'Superficie (m²)'}, 'raggruppa': {'elemento': 'Un rigo per elemento'}},
          'GET $_k/computi-ifc/campi' => {
              'classi': {'IFCWALL': 3}, 'piani': {'Piano terra': 3}, 'materiali': {}, 'pset': {'Pset_WallCommon': ['FireRating']}, //
              'quantita': [{'nome': 'NetSideArea', 'grandezza': 'area', 'certa': true}], //
            },
          'POST $_k/computi-ifc/anteprima' => _anteprima(),
          'POST $_k/computi-ifc/confronto' => _confronto(),
          'POST $_k/computi-ifc/applica' || 'POST $_k/computi-ifc/aggiorna' => _bozza(misure: [{'lunghezza': '11,48', 'origine': _origine}], versione: 4),
          'POST $_k/computi-ifc/elementi' => {
              'sede': {'id': 1, 'codice': '1AAA', 'nome': 'Sede'}, 'modelli': [{'versione': 'v1', 'modello': 'm1', 'titolo': 'Architettonico', 'numero': 1}], 'elementi': [{'versione': 'v1', 'guid': 'g1'}], //
            },
          'GET $_k/computi-piante/bozze/b1' => {
              'piante': [{'id': 'd1', 'radice_id': 'd1', 'numero': 1, 'nome_file': 'pianta.dxf', 'righe': 5, 'ultima': true, 'lavori': ['Pavimenti'], 'locali': 5, 'caricata_il': '2026-12-31T10:00:00'}],
            },
          'POST $_k/computi-piante/d1/confronto' => _confronto(),
          'POST $_k/computi-piante/d1/aggiorna' => _bozza(misure: [{'lunghezza': '5'}], versione: 4),
          _ => <String, dynamic>{},
        };
    return http.Response(jsonEncode(risposta), 200, headers: {'content-type': 'application/json; charset=utf-8'});
  });
  final api = ApiClient('http://x', client: client);
  await tester.pumpWidget(const SizedBox());
  await tester.pumpWidget(Provider<ApiClient>.value(
    value: api,
    child: MaterialApp(home: Scaffold(body: PermessoScheda(soloConsultazione: sola, voce: 'contabilita.computi', child: pagina(api)))),
  ));
  await tester.pumpAndSettle();
  return richieste;
}

Widget Function(ApiClient) _finestra({List<Dati> misure = const []}) =>
    (api) => FinestraBozza(api: api, bozza: _bozza(misure: misure), scegli: (_) async => FileScelto('nuova.dxf', Uint8List.fromList([1])));

Dati _corpo(List<http.BaseRequest> r, String percorso) => jsonDecode((r.lastWhere((x) => x.url.path == percorso) as http.Request).body) as Dati;

/// Scorre la finestra in primo piano fino a [cosa] e la tocca.
Future<void> _tocca(WidgetTester tester, Finder cosa) async {
  await _scorri(tester, cosa);
  await tester.tap(cosa);
  await tester.pumpAndSettle();
}

Future<void> _scorri(WidgetTester tester, Finder cosa) async {
  final lista = find.byType(ListView).last;
  if (cosa.evaluate().isEmpty) await tester.dragUntilVisible(cosa, lista, const Offset(0, -150));
  await tester.pumpAndSettle();
  await tester.ensureVisible(cosa);
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('l\'origine di una riga resta quando si modifica la voce', (tester) async {
    final r = await _apri(tester, _finestra(misure: [{'lunghezza': '12,5', 'origine': _origine}, {'lunghezza': '3'}]), risposte: {'PUT $_k/bozze/b1': _bozza()});
    await tester.tap(find.text('Muratura'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const ValueKey('misura-0-lunghezza')), '13');
    await tester.tap(find.byKey(const ValueKey('voce-ok')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('bozza-salva')));
    await tester.pumpAndSettle();
    expect(((_corpo(r, '$_k/bozze/b1')['voci'] as List).single as Map)['misure'], [{'lunghezza': '13', 'origine': _origine}, {'lunghezza': '3'}]);
  });

  testWidgets('dalla riga all\'elemento nel modello', (tester) async {
    final r = await _apri(tester, _finestra(misure: [{'lunghezza': '12,5', 'origine': _origine}]));
    await tester.tap(find.text('Muratura'));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('misura-0-modello')));
    await tester.pumpAndSettle();
    expect(_corpo(r, '$_k/computi-ifc/elementi'), {'versione': 'v1', 'guid': ['g1']});
    expect(NavigazioneAura.istanza.prendiParametri('bim')?['elementi'], [{'versione': 'v1', 'guid': 'g1'}]);
  });

  testWidgets('dal modello: anteprima con ciò che manca, poi applica', (tester) async {
    for (final l in [1280.0, 360.0]) {
      final r = await _apri(tester, _finestra(), larghezza: l);
      await _tocca(tester, find.byKey(const ValueKey('bozza-ifc')));
      expect(tester.takeException(), isNull);
      expect(tester.widget<FilledButton>(find.byKey(const ValueKey('ifc-applica'))).onPressed, isNull);
      final regola = find.byKey(const ValueKey('regola-r1'));
      await _tocca(tester, regola);
      await tester.tap(find.byKey(const ValueKey('ifc-anteprima')));
      await tester.pumpAndSettle();
      await _scorri(tester, find.byKey(const ValueKey('ifc-senza')));
      expect(find.textContaining('1 elementi senza quantità'), findsOneWidget);
      await _scorri(tester, find.textContaining('presi da due regole'));
      await tester.tap(find.byKey(const ValueKey('ifc-applica')));
      await tester.pumpAndSettle();
      expect(_corpo(r, '$_k/computi-ifc/applica'), {'bozza_id': 'b1', 'versione': 'v2', 'regole': ['r1'], 'versione_bozza': 3});
      expect(find.byType(FinestraComputoIfc), findsNothing);
      expect(tester.takeException(), isNull);
    }
  });

  testWidgets('una regola bloccata non si applica', (tester) async {
    await _apri(tester, _finestra(), risposte: {'POST $_k/computi-ifc/anteprima': _anteprima(blocco: 'La voce si misura in m³')});
    await tester.tap(find.byKey(const ValueKey('bozza-ifc')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('regola-r1')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('ifc-anteprima')));
    await tester.pumpAndSettle();
    expect(find.text('La voce si misura in m³'), findsOneWidget);
    expect(tester.widget<FilledButton>(find.byKey(const ValueKey('ifc-applica'))).onPressed, isNull);
  });

  testWidgets('aggiorna: si vedono le differenze e si conferma con la firma', (tester) async {
    for (final l in [1280.0, 360.0]) {
      final r = await _apri(tester, _finestra(), larghezza: l);
      await _tocca(tester, find.byKey(const ValueKey('bozza-ifc')));
      await _tocca(tester, find.byKey(const ValueKey('ifc-aggiorna')));
      expect(find.textContaining('87,10 € → 100,00 € (+12,90 €)'), findsOneWidget);
      final righe = find.byKey(const ValueKey('righe-1'));
      await _tocca(tester, righe);
      expect(find.textContaining('Corretta a mano: resta com\'è · ora 3 · la fonte dice 4'), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('confronto-applica')));
      await tester.pumpAndSettle();
      expect(_corpo(r, '$_k/computi-ifc/aggiorna'), {'bozza_id': 'b1', 'versione': 'v2', 'regole': [], 'versione_bozza': 3, 'firma': 'f1'});
      expect(tester.takeException(), isNull);
    }
  });

  testWidgets('regola nuova: senza voce non si salva', (tester) async {
    for (final l in [1280.0, 360.0]) {
      final r = await _apri(tester, (api) => FinestraComputoIfc(api: api, bozza: _bozza()), larghezza: l);
      await _tocca(tester, find.byKey(const ValueKey('nuova-regola')));
      await tester.enterText(find.byKey(const ValueKey('regola-nome')), 'Porte');
      await tester.tap(find.byKey(const ValueKey('regola-salva')));
      await tester.pumpAndSettle();
      expect(find.text('Scegli la voce del prezzario'), findsOneWidget);
      expect(r.where((x) => x.method == 'POST'), isEmpty);
      expect(tester.takeException(), isNull);
    }
  });

  testWidgets('pianta nuova: differenze dei locali e aggiornamento', (tester) async {
    for (final l in [1280.0, 360.0]) {
      final r = await _apri(tester, _finestra(), larghezza: l);
      await _tocca(tester, find.byKey(const ValueKey('bozza-piante')));
      await tester.tap(find.byKey(const ValueKey('pianta-nuova-d1')));
      await tester.pumpAndSettle();
      expect(find.textContaining('Nuovo: Locale Deposito'), findsOneWidget);
      expect(find.textContaining('prima si chiamava Ingresso, superficie da 20 a 25'), findsOneWidget);
      expect(find.textContaining('ora è in m'), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('confronto-applica')));
      await tester.pumpAndSettle();
      final corpo = latin1.decode((r.lastWhere((x) => x.url.path.endsWith('/d1/aggiorna'))as http.Request).bodyBytes);
      expect(corpo, contains('"firma":"f1"'));
      expect(tester.takeException(), isNull);
    }
  });

  testWidgets('sola consultazione e stati vuoti', (tester) async {
    await _apri(tester, (api) => FinestraComputoIfc(api: api, bozza: _bozza(), soloLettura: true), risposte: {
      'GET $_k/computi-ifc/modelli': {'modelli': []},
      'GET $_k/computi-ifc/regole': {'regole': []},
    });
    expect(find.textContaining('Non ci sono modelli BIM pronti'), findsOneWidget);
    expect(find.byKey(const ValueKey('ifc-applica')), findsNothing);
    await _apri(tester, (api) => ElementoNelComputo(api: api, guid: 'g1'), risposte: {'GET $_k/computi-ifc/dove': {'righe': []}});
    expect(find.textContaining('Nessun computo in preparazione'), findsOneWidget);
    await _apri(tester, (api) => ElementoNelComputo(api: api, guid: 'g1'), risposte: {
      'GET $_k/computi-ifc/dove': {
        'righe': [{'computo': 'Ambulatori', 'voce': 1, 'codice': 'A05', 'descrizione': 'Muratura', 'um': 'mq', 'misura': 'Muro 1', 'formula': '13', 'a_mano': true}],
      },
    });
    expect(find.textContaining('corretta a mano'), findsOneWidget);
  });
}
