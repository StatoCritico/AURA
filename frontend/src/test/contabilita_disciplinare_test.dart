import 'dart:convert';
import 'dart:typed_data';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/contabilita/disciplinare.dart';
import 'package:atti_pa/ui/contabilita/disciplinare_testi.dart';
import 'package:atti_pa/ui/permessi.dart';
import 'package:atti_pa/util/scelta_file.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

typedef Dati = Map<String, dynamic>;
const _u = '/api/v1/contabilita/disciplinari';

Dati _testo(String id, String titolo, {bool approvato = false}) => {
      'id': id, 'titolo': titolo, 'testo': 'Testo di $titolo', 'norme': <String>['L. 7/1990'], 'capitoli': <String>[], 'codici': <String>['Y01'], 'parole': <String>[], 'ordine': 0,
      'stato': approvato ? 'approvato' : 'bozza', 'versione': 1, 'versione_approvata': approvato ? 1 : null, 'approvato_da': approvato ? 'paolo' : null,
      'approvato_il': approvato ? '2026-12-31T10:00:00' : null, 'origine': 'scritto', 'note': null,
    };
Dati _intero(Dati p) => {
      ...p, 'stato_norme': [{'norma': 'L. 7/1990', 'stato': 'non_in_vigore', 'messaggio': 'Abrogata dal 01/05/2010'}],
      'versioni': [{'versione': 1, 'titolo': p['titolo'], 'testo': p['testo'], 'norme': <String>[], 'salvato_da': 'paolo', 'salvato_il': '2026-12-31T09:00:00', 'approvato_da': null, 'approvato_il': null}],
    };
Dati _riga(String id, String titolo, String capitolo, bool entra) => {
      'paragrafo_id': id, 'titolo': titolo, 'capitolo': capitolo, 'presente': true, 'entra': entra, 'stato': entra ? 'approvato' : 'bozza', 'modifiche_in_bozza': false, 'motivo': 'codice «Y01»', 'voci': ['Y01.002'],
    };
final _disc = {
  'id': 'd1', 'titolo': 'Disciplinare', 'oggetto': null, 'contratto_id': 7, 'computo': 'Ambulatori', 'articoli': 3, 'versione': 1, 'paragrafi': 2, 'modificato_il': '2026-12-31T10:00:00', 'avvisi': <String>[],
  'righe': [_riga('p1', 'Demolizioni', 'Opere', true), _riga('p2', 'Intonaci', 'Finiture', false)],
  'senza_testo': [{'codice': 'Y03.001', 'descrizione': 'Tinteggiatura di pareti', 'capitolo': 'Finiture', 'voci': [3]}],
  'norme': [{'norma': 'L. 7/1990', 'stato': 'non_in_vigore', 'messaggio': 'Abrogata dal 01/05/2010'}], 'altri': [{'id': 'p3', 'titolo': 'Scavi', 'stato': 'bozza'}],
};

Future<List<http.Request>> _apri(WidgetTester tester, Widget Function(ApiClient api) f, {double larghezza = 1200, bool sola = false, bool vuoto = false}) async {
  tester.view.physicalSize = Size(larghezza, larghezza < 500 ? 780 : 1400);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  PermessoScheda.azzera();
  final richieste = <http.Request>[];
  final client = MockClient((r) async {
    richieste.add(r);
    final risposta = switch ('${r.method} ${r.url.path}') {
      'GET $_u' => {'disciplinari': vuoto ? [] : [_disc]},
      'POST $_u' || 'GET $_u/d1' || 'PUT $_u/d1' || 'POST $_u/d1/ricerca' => _disc,
      'GET $_u/paragrafi' => {'paragrafi': vuoto ? [] : [_testo('p1', 'Demolizioni', approvato: true), _testo('p2', 'Intonaci')], 'modello': true},
      'POST $_u/paragrafi' || 'PUT $_u/paragrafi/p2' => _testo('p2', 'Intonaci'),
      'GET $_u/paragrafi/p2' => _intero(_testo('p2', 'Intonaci')),
      'POST $_u/paragrafi/p2/approva' => _testo('p2', 'Intonaci', approvato: true),
      'POST $_u/paragrafi/proponi' => _testo('p2', 'Intonaci'),
      'POST $_u/paragrafi/importa' => {'importati': 1, 'sezioni': [
          {'posizione': 0, 'titolo': 'Opere', 'livello': 1, 'capitolo': '', 'testo': '', 'norme': [], 'presente': false},
          {'posizione': 1, 'titolo': 'Massetti', 'livello': 2, 'capitolo': 'Opere', 'testo': 'Testo', 'norme': [], 'presente': false},
        ]},
      'GET /api/v1/contabilita/bozze' => {'bozze': [{'id': 'b1', 'titolo': 'Ambulatori', 'numero_voci': 3}]},
      'GET /api/v1/contabilita/lavori' => {'file': [], 'sal': []},
      _ => <String, dynamic>{},
    };
    return http.Response(jsonEncode(risposta), 200, headers: {'content-type': 'application/json; charset=utf-8'});
  });
  await tester.pumpWidget(const SizedBox());
  await tester.pumpWidget(Provider<ApiClient>(
    create: (_) => ApiClient('http://x', client: client),
    child: MaterialApp(home: Scaffold(body: PermessoScheda(soloConsultazione: sola, voce: 'contabilita.computi', child: Builder(builder: (c) => f(c.read<ApiClient>()))))),
  ));
  await tester.pumpAndSettle();
  return richieste;
}

Dati _corpo(List<http.Request> r, String metodo, [String fine = '']) => jsonDecode(r.lastWhere((x) => x.method == metodo && x.url.path.endsWith(fine)).body) as Dati;

