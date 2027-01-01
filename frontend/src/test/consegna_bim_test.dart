import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/bim/consegna.dart';
import 'package:atti_pa/ui/bim/consegna_colonne.dart';
import 'package:atti_pa/ui/bim/consegna_dettaglio.dart';
import 'package:atti_pa/ui/bim/stato_bim.dart';
import 'package:atti_pa/ui/permessi.dart';
import 'package:atti_pa/ui/scarica_tabella.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// BIM → Consegna as built (31/12/2026) con l'API finta (campi di api/src/routers/bim_consegna.py), sul computer e a 360 px.
const _sede = {'id': 7, 'codice': '1ABC', 'nome': 'Edificio di prova'};
const _contratto = {'id': 31, 'codice': '26L01', 'titolo': 'Lavori di prova'};

Map<String, Object?> _colonna(String campo, String titolo, List<String> fonti, {bool obbligatorio = false}) =>
    {'campo': campo, 'titolo': titolo, 'fonti': fonti, 'obbligatorio': obbligatorio, 'esporta': true};

final _config = {
  'locali': [_colonna('codice', 'Codice', ['@codice', 'nome'], obbligatorio: true)],
  'asset': [_colonna('codice', 'Codice', ['@codice', 'codice'], obbligatorio: true), _colonna('marca', 'Marca', ['pset.Pset_ManufacturerTypeInformation.Manufacturer'])],
  'classi_asset': ['IfcFlowMovingDevice'],
  'documenti': [{'chiave': 'manuale', 'nome': 'Manuale', 'classi': <String>[], 'obbligatorio': true}],
}; // fmt: skip

class _Server {
  bool vuoto = false, letta = false;
  String stato = 'in_preparazione';
  int versione = 1;
  final richieste = <String>[];
  final corpi = <String, Object?>{};

  Map<String, Object?> get consegna => {
        'id': 'c1', 'titolo': 'Consegna di prova', 'stato': stato, 'stato_nome': 'x', 'versione': versione, 'sede_id': 7, 'contratto_id': 31, 'sede': _sede, 'contratto': _contratto,
        'versioni': ['v2'], 'modelli': [{'versione': 'v2', 'titolo': 'Impianti', 'numero': 2}], 'locali': letta ? 1 : null, 'asset': letta ? 2 : null,
        'mia': true, 'modificabile': stato == 'in_preparazione', 'passaggi': stato == 'in_preparazione' ? ['consegnata'] : ['accettata', 'respinta', 'in_preparazione'],
        'storico': [{'stato': 'in_preparazione', 'chi': 'tecnico', 'quando': '2026-12-20T10:00:00', 'data': null, 'nota': null}],
        'consegnata_il': stato == 'consegnata' ? '2026-12-30' : null,
        'punti': letta ? {'ok': 1, 'problemi': 1, 'non_eseguito': 1} : null, 'controllata_il': letta ? '2026-12-21T10:00:00' : null, 'controllata_da': 'tecnico',
        'punti_controllo': !letta ? <Object>[] : [
          {'chiave': 'codici', 'nome': 'Codici', 'esito': 'ok', 'sintesi': 'Nessun codice da correggere', 'dettagli': <Object>[], 'numero_dettagli': 0},
          {'chiave': 'dati', 'nome': 'Dati per il gestionale', 'esito': 'problemi', 'sintesi': 'Ci sono dati da completare', 'dettagli': ['Asset, «Matricola»: manca in 1 su 2'], 'numero_dettagli': 1},
          {'chiave': 'ids', 'nome': 'Requisiti IDS', 'esito': 'non_eseguito', 'sintesi': 'Nessuna verifica IDS', 'dettagli': <Object>[], 'numero_dettagli': 0},
        ],
        'riepilogo': !letta ? null : {
          for (final t in ['locali', 'asset'])
            t: {'totale': t == 'asset' ? 2 : 1, 'colonne': [{'campo': 'codice', 'titolo': 'Codice', 'obbligatorio': true, 'presenti': 1, 'mancanti': t == 'asset' ? 1 : 0, 'fonti': {'codice': 1}}]},
        },
        'documenti': [{'id': 'd1', 'nome': 'dico.pdf', 'tipo': 'altro', 'tipo_nome': 'Altro documento', 'copre': {'modo': 'tutto', 'valori': <Object>[]}, 'percorso': 'a/dico.pdf'}],
        'tipi': [{'chiave': 'IfcPump|||', 'nome': 'Pompa', 'classe': 'IfcPump', 'asset': 2, 'attesi': <Object>[]}],
        'tipi_documento': [{'chiave': 'manuale', 'nome': 'Manuale'}, {'chiave': 'altro', 'nome': 'Altro documento'}],
        'mancanti': [{'documento': 'Manuale', 'tipo': 'Pompa', 'chiave_tipo': 'IfcPump|||', 'mancanti': 2, 'asset': 2, 'obbligatorio': true}],
      }; // fmt: skip

