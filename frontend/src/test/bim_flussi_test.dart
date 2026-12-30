import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/stato/auth_state.dart';
import 'package:atti_pa/ui/bim/approvazioni.dart';
import 'package:atti_pa/ui/bim/bacheca.dart';
import 'package:atti_pa/ui/bim/bim_page.dart';
import 'package:atti_pa/ui/bim/cronologia.dart';
import 'package:atti_pa/ui/bim/segnalazioni.dart';
import 'package:atti_pa/ui/bim/stato_bim.dart';
import 'package:atti_pa/ui/navigazione.dart';
import 'package:atti_pa/ui/permessi.dart';
import 'package:atti_pa/ui/scarica_tabella.dart';
import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// BIM, flussi (25/12/2026): cronologia, storia di un elemento, bacheca, persone, documenti, avvisi e approvazioni con l'API finta
/// (forme di api/src/routers/bim_flussi.py).

http.Response _json(Object? corpo, [int stato = 200]) =>
    http.Response.bytes(utf8.encode(jsonEncode(corpo)), stato, headers: {'content-type': 'application/json'});

const _sede = {'id': 7, 'codice': '1ABC', 'nome': 'Edificio di prova'};
const _guid = '0aaaaaaaaaaaaaaaaaaaa1';
const _computer = Size(1400, 900);
const _telefono = Size(360, 760);

class _Server {
  final richieste = <String>[];
  final corpi = <String, Object?>{};
  Map<String, Object?>? confronto;
  String stato = 'in_verifica';
  List<String> azioni = ['approva', 'respingi'];
  Map<String, Object?> documento = {'id': 'd1', 'origine': 'archivio', 'nome': 'relazione.pdf', 'percorso': '26/relazione.pdf', 'dimensione': 2048};

  Map<String, Object?> _s(String id, int n, String titolo, String stato, {String? scadenza}) => {
        'id': id, 'numero': n, 'titolo': titolo, 'stato': stato, 'tipo': 'Problema', 'priorita': 'Alta', 'assegnato_a': 'Anna Prova', 'assegnato_id': 'u2',
        'scadenza': scadenza, 'etichette': <String>[], 'versioni': <String>[], 'origine': 'clash', 'commenti': 0, 'creato_da': 'tecnico',
        'creato_il': '2026-12-20T09:00:00', 'tavola': null, 'sede_id': 7,
      }; // fmt: skip

  Map<String, Object?> get approvazione => {
        'oggetto_tipo': 'versione', 'oggetto_id': 'v2', 'titolo': 'Architettonico (v2)', 'sede_id': 7, 'stato': stato, 'nome_stato': 'In verifica',
        'autore': 'tecnico', 'verifica': {'id': 'u3', 'nome': 'Bruno Prova'}, 'approva': {'id': 'u1', 'nome': 'Tecnico di prova'},
        'verificata_il': '2026-12-22T10:00:00', 'aggiornato_il': '2026-12-22T10:00:00', 'azioni': azioni, 'impedimenti': <String, Object?>{},
        'tocca_a_me': azioni.contains('approva'), 'sede': _sede,
        'registro': [{'azione': 'manda', 'da': 'in_lavorazione', 'a': 'in_verifica', 'utente': 'Tecnico di prova', 'nota': 'Pronta', 'persone':
          'Verifica: Bruno Prova; Approva: Tecnico di prova', 'quando': '2026-12-21T10:00:00'}],
      }; // fmt: skip

