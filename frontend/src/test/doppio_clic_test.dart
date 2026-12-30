import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/contratti/contratti_page.dart';
import 'package:atti_pa/ui/patrimonio/patrimonio_page.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';
import 'package:trina_grid/trina_grid.dart';

/// Il doppio clic (28/12/2026) non apre più la scheda della riga, «capita troppo spesso di farlo inavvertitamente»: entra nel
/// testo della cella, come in Excel, anche lento (il mouse del PC arriva a 500 ms), rapidissimo, con i filtri e dopo lo
/// scorrimento. La scheda si apre con «Vai a scheda», nella barra o nel menu del tasto destro, sulla riga giusta.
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

    testWidgets('doppio clic: si scrive nella cella; «Vai a scheda» apre la riga scelta, con ricerca, filtri e scorrimento', (tester) async {
      debugDefaultTargetPlatformOverride = TargetPlatform.linux; // come il browser sul PC
      try {
        await apriSedi(tester);
        await tester.enterText(find.widgetWithText(TextField, 'Cerca'), 'Sede 1');
        await tester.testTextInput.receiveAction(TextInputAction.done);
        await tester.pumpAndSettle();
        expect(chiamate.last, contains('q=Sede 1'));

        for (final (sede, pausa) in [('Sede 12', 80), ('Sede 13', 420), ('Sede 14', 20)]) {
          await doppioClic(tester, find.text(sede), pausa: pausa);
          expect(griglia(tester).isEditing, isTrue, reason: sede);
          expect('${griglia(tester).currentCell!.value}', sede);
        }
        await doppioClicIn(tester, cella(tester, 'Note', 'Sede 15')); // cella vuota
        expect(griglia(tester).isEditing, isTrue);
        for (final id in [12, 13, 14, 15]) {
          expect(aperta(id), isFalse);
        }

        // «Vai a scheda» in alto, sulla riga della cella attiva
        await tester.tap(find.text('Vai a scheda'));
        await tester.pumpAndSettle();
        expect(aperta(15), isTrue);
        await tornaAllElenco(tester);
        expect(chiamate.last, contains('q=Sede 1')); // la ricerca resta
        expect(find.text('Sede 25'), findsNothing);

        // filtro automatico della colonna, poi il menu del tasto destro
        await tester.tap(find.byKey(const ValueKey('filtro-Nome')));
        await tester.pumpAndSettle();
        await tester.enterText(find.byKey(const ValueKey('filtro-cerca')), '7');
        await tester.pump();
        await tester.tap(find.byKey(const ValueKey('filtro-ok')));
        await tester.pumpAndSettle();
        expect(find.text('Sede 13'), findsNothing);
        await tester.tapAt(tester.getCenter(find.text('Sede 17')), kind: PointerDeviceKind.mouse, buttons: kSecondaryButton);
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const ValueKey('menu-scheda')));
        await tester.pumpAndSettle();
        expect(aperta(17), isTrue, reason: 'filtro di colonna: $chiamate');
        await tornaAllElenco(tester);

        await tester.enterText(find.widgetWithText(TextField, 'Sede 1'), '');
        await tester.testTextInput.receiveAction(TextInputAction.done);
        await tester.pumpAndSettle();
        griglia(tester).scroll.vertical!.jumpTo(1500);
        await tester.pumpAndSettle();
        await tester.tapAt(tester.getCenter(find.text('Sede 50')), kind: PointerDeviceKind.mouse, buttons: kSecondaryButton);
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const ValueKey('menu-scheda')));
        await tester.pumpAndSettle();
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

    testWidgets('doppio clic: si scrive nella cella; «Vai a scheda» dalla barra e dal tasto destro', (tester) async {
      // 3000: con la colonna «Assistente al RUP» (19/12) e quelle del modulo RUP (20/12) il CIG resta visibile
      tester.view.physicalSize = const Size(3000, 1000);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      String? appunti;
      tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, (c) async {
        if (c.method == 'Clipboard.setData') appunti = (c.arguments as Map)['text'] as String;
        if (c.method == 'Clipboard.getData') return {'text': appunti};
        return null;
      });
      addTearDown(() => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, null));
      final scritture = <String>[];
      final client = MockClient((r) async {
        if (r.method != 'GET') {
          scritture.add('${r.url.path.split('/').last} ${r.body}');
          return json({'id': int.parse(r.url.path.split('/').last), ...jsonDecode(r.body) as Map<String, dynamic>});
        }
        return json(switch (r.url.path) {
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
        });
      });
      await tester.pumpWidget(Provider<ApiClient>.value(
        value: ApiClient('', client: client),
        child: const MaterialApp(home: Scaffold(body: ContrattiPage())),
      ));
      await tester.pumpAndSettle();
      bool inScheda() => find.byTooltip('Torna all\'elenco').evaluate().isNotEmpty;
      Future<void> tasto(LogicalKeyboardKey k, {bool ctrl = false}) async {
        if (ctrl) await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
        await tester.sendKeyEvent(k);
        if (ctrl) await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
        await tester.pumpAndSettle();
      }

      await tester.tap(find.byTooltip('L · Lavori'));
      await tester.pumpAndSettle();
      expect(find.text('Oggetto 3'), findsNothing);

      for (final (oggetto, pausa) in [('Oggetto 4', 80), ('Oggetto 10', 420), ('Oggetto 13', 20)]) {
        await doppioClic(tester, find.text(oggetto), pausa: pausa);
        expect(find.widgetWithText(TextField, oggetto), findsOneWidget, reason: '$oggetto, $pausa ms');
        expect(inScheda(), isFalse);
        await tasto(LogicalKeyboardKey.escape);
        expect(find.widgetWithText(TextField, oggetto), findsNothing);
      }
      expect(scritture, isEmpty);

      // un clic attiva la cella, «Vai a scheda» apre la riga
      await tester.tap(find.text('Oggetto 7'), kind: PointerDeviceKind.mouse);
      await tester.pumpAndSettle(const Duration(milliseconds: 700));
      expect(find.widgetWithText(TextField, 'Oggetto 7'), findsNothing);
      await tester.tap(find.byKey(const ValueKey('excel-scheda')));
      await tester.pumpAndSettle();
      expect(inScheda() && find.textContaining('25L07').evaluate().isNotEmpty, isTrue);
      await tester.tap(find.byTooltip('Torna all\'elenco'));
      await tester.pumpAndSettle();
      await tester.tapAt(cella(tester, 'CIG principale', 'Oggetto 19'), kind: PointerDeviceKind.mouse, buttons: kSecondaryButton);
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('menu-scheda')));
      await tester.pumpAndSettle();
      expect(inScheda() && find.textContaining('25L19').evaluate().isNotEmpty, isTrue);
      await tester.tap(find.byTooltip('Torna all\'elenco'));
      await tester.pumpAndSettle();

      // battendo si scrive al posto di quello che c'è; Invio salva e scende
      await tester.tap(find.text('Oggetto 16'), kind: PointerDeviceKind.mouse);
      await tester.pumpAndSettle(const Duration(milliseconds: 700));
      await tasto(LogicalKeyboardKey.keyN);
      await tester.testTextInput.receiveAction(TextInputAction.done);
      await tester.pumpAndSettle();
      expect(scritture.single, '16 {"oggetto_esteso":"n"}');
      // copia, incolla su tre righe, annulla tutto insieme
      await tasto(LogicalKeyboardKey.arrowUp);
      await tasto(LogicalKeyboardKey.keyC, ctrl: true);
      expect(appunti, 'n');
      final g = await tester.startGesture(tester.getCenter(find.text('Oggetto 19')), kind: PointerDeviceKind.mouse);
      await g.moveTo(tester.getCenter(find.text('Oggetto 25')));
      await tester.pump();
      await g.up();
      await tester.pumpAndSettle();
      await tasto(LogicalKeyboardKey.keyV, ctrl: true);
      expect(scritture.skip(1), ['19 {"oggetto_esteso":"n"}', '22 {"oggetto_esteso":"n"}', '25 {"oggetto_esteso":"n"}']);
      await tasto(LogicalKeyboardKey.keyZ, ctrl: true);
      expect(find.text('Oggetto 22'), findsOneWidget);
      expect(find.text('n'), findsOneWidget); // la prima scrittura resta

      // filtro automatico
      await tester.tap(find.byKey(const ValueKey('filtro-CIG principale')));
      await tester.pumpAndSettle();
      await tester.enterText(find.byKey(const ValueKey('filtro-cerca')), 'cig');
      await tester.pump();
      await tester.tap(find.byKey(const ValueKey('filtro-ok')));
      await tester.pumpAndSettle();
      expect(find.text('Oggetto 19'), findsNothing);
      expect(find.text('Oggetto 22'), findsOneWidget);
      expect(find.textContaining('10 di 20 righe'), findsOneWidget);
    });
  });
}
