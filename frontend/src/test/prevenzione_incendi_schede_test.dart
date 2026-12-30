import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/stato/auth_state.dart';
import 'package:atti_pa/ui/comuni.dart';
import 'package:atti_pa/ui/patrimonio/griglia.dart';
import 'package:atti_pa/ui/patrimonio/navigazione.dart';
import 'package:atti_pa/ui/patrimonio/pagina_tabella.dart';
import 'package:atti_pa/ui/patrimonio/scheda_singola.dart';
import 'package:atti_pa/ui/permessi.dart';
import 'package:atti_pa/ui/prevenzione_incendi/comuni_pi.dart';
import 'package:atti_pa/ui/prevenzione_incendi/prevenzione_incendi_page.dart';
import 'package:atti_pa/ui/prevenzione_incendi/programma.dart';
import 'package:atti_pa/ui/prevenzione_incendi/riferimenti.dart';
import 'package:atti_pa/ui/prevenzione_incendi/scadenze.dart';
import 'package:atti_pa/ui/prevenzione_incendi/sgsa.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// Prev. incendi dal 23/12/2026: barra e permessi, passaggio da una scheda all'altra, SGSA, Programma, Riferimenti.

const _pi = '/api/v1/prevenzione-incendi';

http.Response _json(Object? corpo) =>
    http.Response(jsonEncode(corpo), 200, headers: {'content-type': 'application/json; charset=utf-8'});

final _risposte = <String, Object>{
  '$_pi/scadenze': {
    'entro': 365,
    'scadenze': [
      {'id': 11, 'sede': '1ABC – Ospedale Nord', 'codice': '68.3.B', 'prossimo_rinnovo': '2026-11-20', 'giorni': -31},
    ],
    'senza_scadenza': [
      {'id': 12, 'sede': '1ABC – Ospedale Nord', 'codice': '74.1.A', 'prossimo_rinnovo': null, 'giorni': null},
    ],
  },
  '$_pi/fasi-2015': {'fasi': []},
  '$_pi/sgsa/squadre': {
    'ospedali': {'strutture': 2, 'squadra': 9, 'compartimento': 20},
    'altre': {'strutture': 1, 'squadra': 1, 'compartimento': 0},
    'totale': {'strutture': 3, 'squadra': 10, 'compartimento': 20},
    'senza_numero': 1,
    'incoerenti': [
      {'id': 5, 'denominazione': 'Ospedale Nord', 'errori': ['di giorno 4 invece di 5', 'di notte 3 invece di 5']},
    ],
  },
  '$_pi/sgsa/piani': {
    'sedi': 3,
    'senza_piano': [{'sede_id': 1, 'sede': '1ABC – Ospedale Nord'}],
    'piani': [
      {'id': 8, 'sede_id': 2, 'sede': '2ABC – Ambulatori Sud', 'revisione': '1', 'data': '2024-12-01', 'atto': null, 'note': null},
    ],
  },
  '$_pi/sgsa/formazione': {
    'anno': null,
    'anni': [2031, 2030],
    'totale': {'edizioni_previste': 43, 'edizioni_svolte': 4, 'costo_previsto': 5600.5, 'costo_sostenuto': 0},
    'tipi': [
      {'tipo': 'Aggiornamento', 'edizioni_previste': 43, 'edizioni_svolte': 4, 'costo_previsto': 5600.5, 'costo_sostenuto': 0},
    ],
  },
  '$_pi/programma/finanziamenti': {
    'finanziamenti': [
      {'id': 1, 'nome': 'Fondo A', 'importo': 1000, 'impegnato': 1300, 'residuo': -300, 'interventi': 3, 'senza_importo': 1},
    ],
    'importo': 1000,
    'impegnato': 1300,
  },
  '$_pi/programma/spese': {
    'anni': [
      {'anno': 2031, 'previsto': 300, 'sostenuto': 0, 'formazione_prevista': 700, 'formazione_sostenuta': 0,
       'totale_previsto': 1000, 'totale_sostenuto': 0},
    ],
  },
  '$_pi/riferimenti/scadenze-legge': {
    'scadenze': [
      {'id': 3, 'tipologia': 'Oltre 25 posti letto', 'percorso': 'Tutti', 'step': 3, 'requisito': 'Terzo step',
       'scadenza': '2027-04-24', 'da_verificare': false, 'giorni': 122},
      {'id': 4, 'tipologia': 'Oltre 25 posti letto', 'percorso': 'Progetto ante 2015', 'step': 4, 'requisito': null,
       'scadenza': '2029-04-24', 'da_verificare': true, 'giorni': 853},
    ],
  },
  '$_pi/fabbisogno': {
    'totali': {'ospedali': 5000, 'territorio': 250.5, 'totale': 5250.5, 'interventi': 3, 'senza_importo': 1},
    'per_scadenza': [
      {'scadenza': '2023-04-24', 'scaduta': true, 'step': [3], 'ospedali': 0, 'territorio': 250.5, 'totale': 250.5, 'interventi': 2, 'senza_importo': 1},
      {'scadenza': '2027-04-24', 'scaduta': false, 'step': [3], 'ospedali': 5000, 'territorio': 0, 'totale': 5000, 'interventi': 1, 'senza_importo': 0},
    ],
    'per_struttura': [
      {'struttura_id': 7, 'struttura': 'Ospedale Nord', 'tipologia': 'Oltre 25 posti letto', 'gruppo': 'Ospedali', 'totale': 5000,
       'interventi': 1, 'per_scadenza': [{'scadenza': '2027-04-24', 'importo': 5000}]},
    ],
    'per_ambito': [{'numero': 1, 'ambito': 'Ambito Nord', 'ospedali': 5000, 'territorio': 250.5, 'totale': 5250.5, 'interventi': 3, 'senza_importo': 1}],
    'stime': [
      {'id': 1, 'anno': 2031, 'voce': 'Terzo step ospedali', 'tipologia': 'Ospedali', 'step': 3, 'importo': 4000, 'attuale': true,
       'calcolato': 5000, 'differenza': 1000},
      {'id': 2, 'anno': 2030, 'voce': 'Stima vecchia', 'tipologia': null, 'step': null, 'importo': 1, 'attuale': false,
       'calcolato': null, 'differenza': null},
    ],
    'senza_importo': [{'id': 9, 'struttura_id': 7, 'struttura': 'Ambulatori Sud', 'descrizione': 'Porte tagliafuoco', 'importo': null}],
    'compresi_altrove': [{'id': 10, 'struttura_id': 7, 'struttura': 'Ospedale Nord', 'descrizione': 'Impianti', 'importo': 900}],
  },
};

