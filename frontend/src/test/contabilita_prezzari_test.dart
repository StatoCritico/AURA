import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/contabilita/comune.dart';
import 'package:atti_pa/ui/contabilita/prezzari.dart';
import 'package:atti_pa/ui/permessi.dart';
import 'package:atti_pa/util/scelta_file.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

const _b = '/api/v1/contabilita/prezzari';

Map<String, dynamic> _p(String id, String nome, {String tipo = 'regionale', int? anno, int? contratto, String stato = 'vigente'}) => {
      'id': id, 'nome': nome, 'tipo': tipo, 'anno': anno, 'territorio': null, 'contratto_id': contratto, 'contratto': contratto == null ? null : 'AA126',
      'fonte': 'Delibera di prova', 'nome_file': 'p.xml', 'numero_voci': 23170, 'modificabile': tipo != 'regionale', 'valido_dal': null, 'valido_al': null,
      'validita': {'stato': stato, 'messaggio': stato == 'scaduto' ? 'Edizione scaduta il 31/12/2025' : 'Valido fino al 31/12/2026'}, //
    };

Map<String, dynamic> _v(int id, {bool analisi = false}) => {
      'id': id, 'prezzario_id': 'a', 'prezzario': 'Prezzario 2026', 'codice': 'A01.001.00$id.a', 'um': 'm³', 'prezzo': '5.47000', 'manodopera': '35.00000',
      'descrizione': 'Scavo di sbancamento effettuato con mezzi meccanici anche in presenza d\'acqua, compreso il carico sugli automezzi:\nin roccia $id',
      'descrizione_ridotta': 'in roccia $id', 'capitolo': 'A01 - MOVIMENTI DI TERRA > A01.001 - SCAVI DI SBANCAMENTO', 'ha_analisi': analisi, //
    };

Map<String, dynamic> _fonte(String sigla, String territorio, {bool attiva = false, List<Map<String, dynamic>> edizioni = const []}) => {
      'sigla': sigla, 'territorio': territorio, 'pagina': 'https://www.example.org/$sigla', 'controllabile': true, 'automatica': true, 'provata': true, 'motivo': null,
      'condizioni': 'CC BY 3.0', 'condizioni_url': null, 'cadenza': 'annuale, a fine dicembre, con possibili correzioni in corso d\'anno', 'attiva': attiva, 'importa': true,
      'variante': null, 'varianti': <String>[], 'in_corso': false, 'ultimo_controllo': attiva ? '2026-12-23T05:03:00' : null, 'esito': attiva ? 'invariata' : null,
      'messaggio': null, 'edizioni': edizioni, //
    };

final _anteprima = {
  'applicata': false, 'incerto': true, 'formato': 'Excel', 'voci': 2, 'proposta': {'nome': 'Prezzario 2027', 'anno': 2027},
  'avvisi': ['Incidenze scritte come frazioni (0,35): importate come percentuali (35%)'],
  'problemi': [{'tipo': 'senza_prezzo', 'codice': 'X.1', 'origine': 'riga 4', 'messaggio': 'prezzo mancante o non leggibile'}],
  'conteggi': {'senza_prezzo': 1}, 'scala': 'frazione', 'fogli': [{'nome': 'Elenco', 'righe': 3, 'scelto': true}, {'nome': 'Note', 'righe': 3, 'scelto': false}],
  'colonne': [
    {'titolo': 'Codice', 'esempi': ['A.1', 'A.2'], 'campo': 'codice', 'righe': 2},
    {'titolo': 'Un titolo di colonna molto lungo che non deve uscire dai bordi', 'esempi': ['testo'], 'campo': 'descrizione', 'righe': 2},
    {'titolo': 'Netto', 'esempi': ['3'], 'campo': 'prezzo', 'righe': 2},
  ],
  'esempio': [{'codice': 'A.1', 'descrizione': 'Voce', 'um': 'm', 'prezzo': '3', 'manodopera': '35', 'capitolo': 'Opere'}], 'righe_saltate': 0, //
};

