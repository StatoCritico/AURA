import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/patrimonio/griglia.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';
import 'package:trina_grid/trina_grid.dart';

/// Le griglie si usano come Excel (28/12/2026): un clic attiva la cella, battendo si scrive, doppio clic e F2 entrano nel
/// testo, cambiando cella si salva; selezione, copia, incolla, riempi, annulla, filtro automatico, tasto destro. La scheda
/// si apre solo con «Vai a scheda». «Nuovo» in basso a destra anche con la tabella vuota, completamento mentre si scrive.
void main() {
  late List<(String, Object?)> scritture;
  late List<(int, String?)> aperte;
  late List<Map<String, dynamic>> righe;

  http.Response json(Object corpo, [int stato = 200]) =>
      http.Response.bytes(utf8.encode(jsonEncode(corpo)), stato, headers: {'content-type': 'application/json'});

  Future<void> apri(WidgetTester tester) async {
    tester.view.physicalSize = const Size(1600, 900);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    scritture = [];
    aperte = [];
    Map<String, dynamic> col(String campo, String etichetta, {String tipo = 'testo', bool sola = false, bool obb = false, List<String>? opzioni, String? rif, String? elenco}) =>
        {'elenco': ?elenco, 'campo': campo, 'etichetta': etichetta, 'tipo': tipo, 'sola_lettura': sola, 'obbligatoria': obb, 'opzioni': ?opzioni, 'rif': ?rif};
    final client = MockClient((r) async {
      final p = r.url.path;
      if (r.method != 'GET') {
        final corpo = r.body.isEmpty ? null : jsonDecode(r.body);
        scritture.add(('${r.method} $p', corpo));
        if (r.method == 'POST' && p.endsWith('/prova')) return json({'id': 99, ...corpo as Map});
        if ('$corpo'.contains('rifiutato')) return json({'detail': 'Valore non ammesso'}, 422);
        return json({'id': int.tryParse(p.split('/').last), ...?corpo as Map?});
      }
      if (p.endsWith('/tabelle')) {
        return json({
          'prova': {
            'colonne': [
              col('id', 'ID', tipo: 'intero', sola: true),
              col('nome', 'Nome', obb: true),
              col('utente', 'Utente', elenco: 'utenti'),
              col('ruolo', 'Ruolo', tipo: 'scelta', opzioni: ['capo', 'membro', 'consulente']),
              col('sede_id', 'Sede', tipo: 'rif', rif: 'sedi'),
              col('note', 'Note', tipo: 'testo_lungo'),
            ],
          },
        });
      }
      if (p.endsWith('/suggerimenti/utente')) {
        const nomi = {'m.bianchi': 'Bianchi Maria (m.bianchi)', 'm.rossi': 'Rossi Mario (m.rossi)'};
        final q = r.url.queryParameters['q'] ?? '';
        return json({'voci': [for (final v in nomi.entries) if (v.value.toLowerCase().contains(q)) v.key], 'etichette': nomi});
      }
      if (p.contains('/suggerimenti/')) return json({'voci': <String>[]});
      if (p.endsWith('/voci')) return json({'voci': [{'id': 7, 'etichetta': '1ABC – Ospedale'}, {'id': 8, 'etichetta': '2DEF – Distretto'}]});
      return json({'righe': righe, 'totale': righe.length, 'etichette': {'sede_id': {'7': '1ABC – Ospedale'}}});
    });
    await tester.pumpWidget(Provider<ApiClient>.value(
      value: ApiClient('', client: client),
      child: MaterialApp(home: Scaffold(body: GrigliaPatrimonio(tabella: 'prova', onApri: (id, colonna) => aperte.add((id, colonna))))),
    ));
    await tester.pumpAndSettle();
  }

  setUp(() => righe = [
        {'id': 1, 'nome': 'Uno', 'utente': null, 'ruolo': 'capo', 'sede_id': 7, 'note': 'a\nb'},
        {'id': 2, 'nome': 'Due', 'utente': 'x', 'ruolo': null, 'sede_id': null, 'note': null},
      ]);

  /// Centro della cella: colonna per intestazione, riga per il testo del nome.
  Offset cella(WidgetTester tester, String colonna, String nome) =>
      Offset(tester.getCenter(find.text(colonna).first).dx, tester.getCenter(find.text(nome).first).dy);
  Future<void> clic(WidgetTester tester, Offset p) async {
    await tester.tapAt(p, kind: PointerDeviceKind.mouse);
    await tester.pumpAndSettle(const Duration(milliseconds: 700));
  }

  Future<void> doppio(WidgetTester tester, Offset p) async {
    await tester.tapAt(p, kind: PointerDeviceKind.mouse);
    await tester.pump(const Duration(milliseconds: 100));
    await tester.tapAt(p, kind: PointerDeviceKind.mouse);
    await tester.pumpAndSettle(const Duration(milliseconds: 700));
  }

  Finder casella() => find.descendant(of: find.byType(TrinaGrid), matching: find.byType(EditableText));
  TrinaGridStateManager griglia(WidgetTester tester) => (tester.state(find.byType(TrinaGrid)) as dynamic).stateManager as TrinaGridStateManager;
  String valore(WidgetTester tester, int riga, String campo) => '${griglia(tester).refRows[riga].cells[campo]!.value}';

  void prova(String nome, Future<void> Function(WidgetTester) corpo) => testWidgets(nome, (tester) async {
        debugDefaultTargetPlatformOverride = TargetPlatform.linux; // come il browser sul PC
        try {
          await apri(tester);
          await corpo(tester);
        } finally {
          debugDefaultTargetPlatformOverride = null;
        }
      });

  prova('un clic e si scrive; cambiando cella col clic si salva; «Annulla» torna indietro', (tester) async {
    expect(find.text('Salva'), findsNothing);
    expect(find.text('Chiudi'), findsNothing);
    await clic(tester, cella(tester, 'Nome *', 'Uno'));
    expect(griglia(tester).isEditing, isFalse); // attiva, non ancora in scrittura
    await doppio(tester, cella(tester, 'Nome *', 'Uno'));
    expect(griglia(tester).isEditing, isTrue);
    expect(aperte, isEmpty); // il doppio clic non apre la scheda
    await tester.enterText(casella(), 'Primo');
    await clic(tester, cella(tester, 'Note', 'Due'));
    expect(scritture, hasLength(1));
    expect(scritture.single.$1, 'PUT /api/v1/patrimonio/prova/1');
    expect('${scritture.single.$2}', contains('nome: Primo'));
    expect(griglia(tester).currentCell!.column.field, 'note'); // la cella nuova è pronta
    expect(griglia(tester).isEditing, isFalse);
    expect(find.text('Salvato'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('excel-annulla')));
    await tester.pumpAndSettle();
    expect('${scritture.last.$2}', contains('nome: Uno'));
    expect(valore(tester, 0, 'nome'), 'Uno');
  });

  prova('passare per le celle senza scrivere non salva niente, neanche il testo su più righe', (tester) async {
    for (final c in ['Nome *', 'Utente', 'Ruolo', 'Sede', 'Note', 'Nome *']) {
      await clic(tester, cella(tester, c, 'Due'));
      await clic(tester, Offset(tester.getCenter(find.text(c).first).dx, tester.getCenter(find.text('ID').first).dy + 90));
    }
    expect(scritture, isEmpty);
  });

  prova('«Vai a scheda» dopo aver scritto: prima salva, poi apre la scheda con la casella attiva', (tester) async {
    await doppio(tester, cella(tester, 'Nome *', 'Uno'));
    await tester.enterText(casella(), 'Primo');
    await clic(tester, cella(tester, 'Utente', 'Due'));
    await tester.tap(find.byKey(const ValueKey('excel-scheda')));
    await tester.pumpAndSettle(const Duration(milliseconds: 700));
    expect('${scritture.single.$2}', contains('nome: Primo'));
    expect(aperte, [(2, 'Utente')]);
  });

  prova('valore rifiutato dal server: torna quello di prima', (tester) async {
    await doppio(tester, cella(tester, 'Nome *', 'Uno'));
    await tester.enterText(casella(), 'rifiutato');
    await clic(tester, cella(tester, 'Note', 'Due'));
    expect(scritture, hasLength(1));
    expect(valore(tester, 0, 'nome'), 'Uno');
    expect(find.textContaining('Non salvato, torna il valore di prima'), findsWidgets);
  });

  prova('completamento: utente di AURA, riferimento e scelta', (tester) async {
    await doppio(tester, cella(tester, 'Utente', 'Due'));
    // l'elenco degli utenti si apre subito, con i nomi dal cognome; scrivendo il cognome si filtra e si salva il nome utente
    expect(find.text('Rossi Mario (m.rossi)'), findsOneWidget);
    await tester.enterText(casella(), 'bia');
    await tester.pump(const Duration(milliseconds: 300));
    await tester.pumpAndSettle();
    expect(find.text('Rossi Mario (m.rossi)'), findsNothing);
    await tester.tap(find.text('Bianchi Maria (m.bianchi)'), kind: PointerDeviceKind.mouse);
    await tester.pumpAndSettle(const Duration(milliseconds: 700));
    await doppio(tester, cella(tester, 'Sede', 'Due'));
    expect('${scritture.last.$2}', contains('utente: m.bianchi'));
    // l'elenco chiuso si apre da solo; scrivendo si filtra e Invio prende la prima
    expect(find.text('2DEF – Distretto'), findsOneWidget);
    await tester.enterText(casella(), 'distr');
    await tester.pump(const Duration(milliseconds: 300));
    await tester.pumpAndSettle();
    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    await tester.pumpAndSettle(const Duration(milliseconds: 700));
    expect('${scritture.last.$2}', contains('sede_id: 8'));
    final quante = scritture.length;
    await doppio(tester, cella(tester, 'Ruolo', 'Due'));
    await tester.enterText(casella(), 'inesistente');
    await clic(tester, cella(tester, 'Nome *', 'Uno'));
    expect(scritture, hasLength(quante)); // non è fra le voci
    expect(valore(tester, 1, 'ruolo'), '');
  });

  prova('«Nuovo» in basso a destra anche con la tabella vuota: si crea con i campi obbligatori', (tester) async {
    righe = [];
    await tester.tap(find.byTooltip('Ricarica'));
    await tester.pumpAndSettle();
    final nuovo = tester.getCenter(find.byKey(const ValueKey('nuova-riga')));
    expect(nuovo.dx, greaterThan(1450));
    expect(nuovo.dy, greaterThan(850));
    await tester.tapAt(nuovo, kind: PointerDeviceKind.mouse);
    await tester.pumpAndSettle();
    expect(griglia(tester).currentCell!.column.field, 'nome');
    expect(griglia(tester).isEditing, isTrue);
    expect(find.textContaining('Riga nuova da completare'), findsOneWidget);
    expect(scritture, isEmpty);
    await tester.enterText(casella(), 'Tre');
    await clic(tester, cella(tester, 'Note', 'Tre'));
    expect(scritture.single.$1, 'POST /api/v1/patrimonio/prova');
    expect(valore(tester, 0, 'id'), '99');
    await doppio(tester, cella(tester, 'Note', 'Tre'));
    await tester.enterText(casella(), 'dopo');
    await clic(tester, cella(tester, 'Nome *', 'Tre'));
    expect(scritture.last.$1, 'PUT /api/v1/patrimonio/prova/99');
  });

  prova('un clic nello spazio vuoto salva', (tester) async {
    await doppio(tester, cella(tester, 'Nome *', 'Uno'));
    await tester.enterText(casella(), 'Primo');
    await clic(tester, const Offset(800, 700));
    expect('${scritture.single.$2}', contains('nome: Primo'));
  });

  prova('cambiando pagina mentre si scrive la modifica si salva', (tester) async {
    await doppio(tester, cella(tester, 'Nome *', 'Uno'));
    await tester.enterText(casella(), 'Primo');
    await tester.pumpWidget(const SizedBox());
    await tester.pumpAndSettle();
    expect('${scritture.single.$2}', contains('nome: Primo'));
  });

  // --- comandi di Excel (28/12/2026) -------------------------------------------------------------

  Future<void> tasti(WidgetTester tester, LogicalKeyboardKey k, {bool ctrl = false, bool maiusc = false}) async {
    if (ctrl) await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
    if (maiusc) await tester.sendKeyDownEvent(LogicalKeyboardKey.shiftLeft);
    await tester.sendKeyEvent(k);
    if (maiusc) await tester.sendKeyUpEvent(LogicalKeyboardKey.shiftLeft);
    if (ctrl) await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
    await tester.pumpAndSettle(const Duration(milliseconds: 100));
  }

  /// Gli appunti del sistema, finti.
  String? appunti;
  void conAppunti(WidgetTester tester) {
    appunti = null;
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, (c) async {
      if (c.method == 'Clipboard.setData') appunti = (c.arguments as Map)['text'] as String;
      if (c.method == 'Clipboard.getData') return {'text': appunti};
      return null;
    });
    addTearDown(() => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, null));
  }

  Future<void> trascina(WidgetTester tester, Offset da, Offset a) async {
    final g = await tester.startGesture(da, kind: PointerDeviceKind.mouse);
    for (var i = 1; i <= 5; i++) {
      await g.moveTo(Offset.lerp(da, a, i / 5)!);
      await tester.pump(const Duration(milliseconds: 16));
    }
    await g.up();
    await tester.pumpAndSettle(const Duration(milliseconds: 100));
  }

  prova('si trascina per selezionare; Ctrl+C copia come Excel; Ctrl+V incolla e si annulla tutto insieme', (tester) async {
    conAppunti(tester);
    await trascina(tester, cella(tester, 'Nome *', 'Uno'), cella(tester, 'Utente', 'Due'));
    expect(griglia(tester).currentSelectingPosition?.rowIdx, 1);
    await tasti(tester, LogicalKeyboardKey.keyC, ctrl: true);
    expect(appunti, 'Uno\t\nDue\tx');
    expect(find.textContaining('Conteggio: 3'), findsOneWidget);
    appunti = 'A\tmario.rossi\r\nB\tmaria.bianchi\r\n';
    await tasti(tester, LogicalKeyboardKey.keyV, ctrl: true);
    expect([for (final r in [0, 1]) for (final c in ['nome', 'utente']) valore(tester, r, c)], ['A', 'mario.rossi', 'B', 'maria.bianchi']);
    expect(scritture, hasLength(1)); // un solo invio
    expect(scritture.single.$1, endsWith('/blocco'));
    await tasti(tester, LogicalKeyboardKey.keyZ, ctrl: true);
    expect([valore(tester, 0, 'nome'), valore(tester, 1, 'utente')], ['Uno', 'x']);
    await tasti(tester, LogicalKeyboardKey.keyY, ctrl: true);
    expect([valore(tester, 0, 'nome'), valore(tester, 1, 'utente')], ['A', 'maria.bianchi']);
  });

  prova('Canc svuota, Ctrl+D riempie, il quadratino trascinato riempie', (tester) async {
    await clic(tester, cella(tester, 'Utente', 'Due'));
    await tasti(tester, LogicalKeyboardKey.delete);
    expect(valore(tester, 1, 'utente'), '');
    await clic(tester, cella(tester, 'Ruolo', 'Due'));
    await tasti(tester, LogicalKeyboardKey.keyD, ctrl: true);
    expect(valore(tester, 1, 'ruolo'), 'capo');
    await clic(tester, cella(tester, 'Nome *', 'Uno'));
    await trascina(tester, tester.getCenter(find.byKey(const ValueKey('excel-quadratino'))), cella(tester, 'Nome *', 'Due'));
    expect(valore(tester, 1, 'nome'), 'Uno');
    expect(valore(tester, 1, 'id'), '2'); // l'ID non si tocca
  });

  prova('battendo si scrive al posto di quello che c\'è; Invio salva e scende', (tester) async {
    await clic(tester, cella(tester, 'Nome *', 'Uno'));
    await tasti(tester, LogicalKeyboardKey.keyP);
    expect(griglia(tester).isEditing, isTrue);
    expect(tester.widget<EditableText>(casella()).controller.text, 'p');
    await tasti(tester, LogicalKeyboardKey.enter);
    expect(valore(tester, 0, 'nome'), 'p');
    expect(griglia(tester).isEditing, isFalse);
    expect(griglia(tester).currentRowIdx, 1);
  });

  prova('tasto destro: menu con i comandi e «Vai a scheda»', (tester) async {
    await tester.tapAt(cella(tester, 'Utente', 'Due'), kind: PointerDeviceKind.mouse, buttons: kSecondaryButton);
    await tester.pumpAndSettle();
    for (final v in ['Taglia', 'Copia', 'Incolla', 'Riempi in basso', 'Cancella il contenuto', 'Inserisci una riga', 'Elimina la riga', 'Seleziona tutto']) {
      expect(find.text(v), findsOneWidget, reason: v);
    }
    await tester.tap(find.byKey(const ValueKey('menu-scheda')));
    await tester.pumpAndSettle();
    expect(aperte, [(2, 'Utente')]);
  });

  prova('filtro automatico: caselle con i valori, ordine dall\'intestazione', (tester) async {
    await tester.tap(find.byKey(const ValueKey('filtro-Nome')));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('filtro-valore-Uno')), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('filtro-valore-Uno')));
    await tester.pump();
    await tester.tap(find.byKey(const ValueKey('filtro-ok')));
    await tester.pumpAndSettle();
    expect([for (final r in griglia(tester).refRows) r.cells['nome']!.value], ['Due']);
    expect(find.text('1 di 2 righe'), findsOneWidget);
    // l'altra colonna elenca solo quello che resta
    await tester.tap(find.byKey(const ValueKey('filtro-Ruolo')));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('filtro-valore-capo')), findsNothing);
    expect(find.text('(Vuote)'), findsOneWidget);
    await tester.tap(find.text('Annulla').last);
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('excel-togli-filtri')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Nome *'));
    await tester.pumpAndSettle();
    expect([for (final r in griglia(tester).refRows) r.cells['nome']!.value], ['Due', 'Uno']);
  });
}
