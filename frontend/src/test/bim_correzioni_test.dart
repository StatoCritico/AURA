import 'dart:convert';
import 'dart:typed_data';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/stato/auth_state.dart';
import 'package:atti_pa/ui/bim/caricamento.dart';
import 'package:atti_pa/ui/bim/codici.dart';
import 'package:atti_pa/ui/bim/correzioni.dart';
import 'package:atti_pa/ui/bim/file_grande.dart';
import 'package:atti_pa/ui/bim/modelli.dart';
import 'package:atti_pa/ui/bim/piante_dxf.dart';
import 'package:atti_pa/ui/bim/stato_bim.dart';
import 'package:atti_pa/ui/bim/vista_bim.dart';
import 'package:atti_pa/ui/bim/visualizzatore.dart';
import 'package:atti_pa/ui/permessi.dart';
import 'package:atti_pa/ui/scarica_tabella.dart';
import 'package:atti_pa/util/scelta_file.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// BIM → Modelli → Correzioni e Piante DXF (31/12/2026) con l'API finta (campi di api/src/routers/bim_correzioni.py e bim_piante.py), anche a 360 px.

http.Response _json(Object? corpo, [int stato = 200]) =>
    http.Response.bytes(utf8.encode(jsonEncode(corpo)), stato, headers: {'content-type': 'application/json'});

const _sede = <String, dynamic>{'id': 7, 'codice': '1ABC', 'nome': 'Edificio di prova'};
Map<String, Object?> _versione(String id, int n, [String stato = 'pronto']) => {'id': id, 'numero': n, 'stato': stato, 'nome_file': '$id.ifc', 'dimensione': 1000, 'creato_il': '2026-12-20T10:00:00'};

Map<String, Object?> _riepilogo({int cambiano = 2, int svuotate = 1, int errori = 1}) => {
      'righe': 10, 'elementi': 2, 'cambiano': cambiano, 'svuotate': svuotate, 'errori': errori, 'sconosciuti': 1, 'esempi_sconosciuti': ['AAAAAAAAAAAAAAAAAAAAAA'],
      'assenti': 0, 'avvisi': ['Colonne tolte dal file, che restano come sono: Codice [Tag]'], 'nuove': [{'campo': 'Gestione.Reparto', 'tipo': 'testo'}],
    }; // fmt: skip

Map<String, Object?> _correzione(String id, Map<String, Object?> altro) => {
      'id': id, 'modello_id': 'm1', 'versione_id': 'v2', 'titolo': 'Architettonico (v2)', 'origine': 'filtro', 'modello': 'Architettonico', 'sede_id': 7, 'numero': 2,
      'numero_nuovo': null, 'versione_nuova_id': null, 'elementi': 10, 'fase': 'da_compilare', 'stato': 'pronto', 'errore': null, 'nome_file': null, 'riepilogo': null,
      'esito': {'lettura': {'ripetuti': 0, 'mancanti': 0}}, 'revisione': 2, 'superata': false, 'creato_da': 'tecnico', 'creato_il': '2026-12-31T10:00:00',
      'richiesta': {'colonne': [{'attributo': 'Name'}, {'pset': 'Pset_WallCommon', 'nome': 'FireRating'}]}, ...altro,
    }; // fmt: skip

Map<String, Object?> _pianta(String id, String titolo, Map<String, Object?> altro) => {
      'id': id, 'sede_id': 7, 'padiglione_id': null, 'padiglione': null, 'titolo': titolo, 'piano': 'Piano terra', 'quota': 0.0, 'note': null, 'nome_file': '$id.dxf', 'dimensione': 1000,
      'unita_file': 'mm', 'unita': 'mm', 'misura_m': [16.0, 8.0], 'avviso_scala': null, 'layer': <Object>[], 'aspetto': null, 'posizione': null, 'statistiche': {'avvisi': <Object>[]},
      'impronta': 'i', 'revisione': 3, 'stato': 'pronto', 'errore': null, 'creato_il': '2026-12-31T10:00:00', ...altro,
    }; // fmt: skip