  Future<http.Response> call(http.Request r) async {
    final p = r.url.path.replaceFirst('/api/v1/bim', '');
    final chiave = '${r.method} $p';
    richieste.add('$chiave${r.url.hasQuery ? '?${Uri.decodeQueryComponent(r.url.query)}' : ''}');
    if (r.body.isNotEmpty) corpi[chiave] = jsonDecode(r.body);
    Object? esito = <String, Object?>{};
    var codice = 200;
    switch (chiave) {
      case 'GET /consegna':
        esito = {'consegne': vuoto ? <Object>[] : [consegna]};
      case 'GET /consegna/modelli':
        esito = {'altre_fasi': 1, 'modelli': vuoto ? <Object>[] : [
          {'id': 'm1', 'titolo': 'Impianti', 'disciplina': 'meccanico', 'versioni': [
            {'id': 'v2', 'numero': 2, 'creato_il': '2026-12-01T00:00:00'}, {'id': 'v1', 'numero': 1, 'creato_il': '2026-11-01T00:00:00'}]},
        ]}; // fmt: skip
      case 'GET /consegna/config' || 'PUT /consegna/config':
        esito = {'config': _config, 'versione': 3, 'speciali': {'@codice': 'Il codice dei formati', '@locale': 'Il locale'}, 'semplici': {'nome': 'Nome', 'codice': 'Tag'},
          'campi': {'asset': {'codice': 'Codice', 'marca': 'Marca'}, 'locali': {'codice': 'Codice'}}, 'formati_codici': false, 'modificabile': true}; // fmt: skip
      case 'GET /versioni/v2/campi':
        esito = {'pset': {'Pset_Mio': ['Potenza']}, 'quantita': ['NetVolume']};
      case 'POST /consegna' || 'GET /consegna/c1':
        esito = consegna;
      case 'POST /consegna/c1/controlla':
        letta = true;
        versione++;
        esito = consegna;
      case 'POST /consegna/c1/stato':
        stato = 'consegnata';
        versione++;
        esito = consegna;
      case 'GET /consegna/c1/righe':
        esito = {'totale': 2, 'colonne': [{'campo': 'codice', 'titolo': 'Codice'}, {'campo': 'potenza', 'titolo': 'Potenza'}], 'righe': [
          {'guid': 'g1', 'versione': 'v2', 'classe': 'IfcPump', 'valori': {'codice': 'P-1', 'potenza': 1.5}}, {'guid': 'g2', 'versione': 'v2', 'classe': 'IfcPump', 'valori': <String, Object>{}}]}; // fmt: skip
      case 'GET /consegna/c1/confronto':
        esito = {'detail': 'Manca l\'elenco degli asset esportato dal gestionale'};
        codice = 409;
      case 'GET /consegna/c1/impianti':
        esito = {'puo_aprire': true, 'nota': 'Solo dalla classe IFC', 'impianti': [
          {'chiave': 'asset:g9', 'tipo_nome': 'Caldaia', 'descrizione': 'X100', 'ubicazione': 'Piano terra', 'codice_impianto': 'C-1', 'intervento': null, 'adempimenti': [{'regola': 'dico'}]},
          {'chiave': 'asset:g8', 'tipo_nome': 'Ascensore', 'descrizione': 'A', 'intervento': 5, 'adempimenti': <Object>[]}]}; // fmt: skip
    }
    return http.Response.bytes(utf8.encode(jsonEncode(esito)), codice, headers: {'content-type': 'application/json'});
  }
}

