import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/stato/auth_state.dart';
import 'package:atti_pa/ui/bim/bim_page.dart';
import 'package:atti_pa/ui/bim/caricamento.dart';
import 'package:atti_pa/ui/bim/comuni_bim.dart';
import 'package:atti_pa/ui/bim/file_grande.dart';
import 'package:atti_pa/ui/bim/giornale.dart';
import 'package:atti_pa/ui/bim/stato_bim.dart';
import 'package:atti_pa/ui/bim/verifica.dart';
import 'package:atti_pa/ui/bim/verifiche_riquadro.dart';
import 'package:atti_pa/ui/bim/vista_bim.dart';
import 'package:atti_pa/ui/bim/visualizzatore.dart';
import 'package:atti_pa/ui/comuni.dart';
import 'package:atti_pa/ui/navigazione.dart';
import 'package:atti_pa/ui/permessi.dart';
import 'package:atti_pa/ui/scarica_tabella.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// BIM (24/12/2026): ogni scheda con l'API finta (campi di api/src/routers/bim.py e bim_ontologia.py), sul computer e
/// su un telefono largo 360 px.

http.Response _json(Object? corpo, [int stato = 200]) =>
    http.Response.bytes(utf8.encode(jsonEncode(corpo)), stato, headers: {'content-type': 'application/json'});

const _sede = {'id': 7, 'codice': '1ABC', 'nome': 'Edificio di prova', 'comune': 'Comune di prova', 'ambito': 'Nord', 'ambito_id': 1, 'comune_id': 51, 'livello': 'ospedale', 'modelli': 2};

Map<String, Object?> _versione(String id, int numero, [String stato = 'pronto', String? errore]) => {
      'id': id, 'numero': numero, 'nome_file': 'edificio.ifc', 'dimensione': 13002547, 'stato': stato, 'errore': errore,
      'schema_ifc': 'IFC4', 'creato_il': '2026-12-20T10:00:00',
      'statistiche': stato == 'pronto' ? {'elementi': 1200, 'classi': {'IfcWall': 300, 'IfcPipeSegment': 40}, 'avvisi': <String>[]} : null,
    }; // fmt: skip

Map<String, Object?> _modello(String id, String titolo, String disciplina, List<Map<String, Object?>> versioni) => {
      'id': id, 'sede_id': 7, 'sede': '1ABC – Edificio di prova', 'padiglione_id': null, 'padiglione': null, 'contratto_id': null,
      'contratto': null, 'titolo': titolo, 'disciplina': disciplina, 'fase': 'progetto', 'note': null, 'versioni': versioni,
      'ultima_versione': versioni.firstOrNull,
    }; // fmt: skip

/// Server finto con un poco di memoria: le richieste si leggono in [richieste], i corpi in [corpi].
class _Server {
  final richieste = <String>[];
  final corpi = <String, Object?>{};
  final pezzi = <int, List<int>>{};
  String statoConversione = 'pronto';
  int servizio = 200;
  int bloccaPezzo = -1; // pezzo che dà errore una volta
  List<Map<String, Object?>> pagine = [
    {'id': 'g1', 'progressivo': 1, 'data': '2026-12-22', 'stato': 'chiuso', 'meteo': 'Sereno', 'operai': [
      {'impresa': 'Impresa di prova', 'qualifica': 'Operaio', 'numero': 3}], 'mezzi': <Object>[],
      'lavorazioni': [{'testo': 'Tramezzi del primo piano', 'luogo': null, 'elementi': <Object>[]}], 'annotazioni': <String, Object>{},
      'compilato_da': 'Tecnico', 'ruolo_compilatore': 'ispettore_cantiere', 'da_verificare_dl': true, 'integra': true,
      'rettifiche': <Object>[], 'allegati': <Object>[], 'chiuso_da': 'tecnico', 'chiuso_il': '2026-12-22T18:00:00'},
  ]; // fmt: skip

  static const esiti = [
    {'chiave': 'k1', 'tipo': 'rigido', 'distanza_mm': -35.5, 'stato': 'nuovo', 'nota': null, 'segnalazione_id': null,
      'a': {'modello': 0, 'versione': 'v1', 'guid': 'AAAAAAAAAAAAAAAAAAAAAA', 'classe': 'IfcWall', 'nome': 'Parete 1'},
      'b': {'modello': 1, 'versione': 'v3', 'guid': 'BBBBBBBBBBBBBBBBBBBBBB', 'classe': 'IfcPipeSegment', 'nome': 'Tubo 9'}},
    {'chiave': 'k2', 'tipo': 'rigido', 'distanza_mm': -2, 'stato': 'ignorato', 'nota': 'Foro previsto', 'segnalazione_id': null,
      'a': {'modello': 0, 'versione': 'v1', 'guid': 'CCCCCCCCCCCCCCCCCCCCCC', 'classe': 'IfcWall', 'nome': 'Parete 2'},
      'b': {'modello': 1, 'versione': 'v3', 'guid': 'DDDDDDDDDDDDDDDDDDDDDD', 'classe': 'IfcPipeSegment', 'nome': 'Tubo 4'}},
  ]; // fmt: skip

  Map<String, Object?> get segnalazione => {
        'id': 's1', 'guid': 'x', 'numero': 4, 'titolo': 'Tubo che attraversa la parete', 'descrizione': 'Serve un foro',
        'tipo': 'Interferenza', 'stato': 'Aperta', 'priorita': 'Alta', 'assegnato_a': 'Progettista', 'scadenza': '2026-12-01',
        'etichette': ['impianti'], 'versioni': ['v1'], 'origine': 'clash', 'creato_da': 'tecnico', 'creato_il': '2026-12-20T09:00:00',
      }; // fmt: skip