class _Server {
  final richieste = <String>[];
  final corpi = <String, Object?>{};
  Map<String, Object?> corrente = _correzione('c1', {});
  bool vuoto = false;
  int conflitti = 0;

  Future<http.Response> call(http.Request r) async {
    final p = r.url.path.replaceFirst('/api/v1/bim', '');
    final chiave = '${r.method} $p';
    richieste.add('$chiave${r.url.hasQuery ? '?${Uri.decodeQueryComponent(r.url.query)}' : ''}');
    if (r.method != 'GET' && (r.headers['content-type'] ?? '').startsWith('application/json') && r.body.isNotEmpty) corpi[chiave] = jsonDecode(r.body);
    switch (chiave) {
      case 'GET /modelli':
        return _json([
          {'id': 'm1', 'titolo': 'Architettonico', 'disciplina': 'architettonico', 'fase': 'progetto', 'versioni': [_versione('v2', 2), _versione('v1', 1)]},
        ]);
      case 'GET /versioni/v2/campi':
        return _json({'classi': {'IfcWall': 8, 'IfcDoor': 2}, 'piani': {'Piano terra': 10}, 'materiali': <String, Object>{}, 'pset': {'Pset_WallCommon': ['FireRating', 'IsExternal']}, 'quantita': <Object>[]});
      case 'GET /correzioni':
        return _json(vuoto ? <Object>[] : [
          corrente,
          _correzione('c2', {'titolo': 'Codici: Impianti (v1)', 'fase': 'scrittura', 'stato': 'errore', 'errore': 'Versione non creata: nel modello corretto cambiano anche 1 cose non chieste'}),
          _correzione('c3', {'titolo': 'Vecchia', 'fase': 'fatta', 'numero_nuovo': 3, 'esito': {'valori': 4}}),
        ]); // fmt: skip
      case 'POST /correzioni' || 'POST /correzioni/da-codici':
        return _json(corrente, 201);
      case 'GET /correzioni/c1':
        return _json(corrente);
      case 'POST /correzioni/c1/excel':
        corrente = _correzione('c1', {'fase': 'anteprima', 'nome_file': 'compilato.xlsx', 'riepilogo': _riepilogo(), 'revisione': 3});
        return _json(corrente);
      case 'POST /correzioni/c1/conferma':
        if (conflitti-- > 0) return _json({'detail': 'L\'anteprima è cambiata: guardarla di nuovo prima di confermare'}, 409);
        corrente = _correzione('c1', {'fase': 'fatta', 'numero_nuovo': 3, 'versione_nuova_id': 'v3', 'revisione': 5, 'esito': {'valori': 3, 'avvisi': <Object>[]}});
        return _json(corrente);
      case 'GET /correzioni/c1/righe':
        final esito = r.url.queryParameters['esito'];
        return _json({'totale': 1, 'pagina': 1, 'per_pagina': 100, 'righe': [
          {'guid': 'g', 'classe': 'IfcWall', 'elemento': 'Muro 1', 'piano': 'Piano terra', 'campo': 'Nome [Name]', 'prima': 'Muro 1', 'dopo': esito == 'svuota' ? null : 'Parete 1',
            'esito': esito, 'motivo': esito == 'errore' ? 'serve un numero' : null},
        ]}); // fmt: skip
      case 'GET /piante':
        return _json(vuoto ? <Object>[] : [
          _pianta('p1', 'Pianta terra', {'posizione': {'rotazione': 12.5, 'scala': 1.1}, 'avviso_scala': 'La scala non è 1: il disegno va ingrandito 1,1 volte. Controlla i punti'}),
          _pianta('p2', 'Pianta rotta', {'stato': 'errore', 'errore': 'È un DWG: aprirlo nel CAD', 'impronta': null, 'misura_m': null}),
        ]); // fmt: skip
      case 'GET /piante/piani':
        return _json([{'nome': 'Piano terra', 'quota': 0, 'modello': 'A'}, {'nome': 'Piano primo', 'quota': 3.3, 'modello': 'A'}]);
      case 'GET /piante/archivio':
        return _json({'cartella': '', 'cartelle': <Object>[], 'file': [{'nome': 'primo.dxf', 'dimensione': 2048}], 'troncato': false});
      case 'GET /codici':
        return _json({'config': {'regole': [1], 'formati': <Object>[], 'piani': <Object>[]}, 'elenchi': <String, Object?>{}, 'avvisi': <Object>[], 'categorie': <Object>[]});
      case 'GET /verifiche':
        return _json([{'id': 'k1', 'tipo': 'dati', 'titolo': 'Codici: Architettonico (v2)', 'stato': 'pronto', 'versioni': ['v2'], 'parametri': {'controllo': 'codici'}, 'riepilogo': {'da_correggere': 3},
          'creato_il': '2026-12-31T10:00:00'}]); // fmt: skip
    }
    if (p.endsWith('/patrimonio/padiglioni/voci')) return _json({'voci': <Object>[]});
    if (p == '/bim3d/index.html') return http.Response('<!doctype html><html></html>', 200);
    return r.method == 'DELETE' ? http.Response('', 204) : _json(<String, Object?>{});
  }
}