Finder _k(String k) => find.byKey(ValueKey(k));

Future<void> _tocca(WidgetTester tester, Finder f) async {
  if (f.evaluate().isEmpty) {
    // l'elenco costruisce solo ciò che è vicino allo schermo
    final elenco = find.byType(Scrollable).first;
    await tester.drag(elenco, const Offset(0, 5000));
    await tester.pumpAndSettle();
    await tester.scrollUntilVisible(f, 200, scrollable: elenco);
  }
  await tester.ensureVisible(f);
  await tester.pumpAndSettle();
  await tester.tap(f);
  await tester.pumpAndSettle();
}

Future<_Server> _apri(WidgetTester tester, Widget pagina, {_Server? server, bool mostra = false, Size misura = const Size(360, 760), bool sede = true}) async {
  tester.view.physicalSize = misura;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  addTearDown(PermessoScheda.azzera);
  final s = server ?? _Server();
  final stato = StatoBim();
  if (sede) stato.scegliSede(Map<String, dynamic>.from(_sede));
  stato.scegliContratto(Map<String, dynamic>.from(_contratto));
  await tester.pumpWidget(MultiProvider(
    providers: [
      Provider<ApiClient>.value(value: ApiClient('http://prova', client: MockClient(s.call))),
      ChangeNotifierProvider<StatoBim>.value(value: stato),
    ],
    child: MaterialApp(home: Scaffold(body: PermessoScheda(soloConsultazione: mostra, child: pagina))),
  ));
  await tester.pumpAndSettle();
  return s;
}

