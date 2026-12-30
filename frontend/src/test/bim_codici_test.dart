import 'dart:convert';
import 'dart:typed_data';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/stato/auth_state.dart';
import 'package:atti_pa/ui/bim/bim_page.dart';
import 'package:atti_pa/ui/bim/codici.dart';
import 'package:atti_pa/ui/bim/codici_cerca.dart';
import 'package:atti_pa/ui/bim/codici_confronto.dart';
import 'package:atti_pa/ui/bim/codici_formati.dart';
import 'package:atti_pa/ui/bim/stato_bim.dart';
import 'package:atti_pa/ui/bim/visualizzatore.dart';
import 'package:atti_pa/ui/bim/vista_bim.dart';
import 'package:atti_pa/ui/navigazione.dart';
import 'package:atti_pa/ui/permessi.dart';
import 'package:atti_pa/ui/scarica_tabella.dart';
import 'package:atti_pa/util/scelta_file.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// BIM → Verifica progetto → Codici (25/12/2026) con l'API finta (campi di api/src/routers/bim_codici.py), sul computer e
/// su un telefono largo 360 px.

http.Response _json(Object? corpo, [int stato = 200]) =>
    http.Response.bytes(utf8.encode(jsonEncode(corpo)), stato, headers: {'content-type': 'application/json'});

const _sede = <String, dynamic>{'id': 7, 'codice': '1ABC', 'nome': 'Edificio di prova'};
const _elemento = {'versione': 'v1', 'guid': 'AAAAAAAAAAAAAAAAAAAAAA', 'classe': 'IfcSpace', 'nome': '1-ABC-X01-P00-001', 'codice': '1-ABC-X01-P00-001',
  'piano': 'Piano terra', 'tipo': 'locali', 'modello': 'Architettonico (v1)'}; // fmt: skip
const _fonte = [{'versione': 'v1', 'modello': 'm1', 'titolo': 'Architettonico', 'disciplina': 'architettonico', 'numero': 1}];

Map<String, dynamic> _config() => {
      'formati': [
        {'nome': 'Locale', 'categorie': <String>[], 'ignora_maiuscole': false, 'segmenti': [
          {'nome': 'Ambito', 'regola': 'cifre', 'minimo': 1, 'massimo': 1, 'separatori': '-', 'significato': 'ambito', 'facoltativo': false},
          {'nome': 'Piano', 'regola': 'piano', 'minimo': 3, 'massimo': 3, 'lettere': {'P': 'fuori_terra', 'I': 'interrato'}, 'finali': '05', 'separatori': '',
            'significato': 'piano', 'facoltativo': false},
        ]},
      ],
      'regole': [{'tipo': 'locali', 'classi': ['IfcSpace'], 'campo': 'nome', 'parte': 'tutto', 'formati': ['Locale'], 'obbligatorio': true, 'unico': 'modello'}],
      'piani': [{'codice': 'P00', 'nomi': ['Livello 0']}],
    }; // fmt: skip

class _Server {
  final richieste = <String>[];
  final corpi = <String, Object?>{};
  Map<String, dynamic> config = _config();
  bool configurabile = true;
  bool conElenco = true;

  Map<String, Object?> get tutto => {
        'config': config, 'avvisi': ['Il formato «Locale» è solo di prova'], 'categorie': ['UTA'], 'esempio': _config(), 'configurabile': configurabile,
        'elenchi': {'locali': conElenco ? {'id': 'x', 'tipo': 'locali', 'nome_file': 'locali.xlsx', 'numero_righe': 3, 'creato_il': '2026-12-20T10:00:00',
          'estratto_il': '2026-12-19', 'associazione': <String, Object>{}} : null, 'asset': null},
      }; // fmt: skip

