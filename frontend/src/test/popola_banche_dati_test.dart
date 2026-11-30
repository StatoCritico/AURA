import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/archivi/popola_banche_dati.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

final _regioni = [
  {
    'regione': 'Emilia-Romagna',
    'codice': '08',
    'province': [
      {'sigla': 'FC', 'nome': 'Forlì-Cesena', 'comuni': 30},
      {'sigla': 'RA', 'nome': 'Ravenna', 'comuni': 18},
      {'sigla': 'RN', 'nome': 'Rimini', 'comuni': 27},
    ],
  },
  {
    'regione': 'Marche',
    'codice': '11',
    'province': [
      {'sigla': 'PU', 'nome': 'Pesaro e Urbino', 'comuni': 50},
    ],
  },
];

Finder _in(String chiave, String testo) => find.descendant(of: find.byKey(Key(chiave)), matching: find.textContaining(testo));

/// Archivi → Popola da banche dati → Comuni: doppio elenco delle province con le frecce (una
/// regione sposta tutte le sue province, ← le riporta a sinistra), anteprima e importazione.
void main() {
  testWidgets('doppio elenco: regione, frecce → e ←', (tester) async {
    tester.view.physicalSize = const Size(1400, 1000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    var selezionate = <String>[];
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(
        body: StatefulBuilder(
          builder: (context, setState) => DoppioElencoProvince(
            regioni: _regioni,
            selezionate: selezionate,
            onCambia: (s) => setState(() => selezionate = s),
          ),
        ),
      ),
    ));
    final avanti = find.byTooltip('Sposta le province spuntate in «Province selezionate»');
    final indietro = find.byTooltip('Togli le province spuntate da «Province selezionate»');
    expect(tester.widget<IconButton>(find.widgetWithIcon(IconButton, Icons.arrow_forward)).onPressed, isNull);

    // all'inizio le regioni sono compresse: le province non si vedono
    expect(_in('province_disponibili', 'Ravenna (RA)'), findsNothing);
    // la regione spunta tutte le sue province; → le sposta a destra
    await tester.tap(find.text('Emilia-Romagna (3)'));
    await tester.pump();
    await tester.tap(avanti);
    await tester.pumpAndSettle();
    expect(selezionate, ['FC', 'RA', 'RN']);
    expect(_in('province_selezionate', 'Ravenna (RA)'), findsOneWidget);
    expect(_in('province_disponibili', 'Ravenna (RA)'), findsNothing);
    expect(find.textContaining('Emilia-Romagna'), findsNothing); // tutte spostate
    expect(find.text('Province selezionate (3)'), findsOneWidget);

    // una provincia singola dell'altra regione (prima si espande la regione)
    await tester.tap(find.byTooltip('Espandi le province'));
    await tester.pump();
    await tester.tap(_in('province_disponibili', 'Pesaro e Urbino'));
    await tester.pump();
    await tester.tap(avanti);
    await tester.pumpAndSettle();
    expect(selezionate, ['FC', 'PU', 'RA', 'RN']); // in ordine di nome

    // ← riporta a sinistra quella spuntata a destra
    await tester.tap(_in('province_selezionate', 'Rimini (RN)'));
    await tester.pump();
    await tester.tap(indietro);
    await tester.pumpAndSettle();
    expect(selezionate, ['FC', 'PU', 'RA']);
    expect(find.text('Emilia-Romagna (1)'), findsOneWidget);
    await tester.tap(find.byTooltip('Espandi le province').first);
    await tester.pump();
    expect(_in('province_disponibili', 'Rimini (RN)'), findsOneWidget);
  });

  testWidgets('comuni: province scelte, anteprima con ambito e importazione', (tester) async {
    tester.view.physicalSize = const Size(1400, 2400);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final inviati = <Map<String, dynamic>>[];
    final anteprima = {
      'messaggio': 'Comuni: 1 nuovi, 1 già presenti ma diversi, 1 già presenti uguali (su 3)',
      'nuovi': [
        {'chiave': '039001', 'descrizione': 'Alfonsine (RA)', 'valori': {'denominazione': 'Alfonsine', 'provincia': 'RA'}},
      ],
      'diversi': [
        {'chiave': '039010', 'descrizione': 'Faenza (RA)', 'presente': 'Faenza (RA)', 'id': 20,
         'differenze': {'denominazione': ['Faenza', 'Faenza (RA)']}},
      ],
      'uguali': [
        {'chiave': '039014', 'descrizione': 'Ravenna (RA)', 'presente': 'Ravenna (RA)'},
      ],
      'ambiti': [
        {'id': 1, 'numero': 1, 'nome': 'Ravenna'},
        {'id': 2, 'numero': 2, 'nome': 'Faenza'},
      ],
      'ambito_provincia': {'RA': 1},
    };
    final client = MockClient((r) async {
      Object corpo;
      if (r.url.path == '/api/v1/archivi/popola') {
        corpo = {
          'tipologie': {
            'COMUNI': {'righe': 7894, 'scaricato_il': '2026-11-30T10:00:00', 'fonte': 'istat', 'ultimo_scaricamento': null},
          },
          'predefiniti': {'url_istat': 'https://www.istat.it/storage/codici-unita-amministrative/Elenco-comuni-italiani.xlsx'},
          'attribuzioni': {'COMUNI': 'Fonte: ISTAT'},
          'zornade': {},
        };
      } else if (r.url.path == '/api/v1/archivi/popola/comuni/province') {
        corpo = {'regioni': _regioni};
      } else if (r.url.path == '/api/v1/archivi/popola/comuni') {
        final d = jsonDecode(r.body) as Map<String, dynamic>;
        inviati.add(d);
        corpo = d['conferma'] == true
            ? {...anteprima, 'nuovi': [], 'messaggio': '1 importati, 0 aggiornati.', 'inseriti': 1}
            : anteprima;
      } else {
        corpo = {};
      }
      return http.Response(jsonEncode(corpo), 200, headers: {'content-type': 'application/json'});
    });
    await tester.pumpWidget(Provider<ApiClient>.value(
      value: ApiClient('http://prova', client: client),
      child: const MaterialApp(home: Scaffold(body: ComuniDaIstatPanel())),
    ));
    await tester.pumpAndSettle();
    expect(find.textContaining('7894 righe scaricate'), findsOneWidget);
    final bottoneAnteprima = find.widgetWithText(OutlinedButton, 'Anteprima');
    expect(tester.widget<OutlinedButton>(bottoneAnteprima).onPressed, isNull); // nessuna provincia

    await tester.tap(find.byTooltip('Espandi le province').first);
    await tester.pump();
    await tester.tap(_in('province_disponibili', 'Ravenna (RA)'));
    await tester.pump();
    await tester.tap(find.byTooltip('Sposta le province spuntate in «Province selezionate»'));
    await tester.pumpAndSettle();
    await tester.tap(bottoneAnteprima);
    await tester.pumpAndSettle();
    expect(inviati.last['province'], ['RA']);
    expect(find.text('Alfonsine (RA)'), findsOneWidget);
    expect(find.textContaining('denominazione: Faenza → Faenza (RA)'), findsOneWidget);
    expect(find.text('1 – Ravenna'), findsOneWidget); // ambito proposto per RA
    // nuovi già spuntati, diversi no: Importa (1)
    await tester.tap(find.widgetWithText(FilledButton, 'Importa (1)'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Conferma').last);
    await tester.pumpAndSettle();
    final ultimo = inviati.last;
    expect(ultimo['conferma'], true);
    expect(ultimo['nuovi'], ['039001']);
    expect(ultimo['aggiorna'], <String>[]);
    expect(ultimo['ambiti'], {'RA': 1});
  });
}
