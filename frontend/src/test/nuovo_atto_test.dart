import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/bozze/cerca_modelli.dart';
import 'package:atti_pa/ui/bozze/nuovo_atto.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// «Nuovo atto» (23/12/2026): con una fase il modello si sceglie a discesa fra i suoi; senza fase si cerca
/// per parole e il modello porta con sé la sua fase predefinita. Il codice dei contratti si legge intero.
void main() {
  Map<String, dynamic> modello(String id, String titolo, List<String> fasi, {List<String> tipi = const []}) => {
        'id': id, 'codice': 'AURA_$id', 'titolo': titolo, 'descrizione': null, 'tipologia_descrizione': 'Atto',
        'classificazione': {'fasi': fasi, 'tipi_contratto': tipi},
      }; // fmt: skip
  final fasi = [
    for (final (c, n) in const [('01', 'Istruttoria'), ('23', 'Aggiudicazione'), ('43', 'Varianti'), ('47', 'Consegna'), ('52', 'Sospensioni')])
      {'id': 'f$c', 'codice': c, 'nome': n, 'nome_sottocartella': '${c}_$n'},
  ];
  final modelli = [
    modello('m1', 'Determina di affidamento diretto', ['23'], tipi: ['affidamento']),
    modello('m2', 'Verbale di consegna dei lavori', ['47']),
    modello('m3', 'Atto di sottomissione', ['52', '43']),
    modello('m4', 'Convocazione per la consegna dei lavori', ['47']),
    modello('m5', 'Lettera generica', []),
    {...modello('m7', 'Dichiarazione di conflitto di interessi', ['01']), 'dichiarante': true},
    modello('m6', 'Contratto applicativo', ['23'], tipi: ['contratto_applicativo']),
  ];
  const codice = 'D.Lgs. 36/2023 dopo il correttivo (D.Lgs. 209/2024), con le modifiche successive';

  Future<List<http.Request>> apri(WidgetTester tester, {Size schermo = const Size(1400, 1000), String? contratto = '1'}) async {
    tester.view.physicalSize = schermo;
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final richieste = <http.Request>[];
    final client = MockClient((r) async {
      richieste.add(r);
      final Object corpo = switch (r.url.path) {
        '/api/v1/atti/contratti' => {
            'disponibili': true,
            'contratti': [
              {'id': '1', 'etichetta': '26L03 – Copertura', 'tipo': 'affidamento', 'cartella': '/c/26L03'},
            ],
          },
        '/api/v1/fasi' => fasi,
        '/api/v1/modelli' => modelli,
        '/api/v1/atti/percorsi' => [
            {'chiave': 'contratti', 'etichetta': 'Contratti'},
          ],
        '/api/v1/atti/codici' => {
            'codici': [
              {'id': 'c1', 'nome': codice},
            ],
            'vigente_id': 'c1',
            'da_tabella': true,
          },
        '/api/v1/atti/ordini' => {'ordini': <Object>[]},
        '/api/v1/atti/dichiaranti' => [
            {'sigla': 'RUP-DEC', 'nome': 'Ing. Anna Prova', 'ruoli': ['rup', 'dec'], 'esterno': false},
            {'sigla': 'CSE', 'nome': 'Ugo Esempio', 'ruoli': ['cse'], 'esterno': true},
          ],
        '/api/v1/atti/destinazione' => {'percorso': '/c/${r.url.queryParameters['fase_id']}', 'motivo': null},
        '/api/v1/bozze' => {'id': 'b1'},
        _ => <String, Object>{},
      };
      return http.Response.bytes(utf8.encode(jsonEncode(corpo)), 200, headers: {'content-type': 'application/json'});
    });
    await tester.pumpWidget(Provider<ApiClient>.value(
      value: ApiClient('', client: client),
      child: MaterialApp(home: Scaffold(body: Builder(builder: (context) => TextButton(
            onPressed: () => creaNuovoAtto(context, contrattoId: contratto),
            child: const Text('apri'),
          )))),
    )); // fmt: skip
    await tester.tap(find.text('apri'));
    await tester.pumpAndSettle();
    return richieste;
  }

  Finder trovato(String id) => find.byKey(Key('modello-trovato-$id'));
  final cerca = find.byKey(const Key('cerca-modello'));

  Future<void> scegliFase(WidgetTester tester, String nome) async {
    await tester.tap(find.byWidgetPredicate((w) => w is DropdownButtonFormField<String> && w.decoration.labelText == 'Fase'));
    await tester.pumpAndSettle();
    await tester.tap(find.text(nome).last);
    await tester.pumpAndSettle();
  }

  Future<Map<String, dynamic>> crea(WidgetTester tester, List<http.Request> richieste) async {
    await tester.tap(find.widgetWithText(FilledButton, 'Crea'));
    await tester.pumpAndSettle();
    return jsonDecode(richieste.lastWhere((r) => r.method == 'POST').body) as Map<String, dynamic>;
  }

  test('ricerca per parole: desinenze, accenti, ordine, parole parziali', () {
    List<String> id(String t) => [for (final m in cercaModelli(t, modelli, fasi)) m['id'] as String];
    expect(id(''), hasLength(modelli.length));
    expect(id('affidamenti diretti'), ['m1']);
    expect(id('consegna lavori'), ['m2', 'm4']);
    expect(id('VERBALI di consegna'), ['m2']);
    expect(id('varianti'), ['m3']); // dal nome di una sua fase
    expect(id('verbale sottomissione'), ['m2', 'm3']); // nessuno le ha tutte
    expect(id('aeroporto'), isEmpty);
  });

  testWidgets('senza fase: si cerca per parole e il modello porta la sua fase', (tester) async {
    final richieste = await apri(tester);
    await tester.enterText(cerca, 'consegna');
    await tester.pumpAndSettle();
    expect(trovato('m2'), findsOneWidget);
    expect(trovato('m4'), findsOneWidget);
    expect(trovato('m1'), findsNothing);
    await tester.tap(trovato('m2'));
    await tester.pumpAndSettle();
    expect(find.text('Esecuzione › 47 Consegna'), findsWidgets);
    expect(cerca, findsOneWidget); // si può ancora cercare
    await tester.pump(const Duration(milliseconds: 400)); // la cartella si chiede dopo una pausa
    await tester.pumpAndSettle();
    expect(find.text('/c/f47'), findsOneWidget);
    final corpo = await crea(tester, richieste);
    expect(corpo['modello_id'], 'm2');
    expect(corpo['fase_id'], 'f47');
  });

  testWidgets('dichiarazione: si sceglie chi dichiara; negli altri modelli non si chiede', (tester) async {
    final richieste = await apri(tester);
    await tester.enterText(cerca, 'verbale');
    await tester.pumpAndSettle();
    await tester.tap(trovato('m2'));
    await tester.pumpAndSettle();
    expect(find.text('Chi dichiara'), findsNothing);
    await tester.enterText(cerca, 'conflitto');
    await tester.pumpAndSettle();
    await tester.tap(trovato('m7'));
    await tester.pumpAndSettle();
    await tester.tap(find.byWidgetPredicate((w) => w is DropdownButtonFormField<String?> && w.decoration.labelText == 'Chi dichiara'));
    await tester.pumpAndSettle();
    expect(find.text('RUP e DEC – Ing. Anna Prova'), findsOneWidget);
    await tester.tap(find.text('CSE – Ugo Esempio').last);
    await tester.pumpAndSettle();
    expect((await crea(tester, richieste))['dichiarante'], 'CSE');
  });

  testWidgets('cambiando il testo la scelta e la fase portata decadono', (tester) async {
    await apri(tester);
    await tester.enterText(cerca, 'sottomissione');
    await tester.pumpAndSettle();
    await tester.tap(trovato('m3'));
    await tester.pumpAndSettle();
    await tester.pump(const Duration(milliseconds: 400));
    await tester.pumpAndSettle();
    expect(find.text('/c/f52'), findsOneWidget); // la prima delle sue fasi
    await tester.enterText(cerca, 'atto');
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('togli-fase')), findsNothing);
    await tester.tapAt(const Offset(5, 5)); // chiude l'elenco
    await tester.pumpAndSettle();
  });

  testWidgets('con una fase: casella a discesa con i soli modelli della fase', (tester) async {
    final richieste = await apri(tester);
    await scegliFase(tester, '23 Aggiudicazione');
    expect(cerca, findsNothing);
    await tester.tap(find.byWidgetPredicate((w) => w is DropdownButtonFormField<String> && w.decoration.labelText == 'Modello'));
    await tester.pumpAndSettle();
    expect(find.text('Determina di affidamento diretto'), findsWidgets);
    expect(find.text('Verbale di consegna dei lavori'), findsNothing);
    expect(find.text('Contratto applicativo'), findsNothing); // altro tipo di contratto
    await tester.tap(find.text('Determina di affidamento diretto').last);
    await tester.pumpAndSettle();
    expect((await crea(tester, richieste))['fase_id'], 'f23');
  });

  testWidgets('la fase portata si cambia senza perdere il modello; tolta, si torna a cercare', (tester) async {
    final richieste = await apri(tester);
    await tester.enterText(cerca, 'verbale');
    await tester.pumpAndSettle();
    await tester.tap(trovato('m2'));
    await tester.pumpAndSettle();
    await scegliFase(tester, '01 Istruttoria');
    expect(find.text('Questo modello di norma si usa in un\'altra fase'), findsOneWidget);
    await tester.tap(find.byKey(const Key('togli-fase')));
    await tester.pumpAndSettle();
    expect(tester.widget<TextField>(cerca).controller!.text, isEmpty);
    await tester.tap(find.widgetWithText(FilledButton, 'Crea'));
    await tester.pumpAndSettle();
    expect(find.text('Scegli il modello'), findsOneWidget);
    expect(richieste.where((r) => r.method == 'POST'), isEmpty);
  });

  testWidgets('atto libero: la sottocartella segue la fase del modello, non quella scritta a mano', (tester) async {
    await apri(tester, contratto: null);
    await tester.tap(find.text('Atto libero'));
    await tester.pumpAndSettle();
    Future<void> scegli(String parola, String id) async {
      await tester.enterText(cerca, parola);
      await tester.pumpAndSettle();
      await tester.tap(trovato(id));
      await tester.pumpAndSettle();
    }

    final sotto = find.widgetWithText(TextField, 'Sottocartella');
    String testo() => tester.widget<TextField>(sotto).controller!.text;
    await scegli('verbale', 'm2');
    expect(testo(), '47_Consegna');
    await scegli('sottomissione', 'm3');
    expect(testo(), '52_Sospensioni');
    await tester.enterText(sotto, '2026/Varie');
    await scegli('verbale', 'm2');
    expect(testo(), '2026/Varie');
  });

  testWidgets('il codice dei contratti si legge intero; la finestra sta anche sul telefono', (tester) async {
    await apri(tester);
    final p = tester.renderObject(find.descendant(of: find.text(codice).first, matching: find.byType(RichText)));
    expect((p as dynamic).didExceedMaxLines, isFalse);
    expect(tester.getSize(find.text(codice).first).height, lessThan(30)); // una riga
    await tester.tap(find.text('Annulla'));
    await tester.pumpAndSettle();
    await apri(tester, schermo: const Size(390, 844));
    expect(tester.takeException(), isNull);
  });
}