  Future<http.Response> call(http.Request r) async {
    final p = r.url.path.replaceFirst('/api/v1/bim', '');
    final chiave = '${r.method} $p';
    richieste.add('$chiave${r.url.hasQuery ? '?${Uri.decodeQueryComponent(r.url.query)}' : ''}');
    if (r.method != 'GET' && r.body.isNotEmpty) {
      corpi[chiave] = (r.headers['content-type'] ?? '').startsWith('application/json') ? jsonDecode(r.body) : r.body;
    }
    switch (chiave) {
      case 'GET /codici':
        return _json(tutto);
      case 'PUT /codici':
        config = Map<String, dynamic>.from((corpi[chiave]! as Map)['config'] as Map);
        return _json(tutto);
      case 'POST /codici/prova':
        final buono = '${(corpi[chiave]! as Map)['codice']}' == '1-P00';
        return _json({'codice': 'x', 'valido': buono, 'avvisi': <Object>[], 'prove': [
          {'formato': 'Locale', 'valido': buono, 'segmento': buono ? null : 'Piano', 'motivo': buono ? null : '«P12» non va bene: serve l\'ultima 0 o 5',
            'segmenti': [{'nome': 'Ambito', 'testo': '1'}, if (buono) {'nome': 'Piano', 'testo': 'P00'}],
            'attesi': [{'nome': 'Ambito', 'regola': '1 cifra', 'separatori': '-'}, {'nome': 'Piano', 'regola': 'una lettera e 2 cifre', 'separatori': ''}]},
        ]}); // fmt: skip
      case 'GET /modelli':
        final v = {'id': 'v1', 'numero': 1, 'stato': 'pronto', 'creato_il': '2026-12-20T10:00:00'};
        return _json([{'id': 'm1', 'titolo': 'Architettonico', 'disciplina': 'architettonico', 'versioni': [v]}]);
      case 'GET /verifiche':
        return _json([
          _verifica,
          {'id': 'q2', 'tipo': 'dati', 'titolo': 'Ontologia', 'versioni': ['v1'], 'stato': 'pronto', 'riepilogo': {'elementi': 1}, 'creato_il': '2026-12-20T10:00:00'},
        ]);
      case 'POST /codici/controllo':
        return _json({..._verifica, 'modelli': _fonte}, 201);
      case 'GET /verifiche/q1':
        return _json({..._verifica, 'totale': 1, 'esiti': [
          {'chiave': 'k', 'tipo': 'formato errato', 'versione': 'v1', 'guid': 'AAAAAAAAAAAAAAAAAAAAAA', 'classe': 'IfcSpace', 'nome': 'Ripostiglio',
            'motivo': 'nel segmento «Ambito»', 'stato': 'nuovo'}]}); // fmt: skip
      case 'POST /codici/elenchi/leggi':
        return _json({'nome_file': 'nuovo.csv', 'titoli': ['Codice', 'Nome', 'Superficie'], 'totale': 9, 'righe': <Object>[],
          'associazione': {'codice': 'Codice', 'descrizione': null, 'sede': null, 'piano': null, 'scarto': 1, 'dati': [
            {'colonna': 'Superficie', 'campo': 'quantita.NetFloorArea'}]}}); // fmt: skip
      case 'POST /codici/elenchi':
        conElenco = true;
        return _json({'id': 'n'}, 201);
      case 'GET /codici/confronto':
        return _json({'riepilogo': {'solo_modello': 1, 'solo_gestionale': 1, 'diversi': 1, 'uguali': 4}, 'modelli': _fonte, 'note': ['Una nota'], 'righe': [
          {'esito': 'solo_modello', 'codice': '1-P00', 'piano': 'Terra', 'differenze': <Object>[], 'elementi': [_elemento]},
          {'esito': 'solo_gestionale', 'codice': '1-P10', 'descrizione': 'Archivio', 'differenze': <Object>[], 'elementi': <Object>[]},
          {'esito': 'diversi', 'codice': '1-P20', 'differenze': [{'dato': 'Superficie', 'modello': 12, 'gestionale': 20}], 'elementi': [_elemento]},
          {'esito': 'uguali', 'codice': '1-P30', 'differenze': <Object>[], 'elementi': [_elemento]},
        ]}); // fmt: skip
      case 'GET /codici/cerca':
        return _json({'elementi': [_elemento], 'modelli': _fonte, 'codice': '1-ABC-X01-P00-001', 'impianti_cercati': true, 'troncato': false, 'impianti': [
          {'tabella': 'mt_uta', 'riga_id': 3, 'registro': 'UTA', 'scheda': 'manutenzione.uta', 'etichetta': 'UTA 1', 'codice': '1ABC-UTA-001',
            'documenti': [{'id': 5, 'nome': 'libretto.pdf', 'tipo': 'libretto', 'apribile': true}]}]}); // fmt: skip
      case 'GET /codici/impianto':
        return _json({'codice': '1ABC-UTA-001', 'sede': _sede, 'elementi': [_elemento], 'modelli': _fonte, 'modelli_letti': 2});
      case 'GET /api/v1/manutenzione/documenti':
        return _json({'documenti': [{'id': 5, 'nome': 'libretto.pdf', 'tipo': 'libretto', 'presente': true, 'percorso': 'x', 'byte': 10}], 'tipi': <String>[]});
      case 'GET /bim3d/index.html':
        return http.Response('<!doctype html><html></html>', 200);
    }
    return _json(<Object>[]);
  }

