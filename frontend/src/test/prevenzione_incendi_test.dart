import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/admin/singoli_utenti.dart';
import 'package:atti_pa/ui/prevenzione_incendi/scadenze.dart';
import 'package:atti_pa/ui/prevenzione_incendi/squadra.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

http.Response _json(Object? corpo, [int stato = 200]) =>
    http.Response(jsonEncode(corpo), stato, headers: {'content-type': 'application/json'});

Future<List<String>> _apri(WidgetTester tester, Widget pagina, Future<http.Response> Function(http.Request) server) async {
  tester.view.physicalSize = const Size(1600, 2000);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final richieste = <String>[];
  await tester.pumpWidget(Provider<ApiClient>.value(
    value: ApiClient('http://prova', client: MockClient((r) {
      richieste.add('${r.method} ${r.url.path}${r.url.hasQuery ? '?${r.url.query}' : ''}${r.body.isEmpty ? '' : ' ${r.body}'}');
      return server(r);
    })),
    child: MaterialApp(home: Scaffold(body: pagina)),
  ));
  await tester.pumpAndSettle();
  return richieste;
}

void main() {
  testWidgets('Singoli utenti: «Da gruppo» predefinito, un permesso personale si salva subito; Admin bloccato', (tester) async {
    final voci = <String, String>{'contratti.contratti': 'gruppo', 'energia': 'gruppo'};
    Map<String, dynamic> risposta(String id) => {
          'utente': {'id': id, 'username': id, 'nome_completo': id == 'u1' ? 'Mario Rossi' : 'Amministratore'},
          'gruppo': {'id': 'g', 'codice': id == 'u1' ? 'TECNICI' : 'ADMIN', 'nome': id == 'u1' ? 'Tecnici' : 'Admin'},
          'bloccato': id != 'u1',
          'voci': voci,
          'del_gruppo': {'contratti.contratti': 'mostra', 'energia': 'inattivo'},
          'effettivi': {'contratti.contratti': voci['contratti.contratti'] == 'gruppo' ? 'mostra' : voci['contratti.contratti']},
        };
    final richieste = await _apri(tester, const SingoliUtentiPage(), (r) async {
      if (r.url.path == '/api/v1/amministrazione/utenti') {
        return _json([
          {'id': 'u1', 'username': 'mrossi', 'nome_completo': 'Mario Rossi', 'attivo': true},
          {'id': 'u2', 'username': 'admin', 'nome_completo': 'Amministratore', 'attivo': true},
        ]);
      }
      final id = r.url.pathSegments[4];
      if (r.method == 'PUT') {
        voci.addAll((jsonDecode(r.body)['voci'] as Map).cast<String, String>());
      }
      return _json(risposta(id));
    });
    expect(find.textContaining('Scegli un utente'), findsOneWidget);
    await tester.tap(find.byKey(const Key('utente-mrossi')));
    await tester.pumpAndSettle();
    expect(find.text('Mario Rossi – gruppo Tecnici'), findsOneWidget);
    expect(find.text('Da gruppo (Mostra)'), findsWidgets);
    await tester.tap(find.byKey(const Key('personale-contratti.contratti')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Usa').last);
    await tester.pumpAndSettle();
    expect(richieste.last, 'PUT /api/v1/amministrazione/utenti/u1/voci {"voci":{"contratti.contratti":"usa"}}');
    // l'amministratore: nessun permesso personale
    await tester.tap(find.byKey(const Key('utente-admin')));
    await tester.pumpAndSettle();
    expect(find.textContaining('Nel gruppo Admin tutte le voci sono «Usa»'), findsOneWidget);
    final menu = tester.widget<DropdownButton<String>>(find.byKey(const Key('personale-contratti.contratti')));
    expect(menu.onChanged, isNull);
    expect(find.byKey(const Key('personale-home')), findsNothing); // AURA-Home è di tutti
  });

  testWidgets('Scadenze: scaduti e in scadenza con sede, attività e posizione VVF', (tester) async {
    final richieste = await _apri(tester, const ScadenzeAntincendio(), (r) async => _json({
          'entro': 365,
          'scadenze': [
            {'sede': '1ABC – Ospedale', 'codice': '68.3.B', 'prossimo_rinnovo': '2026-11-20', 'giorni': -31,
             'tipo_permesso': 'SCIA', 'num_pos': '123', 'comando': 'Comando provinciale VVF (FC)'},
            {'sede': '1ABC – Ospedale', 'codice': '74.1.A', 'prossimo_rinnovo': '2027-03-01', 'giorni': 70},
          ],
        }));
    expect(richieste.single, 'GET /api/v1/prevenzione-incendi/scadenze?entro=365');
    expect(find.text('1ABC – Ospedale – attività 68.3.B'), findsOneWidget);
    expect(find.textContaining('scaduto da 31 gg'), findsOneWidget);
    expect(find.textContaining('pos. VVF 123'), findsOneWidget);
    expect(find.textContaining('tra 70 gg'), findsOneWidget);
    expect(find.textContaining('Senza scadenza'), findsNothing); // server senza l'elenco
  });

  testWidgets('Squadra antincendio: scelta la sede, componenti, classi RTV V.11 e attività', (tester) async {
    await _apri(tester, const SquadraAntincendio(), (r) async {
      if (r.url.path == '/api/v1/patrimonio/sedi/voci') {
        return _json({'voci': [{'id': 7, 'etichetta': '1ABC – Ospedale'}]});
      }
      if (r.url.path == '/api/v1/prevenzione-incendi/fasi-2015') {
        return _json({'fasi': [{'articolo': 'art. 2 c. 1', 'fase': 'd', 'descrizione': 'Fase d', 'scadenza': '2027-04-24',
                                'norma': 'L. 152/2026'}]}); // fmt: skip
      }
      if (r.url.path == '/api/v1/patrimonio/pi_sgsa') {
        expect(r.url.queryParameters['f.sede_id'], '7');
        return _json({'righe': [{'id': 1, 'denominazione': 'Ospedale Nord', 'addetti_squadra': 5}], 'totale': 1, 'etichette': {}});
      }
      return _json({
        'sede': {'id': 7}, 'comando_vvf': 'Comando provinciale VVF (FC)',
        'dati': {'altezza_ai': 30.0, 'max_comparto': 6000.0, 'scale_protette': false, 'irai_full': false, 'posti_letto': 300,
                 'num_pos': '123', 'pi_regola_tecnica': 'DM 18/9/2002'},
        'rtv_v11': {'quota': 'HC', 'posti_letto': 'PC'},
        'squadra': {'a': 2.0, 'b': 2.0, 'c': 4.0, 'd': 1.0, 'componenti': 8, 'mancanti': [], 'note': []},
        'struttura_sanitaria': true,
        'siseps': {'anno': 2025, 'posti_letto': 310, 'strutture': ['Ospedale']},
        'attivita': [
          {'codice': '68.3.B', 'stato': 'attiva', 'tipo_permesso': 'SCIA', 'data_scia': '2022-05-10', 'data_rinnovo': null,
           'prossimo_rinnovo': '2027-05-10', 'rinnovo_anni': 5, 'pratiche': [], 'padiglione': null},
        ],
      }); // fmt: skip
    });
    expect(find.textContaining('2027'), findsWidgets); // fasi del DM 19/3/2015
    await tester.tap(find.text('Scegli una sede'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('1ABC – Ospedale').last);
    await tester.pumpAndSettle();
    expect(find.text('Componenti aggiuntivi della squadra: 8'), findsOneWidget);
    expect(find.text('Ospedale Nord: 5 addetti di squadra'), findsOneWidget);
    expect(find.text('3 in meno del calcolo (8).'), findsOneWidget);
    expect(find.textContaining('classe di quota HC, classe per posti letto PC'), findsOneWidget);
    expect(find.textContaining('SISEPS 2025: 310 posti letto'), findsOneWidget);
    expect(find.textContaining('68.3.B – attiva · SCIA del 10/05/2022'), findsOneWidget);
  });
}