Utente _utente(String permesso, [String? modelli]) => Utente.daJson({
      'id': 'u1', 'username': 'tecnico', 'nome_completo': 'Tecnico di prova', 'ruoli': <String>[],
      'voci': {for (final s in schedeDi('bim')) s.chiave: s.chiave == 'bim.modelli' ? modelli ?? permesso : permesso},
      'ente': {'codice': 'prova', 'nome': 'Ente di prova', 'moduli': <String>[]},
    }); // fmt: skip

Future<(_Server, StatoBim, List<String>)> _apri(WidgetTester tester, Widget pagina,
    {Size misura = const Size(1400, 1100), String permesso = 'usa', String? modelli, _Server? server, StatoBim? conStato}) async {
  tester.view.physicalSize = misura;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  addTearDown(PermessoScheda.azzera);
  addTearDown(() => CaricamentoBim.corrente.value = null);
  final s = server ?? _Server();
  final api = ApiClient('http://prova', client: MockClient(s.call));
  final viste = <String>[];
  final stato = (conStato ?? StatoBim())
    ..scegliSede(_sede)
    ..vaiA = viste.add;
  await tester.pumpWidget(MultiProvider(
    key: UniqueKey(),
    providers: [
      Provider<ApiClient>.value(value: api),
      ChangeNotifierProvider<AuthState>(create: (_) => AuthState(api)..utente = _utente(permesso, modelli)),
      ChangeNotifierProvider<StatoBim>.value(value: stato),
    ],
    child: MaterialApp(key: UniqueKey(), home: Scaffold(body: PermessoScheda(soloConsultazione: permesso == 'mostra', child: pagina))),
  ));
  await tester.pumpAndSettle();
  return (s, stato, viste);
}

Future<void> _tocca(WidgetTester tester, Finder f) async {
  await tester.ensureVisible(f);
  await tester.pumpAndSettle();
  await tester.tap(f);
  await tester.pumpAndSettle();
}

Finder _k(String k) => find.byKey(ValueKey(k));

