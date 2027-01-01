import 'dart:convert';
import 'dart:typed_data';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/contabilita/offerta.dart';
import 'package:atti_pa/ui/contabilita/offerta_spiegazioni.dart';
import 'package:atti_pa/ui/permessi.dart';
import 'package:atti_pa/util/scelta_file.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

typedef Dati = Map<String, dynamic>;
const _u = '/api/v1/contabilita/offerte';
final _spiegazioni = [
  {'codice': 'manodopera', 'titolo': 'Costi della manodopera', 'testo': 'dimostrare il costo', 'perche': 'Manodopera inferiore', 'norma': 'art. 41, c. 14'},
  {'codice': 'costi', 'titolo': 'Costi non dichiarati', 'testo': 'indicare i materiali', 'perche': 'Conto incompleto', 'norma': ''},
];
final _calcolo = {
  'righe': [{'voce': 'Manodopera', 'progetto': '40000', 'offerta': '36000', 'differenza': '-4000', 'scostamento': '-10.00'}],
  'conto': {'ricavo': '80000.00', 'costi': '37000', 'residuo': '43000.00', 'residuo_sui_costi': '116.22', 'utile': null, 'mancano': ['Materiali'], 'progetto': {'residuo_sui_costi': '26.50'}},
  'ribasso_effettivo': '20.00', 'avvisi': [{'codice': 'manodopera', 'messaggio': 'La manodopera dichiarata è inferiore a quella del progetto'}], 'spiegazioni': _spiegazioni,
  'voci': {'righe': [{'ribasso': '20.00', 'differenza': '0'}]}, 'squadra': {'righe': <Dati>[]}, 'avvertenza': 'AURA confronta i numeri e non giudica l\'offerta',
};
final _o = {
  'id': 'o1', 'titolo': 'Offerta di prova', 'operatore': 'Impresa di Esempio', 'contratto_id': 7, 'versione': 1, 'ribasso': '20', 'manodopera': '36000', 'modificato_il': '2026-12-31T10:00:00', 'note': null,
  'basi': {'con_manodopera': 'Con la manodopera', 'senza_manodopera': 'Senza manodopera'}, 'nature': {'lavori': 'Lavori', 'servizi': 'Servizi'}, 'ccnl': {'ccnl': null, 'ccnl_progetto': null},
  'dati': {
    'natura': 'lavori', 'progetto': {'importo': '100000', 'manodopera': '40000'}, 'offerta': {'ribasso': '20', 'base_ribasso': 'con_manodopera', 'manodopera': '36000'},
    'voci': [{'codice': 'Y1', 'descrizione': 'Voce', 'quantita': '10', 'prezzo_progetto': '100', 'prezzo_offerto': '80'}], 'squadra': <Dati>[],
  },
  'calcolo': _calcolo,
};

