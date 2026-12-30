import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/stato/auth_state.dart';
import 'package:atti_pa/ui/bim/bim_page.dart';
import 'package:atti_pa/ui/bim/tavole_cartigli.dart';
import 'package:atti_pa/ui/bim/tavole_comuni.dart';
import 'package:atti_pa/ui/bim/vista_bim.dart';
import 'package:atti_pa/ui/navigazione.dart';
import 'package:atti_pa/ui/permessi.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// BIM → Tavole (25/12/2026) con l'API finta (campi di api/src/routers/bim_tavole.py) e il visualizzatore finto, sul computer e su un
/// telefono largo 360 px.

http.Response _json(Object? corpo, [int stato = 200]) =>
    http.Response.bytes(utf8.encode(jsonEncode(corpo)), stato, headers: {'content-type': 'application/json'});

const _png = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==';
const _sede = {'id': 7, 'codice': '1ABC', 'nome': 'Edificio di prova'};

const _cartiglio = {
  'larga': 180, 'alta': 58, 'testi': <Object>[], 'logo': null,
  'linee': [{'da': [180, 0], 'a': [180, 58], 'spessore': 0.5}],
  'campi': [{'chiave': 'titolo', 'etichetta': 'Titolo', 'x': 178, 'y': 20, 'larga': 86, 'alto': 3, 'grassetto': true}],
  'revisioni': {'x': 180, 'y': 58, 'larga': 180, 'riga': 5, 'righe': 3},
};

class _Server {
  final richieste = <String>[];
  final corpi = <String, Object?>{};
  final riuscite = <String>{};
  Map<String, Object?>? stampa;
  String approvazione = 'in_verifica';

  Map<String, Object?> get serie => {
        'id': 's1', 'sede_id': 7, 'sede': '1ABC – Edificio di prova', 'codice': 'PE-A', 'titolo': 'Architettonico', 'disciplina': 'architettonico',
        'contratto_id': 3, 'contratto': '26L001XX', 'cartiglio_id': null, 'indici': 'numeri', 'campi': {'progettista': 'Studio'}, 'note': null,
        'stato': approvazione, 'stato_nome': approvazione, 'tavole': 3, 'creato_il': '2026-12-20T10:00:00',
      };

  Map<String, Object?> tavola(int n, {bool emessa = false}) => {
        'id': 't$n', 'serie_id': 's1', 'numero': 'A-10$n', 'titolo': 'Pianta $n', 'ordine': n, 'formato': 'A3', 'scale': '1:100', 'serie': 'Architettonico',
        'codice_serie': 'PE-A', 'disciplina': 'architettonico', 'sede_id': 7, 'sede': '1ABC – Edificio di prova', 'stato': approvazione,
        'stato_nome': approvazione, 'ha_miniatura': emessa, 'aggiornato_il': '2026-12-25T10:00:00.123456', 'cambiata_dopo': emessa,
        'revisione': emessa ? {'id': 'r1', 'indice': '01', 'data': '2026-12-24', 'descrizione': 'Aggiornamento'} : null,
      };

  List<Map<String, Object?>> get tavole => [tavola(1, emessa: true), tavola(2), tavola(3)];

  Map<String, Object?> _stampaOra() => {
        ...stampa!,
        'tavole': [
          for (final t in tavole)
            if ((stampa!['ids']! as List).contains(t['id']))
              {'tavola_id': t['id'], 'numero': t['numero'], 'titolo': t['titolo'], 'stato': riuscite.contains(t['id']) ? 'fatta' : 'da_fare', 'errore': null},
        ],
      };