final _esame = {
  'file': 'c.xpwe', 'prezzario': _p('a', 'Prezzario 2026'),
  'riepilogo': {
    'conteggi': {'uguale': 1, 'prezzo_diverso': 1, 'assente': 1, 'senza_prezzo': 0, 'um_diversa': 1, 'descrizione_diversa': 0}, 'voci': 3, 'oggetto': 'Lavori di prova',
    'totale': '800.00', 'totale_aggiornato': '850.00', 'differenza': '50.00', 'importo_assenti': '100.00', 'avvisi': [], //
  },
  'righe': [
    {'id': 1, 'codice': 'A.1', 'descrizione': 'Scavo', 'um': 'mc', 'prezzo': '5', 'usata': true, 'quantita': '100', 'importo': '500.00', 'importo_nuovo': '550.00', 'differenza': '50.00',
      'stato': 'prezzo_diverso', 'um_diversa': false, 'descrizione_diversa': false, 'analisi': false, 'prezzario': {'id': 1, 'codice': 'A.1', 'descrizione': 'Scavo', 'um': 'm³', 'prezzo': '5.5'}},
    {'id': 2, 'codice': 'A.2', 'descrizione': 'Tubo', 'um': 'm', 'prezzo': '20', 'usata': true, 'quantita': '10', 'importo': '200.00', 'importo_nuovo': null, 'differenza': null,
      'stato': 'prezzo_diverso', 'um_diversa': true, 'descrizione_diversa': false, 'analisi': false, 'prezzario': {'id': 2, 'codice': 'A.2', 'descrizione': 'Tubo', 'um': 'cad', 'prezzo': '21'}},
    {'id': 3, 'codice': 'NP.1', 'descrizione': 'Voce speciale', 'um': 'cad', 'prezzo': '50', 'usata': true, 'quantita': '2', 'importo': '100.00', 'importo_nuovo': null, 'differenza': null,
      'stato': 'assente', 'um_diversa': false, 'descrizione_diversa': false, 'analisi': true, 'prezzario': null},
  ], //
};