Future<List<http.Request>> _apri(WidgetTester tester, Widget Function(ApiClient api) f, {double larghezza = 1300, bool sola = false, bool vuoto = false}) async {
  tester.view.physicalSize = Size(larghezza, larghezza < 500 ? 780 : 2000);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  PermessoScheda.azzera();
  final richieste = <http.Request>[];
  final client = MockClient((r) async {
    richieste.add(r);
    final risposta = switch ('${r.method} ${r.url.path}') {
      'GET $_u' => {'offerte': vuoto ? [] : [_o]},
      'GET $_u/progetto' => {'valori': {'importo': '100000'}, 'fonti': {'importo': 'Contratto'}, 'note': ['Controlla se comprende la sicurezza'], 'voci': [], 'operatore': 'Impresa di Esempio'},
      'POST $_u' || 'GET $_u/o1' || 'PUT $_u/o1' => _o,
      'POST $_u/o1/importa' => {
          'operatore': 'Altra', 'avvisi': ['Nel foglio i dati di gara sono diversi'], 'calcolo': _calcolo,
          'dati': {...(_o['dati'] as Dati), 'offerta': {'ribasso': '20', 'noli': '1500'}},
        },
      'GET /api/v1/contabilita/bozze' => {'bozze': []},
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

Dati _corpo(List<http.Request> r, String metodo) => jsonDecode(r.lastWhere((x) => x.method == metodo).body) as Dati;

void main() {
  testWidgets('elenco vuoto e nuovo confronto con i dati del contratto, anche a 360 px', (tester) async {
    for (final l in [1300.0, 360.0]) {
      final r = await _apri(tester, (api) => FinestraOfferte(api: api, ambito: const {'contratto_id': '7'}), larghezza: l, vuoto: true);
      expect(find.textContaining('Nessun confronto'), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('offerta-nuova')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('offerta-crea')));
      await tester.pumpAndSettle();
      final c = _corpo(r, 'POST');
      expect([c['contratto_id'], c['operatore'], c['dati']['progetto']], [7, 'Impresa di Esempio', {'importo': '100000'}]);
      expect(find.byKey(const ValueKey('p-importo')), findsOneWidget);
      expect(tester.takeException(), isNull);
    }
  });

  testWidgets('dati, conti e salvataggio', (tester) async {
    final r = await _apri(tester, (api) => FinestraOfferta(api: api, offerta: _o));
    expect(find.text('43.000,00'), findsWidgets);
    expect(find.textContaining('Non dichiarati: materiali'), findsOneWidget);
    expect(find.textContaining('è inferiore a quella del progetto'), findsOneWidget);
    expect(find.textContaining('non giudica'), findsOneWidget);
    await tester.enterText(find.byKey(const ValueKey('o-materiali')), '25.000,50');
    await tester.tap(find.byKey(const ValueKey('squadra-aggiungi')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const ValueKey('squadra-0-qualifica')), 'Operaio');
    await tester.enterText(find.byKey(const ValueKey('squadra-0-costo')), '25,5');
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('offerta-da-salvare')), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('offerta-salva')));
    await tester.pumpAndSettle();
    final d = _corpo(r, 'PUT')['dati'] as Dati;
    expect([d['offerta']['materiali'], d['offerta']['noli'], (d['squadra'] as List).single['costo'], (d['voci'] as List).length], ['25000.50', null, '25.5', 1]);
    await tester.tap(find.byKey(const ValueKey('offerta-voci')));
    await tester.pumpAndSettle();
    expect(find.text('Y1'), findsOneWidget);
  });

  testWidgets('il foglio compilato riempie i campi e resta da salvare', (tester) async {
    await _apri(tester, (api) => FinestraOfferta(api: api, offerta: _o, scegli: (_) async => FileScelto('g.xlsx', Uint8List.fromList([1]))));
    await tester.tap(find.byKey(const ValueKey('offerta-excel')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('offerta-importa')));
    await tester.pumpAndSettle();
    expect(tester.widget<TextField>(find.byKey(const ValueKey('o-noli'))).controller!.text, '1500');
    expect(find.byKey(const ValueKey('offerta-da-salvare')), findsOneWidget);
    expect(find.textContaining('dati di gara sono diversi'), findsOneWidget);
  });

  testWidgets('spiegazioni: si tolgono, si cambiano, se ne aggiungono; al massimo 15 giorni', (tester) async {
    Dati? esito;
    await _apri(tester, (_) => Builder(builder: (c) => TextButton(onPressed: () async => esito = await showDialog<Dati>(context: c, builder: (_) => FinestraSpiegazioni(spiegazioni: _spiegazioni, scelte: const {})), child: const Text('apri'))));
    await tester.tap(find.text('apri'));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('chiedi-costi')));
    await tester.tap(find.byKey(const ValueKey('spiegazione-aggiungi')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const ValueKey('aggiunta-0')), 'inviare il listino');
    await tester.enterText(find.byKey(const ValueKey('spiegazioni-giorni')), '20');
    await tester.pumpAndSettle();
    expect(tester.widget<FilledButton>(find.byKey(const ValueKey('spiegazioni-ok'))).onPressed, isNull);
    await tester.enterText(find.byKey(const ValueKey('spiegazioni-giorni')), '10');
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('spiegazioni-ok')));
    await tester.pumpAndSettle();
    expect(esito, {'giorni': 10, 'escluse': ['costi'], 'testi': {}, 'aggiunte': ['inviare il listino']});
  });

  testWidgets('sola lettura a 360 px', (tester) async {
    await _apri(tester, (api) => FinestraOfferta(api: api, offerta: _o), larghezza: 360, sola: true);
    expect(find.byKey(const ValueKey('offerta-salva')), findsNothing);
    expect(find.byKey(const ValueKey('squadra-aggiungi')), findsNothing);
    expect(tester.takeException(), isNull);
  });
}
