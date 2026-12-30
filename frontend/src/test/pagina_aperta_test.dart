// La pagina aperta, sottoschede comprese, e l'apertura di una scheda a qualsiasi livello (procedure guidate, 26/12/2026): il registro
// sta nelle barre delle schede, nessuna pagina deve farci niente.
import 'dart:convert';
import 'dart:io';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/stato/auth_state.dart';
import 'package:atti_pa/ui/comuni.dart';
import 'package:atti_pa/ui/home_shell.dart';
import 'package:atti_pa/ui/pagina_aperta.dart';
import 'package:atti_pa/ui/percorsi_pagine.dart';
import 'package:atti_pa/ui/procedure/stato_procedure.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

http.Response _json(Object corpo) => http.Response(jsonEncode(corpo), 200, headers: {'content-type': 'application/json; charset=utf-8'});

final _utente = Utente.daJson({
  'id': 'u1',
  'username': 'prova',
  'nome_completo': 'Utente di prova',
  'ruoli': ['ADMIN'],
  'ente': {'codice': 'prova', 'nome': 'Ente di prova', 'moduli': ['redazione', 'assistente', 'trasparenza', 'anticorruzione', 'performance']},
});

Finder _nelMenu(String voce) => find.descendant(of: find.byType(MenuLaterale), matching: find.text(voce));

Future<void> _attendi(WidgetTester tester, [int giri = 10]) async {
  for (var i = 0; i < giri; i++) {
    await tester.pump(const Duration(milliseconds: 150));
  }
  while (tester.takeException() != null) {} // i dati finti (elenchi vuoti) possono non bastare a una pagina: qui contano le barre
}

Future<void> _apri(WidgetTester tester) async {
  tester.view.physicalSize = const Size(2600, 1200);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final api = ApiClient('http://api.test', client: MockClient((r) async {
    if (r.url.path == '/api/v1/home') return _json(const {'da_fare': []});
    if (r.url.path.endsWith('/performance/contesto')) {
      return _json(const {
        'piao': [], 'strutture': [], 'amministratore': true, 'da_decidere': 0, 'approvatore': true, 'misure_disponibili': false,
      });
    }
    return _json(const []);
  }));
  final auth = AuthState(api)
    ..utente = _utente
    ..stato = StatoAuth.autenticato;
  await tester.pumpWidget(MultiProvider(
    providers: [Provider<ApiClient>.value(value: api), ChangeNotifierProvider<AuthState>.value(value: auth)],
    child: MaterialApp(home: HomeShell(utente: _utente)),
  ));
  await _attendi(tester);
}

StatoProcedure _stato(WidgetTester tester) => tester.widget<Procedure>(find.byType(Procedure).first).stato;
String _chiave(WidgetTester tester) => _stato(tester).pagina.aperta.chiave;

/// Un clic sulla scheda [nome] della barra che la contiene (l'ultima: la più interna).
Future<void> _scheda(WidgetTester tester, String nome) async {
  final tab = find.widgetWithText(Tab, nome).hitTestable();
  if (tab.evaluate().isNotEmpty) {
    await tester.tap(tab.last);
  } else {
    // schede che non ci stanno: dall'elenco del selettore
    final barra = find.byWidgetPredicate((w) => w is BarraSchede && w.schede.any((s) => s.testo == nome)).last;
    await tester.tap(find.descendant(of: barra, matching: find.byTooltip('Scegli la scheda')));
    await _attendi(tester, 4);
    await tester.tap(find.widgetWithText(ListTile, nome).hitTestable().last);
  }
  await _attendi(tester);
}