  Future<http.Response> call(http.Request r) async {
    final p = r.url.path.replaceFirst('/api/v1/bim/tavole', '');
    final chiave = '${r.method} $p';
    richieste.add('$chiave${r.url.hasQuery ? '?${Uri.decodeQueryComponent(r.url.query)}' : ''}');
    if (r.method != 'GET' && r.body.isNotEmpty) corpi[chiave] = jsonDecode(r.body);
    if (p == '/bim3d/index.html') return http.Response('<!doctype html><html></html>', 200);
    if (p.endsWith('/miniatura') || p.contains('/immagine') || p == '/revisioni/confronto') return http.Response.bytes(base64Decode(_png), 200);
    switch (chiave) {
      case 'GET /serie':
        return _json([serie]);
      case 'POST /serie' || 'PATCH /serie/s1' || 'POST /serie/s1/duplica':
        return _json({...serie, ...corpi[chiave]! as Map}, 201);
      case 'GET /serie/s1/tavole' || 'GET ':
        return _json(tavole);
      case 'GET /serie/s1':
        return _json(serie);
      case 'POST /serie/s1/ordina' || 'POST /t2/duplica':
        return _json(tavole);
      case 'GET /cartigli':
        return _json([
          {'id': 'aura', 'nome': 'Cartiglio di AURA', 'dati': _cartiglio, 'predefinito': true, 'di_aura': true},
          {'id': 'c1', 'nome': 'Dell\'ente', 'dati': _cartiglio, 'predefinito': false, 'di_aura': false, 'aggiornato_il': '2026-12-25T10:00:00'},
        ]);
      case 'GET /cartigli/campi':
        return _json({'titolo': 'Titolo della tavola', 'progettista': 'Progettista', 'cig': 'CIG'});
      case 'PATCH /cartigli/c1':
        return _json({});
      case 'GET /piani':
        return _json({'piani': [{'nome': 'Terra', 'quota': 0}, {'nome': 'Primo', 'quota': 3.3}], 'riquadro': [0, 0, 0, 20, 10, 7]});
      case 'GET /t1/revisioni':
        return _json([
          for (final i in ['01', '00'])
            {'id': 'r$i', 'indice': i, 'data': '2026-12-24', 'descrizione': 'Emissione $i', 'autore': 'Tecnico', 'stato_serie': 'approvata', 'dimensione': 1000,
              'numero': 'A-101'},
        ]);
      case 'POST /stampe':
        final c = corpi[chiave]! as Map;
        stampa = {'id': 'p1', 'scopo': c['scopo'] ?? 'stampa', 'sorgente': c['sorgente'] ?? 'attuale', 'stato': 'aperta', 'ids': c['tavole'], 'file': <Object>[],
          'opzioni': c['opzioni'] ?? {}};
        return _json(_stampaOra(), 201);
      case 'GET /stampe/p1':
        return _json(_stampaOra());
      case 'GET /stampe':
        return _json([
          {'id': 'p0', 'scopo': 'stampa', 'sorgente': 'attuale', 'opzioni': {'titolo': 'Tutte'}, 'stato': 'pronta', 'totale': 3, 'riuscite': 3, 'creato_da': 'tecnico',
            'creato_il': '2026-12-25T09:00:00', 'file': [{'nome': 'Tutte.pdf', 'dimensione': 1048576, 'pagine': 4}], 'file_disponibili': true},
        ]);
      case 'POST /stampe/p1/componi':
        final incompleta = (corpi[chiave]! as Map)['incompleta'] == true;
        stampa = {...stampa!, 'stato': 'pronta', 'file': [{'nome': incompleta ? 'Tavole_INCOMPLETO.pdf' : 'Tavole.pdf', 'dimensione': 2048, 'pagine': 4}]};
        return _json(_stampaOra(), 202);
      case 'POST /revisioni':
        return _json([{'id': 'r9', 'indice': '00'}], 201);
    }
    if (r.url.path == '/api/v1/bim/modelli') {
      return _json([
        {'id': 'm1', 'titolo': 'Architettonico', 'disciplina': 'architettonico', 'versioni': [{'id': 'v1', 'numero': 1, 'stato': 'pronto'}]},
      ]);
    }
    if (r.url.path == '/api/v1/bim/sedi') return _json([_sede]);
    if (r.url.path == '/api/v1/bim/approvazioni/serie/s1') {
      if (r.method == 'POST') approvazione = 'approvata';
      return _json({
        'oggetto_tipo': 'serie', 'oggetto_id': 's1', 'titolo': 'Architettonico', 'sede': _sede, 'stato': approvazione, 'autore': 'collega',
        'approva': {'id': 'u1', 'nome': 'Tecnico di prova'}, 'azioni': approvazione == 'approvata' ? ['riapri'] : ['approva', 'respingi'],
        'impedimenti': <String, Object>{}, 'registro': <Object>[], 'chi_carica_approva': false,
      });
    }
    return _json({'detail': 'Non previsto: $chiave'}, 404);
  }
}

const _computer = Size(1400, 900);
const _telefono = Size(360, 760);