void main() {
  group('Correzioni', () {
    testWidgets('elenco: stati, errori e scarica; vuoto', (tester) async {
      await _apri(tester, const CorrezioniBim());
      expect(find.text('Excel da compilare'), findsOneWidget);
      expect(find.text('Versione non creata'), findsOneWidget);
      expect(find.text('Creata la versione 3'), findsOneWidget);
      expect(find.textContaining('cose non chieste'), findsOneWidget);
      expect(find.byType(ScaricaTabella), findsOneWidget);
      await _apri(tester, const CorrezioniBim(), server: _Server()..vuoto = true);
      expect(find.text('Nessuna correzione su questa sede'), findsOneWidget);
      expect(find.textContaining('Quella di partenza non si tocca'), findsOneWidget);
    });

    testWidgets('dalla versione: classi, dati, proprietà nuova; poi Excel, anteprima e versione', (tester) async {
      final (s, stato, viste) = await _apri(tester, const ModelliBim());
      // solo l'ultima versione si corregge
      expect(_k('bim-correggi-v2'), findsOneWidget);
      expect(_k('bim-correggi-v1'), findsNothing);
      await _tocca(tester, _k('bim-correggi-v2'));
      await _tocca(tester, _k('correzione-classe-IfcWall'));
      await _tocca(tester, _k('correzione-attributo-Tag'));
      await _tocca(tester, find.text('Pset_WallCommon'));
      await _tocca(tester, find.text('FireRating'));
      await tester.enterText(_k('correzione-gruppo'), 'Gestione');
      await tester.enterText(_k('correzione-proprieta'), 'Reparto');
      await _tocca(tester, _k('modulo-salva'));
      expect(find.textContaining('non è nell\'elenco: premi «Aggiungi»'), findsOneWidget);
      await _tocca(tester, _k('correzione-aggiungi'));
      await _tocca(tester, _k('modulo-salva'));
      expect(s.corpi['POST /correzioni'], {
        'versione_id': 'v2',
        'colonne': [{'attributo': 'Name'}, {'attributo': 'Tag'}, {'pset': 'Pset_WallCommon', 'nome': 'FireRating'}, {'pset': 'Gestione', 'nome': 'Reparto', 'tipo': 'testo'}],
        'filtri': [{'campo': 'classe', 'op': '=', 'valore': 'IfcWall'}], 'modo': 'uno',
      }); // fmt: skip
      expect(_k('correzione-scarica'), findsOneWidget);
      expect(_k('correzione-conferma'), findsNothing, reason: 'prima si ricarica l\'Excel');
      expect(stato.aperti, isEmpty);
      expect(viste, isEmpty);
    });

    testWidgets('anteprima: che cosa cambia, celle svuotate solo per scelta, conflitto, versione creata', (tester) async {
      final s = _Server()..conflitti = 1;
      Future<FileScelto?> scegli(List<String> e) async => FileScelto('compilato.xlsx', Uint8List.fromList([1, 2]));
      final (_, stato, viste) = await _apri(tester, FinestraCorrezione(id: 'c1', scegli: scegli), server: s);
      await _tocca(tester, _k('correzione-ricarica'));
      expect(find.text('compilato.xlsx'), findsOneWidget);
      expect(find.text('Parete 1'), findsOneWidget);
      expect(find.textContaining('Una riga ha un GUID'), findsOneWidget);
      expect(find.textContaining('Proprietà nuova «Gestione.Reparto»'), findsOneWidget);
      expect(find.textContaining('Colonne tolte dal file'), findsOneWidget);
      expect(find.byType(ScaricaTabella), findsOneWidget);
      await _tocca(tester, _k('correzione-esito-errore'));
      expect(find.text('serve un numero'), findsOneWidget);
      expect(find.text('Una cella non si applica: resta il valore di adesso.'), findsOneWidget);
      expect(find.text('Crea la versione con 2 valori'), findsOneWidget);
      await _tocca(tester, _k('correzione-svuota'));
      expect(find.text('Crea la versione con 3 valori'), findsOneWidget);
      await tester.enterText(_k('correzione-nota'), 'Sopralluogo');
      await _tocca(tester, _k('correzione-conferma'));
      expect(find.textContaining('L\'anteprima è cambiata'), findsOneWidget);
      await _tocca(tester, _k('correzione-conferma'));
      expect(s.corpi['POST /correzioni/c1/conferma'], {'revisione': 3, 'svuota': true, 'nota': 'Sopralluogo'});
      expect(find.textContaining('Creata la versione 3: 3 valori corretti'), findsOneWidget);
      expect(stato.aperti, isEmpty);
      expect(viste, isEmpty);
    });

    testWidgets('niente da scrivere, superata, sola lettura', (tester) async {
      final s = _Server()..corrente = _correzione('c1', {'fase': 'anteprima', 'riepilogo': _riepilogo(cambiano: 0, svuotate: 0), 'superata': true});
      await _apri(tester, const FinestraCorrezione(id: 'c1'), server: s, permesso: 'mostra');
      expect(find.text('Niente da scrivere'), findsOneWidget);
      expect(find.textContaining('ha già una versione più nuova'), findsOneWidget);
      expect(tester.widget<FilledButton>(_k('correzione-conferma')).onPressed, isNull);
    });

    testWidgets('da Esplora: la ricerca del visualizzatore', (tester) async {
      final controllo = ControlloVistaBim();
      final stato = StatoBim()
        ..scegliSede(_sede)
        ..apri(const [ModelloAperto(versione: 'v2', modello: 'm1', titolo: 'Architettonico', numero: 2)]);
      final (s, _, _) = await _apri(tester, VisualizzatoreBim(modo: 'esplora', controllo: controllo), conStato: stato);
      final messaggio = {'tipo': 'correggi', 'ricerca': {'versioni': ['v2'], 'filtri': [{'campo': 'nome', 'op': 'contiene', 'valore': 'x'}], 'modo': 'tutti', 'totale': 4}}; // fmt: skip
      controllo.suMessaggio!(messaggio);
      await tester.pumpAndSettle();
      expect(find.text('I 4 trovati con la ricerca.'), findsOneWidget);
      await _tocca(tester, _k('modulo-salva'));
      expect((s.corpi['POST /correzioni']! as Map)['filtri'], [{'campo': 'nome', 'op': 'contiene', 'valore': 'x'}]);
      // chi non può creare versioni lo sa subito
      final altro = ControlloVistaBim();
      await _apri(tester, VisualizzatoreBim(modo: 'esplora', controllo: altro), modelli: 'mostra',
          conStato: StatoBim()..scegliSede(_sede)..apri(const [ModelloAperto(versione: 'v2', modello: 'm1', titolo: 'A')]));
      altro.suMessaggio!(messaggio);
      await tester.pump();
      expect(find.textContaining('serve il permesso «Usa» su BIM → Modelli'), findsOneWidget);
    });

    testWidgets('dai codici: gli elementi con il codice mancante o errato', (tester) async {
      final (s, _, _) = await _apri(tester, const CodiciBim());
      await _tocca(tester, _k('controllo-k1'));
      await _tocca(tester, _k('codici-correggi'));
      await _tocca(tester, find.text('Codice doppio').last);
      await _tocca(tester, _k('modulo-salva'));
      expect(s.corpi['POST /correzioni/da-codici'], {'versione_id': 'v2', 'controlli': ['mancante', 'formato', 'doppio']});
      expect(_k('correzione-scarica'), findsOneWidget);
    });

    testWidgets('a 360 px', (tester) async {
      const telefono = Size(360, 760);
      await _apri(tester, const CorrezioniBim(), misura: telefono);
      final s = _Server()..corrente = _correzione('c1', {'fase': 'anteprima', 'riepilogo': _riepilogo()});
      await _apri(tester, const FinestraCorrezione(id: 'c1'), misura: telefono, server: s);
      expect(find.text('Muro 1'), findsWidgets);
      await _apri(tester, const ModelliBim(), misura: telefono);
      await _tocca(tester, _k('bim-correggi-v2'));
      expect(find.text('Correggi i dati in Excel'), findsOneWidget);
    });
  });

  group('Piante DXF', () {
    testWidgets('elenco, apertura sotto il modello, eliminazione', (tester) async {
      final stato = StatoBim()
        ..scegliSede(_sede)
        ..apri(const [ModelloAperto(versione: 'v2', modello: 'm1', titolo: 'A')]);
      final (s, _, viste) = await _apri(tester, const PianteDxfBim(), conStato: stato);
      expect(find.textContaining('millimetri · largo 16,00 m, alto 8,00 m · Posizionata con due punti, girata di 12,50°'), findsOneWidget);
      expect(find.textContaining('La scala non è 1'), findsOneWidget);
      expect(find.textContaining('È un DWG'), findsOneWidget);
      expect(find.byType(ScaricaTabella), findsOneWidget);
      expect(_k('pianta-apri-p2'), findsNothing);
      await _tocca(tester, _k('pianta-apri-p1'));
      expect(viste, ['Visualizzatore']);
      expect(stato.prendiDaMostrare(), [{'tipo': 'piante', 'piante': ['p1']}]);
      await _tocca(tester, _k('pianta-azioni-p1'));
      await _tocca(tester, find.text('Elimina'));
      await _tocca(tester, find.text('Conferma').evaluate().isEmpty ? find.byType(FilledButton).last : find.text('Conferma'));
      expect(s.richieste, contains('DELETE /piante/p1'));
    });

    testWidgets('nuova dall\'archivio con la quota del piano; modifica con la revisione', (tester) async {
      final (s, _, _) = await _apri(tester, const PianteDxfBim());
      await _tocca(tester, _k('pianta-nuova'));
      await _tocca(tester, _k('modulo-salva'));
      expect(find.text('Scegli il file DXF.'), findsOneWidget);
      await _tocca(tester, _k('pianta-archivio'));
      await _tocca(tester, find.text('primo.dxf'));
      await _tocca(tester, find.text('Nessuno: scrivo la quota'));
      await _tocca(tester, find.text('Piano primo (3,30 m)').last);
      await _tocca(tester, _k('modulo-salva'));
      expect(s.corpi['POST /piante'], {'titolo': 'primo', 'piano': 'Piano primo', 'quota': 3.3, 'padiglione_id': null, 'note': null, 'sede_id': 7, 'percorso': 'primo.dxf'});
      await _tocca(tester, _k('pianta-azioni-p1'));
      await _tocca(tester, find.text('Modifica i dati'));
      await tester.enterText(_k('pianta-quota'), 'x');
      await _tocca(tester, _k('modulo-salva'));
      expect(find.textContaining('La quota è un numero'), findsOneWidget);
      await tester.enterText(_k('pianta-quota'), '1,25');
      await _tocca(tester, _k('modulo-salva'));
      expect(s.corpi['PATCH /piante/p1'], {'titolo': 'Pianta terra', 'piano': null, 'quota': 1.25, 'unita': 'mm', 'padiglione_id': null, 'note': null, 'revisione': 3});
    });

    testWidgets('vuota, sola lettura e 360 px', (tester) async {
      await _apri(tester, const PianteDxfBim(), server: _Server()..vuoto = true, misura: const Size(360, 760));
      expect(find.text('Nessuna pianta per questa sede'), findsOneWidget);
      await _apri(tester, const PianteDxfBim(), misura: const Size(360, 760), permesso: 'mostra');
      expect(find.text('Pianta terra'), findsOneWidget);
      await tester.tap(_k('pianta-nuova'), warnIfMissed: false);
      await tester.pumpAndSettle();
      expect(find.text('Nuova pianta DXF'), findsNothing);
    });
  });

  test('un file grande si può leggere a fette', () async {
    final f = FileGrande(nome: 'a.dxf', dimensione: 3, leggi: (da, a) async => Uint8List.fromList([1, 2, 3]).sublist(da, a));
    expect(await f.leggi(1, 3), [2, 3]);
  });
}