  Future<http.Response> call(http.Request r) async {
    final p = r.url.path.replaceFirst('/api/v1/bim', '');
    final chiave = '${r.method} $p';
    richieste.add('$chiave${r.url.hasQuery ? '?${Uri.decodeQueryComponent(r.url.query)}' : ''}');
    if ((r.headers['content-type'] ?? '').startsWith('application/json') && r.body.isNotEmpty) corpi[chiave] = jsonDecode(r.body);
    final intera = {..._s('s1', 4, 'Tubo nella parete', 'In corso'), 'sede': _sede, 'viste': <Object>[], 'documenti': [documento],
      'commenti': [{'id': 'c1', 'testo': 'Sollecito', 'autore': 'tecnico', 'data': '2026-12-21T10:00:00', 'mio': true},
        {'id': 'c2', 'testo': 'Visto', 'autore': 'anna', 'data': '2026-12-22T10:00:00', 'mio': false}],
      'storico': [{'campo': 'stato', 'prima': 'Aperta', 'dopo': 'In corso', 'utente': 'anna', 'quando': '2026-12-21T10:00:00'},
        {'campo': 'documento', 'prima': null, 'dopo': 'relazione.pdf', 'utente': 'anna', 'quando': '2026-12-20T10:00:00'}]}; // fmt: skip
    switch (chiave) {
      case 'GET /cronologia':
        return _json({'totale': 2, 'persone': [{'utente': 'tecnico', 'nome': 'Tecnico di prova'}], 'modelli': [{'id': 'm1', 'titolo': 'Architettonico'}],
          'righe': [
            {'id': 'v2', 'numero': 2, 'nome_file': 'a.ifc', 'stato': 'pronto', 'nota': 'Tolte le porte', 'creato_da': 'tecnico', 'caricata_da': 'Tecnico di prova',
              'creato_il': '2026-12-21T10:00:00', 'modello_id': 'm1', 'modello': 'Architettonico', 'disciplina': 'architettonico',
              'precedente': {'id': 'v1', 'numero': 1}, 'confronto': confronto, 'confrontabile': true, 'approvazione': 'in_verifica'},
            {'id': 'v1', 'numero': 1, 'nome_file': 'a.ifc', 'stato': 'pronto', 'nota': null, 'creato_da': 'tecnico', 'caricata_da': 'Tecnico di prova',
              'creato_il': '2026-12-20T10:00:00', 'modello_id': 'm1', 'modello': 'Architettonico', 'precedente': null, 'confronto': null,
              'confrontabile': false, 'approvazione': 'superata'},
          ]}); // fmt: skip
      case 'POST /cronologia/confronti':
        return _json(confronto = {'id': 'q1', 'stato': 'pronto', 'aggiunti': 3, 'modificati': 1, 'tolti': 0}, 201);
      case 'GET /cronologia/confronti/q1':
        return _json({'id': 'q1', 'stato': 'pronto', 'totale': 1, 'avvisi': <String>[], 'elementi': [
          {'chiave': 'k', 'tipo': 'modificato', 'versione': 'v2', 'guid': _guid, 'classe': 'IfcWall', 'nome': 'Muro 1', 'piano': 'Terra',
            'campi': [{'campo': 'nome', 'prima': 'Muro', 'dopo': 'Muro 1'}, {'campo': 'box', 'prima': [1], 'dopo': [2]}]}]}); // fmt: skip
      case 'GET /elementi/$_guid/storia':
        Map<String, Object?> v(int n) => {'id': 'v$n', 'numero': n, 'creato_il': '2026-12-2${n}T10:00:00', 'creato_da': 'tecnico', 'nota': null};
        return _json({'guid': _guid, 'modello': {'id': 'm1', 'titolo': 'Architettonico'}, 'altre_prima_di': null, 'righe': [
          {'versione': v(4), 'esito': 'modificato', 'da_versione': 2, 'elemento': {'id': 1}, 'campi': [{'campo': 'pset.Pset_WallCommon.IsExternal', 'prima': true, 'dopo': false}]},
          {'versione': v(3), 'esito': 'non_letta', 'da_versione': 2, 'elemento': null, 'campi': <Object>[], 'motivo': 'La versione non è stata convertita'},
          {'versione': v(2), 'esito': 'aggiunto', 'da_versione': 1, 'elemento': {'id': 1}, 'campi': <Object>[]},
          {'versione': v(1), 'esito': 'assente', 'da_versione': null, 'elemento': null, 'campi': <Object>[]}]}); // fmt: skip
      case 'GET /segnalazioni':
        return _json([_s('s1', 4, 'Tubo nella parete', 'In corso'), _s('s2', 3, 'Porta mancante', 'Aperta', scadenza: '2026-01-01'),
          _s('s3', 2, 'Foro da chiudere', 'Da verificare'), _s('s4', 1, 'Vecchia', 'Chiusa', scadenza: '2026-01-01')]); // fmt: skip
      case 'GET /segnalazioni/s1' || 'PATCH /segnalazioni/s1':
        return _json(intera);
      case 'POST /segnalazioni/s1/commenti/c1/email':
        final corpo = corpi[chiave]! as Map;
        const nomi = {'u2': 'Anna Prova', 'u3': 'Bruno Prova'};
        return _json({'oggetto': 'AURA – BIM: segnalazione n. 4', 'testo': 'Tecnico di prova ti scrive…', 'posta': true, 'inviata': corpo['conferma'] == true,
          'destinatari': [for (final id in corpo['destinatari'] as List? ?? ['u2'])
            {'id': id, 'nome': nomi[id], 'email': id == 'u2' ? 'anna@example.it' : null, 'problema': id == 'u2' ? null : 'non ha un indirizzo e-mail in AURA', 'accesso': true}]}); // fmt: skip
      case 'GET /segnalazioni/s1/archivio':
        final dove = r.url.queryParameters['cartella'] ?? '';
        const inizio = {'nome': 'Contratto 25L07 Caldaia', 'percorso': '25/L/25L07_Caldaia'};
        return _json(dove.isEmpty
            ? {'cartella': '', 'cartelle': [inizio], 'file': <Object>[], 'troncato': false}
            : {'cartella': dove, 'cartelle': <Object>[], 'file': [{'nome': 'verbale.pdf', 'dimensione': 10}], 'troncato': false, 'inizio': inizio});
      case 'GET /utenti':
        return _json([{'id': 'u2', 'nome': 'Anna Prova', 'utente': 'anna', 'ufficio': 'Tecnico', 'accesso': true},
          {'id': 'u3', 'nome': 'Bruno Prova', 'utente': 'bruno', 'ufficio': null, 'accesso': false}]); // fmt: skip
      case 'GET /avvisi/preferenze':
        return _json({'attivi': true, 'email': null, 'posta': true});
      case 'PUT /avvisi/preferenze':
        return _json({'attivi': false, 'email': null, 'posta': true});
      case 'GET /approvazioni':
        if (r.url.queryParameters['oggetto_tipo'] == 'serie') return _json([{...approvazione, 'oggetto_tipo': 'serie', 'oggetto_id': 's1', 'titolo': 'Esecutivo', 'tocca_a_me': false}]);
        return _json([approvazione, {...approvazione, 'oggetto_id': 'v9', 'titolo': 'Impianti (v1)', 'stato': 'in_lavorazione', 'azioni': ['manda'], 'tocca_a_me': false}]);
      case 'GET /approvazioni/regola':
        return _json({'chi_carica_approva': false, 'modificabile': false});
      case 'GET /approvazioni/versione/v2':
        return _json(approvazione);
      case 'POST /approvazioni/versione/v2':
        stato = 'respinta';
        azioni = ['manda'];
        return _json(approvazione);
    }
    return _json(<String, Object?>{}, r.method == 'POST' ? 201 : 200);
  }
}