void main() {
  testWidgets('registro vuoto: dice che cosa fare; senza modelli as built la consegna non si crea', (tester) async {
    final s = await _apri(tester, const ConsegnaBim(), server: _Server()..vuoto = true, sede: false);
    expect(find.textContaining('A fine lavori: carica in Modelli'), findsOneWidget);
    expect(s.richieste.first, 'GET /consegna');
  });

  testWidgets('nuova consegna: i modelli as built sono già scelti, poi si controlla ed estrae', (tester) async {
    final s = await _apri(tester, const ConsegnaBim());
    expect(s.richieste.first, 'GET /consegna?sede_id=7');
    await _tocca(tester, _k('consegna-nuova'));
    expect(find.text('Sede: 1ABC – Edificio di prova'), findsOneWidget);
    await _tocca(tester, _k('modulo-salva'));
    final corpo = s.corpi['POST /consegna']! as Map;
    expect((corpo['sede_id'], corpo['contratto_id']), (7, 31));
    expect(corpo['versioni'], ['v2']);
    expect(_k('consegna-dettaglio'), findsOneWidget);
    expect(find.textContaining('Premi «Controlla ed estrai»'), findsOneWidget);
    expect(_k('consegna-stato-consegnata'), findsNothing); // prima i dati
    await _tocca(tester, _k('consegna-controlla'));
    expect(s.corpi['POST /consegna/c1/controlla'], {'versione': 1});
    expect(find.text('Requisiti IDS: non eseguito'), findsOneWidget);
    await _tocca(tester, _k('punto-dati'));
    expect(find.text('Asset, «Matricola»: manca in 1 su 2'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('dettaglio a 360 px: righe con filtro sui dati mancanti, documenti, confronto, impianti', (tester) async {
    final s = await _apri(tester, DettaglioConsegna(id: 'c1', chiudi: () {}), server: _Server()..letta = true);
    await _tocca(tester, _k('consegna-righe'));
    await _tocca(tester, find.text('Asset'));
    expect(find.text('1,5'), findsOneWidget);
    await _tocca(tester, _k('senza-codice'));
    expect(s.richieste.last, 'GET /consegna/c1/righe?tipo=asset&senza=codice');
    await _tocca(tester, _k('consegna-documenti'));
    expect(find.text('Altro documento · per tutta la consegna'), findsOneWidget);
    expect(find.text('Pompa: 2 su 2'), findsOneWidget);
    await _tocca(tester, _k('consegna-confronto'));
    await _tocca(tester, _k('consegna-confronta'));
    expect(_k('consegna-confronto-errore'), findsOneWidget);
    await _tocca(tester, _k('consegna-impianti'));
    await _tocca(tester, _k('consegna-cerca-impianti'));
    expect(tester.widget<CheckboxListTile>(_k('impianto-asset:g8')).onChanged, isNull); // c'è già in Manutenzione
    await _tocca(tester, _k('impianto-asset:g9'));
    await _tocca(tester, _k('consegna-apri-impianti'));
    expect(s.corpi.keys.where((k) => k.endsWith('/impianti')), isEmpty); // niente finché non si conferma
    await tester.enterText(_k('potenza-asset:g9'), '1.150,5');
    await _tocca(tester, _k('modulo-salva'));
    final corpo = s.corpi['POST /consegna/c1/impianti']! as Map;
    expect(corpo['scelti'], [{'chiave': 'asset:g9', 'potenza_kw': 1150.5}]);
    expect(tester.takeException(), isNull);
  });

  testWidgets('consegnare con punti da vedere chiede la conferma', (tester) async {
    final s = await _apri(tester, DettaglioConsegna(id: 'c1', chiudi: () {}), server: _Server()..letta = true);
    await _tocca(tester, _k('consegna-stato-consegnata'));
    expect(find.text('Restano 2 punti da vedere:'), findsOneWidget);
    await _tocca(tester, _k('modulo-salva'));
    expect(s.corpi.containsKey('POST /consegna/c1/stato'), isFalse);
    await _tocca(tester, _k('consegna-conferma-problemi'));
    await _tocca(tester, _k('modulo-salva'));
    expect((s.corpi['POST /consegna/c1/stato']! as Map)['confermo_problemi'], isTrue);
    expect(_k('consegna-controlla'), findsNothing);
    await _tocca(tester, _k('consegna-stato-respinta'));
    await _tocca(tester, _k('modulo-salva'));
    expect(find.text('Scrivi il motivo.'), findsOneWidget);
  });

  testWidgets('«Mostra»: si legge, i pulsanti sono spenti', (tester) async {
    final s = await _apri(tester, DettaglioConsegna(id: 'c1', chiudi: () {}), server: _Server()..letta = true, mostra: true);
    await tester.tap(_k('consegna-controlla'), warnIfMissed: false);
    await tester.pumpAndSettle();
    expect(s.richieste.where((r) => !r.startsWith('GET')), isEmpty);
  });

  testWidgets('colonne: una nuova con una proprietà dei modelli, poi si salva per tutto l\'ente', (tester) async {
    final s = await _apri(tester, const ColonneConsegna());
    expect(find.text('Il codice dei formati, altrimenti Tag'), findsOneWidget);
    expect(find.byType(ScaricaTabella), findsOneWidget);
    expect(_k('colonne-salva'), findsNothing);
    await _tocca(tester, _k('colonna-nuova'));
    await tester.enterText(_k('colonna-titolo'), 'Potenza è (kW)');
    await _tocca(tester, _k('colonna-fonte'));
    await _tocca(tester, find.text('Pset_Mio.Potenza'));
    await _tocca(tester, _k('modulo-salva'));
    expect(_k('colonna-potenza_e_kw'), findsOneWidget);
    await _tocca(tester, _k('colonne-salva'));
    final corpo = s.corpi['PUT /consegna/config']! as Map;
    expect(corpo['versione'], 3);
    expect((corpo['config'] as Map)['asset'], hasLength(3));
    expect(((corpo['config'] as Map)['asset'] as List).last, _colonna('potenza_e_kw', 'Potenza è (kW)', ['pset.Pset_Mio.Potenza']));
    expect(tester.takeException(), isNull);
  });

  testWidgets('nuova consegna senza modelli as built: lo dice', (tester) async {
    final s = await _apri(tester, const ConsegnaBim(), server: _Server()..vuoto = true, misura: const Size(1200, 900));
    await _tocca(tester, _k('consegna-nuova'));
    expect(_k('consegna-senza-modelli'), findsOneWidget);
    await _tocca(tester, _k('modulo-salva'));
    expect(find.text('Serve almeno un modello «As built».'), findsOneWidget);
    expect(s.corpi, isEmpty);
  });

  test('campo dal titolo', () {
    expect(campoDaTitolo('  Città & Zona 2 '), 'citta_zona_2');
    expect(campoDaTitolo('123'), 'campo');
  });
}
