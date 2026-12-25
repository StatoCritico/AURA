import 'dart:convert';
import 'dart:typed_data';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/contabilita/bozza.dart';
import 'package:atti_pa/ui/contabilita/bozza_planimetria.dart';
import 'package:atti_pa/ui/contabilita/computi.dart';
import 'package:atti_pa/ui/contabilita/comune.dart';
import 'package:atti_pa/ui/permessi.dart';
import 'package:atti_pa/util/scelta_file.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

const _k = '/api/v1/contabilita';
final _voce = {
  'id': 7, 'prezzario_id': 'p1', 'codice': 'A20.010.005.b', 'descrizione': 'Tinteggiatura con idropittura\nvinilacrilica traspirante', 'descrizione_ridotta': 'vinilacrilica traspirante',
  'um': 'mq', 'prezzo': '8.71', 'um_uguale': true, 'somiglianza': 100,
};
final _bozza = {
  'id': 'b1', 'titolo': 'Ambulatori', 'prezzario_id': 'p1', 'prezzario': 'Elenco prezzi 2026', 'versione': 3, 'totale': '87.10', 'numero_voci': 1,
  'voci': [{'voce_id': 7, 'codice': 'A20.010.005.b', 'descrizione': _voce['descrizione'], 'um': 'mq', 'prezzo': '8.71', 'categoria': 'Finiture', 'misure': [{'parti': '10'}]}],
  'importi': [{'quantita': '10.00', 'importo': '87.10', 'misure': ['10.00']}], 'avvisi': [], 'conteggi': {},
};
final _pianta = {
  'unita': 'cm', 'layer': [{'nome': 'A-LOCALI', 'entita': 2, 'ruolo': 'locali'}, {'nome': 'X', 'entita': 9, 'ruolo': 'ignora'}],
  'ruoli': {'locali': 'Contorni dei locali', 'ignora': 'Non usare', 'demolizioni': 'Da demolire'}, 'piani': ['PIANO TERRA'], 'avvisi': ['1 locali senza nome nel disegno'],
  'locali': [{'id': 'L1', 'nome': 'Ambulatorio', 'piano': 'PIANO TERRA', 'area': 18.24, 'perimetro': 17.2, 'altezza': null, 'bagno': false}],
  'aperture': [{'id': 'P1', 'tipo': 'porte', 'larghezza': 0.9, 'altezza': 2.1, 'locali': ['L1'], 'spessore': 0.1, 'misurata': true}],
  'elementi': [{'id': 'D1', 'tipo': 'demolizioni', 'piano': 'PIANO TERRA', 'lunghezza': 4.7, 'spessore': 0.1}],
  'lavori': {'tinta_pareti': {'nome': 'Tinteggiatura delle pareti', 'ricerca': 'tinteggiatura idropittura', 'um': 'm²'}}, 'fonti': {'pareti': 'A20'},
};
Dati _proposta(Dati altro) => {
      'esiti': {'probabile': 'Probabile', 'nessuna': 'Nessuna voce trovata'},
      'proposte': [
        {'descrizione': 'Tinteggiatura delle pareti', 'um': 'm²', 'quantita': null, 'categoria': 'Finiture', 'esito': 'probabile', 'note': '', 'candidati': [_voce], ...altro},
        {'descrizione': 'Ascensore', 'um': 'cad', 'quantita': '1', 'categoria': '', 'esito': 'nessuna', 'candidati': []},
      ],
    };
typedef Dati = Map<String, dynamic>;

Future<List<http.BaseRequest>> _apri(WidgetTester tester, Widget pagina, {double larghezza = 1280, bool sola = false}) async {
  tester.view.physicalSize = Size(larghezza, larghezza < 500 ? 780 : 1600);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  PermessoScheda.azzera();
  final richieste = <http.BaseRequest>[];
  final client = MockClient((r) async {
    richieste.add(r);
    final corpo = latin1.decode(r.bodyBytes);
    final risposta = switch ('${r.method} ${r.url.path}') {
      'GET $_k/lavori' => {'file': [], 'sal': []},
      'GET $_k/bozze' => {'bozze': [_bozza]},
      'GET $_k/bozze/b1' || 'PUT $_k/bozze/b1' => _bozza,
      'POST $_k/bozze/b1/abbina' => _proposta({'quantita': '12.5'}),
      'POST $_k/bozze/b1/planimetria' => corpo.contains('"lavori"') ? _proposta({'misure': [{'descrizione': 'Ambulatorio, perimetro', 'lunghezza': '17,20', 'altezza': '3,00'}]}) : _pianta,
      _ => <String, dynamic>{},
    };
    return http.Response(jsonEncode(risposta), 200, headers: {'content-type': 'application/json; charset=utf-8'});
  });
  await tester.pumpWidget(const SizedBox());  // niente stato del giro prima
  await tester.pumpWidget(MultiProvider(
    providers: [Provider<ApiClient>(create: (_) => ApiClient('http://x', client: client)), ChangeNotifierProvider(create: (_) => ContrattoScelto())],
    child: MaterialApp(home: Scaffold(body: PermessoScheda(soloConsultazione: sola, voce: 'contabilita.computi', child: pagina))),
  ));
  await tester.pumpAndSettle();
  return richieste;
}

