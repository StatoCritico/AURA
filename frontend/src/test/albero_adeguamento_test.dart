import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/patrimonio/navigazione.dart';
import 'package:atti_pa/ui/permessi.dart';
import 'package:atti_pa/ui/prevenzione_incendi/adeguamento.dart';
import 'package:atti_pa/ui/prevenzione_incendi/albero_adeguamento.dart';
import 'package:atti_pa/util/preferenza.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

Map<String, dynamic> _att(int id, int numero, String stato, [String? rinnovo]) => {
      'id': id, 'numero': numero, 'codice': '$numero.1.A', 'categoria': 'A', 'attivita': 'Attività $numero', 'descrizione': null,
      'padiglione': null, 'sanitaria': numero == 68, 'tipo_permesso': 'SCIA', 'data_scia': '2020-01-10', 'data_rinnovo': null,
      'prossimo_rinnovo': rinnovo, 'stato': stato,
    };

Map<String, dynamic> _str(int id, String nome, String dichiarato, String stato, {Map<String, dynamic>? attivita, bool manca68 = false}) => {
      'id': id, 'denominazione': nome, 'padiglione': null, 'sanitaria': true, 'tipologia': 'Oltre 25 posti letto',
      'stato_dichiarato': dichiarato, 'step': 2, 'percentuale': 30.05,
      'prossima_legge': {'step': 3, 'scadenza': '2027-04-24', 'requisito': null}, 'scaduta_legge': null,
      'prossimo_rinnovo': null, 'avvisi': <String>[], 'attivita': attivita, 'attivita_68_mancante': manca68, 'stato': stato,
    };

Map<String, dynamic> _sede(int id, String codice, String nome, {List<Object?> strutture = const [], List<Object?> attivita = const []}) =>
    {'id': id, 'codice': codice, 'denominazione': nome, 'dismessa': false, 'strutture': strutture, 'attivita': attivita};

/// Nord: ospedale (struttura con la 68, e una centrale termica scaduta) e un ambulatorio con la sola 68 in regola.
/// Sud: un magazzino con una sola attività non sanitaria.
final _dati = <String, dynamic>{
  'oggi': '2026-12-01',
  'giorni': 180,
  'ambiti': [
    {'id': 1, 'numero': 1, 'nome': 'Nord', 'sedi': [
      _sede(10, '1OSP', 'Ospedale Nord',
          strutture: [_str(1, 'Ospedale Nord', 'Lavori in corso', 'in_adeguamento', attivita: _att(100, 68, 'in_regola', '2030-01-10'))],
          attivita: [_att(101, 74, 'scaduta', '2025-01-10')]),
      _sede(11, '1AMB', 'Ambulatorio Est', attivita: [_att(110, 68, 'in_regola', '2030-01-10')]),
    ]},
    {'id': 2, 'numero': 2, 'nome': 'Sud', 'sedi': [
      _sede(20, '2MAG', 'Magazzino', attivita: [_att(200, 34, 'in_scadenza', '2027-02-01')]),
    ]},
  ],
}; // fmt: skip

final _nav = NavigatorePatrimonio();

Future<List<String>> _apri(WidgetTester tester,
    {Size misura = const Size(1400, 900), Object? dati, bool solo = false, List<http.Request>? inviate}) async {
  tester.view.physicalSize = misura;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final richieste = <String>[];
  await tester.pumpWidget(MultiProvider(
    providers: [
      Provider<ApiClient>.value(
        value: ApiClient('http://prova', client: MockClient((r) async {
          if (r.method == 'POST') {
            inviate?.add(r);
            return http.Response('file', 200);
          }
          richieste.add('${r.url}');
          return http.Response(jsonEncode(dati ?? _dati), 200, headers: {'content-type': 'application/json'});
        })),
      ),
      ChangeNotifierProvider<NavigatorePatrimonio>.value(value: _nav),
    ],
    child: MaterialApp(home: Scaffold(body: PermessoScheda(soloConsultazione: solo, voce: 'prevenzione_incendi.adeguamento', child: const AlberoAdeguamento()))),
  ));
  await tester.pumpAndSettle();
  return richieste;
}

Finder _in(String chiave, String testo) => find.descendant(of: find.byKey(Key(chiave)), matching: find.text(testo));

Future<void> _tocca(WidgetTester tester, String chiave) async {
  await tester.tap(find.byKey(Key(chiave)));
  await tester.pumpAndSettle();
}

String _riepilogo(WidgetTester tester) => tester.widget<Text>(find.byKey(const Key('albero-riepilogo'))).data!;

