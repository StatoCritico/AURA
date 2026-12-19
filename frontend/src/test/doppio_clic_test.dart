import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/contratti/contratti_page.dart';
import 'package:atti_pa/ui/patrimonio/patrimonio_page.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';
import 'package:trina_grid/trina_grid.dart';

/// Doppio clic sulle righe con i filtri attivi (18/12/2026: «verifica l'apertura della scheda al
/// doppio click con i filtri attivi, sia in contratti che in sedi»): apre la scheda della riga
/// cliccata in ogni caso. Prima si perdevano i doppi clic lenti (oltre 300 ms, il mouse del PC
/// arriva a 500) e quelli rapidissimi: il primo clic apriva la modifica della cella.
void main() {
  /// Due clic del mouse in [punto], con [pausa] tra il primo rilascio e la seconda pressione.
  Future<void> doppioClicIn(WidgetTester tester, Offset punto, {int pausa = 80}) async {
    await tester.tapAt(punto, kind: PointerDeviceKind.mouse);
    await tester.pump(Duration(milliseconds: pausa));
    await tester.tapAt(punto, kind: PointerDeviceKind.mouse);
    await tester.pump(const Duration(milliseconds: 600));
    await tester.pumpAndSettle();
  }

  Future<void> doppioClic(WidgetTester tester, Finder f, {int pausa = 80}) =>
      doppioClicIn(tester, tester.getCenter(f.first), pausa: pausa);

  /// Punto della cella nella colonna [intestazione] e nella riga di [testo].
  Offset cella(WidgetTester tester, String intestazione, String testo) =>
      Offset(tester.getCenter(find.text(intestazione).first).dx, tester.getCenter(find.text(testo)).dy);

  http.Response json(Object corpo) =>
      http.Response.bytes(utf8.encode(jsonEncode(corpo)), 200, headers: {'content-type': 'application/json'});

  group('Sedi', () {
    late List<String> chiamate;

    Future<void> apriSedi(WidgetTester tester) async {
      tester.view.physicalSize = const Size(2000, 1200);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      chiamate = [];
      Map<String, dynamic> colonna(String campo, String etichetta, {bool sola = false}) =>
          {'campo': campo, 'etichetta': etichetta, 'tipo': 'testo', 'sola_lettura': sola, 'obbligatoria': false};
      final client = MockClient((r) async {
        chiamate.add('${r.method} ${r.url.path}${r.url.query.isEmpty ? '' : '?${Uri.decodeQueryComponent(r.url.query)}'}');
        final p = r.url.path;
        if (p.endsWith('/tabelle')) {
          return json({
            for (final t in ['ambiti', 'comuni', 'sedi', 'padiglioni', 'catasto', 'visure'])
              t: {
                'colonne': [colonna('id', 'ID', sola: true), colonna('denominazione', 'Nome'), colonna('note', 'Note')],
              },
          });
        }
        if (p.endsWith('/voci')) return json({'voci': <Object>[]});
        if (p.contains('/mappa/')) return json({'fonti': <Object>[], 'sedi': <Object>[], 'centro': [44.2, 12.1], 'zoom': 9});
        if (RegExp(r'/patrimonio/sedi/\d+$').hasMatch(p)) {
          final id = int.parse(p.split('/').last);
          return json({
            'riga': {'id': id, 'denominazione': 'Sede $id'},
            'etichetta': 'Sede $id',
            'etichette': <String, Object>{},
            'collegati': <String, Object>{},
          });
        }
        final q = r.url.queryParameters['q'] ?? '';
        final righe = [
          for (var i = 1; i <= 80; i++)
            if ('Sede $i'.contains(q)) {'id': i, 'denominazione': 'Sede $i', 'note': i.isEven ? 'nota $i' : null},
        ];
        return json({'righe': righe, 'totale': righe.length, 'etichette': <String, Object>{}});
      });
      await tester.pumpWidget(Provider<ApiClient>.value(
        value: ApiClient('', client: client),
        child: const MaterialApp(home: Scaffold(body: PatrimonioPage())),
      ));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Sedi').first);
      await tester.pumpAndSettle();
    }

    bool aperta(int id) => chiamate.contains('GET /api/v1/patrimonio/sedi/$id');

    Future<void> tornaAllElenco(WidgetTester tester) async {
      await tester.tap(find.text('Elenco').first);
      await tester.pumpAndSettle();
    }

    TrinaGridStateManager griglia(WidgetTester tester) =>
        (tester.state(find.byType(TrinaGrid)) as dynamic).stateManager as TrinaGridStateManager;

    testWidgets('doppio clic con la ricerca, sulla cella attiva, lento, con il filtro di colonna e dopo lo scorrimento',
        (tester) async {
      // desktop, come il browser sul PC: la griglia apre la modifica della cella attiva al clic
      debugDefaultTargetPlatformOverride = TargetPlatform.linux;
      try {
        await apriSedi(tester);

        // ricerca testuale: i dati si ricaricano
        await tester.enterText(find.widgetWithText(TextField, 'Cerca'), 'Sede 1');
        await tester.testTextInput.receiveAction(TextInputAction.done);
        await tester.pumpAndSettle();
        expect(chiamate.last, contains('q=Sede 1'));

        await doppioClic(tester, find.text('Sede 12'));
        expect(aperta(12), isTrue, reason: 'riga mai toccata: $chiamate');
        await tornaAllElenco(tester);
        // la ricerca resta tornando all'elenco
        expect(chiamate.last, contains('q=Sede 1'));
        expect(find.text('Sede 25'), findsNothing);

        // clic singolo e poi doppio clic sulla stessa cella (già attiva: il primo clic la apre in modifica)
        await tester.tap(find.text('Sede 13'), kind: PointerDeviceKind.mouse);
        await tester.pump(const Duration(milliseconds: 700));
        await doppioClic(tester, find.text('Sede 13'));
        expect(aperta(13), isTrue, reason: 'cella già attiva: $chiamate');
        await tornaAllElenco(tester);

        // doppio clic lento (420 ms, entro il mezzo secondo del mouse del PC) e su una cella vuota
        await doppioClic(tester, find.text('Sede 14'), pausa: 420);
        expect(aperta(14), isTrue, reason: 'doppio clic lento: $chiamate');
        await tornaAllElenco(tester);
        await doppioClicIn(tester, cella(tester, 'Note', 'Sede 15'));
        expect(aperta(15), isTrue, reason: 'cella vuota: $chiamate');
        await tornaAllElenco(tester);

        // due clic lontani nel tempo non sono un doppio clic
        await doppioClic(tester, find.text('Sede 16'), pausa: 800);
        expect(aperta(16), isFalse);
        griglia(tester).setEditing(false); // il secondo clic ha aperto la modifica della cella
        await tester.pumpAndSettle();

        // filtro per colonna della griglia (sul client), sull'ID
        await tester.tap(find.byTooltip('Filtri per colonna'));
        await tester.pumpAndSettle();
        await tester.enterText(find.descendant(of: find.byType(TrinaGrid), matching: find.byType(TextField)).first, '7');
        await tester.pump(const Duration(seconds: 1));
        await tester.pumpAndSettle();
        expect(find.text('Sede 13'), findsNothing);
        await doppioClic(tester, find.text('Sede 17'));
        expect(aperta(17), isTrue, reason: 'filtro di colonna: $chiamate');
        await tornaAllElenco(tester);

        // senza ricerca, dopo lo scorrimento
        await tester.enterText(find.widgetWithText(TextField, 'Sede 1'), '');
        await tester.testTextInput.receiveAction(TextInputAction.done);
        await tester.pumpAndSettle();
        griglia(tester).scroll.vertical!.jumpTo(1400);
        await tester.pumpAndSettle();
        final lontana = find.text('Sede 50');
        expect(lontana, findsOneWidget);
        await doppioClic(tester, lontana);
        expect(aperta(50), isTrue, reason: 'dopo lo scorrimento: $chiamate');
      } finally {
        debugDefaultTargetPlatformOverride = null;
      }
    });
  });

  group('Contratti', () {
    final riferimenti = {
      'tipi': <Object>[],
      'classificazioni': <Object>[],
      'categorie': [
        for (final c in const [('F', 'Forniture'), ('L', 'Lavori'), ('S', 'Servizi')]) {'id': c.$1, 'codice': c.$1, 'nome': c.$2},
      ],
      'fasi': ['esecuzione'],
      'tipi_ruolo': <Object>[],
      'codici': <Object>[],
      'rup': <Object>[],
    };
    Map<String, dynamic> contratto(int i) => {
          'id': i,
          'codice': '25${'FLS'[i % 3]}${i.toString().padLeft(2, '0')}',
          'anno': 2025,
          'categoria': 'FLS'[i % 3],
          'titolo': 'Oggetto $i',
          'cig': i.isEven ? 'CIG$i' : null,
          'macro': 'diretto',
          'schede': <String>[],
        };

    testWidgets('doppio clic con il filtro per lettera: riga nuova, selezionata, lento, rapidissimo, cella vuota',
        (tester) async {
      // 3000: con la colonna «Assistente al RUP» (19/12) e quelle del modulo RUP (20/12) il CIG resta visibile
      tester.view.physicalSize = const Size(3000, 1000);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      final client = MockClient((r) async => json(switch (r.url.path) {
            '/api/v1/contratti/riferimenti' => riferimenti,
            '/api/v1/contratti/contratti/anni' => {
              'anni': [2025],
            },
            '/api/v1/contratti/contratti' => {
              'contratti': [
                for (var i = 1; i <= 60; i++)
                  if ((r.url.queryParameters['categoria'] ?? 'F|L|S').split('|').contains('FLS'[i % 3])) contratto(i),
              ],
            },
            _ => {'voci': <Object>[], 'operatori': <Object>[], 'ordini': <Object>[], 'ruoli': <Object>[]},
          }));
      await tester.pumpWidget(Provider<ApiClient>.value(
        value: ApiClient('', client: client),
        child: const MaterialApp(home: Scaffold(body: ContrattiPage())),
      ));
      await tester.pumpAndSettle();

      bool aperta(String codice) =>
          find.textContaining(codice).evaluate().isNotEmpty && find.byTooltip('Torna all\'elenco').evaluate().isNotEmpty;
      Future<void> torna() async {
        await tester.tap(find.byTooltip('Torna all\'elenco'));
        await tester.pumpAndSettle();
      }

      // filtro per lettera: i dati si ricaricano
      await tester.tap(find.byTooltip('L · Lavori'));
      await tester.pumpAndSettle();
      expect(find.text('Oggetto 3'), findsNothing);

      await doppioClic(tester, find.text('Oggetto 4'));
      expect(aperta('25L04'), isTrue, reason: 'riga mai toccata');
      await torna();

      // riga già selezionata, cella modificabile (il titolo si modifica in una finestra)
      await tester.tap(find.text('Oggetto 7'), kind: PointerDeviceKind.mouse);
      await tester.pump(const Duration(milliseconds: 100));
      await doppioClic(tester, find.text('Oggetto 7'), pausa: 200);
      expect(aperta('25L07'), isTrue, reason: 'riga già selezionata');
      expect(find.byType(Dialog), findsNothing);
      await torna();

      // doppio clic lento (420 ms) e rapidissimo (20 ms)
      await doppioClic(tester, find.text('Oggetto 10'), pausa: 420);
      expect(aperta('25L10'), isTrue, reason: 'lento');
      expect(find.byType(Dialog), findsNothing);
      await torna();
      await doppioClic(tester, find.text('Oggetto 13'), pausa: 20);
      expect(aperta('25L13'), isTrue, reason: 'rapidissimo');
      await torna();

      // cella vuota (CIG di una riga dispari)
      await doppioClicIn(tester, cella(tester, 'CIG principale', 'Oggetto 19'));
      expect(aperta('25L19'), isTrue, reason: 'cella vuota');
      await torna();

      // un clic sulla riga selezionata apre la modifica della cella, dopo mezzo secondo
      await tester.tap(find.text('Oggetto 22'), kind: PointerDeviceKind.mouse);
      await tester.pump(const Duration(milliseconds: 700));
      await tester.tap(find.text('Oggetto 22'), kind: PointerDeviceKind.mouse);
      await tester.pump(const Duration(milliseconds: 100));
      expect(find.byType(Dialog), findsNothing);
      await tester.pump(const Duration(milliseconds: 500));
      await tester.pumpAndSettle();
      expect(find.byType(Dialog), findsOneWidget);
      expect(aperta('25L22'), isFalse);
      await tester.tap(find.text('Annulla').last);
      await tester.pumpAndSettle();

      // dopo lo scorrimento
      await tester.drag(find.text('Oggetto 22'), const Offset(0, -400));
      await tester.pumpAndSettle();
      final lontana = find.text('Oggetto 52');
      expect(lontana, findsOneWidget);
      await doppioClic(tester, lontana);
      expect(aperta('25L52'), isTrue, reason: 'dopo lo scorrimento');
    });
  });
}
