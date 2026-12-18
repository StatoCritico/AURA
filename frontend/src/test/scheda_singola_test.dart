import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/comune/tabella_scheda.dart';
import 'package:atti_pa/ui/patrimonio/scheda_singola.dart';
import 'package:atti_pa/ui/permessi.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// Schede singole: caselle con bordo sottile, etichette senza riquadro allineate a destra,
/// modifica diretta con un clic (Invio o uscita salvano il campo, Esc annulla, l'errore va
/// sotto la casella), sola lettura con «Mostra».
void main() {
  setUp(PermessoScheda.azzera);

  TextField campo(WidgetTester tester, String etichetta) => tester.widget<TextField>(
      find.descendant(of: find.bySemanticsLabel(etichetta), matching: find.byType(TextField)).first);

  group('SchedaCampi (contratti, ogni TabellaScheda)', () {
    late List<(String, Object?)> salvati;
    Object? errore;

    Future<void> apri(WidgetTester tester, {bool consultazione = false, bool conSalva = true}) async {
      tester.view.physicalSize = const Size(1600, 1000);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      salvati = [];
      errore = null;
      await tester.pumpWidget(MaterialApp(
        home: Scaffold(
          body: PermessoScheda(
            soloConsultazione: consultazione,
            child: StatefulBuilder(builder: (context, aggiorna) {
              return SingleChildScrollView(
                child: SchedaCampi(
                  colonne: const [
                    ColonnaTabella('codice', 'Codice'),
                    ColonnaTabella('titolo', 'Titolo del contratto', modificabile: true),
                    ColonnaTabella('importo', 'Importo', tipo: TipoColonna.importo, modificabile: true),
                    ColonnaTabella('stato', 'Stato', tipo: TipoColonna.scelta, modificabile: true,
                        scelte: [('A', 'Aperto'), ('C', 'Chiuso')]),
                  ],
                  riga: const {'id': 1, 'codice': 'C-1', 'titolo': 'Pulizie', 'importo': 1000, 'stato': 'A'},
                  onSalvaCampo: conSalva
                      ? (riga, c, v) async {
                          if (errore != null) throw errore!;
                          salvati.add((c, v));
                          return null;
                        }
                      : null,
                ),
              );
            }),
          ),
        ),
      ));
      await tester.pumpAndSettle();
    }

    testWidgets('bordo sottile, etichetta a destra, sola lettura distinta, niente matita', (tester) async {
      await apri(tester);
      final titolo = campo(tester, 'Titolo del contratto');
      final bordo = titolo.decoration!.enabledBorder! as OutlineInputBorder;
      expect(bordo.borderSide.width, 1);
      expect(titolo.readOnly, isFalse);
      expect(titolo.decoration!.filled, isFalse);
      final codice = campo(tester, 'Codice');
      expect(codice.readOnly, isTrue);
      expect(codice.decoration!.filled, isTrue);
      expect((codice.decoration!.enabledBorder! as OutlineInputBorder).borderSide.width, 1);
      final etichetta = tester.widget<Text>(find.text('Titolo del contratto'));
      expect(etichetta.textAlign, TextAlign.right);
      // l'etichetta è a sinistra della casella, nella stessa riga
      expect(tester.getTopRight(find.text('Titolo del contratto')).dx,
          lessThan(tester.getTopLeft(find.bySemanticsLabel('Titolo del contratto')).dx + 1));
      expect(find.byIcon(Icons.edit_outlined), findsNothing);
    });

    testWidgets('clic → modificabile; Invio salva il solo campo con il valore convertito', (tester) async {
      await apri(tester);
      final casella = find.descendant(of: find.bySemanticsLabel('Importo'), matching: find.byType(TextField));
      await tester.tap(casella);
      await tester.pump();
      expect(tester.widget<TextField>(casella).focusNode!.hasFocus, isTrue);
      await tester.enterText(casella, '1.234,50');
      await tester.testTextInput.receiveAction(TextInputAction.done);
      await tester.pumpAndSettle();
      expect(salvati, [('importo', 1234.5)]);
    });

    testWidgets('uscita dal campo salva; Esc annulla senza salvare', (tester) async {
      await apri(tester);
      final titolo = find.descendant(of: find.bySemanticsLabel('Titolo del contratto'), matching: find.byType(TextField));
      await tester.tap(titolo);
      await tester.enterText(titolo, 'Pulizie e sanificazione');
      await tester.sendKeyEvent(LogicalKeyboardKey.escape);
      await tester.pumpAndSettle();
      expect(salvati, isEmpty);
      expect(find.text('Pulizie'), findsOneWidget);
      // ora si scrive e si passa ad altro campo con Tab
      await tester.tap(titolo);
      await tester.enterText(titolo, 'Pulizie e sanificazione');
      await tester.sendKeyEvent(LogicalKeyboardKey.tab);
      await tester.pumpAndSettle();
      expect(salvati, [('titolo', 'Pulizie e sanificazione')]);
    });

    testWidgets('errore del server: sotto la casella, il valore torna com\'era', (tester) async {
      await apri(tester);
      errore = ApiException(422, 'Titolo troppo lungo');
      final titolo = find.descendant(of: find.bySemanticsLabel('Titolo del contratto'), matching: find.byType(TextField));
      await tester.tap(titolo);
      await tester.enterText(titolo, 'Altro');
      await tester.testTextInput.receiveAction(TextInputAction.done);
      await tester.pumpAndSettle();
      expect(find.text('Titolo troppo lungo'), findsOneWidget);
      expect(find.text('Pulizie'), findsOneWidget);
    });

    testWidgets('scelta: si salva appena scelta', (tester) async {
      await apri(tester);
      await tester.tap(find.text('Aperto'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Chiuso').last);
      await tester.pumpAndSettle();
      expect(salvati, [('stato', 'C')]);
    });

    testWidgets('«Mostra»: tutto in sola lettura', (tester) async {
      await apri(tester, consultazione: true);
      expect(campo(tester, 'Titolo del contratto').readOnly, isTrue);
      expect(campo(tester, 'Importo').readOnly, isTrue);
      expect(find.byType(DropdownButtonFormField<Object?>), findsNothing);
      expect(find.text('Aperto'), findsOneWidget); // il valore si vede
    });

    testWidgets('Tab passa da una casella all\'altra', (tester) async {
      await apri(tester);
      final titolo = find.descendant(of: find.bySemanticsLabel('Titolo del contratto'), matching: find.byType(TextField));
      await tester.tap(titolo);
      await tester.pump();
      await tester.sendKeyEvent(LogicalKeyboardKey.tab);
      await tester.pumpAndSettle();
      expect(campo(tester, 'Importo').focusNode!.hasFocus, isTrue);
    });
  });

  group('TabellaScheda: scheda singola', () {
    testWidgets('la modifica nella scheda aggiorna la riga e lascia la posizione', (tester) async {
      tester.view.physicalSize = const Size(1600, 1000);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      final salvati = <(Object?, String, Object?)>[];
      await tester.pumpWidget(MaterialApp(
        home: Scaffold(
          body: TabellaScheda(
            colonne: const [ColonnaTabella('nome', 'Nome', modificabile: true, larghezza: 200)],
            righe: const [
              {'id': 1, 'nome': 'Alfa'},
              {'id': 2, 'nome': 'Beta'},
            ],
            onSalvaCampo: (riga, c, v) async {
              salvati.add((riga['id'], c, v));
              return {'id': riga['id'], c: v};
            },
          ),
        ),
      ));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Beta'));
      await tester.pump(const Duration(milliseconds: 400)); // il clic singolo attende il doppio clic
      await tester.tap(find.text('Scheda singola'));
      await tester.pumpAndSettle();
      expect(find.text('2 / 2'), findsOneWidget);
      final nome = find.descendant(of: find.bySemanticsLabel('Nome'), matching: find.byType(TextField));
      await tester.tap(nome);
      await tester.enterText(nome, 'Beta bis');
      await tester.testTextInput.receiveAction(TextInputAction.done);
      await tester.pumpAndSettle();
      expect(salvati, [(2, 'nome', 'Beta bis')]);
      expect(find.text('2 / 2'), findsOneWidget); // stessa riga, stessa posizione
      expect(find.text('Beta bis'), findsWidgets);
    });
  });

  group('Patrimonio: SchedaSingola', () {
    late List<String> chiamate;
    late List<Object?> corpi;
    int stato = 200;

    Future<void> apri(WidgetTester tester, {bool consultazione = false}) async {
      tester.view.physicalSize = const Size(1600, 1000);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      chiamate = [];
      corpi = [];
      stato = 200;
      final client = MockClient((r) async {
        chiamate.add('${r.method} ${r.url.path}');
        if (r.body.isNotEmpty) corpi.add(jsonDecode(r.body));
        final p = r.url.path;
        Object corpo;
        if (r.method == 'PUT') {
          if (stato != 200) {
            return http.Response.bytes(utf8.encode(jsonEncode({'detail': {'messaggio': 'Nome: troppo lungo'}})), stato,
                headers: {'content-type': 'application/json'});
          }
          corpo = {'id': 1, 'nome': (jsonDecode(r.body) as Map)['nome'], 'codice': 'A1'};
        } else if (p.endsWith('/tabelle')) {
          corpo = {
            'ambiti': {
              'colonne': [
                {'campo': 'codice', 'etichetta': 'Codice', 'tipo': 'testo', 'sola_lettura': true},
                {'campo': 'nome', 'etichetta': 'Nome', 'tipo': 'testo', 'obbligatoria': true},
              ],
            },
          };
        } else if (p.endsWith('/voci')) {
          corpo = {
            'voci': [
              {'id': 1, 'etichetta': 'A1 – Ravenna'},
            ],
          };
        } else {
          corpo = {
            'riga': {'id': 1, 'nome': 'Ravenna', 'codice': 'A1'},
            'etichetta': 'A1 – Ravenna',
            'etichette': <String, Object>{},
            'collegati': <String, Object>{},
          };
        }
        return http.Response.bytes(utf8.encode(jsonEncode(corpo)), 200, headers: {'content-type': 'application/json'});
      });
      await tester.pumpWidget(Provider<ApiClient>.value(
        value: ApiClient('', client: client),
        child: MaterialApp(
          home: Scaffold(
            body: PermessoScheda(
              soloConsultazione: consultazione,
              child: SchedaSingola(tabella: 'ambiti', id: 1, onScegli: (_) {}),
            ),
          ),
        ),
      ));
      await tester.pumpAndSettle();
    }

    Finder nome() => find.descendant(of: find.bySemanticsLabel('Nome *'), matching: find.byType(TextField));

    testWidgets('Invio salva il campo con PUT, senza ricaricare la scheda', (tester) async {
      await apri(tester);
      expect(find.text('Salva'), findsNothing); // si salva campo per campo
      expect(campo(tester, 'Codice').readOnly, isTrue);
      final etichetta = tester.widget<Text>(find.text('Nome *'));
      expect(etichetta.textAlign, TextAlign.right);
      // un nodo di accessibilità per casella, con la sua etichetta
      final sem = tester.getSemantics(nome());
      expect(sem.label, 'Nome *');
      expect(sem.flagsCollection.isReadOnly, isFalse);
      final letture = chiamate.length;
      await tester.tap(nome());
      await tester.enterText(nome(), 'Ravenna centro');
      await tester.testTextInput.receiveAction(TextInputAction.done);
      await tester.pumpAndSettle();
      expect(chiamate.skip(letture), ['PUT /api/v1/patrimonio/ambiti/1']);
      expect(corpi.last, {'nome': 'Ravenna centro'});
      expect(find.text('Ravenna centro'), findsOneWidget);
    });

    testWidgets('errore 422: messaggio sotto la casella e valore di prima', (tester) async {
      await apri(tester);
      stato = 422;
      await tester.tap(nome());
      await tester.enterText(nome(), 'X');
      await tester.testTextInput.receiveAction(TextInputAction.done);
      await tester.pumpAndSettle();
      expect(find.text('Nome: troppo lungo'), findsOneWidget);
      expect(find.text('Ravenna'), findsOneWidget);
    });

    testWidgets('«Mostra»: sola lettura, nessuna chiamata di modifica', (tester) async {
      await apri(tester, consultazione: true);
      expect(campo(tester, 'Nome *').readOnly, isTrue);
      await tester.tap(nome());
      await tester.enterText(nome(), 'X');
      await tester.testTextInput.receiveAction(TextInputAction.done);
      await tester.pumpAndSettle();
      expect(chiamate.where((c) => c.startsWith('PUT')), isEmpty);
    });
  });
}