  Future<http.Response> call(http.Request r) async {
    final p = r.url.path.replaceFirst('/api/v1/bim', '');
    final chiave = '${r.method} $p';
    richieste.add('$chiave${r.url.hasQuery ? '?${Uri.decodeQueryComponent(r.url.query)}' : ''}');
    if (r.method != 'GET' && (r.headers['content-type'] ?? '').startsWith('application/json') && r.body.isNotEmpty) {
      corpi[chiave] = jsonDecode(r.body);
    }
    if (p == '/bim3d/index.html') {
      return http.Response(servizio == 200 ? '<!doctype html><html></html>' : 'fermo', servizio);
    }
    switch (chiave) {
      case 'GET /sedi':
        return _json([_sede, if (r.url.queryParameters['con_modelli'] != '1') {..._sede, 'id': 8, 'codice': '2DEF', 'nome': 'Altra sede', 'modelli': 0}]);
      case 'GET /modelli':
        return _json([
          _modello('m1', 'Architettonico', 'architettonico', [_versione('v2', 2, statoConversione), _versione('v1', 1)]),
          _modello('m2', 'Impianti', 'meccanico', [_versione('v3', 1)]),
        ]);
      case 'POST /modelli':
        return _json({'id': 'nuovo'}, 201);
      case 'POST /caricamenti':
        return _json({'id': 'c1', 'pezzo': 8, 'pezzi': 3}, 201);
      case 'POST /modelli/nuovo/versioni' || 'POST /modelli/m1/versioni':
        return _json(_versione('v9', 1, 'in_coda'), 201);
      case 'GET /archivio':
        return _json(r.url.queryParameters['cartella'] == null
            ? {'cartella': '', 'cartelle': ['Progetti'], 'file': <Object>[], 'troncato': false}
            : {'cartella': 'Progetti', 'cartelle': <Object>[], 'file': [{'nome': 'sede.ifc', 'dimensione': 2048}], 'troncato': false}); // fmt: skip
      case 'GET /verifiche':
        return _json([
          {'id': 'q1', 'tipo': 'clash', 'titolo': 'Pareti e tubi', 'sede_id': 7, 'versioni': ['v1', 'v3'], 'stato': 'pronto',
            'parametri': {'tipo': 'rigido'}, 'riepilogo': {'trovati': 2, 'coppie_provate': 900}, 'creato_il': '2026-12-21T10:00:00'},
          {'id': 'q2', 'tipo': 'confronto', 'titolo': 'Versioni', 'sede_id': 7, 'versioni': ['v1', 'v2'], 'stato': 'errore',
            'errore': 'File non leggibile', 'creato_il': '2026-12-21T10:00:00'},
        ]); // fmt: skip
      case 'GET /verifiche/q1':
        return _json({'id': 'q1', 'tipo': 'clash', 'titolo': 'Pareti e tubi', 'versioni': ['v1', 'v3'], 'stato': 'pronto',
          'riepilogo': {'trovati': 2, 'coppie_provate': 900, 'incerte': 3}, 'esiti': esiti, 'totale': 2}); // fmt: skip
      case 'GET /segnalazioni':
        return _json([
          {...segnalazione, 'commenti': 1},
          {...segnalazione, 'id': 's2', 'numero': 3, 'titolo': 'Porta mancante', 'descrizione': null, 'stato': 'Chiusa', 'priorita': null,
            'scadenza': null, 'commenti': 0},
        ]); // fmt: skip
      case 'GET /segnalazioni/s1' || 'PATCH /segnalazioni/s1':
        return _json({...segnalazione, 'contratto': null, 'viste': [{'guid': 'w1', 'perspective_camera': <String, Object>{}}],
          'commenti': [{'id': 'k', 'testo': 'Visto in cantiere', 'autore': 'tecnico', 'data': '2026-12-21T08:00:00'}]}); // fmt: skip
      case 'GET /giornale':
        return _json(pagine);
      case 'GET /giornale/proposta':
        return _json({'da_pagina': 1, 'da_data': '2026-12-22', 'operai': pagine.first['operai'], 'mezzi': <Object>[],
          'compilato_da': 'Tecnico', 'ruolo_compilatore': 'ispettore_cantiere', 'sede_id': 7}); // fmt: skip
      case 'POST /giornale':
        return _json({'id': 'g2', 'progressivo': 2, 'stato': 'bozza', ...corpi[chiave]! as Map, 'avvisi': <Object>[], 'da_completare': <Object>[],
          'allegati': <Object>[], 'rettifiche': <Object>[]}, 201); // fmt: skip
      case 'GET /giornale/g1' || 'POST /giornale/g1/verifica-dl':
        return _json(pagine.first);
      case 'POST /giornale/g1/rettifica':
        return _json({'id': 'g3'}, 201);
      case 'GET /giornale/g3':
        return _json({...pagine.first, 'id': 'g3', 'progressivo': 3, 'stato': 'bozza', 'rettifica_di': 'g1', 'motivo_rettifica': 'Numero sbagliato',
          'da_verificare_dl': false, 'da_completare': ['il ruolo']}); // fmt: skip
      case 'GET /configurazione':
        return _json({
          'impostazioni': {'conversioni_parallele': 1, 'dimensione_massima_mb': 2048, 'ore_caricamenti': 24, 'avviso_aggiornamenti': true},
          'servizio': {'configurato': true, 'raggiungibile': false, 'errore': 'Il servizio BIM non risponde', 'componenti': <String, Object>{}},
          'percorsi': {'radice': '/dati', 'cartella': '/dati/BIM', 'radice_esiste': true, 'esiste': true, 'scrivibile': true,
            'spazio_libero': 1073741824, 'messaggio': null},
          'conversioni': {'in_coda': 1, 'in_corso': 0, 'pronto': 5, 'errore': 0},
        }); // fmt: skip
      case 'GET /configurazione/aggiornamenti' || 'POST /configurazione/aggiornamenti/controlla':
        return _json({'configurato': true, 'controllato_il': '2026-12-24T03:00:00', 'riuscito_il': '2026-12-24T03:00:00', 'errore': null,
          'da_aggiornare': 1, 'componenti': [
            {'pacchetto': '@thatopen/components', 'installata': '3.6.1', 'disponibile': '3.7.0', 'pubblicata_il': '2026-12-20T00:00:00',
              'note': 'https://github.com/ThatOpen/engine_components/releases', 'nuova': true, 'tipo': 'minore', 'incompatibile': <Object>[],
              'insieme': ['@thatopen/fragments']},
            {'pacchetto': 'web-ifc', 'installata': '0.0.81', 'disponibile': '0.0.81', 'nuova': false},
          ]}); // fmt: skip
      case 'GET /ontologia/classi/sistemi':
        return _json([
          {'sistema': 'ifc', 'versione': 'IFC4', 'classi': 900, 'origine': 'incluso'},
          {'sistema': 'ifc', 'versione': 'IFC4X3', 'classi': 1000, 'origine': 'incluso'},
        ]);
      case 'GET /ontologia/classi':
        final padre = r.url.queryParameters['padre'];
        return _json({'sistema': 'ifc', 'versione': 'IFC4X3', 'totale': 1, 'pagina': 1, 'classi': [
          padre == null
              ? {'codice': 'IfcRoot', 'nome': 'IfcRoot', 'nome_it': null, 'padre': null, 'dati': <String, Object>{}, 'figlie': 3}
              : {'codice': 'IfcPump', 'nome': 'IfcPump', 'nome_it': 'Pompa', 'padre': padre, 'dati': <String, Object>{}, 'figlie': 0},
        ]}); // fmt: skip
      case 'GET /ontologia/classi/scheda':
        return _json({'codice': 'IfcPump', 'nome': 'IfcPump', 'nome_it': 'Pompa', 'antenate': ['IfcFlowMovingDevice', 'IfcRoot'],
          'dati': {'tipi': ['CIRCULATOR']}, 'pset': [{'nome': 'Pset_PumpTypeCommon', 'da': 'IfcPump', 'tipo': null,
            'proprieta': [{'nome': 'FlowRateRange', 'modo': 'boundedvalue', 'tipo': 'IfcMassFlowRateMeasure'}]}]}); // fmt: skip
      case 'GET /ontologia/classi-ente':
        Map<String, Object?> c(String id, String codice, String nome, String? padre) => {'id': id, 'codice': codice, 'nome': nome,
              'padre': padre, 'padre_id': padre == null ? null : 'o1', 'classe_ifc_effettiva': 'IfcUnitaryEquipment', 'colore': '#1F77B4',
              'proprieta': [{'id': 'p1', 'pset': 'Pset_X', 'nome': 'Portata', 'tipo': 'numero', 'obbligatoria': true, 'valori': {'minimo': 1}}],
              'ereditate': <Object>[]}; // fmt: skip
        return _json({'classi': [c('o1', 'IMPIANTI', 'Impianti', null), c('o2', 'UTA', 'Unità di trattamento aria', 'IMPIANTI')],
          'relazioni': [{'id': 'r1', 'da': 'UTA', 'tipo': 'parte_di', 'nome': 'parte di', 'a': 'IMPIANTI'}],
          'tipi_relazione': [{'tipo': 'parte_di', 'nome': 'parte di', 'inverso': 'composta da', 'predefinito': true}],
          'riepilogo': {'classi': 2, 'proprieta': 2, 'relazioni': 1}}); // fmt: skip
      case 'GET /ontologia/esito':
        return _json(null);
    }
    if (r.method == 'PUT' && p.startsWith('/caricamenti/c1/')) {
      final n = int.parse(p.split('/').last);
      if (n == bloccaPezzo) {
        bloccaPezzo = -1;
        return _json({'detail': 'Errore momentaneo'}, 503);
      }
      pezzi[n] = r.bodyBytes;
      return _json({'n': n, 'byte': r.bodyBytes.length});
    }
    if (p.endsWith('/patrimonio/padiglioni/voci')) return _json({'voci': <Object>[]});
    if (p.endsWith('/contratti/contratti')) {
      return _json({'contratti': [{'id': 31, 'codice': '26L01', 'oggetto_breve': 'Lavori di prova'}], 'totale': 1});
    }
    if (p.endsWith('/archivi/mcp')) {
      return _json({'server': [{'id': 'x', 'codice': 'bim', 'nome': 'BIM', 'attivo': false, 'url': 'http://mcp-bim:8000/mcp'}]});
    }
    return _json(<String, Object?>{});
  }
}