  static const _verifica = {'id': 'q1', 'tipo': 'dati', 'titolo': 'Codici: Architettonico (v1)', 'sede_id': 7, 'versioni': ['v1'], 'stato': 'pronto',
    'parametri': {'controllo': 'codici'}, 'creato_il': '2026-12-21T10:00:00', 'riepilogo': {'controllo': 'codici', 'elementi': 12, 'da_correggere': 1,
      'per_tipo': {'formato errato': 1}, 'non_confrontati': {'piani': [{'nome': 'Livello tecnico', 'elementi': 3}], 'categorie': 2, 'sede': 0}}}; // fmt: skip
}

Utente _utente(String permesso) => Utente.daJson({
      'id': 'u1', 'username': 'tecnico', 'nome_completo': 'Tecnico di prova', 'ruoli': <String>[],
      'voci': {for (final s in schedeDi('bim')) s.chiave: permesso},
      'ente': {'codice': 'prova', 'nome': 'Ente di prova', 'moduli': <String>[]},
    }); // fmt: skip


Future<(_Server, StatoBim)> _apri(WidgetTester tester, Widget pagina, {Size misura = const Size(1280, 900), _Server? server, String permesso = 'usa'}) async {
  tester.view.physicalSize = misura;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  addTearDown(PermessoScheda.azzera);
  final s = server ?? _Server();
  final api = ApiClient('http://prova', client: MockClient(s.call));
  final stato = StatoBim()..scegliSede(Map<String, dynamic>.from(_sede));
  await tester.pumpWidget(MultiProvider(
    providers: [
      Provider<ApiClient>.value(value: api),
      ChangeNotifierProvider<AuthState>(create: (_) => AuthState(api)..utente = _utente(permesso)),
      ChangeNotifierProvider<StatoBim>.value(value: stato),
    ],
    child: MaterialApp(key: UniqueKey(), home: Scaffold(body: PermessoScheda(soloConsultazione: permesso == 'mostra', child: pagina))),
  ));
  await tester.pumpAndSettle();
  return (s, stato);
}

Finder _k(String chiave) => find.byKey(ValueKey(chiave));

Future<void> _tocca(WidgetTester tester, Finder f) async {
  await tester.ensureVisible(f);
  await tester.pumpAndSettle();
  await tester.tap(f);
  await tester.pumpAndSettle();
}

