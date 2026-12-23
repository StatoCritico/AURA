import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/permessi.dart';
import 'package:atti_pa/ui/prevenzione_incendi/documento_strategia.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

http.Response _json(Object? corpo, [int stato = 200]) =>
    http.Response(jsonEncode(corpo), stato, headers: {'content-type': 'application/json; charset=utf-8'});

/// Server finto con due edizioni; tiene le richieste di scrittura.
class _Server {
  final scritture = <String>[];
  bool puoFirmare = true;
  final edizioni = <Map<String, dynamic>>[
    {'id': 2, 'anno': 2026, 'revisione': '00', 'codice': 'DS 01', 'stato': 'Bozza', 'congelata': false},
    {'id': 1, 'anno': 2025, 'revisione': '00', 'stato': 'Firmata', 'data_firma': '2025-12-20', 'congelata': true},
  ];

  Future<http.Response> risponde(http.Request r) async {
    final p = r.url.path;
    if (r.method != 'GET') scritture.add('${r.method} $p ${r.body}');
    if (p.endsWith('/strategia/edizioni')) {
      if (r.method == 'POST') {
        final e = {'id': 3, 'anno': jsonDecode(r.body)['anno'], 'stato': 'Bozza', 'congelata': false};
        edizioni.insert(0, e);
        return _json(e, 201);
      }
      return _json({'edizioni': edizioni, 'puo_firmare': puoFirmare});
    }
    if (p.endsWith('/vocabolario')) {
      return _json({
        'segnaposto': [
          {'nome': 'anno', 'descrizione': 'Anno del documento', 'gruppo': 'Documento'},
          {'nome': 'superficie', 'descrizione': 'Superficie', 'gruppo': 'Solo nel testo di una struttura'},
        ],
        'tabelle': [{'nome': 'norme', 'descrizione': 'Norme (elenco)'}],
      });
    }
    if (p.endsWith('/patrimonio/tabelle')) {
      return _json({'pi_strutture': {'nocobase': true, 'colonne': [
        {'campo': 'denominazione', 'etichetta': 'Nome nel documento', 'tipo': 'testo', 'obbligatorio': true},
      ]}});
    }
    if (p.endsWith('/patrimonio/pi_strutture/5')) {
      return _json({'riga': {'id': 5, 'denominazione': 'Ospedale Nord'}, 'etichette': {}, 'collegati': {}});
    }
    if (p.endsWith('/patrimonio/pi_strutture')) return _json({'righe': [], 'etichette': {}, 'totale': 0});
    if (p.endsWith('/voci')) return _json({'voci': []});
    if (p.endsWith('/patrimonio/pi_testi')) {
      return _json({'righe': [
        {'id': 12, 'codice': 'A1', 'titolo': 'Riferimenti', 'livello': 2, 'testo': 'Seconda', 'ordine': 20},
        {'id': 11, 'codice': 'PREMESSE', 'titolo': 'Premesse', 'livello': 1, 'testo': 'Prima', 'ordine': 10},
      ]});
    }
    if (p.endsWith('/controlli')) {
      return _json({'errori': 1, 'controlli': [
        {'gravita': 'errore', 'codice': 'x', 'messaggio': 'A1 «Riferimenti»: l\'importo «1.5.0» è scritto male', 'tabella': 'pi_testi', 'id': 12},
        {'gravita': 'avviso', 'codice': 'y', 'messaggio': 'Ospedale Nord: manca il testo', 'tabella': 'pi_strutture', 'id': 5},
      ]});
    }
    if (p.endsWith('/anteprima')) {
      return _json({
        'intestazione': {'titolo': 'Documento di prova', 'anno': 2026, 'codice': 'DS 01', 'revisione': '00'},
        'blocchi': [
          {'tipo': 'titolo', 'livello': 1, 'testo': 'Premesse'},
          {'tipo': 'paragrafo', 'testo': 'Un **forte** e {{pippo}}'},
          {'tipo': 'elenco', 'voci': [{'marca': '•', 'testo': 'voce'}]},
          {'tipo': 'tabella', 'nome': 'territorio', 'nota': 'Nota', 'colonne': [
            for (final t in ['Ambito', 'Tipologia', 'Nome', 'Stato']) {'titolo': t, 'peso': 2, 'allinea': 'sinistra'},
          ], 'righe': [
            {'stile': 'gruppo', 'celle': ['Gruppo']},
            {'stile': null, 'celle': ['AT', 'Amb.', 'Ambulatori Centro', 'Non allineata']},
          ]},
          {'tipo': 'firma', 'ruolo': 'Il Responsabile', 'nome': 'Ing. Maria Rossi', 'data': null},
        ],
      });
    }
    return _json({});
  }
}

Future<_Server> _apri(WidgetTester tester, {Size misura = const Size(1400, 1000), bool mostra = false, bool rta = true}) async {
  tester.view.physicalSize = misura;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final server = _Server()..puoFirmare = rta;
  await tester.pumpWidget(Provider<ApiClient>.value(
    value: ApiClient('http://prova', client: MockClient(server.risponde)),
    child: MaterialApp(
        home: Scaffold(body: PermessoScheda(soloConsultazione: mostra, child: const DocumentoStrategia()))),
  ));
  await tester.pumpAndSettle();
  return server;
}