Utente _utente(String permesso) => Utente.daJson({
      'id': 'u1', 'username': 'tecnico', 'nome_completo': 'Tecnico di prova', 'ruoli': <String>[],
      'voci': {for (final s in schedeDi('bim')) s.chiave: permesso},
      'ente': {'codice': 'prova', 'nome': 'Ente di prova', 'moduli': <String>[]},
    }); // fmt: skip

const _computer = Size(1400, 900);
const _telefono = Size(360, 760);

Future<_Server> _apri(WidgetTester tester, Widget pagina, {Size misura = _computer, _Server? server, String permesso = 'usa'}) async {
  tester.view.physicalSize = misura;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  addTearDown(PermessoScheda.azzera);
  addTearDown(() => CaricamentoBim.corrente.value = null);
  final s = server ?? _Server();
  final api = ApiClient('http://prova', client: MockClient(s.call));
  await tester.pumpWidget(MultiProvider(
    providers: [
      Provider<ApiClient>.value(value: api),
      ChangeNotifierProvider<AuthState>(create: (_) => AuthState(api)..utente = _utente(permesso)),
    ],
    child: MaterialApp(key: UniqueKey(), home: Scaffold(body: pagina)),
  ));
  await tester.pumpAndSettle();
  return s;
}

/// La voce BIM con la sede già scelta, sulla [scheda].
Future<_Server> _bim(WidgetTester tester, String scheda, {Size misura = _computer, _Server? server, String permesso = 'usa'}) {
  NavigazioneAura.istanza.vai('bim', scheda: scheda, parametri: const {'sede': _sede});
  return _apri(tester, BimPage(scheda: scheda), misura: misura, server: server, permesso: permesso);
}

