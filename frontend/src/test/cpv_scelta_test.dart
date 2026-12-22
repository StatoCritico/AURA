import 'dart:async';
import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/archivi/cpv_vocabolario.dart';
import 'package:atti_pa/ui/contratti/cpv_api.dart';
import 'package:atti_pa/ui/contratti/cpv_scelta.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// Campo del codice CPV: codice con descrizione e percorso, dialogo con le tre schede (Proposte di AURA,
/// Cerca, Albero), codici non proponibili non selezionabili, conferma per un codice di un'altra natura;
/// riapertura sull'albero posizionato sull'ultimo codice scelto; riquadro del vocabolario in Archivi →
/// Aggiornamenti.
void main() {
  Map<String, dynamic> p(String c, String d) => {'codice': c, 'descrizione': d};
  final percorso = [
    p('45000000-7', 'Lavori di costruzione'),
    p('45300000-0', 'Lavori di installazione di impianti in edifici'),
    p('45330000-9', 'Lavori di idraulica'),
    p('45331000-6', 'Lavori di installazione di impianti di riscaldamento, ventilazione e climatizzazione'),
  ];
  Map<String, dynamic> voce(String c, String d, {bool proponibile = true, int figli = 0, bool coerente = true,
          String? motivo}) =>
      {'codice': c, 'descrizione': d, 'livello_nome': proponibile ? 'categoria' : 'classe', 'proponibile': proponibile,
       'non_proponibile': motivo, 'figli': figli, 'coerente': coerente, 'percorso': percorso};

  late List<String> richieste;

  MockClient client() => MockClient((r) async {
        richieste.add('${r.method} ${r.url.path}${r.url.hasQuery ? '?${r.url.query}' : ''}');
        Object corpo;
        final path = r.url.path;
        if (path == '/api/v1/cpv/albero') {
          final padre = r.url.queryParameters['padre'];
          corpo = padre == '45330000-9'
              ? {'padre': voce('45330000-9', 'Lavori di idraulica', proponibile: false), 'figli': [
                  for (var i = 0; i < 30; i++) voce('45332${i.toString().padLeft(3, '0')}-1', 'Voce di riempimento $i'),
                  voce('45331000-6', 'Lavori di installazione di impianti di riscaldamento, ventilazione e climatizzazione'),
                ]}
              : padre == null
              ? {'padre': null, 'figli': [voce('45000000-7', 'Lavori di costruzione', proponibile: false, figli: 5,
                    motivo: 'divisione: raggruppamento, ANAC chiede almeno la categoria')]}
              : {'padre': voce('45000000-7', 'Lavori di costruzione', proponibile: false), 'figli': [
                  voce('45330000-9', 'Lavori di idraulica', proponibile: false, figli: 3,
                      motivo: 'classe: raggruppamento, ANAC chiede almeno la categoria'),
                  voce('45111000-8', 'Lavori di demolizione', coerente: true),
                ]};
        } else if (path == '/api/v1/cpv/cerca') {
          corpo = {'risultati': [
            voce('03115130-0', 'Lino', motivo: 'codice con cifra di controllo -0: non accettato da alcune piattaforme regionali di e-procurement',
                proponibile: false),
            voce('50750000-7', 'Servizi di manutenzione di ascensori', coerente: false),
          ]};
        } else if (path == '/api/v1/cpv/stato') {
          corpo = {
            'codici': 9454, 'validi': 9454, 'proponibili': 7608, 'versione': '2008 (2026-05-20)', 'data_fonte': '2026-05-20',
            'ultimo': {'fonte': 'file', 'stato': 'fatto', 'file_nome': 'cpv_2008.xml', 'aggiunti': 0, 'modificati': 2,
                       'ritirati': 0, 'creato_il': '2026-12-20T10:00:00', 'concluso_il': '2026-12-20T10:00:05'},
            'in_corso': null, 'storico': [],
          };
        } else if (path == '/api/v1/cpv/aggiorna') {
          corpo = {'aggiornamento': 3, 'stato': 'in_coda'};
        } else {
          corpo = {...voce('45331000-6', 'Lavori di installazione di impianti di riscaldamento, ventilazione e climatizzazione'),
                   'percorso': percorso};
        }
        return http.Response(jsonEncode(corpo), 200, headers: {'content-type': 'application/json; charset=utf-8'});
      });

  Widget app(Widget figlio) => Provider<ApiClient>.value(
        value: ApiClient('http://prova', client: client()),
        child: MaterialApp(home: Scaffold(body: SingleChildScrollView(child: figlio))),
      );

  setUp(() => richieste = []);

  testWidgets('campo, proposte di AURA, cerca e albero', (tester) async {
    tester.view.physicalSize = const Size(1400, 1600);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    String? scelto = '45331000-6';
    var chiamate = 0;
    Future<List<Map>> suggerimenti() async {
      chiamate++;
      return [
        {'codice': '45331200-8', 'descrizione': 'Lavori di installazione di impianti di ventilazione e climatizzazione',
         'percorso': [...percorso, p('45331200-8', 'Lavori di installazione di impianti di ventilazione e climatizzazione')],
         'punteggio': 1.0, 'motivo': 'Parole trovate: UTA, climatizzazione.', 'parole': ['UTA', 'climatizzazione']},
        {'codice': '45351000-2', 'descrizione': 'Lavori di installazione di ingegneria meccanica', 'percorso': percorso,
         'punteggio': 0.6, 'motivo': 'Nell\'albero: impianti.', 'parole': <String>[]},
      ];
    }

    await tester.pumpWidget(app(StatefulBuilder(
      builder: (c, aggiorna) => CampoCpv(
        valore: scelto,
        natura: 'lavori',
        onChanged: (v) => aggiorna(() => scelto = v),
        suggerimenti: suggerimenti,
      ),
    )));
    await tester.pumpAndSettle();
    expect(find.textContaining('45331000-6  Lavori di installazione di impianti di riscaldamento'), findsOneWidget);
    expect(find.textContaining('45 Lavori di costruzione › 453 Lavori di installazione'), findsOneWidget);

    // Proposte di AURA (con un codice già scelto il dialogo si apre sull'albero posizionato lì)
    await tester.tap(find.text('Scegli'));
    await tester.pumpAndSettle();
    expect(chiamate, 1);
    await tester.tap(find.text('Proposte di AURA'));
    await tester.pumpAndSettle();
    expect(find.text('Parole trovate: UTA, climatizzazione.'), findsOneWidget);
    expect(find.text('UTA'), findsOneWidget);
    expect(find.textContaining('comunicato ANAC'), findsOneWidget);
    await tester.tap(find.widgetWithText(FilledButton, 'Scegli').first);
    await tester.pumpAndSettle();
    expect(scelto, '45331200-8');

    // Cerca: il codice «-0» non si sceglie; uno di un'altra natura chiede conferma
    await tester.tap(find.text('Scegli'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Cerca').first);
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField), 'ascensori');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();
    expect(richieste.last, contains('q=ascensori'));
    expect(richieste.last, contains('natura=lavori'));
    expect(find.textContaining('non accettato da alcune piattaforme regionali di e-procurement'), findsWidgets);
    expect(find.text('Altra natura: verificare la coerenza con l\'oggetto'), findsOneWidget);
    await tester.tap(find.widgetWithText(TextButton, 'Scegli').last);
    await tester.pumpAndSettle();
    expect(find.text('Codice di un\'altra natura'), findsOneWidget);
    await tester.tap(find.text('Annulla').last);
    await tester.pumpAndSettle();
    expect(scelto, '45331200-8');

    // Albero: divisione non selezionabile, si apre; si sceglie una categoria
    await tester.tap(find.text('Albero'));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(TextButton, 'Divisioni'));
    await tester.pumpAndSettle();
    expect(find.text('Non selezionabile: divisione: raggruppamento, ANAC chiede almeno la categoria'), findsOneWidget);
    await tester.tap(find.byTooltip('Apri (5)'));
    await tester.pumpAndSettle();
    expect(richieste.last, contains('padre=45000000-7'));
    expect(find.textContaining('45 Lavori di costruzione'), findsWidgets);
    await tester.tap(find.widgetWithText(TextButton, 'Scegli').last);
    await tester.pumpAndSettle();
    expect(scelto, '45111000-8');

    // togliere il codice
    await tester.tap(find.byTooltip('Togli il codice'));
    await tester.pumpAndSettle();
    expect(scelto, isNull);
    expect(find.text('Nessun codice'), findsOneWidget);
  });

  testWidgets('proposte rapide subito, quelle affinate con un pulsante', (tester) async {
    final modello = Completer<List<Map>>();
    await tester.pumpWidget(Provider<ApiClient>.value(
      value: ApiClient('', client: MockClient((r) async => http.Response('{}', 200))),
      child: MaterialApp(home: Scaffold(body: DialogoCpv(
        rapidi: () async => [{'codice': '45261000-4', 'descrizione': 'Coperture', 'punteggio': 0.6, 'fonte': 'lessicale'}],
        suggerimenti: () => modello.future,
      ))),
    )); // fmt: skip
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 100));
    expect(find.textContaining('45261000-4'), findsOneWidget);
    expect(find.textContaining('sta affinando'), findsOneWidget);
    modello.complete([{'codice': '45260000-7', 'descrizione': 'Lavori su tetti', 'punteggio': 0.9, 'fonte': 'modello'}]);
    await tester.pumpAndSettle();
    expect(find.textContaining('45260000-7'), findsNothing);
    await tester.tap(find.byKey(const Key('mostra-affinate')));
    await tester.pumpAndSettle();
    expect(find.textContaining('45260000-7'), findsOneWidget);
  });

  testWidgets('avviso ANAC per la natura e campo senza proposte', (tester) async {
    tester.view.physicalSize = const Size(1400, 1200);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(app(CampoCpv(valore: '45331000-6', natura: 'servizi', onChanged: (_) {})));
    await tester.pumpAndSettle();
    expect(find.textContaining('non è della natura «Servizi»'), findsOneWidget);
    await tester.tap(find.text('Scegli'));
    await tester.pumpAndSettle();
    // con un codice scelto si apre l'albero; senza codice e senza la callback si apre «Cerca»
    expect(find.text('Parola chiave o codice'), findsNothing);
    await tester.tap(find.text('Annulla'));
    await tester.pumpAndSettle();
    await tester.pumpWidget(app(CampoCpv(key: const ValueKey(2), valore: null, natura: 'servizi', onChanged: (_) {})));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Scegli'));
    await tester.pumpAndSettle();
    expect(find.text('Parola chiave o codice'), findsOneWidget);
    expect(coerenteCpv('48311000-1', 'fornitura'), isTrue);
    expect(coerenteCpv('72230000-6', 'fornitura_posa'), isFalse);
    expect(coerenteCpv('72230000-6', 'servizi_intellettuali'), isTrue);
  });

  testWidgets('riapertura: albero posizionato sull\'ultimo codice scelto, voce evidenziata e visibile', (tester) async {
    tester.view.physicalSize = const Size(1400, 1000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    String? scelto;
    await tester.pumpWidget(app(Builder(
      builder: (c) => TextButton(
        onPressed: () async => scelto = await mostraSceltaCpv(c, natura: 'lavori', posizione: '45331000-6'),
        child: const Text('Apri'),
      ),
    )));
    await tester.tap(find.text('Apri'));
    await tester.pumpAndSettle();
    expect(richieste, contains('GET /api/v1/cpv/45331000-6'));
    expect(richieste.last, contains('padre=45330000-9'));
    // il percorso aperto fino alla classe, la voce evidenziata e portata in vista (dopo 30 voci)
    expect(find.textContaining('4533 Lavori di idraulica'), findsOneWidget);
    final voce = find.ancestor(
        of: find.textContaining('45331000-6  Lavori di installazione'), matching: find.byType(ListTile));
    expect(tester.widget<ListTile>(voce).selected, isTrue);
    expect(tester.getRect(voce).bottom, lessThan(1000));
    expect(tester.getRect(voce).top, greaterThan(0));
    await tester.tap(find.descendant(of: voce, matching: find.widgetWithText(TextButton, 'Scegli')));
    await tester.pumpAndSettle();
    expect(scelto, '45331000-6');
  });

  testWidgets('riquadro del vocabolario in Archivi → Aggiornamenti', (tester) async {
    tester.view.physicalSize = const Size(1400, 1200);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(app(const VocabolarioCpvPanel()));
    await tester.pumpAndSettle();
    expect(find.text('Vocabolario CPV'), findsOneWidget);
    expect(find.textContaining('9454 codici validi su 9454, 7608 selezionabili'), findsOneWidget);
    expect(find.textContaining('file di TED (cpv_2008.xml)'), findsOneWidget);
    await tester.tap(find.text('Controlla ora'));
    await tester.pumpAndSettle();
    expect(richieste, contains('POST /api/v1/cpv/aggiorna'));
  });
}
