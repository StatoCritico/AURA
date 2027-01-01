import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/bim/cantiere.dart';
import 'package:atti_pa/ui/bim/stato_bim.dart';
import 'package:atti_pa/ui/permessi.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// Dal giornale dei lavori a una segnalazione e ritorno (31/12/2026), su un telefono largo 360 px.
const _sede = {'id': 7, 'codice': '1ABC', 'nome': 'Edificio di prova'};
const _contratto = {'id': 31, 'codice': '26L01', 'titolo': 'Lavori di prova'};

class _Server {
  bool chiusa = true, creata = false;
  Object? corpo;
  final richieste = <String>[];

  Map<String, Object?> get pagina => {
        'id': 'g1', 'progressivo': 1, 'data': '2026-12-22', 'stato': chiusa ? 'chiuso' : 'bozza', 'contratto_id': 31, 'sede_id': 7, 'meteo': 'Sereno',
        'operai': <Object>[], 'mezzi': <Object>[],
        'lavorazioni': [{'testo': 'Tramezzi'}, {'testo': 'Parete con fessura', 'luogo': 'Piano 1'}],
        'annotazioni': <String, Object>{}, 'disposizioni': 'Rifare il giunto', 'rettifiche': <Object>[], 'integra': true,
        'allegati': [{'id': 'a1', 'nome': 'crepa.pdf', 'tipo': 'application/pdf'}], 'avvisi': <Object>[], 'da_completare': <Object>[],
        'segnalazioni': [
          if (creata) {'id': 's9', 'numero': 9, 'titolo': 'Parete con fessura', 'stato': 'In corso', 'parte': 'lavorazioni', 'parte_nome': 'Lavorazione',
            'assegnato_a': 'Impresa', 'scadenza': '2026-12-30', 'testo': 'Parete con fessura'},
        ],
      }; // fmt: skip

  Future<http.Response> call(http.Request r) async {
    final p = r.url.path.replaceFirst('/api/v1/bim', '');
    richieste.add('${r.method} $p${r.url.hasQuery ? '?${r.url.query}' : ''}');
    Object? esito = <String, Object?>{};
    switch ('${r.method} $p') {
      case 'GET /giornale':
        esito = [pagina];
      case 'GET /giornale/g1' || 'PATCH /giornale/g1':
        esito = pagina;
      case 'GET /giornale/g1/segnalazioni/proposta':
        esito = {
          'parte': 'lavorazioni', 'riga': 1, 'allegato_id': null, 'titolo': 'Parete con fessura', 'descrizione': 'Parete con fessura\nDove: Piano 1',
          'contratto': '26L01', 'data': '2026-12-22', 'progressivo': 1, 'sede': _sede, 'versioni': <Object>[],
          'foto': [{'id': 'a1', 'nome': 'crepa.jpg', 'scelta': true}, {'id': 'a2', 'nome': 'altra.jpg', 'scelta': true}],
        }; // fmt: skip
      case 'POST /giornale/g1/segnalazioni':
        corpo = jsonDecode(r.body);
        creata = true;
        esito = {'id': 's9'};
      case 'GET /segnalazioni':
        esito = [{'id': 's9', 'numero': 9, 'titolo': 'Parete con fessura', 'stato': 'In corso', 'tipo': 'Problema', 'origine': 'giornale'}];
      case 'GET /segnalazioni/s9':
        esito = {'id': 's9', 'numero': 9, 'titolo': 'Parete con fessura', 'stato': 'In corso', 'tipo': 'Problema', 'origine': 'giornale', 'sede': _sede,
          'giornale': {'pagina_id': 'g1', 'progressivo': 1, 'data': '2026-12-22', 'parte_nome': 'Lavorazione', 'contratto': _contratto}}; // fmt: skip
    }
    return http.Response.bytes(utf8.encode(jsonEncode(esito)), 200, headers: {'content-type': 'application/json'});
  }
}

Finder _k(String k) => find.byKey(ValueKey(k));

Future<void> _tocca(WidgetTester tester, Finder f) async {
  await tester.ensureVisible(f);
  await tester.pumpAndSettle();
  await tester.tap(f);
  await tester.pumpAndSettle();
}