Finder _k(String chiave) => find.byKey(ValueKey(chiave));

Future<_Server> _apri(WidgetTester tester, Widget pagina, {Size misura = _computer, String permesso = 'usa', bool sede = true}) async {
  tester.view.physicalSize = misura;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  addTearDown(PermessoScheda.azzera);
  final s = _Server();
  final api = ApiClient('http://prova', client: MockClient(s.call));
  final stato = StatoBim();
  if (sede) stato.scegliSede(Map<String, dynamic>.from(_sede));
  final utente = Utente.daJson({
    'id': 'u1', 'username': 'tecnico', 'nome_completo': 'Tecnico di prova', 'ruoli': <String>[],
    'voci': {for (final s in schedeDi('bim')) s.chiave: permesso},
    'ente': {'codice': 'prova', 'nome': 'Ente di prova', 'moduli': <String>[]},
  }); // fmt: skip
  await tester.pumpWidget(MultiProvider(
    providers: [
      Provider<ApiClient>.value(value: api),
      ChangeNotifierProvider<AuthState>(create: (_) => AuthState(api)..utente = utente),
    ],
    child: MaterialApp(
      home: Scaffold(
        body: ChangeNotifierProvider<StatoBim>.value(
          value: stato,
          child: PermessoScheda(soloConsultazione: permesso == 'mostra', child: pagina),
        ),
      ),
    ),
  ));
  await tester.pumpAndSettle();
  return s;
}