Object? _rotte(String rotta, http.Request r) => switch (rotta) {
      'GET $_b' => {
          'prezzari': [_p('a', 'Prezzario 2026', anno: 2026), _p('b', 'Prezzario 2025', anno: 2025, stato: 'scaduto'), _p('n', 'Nuovi prezzi AA126', tipo: 'nuovi_prezzi', contratto: 7)],
          'tipi': {'regionale': 'Prezzario regionale', 'contratto': 'Elenco prezzi di contratto', 'nuovi_prezzi': 'Nuovi prezzi', 'altro': 'Altro elenco'},
          'campi': {'codice': 'Codice', 'descrizione': 'Descrizione', 'prezzo': 'Prezzo', 'um': 'Unità di misura'},
        },
      'GET $_b/a/capitoli' || 'GET $_b/b/capitoli' => {
          'capitoli': [{'percorso': 'A01', 'nome': 'A01 - MOVIMENTI DI TERRA', 'livello': 0, 'voci': 10}, {'percorso': 'A01 > X', 'nome': 'SCAVI', 'livello': 1, 'voci': 4}],
          'um': [{'um': 'm³', 'voci': 6}, {'um': 'cad', 'voci': 4}],
        },
      'GET $_b/voci' => {'totale': 60, 'voci': [_v(1), _v(2, analisi: true)]},
      'GET $_b/voci/1' || 'GET $_b/voci/2' => {
          ..._v(1), 'prezzario': _p('a', 'Prezzario 2026'), 'altri_prezzi': {'isole': '6.10'}, 'analisi': null, 'sicurezza': null, 'materiali': null, 'attrezzature': null,
          'altri': [{'id': 9, 'codice': 'A01.001.001.a', 'prezzario': 'Prezzario 2025', 'anno': 2025, 'um': 'm³', 'prezzo': '5.36', 'variazione': '2.05', 'um_diversa': false, 'descrizione_diversa': true}],
        },
      'POST $_b/importa' => latin1.decode(r.bodyBytes).contains('name="conferma"')
          ? {..._anteprima, 'applicata': true, 'fatto': {'nuove': 2, 'modificate': 0, 'uguali': 0, 'tolte': 0}, 'prezzario': _p('z', 'Prezzario 2027')}
          : _anteprima,
      'GET $_b/confronto' => {
          'prima': _p('b', 'Prezzario 2025'), 'dopo': _p('a', 'Prezzario 2026'), 'media': '3.68', 'totale': 1,
          'conteggi': {'aumentato': 1, 'diminuito': 0, 'uguale': 0, 'nuova': 0, 'tolta': 0, 'um_diversa': 0, 'descrizione_diversa': 0},
          'capitoli': [{'capitolo': 'A01', 'voci': 1, 'media': '10.00'}, {'capitolo': 'B01', 'voci': 1, 'media': '-1.00'}],
          'righe': [{'stato': 'aumentato', 'variazione': '10.00', 'um_diversa': false, 'descrizione_diversa': false,
            'prima': {'id': 1, 'codice': 'A.1', 'um': 'm', 'prezzo': '5', 'descrizione': 'Scavo'}, 'dopo': {'id': 2, 'codice': 'A.1', 'um': 'm', 'prezzo': '5.5', 'descrizione': 'Scavo'}}],
        },
      'POST $_b/xpwe/esame' => _esame,
      'POST $_b/xpwe/aggiorna' || 'GET $_b/a/esporta' || 'POST $_b/voci/esporta' => http.Response.bytes([60, 63], 200),
      'GET $_b/fonti' => {
          'ora': 3, 'giorno': 7,
          'fonti': [
            _fonte('ER', 'Emilia-Romagna', attiva: true, edizioni: [
              {'id': 'e1', 'anno': 2026, 'variante': null, 'motivo': 'corretta', 'stato': 'importata', 'voci': 23170, 'messaggio': null, 'prezzario_id': 'a', 'trovata_il': '2026-12-23T05:03:00', 'file': ['p.xml']},
              {'id': 'e0', 'anno': 2026, 'variante': null, 'motivo': 'prima', 'stato': 'da_vedere', 'voci': 12, 'prezzario_id': null, 'trovata_il': '2026-12-20T05:03:00', 'file': ['p.xml'],
                'messaggio': 'Il file dà solo 12 voci: scarica il file e importalo da «Elenco», controllando l\'anteprima'},
            ]),
            {..._fonte('TOS', 'Toscana', attiva: true), 'esito': 'scegli', 'messaggio': 'Il prezzario ha un file per zona: scegli la tua', 'varianti': ['firenze', 'massa-carrara']},
            _fonte('PIE', 'Piemonte'),
            {..._fonte('LIG', 'Liguria'), 'controllabile': false, 'automatica': false, 'motivo': 'Il sito esclude i programmi dalla cartella dei file'},
          ],
        },
      'PUT $_b/fonti/PIE' || 'PUT $_b/fonti/TOS' || 'POST $_b/fonti/ER/controlla' || 'POST $_b/fonti/edizioni/e0/importa' => {},
      'GET $_b/file-computi' => {'file': [{'id': 'f1', 'nome_file': 'c.xpwe', 'titolo': 'Computo', 'tipo': 'computo', 'totale': '800.00'}]},
      'GET $_b/analisi/parametri' => {
          'spese_percento': null, 'utile_percento': '10', 'spese_minime': '13', 'spese_massime': '17', 'fonte': 'Allegato I.14, art. 5',
          'tipi': {'manodopera': 'Manodopera', 'materiali': 'Materiali', 'noli': 'Noli e attrezzature', 'trasporti': 'Trasporti'},
        },
      'POST $_b/analisi/calcola' => jsonDecode(r.body)['spese_percento'] == null
          ? http.Response(jsonEncode({'detail': 'Indica la percentuale delle spese generali'}), 422, headers: {'content-type': 'application/json; charset=utf-8'})
          : {
              'costo': '19.45', 'spese': '3.112', 'spese_percento': '16', 'utile': '2.2562', 'utile_percento': '10', 'arrotondamento': '0.0018', 'prezzo': '24.82',
              'manodopera': '78.364', 'manodopera_su_costo': '100', 'avvisi': [], //
            },
      'POST $_b/analisi' => http.Response(jsonEncode(_v(5)), 201, headers: {'content-type': 'application/json; charset=utf-8'}),
      _ => null,
    };

