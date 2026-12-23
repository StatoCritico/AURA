import 'dart:convert';
import 'dart:typed_data';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/energia/forniture.dart';
import 'package:atti_pa/ui/energia/moduli_adesione.dart';
import 'package:atti_pa/ui/patrimonio/navigazione.dart';
import 'package:atti_pa/ui/permessi.dart';
import 'package:atti_pa/util/scelta_file.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

http.Response _json(Object? corpo, [int stato = 200]) =>
    http.Response(jsonEncode(corpo), stato, headers: {'content-type': 'application/json; charset=utf-8'});

/// Server finto: le griglie rispondono vuote, il resto lo dà [rotte] («METODO percorso»).
Future<List<http.Request>> _apri(WidgetTester tester, Widget pagina, Object? Function(String rotta, http.Request r) rotte) async {
  tester.view.physicalSize = const Size(1500, 3200);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final richieste = <http.Request>[];
  final client = MockClient((r) async {
    richieste.add(r);
    final x = rotte('${r.method} ${r.url.path}', r);
    if (x is http.Response) return x;
    if (x != null) return _json(x);
    if (r.url.path.endsWith('/voci')) return _json({'voci': []});
    if (r.url.path.endsWith('/tabelle')) {
      Map<String, dynamic> t(String etichetta) => {
            'nocobase': true,
            'colonne': [
              {'campo': 'id', 'etichetta': 'ID', 'tipo': 'intero', 'sola_lettura': true},
              {'campo': 'codice', 'etichetta': etichetta, 'tipo': 'testo'},
            ],
          };
      return _json({
        for (final n in ['energia_contatori', 'energia_consumi', 'energia_convenzioni', 'energia_convenzioni_punti']) n: t('Codice $n'),
      });
    }
    return _json({'righe': [], 'totale': 0, 'pagina': 1, 'per_pagina': 200, 'etichette': {}});
  });
  await tester.pumpWidget(MultiProvider(
    providers: [
      Provider<ApiClient>.value(value: ApiClient('http://prova', client: client)),
      ChangeNotifierProvider(create: (_) => NavigatorePatrimonio()),
    ],
    child: MaterialApp(home: Scaffold(body: pagina)),
  ));
  await tester.pumpAndSettle();
  return richieste;
}

final _file = FileScelto('Modulo.xlsx', Uint8List.fromList([1, 2, 3]));

Map<String, dynamic> _colonna(String lettera, String nome, {String? campo, bool obbligatoria = true, Object? suggerito, List? opzioni}) => {
      'chiave': '|${nome.toLowerCase()}', 'colonna': lettera, 'intestazione': nome, 'sezione': '', 'campo': campo,
      'obbligatoria': obbligatoria, 'condizione': null, 'formula': false, 'sempre': false, 'suggerito': suggerito, 'opzioni': opzioni,
    };