void main() {
  testWidgets('elenco e archivio vuoti dicono che cosa fare, anche a 360 px', (tester) async {
    for (final l in [1200.0, 360.0]) {
      final r = await _apri(tester, (api) => FinestraDisciplinari(api: api, ambito: const {}), larghezza: l, vuoto: true);
      expect(find.textContaining('Nessun disciplinare'), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('disc-archivio')));
      await tester.pumpAndSettle();
      expect(find.textContaining('L\'archivio è vuoto'), findsOneWidget);
      await tester.ensureVisible(find.byKey(const ValueKey('testi-esempio')));
      await tester.tap(find.byKey(const ValueKey('testi-esempio')));
      await tester.pumpAndSettle();
      expect(r.where((x) => x.url.path.endsWith('/esempi')).length, 1);
      expect(tester.takeException(), isNull);
    }
  });

  testWidgets('nuovo da un computo, ordine e rimozione', (tester) async {
    final r = await _apri(tester, (api) => FinestraDisciplinari(api: api, ambito: const {'contratto_id': '7'}));
    await tester.tap(find.byKey(const ValueKey('disc-nuovo')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('scelta-computo')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Ambulatori (in preparazione)').last);
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('disc-crea')));
    await tester.pumpAndSettle();
    expect([_corpo(r, 'POST')['computo_tipo'], _corpo(r, 'POST')['computo_id']], ['bozza', 'b1']);
    expect(find.textContaining('Un paragrafo non è approvato'), findsOneWidget);
    expect(find.text('Voci senza testo (1)'), findsOneWidget);
    expect(find.textContaining('Abrogata dal 01/05/2010'), findsOneWidget);
    // giù: prende il capitolo del vicino
    await tester.tap(find.descendant(of: find.byKey(const ValueKey('riga-p1')), matching: find.byTooltip('Sposta o togli')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Sposta giù'));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('disc-aggiungi')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Scavi (in bozza)'));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('disc-salva')));
    await tester.pumpAndSettle();
    expect(_corpo(r, 'PUT')['righe'], [
      {'paragrafo_id': 'p2', 'capitolo': 'Finiture'}, {'paragrafo_id': 'p1', 'capitolo': 'Finiture'}, {'paragrafo_id': 'p3', 'capitolo': 'Finiture'}, //
    ]);
  });

  testWidgets('testo: segni, salvataggio, approvazione dopo la conferma', (tester) async {
    final r = await _apri(tester, (api) => FinestraParagrafo(api: api, paragrafo: _intero(_testo('p2', 'Intonaci'))));
    expect(find.textContaining('Abrogata dal'), findsOneWidget);
    final campo = find.byKey(const ValueKey('testo-testo'));
    await tester.enterText(campo, 'uno\ndue');
    await tester.tap(find.byTooltip('Elenco'));
    await tester.pumpAndSettle();
    expect(tester.widget<TextField>(campo).controller!.text, 'uno\n- due');
    OutlinedButton approva() => tester.widget(find.byKey(const ValueKey('testo-approva')));
    expect(approva().onPressed, isNull);  // prima si salva
    await tester.enterText(find.byKey(const ValueKey('testo-parole')), 'intonaco\n\n parete divisoria ');
    await tester.tap(find.byKey(const ValueKey('testo-salva')));
    await tester.pumpAndSettle();
    final c = _corpo(r, 'PUT');
    expect([c['versione'], c['testo'], c['parole'], c['codici']], [1, 'uno\n- due', ['intonaco', 'parete divisoria'], ['Y01']]);
    await tester.tap(find.byKey(const ValueKey('testo-approva')));
    await tester.pumpAndSettle();
    expect(r.any((x) => x.url.path.endsWith('/approva')), isFalse);
    await tester.tap(find.widgetWithText(FilledButton, 'Conferma').last);
    await tester.pumpAndSettle();
    expect(_corpo(r, 'POST', '/approva'), {'versione': 1});
  });

  testWidgets('importazione da Word e bozza del modello', (tester) async {
    final r = await _apri(tester, (api) => FinestraDisciplinari(api: api, ambito: const {}, scegli: (_) async => FileScelto('c.docx', Uint8List.fromList([1]))));
    await tester.tap(find.byKey(const ValueKey('disc-archivio')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('testo-word')));
    await tester.pumpAndSettle();
    expect(find.text('Importa 1'), findsOneWidget);  // la sezione con il solo titolo non è scelta
    await tester.tap(find.byKey(const ValueKey('sezioni-ok')));
    await tester.pumpAndSettle();
    expect(latin1.decode(r.lastWhere((x) => x.url.path.endsWith('/importa')).bodyBytes), contains('[1]'));
    await tester.tap(find.byKey(const ValueKey('testo-modello')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const ValueKey('testo-lavorazione')), 'pavimento in gomma');
    await tester.tap(find.text('Scrivi la bozza'));
    await tester.pumpAndSettle();
    expect(_corpo(r, 'POST', '/proponi'), {'lavorazione': 'pavimento in gomma'});
    expect(find.byKey(const ValueKey('testo-stato')), findsOneWidget);
  });

  testWidgets('sola lettura a 360 px', (tester) async {
    await _apri(tester, (api) => FinestraDisciplinare(api: api, disciplinare: _disc), larghezza: 360, sola: true);
    expect(find.byKey(const ValueKey('disc-salva')), findsNothing);
    expect(find.byTooltip('Sposta o togli'), findsNothing);
    expect(tester.takeException(), isNull);
    await _apri(tester, (api) => FinestraParagrafo(api: api, paragrafo: _intero(_testo('p2', 'Intonaci'))), larghezza: 360, sola: true);
    expect(find.byKey(const ValueKey('testo-salva')), findsNothing);
    expect(tester.takeException(), isNull);
  });
}