Future<(List<http.Request>, List<String>)> _apri(WidgetTester tester, {Size misura = const Size(1280, 1600), Map<String, dynamic>? contratto}) async {
  tester.view.physicalSize = misura;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final richieste = <http.Request>[], scaricati = <String>[];
  final client = MockClient((r) async {
    richieste.add(r);
    final x = _rotte('${r.method} ${r.url.path}', r);
    if (x is http.Response) return x;
    return http.Response(jsonEncode(x ?? {}), x == null ? 404 : 200, headers: {'content-type': 'application/json; charset=utf-8'});
  });
  await tester.pumpWidget(MultiProvider(
    providers: [
      Provider<ApiClient>.value(value: ApiClient('http://prova', client: client)),
      ChangeNotifierProvider(create: (_) => ContrattoScelto()..scegli(contratto)),
    ],
    child: MaterialApp(
      home: Scaffold(body: PrezzariPagina(scegli: (_) async => FileScelto('c.xpwe', Uint8List.fromList([1, 2])), scarica: (_, nome) => scaricati.add(nome))),
    ),
  ));
  await tester.pumpAndSettle();
  return (richieste, scaricati);
}

Future<void> _scheda(WidgetTester tester, int i) async {
  tester.widget<TabBarView>(find.byType(TabBarView).first).controller!.index = i;
  await tester.pumpAndSettle();
}

const _contratto = {'id': 7, 'codice': 'AA126', 'titolo': 'Accordo quadro di prova'};