void main() {
  setUp(PermessoScheda.azzera);

  testWidgets('Contatori: importazione dei consumi con anteprima, punti mancanti e conferma', (tester) async {
    var conferme = 0;
    await _apri(tester, ContatoriPagina(scegli: () async => _file), (rotta, r) {
      if (rotta != 'POST /api/v1/energia/forniture/consumi/importa') return null;
      final conferma = latin1.decode(r.bodyBytes).contains('name="conferma"\r\n\r\n1');
      if (conferma) conferme++;
      return {
        'applicata': conferma,
        'conteggi': {'nuove': 12, 'aggiornate': 0, 'invariate': 3, 'senza_contatore': 2},
        'anni': [{'vettore': 'Gas', 'anno': 2025, 'righe': 15}],
        'contatori_mancanti': [{'vettore': 'Gas', 'codice': '00000000000099', 'righe': 2}],
        'avvisi': ['Foglio acqua, anno 2023: 4 contratti senza dato'],
      };
    });
    expect(find.text('Importa da Excel o CSV'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('importa-consumi')));
    await tester.pumpAndSettle();
    expect(find.textContaining('12 nuovi · 0 da aggiornare · 3 invariati'), findsOneWidget);
    expect(find.text('Gas: 2025 (15)'), findsOneWidget);
    expect(find.text('00000000000099'), findsOneWidget);
    expect(conferme, 0);
    await tester.tap(find.byKey(const ValueKey('conferma-consumi')));
    await tester.pumpAndSettle();
    expect(conferme, 1);
    expect(find.text('Consumi importati'), findsOneWidget);
    await tester.tap(find.descendant(of: find.byType(AlertDialog), matching: find.text('Chiudi')));
    await tester.pumpAndSettle();
    expect(find.byType(AlertDialog), findsNothing);
  });

  testWidgets('Contatori con «Mostra»: importazioni ed esportazione disattivate', (tester) async {
    await _apri(tester, const PermessoScheda(soloConsultazione: true, child: ContatoriPagina()), (_, _) => null);
    for (final k in ['importa-energia', 'importa-consumi', 'agevolazioni']) {
      expect(tester.widget<OutlinedButton>(find.byKey(ValueKey(k)).last).onPressed == null ||
          find.ancestor(of: find.byKey(ValueKey(k)), matching: find.byType(IgnorePointer)).evaluate().isNotEmpty, isTrue, reason: k);
    }
  });

  testWidgets('Utenze: tre sottoschede', (tester) async {
    await _apri(tester, const UtenzePagina(), (_, _) => null);
    expect(find.text('Convenzioni'), findsWidgets);
    await tester.tap(find.text('Moduli di adesione').first);
    await tester.pumpAndSettle();
    expect(find.textContaining('Nessuna convenzione'), findsOneWidget);
    expect(find.textContaining('agevolazioni di IVA e accise non si compilano'), findsOneWidget);
  });

  testWidgets('Moduli: punti, caricamento, valori proposti, controllo e scarico', (tester) async {
    final aderenti = {1};
    Uint8List? scaricato;
    String? nome;
    final richieste = await _apri(
      tester,
      ModuliAdesione(scegli: () async => _file, scarica: (b, n) {
        scaricato = b;
        nome = n;
      }),
      (rotta, r) {
        switch (rotta) {
          case 'GET /api/v1/patrimonio/energia_convenzioni/voci':
            return {'voci': [{'id': 7, 'etichetta': 'Luce prova lotto 1'}]};
          case 'GET /api/v1/energia/forniture/convenzioni/7/punti':
            return {
              'contatori': [
                for (final i in [1, 2])
                  {
                    'id': i, 'codice': 'IT001E0000000$i', 'stato': 'attivo', 'sede': '1ABC – Sede', 'indirizzo': 'Via Prova $i',
                    'comune': 'Prova', 'consumo_annuo': i == 1 ? 12000.0 : null, 'ultimo_consumo': null, 'ultimo_anno': null,
                    'aderente': aderenti.contains(i), 'volume_stimato': null,
                  },
              ],
            };
          case 'PUT /api/v1/energia/forniture/convenzioni/7/punti':
            aderenti
              ..clear()
              ..addAll((jsonDecode(r.body)['contatori'] as List).cast<int>());
            return {'aggiunti': 1, 'tolti': 0, 'totale': aderenti.length};
          case 'POST /api/v1/energia/forniture/moduli/analizza':
            return {
              'foglio': 'Forniture', 'riga_intestazioni': 6, 'prima_riga': 7, 'tipo_codice': 'POD', 'capienza': 694, 'punti_presenti': 21,
              'colonne': [
                _colonna('A', 'POD', campo: 'codice'),
                _colonna('B', 'MERCATO', suggerito: 'LIBERO', opzioni: ['LIBERO', 'CONSIP']),
                _colonna('C', 'MISURATO ORARIO', opzioni: ['SI', 'NO']),
                _colonna('D', 'IBAN', obbligatoria: false),
                _colonna('E', 'Gennaio 2027', campo: 'mese:1'),
              ],
              'testata': [], 'anni_mesi': [2027], 'avvisi': ['Le colonne dei mesi sono del 2027'],
              'mappatura': {'valori': {}, 'campi': {}, 'ente': {'pec': 'ente@example.org'}, 'consumi': 'annuo'},
              'dati_ente': {'nome': 'Ente di prova'},
              'campi': [{'campo': 'codice', 'etichetta': 'Contatore: codice del punto'}],
              'campi_ente': [{'campo': 'nome', 'etichetta': 'Denominazione'}, {'campo': 'pec', 'etichetta': 'PEC'}],
            };
          case 'PUT /api/v1/energia/forniture/convenzioni/7/mappatura':
            return {'mappatura': jsonDecode(r.body)};
          case 'POST /api/v1/energia/forniture/moduli/compila':
            if (jsonDecode(r.body)['solo_controllo'] == true) {
              return {
                'punti': 2,
                'mancanti': [{'colonna': 'C', 'intestazione': 'MISURATO ORARIO', 'quanti': 2, 'punti': ['IT001E00000001']}],
                'avvisi': ['Tolti i 21 punti già presenti nel modulo caricato'], 'testata': [],
              };
            }
            return http.Response.bytes([9, 9], 200);
        }
        return null;
      },
    );
    await tester.tap(find.byKey(const ValueKey('convenzione')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Luce prova lotto 1').last);
    await tester.pumpAndSettle();
    expect(find.text('1. Punti di fornitura (1 scelti su 2)'), findsOneWidget);
    expect(find.textContaining('consumo stimato 12.000'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('punto-2')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('salva-punti')));
    await tester.pumpAndSettle();
    expect(aderenti, {1, 2});

    await tester.tap(find.byKey(const ValueKey('carica-modulo')));
    await tester.pumpAndSettle();
    expect(find.textContaining('posto per 694 punti, 21 già compilati'), findsOneWidget);
    // in vista solo la colonna obbligatoria senza dato e quella con un valore proposto
    expect(find.text('MERCATO *'), findsOneWidget);
    expect(find.text('MISURATO ORARIO *'), findsOneWidget);
    expect(find.text('IBAN'), findsNothing);
    await tester.tap(find.byKey(const ValueKey('tutte-colonne')));
    await tester.pumpAndSettle();
    expect(find.text('IBAN'), findsOneWidget);
    expect(find.text('consumo del mese 1'), findsOneWidget);

    // il file si scarica solo dopo aver visto quello che manca
    FilledButton scarica() => tester.widget<FilledButton>(find.byKey(const ValueKey('scarica-modulo')));
    expect(scarica().onPressed, isNull);
    expect(find.text('Ultimo anno completo diviso per 12'), findsOneWidget);
    await tester.tap(find.text('Mese per mese dell\'ultimo anno completo'));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('controlla')));
    await tester.pumpAndSettle();
    expect(find.textContaining('C «MISURATO ORARIO»: 2 punti (IT001E00000001…)'), findsOneWidget);
    expect(find.textContaining('Tolti i 21 punti'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('scarica-modulo')));
    await tester.pumpAndSettle();
    expect(scaricato, [9, 9]);
    expect(nome, 'Modulo_compilato.xlsx');
    final inviata = jsonDecode(richieste.last.body)['mappatura'];
    expect(inviata['valori'], {'|mercato': 'LIBERO'});
    expect(inviata['consumi'], 'mensili');
    expect(inviata['ente'], {'pec': 'ente@example.org'});

    // cambiare un valore chiede un nuovo controllo
    await tester.enterText(find.byKey(const ValueKey('valore-|iban')), 'X');
    await tester.pumpAndSettle();
    expect(scarica().onPressed, isNull);
  });

  testWidgets('Moduli: filtro sulla classe di tensione del lotto', (tester) async {
    Map<String, Object?> c(int id, int? volt, String? classe, {bool aderente = false}) => {
          'id': id, 'codice': 'IT001E0000000$id', 'stato': 'attivo', 'comune': 'Prova', 'tensione_v': volt,
          'classe_tensione': classe, 'aderente': aderente, 'consumo_annuo': 100.0, 'ultimo_consumo': 200.0, 'ultimo_anno': 2025,
        }; // fmt: skip
    await _apri(tester, const ModuliAdesione(), (rotta, r) => switch (rotta) {
          'GET /api/v1/patrimonio/energia_convenzioni/voci' => {'voci': [{'id': 7, 'etichetta': 'Luce lotto 2'}]},
          'GET /api/v1/energia/forniture/convenzioni/7/punti' => {
              'convenzione': {'classe_tensione': 'BT'},
              'contatori': [c(1, 380, 'BT'), c(2, 15000, 'MT'), c(3, null, null), c(4, 15000, 'MT', aderente: true)],
            },
          _ => null,
        });
    await tester.tap(find.byKey(const ValueKey('convenzione')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Luce lotto 2').last);
    await tester.pumpAndSettle();
    bool visto(int i) => find.byKey(ValueKey('punto-$i')).evaluate().isNotEmpty;
    expect([for (final i in [1, 2, 3, 4]) visto(i)], [true, false, false, true]); // il già scelto resta in vista
    expect(find.text('1 punti scelti non sono in BT, la classe di tensione del lotto.'), findsOneWidget);
    expect(find.textContaining('15000 V (MT) · NON del lotto BT'), findsOneWidget);
    expect(find.textContaining('2025: 200 · consumo stimato 100'), findsWidgets);
    await tester.tap(find.byKey(const ValueKey('solo-classe')));
    await tester.pumpAndSettle();
    expect([for (final i in [1, 2, 3, 4]) visto(i)], [true, true, true, true]);
    expect(find.textContaining('tensione da indicare'), findsOneWidget);
  });

  test('numeroIt', () {
    expect([numeroIt(1234567.5), numeroIt(12000.0), numeroIt(7), numeroIt('x')], ['1.234.567,5', '12.000', '7', 'x']);
  });
}