Future<_Server> _tavole(WidgetTester tester, {Size misura = _computer, String permesso = 'usa', String? oggetto}) async {
  tester.view.physicalSize = misura;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  addTearDown(PermessoScheda.azzera);
  final s = _Server();
  final api = ApiClient('http://prova', client: MockClient(s.call));
  final utente = Utente.daJson({
    'id': 'u1', 'username': 'tecnico', 'nome_completo': 'Tecnico di prova', 'ruoli': <String>[],
    'voci': {for (final v in schedeDi('bim')) v.chiave: permesso}, 'ente': {'codice': 'prova', 'nome': 'Ente di prova', 'moduli': <String>[]},
  });
  NavigazioneAura.istanza.vai('bim', scheda: 'Tavole', parametri: oggetto == null ? const {'sede': _sede} : {'oggetto': oggetto});
  await tester.pumpWidget(MultiProvider(
    providers: [
      Provider<ApiClient>.value(value: api),
      ChangeNotifierProvider<AuthState>(create: (_) => AuthState(api)..utente = utente),
    ],
    child: MaterialApp(key: UniqueKey(), home: const Scaffold(body: BimPage(scheda: 'Tavole'))),
  ));
  await tester.pumpAndSettle();
  return s;
}

/// Il visualizzatore finto dei lavori: la prova lo comanda.
ControlloVistaBim _motore() {
  final c = ControlloVistaBim();
  RiquadroLavoro.nuovoControllo = () => c;
  RiquadroLavoro.ogni = const Duration(milliseconds: 1);
  addTearDown(() => RiquadroLavoro.nuovoControllo = ControlloVistaBim.new);
  return c;
}

Future<void> _tocca(WidgetTester tester, Finder f) async {
  await tester.ensureVisible(f);
  await tester.pumpAndSettle();
  await tester.tap(f);
  await tester.pumpAndSettle();
}

/// Come [_tocca] ma senza aspettare la fine delle animazioni: la barra di avanzamento non finisce mai.
Future<void> _parte(WidgetTester tester, Finder f) async {
  await tester.tap(f);
  for (var i = 0; i < 10; i++) {
    await tester.pump(const Duration(milliseconds: 100));
  }
}