void main() {
  for (final (nome, misura) in const [('computer', Size(1280, 900)), ('telefono', Size(360, 760))]) {
    testWidgets('ogni parte si apre ($nome)', (tester) async {
      await _apri(tester, const CodiciBim(), misura: misura);
      for (var i = 0; i < CodiciBim.parti.length; i++) {
        await _tocca(tester, _k('codici-parte-$i'));
        expect(tester.takeException(), isNull, reason: CodiciBim.parti[i]);
      }
      await _tocca(tester, _k('codici-Nuovo formato'));
      expect(tester.takeException(), isNull);
      expect(_k('formato-nome'), findsOneWidget);
    });
  }

  testWidgets('senza regole si comincia dai formati, e si parte dall\'esempio', (tester) async {
    final (s, _) = await _apri(tester, const CodiciBim(), server: _Server()..config = {'formati': <Object>[], 'regole': <Object>[], 'piani': <Object>[]});
    await _tocca(tester, _k('codici-parte-0'));
    expect(find.textContaining('non sono ancora configurati'), findsOneWidget);
    await _tocca(tester, find.text('Vai ai formati'));
    await _tocca(tester, _k('codici-esempio'));
    await _tocca(tester, find.byType(FilledButton).last); // conferma
    expect(s.richieste, contains('PUT /codici'));
    expect(_k('formato-0'), findsOneWidget);
  });

  testWidgets('prova di un codice: il segmento sbagliato si vede subito', (tester) async {
    await _apri(tester, const CodiciBim());
    await _tocca(tester, _k('codici-parte-3'));
    await tester.enterText(_k('codici-prova'), '1-P12');
    await _tocca(tester, _k('codici-prova-vai'));
    expect(tester.widget<Text>(_k('codici-prova-esito')).data, startsWith('Piano: «P12» non va bene'));
    expect(find.text('Ambito: 1 ✓'), findsOneWidget);
    await tester.enterText(_k('codici-prova'), '1-P00');
    await _tocca(tester, _k('codici-prova-vai'));
    expect(tester.widget<Text>(_k('codici-prova-esito')).data, startsWith('Va bene'));
  });

  testWidgets('un formato si modifica, si prova la bozza e si salva', (tester) async {
    final (s, _) = await _apri(tester, const CodiciBim());
    await _tocca(tester, _k('codici-parte-3'));
    await _tocca(tester, find.descendant(of: _k('formato-0'), matching: find.byTooltip('Modifica')));
    await tester.enterText(_k('formato-nome'), 'Locale nuovo');
    FocusManager.instance.primaryFocus?.unfocus();
    await tester.pumpAndSettle();
    await _tocca(tester, _k('formato-segmento'));
    await tester.enterText(find.widgetWithText(TextFormField, 'Nome').last, 'Vano');
    await tester.enterText(find.widgetWithText(TextFormField, 'a').last, '3');
    await tester.enterText(find.widgetWithText(TextFormField, 'Ultimo carattere: anche').last, 'CS');
    final prova = find.descendant(of: find.byType(ModuloFormato), matching: _k('codici-prova'));
    await tester.enterText(prova, '1-P00');
    await _tocca(tester, find.descendant(of: find.byType(ModuloFormato), matching: _k('codici-prova-vai')));
    final bozza = ((s.corpi['POST /codici/prova']! as Map)['config'] as Map)['formati'] as List;
    expect((bozza.first as Map)['nome'], 'Locale nuovo');
    expect(s.richieste, isNot(contains('PUT /codici')));
    await _tocca(tester, _k('modulo-salva'));
    final config = (s.corpi['PUT /codici']! as Map)['config'] as Map;
    final segmenti = ((config['formati'] as List).single as Map)['segmenti'] as List;
    expect(segmenti.last, containsPair('massimo', 3));
    expect(segmenti.last, containsPair('ultimo', 'CS'));
    expect(((config['regole'] as List).single as Map)['formati'], ['Locale nuovo']); // la regola segue il nome
    expect(find.text('Locale nuovo'), findsOneWidget);
  });

  testWidgets('chi non ha «Usa» su Configurazione prova ma non modifica', (tester) async {
    await _apri(tester, const CodiciBim(), server: _Server()..configurabile = false);
    await _tocca(tester, _k('codici-parte-3'));
    expect(_k('codici-prova'), findsOneWidget);
    expect(find.byTooltip('Modifica'), findsNothing);
    expect(_k('codici-Nuovo formato'), findsNothing);
  });

  testWidgets('i piani si associano una riga per volta', (tester) async {
    final (s, _) = await _apri(tester, const CodiciBim());
    await _tocca(tester, _k('codici-parte-3'));
    await _tocca(tester, _k('codici-Associa i piani'));
    await tester.enterText(_k('codici-piani'), 'P00 = Livello 0; Quota 0\nsbagliata');
    await _tocca(tester, _k('modulo-salva'));
    expect(find.textContaining('Riga da correggere: «sbagliata»'), findsOneWidget);
    await tester.enterText(_k('codici-piani'), 'P00 = Livello 0; Quota 0');
    await _tocca(tester, _k('modulo-salva'));
    expect(((s.corpi['PUT /codici']! as Map)['config'] as Map)['piani'], [{'codice': 'P00', 'nomi': ['Livello 0', 'Quota 0']}]);
  });

  testWidgets('controllo: solo le verifiche dei codici, esiti con stato e «vedi nel modello»', (tester) async {
    final (s, stato) = await _apri(tester, const CodiciBim());
    final schede = <String>[];
    stato.vaiA = schede.add;
    expect(_k('controllo-q1'), findsOneWidget);
    expect(_k('controllo-q2'), findsNothing); // ontologia
    expect(find.textContaining('formato errato: 1'), findsOneWidget);
    await _tocca(tester, _k('codici-controlla'));
    await _tocca(tester, _k('modulo-salva'));
    expect(s.corpi['POST /codici/controllo'], {'sede_id': 7, 'versioni': ['v1']});
    expect(find.textContaining('«Livello tecnico» (3)'), findsOneWidget); // ciò che non si è potuto confrontare si dice
    expect(find.text('Locale Ripostiglio'), findsOneWidget);
    await _tocca(tester, _k('esito-k'));
    expect(schede, ['Visualizzatore']);
    expect(stato.aperti.single.versione, 'v1');
    expect(stato.prendiDaMostrare().single['elementi'], [{'versione': 'v1', 'guid': 'AAAAAAAAAAAAAAAAAAAAAA'}]);
  });

  testWidgets('elenco del gestionale: colonne associate, import e differenze', (tester) async {
    elencoDiProva = () async => FileScelto('nuovo.csv', Uint8List.fromList(utf8.encode('Codice;Nome')));
    addTearDown(() => elencoDiProva = null);
    final (s, stato) = await _apri(tester, const CodiciBim(), server: _Server()..conElenco = false);
    stato.vaiA = (_) {};
    await _tocca(tester, _k('codici-parte-1'));
    expect(_k('codici-confronta'), findsNothing);
    await _tocca(tester, _k('codici-carica-elenco'));
    expect(find.textContaining('9 righe'), findsOneWidget);
    await tester.enterText(find.widgetWithText(TextFormField, 'Data dell\'esportazione dal gestionale (gg/mm/aaaa, facoltativa)'), '31/2/2026');
    await _tocca(tester, _k('modulo-salva'));
    expect(find.textContaining('gg/mm/aaaa.'), findsOneWidget);
    await tester.enterText(find.widgetWithText(TextFormField, 'Data dell\'esportazione dal gestionale (gg/mm/aaaa, facoltativa)'), '19/12/2026');
    await _tocca(tester, _k('modulo-salva'));
    final corpo = '${s.corpi['POST /codici/elenchi']}';
    expect(corpo, contains('2026-12-19'));
    expect(corpo, contains('quantita.NetFloorArea'));
    expect(s.richieste.last, 'GET /codici/confronto?sede_id=7&tipo=locali');
    expect(_k('confronto-1-P30'), findsNothing); // gli uguali si vedono solo se richiesti
    expect(find.textContaining('nel modello 12, nel gestionale 20'), findsOneWidget);
    expect(find.text('Una nota'), findsOneWidget);
    await _tocca(tester, _k('codici-esito-uguali'));
    expect(_k('confronto-1-P30'), findsOneWidget);
    expect(_k('confronto-1-P00'), findsNothing);
    expect(tester.widget<ScaricaTabella>(find.byType(ScaricaTabella)).query!(), {'sede_id': '7', 'tipo': 'locali', 'esito': 'uguali'});
  });

  testWidgets('dal codice agli impianti censiti e ai documenti', (tester) async {
    final (s, _) = await _apri(tester, const CodiciBim());
    await _tocca(tester, _k('codici-parte-2'));
    await tester.enterText(_k('codici-cerca'), '1ABC-UTA-001');
    await _tocca(tester, find.byTooltip('Cerca'));
    expect(find.textContaining('UTA: UTA 1'), findsOneWidget);
    await _tocca(tester, _k('impianto-mt_uta-3'));
    expect(s.richieste.last, 'GET /api/v1/manutenzione/documenti?tabella=mt_uta&riga_id=3');
    expect(_k('documento-5'), findsOneWidget);
  });

  testWidgets('elemento scelto nel visualizzatore: codice e documenti', (tester) async {
    final controllo = ControlloVistaBim();
    final (s, stato) = await _apri(tester, VisualizzatoreBim(controllo: controllo));
    stato.apri(const [ModelloAperto(versione: 'v1', modello: 'm1', titolo: 'Architettonico')]);
    await tester.pump();
    controllo.ricevi(const {'tipo': 'pronto'});
    await tester.pump();
    expect(_k('bim-codice-elemento'), findsNothing);
    controllo.ricevi(const {'tipo': 'selezione', 'elementi': [{'versione': 'v1', 'guid': 'AAAAAAAAAAAAAAAAAAAAAA'}]});
    await tester.pump();
    await tester.tap(_k('bim-codice-elemento'));
    await tester.pumpAndSettle();
    expect(s.richieste.last, 'GET /codici/cerca?sede_id=7&guid=AAAAAAAAAAAAAAAAAAAAAA');
    expect(_k('impianto-mt_uta-3'), findsOneWidget);
    await tester.tap(find.text('Chiudi'));
    await tester.pumpAndSettle();
    controllo.ricevi(const {'tipo': 'selezione', 'elementi': <Object>[]});
    await tester.pump();
    expect(_k('bim-codice-elemento'), findsNothing);
  });

  testWidgets('«Vedi nel modello» da un impianto censito porta al visualizzatore con l\'elemento', (tester) async {
    await _apri(tester, const VediNelModello(tabella: 'mt_uta', rigaId: 3));
    await _tocca(tester, _k('vedi-nel-modello'));
    expect(NavigazioneAura.istanza.richiesta!.voce, 'bim');
    expect(NavigazioneAura.istanza.richiesta!.scheda, 'Visualizzatore');
    // la pagina BIM prende i parametri: sede scelta, modello aperto, elemento da evidenziare
    final (s, _) = await _apri(tester, const BimPage(scheda: 'Visualizzatore'));
    expect(tester.widget<Text>(_k('bim-sede')).data, '1ABC – Edificio di prova');
    final controllo = tester.widget<QuadroBim>(find.byType(QuadroBim)).controllo;
    controllo.ricevi(const {'tipo': 'pronto'});
    await tester.pump();
    expect((controllo.ultimo('apri')!['versioni']! as List).single, containsPair('id', 'v1'));
    controllo.ricevi(const {'tipo': 'caricato'});
    await tester.pump();
    expect((controllo.ultimo('evidenzia')!['elementi']! as List).single, {'versione': 'v1', 'guid': 'AAAAAAAAAAAAAAAAAAAAAA'});
    expect(s.richieste, contains('GET /bim3d/index.html'));
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('chi non vede il visualizzatore non ha «Vedi nel modello»', (tester) async {
    await _apri(tester, const VediNelModello(tabella: 'mt_uta', rigaId: 3), permesso: 'inattivo');
    expect(_k('vedi-nel-modello'), findsNothing);
  });

  test('data italiana', () {
    expect(dataIso('1/2/2026'), '2026-02-01');
    expect(dataIso('31/02/2026'), isNull);
    expect(dataIso('ieri'), isNull);
  });
}