/// Una pagina sola con il suo stato, per provarne i messaggi con il visualizzatore.
Future<(_Server, StatoBim)> _conStato(WidgetTester tester, Widget pagina, {String permesso = 'usa', _Server? server}) async {
  final stato = StatoBim()
    ..scegliSede(Map<String, dynamic>.from(_sede))
    ..apri(const [ModelloAperto(versione: 'v1', modello: 'm1', titolo: 'Architettonico', disciplina: 'architettonico', numero: 1)]);
  final s = await _apri(tester, ChangeNotifierProvider<StatoBim>.value(value: stato,
      child: PermessoScheda(soloConsultazione: permesso == 'mostra', child: pagina)), permesso: permesso, server: server); // fmt: skip
  return (s, stato);
}

/// Testi lunghi chiusi in una colonna sottile (come telefono_test).
void _leggibile(WidgetTester tester) {
  final schiacciati = <String>[];
  void visita(RenderObject o) {
    if (o is RenderParagraph && o.hasSize && o.text.toPlainText().length >= 40 && o.size.width < _telefono.width * 0.4) {
      schiacciati.add('${o.text.toPlainText()} (${o.size.width.round()} px)');
    }
    o.visitChildren(visita);
  }

  visita(tester.binding.rootElement!.renderObject!);
  expect(schiacciati, isEmpty);
}

Future<void> _tocca(WidgetTester tester, Finder f) async {
  await tester.ensureVisible(f);
  await tester.pumpAndSettle();
  await tester.tap(f);
  await tester.pumpAndSettle();
}

Finder _k(String chiave) => find.byKey(ValueKey(chiave));

/// Le tabelle in vista si scaricano: titoli e righe, con le stesse colonne ([titoli] raccoglie quelle non vuote).
Future<void> scaricabili(WidgetTester tester, Set<String> titoli) async {
  for (final t in tester.widgetList<ScaricaTabella>(find.byType(ScaricaTabella))) {
    final righe = await t.righe!();
    for (final r in righe) {
      expect(r.length, t.intestazioni!.length, reason: t.titolo);
    }
    if (righe.isNotEmpty) titoli.add(t.titolo);
  }
}