Widget _finestra(String nome) => Builder(
    builder: (c) => FinestraBozza(api: c.read<ApiClient>(), bozza: _bozza, scegli: (_) async => FileScelto(nome, Uint8List.fromList([1, 2]))));

Dati _salvato(List<http.BaseRequest> r) => jsonDecode((r.lastWhere((x) => x.method == 'PUT') as http.Request).body) as Dati;

void main() {
  testWidgets('elenco dei computi in preparazione', (tester) async {
    for (final l in [1280.0, 390.0]) {
      await _apri(tester, const ComputiPagina(), larghezza: l);
      expect(find.text('Ambulatori'), findsOneWidget);
      expect(find.byKey(const ValueKey('nuova-bozza')), findsOneWidget);
      expect(tester.takeException(), isNull);
    }
  });

  testWidgets('misure di una voce e salvataggio: niente prezzo del prezzario verso l\'API', (tester) async {
    final r = await _apri(tester, _finestra('x.xlsx'));
    expect(find.text('87,10 €'), findsWidgets);
    await tester.tap(find.textContaining('Tinteggiatura con idropittura'));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('nuova-misura')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const ValueKey('misura-1-lunghezza')), '2*(4,00+3,00)');
    await tester.tap(find.byKey(const ValueKey('voce-ok')));
    await tester.pumpAndSettle();
    expect(find.textContaining('Da salvare'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('bozza-salva')));
    await tester.pumpAndSettle();
    final v = _salvato(r);
    expect(v['versione'], 3);
    expect((v['voci'] as List).single['misure'], [{'parti': '10'}, {'lunghezza': '2*(4,00+3,00)'}]);
    expect((v['voci'] as List).single.containsKey('prezzo'), isFalse);
  });

  testWidgets('elenco Excel: si aggiunge solo ciò che si spunta', (tester) async {
    final r = await _apri(tester, _finestra('elenco.xlsx'));
    await tester.tap(find.text('Da un elenco Excel'));
    await tester.pumpAndSettle();
    expect(tester.widget<FilledButton>(find.byKey(const ValueKey('proposte-ok'))).onPressed, isNull);
    await tester.tap(find.byKey(const ValueKey('proposta-0')));
    await tester.tap(find.byKey(const ValueKey('proposta-1')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('proposte-ok')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('bozza-salva')));
    await tester.pumpAndSettle();
    final voci = (_salvato(r)['voci'] as List).cast<Dati>();
    expect(voci.length, 3);
    expect((voci[1]['voce_id'], voci[1]['quantita']), (7, '12.5'));
    expect((voci[2]['voce_id'], voci[2]['da_verificare'], voci[2]['descrizione']), (null, true, 'Ascensore'));
  });

  testWidgets('pianta DXF: controllo, correzioni e misure', (tester) async {
    for (final l in [1280.0, 390.0]) {
      final r = await _apri(tester, _finestra('pianta.dxf'), larghezza: l);
      await tester.tap(find.text('Da una pianta DXF'));
      await tester.pumpAndSettle();
      expect(find.textContaining('1 locali senza nome'), findsOneWidget);
      final lavoro = find.byKey(const ValueKey('lavoro-tinta_pareti'));
      await tester.scrollUntilVisible(lavoro, 200, scrollable: find.descendant(of: find.byType(FinestraPlanimetria), matching: find.byType(Scrollable)).first);
      await tester.ensureVisible(lavoro);
      await tester.pumpAndSettle();
      await tester.tap(lavoro);
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('pianta-misura')));
      await tester.pumpAndSettle();
      expect(find.textContaining('1 righe di misura'), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('proposta-0')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('proposte-ok')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('bozza-salva')));
      await tester.pumpAndSettle();
      expect((_salvato(r)['voci'] as List).last['misure'], [{'descrizione': 'Ambulatorio, perimetro', 'lunghezza': '17,20', 'altezza': '3,00'}]);
      expect(tester.takeException(), isNull);
    }
  });

  testWidgets('con «Mostra» non si modifica né si esporta', (tester) async {
    await _apri(tester, _finestra('x'), sola: true);
    expect(find.byKey(const ValueKey('bozza-cerca')), findsNothing);
    expect(find.byKey(const ValueKey('bozza-salva')), findsNothing);
    expect(find.text('Esporta'), findsNothing);
  });
}
