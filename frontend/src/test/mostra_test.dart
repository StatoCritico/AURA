import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/stato/auth_state.dart';
import 'package:atti_pa/ui/comuni.dart';
import 'package:atti_pa/ui/patrimonio/patrimonio_page.dart';
import 'package:atti_pa/ui/permessi.dart';
import 'package:atti_pa/ui/strumenti/strumenti_page.dart';
import 'package:atti_pa/util/scelta_file.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

http.Response _json(Object corpo, [int stato = 200]) =>
    http.Response.bytes(utf8.encode(jsonEncode(corpo)), stato, headers: {'content-type': 'application/json'});

/// «Mostra» = sola consultazione in tutte le schede (decisione dell'utente dell'1/12/2026): i
/// pulsanti di modifica e di esportazione restano visibili ma disattivati, con il suggerimento
/// «Solo consultazione: permesso Mostra»; filtri, ricerca, cambio di vista e «Guida» funzionano.
void main() {
  tearDown(PermessoScheda.azzera);

  group('meccanismo', () {
    Future<List<String>> prova(WidgetTester tester, {required bool consultazione}) async {
      final fatti = <String>[];
      await tester.pumpWidget(MaterialApp(
        home: Scaffold(
          body: PermessoScheda(
            soloConsultazione: consultazione,
            child: Builder(
              builder: (context) => Column(children: [
                const TextField(key: Key('filtro')),
                AzioneModifica(child: FilledButton(onPressed: () => fatti.add('salva'), child: const Text('Salva'))),
                TextButton(onPressed: () => fatti.add('vista'), child: const Text('Scheda singola')),
                // una finestra aperta dalla scheda: fuori dal suo albero vale l'ultima scheda toccata
                TextButton(
                  onPressed: () => showDialog<void>(
                    context: context,
                    builder: (c) => AlertDialog(actions: [
                      AzioneModifica(child: FilledButton(onPressed: () => fatti.add('conferma'), child: const Text('Conferma'))),
                    ]),
                  ),
                  child: const Text('Dettagli'),
                ),
                Text('consultazione: ${soloConsultazione(context)}'),
              ]),
            ),
          ),
        ),
      ));
      await tester.enterText(find.byKey(const Key('filtro')), 'Ravenna');
      expect(find.text('Ravenna'), findsOneWidget); // i filtri si usano sempre
      await tester.tap(find.text('Salva'), warnIfMissed: false);
      await tester.tap(find.text('Scheda singola'));
      await tester.tap(find.text('Dettagli'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Conferma'), warnIfMissed: false);
      await tester.pumpAndSettle();
      return fatti;
    }

    testWidgets('con «Mostra» le modifiche sono disattivate, con il suggerimento', (tester) async {
      final fatti = await prova(tester, consultazione: true);
      expect(fatti, ['vista']);
      expect(find.text('consultazione: true'), findsOneWidget);
      expect(find.text('Salva'), findsOneWidget); // visibile
      expect(find.byTooltip(suggerimentoSoloConsultazione), findsWidgets);
    });

    testWidgets('con «Usa» tutto funziona e non c\'è il suggerimento', (tester) async {
      final fatti = await prova(tester, consultazione: false);
      expect(fatti, ['salva', 'vista', 'conferma']);
      expect(find.byTooltip(suggerimentoSoloConsultazione), findsNothing);
    });

    testWidgets('senza permesso (test delle singole pagine, API precedente) si usa tutto', (tester) async {
      var fatto = false;
      await tester.pumpWidget(MaterialApp(
        home: Scaffold(body: AzioneModifica(child: TextButton(onPressed: () => fatto = true, child: const Text('Salva')))),
      ));
      await tester.tap(find.text('Salva'));
      expect(fatto, isTrue);
    });
  });

  group('Patrimonio', () {
    late List<String> chiamate;

    Future<void> apri(WidgetTester tester) async {
      tester.view.physicalSize = const Size(2200, 1200);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      chiamate = [];
      final colonne = [
        {'campo': 'id', 'etichetta': 'ID', 'tipo': 'intero', 'sola_lettura': true, 'obbligatoria': false},
        {'campo': 'nome', 'etichetta': 'Nome', 'tipo': 'testo', 'sola_lettura': false, 'obbligatoria': false},
      ];
      final api = ApiClient('', client: MockClient((r) async {
        chiamate.add('${r.method} ${r.url.path}${r.url.query.isEmpty ? '' : '?${Uri.decodeQueryComponent(r.url.query)}'}');
        final p = r.url.path;
        if (p.endsWith('/tabelle')) {
          return _json({for (final t in ['ambiti', 'comuni', 'sedi', 'padiglioni', 'catasto', 'visure']) t: {'colonne': colonne}});
        }
        if (p.endsWith('/mappa/config')) return _json({'fonti': <Object>[], 'centro': [44.2, 12.1], 'zoom': 9});
        if (p.endsWith('/mappa/sedi')) return _json({'sedi': <Object>[]});
        return _json({
          'righe': [
            {'id': 1, 'nome': 'Ravenna'},
          ],
          'totale': 1,
          'etichette': <String, Object>{},
        });
      }));
      // Ambiti in consultazione («Mostra»), Comuni in uso («Usa»)
      final voci = {for (final v in vociMenu) v.chiave: 'usa'}..['patrimonio.ambiti'] = 'mostra';
      final auth = AuthState(api)
        ..utente = Utente.daJson({
          'id': 'u1', 'username': 'lettore', 'ruoli': <String>[], 'voci': voci,
          'ente': {'codice': 'prova', 'nome': 'Ente', 'moduli': <String>[]},
        });
      await tester.pumpWidget(MultiProvider(
        providers: [Provider<ApiClient>.value(value: api), ChangeNotifierProvider<AuthState>.value(value: auth)],
        child: const MaterialApp(home: Scaffold(body: PatrimonioPage())),
      ));
      await tester.pumpAndSettle();
    }

    testWidgets('scheda «Mostra»: righe, salvataggio ed esportazione disattivati; ricerca e Guida attive', (tester) async {
      await apri(tester);
      await tester.tap(find.text('Ambiti'));
      await tester.pumpAndSettle();
      for (final t in ['Riga', 'Chiudi', 'Salva', 'Scarica']) {
        expect(find.text(t), findsOneWidget, reason: '$t resta visibile');
      }
      expect(find.byTooltip(suggerimentoSoloConsultazione), findsNWidgets(4));
      // il menu delle esportazioni non si apre
      await tester.tap(find.text('Scarica'), warnIfMissed: false);
      await tester.pumpAndSettle();
      expect(find.text('CSV'), findsNothing);
      // ricerca e cambio di vista funzionano
      await tester.enterText(find.widgetWithText(TextField, 'Cerca'), 'Rav');
      await tester.testTextInput.receiveAction(TextInputAction.done);
      await tester.pumpAndSettle();
      expect(chiamate.any((c) => c.startsWith('GET /api/v1/patrimonio/ambiti?') && c.contains('q=Rav')), isTrue);
      await tester.tap(find.text('Scheda singola'));
      await tester.pumpAndSettle();
      expect(find.text('Riga'), findsNothing); // la vista è cambiata
      // la Guida resta attiva
      await tester.tap(find.text(PulsanteGuida.testo));
      await tester.pump();
      expect(ModalitaGuida.attiva.value, isTrue);
      ModalitaGuida.annulla();
      await tester.pumpAndSettle();
      expect(chiamate.where((c) => !c.startsWith('GET')), isEmpty); // nessuna scrittura
    });

    testWidgets('scheda «Usa»: i pulsanti sono attivi', (tester) async {
      await apri(tester);
      await tester.tap(find.text('Comuni'));
      await tester.pumpAndSettle();
      expect(find.text('Salva'), findsOneWidget);
      expect(find.byTooltip(suggerimentoSoloConsultazione), findsNothing);
      await tester.tap(find.text('Scarica'));
      await tester.pumpAndSettle();
      expect(find.text('CSV'), findsOneWidget);
    });
  });

  testWidgets('Strumenti con «Mostra»: niente conversioni né scaricamenti, il formato si sceglie', (tester) async {
    tester.view.physicalSize = const Size(1400, 1600);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final scritture = <String>[];
    final api = ApiClient('http://prova', client: MockClient((r) async {
      if (r.method != 'GET') scritture.add('${r.method} ${r.url.path}');
      return _json({
        'conversioni': [
          {
            'id': 'c1', 'nome_file': 'Delibera.pdf', 'formato': 'odt', 'stato': 'completata',
            'risultato': {'nome': 'Delibera.odt', 'dimensione': 1000, 'pagine': 3, 'pagine_ocr': 0, 'immagini': 0},
          },
        ],
        'max_mb': 20,
      });
    }));
    var scelto = false;
    Future<FileScelto?> scegli(List<String> estensioni) async {
      scelto = true;
      return null;
    }

    // la scheda Da PDF a documento modificabile in consultazione per il gruppo dell'utente
    final voci = {for (final v in vociMenu) v.chiave: 'usa'}..['strumenti.da_pdf'] = 'mostra';
    final auth = AuthState(api)
      ..utente = Utente.daJson({
        'id': 'u1', 'username': 'lettore', 'ruoli': <String>[], 'voci': voci,
        'ente': {'codice': 'prova', 'nome': 'Ente', 'moduli': <String>[]},
      });
    await tester.pumpWidget(MultiProvider(
      providers: [Provider<ApiClient>.value(value: api), ChangeNotifierProvider<AuthState>.value(value: auth)],
      child: MaterialApp(home: Scaffold(body: StrumentiPage(scegli: scegli))),
    ));
    await tester.pumpAndSettle();
    await tester.tap(find.text('OpenDocument (.odt)')); // scelta del formato: si può
    await tester.pump();
    await tester.tap(find.text('Scegli il PDF e converti'), warnIfMissed: false);
    await tester.tap(find.byTooltip('Scarica Delibera.odt'), warnIfMissed: false);
    await tester.tap(find.byTooltip('Elimina la conversione di Delibera.pdf'), warnIfMissed: false);
    await tester.pumpAndSettle();
    expect(scelto, isFalse);
    expect(find.text('Conferma'), findsNothing);
    expect(scritture, isEmpty);
    expect(find.byTooltip(suggerimentoSoloConsultazione), findsNWidgets(4)); // converti, scarica, elimina e «Scarica» della tabella
  });
}