void main() {
  test('chiave della pagina: voci, gruppi che non sono voci, sottoschede', () {
    PassoPagina p(String e, {bool interna = false}) => (etichetta: e, interna: interna);
    expect(PaginaAperta.da('home', const []).livelli, [['home']]);
    expect(PaginaAperta.da('energia', [p('ARERA'), p('Indagini', interna: true)]).livelli, [['energia.arera#Indagini'], ['energia.arera'], ['energia']]);
    // gruppo → voce: conta la voce
    expect(PaginaAperta.da('manutenzione', [p('Sedi'), p('Padiglioni')]).chiave, 'manutenzione.padiglioni');
    expect(PaginaAperta.da('amministrazione', [p('Configurazione'), p('Percorsi')]).livelli, [['amministrazione.percorsi'], ['amministrazione#Configurazione'], ['amministrazione']]);
    // gruppo → scheda che non è una voce
    expect(PaginaAperta.da('amministrazione', [p('Organizzazione'), p('Dati strutture')]).livelli, [
      ['amministrazione#Organizzazione#Dati strutture', 'amministrazione#Dati strutture'], ['amministrazione#Organizzazione'], ['amministrazione'],
    ]);
    // sottoscheda con una voce sua; con lo stesso nome della scheda che la contiene
    expect(PaginaAperta.da('prevenzione_incendi', [p('Attività soggette'), p('Scadenze', interna: true)]).livelli.first,
        ['prevenzione_incendi.attivita#Scadenze', 'prevenzione_incendi.scadenze']);
    expect(PaginaAperta.da('bim', [p('Configurazione'), p('Sedi', interna: true)]).livelli.first, ['bim.configurazione#Sedi', 'bim.sedi']);
    expect(PaginaAperta.nomeDi('energia.arera#Indagini'), 'Energia › ARERA › Indagini');
    expect([etichettaPulita('Proposte (3)'), etichettaPulita('Tabelle (4 da associare)'), etichettaPulita('Rivelazione incendi (IRAI)')],
        ['Proposte', 'Tabelle', 'Rivelazione incendi (IRAI)']);
  });

  test('ogni voce del menu ha un percorso di schede', () {
    expect(schedeDellaVoce('energia.arera', _utente), ['ARERA']);
    expect(schedeDellaVoce('manutenzione.ascensori', _utente), ['Impianti elettrici', 'Ascensori']);
    expect(schedeDellaVoce('manutenzione.referenti', _utente), ['Referenti']);
    expect(schedeDellaVoce('amministrazione.percorsi', _utente), ['Configurazione', 'Percorsi']);
    expect(schedeDellaVoce('amministrazione.gruppi', _utente), ['Organizzazione', 'Gruppi']);
    expect(schedeDellaVoce('amministrazione.accesso', _utente), ['Accesso']);
    expect(schedeDellaVoce('prevenzione_incendi.scadenze', _utente), ['Attività soggette', 'Scadenze']);
    final d = DestinazionePagina.da('energia.arera#Indagini', _utente)!;
    expect([d.principale, d.scheda, d.sottoscheda, d.schede], ['energia', 'ARERA', 'Indagini', ['ARERA', 'Indagini']]);
    expect(DestinazionePagina.da('non_esiste.mai', _utente), isNull);
  });

  test('le pagine degli elenchi delle procedure (common/macro/pagine) si aprono e si riconoscono', () {
    final cartella = Directory('../../common/macro/pagine');
    final file = !cartella.existsSync() ? const <File>[] : [for (final f in cartella.listSync()) if (f is File && f.path.endsWith('.yaml')) f];
    final chiave = RegExp(r'pagina:\s*"([^"]+)"');
    for (final f in file) {
      for (final m in chiave.allMatches(f.readAsStringSync())) {
        final pagina = m[1]!;
        final d = DestinazionePagina.da(pagina, _utente);
        expect(d, isNotNull, reason: '$pagina: la voce non esiste');
        // le stesse schede, aperte, danno la stessa chiave
        final sotto = pagina.contains('.') ? pagina.split('#').length - 1 : 0;
        final passi = [for (final (i, e) in d!.schede.indexed) (etichetta: e, interna: i >= d.schede.length - sotto)];
        final aperta = PaginaAperta.da(d.principale, passi);
        expect(aperta.livelli.expand((l) => l), contains(pagina), reason: pagina);
      }
    }
  });

  testWidgets('la pagina aperta segue le schede a tutti i livelli', (tester) async {
    await _apri(tester);
    expect(_chiave(tester), 'home');

    Future<void> voce(String nome) async {
      await tester.ensureVisible(_nelMenu(nome));
      await tester.tap(_nelMenu(nome));
      await _attendi(tester);
    }

    await voce('Energia');
    expect(_chiave(tester), startsWith('energia.sedi'));
    await _scheda(tester, 'ARERA');
    final arera = _stato(tester).pagina.aperta;
    expect(arera.voce, 'energia.arera');
    expect(arera.etichette, hasLength(2), reason: 'ARERA ha sottoschede');
    final barra = tester.widget<BarraSecondaria>(find.byType(BarraSecondaria).first);
    for (final s in barra.schede.reversed) {
      barra.controller!.animateTo(barra.schede.indexOf(s));
      await _attendi(tester);
      expect(_chiave(tester), 'energia.arera#${s.testo}');
    }

    await voce('Prev. incendi');
    await _scheda(tester, 'SGSA');
    expect(_stato(tester).pagina.aperta.voce, 'prevenzione_incendi.squadra');
    expect(_stato(tester).pagina.aperta.etichette, hasLength(2));
    await _scheda(tester, 'Attività soggette');
    await _scheda(tester, 'Scadenze');
    expect(_stato(tester).pagina.aperta.livelli.first, ['prevenzione_incendi.attivita#Scadenze', 'prevenzione_incendi.scadenze']);

    await voce('BIM');
    await _scheda(tester, 'Configurazione');
    expect(_stato(tester).pagina.aperta.voce, 'bim.configurazione');
    final bim = tester.widgetList<BarraSchede>(find.byType(BarraSchede).hitTestable()).last;
    await _scheda(tester, bim.schede.last.testo);
    expect(_chiave(tester), 'bim.configurazione#${bim.schede.last.testo}');

    await voce('Amministrazione');
    expect(_chiave(tester), 'amministrazione.accesso');
    await _scheda(tester, 'Configurazione');
    expect(_chiave(tester), 'amministrazione.percorsi');
    await _scheda(tester, 'Posta in uscita');
    expect(_chiave(tester), 'amministrazione.posta');
    await _scheda(tester, 'Organizzazione');
    await _scheda(tester, 'Dati strutture');
    expect(_chiave(tester), 'amministrazione#Organizzazione#Dati strutture');

    await voce('Trasparenza');
    await _scheda(tester, 'Performance');
    expect(_chiave(tester), 'trasparenza.performance#Obiettivi');
    await _scheda(tester, 'Proposte');
    expect(_chiave(tester), 'trasparenza.performance#Proposte');

    await voce('Manutenzione');
    await _scheda(tester, 'Impianti elettrici');
    await _scheda(tester, 'ATEX');
    expect(_stato(tester).pagina.aperta.voce, 'manutenzione.atex');
  });

  testWidgets('apri: voce, scheda e sottoscheda, anche dentro i gruppi', (tester) async {
    await _apri(tester);
    Future<bool> vai(String pagina) async {
      bool? esito;
      _stato(tester).suApri!(pagina).then((e) => esito = e);
      for (var i = 0; i < 10 && esito == null; i++) {
        await _attendi(tester);
      }
      return esito ?? false;
    }

    for (final p in [
      'trasparenza.performance#Riepilogo',
      'amministrazione.posta',
      'amministrazione.gruppi#Singoli utenti',
      'prevenzione_incendi.attivita#Elenco DPR 151',
      'strumenti.macro#Esecuzioni',
      'manutenzione.atex',
      'archivi.aggiornamenti#Temi sorvegliati',
      'home',
    ]) {
      expect(await vai(p), isTrue, reason: p);
      expect(_chiave(tester), startsWith(p), reason: p);
    }
    expect(await vai('prevenzione_incendi.scadenze'), isTrue);
    expect(_stato(tester).pagina.aperta.livelli.first, contains('prevenzione_incendi.scadenze'));

    // già lì: la pagina non si ricarica
    final prima = tester.element(find.byType(BarraSchede).first);
    expect(await vai('prevenzione_incendi.attivita#Scadenze'), isTrue);
    expect(tester.element(find.byType(BarraSchede).first), same(prima));

    expect(await vai('non.esiste'), isFalse);
    expect(await vai('energia.arera#Non esiste'), isFalse); // si rinuncia dopo StatoPagina.attesa
  });

  testWidgets('una pagina di dettaglio sopra le schede non cambia la pagina aperta', (tester) async {
    await _apri(tester);
    await tester.tap(_nelMenu('Atti'));
    await _attendi(tester);
    final prima = _chiave(tester);
    final contesto = tester.element(find.byType(BarraSchede).first);
    Navigator.of(contesto).push(MaterialPageRoute<void>(builder: (_) => const Scaffold(body: Text('Dettaglio'))));
    await _attendi(tester);
    expect(_chiave(tester), prima);
  });
}