void main() {
  setUp(PermessoScheda.azzera);

  testWidgets('Elenco: validità, XPWE per PriMus, importazione con le colonne corrette dall\'utente', (tester) async {
    final (richieste, scaricati) = await _apri(tester);
    expect(find.text('Edizione scaduta il 31/12/2025'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('xpwe-a')));
    await tester.pumpAndSettle();
    expect(scaricati, ['Prezzario_2026.xpwe']);
    expect(richieste.last.url.queryParameters, {'formato': 'xpwe'});

    await tester.tap(find.byKey(const ValueKey('importa-prezzario')));
    await tester.pumpAndSettle();
    expect(find.text('Excel: 2 voci lette'), findsOneWidget);
    expect(find.textContaining('voci senza prezzo: 1'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('colonna-Netto-prezzo')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Non importare').last);
    await tester.pumpAndSettle();
    expect(utf8.decode(richieste.last.bodyBytes, allowMalformed: true), contains('"Netto":null'));
    expect(tester.widget<FilledButton>(find.byKey(const ValueKey('conferma-prezzario'))).onPressed, isNull); // lettura incerta: prima la conferma
    await tester.tap(find.byKey(const ValueKey('controllato')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('conferma-prezzario')));
    await tester.pumpAndSettle();
    final conferma = richieste.lastWhere((r) => r.url.path == '$_b/importa');
    expect(utf8.decode(conferma.bodyBytes, allowMalformed: true), allOf(contains('"nome":"Prezzario 2027"'), contains('"anno":2027'), contains('"controllato":true')));
    expect(find.text('Importa «c.xpwe»'), findsNothing);
  });

  testWidgets('Aggiornamenti: fonti accese, edizioni trovate, zona, controllo a richiesta', (tester) async {
    final (richieste, _) = await _apri(tester, misura: const Size(1280, 2600));
    await _scheda(tester, 2);
    expect(find.text('Edizione 2026, file corretto · fra i prezzari · 23.170 voci'), findsOneWidget);
    expect(find.textContaining('nessuna novità'), findsOneWidget);
    expect(find.byKey(const ValueKey('attiva-LIG')), findsNothing);

    Map<String, dynamic> ultimo(String metodo) => jsonDecode(richieste.lastWhere((r) => r.method == metodo).body) as Map<String, dynamic>;
    await tester.tap(find.byKey(const ValueKey('attiva-PIE')));
    await tester.pumpAndSettle();
    expect(ultimo('PUT'), {'attiva': true, 'importa': true, 'variante': null});
    await tester.tap(find.byKey(const ValueKey('zona-TOS-null')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Massa Carrara').last);
    await tester.pumpAndSettle();
    expect(ultimo('PUT')['variante'], 'massa-carrara');
    await tester.tap(find.byKey(const ValueKey('controlla-ER')));
    await tester.pumpAndSettle();
    expect(richieste.any((r) => r.url.path.endsWith('/fonti/ER/controlla')), isTrue);
    await tester.tap(find.byKey(const ValueKey('importa-e0')));
    await tester.pumpAndSettle();
    expect(richieste.any((r) => r.url.path.endsWith('/edizioni/e0/importa')), isTrue);
    await tester.tap(find.widgetWithText(TextButton, 'Cerca voci').first);
    await tester.pumpAndSettle();
    expect(find.text('60 voci'), findsOneWidget);
  });

  testWidgets('Cerca voci: filtri, scelta, scheda con le altre edizioni, copia ed esportazione', (tester) async {
    final (richieste, scaricati) = await _apri(tester);
    String? copiato;
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, (c) async {
      if (c.method == 'Clipboard.setData') copiato = (c.arguments as Map)['text'] as String;
      return null;
    });
    await _scheda(tester, 3);
    expect(find.text('60 voci'), findsOneWidget);
    await tester.enterText(find.byKey(const ValueKey('cerca-voci')), 'scavo roccia');
    await tester.pump(const Duration(milliseconds: 500));
    await tester.pumpAndSettle();
    expect(richieste.last.url.queryParameters, {'q': 'scavo roccia', 'prezzario': 'a', 'n': '50'});
    await tester.tap(find.byKey(const ValueKey('scegli-1')));
    await tester.pumpAndSettle();
    expect(find.text('1 voce scelta'), findsOneWidget);
    await tester.tap(find.text('A01.001.001.a'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Prezzario 2025 (2025): 5,36 €/m³'), findsOneWidget);
    expect(find.textContaining('qui +2,05% rispetto a quel prezzo'), findsOneWidget);
    await tester.tap(find.text('Copia'));
    await tester.pumpAndSettle();
    expect(copiato, startsWith('A01.001.001.a\tScavo di sbancamento'));
    expect(copiato, endsWith('\tm³\t5,47\t35%'));
    await tester.tap(find.text('Chiudi'));
    await tester.pump(const Duration(seconds: 5)); // l'avviso della copia sparisce
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('esporta-scelte')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('XPWE per PriMus').last);
    await tester.pumpAndSettle();
    expect(scaricati, ['Voci_scelte.xpwe']);
    expect(jsonDecode(richieste.last.body)['ids'], [1]);
  });

  testWidgets('Verifica XPWE: scelta voce per voce; con unità di misura diversa il prezzo resta quello del file', (tester) async {
    final (richieste, scaricati) = await _apri(tester, contratto: _contratto);
    await _scheda(tester, 5);
    expect(find.text('Oppure un file di Computi e SAL'), findsOneWidget);
    await tester.tap(find.byType(DropdownButtonFormField<String?>).first);
    await tester.pumpAndSettle();
    await tester.tap(find.text('Prezzario 2026').last);
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('scegli-xpwe')));
    await tester.pumpAndSettle();
    expect(find.text('Con le scelte qui sotto: 850,00 €'), findsOneWidget);
    expect(find.text('XPWE aggiornato (1 prezzo)'), findsOneWidget);
    await tester.tap(find.text('File: 5,00'));
    await tester.tap(find.text('Prezzario: 21,00'));
    await tester.pumpAndSettle();
    expect(find.text('Con le scelte qui sotto: 800,00 €'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('xpwe-aggiornato')));
    await tester.pumpAndSettle();
    expect(scaricati, ['c_aggiornato.xpwe']);
    expect(utf8.decode(richieste.last.bodyBytes, allowMalformed: true), contains('"scelte":{"1":false,"2":true}'));
  });

  testWidgets('Nuovi prezzi: le spese generali si scelgono, il prezzo lo calcola l\'API', (tester) async {
    final (richieste, _) = await _apri(tester, contratto: _contratto);
    await _scheda(tester, 6);
    await tester.tap(find.byKey(const ValueKey('nuova-analisi')));
    await tester.pumpAndSettle();
    Future<void> scrivi(String etichetta, String testo, [int i = 0]) => tester.enterText(find.widgetWithText(TextField, etichetta).at(i), testo);
    await scrivi('Codice', 'NP.01');
    await scrivi('Unità di misura', 'm');
    await scrivi('Descrizione', 'Tubo posato');
    await scrivi('Descrizione', 'Operaio', 1);
    await scrivi('Quantità', '0,5');
    await scrivi('Prezzo', '1.038,90');
    await tester.pump(const Duration(seconds: 1));
    await tester.pumpAndSettle();
    expect(find.text('Indica la percentuale delle spese generali'), findsOneWidget);
    await scrivi('Spese generali %', '16');
    await tester.pump(const Duration(seconds: 1));
    await tester.pumpAndSettle();
    expect(find.text('24,82 €'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('salva-analisi')));
    await tester.pumpAndSettle();
    final corpo = jsonDecode(richieste.lastWhere((r) => r.url.path == '$_b/analisi').body) as Map;
    expect(corpo['righe'], [{'tipo': 'manodopera', 'codice': '', 'fonte': '', 'descrizione': 'Operaio', 'um': '', 'quantita': '0.5', 'prezzo': '1038.90'}]);
    expect((corpo['prezzario_id'], corpo['spese_percento'], corpo['utile_percento']), ('n', '16', '10'));
  });

  for (final larga in [360.0, 1280.0]) {
    testWidgets('Tutte le sezioni reggono la larghezza $larga', (tester) async {
      await _apri(tester, misura: Size(larga, 800), contratto: _contratto);
      await tester.tap(find.byKey(const ValueKey('importa-prezzario')));
      await tester.pumpAndSettle();
      await tester.drag(find.byType(SingleChildScrollView).last, const Offset(0, -900));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Annulla'));
      await tester.pumpAndSettle();
      await _scheda(tester, 2);
      await tester.drag(find.byType(ListView).last, const Offset(0, -900));
      await tester.pumpAndSettle();
      await _scheda(tester, 3);
      await tester.dragUntilVisible(find.byKey(const ValueKey('scegli-1')), find.byType(ListView).last, const Offset(0, -100));
      await tester.tap(find.byKey(const ValueKey('scegli-1')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('A01.001.001.a'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Chiudi'));
      await tester.pumpAndSettle();
      await _scheda(tester, 4);
      for (final (i, nome) in const [(0, 'Prezzario 2025'), (1, 'Prezzario 2026')]) {
        await tester.tap(find.byType(DropdownButtonFormField<String?>).at(i));
        await tester.pumpAndSettle();
        await tester.tap(find.text(nome).last);
        await tester.pumpAndSettle();
      }
      expect(find.textContaining('Variazione media +3,68%'), findsOneWidget);
      await _scheda(tester, 5);
      await tester.tap(find.byType(DropdownButtonFormField<String?>).first);
      await tester.pumpAndSettle();
      await tester.tap(find.text('Prezzario 2026').last);
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('scegli-xpwe')));
      await tester.pumpAndSettle();
      await tester.drag(find.byType(ListView).last, const Offset(0, -600));
      await tester.pumpAndSettle();
      await _scheda(tester, 6);
      await tester.tap(find.byKey(const ValueKey('nuova-analisi')));
      await tester.pumpAndSettle();
      await tester.drag(find.byType(SingleChildScrollView).last, const Offset(0, -900));
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('Con «Mostra» non si importa né si esporta', (tester) async {
    tester.view.physicalSize = const Size(1280, 1000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final richieste = <http.Request>[];
    final client = MockClient((r) async {
      richieste.add(r);
      return http.Response(jsonEncode(_rotte('${r.method} ${r.url.path}', r) ?? {}), 200, headers: {'content-type': 'application/json; charset=utf-8'});
    });
    await tester.pumpWidget(MultiProvider(
      providers: [Provider<ApiClient>.value(value: ApiClient('http://prova', client: client)), ChangeNotifierProvider(create: (_) => ContrattoScelto())],
      child: const MaterialApp(home: Scaffold(body: PermessoScheda(soloConsultazione: true, child: PrezzariPagina()))),
    ));
    await tester.pumpAndSettle();
    final prima = richieste.length;
    await tester.tap(find.byKey(const ValueKey('xpwe-a')), warnIfMissed: false);
    await tester.tap(find.byKey(const ValueKey('importa-prezzario')), warnIfMissed: false);
    await tester.pumpAndSettle();
    expect(richieste.length, prima);
  });
}
