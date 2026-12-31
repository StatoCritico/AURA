import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/stato/auth_state.dart';
import 'package:atti_pa/stato/percorso.dart';
import 'package:atti_pa/ui/home_shell.dart';
import 'package:atti_pa/ui/programmazione/cruscotto.dart';
import 'package:atti_pa/ui/scadenzario.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// AURA-Home → Scadenzario e Programmazione → Cruscotto (31/12/2026), con dati inventati.
http.Response _json(Object? corpo, [int stato = 200]) =>
    http.Response.bytes(utf8.encode(jsonEncode(corpo)), stato, headers: {'content-type': 'application/json'});

final _mese = isoMese(DateTime.now());
String isoMese(DateTime d) => '${d.year}-${'${d.month}'.padLeft(2, '0')}';

Map<String, Object?> _scadenza(String chiave, {int giorni = 12, bool modificabile = true, bool libera = false, Object? rinvio}) => {
      'fonte': libera ? 'libere' : 'affitti', 'chiave': chiave, 'data': '$_mese-15', 'giorni': giorni, 'titolo': 'Fine del contratto', 'oggetto': 'Bar $chiave', 'dettaglio': 'Decidere il rinnovo',
      'voce': 'affitti.attive', 'area': 'Affitti', 'dove': 'Affitti → Locazioni attive', 'percorso': libera ? null : '/vai/affitti/locazioni-attive/contratti?id=4', 'peso': 'alto',
      'libera': libera, 'modificabile': modificabile, 'responsabile': null, 'responsabile_id': null, 'dal_modulo': false, 'sostituto': null, 'sostituto_id': null, 'mia': false,
      'rinvio': rinvio, 'chiusa_il': null,
    };

Map<String, Object?> _semaforo(String livello, String motivo) => {'livello': livello, 'motivo': motivo, 'voce': ''};

http.Response _server(http.Request r) {
  final p = r.url.path;
  if (p.endsWith('/scadenzario/persone')) {
    return _json({'persone': [{'id': 'u1', 'nome': 'Ada Prova'}, {'id': 'u2', 'nome': 'Ugo Terzi'}]});
  }
  if (p.endsWith('/scadenzario/impostazioni')) return _json({'email_unica': false, 'solleciti': false, 'strutture_senza_capo': ['Ufficio'], 'utenti_senza_struttura': 1});
  if (p.endsWith('/scadenzario')) {
    return _json({
      'scadenze': [
        _scadenza('Uno', giorni: -3, rinvio: {'al': '2031-01-10', 'motivo': 'Trattativa', 'attivo': true}),
        _scadenza('Due', modificabile: false),
        _scadenza('Tre', libera: true),
      ],
      'totale': 3, 'conti': {'scadute': 1, '7': 0, '30': 2, '90': 2, '180': 2}, 'aree': ['Affitti'], 'non_letti': ['Garanzie'], 'puo_scrivere': true, 'amministratore': true,
    });
  }
  if (r.method != 'GET') return _json({});
  if (p.endsWith('/cruscotto/soglie')) {
    return _json({'soglie': [{'codice': 'giorni_preavviso', 'nome': 'Giorni prima', 'nota': 'Scelta', 'valore': 60, 'predefinito': 60, 'minimo': 1, 'massimo': 730}]});
  }
  if (p.endsWith('/cruscotto')) {
    return _json({
      'indicatori': {
        'contratti': 2, 'importo': '1234567.89', 'contabilizzato': '600000.00', 'pagato': '0.00', 'senza_importo': 1, 'in_ritardo': 1, 'rossi': 1,
        'semafori': {for (final a in ['tempi', 'costi', 'documenti']) a: {'rosso': 1, 'giallo': 0, 'verde': 0, 'non_valutabile': 1}},
      },
      'totale': 2, 'pagina': 1, 'per_pagina': 50, 'non_letti': <String>[], 'amministratore': true, 'soglie': {},
      'filtri': {'ambito': [{'valore': '1', 'nome': 'Nord'}], 'rup': [{'valore': 'a@example.it', 'nome': 'Ada Prova'}], 'sede': <Object>[], 'finanziamento': <Object>[], 'categoria': <Object>[], 'stato': <Object>[]},
      'contratti': [
        for (final (i, livello) in ['rosso', 'non_valutabile'].indexed)
          {
            'id': i, 'codice': '26L0$i', 'titolo': 'Lavori di prova $i', 'rup': 'Ada Prova', 'sedi': ['1AAA – Sede di prova'], 'fine': '2026-12-01', 'percorso': '/vai/contratti/contratti/diretti?id=$i',
            'avanzamento': {'aggiornato': '1234567.89', 'contabilizzato': null, 'pagato': null},
            'semafori': {for (final a in ['tempi', 'costi', 'documenti']) a: _semaforo(livello, 'Motivo $a $i')}, 'peggiore': livello,
          },
      ],
    });
  }
  if (p.endsWith('/home')) return _json({'da_fare': <Object>[]});
  return _json(<String, Object>{});
}