late List<Uri> _richieste;

/// Il carattere delle prove è molto largo: con 3000 px le sottoschede stanno nella riga invece che nel selettore.
/// Griglie vuote con una colonna; i riepiloghi da [_risposte].
Future<http.Response> _server(http.Request r) async {
  _richieste.add(r.url);
  final x = _risposte[r.url.path];
  if (x != null) return _json(x);
  if (r.url.path.endsWith('/voci')) return _json({'voci': []});
  if (r.url.path.endsWith('/tabelle')) {
    return _json({
      for (final n in [...schedaDellaTabella.keys, 'sedi'])
        n: {
          'dei_dati': true,
          'colonne': [
            {'campo': 'id', 'etichetta': 'ID', 'tipo': 'intero', 'sola_lettura': true},
            {'campo': 'nome', 'etichetta': 'Nome', 'tipo': 'testo'},
          ],
        },
    });
  }
  if (RegExp(r'/patrimonio/pi_\w+/\d+$|/patrimonio/sedi_attivita_pi/\d+$').hasMatch(r.url.path)) {
    return _json({'riga': {'id': 1, 'nome': 'Riga'}, 'etichetta': 'Riga', 'etichette': {}, 'collegati': {}});
  }
  if (r.url.path.startsWith('/api/v1/patrimonio/')) return _json({'righe': [], 'totale': 0, 'etichette': {}});
  return http.Response('{"detail": "non c\'è"}', 404);
}

