import 'dart:convert';
import 'dart:typed_data';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/stato/auth_state.dart';
import 'package:atti_pa/ui/bim/caricamento.dart';
import 'package:atti_pa/ui/bim/file_grande.dart';
import 'package:atti_pa/ui/bim/modulo_nuvola.dart';
import 'package:atti_pa/ui/bim/nuvole.dart';
import 'package:atti_pa/ui/bim/stato_bim.dart';
import 'package:atti_pa/ui/bim/vista_bim.dart';
import 'package:atti_pa/ui/bim/visualizzatore.dart';
import 'package:atti_pa/ui/permessi.dart';
import 'package:atti_pa/ui/scarica_tabella.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// BIM → Modelli → Rilievi (25/12/2026) con l'API finta (campi di api/src/routers/bim_nuvole.py), anche a 360 px.

http.Response _json(Object? corpo, [int stato = 200]) =>
    http.Response.bytes(utf8.encode(jsonEncode(corpo)), stato, headers: {'content-type': 'application/json'});

const _sede = <String, dynamic>{'id': 7, 'codice': '1ABC', 'nome': 'Edificio di prova'};

Map<String, Object?> _nuvola(String id, String titolo, Map<String, Object?> altro) => {
      'id': id, 'sede_id': 7, 'sede': '1ABC – Edificio di prova', 'padiglione_id': null, 'padiglione': null, 'titolo': titolo,
      'data_rilievo': '2026-03-04', 'eseguito_da': 'Studio di prova', 'note': null, 'nome_file': '$id.las', 'formato': 'las', 'dimensione': 650117000,
      'unita': 'm', 'asse_su': 'z', 'passo_mm': 5.0, 'punti_originali': 25000000, 'punti': 18400000, 'spazio_originale': 650117000,
      'spazio_dati': 221000000, 'spazio': 871117000, 'avanzamento': 100, 'originale': 'copia', 'visibile': true, 'impronta': 'i',
      'statistiche': {'passo_mm': 7.6, 'riquadro': [0, 0, 0, 12, 8, 6], 'avvisi': ['Sfoltimento allargato da 5 a 7.6 mm']},
      'allineamento': null, 'stato': 'pronto', 'errore': null, 'creato_il': '2026-12-25T10:00:00', ...altro,
    }; // fmt: skip

class _Server {
  final richieste = <String>[];
  final corpi = <String, Object?>{};
  bool conRilievi = true;

  Future<http.Response> call(http.Request r) async {
    final p = r.url.path.replaceFirst('/api/v1/bim', '');
    final chiave = '${r.method} $p';
    richieste.add(chiave);
    if (r.method != 'GET' && (r.headers['content-type'] ?? '').startsWith('application/json') && r.body.isNotEmpty) corpi[chiave] = jsonDecode(r.body);
    if (p == '/bim3d/index.html') return http.Response('<!doctype html><html></html>', 200);
    switch (chiave) {
      case 'GET /nuvole':
        if (!conRilievi) return _json(<Object>[]);
        if (r.url.queryParameters['eliminate'] == '1') return _json([_nuvola('x', 'Vecchio', {'eliminato_il': '2026-12-20T10:00:00'})]);
        return _json([
          _nuvola('a', 'Piano terra', {'allineamento': {'modo': 'punti', 'errore_mm': 5.7, 'coppie': [1, 2, 3], 'traslazione': [1, 2, 3], 'rotazione': 4, 'perno': [6, 4, 0]}}),
          _nuvola('b', 'Facciata', {'stato': 'errore', 'errore': 'Il file LAS è incompleto', 'visibile': false, 'impronta': null, 'punti': null, 'statistiche': null, 'originale': 'archivio', 'spazio': 0}),
        ]); // fmt: skip
      case 'GET /nuvole/limiti':
        return _json({'limiti': {'dimensione_massima_mb': 4096, 'punti_letti_massimi': 500000000, 'punti_massimi': 20000000, 'spazio_totale_mb': 10240,
          'passo_mm': 5, 'memoria_mb': 1000}, 'occupato': 1742234000, 'libero': 19327352832}); // fmt: skip
      case 'POST /caricamenti':
        return _json({'id': 'c1', 'pezzo': 8, 'pezzi': 2}, 201);
      case 'GET /nuvole/archivio':
        return _json({'cartella': '', 'cartelle': <Object>[], 'file': [{'nome': 'torre.e57', 'dimensione': 2048}], 'troncato': false});
      case 'GET /modelli':
        return _json(<Object>[]);
    }
    if (p.endsWith('/patrimonio/padiglioni/voci')) return _json({'voci': <Object>[]});
    return r.method == 'DELETE' ? http.Response('', 204) : _json(<String, Object?>{});
  }
}