void main() {
  for (final (nome, misura) in [('computer', _computer), ('telefono', _telefono)]) {
    testWidgets('serie e tavole sul $nome', (tester) async {
      final s = await _tavole(tester, misura: misura);
      expect(find.text('PE-A – Architettonico'), findsOneWidget);
      expect(find.text('In verifica'), findsOneWidget);
      await _tocca(tester, find.byKey(const ValueKey('apri-serie-s1')));
      expect(find.text('A-101 – Pianta 1'), findsOneWidget);
      expect(find.textContaining('rev. 01 del 24/12/2026 · cambiata dopo'), findsOneWidget);
      expect(s.richieste, contains('GET /t1/miniatura'));
      expect(s.richieste, isNot(contains('GET /t2/miniatura'))); // non c'è ancora: niente richiesta a vuoto
      // spostare la seconda prima della prima
      await _tocca(tester, find.byKey(const ValueKey('menu-t2')));
      await _tocca(tester, find.text('Sposta prima').last);
      expect((s.corpi['POST /serie/s1/ordina']! as Map)['tavole'], ['t2', 't1', 't3']);
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('approvazione della serie: stesso dialogo dei modelli, lo stato si aggiorna', (tester) async {
    await _tavole(tester);
    await _tocca(tester, find.byKey(const ValueKey('apri-serie-s1')));
    await _tocca(tester, find.byKey(const ValueKey('serie-approvazione')));
    expect(find.text('Revisione e approvazione'), findsOneWidget);
    await _tocca(tester, find.byKey(const ValueKey('passaggio-approva')));
    expect(find.textContaining('Vale per le tavole come sono adesso'), findsOneWidget);
    expect(find.textContaining('superata'), findsNothing); // vale per le versioni dei modelli
    await _tocca(tester, find.widgetWithText(FilledButton, 'Approva').last);
    await _tocca(tester, find.byTooltip('Chiudi').last);
    expect(find.text('Approvata'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('chi cambia una serie approvata lo sa prima e lo vede dopo', (tester) async {
    final s = await _tavole(tester);
    s.approvazione = 'approvata';
    await _tocca(tester, find.byKey(const ValueKey('apri-serie-s1')));
    expect(find.byKey(const ValueKey('serie-avviso-stato')), findsOneWidget);
    s.approvazione = 'in_lavorazione'; // l'API la toglie quando cambia una tavola
    await _tocca(tester, find.byKey(const ValueKey('menu-t2')));
    await _tocca(tester, find.text('Duplica').last);
    expect(find.textContaining('non è più «Approvata»'), findsOneWidget);
    expect(find.text('In lavorazione'), findsOneWidget);
    expect(find.byKey(const ValueKey('serie-avviso-stato')), findsNothing);
  });

  testWidgets('il collegamento di un\'e-mail apre la serie con la sua approvazione', (tester) async {
    await _tavole(tester, oggetto: 'serie:s1');
    expect(find.text('Revisione e approvazione'), findsOneWidget);
    await _tocca(tester, find.byKey(const ValueKey('passaggio-approva')));
    await _tocca(tester, find.widgetWithText(FilledButton, 'Approva').last);
    await _tocca(tester, find.byTooltip('Chiudi').last);
    expect(find.text('A-101 – Pianta 1'), findsOneWidget);
    expect(find.text('Approvata'), findsOneWidget);
  });

  testWidgets('l\'editor si apre con la tavola e avvisa delle modifiche non salvate', (tester) async {
    await _tavole(tester);
    await _tocca(tester, find.byKey(const ValueKey('apri-serie-s1')));
    await _tocca(tester, find.byKey(const ValueKey('tavola-t2')));
    expect(find.byKey(const ValueKey('vista-bim')), findsOneWidget);
    final vista = tester.widget<VistaBim>(find.byType(VistaBim));
    final apri = vista.controllo.ultimo('apri')!;
    expect((apri['modo'], apri['tavola'], apri['permesso']), ('carta', 't2', 'usa'));
    vista.controllo.ricevi(const {'tipo': 'tavola', 'id': 't2', 'salvata': false});
    await tester.pumpAndSettle();
    await _tocca(tester, find.byKey(const ValueKey('editor-indietro')));
    expect(find.text('Uscire senza salvare?'), findsOneWidget);
    await _tocca(tester, find.text('Conferma'));
    expect(find.text('A-101 – Pianta 1'), findsOneWidget);
  });

  testWidgets('stampa: avanzamento, tavole non riuscite, ripresa e file incompleto dichiarato', (tester) async {
    final motore = _motore();
    final s = await _tavole(tester);
    await _tocca(tester, find.byKey(const ValueKey('apri-serie-s1')));
    await _tocca(tester, find.byKey(const ValueKey('serie-stampa')));
    await _tocca(tester, find.byKey(const ValueKey('stampa-non_approvata')));
    await _parte(tester, find.byKey(const ValueKey('modulo-salva')));
    final corpo = s.corpi['POST /stampe']! as Map;
    expect(corpo['tavole'], ['t1', 't2', 't3']);
    expect((corpo['opzioni'] as Map)['non_approvata'], true);
    expect(motore.ultimo('stampa')!['opzioni'], {'stampa': 'p1'});
    void di(Map<String, Object?> m) => motore.ricevi({'tipo': 'stampa', 'totale': 3, 'riuscite': 0, ...m});
    di({'fase': 'disegno', 'fatte': 1, 'numero': 'A-102', 'testo': 'Proiezione degli spigoli…', 'quota': 0.5});
    await tester.pump();
    expect(find.textContaining('1 di 3 · A-102: Proiezione'), findsOneWidget);
    s.riuscite.addAll(['t1', 't2']);
    di({'fase': 'tavola', 'fatte': 3, 'numero': 'A-103', 'errore': 'Il modello non si apre'});
    di({'fase': 'finita', 'fatte': 3});
    await tester.pumpAndSettle();
    expect(find.text('Tavole non riuscite: 1'), findsOneWidget);
    expect(find.text('A-103: Il modello non si apre'), findsOneWidget);
    expect(s.richieste.where((r) => r.contains('componi')), isEmpty); // non si unisce niente da sé
    // si riprende: il conto riparte dalle sole mancanti
    await _parte(tester, find.byKey(const ValueKey('lavoro-riprova')));
    expect(find.textContaining('0 di 1'), findsOneWidget);
    di({'fase': 'tavola', 'fatte': 1, 'totale': 1, 'numero': 'A-103', 'errore': 'Ancora no'});
    di({'fase': 'finita', 'fatte': 1, 'totale': 1});
    await tester.pumpAndSettle();
    await _tocca(tester, find.byKey(const ValueKey('lavoro-incompleto')));
    expect((s.corpi['POST /stampe/p1/componi']! as Map)['incompleta'], true);
    expect(find.text('Tavole_INCOMPLETO.pdf'), findsOneWidget);
    await _tocca(tester, find.byKey(const ValueKey('lavoro-chiudi')));
    expect(tester.takeException(), isNull);
  });

  testWidgets('stampa delle revisioni emesse: niente visualizzatore', (tester) async {
    final motore = _motore();
    final s = await _tavole(tester);
    await _tocca(tester, find.byKey(const ValueKey('apri-serie-s1')));
    await _tocca(tester, find.byKey(const ValueKey('serie-stampa')));
    await _tocca(tester, find.text('Lo stato attuale, ridisegnato dal modello'));
    await _tocca(tester, find.text('L\'ultima revisione emessa, dall\'archivio (veloce)').last);
    expect(find.textContaining('2 tavole non hanno revisioni emesse'), findsOneWidget);
    s.riuscite.addAll(['t1', 't2', 't3']);
    await _tocca(tester, find.byKey(const ValueKey('modulo-salva')));
    expect((s.corpi['POST /stampe']! as Map)['sorgente'], 'emessa');
    expect(motore.ultimo('stampa'), isNull);
    expect(find.text('Tavole.pdf'), findsOneWidget);
  });

  testWidgets('emissione: tutte o nessuna', (tester) async {
    final motore = _motore();
    final s = await _tavole(tester);
    await _tocca(tester, find.byKey(const ValueKey('apri-serie-s1')));
    await _tocca(tester, find.byType(Checkbox).at(1)); // solo la A-102
    await _tocca(tester, find.byKey(const ValueKey('serie-emetti')));
    expect(find.text('Emetti la tavola A-102'), findsOneWidget);
    await _tocca(tester, find.byKey(const ValueKey('modulo-salva')));
    expect(find.text('La descrizione è obbligatoria.'), findsOneWidget);
    await tester.enterText(find.byKey(const ValueKey('revisione-descrizione')), 'Prima emissione');
    await _parte(tester, find.byKey(const ValueKey('modulo-salva')));
    final c = s.corpi['POST /stampe']! as Map;
    expect([c['scopo'], c['tavole'], (c['revisione'] as Map)['descrizione']], ['emissione', ['t2'], 'Prima emissione']);
    s.riuscite.add('t2');
    motore.ricevi(const {'tipo': 'stampa', 'fase': 'finita', 'fatte': 1, 'totale': 1, 'riuscite': 1});
    await tester.pumpAndSettle();
    expect((s.corpi['POST /revisioni']! as Map)['stampa_id'], 'p1');
    expect(find.text('Emessa 1 tavola'), findsOneWidget);
  });

  for (final (nome, misura) in [('computer', _computer), ('telefono', _telefono)]) {
    testWidgets('generazione dai modelli sul $nome', (tester) async {
      final motore = _motore();
      await _tavole(tester, misura: misura);
      await _tocca(tester, find.byKey(const ValueKey('apri-serie-s1')));
      await _tocca(tester, find.byKey(const ValueKey('serie-genera')));
      await _tocca(tester, find.byKey(const ValueKey('genera-modello-m1')));
      expect(find.text('Primo (quota 3,3 m)'), findsOneWidget);
      await _tocca(tester, find.byKey(const ValueKey('genera-prospetto-fronte')));
      await _tocca(tester, find.byKey(const ValueKey('genera-sezione-0')));
      await _tocca(tester, find.byKey(const ValueKey('genera-dividi')));
      expect(tester.takeException(), isNull);
      await _parte(tester, find.byKey(const ValueKey('modulo-salva')));
      final r = motore.ultimo('genera')!['richiesta']! as Map;
      expect((r['serie'], r['formato'], r['scala'], r['dividi']), ('s1', 'A3', 100, true));
      final soggetti = [for (final x in r['soggetti'] as List) (x as Map)['soggetto'] as Map];
      expect([for (final x in soggetti) x['tipo']], ['pianta', 'pianta', 'prospetto', 'sezione']);
      expect(soggetti[1]['quota'], 3.3);
      expect([soggetti[3]['da'], soggetti[3]['a']], [[-1.0, 5.0, 0.0], [21.0, 5.0, 0.0]]);
      motore.ricevi(const {
        'tipo': 'generazione', 'fase': 'finita', 'fatte': 4, 'totale': 4,
        'create': [{'id': 'x', 'numero': 'A-104', 'titolo': 'Pianta Terra'}], 'problemi': [{'titolo': 'Sezione A-A', 'testo': 'a 1:20 non ci sta'}],
      });
      await tester.pumpAndSettle();
      expect(find.text('Tavole create: 1'), findsOneWidget);
      expect(find.text('Sezione A-A: a 1:20 non ci sta'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });

    testWidgets('scelta per la stampa e registro sul $nome', (tester) async {
      final s = await _tavole(tester, misura: misura);
      if (find.text('Stampe').evaluate().isEmpty) {
        await tester.tap(find.text('Serie').first); // sul telefono (con i caratteri larghi delle prove) le schede sono un elenco
        await tester.pumpAndSettle();
      }
      await tester.tap(find.text('Stampe').last);
      await tester.pumpAndSettle();
      expect(s.richieste.any((r) => r.startsWith('GET ?') && r.contains('sede_id=7')), isTrue);
      expect(find.text('Stampa (0)'), findsOneWidget);
      await _tocca(tester, find.byKey(const ValueKey('stampe-tutte')));
      expect(find.text('Stampa (3)'), findsOneWidget);
      await tester.tap(find.text('Registro'));
      await tester.pumpAndSettle();
      expect(find.textContaining('3 tavole su 3'), findsOneWidget);
      expect(find.textContaining('Tutte.pdf'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('revisioni: elenco e confronto di due', (tester) async {
    final s = await _tavole(tester);
    await _tocca(tester, find.byKey(const ValueKey('apri-serie-s1')));
    await _tocca(tester, find.byKey(const ValueKey('menu-t1')));
    await _tocca(tester, find.text('Revisioni e confronto'));
    await _tocca(tester, find.byKey(const ValueKey('scegli-rev-01')));
    await _tocca(tester, find.byKey(const ValueKey('scegli-rev-00')));
    await _tocca(tester, find.byKey(const ValueKey('revisioni-confronta')));
    expect(s.richieste.any((r) => r.startsWith('GET /revisioni/confronto?prima=r00&dopo=r01')), isTrue);
    expect(find.textContaining('Rosso: solo nella 00'), findsOneWidget);
  });

  testWidgets('cartigli: si tocca, si trascina, si salva', (tester) async {
    final s = await _tavole(tester);
    await _tocca(tester, find.text('Cartigli'));
    expect(find.byKey(const ValueKey('modifica-aura')), findsNothing);
    await _tocca(tester, find.byKey(const ValueKey('modifica-c1')));
    final area = find.byKey(const ValueKey('cartiglio-anteprima'));
    final m = Misure(Map<String, dynamic>.from(jsonDecode(jsonEncode(_cartiglio)) as Map), tester.getSize(area));
    final campo = tester.getTopLeft(area) + m.riquadro('campi', 0)!.center;
    await tester.tapAt(campo);
    await tester.pumpAndSettle();
    expect(find.text('Campo'), findsWidgets);
    final gesto = await tester.startGesture(campo);
    for (var i = 0; i < 10; i++) {
      await gesto.moveBy(Offset(m.k, -m.k)); // 10 mm a destra e in alto
    }
    await gesto.up();
    await tester.pumpAndSettle();
    await _tocca(tester, find.byKey(const ValueKey('aggiungi-testi')));
    await _tocca(tester, find.byKey(const ValueKey('cartiglio-salva')));
    final d = (s.corpi['PATCH /cartigli/c1']! as Map)['dati'] as Map;
    expect(((d['campi'] as List).first as Map)['x'], closeTo(168, 1.01));
    expect(((d['campi'] as List).first as Map)['y'], closeTo(30, 1.01));
    expect(d['testi'], hasLength(1));
    expect(d['linee'], _cartiglio['linee']);
  });

  testWidgets('con «Mostra» si consulta soltanto', (tester) async {
    await _tavole(tester, permesso: 'mostra', misura: _telefono);
    await _tocca(tester, find.byKey(const ValueKey('apri-serie-s1')));
    expect(find.byType(Checkbox), findsNothing);
    await tester.tap(find.byKey(const ValueKey('serie-genera')), warnIfMissed: false);
    await tester.pumpAndSettle();
    expect(find.text('Genera le tavole dai modelli'), findsNothing);
    await _tocca(tester, find.byKey(const ValueKey('menu-t1')));
    expect(find.text('Revisioni e confronto'), findsOneWidget);
    expect(find.text('Elimina'), findsNothing);
  });
}