Future<void> _apri(WidgetTester tester, Widget pagina, {Size misura = const Size(3000, 1000), Map<String, String>? voci,
    bool navigatore = false}) async {
  tester.view.physicalSize = misura;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  _richieste = [];
  final api = ApiClient('http://prova', client: MockClient(_server));
  await tester.pumpWidget(MultiProvider(
    providers: [
      Provider<ApiClient>.value(value: api),
      if (voci != null)
        ChangeNotifierProvider<AuthState>.value(
          value: AuthState(api)
            ..utente = Utente.daJson({'id': 'u', 'username': 'u', 'ruoli': <String>[], 'ente': {'codice': 'p', 'nome': 'Ente', 'moduli': <String>[]}, 'voci': voci}),
        ),
      if (navigatore) ChangeNotifierProvider(create: (_) => NavigatorePatrimonio()),
    ],
    child: MaterialApp(home: Scaffold(body: pagina)),
  ));
  await tester.pumpAndSettle();
}

BarraSchede _barra(WidgetTester tester) => tester.widget<BarraSchede>(find.byType(BarraSchede));
String _aperta(WidgetTester tester) => _barra(tester).schede[_barra(tester).controller!.index].testo;
List<String> _sottoschede(WidgetTester tester) =>
    [for (final s in tester.widget<BarraSecondaria>(find.byType(BarraSecondaria).first).schede) s.testo];
NavigatorePatrimonio _nav(WidgetTester tester) => tester.element(find.byType(TabBarView).first).read<NavigatorePatrimonio>();

/// Attività soggette come prima scheda visibile: la mappa delle sedi non serve qui.
Map<String, String> _voci(Map<String, String> diverse) => {
      for (final k in ['adeguamento', 'attivita', 'scadenze', 'elenco', 'squadra', 'programma', 'documento', 'riferimenti'])
        'prevenzione_incendi.$k': 'usa',
      'prevenzione_incendi.sedi': 'inattivo',
      for (final e in diverse.entries) 'prevenzione_incendi.${e.key}': e.value,
    };