Future<void> _scheda(WidgetTester tester, String nome) async {
  await tester.tap(find.widgetWithText(Tab, nome).hitTestable());
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('Edizioni: elenco con lo stato, nuova dalla precedente', (tester) async {
    final server = await _apri(tester);
    expect(find.text('2026 rev. 00 – Bozza'), findsOneWidget);
    expect(find.text('firmata il 20/12/2025'), findsOneWidget);
    expect(find.text('Riapri'), findsOneWidget);
    await tester.tap(find.text('Nuova edizione'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Crea'));
    await tester.pumpAndSettle();
    expect(server.scritture.single, 'POST /api/v1/prevenzione-incendi/strategia/edizioni {"anno":2027,"da":2}');
    expect(find.text('2027 – Bozza'), findsOneWidget);
  });

  testWidgets('Testi: valori e tabelle da elenco, salvataggio, domanda prima di cambiare capitolo', (tester) async {
    final server = await _apri(tester);
    await _scheda(tester, 'Testi');
    TextField campo() => tester.widget<TextField>(find.byKey(const Key('testo-capitolo')));
    expect(campo().controller!.text, 'Prima'); // in ordine, non come arrivano
    await tester.tap(find.text('Valore'));
    await tester.pumpAndSettle();
    expect(find.text('Superficie'), findsNothing); // vale solo per le strutture
    await tester.tap(find.text('Anno del documento'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Tabella'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Norme (elenco)'));
    await tester.pumpAndSettle();
    expect(campo().controller!.text, 'Prima{{anno}}\n[[tabella:norme]]\n');
    await tester.tap(find.text('A1) Riferimenti'));
    await tester.pumpAndSettle();
    expect(find.text('Salvare le modifiche?'), findsOneWidget);
    await tester.tap(find.widgetWithText(FilledButton, 'Salva').last);
    await tester.pumpAndSettle();
    expect(server.scritture.single,
        r'PUT /api/v1/patrimonio/pi_testi/11 {"titolo":"Premesse","testo":"Prima{{anno}}\n[[tabella:norme]]\n"}');
    expect(campo().controller!.text, 'Seconda');
  });

  testWidgets('Le modifiche non salvate restano cambiando sottoscheda', (tester) async {
    await _apri(tester);
    await _scheda(tester, 'Testi');
    await tester.enterText(find.byKey(const Key('testo-capitolo')), 'Nuovo');
    await _scheda(tester, 'Anteprima');
    await _scheda(tester, 'Testi');
    expect(find.text('Nuovo'), findsOneWidget);
    expect(find.text('Modifiche non salvate'), findsOneWidget);
  });

  testWidgets('Controlli: «Vai a correggere» apre il capitolo', (tester) async {
    await _apri(tester);
    await _scheda(tester, 'Controlli');
    expect(find.text('1 errore da correggere, 1 avviso da guardare'), findsOneWidget);
    await tester.tap(find.text('Vai a correggere').first);
    await tester.pumpAndSettle();
    expect(tester.widget<TextField>(find.byKey(const Key('testo-capitolo'))).controller!.text, 'Seconda');
  });

  testWidgets('Controlli: «Vai a correggere» apre la scheda della struttura in una finestra', (tester) async {
    await _apri(tester);
    await _scheda(tester, 'Controlli');
    await tester.tap(find.text('Vai a correggere').last);
    await tester.pumpAndSettle();
    expect(find.text('Adeguamento'), findsOneWidget);
    expect(find.text('Ospedale Nord'), findsWidgets);
    await tester.tap(find.byTooltip('Chiudi'));
    await tester.pumpAndSettle();
    expect(find.text('Adeguamento'), findsNothing);
  });

  testWidgets('Firma: con errori serve la conferma', (tester) async {
    final server = await _apri(tester);
    await tester.tap(find.text('Firma'));
    await tester.pumpAndSettle();
    FilledButton firma() => tester.widget<FilledButton>(find.widgetWithText(FilledButton, 'Firma').last);
    expect(firma().onPressed, isNull);
    await tester.tap(find.byType(Checkbox));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(FilledButton, 'Firma').last);
    await tester.pumpAndSettle();
    expect(server.scritture.single, contains('/edizioni/2/firma'));
    expect(server.scritture.single, contains('"nonostante_errori":true'));
  });

  testWidgets('Chi non è il RTA non vede Firma né Riapri', (tester) async {
    await _apri(tester, rta: false);
    expect(find.text('Firma'), findsNothing);
    expect(find.text('Riapri'), findsNothing);
    expect(find.textContaining('solo il responsabile tecnico antincendio'), findsOneWidget);
  });

  testWidgets('Con «Mostra» niente modifiche né Word', (tester) async {
    final server = await _apri(tester, mostra: true);
    await tester.tap(find.text('Nuova edizione'), warnIfMissed: false);
    await tester.pumpAndSettle();
    expect(find.text('Crea'), findsNothing);
    await _scheda(tester, 'Testi');
    expect(tester.widget<TextField>(find.byKey(const Key('testo-capitolo'))).readOnly, isTrue);
    expect(server.scritture, isEmpty);
  });

  testWidgets('Telefono (400 px): tutte le sottoschede senza sbordamenti', (tester) async {
    await _apri(tester, misura: const Size(400, 844));
    expect(tester.takeException(), isNull);
    final barra = tester.widget<TabBarView>(find.byType(TabBarView)).controller!;
    for (var i = 1; i < 4; i++) {
      barra.animateTo(i);
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull, reason: 'sottoscheda $i');
    }
    expect(find.text('Documento di prova'), findsOneWidget);
    expect(find.text('Ambulatori Centro'), findsOneWidget);
  });
}