Future<(_Server, StatoBim)> _apri(WidgetTester tester, {bool chiusa = true, bool mostra = false}) async {
  tester.view.physicalSize = const Size(360, 760);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  addTearDown(PermessoScheda.azzera);
  final s = _Server()..chiusa = chiusa;
  final stato = StatoBim()
    ..scegliSede(Map<String, dynamic>.from(_sede))
    ..scegliContratto(Map<String, dynamic>.from(_contratto));
  await tester.pumpWidget(MultiProvider(
    providers: [
      Provider<ApiClient>.value(value: ApiClient('http://prova', client: MockClient(s.call))),
      ChangeNotifierProvider<StatoBim>.value(value: stato),
    ],
    child: MaterialApp(home: Scaffold(body: PermessoScheda(soloConsultazione: mostra, child: const CantiereBim()))),
  ));
  stato.chiediApertura('giornale', 'g1');
  await tester.pumpAndSettle();
  return (s, stato);
}

void main() {
  testWidgets('da una riga di una pagina chiusa alla segnalazione, e dalla segnalazione al giorno', (tester) async {
    final (s, _) = await _apri(tester);
    expect(find.text('martedì 22 dicembre 2026'), findsOneWidget); // la sottoscheda del giornale è venuta davanti
    expect(_k('pagina-segnalazioni'), findsNothing);
    await _tocca(tester, _k('segnala-lavorazioni-1'));
    expect(s.richieste, contains('GET /giornale/g1/segnalazioni/proposta?parte=lavorazioni&riga=1'));
    expect(find.textContaining('Dal giornale del 22/12/2026, pagina 1'), findsOneWidget);
    expect(tester.widget<TextField>(_k('segnalazione-titolo')).controller!.text, 'Parete con fessura');
    await _tocca(tester, _k('segnala-foto-a2')); // l'altra foto non c'entra
    await tester.tap(_k('modulo-salva'));
    await tester.pumpAndSettle();
    final corpo = s.corpo! as Map;
    expect((corpo['parte'], corpo['riga'], corpo['sede_id'], corpo['tipo']), ('lavorazioni', 1, 7, 'Problema'));
    expect(corpo['foto'], ['a1']);
    expect(s.richieste.where((r) => r.startsWith('PATCH')), isEmpty); // la pagina chiusa non si tocca
    expect(find.text('Segnalazioni aperte da questa pagina (1)'), findsOneWidget);
    expect(find.text('In corso · Lavorazione · Impresa · entro il 30/12/2026'), findsOneWidget);
    ScaffoldMessenger.of(tester.element(_k('pagina-segnalazioni'))).clearSnackBars();
    await tester.pumpAndSettle();
    await _tocca(tester, _k('nata-s9'));
    expect(_k('segnalazione-dettaglio'), findsOneWidget);
    await _tocca(tester, _k('segnalazione-giornale'));
    expect(find.text('martedì 22 dicembre 2026'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('in una bozza modificata prima si salva la pagina', (tester) async {
    final (s, _) = await _apri(tester, chiusa: false);
    await tester.enterText(_k('pagina-disposizioni'), 'Rifare il giunto subito');
    await tester.pumpAndSettle();
    await _tocca(tester, _k('segnala-disposizioni'));
    final salva = s.richieste.indexOf('PATCH /giornale/g1');
    expect(salva, greaterThanOrEqualTo(0));
    expect(s.richieste.indexWhere((r) => r.contains('proposta?parte=disposizioni')), greaterThan(salva));
  });

  testWidgets('«Mostra»: le bandierine si vedono ma sono spente', (tester) async {
    final (s, _) = await _apri(tester, mostra: true);
    await tester.ensureVisible(_k('segnala-lavorazioni-0'));
    await tester.tap(_k('segnala-lavorazioni-0'), warnIfMissed: false);
    await tester.pumpAndSettle();
    expect(s.richieste.where((r) => r.contains('proposta')), isEmpty);
  });

  testWidgets('la stampa: casella spenta in partenza', (tester) async {
    await _apri(tester);
    await _tocca(tester, _k('pagina-indietro'));
    await _tocca(tester, _k('giornale-esporta'));
    expect(tester.widget<CheckboxListTile>(_k('giornale-stampa-segnalazioni')).value, isFalse);
  });
}