void main() {
  setUp(PermessoScheda.azzera);

  testWidgets('Barra: otto schede, ognuna con il suo permesso', (tester) async {
    await _apri(tester, const PrevenzioneIncendiPage(), voci: _voci({'programma': 'inattivo'}));
    expect([for (final s in PrevenzioneIncendiPage.voci) s.testo], [
      'Sedi', 'Adeguamento', 'Attività soggette', 'Documenti VVF', 'SGSA', 'Programma e risorse', 'Documento di strategia', 'Riferimenti', //
    ]);
    expect([for (final s in _barra(tester).schede) s.testo],
        ['Adeguamento', 'Attività soggette', 'SGSA', 'Documento di strategia', 'Riferimenti']);
  });

  testWidgets('Attività soggette: compare con almeno una delle tre, le sottoschede seguono il loro permesso', (tester) async {
    await _apri(tester, const PrevenzioneIncendiPage(), voci: _voci({
      'adeguamento': 'inattivo', 'attivita': 'inattivo', 'scadenze': 'mostra', 'elenco': 'usa', 'squadra': 'inattivo', //
      'programma': 'inattivo', 'documento': 'inattivo', 'riferimenti': 'inattivo',
    }));
    expect([for (final s in _barra(tester).schede) s.testo], ['Attività soggette']);
    expect(_sottoschede(tester), ['Scadenze', 'Elenco DPR 151']);
    expect(soloConsultazione(tester.element(find.byType(ScadenzeAntincendio))), isTrue);
    // chi non vede le attività non le apre dalle scadenze
    expect(tester.widget<ListTile>(find.byType(ListTile).first).onTap, isNull);
    await tester.tap(find.text('Elenco DPR 151'));
    await tester.pumpAndSettle();
    expect(soloConsultazione(tester.element(find.byType(GrigliaPatrimonio))), isFalse);
  });

  testWidgets('Senza nessuna delle tre, Attività soggette non compare', (tester) async {
    await _apri(tester, const PrevenzioneIncendiPage(),
        voci: _voci({'attivita': 'inattivo', 'scadenze': 'inattivo', 'elenco': 'inattivo'}));
    expect([for (final s in _barra(tester).schede) s.testo], isNot(contains('Attività soggette')));
  });

  testWidgets('Il navigatore porta alla scheda e alla sottoscheda della tabella', (tester) async {
    await _apri(tester, const PrevenzioneIncendiPage(), voci: _voci({}));
    expect(_aperta(tester), 'Adeguamento');
    _nav(tester).vai('sedi_attivita_pi', filtri: {'sede_id': '7'});
    await tester.pumpAndSettle();
    expect(_aperta(tester), 'Attività soggette');
    expect(_richieste.any((u) => u.path.endsWith('/sedi_attivita_pi') && u.queryParameters['f.sede_id'] == '7'), isTrue);
    for (final e in schedaDellaTabella.entries) {
      _nav(tester).vai(e.key, id: 1);
      await tester.pumpAndSettle();
      expect(_aperta(tester), e.value.$1, reason: e.key);
      if (const ['Adeguamento', 'Documento di strategia'].contains(e.value.$1)) continue; // le loro pagine sono altrove
      expect(tester.widget<PaginaTabella>(find.byType(PaginaTabella)).tabella, e.key);
      expect(find.byType(SchedaSingola), findsOneWidget, reason: e.key);
      expect(_nav(tester).richiesta, isNull, reason: 'la griglia consuma la richiesta di ${e.key}');
    }
  });

  testWidgets('Il navigatore non fa nulla se la scheda non si vede', (tester) async {
    await _apri(tester, const PrevenzioneIncendiPage(), voci: _voci({'squadra': 'inattivo', 'elenco': 'inattivo'}));
    for (final t in ['pi_sgsa', 'pi_attivita', 'sconosciuta']) {
      _nav(tester).vai(t, id: 1);
      await tester.pumpAndSettle();
      expect(_aperta(tester), 'Adeguamento', reason: t);
    }
  });

  testWidgets('Pulsante in alto a destra: con «Usa» su almeno una scheda; dopo l\'importazione la pagina si rilegge', (tester) async {
    final pagina = PrevenzioneIncendiPage(azione: (ricarica) => TextButton(onPressed: ricarica, child: const Text('Importa')));
    await _apri(tester, pagina, voci: _voci({'adeguamento': 'inattivo'}));
    int letture() => _richieste.where((u) => u.path.endsWith('/patrimonio/sedi_attivita_pi')).length;
    expect(letture(), 1);
    await tester.tap(find.text('Importa'));
    await tester.pumpAndSettle();
    expect(letture(), 2);
    await tester.pumpWidget(const SizedBox());
    await _apri(tester, pagina, voci: _voci({}), misura: const Size(400, 850));
    expect(find.text('Importa'), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
    await _apri(tester, pagina, voci: {for (final k in _voci({}).keys) k: k.endsWith('.sedi') ? 'inattivo' : 'mostra'});
    expect(find.text('Importa'), findsNothing);
  });

  testWidgets('Scadenze: il clic apre l\'attività; elenco di quelle senza scadenza', (tester) async {
    await _apri(tester, const PrevenzioneIncendiPage(), voci: _voci({'adeguamento': 'inattivo'}));
    await tester.tap(find.text('Scadenze'));
    await tester.pumpAndSettle();
    expect(find.text('Senza scadenza (1)'), findsOneWidget);
    await tester.tap(find.text('1ABC – Ospedale Nord – attività 74.1.A'));
    await tester.pumpAndSettle();
    expect(tester.widget<PaginaTabella>(find.byType(PaginaTabella)).tabella, 'sedi_attivita_pi');
    expect(_richieste.any((u) => u.path.endsWith('/sedi_attivita_pi/12')), isTrue);
  });

  testWidgets('SGSA: totali, composizione che non torna, piani e formazione per anno', (tester) async {
    await _apri(tester, const SgsaAntincendio(), navigatore: true);
    expect(_sottoschede(tester),
        ['Squadre e CGE', 'Calcolo squadra', 'Addetti', 'Formazione ed esercitazioni', 'Piani di emergenza', 'Eventi']);
    expect(find.textContaining('di giorno 4 invece di 5, di notte 3 invece di 5'), findsOneWidget);
    expect(find.text('Ospedali'), findsOneWidget);
    expect(find.text('1 struttura senza il numero di addetti.'), findsOneWidget);
    await tester.tap(find.text('Piani di emergenza'));
    await tester.pumpAndSettle();
    expect(find.text('Sedi soggette a SGSA senza piano: 1 su 3'), findsOneWidget);
    expect(find.textContaining('quando si rivede il documento di strategia'), findsOneWidget);
    await tester.tap(find.text('Formazione ed esercitazioni'));
    await tester.pumpAndSettle();
    expect(find.text('5.600,50 €'), findsNWidgets(2));
    await tester.tap(find.byKey(const ValueKey('anno-formazione')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Anno 2030').last);
    await tester.pumpAndSettle();
    expect(_richieste.any((u) => u.path == '$_pi/sgsa/formazione' && u.queryParameters['anno'] == '2030'), isTrue);
    expect(_richieste.any((u) => u.path.endsWith('/patrimonio/pi_formazione') && u.queryParameters['f.anno'] == '2030'), isTrue);
  });

  testWidgets('Programma: fabbisogno con le stime dell\'ultimo anno, finanziamenti e spese', (tester) async {
    await _apri(tester, const ProgrammaAntincendio(), navigatore: true, misura: const Size(3000, 1400));
    expect(find.textContaining('5.250,50 € per 3 interventi'), findsOneWidget);
    expect(find.text('24/04/2023 (scaduta)'), findsOneWidget);
    expect(find.text('+1.000 €'), findsOneWidget);
    expect(find.text('Stima vecchia'), findsNothing);
    expect(find.text('Ambulatori Sud: Porte tagliafuoco'), findsOneWidget);
    expect(find.textContaining('Non sommati 1 interventi'), findsOneWidget);
    await tester.tap(find.text('Finanziamenti'));
    await tester.pumpAndSettle();
    expect(find.text('-300 €'), findsOneWidget);
    await tester.tap(find.text('Spese SGSA'));
    await tester.pumpAndSettle();
    expect(find.text('1.000 €'), findsOneWidget);
    expect(find.text('700 €'), findsOneWidget);
  });

  testWidgets('Riferimenti: prossime scadenze con quelle da verificare; gruppo in carica o tutti', (tester) async {
    await _apri(tester, const RiferimentiAntincendio(), navigatore: true);
    expect(find.textContaining('24/04/2027 (tra 122 giorni)'), findsOneWidget);
    expect(find.descendant(of: find.widgetWithText(RigaApribile, '24/04/2029 (tra 853 giorni): Oltre 25 posti letto, Progetto ante 2015, step 4. Da verificare'),
        matching: find.byIcon(Icons.warning_amber_outlined)), findsOneWidget);
    await tester.tap(find.text('Gruppo di lavoro'));
    await tester.pumpAndSettle();
    expect(_richieste.last.queryParameters['f.al'], '_vuoto');
    await tester.tap(find.text('Tutti'));
    await tester.pumpAndSettle();
    expect(_richieste.last.queryParameters.containsKey('f.al'), isFalse);
  });

  for (final (nome, pagina) in const [
    ('SGSA', SgsaAntincendio()),
    ('Programma', ProgrammaAntincendio()),
    ('Riferimenti', RiferimentiAntincendio()),
    ('Attività soggette', AttivitaSoggette()),
  ]) {
    testWidgets('$nome a 400 px: tutte le sottoschede senza sbordare', (tester) async {
      await _apri(tester, pagina, navigatore: true, misura: const Size(400, 850));
      final n = tester.widget<BarraSecondaria>(find.byType(BarraSecondaria).first).schede.length;
      for (var i = 0; i < n; i++) {
        tester.widget<BarraSecondaria>(find.byType(BarraSecondaria).first).controller!.animateTo(i);
        await tester.pumpAndSettle();
        expect(tester.takeException(), isNull, reason: '$nome $i');
      }
    });
  }
}