void main() {
  setUp(() {
    scriviPreferenza('aura.prevenzione.albero_sanitarie', '1');
    scriviPreferenza('aura.prevenzione.albero_altre', '1');
  });

  testWidgets('i due interruttori nei quattro casi: sedi visibili, stati e numeri ricalcolati', (tester) async {
    await _apri(tester);
    // tutte e due: la struttura e la sua 68 contano una volta
    expect(_riepilogo(tester), '3 sedi, 4 attività: 2 sanitarie, 2 altre');
    expect(_in('ambito-1', 'Scaduta'), findsOneWidget); // il peggiore fra i figli
    expect(_in('sede-10', 'Scaduta'), findsOneWidget);
    expect(_in('sede-20', 'In scadenza'), findsOneWidget);

    // solo sanitarie: il magazzino e il suo ambito spariscono, l'ospedale non è più «Scaduta»
    await _tocca(tester, 'albero-altre');
    expect(_riepilogo(tester), '2 sedi, 2 attività: 2 sanitarie, 0 altre');
    expect(find.byKey(const Key('ambito-2')), findsNothing);
    expect(_in('sede-10', 'In adeguamento'), findsOneWidget);
    expect(_in('ambito-1', 'In adeguamento'), findsOneWidget);

    // nessuna: si dice che cosa fare
    await _tocca(tester, 'albero-sanitarie');
    expect(find.textContaining('Accendi «Attività sanitarie»'), findsOneWidget);
    expect(find.byKey(const Key('ambito-1')), findsNothing);

    // solo altre: l'ambulatorio sparisce
    await _tocca(tester, 'albero-altre');
    expect(_riepilogo(tester), '2 sedi, 2 attività: 0 sanitarie, 2 altre');
    expect(find.byKey(const Key('sede-11')), findsNothing);
    expect(find.byKey(const Key('sede-20')), findsOneWidget);
    // e si ricorda
    expect(leggiPreferenza('aura.prevenzione.albero_sanitarie'), '0');
    expect(leggiPreferenza('aura.prevenzione.albero_altre'), '1');
  });

  testWidgets('all\'apertura vale la scelta ricordata', (tester) async {
    scriviPreferenza('aura.prevenzione.albero_altre', '0');
    await _apri(tester);
    expect(find.byKey(const Key('sede-20')), findsNothing);
  });

  testWidgets('sedi chiuse, poi aperte; clic su sede, struttura e attività', (tester) async {
    await _apri(tester);
    expect(find.byKey(const Key('struttura-1')), findsNothing);
    await _tocca(tester, 'apri-sede-10');
    expect(find.byKey(const Key('struttura-1')), findsOneWidget);
    expect(find.textContaining('30,05% adeguata'), findsOneWidget);
    expect(find.textContaining('stato dichiarato: Lavori in corso'), findsOneWidget);

    await _tocca(tester, 'attivita-100'); // la 68 dentro la struttura
    expect((_nav.richiesta!.pagina, _nav.richiesta!.id), ('sedi_attivita_pi', 100));
    await tester.tap(_in('struttura-1', 'Ospedale Nord'));
    expect((_nav.richiesta!.pagina, _nav.richiesta!.id), ('pi_strutture', 1));
    await tester.tap(_in('sede-10', '1OSP – Ospedale Nord'));
    expect('${_nav.richiesta!.pagina} ${_nav.richiesta!.filtri}', 'pi_strutture {sede_id: 10}');
    await tester.tap(_in('sede-20', '2MAG – Magazzino')); // senza strutture
    expect('${_nav.richiesta!.pagina} ${_nav.richiesta!.filtri}', 'sedi_attivita_pi {sede_id: 20}');

    await tester.tap(find.text('Espandi tutto'));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('attivita-200')), findsOneWidget);
    await tester.tap(find.text('Comprimi'));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('attivita-200')), findsNothing);
  });

  testWidgets('filtri per stato, ricerca e sedi senza attività', (tester) async {
    final richieste = await _apri(tester);
    await _tocca(tester, 'albero-stato-scaduta');
    expect(_riepilogo(tester), '1 sede, 1 attività: 0 sanitarie, 1 altre');
    expect(find.text('In regola 1'), findsOneWidget); // i numeri della legenda non si azzerano
    await _tocca(tester, 'albero-stato-scaduta');
    await tester.enterText(find.byKey(const Key('albero-cerca')), 'magaz');
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('sede-10')), findsNothing);
    expect(find.byKey(const Key('sede-20')), findsOneWidget);
    await tester.tap(find.text('Sedi senza attività'));
    await tester.pumpAndSettle();
    expect(richieste.last, endsWith('/adeguamento/albero?tutte=1'));
  });

  testWidgets('scarico: quello che si vede; con «Mostra» è disattivato', (tester) async {
    final inviate = <http.Request>[];
    await _apri(tester, inviate: inviate);
    await _tocca(tester, 'albero-altre');
    await tester.tap(find.text('Scarica'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Excel (.xlsx)'));
    await tester.pumpAndSettle();
    final corpo = jsonDecode(inviate.single.body) as Map<String, dynamic>;
    final righe = (corpo['righe'] as List).cast<List>();
    expect([corpo['voce'], corpo['intestazioni']], ['prevenzione_incendi.adeguamento', intestazioniAlbero]);
    expect(righe.length, 2); // ospedale, ambulatorio
    expect(righe.first.sublist(4, 11),
        ['Ospedale Nord (attività 68.1.A)', 'In adeguamento', 'Lavori in corso', 2, 30.05, 'SCIA', '2020-01-10']);
    await tester.pumpWidget(const SizedBox());
    await _apri(tester, solo: true, inviate: inviate);
    await tester.tap(find.text('Scarica'), warnIfMissed: false);
    await tester.pumpAndSettle();
    expect(find.text('CSV'), findsNothing);
  });

  testWidgets('a 400 px tutto si legge, con gli avvisi', (tester) async {
    final dati = {
      'giorni': 180,
      'ambiti': [
        {'id': 1, 'numero': 1, 'nome': 'Nord', 'sedi': [
          _sede(1, '1OSP', 'Ospedale con un nome molto lungo che va a capo su più righe',
              strutture: [_str(1, 'Padiglione delle degenze e degli ambulatori', 'Non allineata', 'non_allineata', manca68: true)]),
        ]},
      ],
    }; // fmt: skip
    await _apri(tester, misura: const Size(400, 800), dati: dati);
    final elenco = find.descendant(of: find.byType(ListView), matching: find.byType(Scrollable)).first;
    await tester.scrollUntilVisible(find.byKey(const Key('apri-sede-1')), 200, scrollable: elenco);
    await _tocca(tester, 'apri-sede-1');
    await tester.scrollUntilVisible(find.text('Attività 68 non censita'), 200, scrollable: elenco);
    expect(_in('struttura-1', 'Non allineata'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('200 sedi: si costruiscono solo le righe a schermo', (tester) async {
    await _apri(tester, dati: {
      'giorni': 180,
      'ambiti': [
        {'id': 1, 'numero': 1, 'nome': 'Nord', 'sedi': [
          for (var i = 0; i < 200; i++) _sede(i, 'S$i', 'Sede $i', attivita: [_att(i, 74, 'in_regola')]),
        ]},
      ],
    }); // fmt: skip
    expect(find.byKey(const Key('sede-0')), findsOneWidget);
    expect(find.byKey(const Key('sede-199')), findsNothing);
  });

  testWidgets('Adeguamento: dall\'albero alla sottoscheda, e una richiesta già pronta la apre subito', (tester) async {
    tester.view.physicalSize = const Size(1600, 900);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final nav = NavigatorePatrimonio();
    final chieste = <Uri>[];
    Widget pagina(Key k) => MultiProvider(
          key: k,
          providers: [
            Provider<ApiClient>.value(value: ApiClient('http://prova', client: MockClient((r) async {
              chieste.add(r.url);
              final p = r.url.path;
              final corpo = p.endsWith('/albero')
                  ? _dati
                  : p.endsWith('/voci')
                      ? {'voci': [{'id': 10, 'etichetta': '1OSP – Ospedale Nord'}]}
                      : p.endsWith('/tabelle')
                          ? {'tabelle': {}}
                          : {'righe': [], 'totale': 0};
              return http.Response(jsonEncode(corpo), 200, headers: {'content-type': 'application/json'});
            }))),
            ChangeNotifierProvider<NavigatorePatrimonio>.value(value: nav),
          ],
          child: const MaterialApp(home: Scaffold(body: AdeguamentoAntincendio())),
        );
    await tester.pumpWidget(pagina(const Key('a')));
    await tester.pumpAndSettle();
    await tester.tap(_in('sede-10', '1OSP – Ospedale Nord'));
    await tester.pumpAndSettle();
    expect(nav.richiesta, isNull); // l'ha presa la tabella
    expect(chieste.any((u) => u.path.endsWith('/sedi/voci')), isTrue);

    nav.vai('pi_incarichi', filtri: {'struttura_id': '1'});
    chieste.clear();
    await tester.pumpWidget(pagina(const Key('b')));
    await tester.pumpAndSettle();
    expect(nav.richiesta, isNull);
    expect(chieste.any((u) => u.path.endsWith('/albero')), isFalse);
  });
}