void main() {
  test('misura di un\'interferenza in parole', () {
    String m(String tipo, num? d, [bool circa = false]) => misuraClash({'tipo': tipo, 'distanza_mm': d, 'approssimata': circa});
    expect([m('rigido', -100), m('distanza', 35), m('distanza', 0), m('rigido', -12.5, true), m('duplicati', 0), m('rigido', null)],
        ['si compenetrano di 100 mm', 'a 35 mm', 'si toccano', 'si compenetrano di circa 12,5 mm', 'sono uno sull\'altro', '']);
  });

  test('le schede della pagina sono quelle di vociMenu', () {
    expect([for (final v in BimPage.voci) v.$2], [for (final s in schedeDi('bim')) s.etichetta]);
  });

  for (final (nome, misura) in [('computer', _computer), ('telefono 360 px', _telefono)]) {
    testWidgets('ogni scheda e sottoscheda si apre ($nome)', (tester) async {
      final titoli = <String>{};
      for (final v in BimPage.voci) {
        await _bim(tester, v.$2, misura: misura);
        expect(tester.takeException(), isNull, reason: v.$2);
        await scaricabili(tester, titoli);
        if (misura == _telefono) _leggibile(tester);
        final sotto = switch (v.$2) { 'Modelli' => 3, 'Cantiere e BCF' => 2, 'ACDat' => 5, 'Configurazione' => 6, _ => 0 };
        for (var i = 1; i < sotto; i++) {
          tester.widget<BarraSchede>(find.byType(BarraSchede).last).controller!.animateTo(i);
          await tester.pumpAndSettle();
          expect(tester.takeException(), isNull, reason: '${v.$2} $i');
          await scaricabili(tester, titoli);
          if (misura == _telefono) _leggibile(tester);
        }
      }
      expect(titoli, containsAll(['Sedi con i modelli', 'Modelli BIM', 'Verifiche dei modelli', 'Segnalazioni BCF', 'Classi dell\'ente']));
    });
  }

  testWidgets('la sede si sceglie una volta, si vede in alto e si cambia da ogni scheda', (tester) async {
    final s = await _apri(tester, const BimPage());
    expect(find.text('Nessuna sede scelta'), findsOneWidget);
    await tester.tap(_k('bim-con-modelli'));
    await tester.pumpAndSettle();
    expect(s.richieste.last, 'GET /sedi?con_modelli=1');
    await tester.tap(_k('bim-sede-7'));
    await tester.pumpAndSettle();
    expect(tester.widget<Text>(_k('bim-sede')).data, '1ABC – Edificio di prova');
    await tester.tap(find.byType(Tab).at(1));
    await tester.pumpAndSettle();
    expect(s.richieste, contains('GET /modelli?sede_id=7'));
    await tester.tap(_k('bim-cambia-sede'));
    await tester.pumpAndSettle();
    await tester.tap(_k('bim-sede-8'));
    await tester.pumpAndSettle();
    expect(tester.widget<Text>(_k('bim-sede')).data, '2DEF – Altra sede');
    expect(s.richieste, contains('GET /modelli?sede_id=8'));
  });

  testWidgets('elenco delle sedi: comune, ospedali, distretto e territorio; il pulsante solo se ci sono modelli', (tester) async {
    final s = await _apri(tester, const BimPage());
    expect(find.descendant(of: _k('bim-sede-7'), matching: find.byTooltip('Apri i modelli della sede')), findsOneWidget);
    expect(find.descendant(of: _k('bim-sede-8'), matching: find.byTooltip('Apri i modelli della sede')), findsNothing);
    expect(find.descendant(of: _k('bim-sede-8'), matching: find.text('Modelli non presenti')), findsOneWidget);
    await tester.tap(_k('bim-livello-distretto'));
    await tester.pumpAndSettle();
    expect(s.richieste.last, 'GET /sedi?livelli=ospedale,territorio');
    await tester.tap(_k('bim-livello-territorio'));
    await tester.pumpAndSettle();
    expect(s.richieste.last, 'GET /sedi?livelli=ospedale');
    await tester.tap(_k('bim-livello-distretto'));
    await tester.tap(_k('bim-livello-territorio'));
    await tester.pumpAndSettle();
    await tester.tap(find.byWidgetPredicate((w) => w is SceltaBim && w.etichetta == 'Comune'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Comune di prova').last);
    await tester.pumpAndSettle();
    expect(s.richieste.last, 'GET /sedi?comune=51');
  });

  group('Modelli', () {
    testWidgets('si rilegge da solo finché una conversione è in corso, poi no', (tester) async {
      final server = _Server()..statoConversione = 'in_corso';
      await _bim(tester, 'Modelli', server: server);
      int letture() => server.richieste.where((r) => r.startsWith('GET /modelli?')).length;
      expect(find.text('Conversione in corso'), findsOneWidget);
      expect(letture(), 1);
      await tester.pump(const Duration(seconds: 6));
      await tester.pumpAndSettle();
      expect(letture(), 2);
      server.statoConversione = 'pronto';
      await tester.pump(const Duration(seconds: 6));
      await tester.pumpAndSettle();
      expect(letture(), 3);
      expect(find.text('Conversione in corso'), findsNothing);
      await tester.pump(const Duration(minutes: 1));
      expect(letture(), 3);
    });

    testWidgets('caricamento a pezzi: byte giusti, un pezzo si riprova, poi la versione', (tester) async {
      CaricamentoBim.pausa = Duration.zero;
      final byte = Uint8List.fromList(List.generate(20, (i) => i));
      final letti = <(int, int)>[];
      fileGrandeDiProva = () async => FileGrande(nome: 'Edificio A.ifc', dimensione: 20, leggi: (da, a) async {
            letti.add((da, a));
            return Uint8List.sublistView(byte, da, a);
          });
      final server = _Server()..bloccaPezzo = 1;
      await _bim(tester, 'Modelli', server: server);
      await tester.tap(_k('bim-nuovo-modello'));
      await tester.pumpAndSettle();
      await tester.tap(_k('modello-file'));
      await tester.pumpAndSettle();
      expect(tester.widget<TextField>(_k('modello-titolo')).controller!.text, 'Edificio A');
      await tester.tap(_k('modulo-salva'));
      await tester.pumpAndSettle();
      expect(server.corpi['POST /modelli'], containsPair('sede_id', 7));
      expect(server.corpi['POST /caricamenti'], {'nome': 'Edificio A.ifc', 'dimensione': 20});
      expect(letti, [(0, 8), (8, 16), (16, 20)]); // a fette, mai tutto insieme
      expect([for (final n in [0, 1, 2]) ...server.pezzi[n]!], byte);
      expect(server.richieste.where((r) => r == 'PUT /caricamenti/c1/1'), hasLength(2));
      expect(server.corpi['POST /modelli/nuovo/versioni'], {'caricamento_id': 'c1'});
      expect(find.textContaining('la conversione parte da sola'), findsOneWidget);
    });

    testWidgets('annulla: niente altri pezzi, niente versione, i pezzi si tolgono', (tester) async {
      final attesa = Completer<void>();
      fileGrandeDiProva = () async => FileGrande(nome: 'b.ifc', dimensione: 24, leggi: (da, a) async {
            if (da == 8) await attesa.future;
            return Uint8List(a - da);
          });
      final server = await _bim(tester, 'Modelli');
      await tester.tap(_k('bim-azioni-m1'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Nuova versione dal computer'));
      await tester.pumpAndSettle();
      await tester.tap(_k('modulo-salva')); // la nota è facoltativa
      await tester.pumpAndSettle();
      expect(find.textContaining('(33%)'), findsOneWidget);
      await tester.tap(find.widgetWithText(TextButton, 'Annulla'));
      attesa.complete();
      await tester.pumpAndSettle();
      expect(server.pezzi.keys, [0]);
      expect(server.richieste, contains('DELETE /caricamenti/c1'));
      expect(server.corpi.keys, isNot(contains('POST /modelli/m1/versioni')));
      expect(_k('caricamento'), findsNothing);
    });

    testWidgets('dall\'archivio: si entra nelle cartelle e si manda il percorso', (tester) async {
      final server = await _bim(tester, 'Modelli');
      await tester.tap(_k('bim-azioni-m1'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Nuova versione dall\'archivio'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Progetti'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('sede.ifc'));
      await tester.pumpAndSettle();
      await tester.enterText(_k('versione-nota'), ' Spostati i tramezzi ');
      await tester.tap(_k('modulo-salva'));
      await tester.pumpAndSettle();
      expect(server.corpi['POST /modelli/m1/versioni'], {'percorso': 'Progetti/sede.ifc', 'nota': 'Spostati i tramezzi'});
    });

    testWidgets('più modelli insieme nel visualizzatore', (tester) async {
      await _bim(tester, 'Modelli');
      await _tocca(tester, _k('bim-scegli-m1'));
      await _tocca(tester, _k('bim-scegli-m2'));
      expect(find.text('2 modelli scelti'), findsOneWidget);
      await tester.tap(_k('bim-apri-insieme'));
      await tester.pumpAndSettle();
      expect(_k('vista-bim'), findsOneWidget);
      final inviato = tester.widget<QuadroBim>(find.byType(QuadroBim)).controllo.ultimo('apri')!;
      expect([for (final v in inviato['versioni']! as List) (v as Map)['id']], ['v2', 'v3']);
      expect((inviato['modo'], inviato['permesso'], inviato['sede_id']), ('visualizzatore', 'usa', 7));
    });

    testWidgets('con «Mostra» si guarda e si apre, non si carica né si scarica', (tester) async {
      final server = await _bim(tester, 'Modelli', permesso: 'mostra');
      await tester.tap(_k('bim-nuovo-modello'), warnIfMissed: false);
      await tester.pumpAndSettle();
      expect(_k('modulo-salva'), findsNothing);
      await tester.tap(_k('bim-riconverti-v2'), warnIfMissed: false);
      await tester.pumpAndSettle();
      expect(server.richieste.where((r) => !r.startsWith('GET')), isEmpty);
      await _tocca(tester, _k('bim-apri-v2'));
      final inviato = tester.widget<QuadroBim>(find.byType(QuadroBim)).controllo.ultimo('apri')!;
      expect(inviato['permesso'], 'mostra');
    });
  });

  group('Visualizzatore', () {
    testWidgets('servizio fermo: il riquadro dice che cosa fare, niente iframe; poi riprova', (tester) async {
      final server = _Server()..servizio = 502;
      await _conStato(tester, const VisualizzatoreBim(), server: server);
      expect(_k('bim-servizio-spento'), findsOneWidget);
      expect(find.textContaining('Configurazione → Installazione'), findsOneWidget);
      expect(_k('vista-bim'), findsNothing);
      server.servizio = 200;
      await tester.tap(find.text('Riprova'));
      await tester.pumpAndSettle();
      expect(_k('vista-bim'), findsOneWidget);
    });

    testWidgets('la vista si ritrova, e ciò che si è chiesto di mostrare parte a modelli caricati', (tester) async {
      final c = ControlloVistaBim();
      final (_, stato) = await _conStato(tester, VisualizzatoreBim(controllo: c));
      c.ricevi({'tipo': 'caricato', 'versioni': ['v1']});
      await tester.pump(QuadroBim.ogniStato);
      expect(c.ultimo('stato?'), isNotNull);
      c.ricevi({'tipo': 'stato', 'dati': {'camera': 1}});
      expect(stato.vista, {'camera': 1});
      stato.mostraNelModello(const [{'tipo': 'evidenzia', 'elementi': <Object>[], 'zoom': true}]);
      expect(c.ultimo('evidenzia'), isNotNull);
      c.ricevi({'tipo': 'caricato', 'versioni': ['v1']});
      expect(c.ultimo('vista'), {'tipo': 'vista', 'dati': {'camera': 1}});
      c.ricevi({'tipo': 'errore', 'messaggio': 'Memoria esaurita'});
      await tester.pumpAndSettle();
      expect(find.text('Memoria esaurita'), findsOneWidget);
    });

    testWidgets('«Segnala»: la vista BCF e l\'immagine finiscono nella segnalazione', (tester) async {
      final c = ControlloVistaBim();
      final (server, _) = await _conStato(tester, VisualizzatoreBim(controllo: c));
      await tester.tap(_k('bim-segnala'));
      expect(c.ultimo('viewpoint?'), isNotNull);
      c.ricevi({'tipo': 'viewpoint', 'bcf': {'guid': 'w'}, 'immagine': 'data:image/png;base64,'
          'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=='});
      await tester.pumpAndSettle();
      await tester.enterText(_k('segnalazione-titolo'), 'Foro da spostare');
      await tester.tap(_k('modulo-salva'));
      await tester.pumpAndSettle();
      final corpo = server.corpi['POST /segnalazioni']! as Map;
      expect((corpo['titolo'], corpo['sede_id']), ('Foro da spostare', 7));
      expect(corpo['versioni'], ['v1']);
      final vista = (corpo['viste'] as List).single as Map;
      expect(vista['guid'], 'w');
      expect((vista['snapshot'] as Map)['snapshot_type'], 'png');
      expect((vista['snapshot'] as Map)['snapshot_data'], startsWith('iVBOR'));
    });
  });

  group('Verifica progetto', () {
    testWidgets('interferenze: due gruppi con modelli e classi, tolleranza e distanza', (tester) async {
      final (server, _) = await _conStato(tester, const VerificaBim());
      await tester.tap(_k('verifica-nuova'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Interferenze fra elementi'));
      await tester.pumpAndSettle();
      await _tocca(tester, find.text('Scegli le classi').last);
      await _tocca(tester, find.text('Tratto di tubazione (IfcPipeSegment)'));
      await tester.tap(find.text('Fatto'));
      await tester.pumpAndSettle();
      await tester.enterText(_k('clash-tolleranza'), '5,5');
      await tester.tap(find.text('Avvia'));
      await tester.pumpAndSettle();
      expect(server.corpi['POST /verifiche'], {
        'tipo': 'clash', 'titolo': 'Architettonico / Impianti', 'sede_id': 7, 'versioni': ['v2', 'v3'],
        'parametri': {
          'gruppi': {
            'a': {'modelli': [0], 'filtro': {'classi': <Object>[]}},
            'b': {'modelli': [1], 'filtro': {'classi': ['IfcPipeSegment']}},
          },
          'tipo': 'rigido', 'tolleranza_mm': 5.5, 'escludi_stesso_elemento': true,
        },
      }); // fmt: skip
    });

    testWidgets('interferenze avviate dal modello: gli esiti si aprono da soli', (tester) async {
      final c = ControlloVistaBim();
      await _conStato(tester, VerificaBim(controllo: c));
      expect(_k('esito-k1'), findsNothing);
      c.ricevi(const {'tipo': 'verifica', 'id': 'q1'});
      await tester.pumpAndSettle();
      expect(_k('esito-k1'), findsOneWidget);
    });

    testWidgets('esiti: filtro, evidenzia, ignora con nota, segnalazione BCF', (tester) async {
      final c = ControlloVistaBim();
      final (server, _) = await _conStato(tester, VerificaBim(controllo: c));
      expect(find.textContaining('File non leggibile'), findsOneWidget); // la verifica non riuscita dice perché
      await tester.tap(_k('verifica-q1'));
      await tester.pumpAndSettle();
      expect(_k('esito-k1'), findsOneWidget);
      expect(find.text('si compenetrano di 35,5 mm'), findsOneWidget);
      final titoli = <String>{};
      await scaricabili(tester, titoli);
      expect(titoli, {'Esiti Pareti e tubi'});
      expect(find.text('3 contatti complessi esaminati a campione: controllali a mano'), findsOneWidget);
      expect(_k('esito-k2'), findsNothing); // già ignorato: si vedono i nuovi
      await tester.tap(find.text('Muro Parete 1 – Tratto di tubazione Tubo 9'));
      await tester.pumpAndSettle();
      expect(c.ultimo('evidenzia')!['elementi'], [
        {'versione': 'v1', 'guid': 'AAAAAAAAAAAAAAAAAAAAAA'},
        {'versione': 'v3', 'guid': 'BBBBBBBBBBBBBBBBBBBBBB'},
      ]);
      await tester.tap(find.descendant(of: _k('esito-k1'), matching: find.byType(Checkbox)));
      await tester.pumpAndSettle();
      await tester.tap(find.widgetWithText(TextButton, 'Ignora'));
      await tester.pumpAndSettle();
      await tester.enterText(_k('esito-nota'), 'Va bene così');
      await tester.tap(_k('modulo-salva'));
      await tester.pumpAndSettle();
      expect(server.corpi['PUT /verifiche/q1/esiti/k1'], {'stato': 'ignorato', 'nota': 'Va bene così'});
      await tester.tap(find.descendant(of: _k('esito-k1'), matching: find.byType(Checkbox)));
      await tester.pumpAndSettle();
      await tester.tap(_k('esiti-segnala'));
      await tester.pumpAndSettle();
      expect(server.corpi['POST /verifiche/q1/segnalazioni'], {'chiavi': ['k1']});
    });

    testWidgets('ripeti: le ultime versioni pronte, con gli stati di prima', (tester) async {
      final (server, _) = await _conStato(tester, const VerificaBim());
      await tester.tap(find.byIcon(Icons.replay));
      await tester.pumpAndSettle();
      final corpo = server.corpi['POST /verifiche']! as Map;
      expect(corpo['versioni'], ['v2', 'v3']);
      expect(corpo['riprende'], 'q1');
    });
  });

  group('Cantiere e BCF', () {
    testWidgets('segnalazioni: ricerca, dettaglio, commento, apri nel modello', (tester) async {
      final server = await _bim(tester, 'Cantiere e BCF', misura: _telefono);
      await tester.enterText(_k('segnalazioni-cerca'), 'porta');
      await tester.pumpAndSettle();
      expect(_k('segnalazione-s1'), findsNothing);
      await tester.enterText(_k('segnalazioni-cerca'), 'foro');
      await tester.pumpAndSettle();
      await tester.tap(_k('segnalazione-s1'));
      await tester.pumpAndSettle();
      _leggibile(tester);
      await tester.drag(find.byType(ListView).last, const Offset(0, -900));
      await tester.pumpAndSettle();
      expect(find.text('Visto in cantiere'), findsOneWidget);
      await tester.enterText(_k('commento'), 'Da rifare');
      await _tocca(tester, _k('commento-invia'));
      expect(server.corpi['POST /segnalazioni/s1/commenti'], {'testo': 'Da rifare'});
      await tester.drag(find.byType(ListView).last, const Offset(0, 900));
      await tester.pumpAndSettle();
      await _tocca(tester, find.text('Apri nel modello'));
      final c = tester.widget<QuadroBim>(find.byType(QuadroBim)).controllo;
      expect([for (final v in c.ultimo('apri')!['versioni']! as List) (v as Map)['id']], ['v1']);
      c.ricevi({'tipo': 'caricato', 'versioni': ['v1']});
      expect((c.ultimo('vista')!['dati']! as Map)['guid'], 'w1');
      expect(c.ultimo('vista')!['fuoco'], isTrue); // nata da una interferenza
    });

    Future<_Server> giornale(WidgetTester tester, {String permesso = 'usa'}) async {
      final stato = StatoBim()
        ..scegliSede(Map<String, dynamic>.from(_sede))
        ..scegliContratto({'id': 31, 'codice': '26L01', 'oggetto_breve': 'Lavori di prova'});
      return _apri(tester, ChangeNotifierProvider<StatoBim>.value(value: stato, child: PermessoScheda(
          soloConsultazione: permesso == 'mostra', child: GiornaleBim(oggi: DateTime(2026, 12, 24)))),
          misura: _telefono, permesso: permesso); // fmt: skip
    }

    testWidgets('giornale dal telefono: pagina di oggi, copia dal giorno prima, salva e chiudi', (tester) async {
      final server = await giornale(tester);
      expect(find.text('dicembre 2026'), findsOneWidget);
      await tester.tap(_k('giornale-oggi'));
      await tester.pumpAndSettle();
      expect(find.text('giovedì 24 dicembre 2026'), findsOneWidget);
      _leggibile(tester);
      await _tocca(tester, _k('pagina-copia'));
      expect(server.richieste.last, 'GET /giornale/proposta?contratto_id=31&data=2026-12-24');
      ScaffoldMessenger.of(tester.element(_k('pagina-salva'))).clearSnackBars();
      await tester.pumpAndSettle();
      await _tocca(tester, find.text('Pioggia'));
      await _tocca(tester, _k('lavorazione-aggiungi'));
      await tester.enterText(_k('lavorazione-0-testo'), 'Posa dei tubi');
      await tester.enterText(_k('pagina-temperatura_min'), '3,5');
      // la riga degli operai senza numero non si manda
      await tester.enterText(_k('operaio-0-numero'), '');
      await _tocca(tester, _k('pagina-salva'));
      expect(server.corpi.keys, isNot(contains('POST /giornale')));
      ScaffoldMessenger.of(tester.element(_k('pagina-salva'))).clearSnackBars();
      await tester.enterText(_k('operaio-0-numero'), '4');
      await _tocca(tester, _k('pagina-chiudi')); // salva e chiede conferma
      final corpo = server.corpi['POST /giornale']! as Map;
      expect((corpo['contratto_id'], corpo['data'], corpo['meteo'], corpo['temperatura_min']), (31, '2026-12-24', 'Pioggia', 3.5));
      expect(corpo['operai'], [{'impresa': 'Impresa di prova', 'qualifica': 'Operaio', 'numero': 4}]);
      expect((corpo['lavorazioni'] as List).single, containsPair('testo', 'Posa dei tubi'));
      expect(corpo['ruolo_compilatore'], 'ispettore_cantiere');
      expect(server.richieste, isNot(contains('POST /giornale/g2/chiudi')));
      await tester.tap(find.text('Conferma'));
      await tester.pumpAndSettle();
      expect(server.richieste, contains('POST /giornale/g2/chiudi'));
    });

    testWidgets('pagina chiusa: non si modifica, si rettifica con il motivo', (tester) async {
      final server = await giornale(tester);
      await _tocca(tester, _k('giorno-2026-12-22'));
      expect(_k('pagina-salva'), findsNothing);
      expect(tester.widget<TextField>(_k('pagina-meteo')).readOnly, isTrue);
      expect(_k('pagina-verifica'), findsOneWidget); // tenuta da un delegato: la verifica il DL
      await tester.tap(_k('pagina-rettifica'));
      await tester.pumpAndSettle();
      await tester.tap(_k('modulo-salva'));
      await tester.pumpAndSettle();
      expect(find.text('Scrivi il motivo della rettifica.'), findsOneWidget);
      await tester.enterText(_k('rettifica-motivo'), 'Numero sbagliato');
      await tester.tap(_k('modulo-salva'));
      await tester.pumpAndSettle();
      expect(server.corpi['POST /giornale/g1/rettifica'], {'motivo': 'Numero sbagliato'});
      expect(find.textContaining('pagina 3 · rettifica'), findsOneWidget);
      expect(_k('pagina-mancano'), findsOneWidget);
      await tester.tap(_k('pagina-chiudi')); // manca il ruolo: lo dice, senza chiedere conferma
      await tester.pumpAndSettle();
      expect(find.text('Per chiudere mancano: il ruolo.'), findsNWidgets(2));
      expect(find.text('Conferma'), findsNothing);
      expect(_k('pagina-salva'), findsOneWidget);
    });

    testWidgets('«Mostra»: un giorno senza pagina non ne crea una', (tester) async {
      final server = await giornale(tester, permesso: 'mostra');
      await _tocca(tester, _k('giorno-2026-12-23'));
      expect(_k('pagina-salva'), findsNothing);
      expect(server.richieste.where((r) => !r.startsWith('GET')), isEmpty);
    });
  });

  group('Configurazione', () {
    Future<_Server> apri(WidgetTester tester, int sotto) async {
      final s = await _bim(tester, 'Configurazione');
      tester.widget<BarraSchede>(find.byType(BarraSchede).last).controller!.animateTo(sotto);
      await tester.pumpAndSettle();
      return s;
    }

    testWidgets('installazione: il servizio fermo dice perché', (tester) async {
      await apri(tester, 0);
      expect(find.text('Il servizio BIM non risponde'), findsNWidgets(2)); // titolo e motivo
      expect(find.textContaining('5 riuscite'), findsOneWidget);
    });

    testWidgets('aggiornamenti: versione nuova, controlla ora, avviso del lunedì', (tester) async {
      final server = await apri(tester, 1);
      expect(find.text('C\'è 1 versione nuova'), findsOneWidget);
      expect(find.text('installata 3.6.1, disponibile 3.7.0'), findsOneWidget);
      expect(find.text('Note di rilascio'), findsOneWidget);
      await tester.tap(_k('aggiornamenti-controlla'));
      await tester.pumpAndSettle();
      expect(server.richieste, contains('POST /configurazione/aggiornamenti/controlla'));
      await _tocca(tester, _k('avviso-lunedi'));
      expect(server.corpi['PUT /configurazione'], {'avviso_aggiornamenti': false});
    });

    testWidgets('server MCP: rimanda ad Archivi', (tester) async {
      await apri(tester, 2);
      expect(find.text('Spento'), findsOneWidget);
      await tester.tap(_k('bim-apri-mcp'));
      final r = NavigazioneAura.istanza.richiesta!;
      expect((r.voce, r.scheda), ('archivi', 'Server MCP'));
    });

    testWidgets('cartelle: limiti dei caricamenti', (tester) async {
      final server = await apri(tester, 3);
      expect(find.text('/dati/BIM'), findsOneWidget);
      await tester.enterText(_k('impostazione-dimensione_massima_mb'), '500');
      await _tocca(tester, _k('impostazioni-salva'));
      expect(server.corpi['PUT /configurazione'], {'dimensione_massima_mb': 500, 'conversioni_parallele': 1, 'ore_caricamenti': 24});
    });

    testWidgets('classi openBIM: albero, ricerca e scheda', (tester) async {
      final server = await apri(tester, 4);
      await tester.tap(find.byTooltip('Apri IfcRoot'));
      await tester.pumpAndSettle();
      expect(server.richieste, contains('GET /ontologia/classi?sistema=ifc&versione=IFC4X3&padre=IfcRoot&pagina=1'));
      await tester.tap(find.text('IfcPump – Pompa'));
      await tester.pumpAndSettle();
      expect(find.text('Tipi predefiniti: CIRCULATOR'), findsOneWidget);
      await tester.tap(find.text('Pset_PumpTypeCommon'));
      await tester.pumpAndSettle();
      expect(find.text('FlowRateRange'), findsOneWidget);
    });

    testWidgets('ontologia: albero, dettaglio, proprietà nuova', (tester) async {
      final server = await apri(tester, 5);
      await tester.tap(_k('ontologia-UTA'));
      await tester.pumpAndSettle();
      expect(find.text('parte di IMPIANTI'), findsOneWidget);
      expect(find.textContaining('obbligatoria · minimo 1'), findsOneWidget);
      await _tocca(tester, _k('proprieta-aggiungi'));
      await tester.enterText(_k('proprieta-pset'), 'Pset_X');
      await tester.enterText(_k('proprieta-nome'), 'Filtro');
      await tester.enterText(_k('proprieta-ammessi'), 'F7 | F9');
      await tester.tap(_k('modulo-salva'));
      await tester.pumpAndSettle();
      expect(server.corpi['POST /ontologia/proprieta'], containsPair('valori', {'ammessi': ['F7', 'F9']}));
      expect(server.corpi['POST /ontologia/proprieta'], containsPair('classe_id', 'o2'));
    });
  });
}
