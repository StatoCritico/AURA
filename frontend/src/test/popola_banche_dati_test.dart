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
  testWidgets('posizioni ANNCSU: spunte predefinite, filtro per tipo, sedi con posizione e importazione', (tester) async {
    tester.view.physicalSize = const Size(1800, 2400);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final inviati = <Map<String, dynamic>>[];
    final scaricamenti = <Map<String, dynamic>>[];
    Map<String, dynamic> voce(String chiave, String codice, String tipo,
            {bool presel = false, double? lat, double? lon, String? via, bool haPosizione = false, int? distanza,
            int? differenza, String? avviso}) =>
        {
          'chiave': chiave, 'sede_id': int.parse(chiave), 'codice': codice, 'denominazione': 'Sede $codice',
          'indirizzo': 'Via di $codice, 1', 'comune': 'Ravenna', 'tipo': tipo, 'via': via,
          'anncsu': lat == null ? null : 'VIA DI $codice 1', 'lat': lat, 'lon': lon, 'lat_attuale': haPosizione ? 44.4 : null,
          'lon_attuale': haPosizione ? 12.1 : null, 'ha_posizione': haPosizione, 'distanza_m': distanza,
          'differenza': differenza, 'nota': tipo == 'NON_TROVATA' ? 'via non trovata nel comune' : null, 'avviso': avviso,
          'preselezionata': presel,
        };
    final base = [
      voce('8', '1RAU', 'ESATTO', presel: true, lat: 44.414364, lon: 12.192637, via: 'esatta'),
      voce('100', '4CCE', 'ESATTO', presel: true, lat: 44.1557, lon: 12.26311, via: 'parziale'),
      voce('50', '2FBR', 'VICINO', lat: 44.22069, lon: 11.76518, via: 'esatta', differenza: -2),
      voce('70', '1XXX', 'NON_TROVATA'),
    ];
    final conPosizione = voce('9', '1RAV', 'ESATTO', lat: 44.410063, lon: 12.190553, via: 'esatta', haPosizione: true, distanza: 515);
    final client = MockClient((r) async {
      Object corpo;
      if (r.url.path == '/api/v1/archivi/popola') {
        corpo = {
          'tipologie': {
            'POSIZIONI': {'righe': 5, 'scaricato_il': '2026-12-01T10:00:00', 'fonte': 'ANNCSU', 'ultimo_scaricamento': null},
          },
          'predefiniti': {
            'url_anncsu': 'https://anncsu.open.agenziaentrate.gov.it/age-inspire/opendata/anncsu/getds.php?INDIR_{regione}',
            'regione_anncsu': 'EMIL',
            'regioni_anncsu': [
              {'codice': 'EMIL', 'nome': 'Emilia-Romagna'},
              {'codice': 'MARC', 'nome': 'Marche'},
            ],
            'province_anncsu': ['FC', 'RA', 'RN'],
            'sistema_anncsu': 'ETRF2000',
          },
          'attribuzioni': {'POSIZIONI': 'Fonte: ANNCSU, CC BY 4.0'},
          'zornade': {},
        };
      } else if (r.url.path == '/api/v1/archivi/popola/riferimenti') {
        corpo = {
          'comuni': [
            {'id': 51, 'denominazione': 'Ravenna', 'provincia': 'RA'},
            {'id': 15, 'denominazione': 'Cesena', 'provincia': 'FC'},
            {'id': 53, 'denominazione': 'Rimini', 'provincia': 'RN'},
            {'id': 70, 'denominazione': 'Pesaro', 'provincia': 'PU'},
          ],
          'sedi': [],
          'ambiti': [],
        };
      } else if (r.url.path == '/api/v1/archivi/popola/posizioni/scarica') {
        scaricamenti.add(jsonDecode(r.body) as Map<String, dynamic>);
        corpo = {'id': 'x', 'stato': 'IN_CODA'};
      } else if (r.url.path == '/api/v1/archivi/popola/posizioni') {
        final d = jsonDecode(r.body) as Map<String, dynamic>;
        inviati.add(d);
        final voci = [...base, if (d['anche_con_posizione'] == true) conPosizione];
        corpo = {
          'voci': d['conferma'] == true ? [base[3]] : voci,
          'conteggi': {'ESATTO': d['anche_con_posizione'] == true ? 3 : 2, 'VICINO': 1, 'VIA': 0, 'NON_TROVATA': 1},
          'messaggio': d['conferma'] == true ? 'Posizione scritta per 2 sedi.' : '4 sedi: 2 con il civico esatto',
        };
      } else {
        corpo = {};
      }
      return http.Response(jsonEncode(corpo), 200, headers: {'content-type': 'application/json'});
    });
    await tester.pumpWidget(Provider<ApiClient>.value(
      value: ApiClient('http://prova', client: client),
      child: const MaterialApp(home: Scaffold(body: PosizioniAnncsuPanel())),
    ));
    await tester.pumpAndSettle();
    // province predefinite spuntate (RA, FC, RN), PU disponibile ma non spuntata
    expect(tester.widget<FilterChip>(find.widgetWithText(FilterChip, 'RA')).selected, isTrue);
    expect(tester.widget<FilterChip>(find.widgetWithText(FilterChip, 'PU')).selected, isFalse);
    expect(find.textContaining('getds.php?INDIR_{regione}'), findsOneWidget);
    await tester.tap(find.widgetWithText(FilterChip, 'RN'));
    await tester.pump();
    await tester.tap(find.text('Scarica e abbina'));
    await tester.pumpAndSettle();
    expect(scaricamenti.single['province'], ['FC', 'RA']);
    expect(scaricamenti.single['regione'], 'EMIL');

    await tester.tap(find.widgetWithText(OutlinedButton, 'Anteprima'));
    await tester.pumpAndSettle();
    expect(inviati.last['anche_con_posizione'], false);
    expect(find.text('1RAU\nSede 1RAU'), findsOneWidget);
    expect(find.text('Civico vicino · differenza -2'), findsOneWidget);
    expect(find.text('44.414364, 12.192637'), findsOneWidget);
    // spuntate all'inizio solo le preselezionate (civico esatto, senza posizione): Importa (2)
    expect(find.widgetWithText(FilledButton, 'Importa (2)'), findsOneWidget);
    Checkbox casella(String codice) => tester.widget<Checkbox>(find.byWidgetPredicate(
        (w) => w is Checkbox && w.semanticLabel == 'Scrivi la posizione di $codice'));
    expect(casella('2FBR').value, isFalse);
    expect(casella('1XXX').onChanged, isNull); // non trovata: niente da scrivere

    // filtro per tipo
    await tester.tap(find.widgetWithText(ChoiceChip, 'Civico vicino (1)'));
    await tester.pump();
    expect(find.text('1RAU\nSede 1RAU'), findsNothing);
    expect(find.text('2FBR\nSede 2FBR'), findsOneWidget);
    await tester.tap(find.text('Spunta tutte quelle mostrate'));
    await tester.pump();
    expect(find.widgetWithText(FilledButton, 'Importa (3)'), findsOneWidget);
    await tester.tap(find.widgetWithText(ChoiceChip, 'Tutte (4)'));
    await tester.pump();

    // anche le sedi con posizione: si vede la distanza, non spuntata
    await tester.tap(find.text('Proponi anche per le sedi che hanno già una posizione'));
    await tester.pumpAndSettle();
    expect(inviati.last['anche_con_posizione'], true);
    expect(find.text('515 m'), findsOneWidget);
    expect(find.text('44.400000, 12.100000'), findsOneWidget);
    expect(casella('1RAV').value, isFalse);
    expect(find.widgetWithText(FilledButton, 'Importa (2)'), findsOneWidget); // spunte di nuovo predefinite
    await tester.tap(find.byWidgetPredicate((w) => w is Checkbox && w.semanticLabel == 'Scrivi la posizione di 1RAV'));
    await tester.pump();

    await tester.tap(find.widgetWithText(FilledButton, 'Importa (3)'));
    await tester.pumpAndSettle();
    expect(find.textContaining('1 hanno già una posizione'), findsOneWidget);
    await tester.tap(find.text('Conferma').last);
    await tester.pumpAndSettle();
    final ultimo = inviati.last;
    expect(ultimo['conferma'], true);
    expect(ultimo['anche_con_posizione'], true);
    expect((ultimo['aggiorna'] as List).toSet(), {'8', '100', '9'});
    expect(find.widgetWithText(FilledButton, 'Importa (0)'), findsOneWidget);
  });
}