Future<void> _tocca(WidgetTester tester, Finder f) async {
  await tester.ensureVisible(f);
  await tester.pumpAndSettle();
  await tester.tap(f);
  await tester.pumpAndSettle();
}

/// Testi lunghi chiusi in una colonna sottile, come in bim_test.dart.
void _leggibile(WidgetTester tester) {
  final schiacciati = <String>[];
  void visita(RenderObject o) {
    if (o is RenderParagraph && o.hasSize && o.text.toPlainText().length >= 40 && o.size.width < _telefono.width * 0.4) schiacciati.add(o.text.toPlainText());
    o.visitChildren(visita);
  }

  visita(tester.binding.rootElement!.renderObject!);
  expect(schiacciati, isEmpty);
}

void main() {
  group('collegamenti delle e-mail', () {
    testWidgets('dal collegamento alla segnalazione, con la sua sede', (tester) async {
      NavigazioneAura.istanza.vai('bim', scheda: 'Cantiere e BCF', parametri: const {'oggetto': 's1'});
      final s = await _apri(tester, const BimPage(scheda: 'Cantiere e BCF'), sede: false);
      expect(s.richieste, contains('GET /segnalazioni?sede_id=7'));
      expect(find.text('1ABC – Edificio di prova'), findsOneWidget);
      expect(tester.widget<Text>(_k('segnalazione-dettaglio')).data, '4. Tubo nella parete');
    });

    testWidgets('dal collegamento all\'approvazione', (tester) async {
      NavigazioneAura.istanza.vai('bim', scheda: 'Modelli', parametri: const {'oggetto': 'versione:v2'});
      await _apri(tester, const BimPage(scheda: 'Modelli'), sede: false);
      expect(find.text('Revisione e approvazione'), findsOneWidget);
      expect(tester.widget<Text>(_k('approvazione-titolo')).data, 'Architettonico (v2)');
    });
  });

  for (final misura in [_computer, _telefono]) {
    testWidgets('cronologia: nessun numero prima del confronto, poi conteggi ed elementi (${misura.width.round()} px)', (tester) async {
      final s = await _apri(tester, const CronologiaBim(), misura: misura);
      expect(find.text('Non ancora confrontata con la versione 1'), findsOneWidget);
      expect(find.text('Tolte le porte'), findsOneWidget);
      expect(find.text('In verifica'), findsOneWidget);
      if (misura == _telefono) _leggibile(tester);
      final t = tester.widget<ScaricaTabella>(find.byType(ScaricaTabella));
      expect((await t.righe!()).first.length, t.intestazioni!.length);
      await _tocca(tester, _k('cronologia-confronta-v2'));
      expect(s.corpi['POST /cronologia/confronti'], {'versione_id': 'v2'});
      expect(find.text('Rispetto alla versione 1: 3 aggiunti, 1 modificati, 0 tolti'), findsOneWidget);
      await _tocca(tester, _k('cronologia-confronto-v2'));
      expect(find.text('Architettonico: versione 1 → 2'), findsOneWidget);
      await _tocca(tester, find.text('Muro – Muro 1'));
      expect(find.text('Nome: Muro → Muro 1'), findsOneWidget);
      expect(find.text('Posizione o ingombro: cambiata'), findsOneWidget);
      await _tocca(tester, find.text('Storia'));
      expect(find.text('IsExternal', findRichText: true), findsNothing);
      expect(find.text('Pset_WallCommon.IsExternal: Sì → No'), findsOneWidget);
      expect(find.text('Rispetto alla versione 2'), findsOneWidget); // la 3 non si è potuta leggere
      expect(find.text('La versione non è stata convertita'), findsOneWidget);
      if (misura == _telefono) _leggibile(tester);
    });
  }

  testWidgets('cronologia: filtri, nota, storia da un GUID; con «Mostra» non si confronta né si scrive', (tester) async {
    var s = await _apri(tester, const CronologiaBim());
    await tester.tap(find.byType(DropdownButtonFormField<String?>).at(1));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Tecnico di prova').last);
    await tester.pumpAndSettle();
    expect(s.richieste.last, 'GET /cronologia?sede_id=7&persona=tecnico');
    await _tocca(tester, _k('cronologia-nota-v1'));
    await tester.enterText(_k('versione-nota'), ' Rilievo ');
    await _tocca(tester, _k('modulo-salva'));
    expect(s.corpi['PATCH /versioni/v1/nota'], {'nota': 'Rilievo'});
    await _tocca(tester, _k('cronologia-elemento'));
    await tester.enterText(_k('storia-guid'), 'corto');
    await _tocca(tester, _k('modulo-salva'));
    expect(find.text('Il GUID di un elemento IFC ha 22 caratteri.'), findsOneWidget);
    await tester.enterText(_k('storia-guid'), _guid);
    await _tocca(tester, _k('modulo-salva'));
    expect(s.richieste.last, 'GET /elementi/$_guid/storia?modello_id=m1');
    s = await _apri(tester, const CronologiaBim(), permesso: 'mostra');
    await tester.tap(_k('cronologia-confronta-v2'), warnIfMissed: false);
    await tester.pumpAndSettle();
    expect(s.richieste.where((r) => !r.startsWith('GET')), isEmpty);
  });

  group('segnalazioni', () {
    testWidgets('conteggi e bacheca: si trascina sul computer', (tester) async {
      final s = await _apri(tester, const SegnalazioniBim());
      for (final t in ['3 aperte', '1 da verificare', '1 scaduta']) {
        expect(find.text(t), findsOneWidget, reason: t);
      }
      await _tocca(tester, find.byIcon(Icons.view_kanban_outlined));
      expect(find.descendant(of: _k('bacheca-In corso'), matching: _k('bacheca-scheda-s1')), findsOneWidget);
      final da = tester.getCenter(_k('bacheca-scheda-s1'));
      final gesto = await tester.startGesture(da);
      await gesto.moveBy(const Offset(30, 0));
      await tester.pump();
      await gesto.moveTo(tester.getCenter(_k('bacheca-Da verificare')));
      await tester.pump();
      await gesto.up();
      await tester.pumpAndSettle();
      expect(s.corpi['PATCH /segnalazioni/s1'], {'stato': 'Da verificare'});
      await _tocca(tester, _k('bacheca-scheda-s1')); // il dettaglio al posto della bacheca, con il ritorno
      expect(_k('segnalazione-dettaglio'), findsOneWidget);
      await tester.tap(find.byTooltip('Torna all\'elenco'));
      await tester.pumpAndSettle();
      expect(find.byType(BachecaSegnalazioni), findsOneWidget);
    });

    testWidgets('bacheca sul telefono: una colonna alla volta e «Sposta in»', (tester) async {
      final s = await _apri(tester, const SegnalazioniBim(), misura: _telefono);
      await _tocca(tester, find.byIcon(Icons.view_kanban_outlined));
      expect(_k('bacheca-scheda-s2'), findsOneWidget);
      await _tocca(tester, _k('bacheca-stato-In corso'));
      expect(_k('bacheca-scheda-s2'), findsNothing);
      await _tocca(tester, _k('bacheca-sposta-s1'));
      await tester.tap(find.text('Risolta').last);
      await tester.pumpAndSettle();
      expect(s.corpi['PATCH /segnalazioni/s1'], {'stato': 'Risolta'});
      _leggibile(tester);
    });

    testWidgets('con «Mostra» la bacheca si guarda e basta', (tester) async {
      final s = await _apri(tester, const SegnalazioniBim(), permesso: 'mostra');
      await _tocca(tester, find.byIcon(Icons.view_kanban_outlined));
      expect(find.byWidgetPredicate((w) => w is Draggable), findsNothing);
      await tester.tap(_k('bacheca-sposta-s1'), warnIfMissed: false);
      await tester.pumpAndSettle();
      expect(find.text('Sposta in'), findsNothing);
      expect(s.richieste.where((r) => !r.startsWith('GET')), isEmpty);
    });

    testWidgets('assegnatario: dall\'elenco con il suo id, o un esterno a testo libero', (tester) async {
      final s = await _apri(tester, const SegnalazioniBim());
      Future<Map> salva(Future<void> Function() scrivi) async {
        await _tocca(tester, _k('segnalazione-nuova'));
        await tester.enterText(_k('segnalazione-titolo'), 'Nuova');
        await scrivi();
        await _tocca(tester, _k('modulo-salva'));
        return s.corpi['POST /segnalazioni']! as Map;
      }

      final campo = find.descendant(of: _k('segnalazione-assegnata'), matching: find.byType(TextField));
      var corpo = await salva(() async {
        await tester.ensureVisible(campo);
        await tester.enterText(campo, 'anna');
        await tester.pumpAndSettle(const Duration(milliseconds: 300));
        expect(s.richieste.last, 'GET /utenti?q=anna&per=segnalazioni');
        expect(find.textContaining('non vede questa scheda di BIM'), findsOneWidget);
        await tester.tap(_k('persona-u2'));
        await tester.pumpAndSettle();
        expect(find.text('Utente di AURA: riceve gli avvisi'), findsOneWidget);
      });
      expect((corpo['assegnato_a'], corpo['assegnato_id']), ('Anna Prova', 'u2'));
      corpo = await salva(() async {
        await tester.ensureVisible(campo);
        await tester.enterText(campo, 'Impresa Rossi');
        await tester.pumpAndSettle(const Duration(milliseconds: 300));
      });
      expect((corpo['assegnato_a'], corpo['assegnato_id']), ('Impresa Rossi', null));
    });

    testWidgets('un proprio commento si invia come e-mail: anteprima, destinatari, invio', (tester) async {
      final s = await _apri(tester, const SegnalazioniBim(), misura: _telefono);
      await _tocca(tester, _k('segnalazione-s1'));
      await tester.scrollUntilVisible(_k('commento-email-c1'), 200, scrollable: find.byType(Scrollable).first);
      expect(_k('commento-email-c2'), findsNothing); // di un altro
      await _tocca(tester, _k('commento-email-c1'));
      expect(s.corpi['POST /segnalazioni/s1/commenti/c1/email'], <String, Object?>{});
      expect(find.text('Tecnico di prova ti scrive…'), findsOneWidget);
      final campo = find.descendant(of: _k('email-persona-0'), matching: find.byType(TextField));
      await tester.enterText(campo, 'bruno');
      await tester.pumpAndSettle(const Duration(milliseconds: 300));
      await _tocca(tester, _k('persona-u3'));
      expect(s.corpi['POST /segnalazioni/s1/commenti/c1/email'], {'destinatari': ['u2', 'u3']});
      expect(tester.widget<ButtonStyleButton>(_k('email-invia')).onPressed, isNull); // senza indirizzo non parte
      _leggibile(tester);
      await tester.tap(find.descendant(of: _k('email-a-u3'), matching: find.byTooltip('Togli')));
      await tester.pumpAndSettle();
      await _tocca(tester, _k('email-invia'));
      expect(s.corpi['POST /segnalazioni/s1/commenti/c1/email'], {'destinatari': ['u2'], 'conferma': true});
      expect(find.byType(AlertDialog), findsNothing);
    });

    testWidgets('documenti, storico e avvisi', (tester) async {
      final s = await _apri(tester, const SegnalazioniBim(), misura: _telefono);
      await _tocca(tester, _k('avvisi-preferenze'));
      expect(find.textContaining('non ha un indirizzo e-mail'), findsOneWidget);
      await _tocca(tester, _k('avvisi-attivi'));
      expect(s.corpi['PUT /avvisi/preferenze'], {'attivi': false});
      await tester.tap(find.byTooltip('Chiudi'));
      await tester.pumpAndSettle();
      await _tocca(tester, _k('segnalazione-s1'));
      await tester.scrollUntilVisible(_k('documento-archivio'), 200, scrollable: find.byType(Scrollable).first);
      expect(find.textContaining('archivio: 26/relazione.pdf'), findsOneWidget);
      await _tocca(tester, _k('documento-archivio'));
      await _tocca(tester, find.text('Contratto 25L07 Caldaia'));
      expect(find.text('25L07_Caldaia'), findsOneWidget);
      expect(find.text('25'), findsNothing); // sopra la cartella del contratto non si va
      await _tocca(tester, find.text('verbale.pdf'));
      expect(s.corpi['POST /segnalazioni/s1/documenti'], {'percorso': '25/L/25L07_Caldaia/verbale.pdf'});
      await tester.scrollUntilVisible(_k('segnalazione-storico'), 200, scrollable: find.byType(Scrollable).first);
      await _tocca(tester, _k('segnalazione-storico'));
      expect(find.text('Stato: da «Aperta» a «In corso»', skipOffstage: false), findsOneWidget);
      expect(find.text('Aggiunto il documento «relazione.pdf»', skipOffstage: false), findsOneWidget);
      _leggibile(tester);
    });
  });

  testWidgets('approvazioni: toccano a me, respingere vuole il motivo, registro, non è una firma', (tester) async {
    final s = await _apri(tester, const ApprovazioniBim(), misura: _telefono);
    expect(find.text(avvertenzaApprovazione), findsOneWidget);
    final regola = find.textContaining('non può verificarla né approvarla');
    await tester.scrollUntilVisible(regola, 200, scrollable: find.byType(Scrollable).first);
    expect(regola, findsOneWidget);
    await tester.scrollUntilVisible(find.text(avvertenzaApprovazione), -200, scrollable: find.byType(Scrollable).first);
    expect(_k('approvazioni-regola'), findsNothing); // la cambia solo un amministratore
    expect(find.text('Serie di tavole: Esecutivo'), findsOneWidget);
    await _tocca(tester, _k('approvazioni-mie'));
    expect(_k('approvazione-v9'), findsNothing);
    expect(_k('approvazione-s1'), findsNothing);
    _leggibile(tester);
    await _tocca(tester, _k('approvazione-v2'));
    expect(find.descendant(of: find.byType(DettaglioApprovazione), matching: find.text('verificata da Bruno Prova · approva: Tecnico di prova')), findsOneWidget);
    expect(find.text('Registro dei passaggi (1)'), findsOneWidget);
    await _tocca(tester, _k('passaggio-respingi'));
    await _tocca(tester, _k('modulo-salva').last);
    expect(find.text('Scrivi il motivo: resta nel registro.'), findsOneWidget);
    expect(s.corpi, isEmpty);
    await tester.enterText(_k('approvazione-nota'), 'Mancano gli impianti');
    await _tocca(tester, _k('modulo-salva').last);
    expect(s.corpi['POST /approvazioni/versione/v2'], {'azione': 'respingi', 'nota': 'Mancano gli impianti'});
    expect(find.descendant(of: find.byType(DettaglioApprovazione), matching: find.text('Respinta')), findsOneWidget);
    // mandare in verifica: chi approva si sceglie dall'elenco
    await _tocca(tester, _k('passaggio-manda'));
    final campo = find.descendant(of: _k('approvazione-approva'), matching: find.byType(TextField));
    await tester.enterText(campo, 'uno qualunque');
    await tester.pumpAndSettle(const Duration(milliseconds: 300));
    await _tocca(tester, _k('modulo-salva').last);
    expect(find.text('Scegli dall\'elenco chi approva.'), findsOneWidget);
    await tester.enterText(campo, 'ann');
    await tester.pumpAndSettle(const Duration(milliseconds: 300));
    await tester.tap(_k('persona-u2'));
    await tester.pumpAndSettle();
    await _tocca(tester, _k('modulo-salva').last);
    expect(s.corpi['POST /approvazioni/versione/v2'], {'azione': 'manda', 'nota': null, 'verifica_id': null, 'approva_id': 'u2'});
  });
}