Future<List<String>> _apri(WidgetTester tester, Widget Function(ApiClient api) pagina, {Size misura = const Size(1600, 1200)}) async {
  tester.view.physicalSize = misura;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final richieste = <String>[];
  final api = ApiClient('http://prova', client: MockClient((r) async {
    richieste.add('${r.method} ${r.url.path}${r.url.hasQuery ? '?${r.url.query}' : ''} ${r.body}'.trim());
    return _server(r);
  }));
  await tester.pumpWidget(pagina(api));
  await tester.pumpAndSettle();
  return richieste;
}

Widget _sola(ApiClient api, Widget w) => Provider<ApiClient>.value(value: api, child: MaterialApp(home: Scaffold(body: w)));

void main() {
  for (final misura in const [Size(1600, 1200), Size(390, 844)]) {
    testWidgets('scadenzario ${misura.width.round()}: elenco, permessi della riga, filtri, calendario', (tester) async {
      final richieste = await _apri(tester, (api) => _sola(api, const ScadenzarioPagina()), misura: misura);
      expect(find.text('Scadute (1)'), findsOneWidget);
      expect(find.textContaining('Non lette questa volta: Garanzie'), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('vista-scadute')));
      await tester.pumpAndSettle();
      expect(richieste.last, contains('vista=scadute'));
      await tester.tap(find.byKey(const ValueKey('solo-mie')));
      await tester.pumpAndSettle();
      expect(richieste.last, contains('mie=1'));
      await tester.scrollUntilVisible(find.text('Fine del contratto – Bar Uno'), 100, scrollable: find.byType(Scrollable).first);
      expect(find.textContaining('passata da 3 giorni'), findsOneWidget);
      expect(find.textContaining('Rinviata al 10/01/2031: Trattativa'), findsOneWidget);
      await tester.scrollUntilVisible(find.byKey(const ValueKey('azioni-Due')), 100, scrollable: find.byType(Scrollable).first);
      await tester.tap(find.byKey(const ValueKey('azioni-Due')));
      await tester.pumpAndSettle();
      expect(find.text('Apri la pagina'), findsOneWidget);
      expect(find.text('Rinvia'), findsNothing); // «Mostra» sulla scheda: non si cambia
      await tester.tapAt(const Offset(5, 5));
      await tester.pumpAndSettle();
      await tester.drag(find.byType(ListView).first, const Offset(0, 2000));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Calendario'));
      await tester.pumpAndSettle();
      expect(richieste.last, contains('mese=$_mese'));
      await tester.scrollUntilVisible(find.byKey(const ValueKey('giorno-15')), 100, scrollable: find.byType(Scrollable).first);
      expect(find.descendant(of: find.byKey(const ValueKey('giorno-15')), matching: find.text('3')), findsOneWidget);
      await tester.tap(find.byKey(const ValueKey('giorno-15')));
      await tester.pumpAndSettle();
      await tester.scrollUntilVisible(find.text('Fine del contratto – Bar Due'), 100, scrollable: find.byType(Scrollable).first);
    });
  }

  testWidgets('scadenzario: responsabile, rinvio, nuova, e-mail del lunedì', (tester) async {
    final richieste = await _apri(tester, (api) => _sola(api, const ScadenzarioPagina()));
    Future<void> azione(String riga, String voce) async {
      await tester.tap(find.byKey(ValueKey('azioni-$riga')));
      await tester.pumpAndSettle();
      await tester.tap(find.text(voce).last);
      await tester.pumpAndSettle();
    }

    Future<void> salva() async {
      await tester.tap(find.byKey(const ValueKey('salva')));
      await tester.pumpAndSettle();
    }

    await azione('Uno', 'Responsabile e sostituto');
    await tester.tap(find.byKey(const ValueKey('Responsabile')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Ugo Terzi').last);
    await tester.pumpAndSettle();
    await salva();
    expect(richieste, contains('PUT /api/v1/scadenzario/persone {"fonte":"affitti","chiave":"Uno","responsabile_id":"u2","sostituto_id":null}'));
    await azione('Uno', 'Rinvia');
    await tester.enterText(find.byKey(const ValueKey('motivo')), 'Attesa del parere');
    await salva();
    expect(richieste, contains('PUT /api/v1/scadenzario/rinvio {"fonte":"affitti","chiave":"Uno","al":"2031-01-10","motivo":"Attesa del parere"}'));
    await azione('Tre', 'Chiudi');
    await salva();
    expect(richieste, contains('POST /api/v1/scadenzario/libere/Tre/chiudi {"nota":""}'));
    await tester.tap(find.byKey(const ValueKey('nuova-scadenza')));
    await tester.pumpAndSettle();
    await salva();
    expect(find.text('Scrivi che cosa scade'), findsOneWidget);
    await tester.tap(find.text('Annulla'));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('impostazioni-scadenzario')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('email-unica')));
    await tester.pumpAndSettle();
    await salva();
    expect(richieste, contains('PUT /api/v1/scadenzario/impostazioni {"email_unica":true,"solleciti":false}'));
  });

  for (final misura in const [Size(1600, 1200), Size(390, 844)]) {
    testWidgets('cruscotto ${misura.width.round()}: indicatori, semafori, filtri', (tester) async {
      final richieste = await _apri(tester, (api) => _sola(api, const CruscottoPagina()), misura: misura);
      expect(find.text('1.234.567,89 €'), findsOneWidget);
      expect(find.text('49% dell\'importo'), findsOneWidget);
      await tester.scrollUntilVisible(find.text('26L00'), 100, scrollable: find.byType(Scrollable).first);
      expect(find.text('Motivo tempi 0'), findsOneWidget);
      await tester.drag(find.byType(ListView).first, const Offset(0, 2000));
      await tester.pumpAndSettle();
      await tester.scrollUntilVisible(find.byKey(const ValueKey('tempi-rosso')), 100, scrollable: find.byType(Scrollable).first);
      await tester.tap(find.byKey(const ValueKey('tempi-rosso')));
      await tester.pumpAndSettle();
      expect(Uri.decodeComponent(richieste.last), contains('semaforo=tempi:rosso'));
      await tester.drag(find.byType(ListView).first, const Offset(0, 2000));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('soglie')));
      await tester.pumpAndSettle();
      await tester.enterText(find.byKey(const ValueKey('soglia-giorni_preavviso')), '30');
      await tester.tap(find.text('Salva'));
      await tester.pumpAndSettle();
      expect(richieste, contains('PUT /api/v1/cruscotto/soglie {"giorni_preavviso":30}'));
    });
  }

  testWidgets('AURA-Home: due schede, l\'indirizzo della seconda e il collegamento di una riga', (tester) async {
    final utente = Utente.daJson({
      'id': 'u1', 'username': 'prova', 'nome_completo': 'Ada Prova', 'ruoli': ['ADMIN'],
      'ente': {'codice': 'prova', 'nome': 'Ente di prova', 'moduli': ['redazione']},
    });
    await _apri(tester, (api) => MultiProvider(providers: [
          Provider<ApiClient>.value(value: api),
          ChangeNotifierProvider<AuthState>.value(value: AuthState(api)
            ..utente = utente
            ..stato = StatoAuth.autenticato),
        ], child: MaterialApp(home: HomeShell(utente: utente))));
    expect(PercorsoAura.istanza.percorso, '/');
    expect(find.textContaining(', Ada Prova'), findsOneWidget);
    PercorsoAura.istanza.vai(Arrivo.leggi('https://aura.example.it/vai/home/scadenzario')!);
    await tester.pumpAndSettle();
    expect(find.text('Scadute (1)'), findsOneWidget);
    expect(PercorsoAura.istanza.percorso, '/vai/home/scadenzario');
    await tester.tap(find.text('Fine del contratto – Bar Due'));
    await tester.pump(const Duration(milliseconds: 500));
    while (tester.takeException() != null) {}
    expect(PercorsoAura.istanza.percorso, startsWith('/vai/affitti/'));
    PercorsoAura.istanza.ferma();
    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(seconds: 1));
    while (tester.takeException() != null) {}
  });
}