Utente _utente(String permesso) => Utente.daJson({
      'id': 'u1', 'username': 'tecnico', 'nome_completo': 'Tecnico di prova', 'ruoli': <String>[],
      'voci': {for (final s in schedeDi('bim')) s.chiave: permesso},
      'ente': {'codice': 'prova', 'nome': 'Ente di prova', 'moduli': <String>[]},
    }); // fmt: skip

Future<(_Server, StatoBim, List<String>)> _apri(WidgetTester tester, Widget pagina,
    {Size misura = const Size(1400, 1000), String permesso = 'usa', _Server? server, StatoBim? conStato}) async {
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
    providers: [
      Provider<ApiClient>.value(value: api),
      ChangeNotifierProvider<AuthState>(create: (_) => AuthState(api)..utente = _utente(permesso)),
      ChangeNotifierProvider<StatoBim>.value(value: stato),
    ],
    child: MaterialApp(key: UniqueKey(), home: Scaffold(body: PermessoScheda(soloConsultazione: permesso == 'mostra', child: pagina))),
  ));
  await tester.pumpAndSettle();
  return (s, stato, viste);
}

void main() {
  test('i formati che non si leggono dicono la conversione da fare', () {
    expect(rifiutoNuvola('Piano terra.LAZ'), isNull);
    expect(rifiutoNuvola('a.e57'), isNull);
    expect(rifiutoNuvola('a.rcp'), contains('esportalo in E57'));
    expect(rifiutoNuvola('a.xyz'), contains('CloudCompare'));
    expect(rifiutoNuvola('senza'), contains('servono LAS, LAZ, PLY o E57'));
    expect(numeroPunti(18400000), '18,4 milioni di punti');
    expect(numeroPunti(399142), '399.142 punti');
  });

  testWidgets('elenco: stato, punti, spazio, posizione, avvisi ed eliminati', (tester) async {
    final (s, stato, viste) = await _apri(tester, const NuvoleBim());
    expect(find.textContaining('18,4 milioni di punti · nel file 25,0 milioni di punti · al più un punto ogni 7,6 mm'), findsOneWidget);
    expect(find.text('Rilievo del 04/03/2026'), findsNWidgets(2));
    expect(find.textContaining('Allineata con 3 coppie di punti, errore 5,7 mm'), findsOneWidget);
    expect(find.textContaining('Sfoltimento allargato'), findsOneWidget);
    expect(find.text('Il file LAS è incompleto'), findsOneWidget);
    expect(find.textContaining('resta dov\'è, nell\'archivio'), findsOneWidget);
    expect(find.textContaining('I rilievi di tutte le sedi occupano'), findsOneWidget);
    expect(find.byType(ScaricaTabella), findsOneWidget);
    // quello non pronto non si apre
    expect(find.byKey(const ValueKey('nuvola-apri-b')), findsNothing);
    await tester.tap(find.byKey(const ValueKey('nuvola-apri-a')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('nuvola-da-sola')));
    await tester.pumpAndSettle();
    expect(stato.nuvole, {'a': 'Piano terra'});
    expect(viste, ['Visualizzatore']);
    // eliminazione logica, poi lo spazio
    await tester.tap(find.byKey(const ValueKey('nuvola-azioni-a')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Elimina'));
    await tester.pumpAndSettle();
    expect(find.textContaining('I file restano'), findsOneWidget);
    await tester.tap(find.text('Conferma'));
    await tester.pumpAndSettle();
    expect(s.richieste, contains('DELETE /nuvole/a'));
    expect(stato.nuvole, isEmpty);
    await tester.tap(find.byKey(const ValueKey('nuvole-eliminate')));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.byKey(const ValueKey('nuvola-libera-x')));
    await tester.tap(find.byKey(const ValueKey('nuvola-libera-x')));
    await tester.pumpAndSettle();
    expect(find.textContaining('Si cancellano per sempre'), findsOneWidget);
    await tester.tap(find.text('Conferma'));
    await tester.pumpAndSettle();
    expect(s.corpi['POST /nuvole/x/libera'], {'cosa': 'tutto', 'conferma': 'Vecchio'});
  });

  testWidgets('nuovo rilievo dall\'archivio e dal computer', (tester) async {
    final (s, _, _) = await _apri(tester, const NuvoleBim());
    await tester.tap(find.byKey(const ValueKey('nuvola-nuova')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('modulo-salva')));
    await tester.pumpAndSettle();
    expect(find.text('Scegli il file della nuvola di punti.'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('nuvola-archivio')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('torre.e57'));
    await tester.pumpAndSettle();
    expect(tester.widget<TextField>(find.byKey(const ValueKey('nuvola-titolo'))).controller!.text, 'torre');
    await tester.enterText(find.byKey(const ValueKey('nuvola-passo')), '2,5');
    await tester.tap(find.byKey(const ValueKey('modulo-salva')));
    await tester.pumpAndSettle();
    final corpo = s.corpi['POST /nuvole']! as Map;
    expect((corpo['percorso'], corpo['passo_mm'], corpo['sede_id'], corpo['unita'], corpo['asse_su']), ('torre.e57', 2.5, 7, 'm', 'z'));
    // il caricamento a pezzi dice al server che è una nuvola
    CaricamentoBim.avvia(ApiClient('http://prova', client: MockClient(s.call)), FileGrande(nome: 'a.las', dimensione: 10, leggi: (da, a) async => Uint8List(a - da)),
        (id) async => s.richieste.add('finito $id'), tipo: 'nuvola');
    await tester.pumpAndSettle();
    expect(s.corpi['POST /caricamenti'], {'tipo': 'nuvola', 'nome': 'a.las', 'dimensione': 10});
    expect(s.richieste, containsAllInOrder(['PUT /caricamenti/c1/0', 'PUT /caricamenti/c1/1', 'finito c1']));
    expect(find.text('a.las caricato: la preparazione parte da sola.'), findsOneWidget);
  });

  testWidgets('posizione a mano, nuova preparazione, limiti', (tester) async {
    final (s, _, _) = await _apri(tester, const NuvoleBim());
    Future<void> menu(String voce) async {
      await tester.tap(find.byKey(const ValueKey('nuvola-azioni-a')));
      await tester.pumpAndSettle();
      await tester.tap(find.text(voce));
      await tester.pumpAndSettle();
    }

    await menu('Scrivi la posizione');
    await tester.enterText(find.byKey(const ValueKey('nuvola-posizione-0')), '-12,25');
    await tester.tap(find.byKey(const ValueKey('modulo-salva')));
    await tester.pumpAndSettle();
    expect(s.corpi['PUT /nuvole/a/allineamento'], {'modo': 'mano', 'traslazione': [-12.25, 2, 3], 'rotazione': 4, 'perno': [6, 4, 0]});
    await menu('Prepara di nuovo');
    await tester.tap(find.byKey(const ValueKey('modulo-salva')));
    await tester.pumpAndSettle();
    expect(s.corpi['POST /nuvole/a/riprepara'], {'passo_mm': 5, 'unita': 'm', 'asse_su': 'z'});
    await tester.tap(find.byKey(const ValueKey('nuvole-limiti')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const ValueKey('limite-spazio_totale_mb')), '20480');
    await tester.ensureVisible(find.byKey(const ValueKey('modulo-salva')));
    await tester.tap(find.byKey(const ValueKey('modulo-salva')));
    await tester.pumpAndSettle();
    expect((s.corpi['PUT /nuvole/limiti']! as Map)['spazio_totale_mb'], 20480);
  });

  testWidgets('con «Mostra» si guarda soltanto; telefono; sede senza rilievi', (tester) async {
    final (s, stato, _) = await _apri(tester, const NuvoleBim(), misura: const Size(360, 760), permesso: 'mostra');
    expect(tester.takeException(), isNull);
    await tester.tap(find.byKey(const ValueKey('nuvola-nuova')), warnIfMissed: false);
    await tester.pumpAndSettle();
    expect(find.text('Nuovo rilievo'), findsOneWidget); // la finestra non si apre
    await tester.scrollUntilVisible(find.byKey(const ValueKey('nuvola-originale-a')), 200);
    await tester.tap(find.byKey(const ValueKey('nuvola-originale-a')), warnIfMissed: false);
    expect(find.byKey(const ValueKey('nuvole-limiti')), findsNothing);
    expect(s.richieste.where((r) => !r.startsWith('GET')), isEmpty);
    expect(stato.nuvole, isEmpty);
    await _apri(tester, const NuvoleBim(), misura: const Size(360, 760), server: _Server()..conRilievi = false);
    expect(find.text('Nessun rilievo per questa sede'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('il visualizzatore si apre con il solo rilievo', (tester) async {
    final controllo = ControlloVistaBim();
    final stato = StatoBim()
      ..scegliSede(_sede)
      ..mostraNuvola('a', 'Piano terra');
    await _apri(tester, VisualizzatoreBim(controllo: controllo), conStato: stato);
    expect(find.text('Piano terra'), findsOneWidget);
    final m = controllo.ultimo('apri')!;
    expect(m['versioni'], isEmpty);
    expect(m['nuvole'], ['a']);
    stato.togliNuvola('a');
    await tester.pumpAndSettle();
    expect(find.text('Scegli i modelli da aprire'), findsOneWidget);
  });
}
