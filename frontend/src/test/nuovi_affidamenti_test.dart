import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/admin/destinatari_email.dart';
import 'package:atti_pa/ui/contratti/affidamenti_comune.dart';
import 'package:atti_pa/ui/contratti/nuovi_affidamenti.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// Contratti → Nuovi affidamenti (modulo RUP, 20/12/2026): la scheda mostra solo i campi della natura
/// (lavori: DL, CSE, OG/OS, IVA, manodopera; servizi intellettuali: niente oneri), la fornitura chiede la
/// posa, gli importi si calcolano mentre si scrive con l'avviso della soglia, «Invia» con una risposta 422
/// segna i campi in rosso e apre la schermata «Da completare»; l'attivatore vede la sezione con titolo, CPV
/// e CCNL e «Crea contratto» elenca quello che manca; DL, DEC, CSE e operatore con i suggerimenti dall'anagrafica
/// (anche da e-mail e partita IVA); oneri, sconto e manodopera predefiniti in %; esito del controllo degli importi; CPV secondari aggiunti uno alla volta. Dati inventati.
void main() {
  final regole = {
    'categorie': [
      {'codice': 'L', 'nome': 'Lavori', 'nature': ['lavori']},
      {'codice': 'F', 'nome': 'Forniture', 'nature': ['fornitura', 'fornitura_posa']},
      {'codice': 'I', 'nome': 'Servizi professionali', 'nature': ['servizi_intellettuali']},
      {'codice': 'R', 'nome': 'PNRR', 'nature': ['lavori', 'servizi', 'servizi_intellettuali', 'fornitura', 'fornitura_posa']},
    ],
    'nature': [
      {'codice': 'lavori', 'nome': 'Lavori', 'campi': ['dec_nome', 'cse_nome', 'soa_categorie', 'iva_percentuale',
          'oneri_sicurezza', 'manodopera_euro', 'tipo_intervento']}, // fmt: skip
      {'codice': 'servizi_intellettuali', 'nome': 'Servizi intellettuali', 'campi': ['dec_nome']},
      {'codice': 'fornitura', 'nome': 'Fornitura', 'campi': ['dec_nome']},
      {'codice': 'fornitura_posa', 'nome': 'Fornitura con posa', 'campi': ['dec_nome', 'oneri_sicurezza', 'manodopera_euro']},
    ],
    'sicurezza': [
      {'codice': 'psc_specifico', 'nome': 'PSC specifico', 'nature': ['lavori'], 'avviso': null},
      {'codice': 'duvri_specifico', 'nome': 'DUVRI specifico', 'nature': ['lavori', 'fornitura_posa'],
          'avviso': 'Va chiesto con anticipo al Servizio di prevenzione e protezione'}, // fmt: skip
      {'codice': 'informativa_intellettuali', 'nome': 'Informativa per servizi intellettuali',
          'nature': ['servizi_intellettuali'], 'avviso': null}, // fmt: skip
    ],
    'soa': [
      {'codice': 'OG1', 'nome': 'Edifici civili e industriali'},
      {'codice': 'OS28', 'nome': 'Impianti termici'},
    ],
    'soa_frequenti': ['OG1', 'OS28'],
    'tipi_intervento': [{'codice': 'restauro', 'nome': 'Restauro'}],
    'finanziamenti': [
      {'codice': 'stato', 'nome': 'Stato'},
      {'codice': 'regione', 'nome': 'Regione'},
      {'codice': 'aziendale', 'nome': 'Azienda'},
    ],
    'finanziamento_predefinito': 'aziendale',
    'soglia': 150000,
    'max_motivazione': 1000,
    'cpv_disponibile': false,
    'ccnl_disponibile': false,
  };

  Map<String, dynamic> modulo(String stato, [Map<String, dynamic> altri = const {}]) => {
        'id': 'p1',
        'stato': stato,
        'modificabile': stato == 'bozza' || stato == 'respinta',
        'categoria': 'L',
        'natura': 'lavori',
        'oggetto_rup': 'Rifacimento della copertura del padiglione di prova',
        'finanziamento': 'aziendale',
        'allegati': <Object>[],
        'errori': <String, String>{},
        'rup_nome': 'Rup di prova',
        ...altri,
      };

  http.Response json(Object corpo, [int stato = 200]) =>
      http.Response.bytes(utf8.encode(jsonEncode(corpo)), stato, headers: {'content-type': 'application/json'});

  Future<List<String>> monta(WidgetTester tester,
      {String stato = 'bozza', bool sonoRup = true, bool amministrativo = false, Map<String, dynamic> altri = const {},
       Map<String, Object?>? corpi}) async { // fmt: skip
    tester.view.physicalSize = const Size(2400, 4000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final chiamate = <String>[];
    Map<String, dynamic>? salvati; // la motivazione resta salvata, come sul server
    final client = MockClient((r) async {
      if (r.method == 'PUT' && r.url.path.endsWith('/proposte/p1')) {
        salvati = {'motivazione': (jsonDecode(r.body) as Map)['motivazione']};
      }
      chiamate.add('${r.method} ${r.url.path}${r.url.query.isEmpty ? '' : '?${r.url.query}'}');
      corpi?['${r.method} ${r.url.path}'] = r.body.isEmpty ? null : jsonDecode(r.body);
      return switch ((r.method, r.url.path)) {
        ('GET', '/api/v1/contratti/proposte/riferimenti') =>
          json({...regole, 'sono_rup': sonoRup, 'amministrativo': amministrativo, 'messaggio': sonoRup ? null : messaggioNonRup}),
        ('GET', '/api/v1/contratti/proposte') => json({
          'proposte': [modulo(stato, altri)],
          'conteggi': amministrativo ? {'inviata': 1} : null,
        }),
        ('GET', '/api/v1/contratti/proposte/p1') => json({...modulo(stato, altri), ...?salvati}),
        ('PUT', '/api/v1/contratti/proposte/p1') => json({...modulo(stato, altri), ...(jsonDecode(r.body) as Map<String, dynamic>)}),
        ('POST', '/api/v1/contratti/proposte/p1/invia') => json({
          'errore': 'Completa o correggi i campi segnati in rosso',
          'errori': {'dec_nome': 'Indica il DEC (o il DL per i lavori)', 'allegati': 'Allega il preventivo'},
        }, 422),
        ('POST', '/api/v1/contratti/proposte/p1/crea-contratto') => json({
          'errore': 'Prima di creare il contratto sistema questi punti',
          'errori': {'cpv': 'Scegli il codice CPV', 'ccnl': 'Scegli il CCNL'},
        }, 422),
        ('GET', '/api/v1/cpv/albero') => json({
          'padre': {'codice': '45330000-9', 'descrizione': 'Lavori di idraulica', 'proponibile': false},
          'figli': [
            for (final (c, d) in [('45331000-6', 'Impianti di riscaldamento'), ('45332000-3', 'Lavori di posa di tubature')])
              {'codice': c, 'descrizione': d, 'proponibile': true, 'figli': 0, 'coerente': true, 'livello_nome': 'categoria'},
          ],
        }),
        ('GET', final p) when p.startsWith('/api/v1/cpv/') => json({
          'codice': p.substring(12), 'descrizione': 'Codice di prova', 'proponibile': true,
          'percorso': [
            {'codice': '45000000-7', 'descrizione': 'Lavori di costruzione'},
            {'codice': '45300000-0', 'descrizione': 'Lavori di installazione'},
            {'codice': '45330000-9', 'descrizione': 'Lavori di idraulica'},
            {'codice': p.substring(12), 'descrizione': 'Codice di prova'},
          ],
        }),
        ('GET', '/api/v1/contratti/proposte/persone') => json({
          'persone': [
            for (final p in [
              {'nome': 'Studio Tecnico di Prova', 'contratti': ['23I34'], 'ruoli': ['Direttore dei lavori'],
                  'email': 'studio@pec.esempio.it', 'esterno': true, 'fonte': 'professionista'}, // fmt: skip
              {'nome': 'Ing. Esempio Associati', 'contratti': ['24E02'], 'ruoli': ['DL'], 'esterno': true, 'fonte': 'professionista'},
              {'nome': 'Collega Interno', 'contratti': <String>[], 'ruoli': <String>[], 'email': 'collega@esempio.it',
                  'esterno': false, 'fonte': 'dipendente'}, // fmt: skip
            ])
              if (r.url.queryParameters['email'] != null
                  ? p['email'] == r.url.queryParameters['email']
                  : '${p['nome']}'.toLowerCase().contains((r.url.queryParameters['q'] ?? '').toLowerCase()))
                p,
          ],
        }),
        ('GET', '/api/v1/contratti/proposte/operatori') => json({
          'operatori': [
            {'id': 7, 'denominazione': 'Edilizia Esempio S.r.l.', 'partita_iva': '01234567890', 'codice_fiscale': '01234567890',
                'localita': 'Paese di Prova', 'contratti_categoria': 3, 'contratti': 4}, // fmt: skip
          ],
        }),
        ('POST', '/api/v1/contratti/proposte/p1/controllo-importi') => json({'coerente': null, 'messaggi': <String>[]}),
        ('POST', '/api/v1/contratti/proposte/p1/allegati') || ('POST', '/api/v1/contratti/proposte/p1/compila-importi') => json({
          'compilati': {'importo_base': 100000, 'oneri_sicurezza': 5000, 'iva_percentuale': 10},
          'messaggio': 'AURA ha compilato gli importi',
          'proposta': modulo(stato, {...altri, 'importo_base': 100000, 'oneri_sicurezza_tipo': 'euro', 'oneri_sicurezza': 5000,
              'sconto_tipo': 'percentuale', 'sconto_percentuale': 10, 'iva_percentuale': 10}),
        }),
        ('POST', '/api/v1/contratti/proposte/p1/motivazione/suggerisci') => json({
          'testo': 'La copertura perde. [DA COMPLETARE: da quando]', 'da_completare': ['Da quando perde'], 'file': ['preventivo.pdf'],
        }),
        ('POST', '/api/v1/contratti/proposte/p1/respingi') => json(modulo('respinta', {...altri, 'avvisi': <String>[]})),
        ('GET', '/api/v1/contratti/proposte/p1/titoli-simili') => json({
          'simili': [{'tipo': 'contratto', 'codice': '25L07', 'titolo': 'Rifacimento copertura padiglione', 'punteggio': 0.82}],
        }),
        _ => json(<String, Object>{}),
      };
    });
    await tester.pumpWidget(Provider<ApiClient>.value(
      value: ApiClient('', client: client),
      child: const MaterialApp(home: Scaffold(body: NuoviAffidamentiPage())),
    ));
    await tester.pumpAndSettle();
    return chiamate;
  }

  String? erroreDi(WidgetTester tester, String campo) =>
      tester.widget<TextField>(find.byKey(ValueKey('campo-$campo'))).decoration?.errorText;

  test('importi calcolati come common/contratti/proposte.calcola', () {
    final d = {'importo_base': 100000, 'oneri_sicurezza': 5000, 'opzione': true, 'importo_opzioni': 10000,
        'sconto_tipo': 'percentuale', 'sconto_percentuale': 10, 'manodopera_tipo': 'euro', 'manodopera_euro': 42000}; // fmt: skip
    final v = calcolaImporti(d, oneri: true, manodopera: true);
    expect(v['valore_complessivo'], 115000);
    expect(v['sconto_euro'], 10000);
    expect(v['importo_contrattuale'], 95000);
    expect(v['manodopera_percentuale'], 40);
    final senza = calcolaImporti({...d, 'opzione': false}, oneri: false, manodopera: false);
    expect((senza['valore_complessivo'], senza['importo_contrattuale'], senza['manodopera_euro']), (100000, 90000, null));
    // oneri in percentuale, esclusi e inclusi (22/12/2026)
    final perc = {'importo_base': 100000, 'oneri_sicurezza_percentuale': 5, 'sconto_percentuale': 10};
    final esclusi = calcolaImporti(perc, oneri: true, manodopera: false);
    expect((esclusi['oneri_euro'], esclusi['valore_complessivo'], esclusi['importo_contrattuale']), (5000, 105000, 95000));
    // inclusi: a scorporo (105.000 × 100/105)
    final inclusi = calcolaImporti({...perc, 'importo_base': 105000, 'oneri_inclusi': true}, oneri: true, manodopera: false);
    expect((inclusi['base_ribassabile'], inclusi['valore_complessivo'], inclusi['importo_contrattuale']), (100000, 105000, 95000));
    expect(calcolaImporti({...perc, 'oneri_inclusi': true}, oneri: true, manodopera: false)['base_ribassabile'], 95238.1);
    expect(tipoValore({'sconto_euro': 10}, 'sconto'), 'euro'); // modulo di prima
    expect(tipoValore({}, 'sconto'), 'percentuale');
    final pu = calcolaImporti({...d, 'sconto_tipo': 'offerta_pu', 'importo_offerto': 92000}, oneri: true, manodopera: true);
    expect((pu['sconto_euro'], pu['sconto_percentuale'], pu['importo_contrattuale']), (8000, 8, 97000));
    // base con gli oneri inclusi: li comprende anche il totale offerto
    final puInclusi = calcolaImporti({...d, 'importo_base': 105000, 'oneri_inclusi': true, 'sconto_tipo': 'offerta_pu', 'importo_offerto': 97000},
        oneri: true, manodopera: true); // fmt: skip
    expect((puInclusi['sconto_euro'], puInclusi['importo_contrattuale']), (8000, 97000));
    expect(euro(1234567.5), '1.234.567,50 €');
    expect(proponiCompatto('Rifacimento della copertura'), 'RifacimentoCopertura');
    expect(numeroDaTesto('100.000'), 100000);
    expect(numeroDaTesto('12.500,50'), 12500.5);
  });

  testWidgets('lavori: DL, CSE, OG/OS e IVA; Invia con 422 segna i campi e apre «Da completare»', (tester) async {
    final chiamate = await monta(tester);
    await tester.tap(find.byKey(const Key('voce-p1')));
    await tester.pumpAndSettle();
    expect(find.text('DL – direttore dei lavori (obbligatorio)'), findsOneWidget);
    expect(find.byKey(const Key('campo-cse_nome')), findsOneWidget);
    expect(find.byKey(const Key('scelta-soa')), findsOneWidget);
    expect(find.byKey(const ValueKey('iva-22')), findsOneWidget);
    expect(find.byKey(const Key('campo-cpv')), findsNothing); // CPV e CCNL non sono del RUP
    // importi: valore complessivo e importo contrattuale mentre si scrive
    await tester.enterText(find.byKey(const Key('campo-importo_base')), '100.000');
    await tester.enterText(find.byKey(const Key('campo-oneri_sicurezza_percentuale')), '5'); // % predefinita
    await tester.pump();
    expect(find.textContaining('105.000,00 €'), findsWidgets);
    await tester.enterText(find.byKey(const Key('campo-importo_base')), '160000');
    await tester.pump();
    expect(find.textContaining('oltre la soglia'), findsOneWidget);
    // Invia: salva, poi 422 → rosso e schermata
    await tester.tap(find.byKey(const Key('invia')));
    await tester.pumpAndSettle();
    expect(chiamate, containsAll(['PUT /api/v1/contratti/proposte/p1', 'POST /api/v1/contratti/proposte/p1/invia']));
    expect(find.text('Da completare prima dell\'invio'), findsOneWidget);
    expect(find.text('Allega il preventivo'), findsWidgets);
    await tester.tap(find.text('Ho capito'));
    await tester.pumpAndSettle();
    expect(erroreDi(tester, 'dec_nome'), 'Indica il DL: è obbligatorio');
  });

  testWidgets('lavori: DL e CSE con l\'autocompletamento, la casella resta libera', (tester) async {
    final corpi = <String, Object?>{};
    final chiamate = await monta(tester, corpi: corpi);
    await tester.tap(find.byKey(const Key('voce-p1')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('campo-dec_nome')), 'prova');
    await tester.pumpAndSettle(const Duration(milliseconds: 300));
    expect(chiamate, contains('GET /api/v1/contratti/proposte/persone?ruolo=dl&q=prova'));
    expect(find.byKey(const Key('suggerito-dec_nome-Studio Tecnico di Prova')), findsOneWidget);
    expect(find.byKey(const Key('suggerito-dec_nome-Ing. Esempio Associati')), findsNothing);
    expect(find.textContaining('incarico 23I34'), findsOneWidget);
    await tester.tap(find.byKey(const Key('suggerito-dec_nome-Studio Tecnico di Prova')));
    await tester.pumpAndSettle();
    expect(tester.widget<TextField>(find.byKey(const ValueKey('campo-dec_nome'))).controller!.text, 'Studio Tecnico di Prova');
    expect(tester.widget<TextField>(find.byKey(const ValueKey('campo-dec_email'))).controller!.text, 'studio@pec.esempio.it');
    // testo libero: un nome che non è nell'elenco resta
    await tester.enterText(find.byKey(const Key('campo-cse_nome')), 'Geom. Libero Nome');
    await tester.pumpAndSettle(const Duration(milliseconds: 300));
    expect(find.byKey(const Key('suggerito-cse_nome-Studio Tecnico di Prova')), findsNothing);
    await tester.tap(find.byKey(const Key('salva')));
    await tester.pumpAndSettle();
    final salvato = corpi['PUT /api/v1/contratti/proposte/p1'] as Map;
    expect((salvato['dec_nome'], salvato['cse_nome']), ('Studio Tecnico di Prova', 'Geom. Libero Nome'));
    // dipendente o esterno (21/12/2026): scelto dall'elenco dei professionisti = esterno; il CSE libero resta da indicare
    expect((salvato['dec_esterno'], salvato['cse_esterno']), (true, null));
    expect(find.byKey(const Key('scelta-dec_esterno')), findsOneWidget);
    final dipendente = find.descendant(of: find.byKey(const Key('scelta-cse_esterno')), matching: find.text('Dipendente'));
    await tester.ensureVisible(dipendente);
    await tester.pumpAndSettle();
    await tester.tap(dipendente);
    await tester.pumpAndSettle();
    expect(tester.widget<SegmentedButton<bool>>(find.byKey(const Key('scelta-cse_esterno'))).selected, {false});
  });

  testWidgets('operatore dall\'anagrafica, anche dalla partita IVA; il nome dall\'e-mail', (tester) async {
    final corpi = <String, Object?>{};
    final chiamate = await monta(tester, corpi: corpi);
    await tester.tap(find.byKey(const Key('voce-p1')));
    await tester.pumpAndSettle();
    String testo(String c) => tester.widget<TextField>(find.byKey(ValueKey('campo-$c'))).controller!.text;
    // al solo clic: chi ha contratti nella categoria
    await tester.ensureVisible(find.byKey(const Key('campo-operatore_nome')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('campo-operatore_nome')));
    await tester.pumpAndSettle(const Duration(milliseconds: 300));
    expect(chiamate, contains('GET /api/v1/contratti/proposte/operatori?categoria=L'));
    expect(find.textContaining('contratti L: 3'), findsOneWidget);
    await tester.tap(find.byKey(const Key('suggerito-operatore_nome-Edilizia Esempio S.r.l.')));
    await tester.pumpAndSettle();
    expect((testo('operatore_nome'), testo('operatore_piva')), ('Edilizia Esempio S.r.l.', '01234567890'));
    // nome scritto a mano: non è più l'operatore scelto; la partita IVA completa lo ritrova
    await tester.enterText(find.byKey(const Key('campo-operatore_nome')), 'Altro');
    await tester.enterText(find.byKey(const Key('campo-operatore_piva')), '0123456789');
    await tester.pumpAndSettle(const Duration(milliseconds: 300));
    expect(testo('operatore_nome'), 'Altro');
    await tester.enterText(find.byKey(const Key('campo-operatore_piva')), '01234567890');
    await tester.pumpAndSettle(const Duration(milliseconds: 300));
    expect(chiamate, contains('GET /api/v1/contratti/proposte/operatori?q=01234567890&esatto=1'));
    expect(testo('operatore_nome'), 'Edilizia Esempio S.r.l.');
    await tester.enterText(find.byKey(const Key('campo-dec_email')), 'collega@esempio.it');
    await tester.pumpAndSettle(const Duration(milliseconds: 300));
    expect(testo('dec_nome'), 'Collega Interno');
    // percentuali con la virgola
    await tester.enterText(find.byKey(const Key('campo-sconto_percentuale')), '5,5');
    await tester.tap(find.byKey(const Key('salva')));
    await tester.pumpAndSettle();
    final salvato = corpi['PUT /api/v1/contratti/proposte/p1'] as Map;
    expect((salvato['operatore_id'], salvato['dec_esterno'], salvato['sconto_percentuale'], salvato['sconto_tipo']),
        (7, false, 5.5, 'percentuale')); // fmt: skip
    expect(tester.takeException(), isNull);
  });

  testWidgets('controllo degli importi: dice che cosa non ha trovato e che cosa manca', (tester) async {
    await monta(tester, altri: {
      'allegati': [{'id': 'a1', 'nome_file': 'preventivo.pdf', 'tipo_nome': 'Preventivo', 'mime': 'application/pdf', 'testo_estratto': true}],
      'controllo_importi': {
        'coerente': null, 'metodo': 'testo', 'eseguito_il': '2026-12-22T12:47:00',
        'messaggi': ['Nel modulo manca ancora l\'importo del preventivo'],
        'individuati': [{'valore': 108000.0, 'contesto': 'Totale triennio'}],
      },
    });
    await tester.tap(find.byKey(const Key('voce-p1')));
    await tester.pumpAndSettle();
    expect(find.textContaining('Importi non verificabili (controllo del 22/12, ore 12:47)'), findsOneWidget);
    expect(find.text('Nel modulo manca ancora l\'importo del preventivo'), findsOneWidget);
    expect(find.textContaining('108.000,00 €'), findsOneWidget);
    expect(find.byKey(const Key('apri-allegato-a1')), findsOneWidget);
    expect(find.byKey(const Key('scarica-allegato-a1')), findsOneWidget);
    await tester.ensureVisible(find.byKey(const Key('controllo-importi')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('controllo-importi')));
    await tester.pumpAndSettle();
    expect(find.text('Controllo eseguito: importi non verificabili'), findsOneWidget);
  });

  testWidgets('fornitura: la categoria F chiede la posa; i servizi intellettuali non hanno oneri', (tester) async {
    await monta(tester, altri: {'categoria': 'F', 'natura': null});
    await tester.tap(find.byKey(const Key('voce-p1')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('scelta-posa')), findsOneWidget);
    expect(find.text('DEC – direttore dell\'esecuzione (obbligatorio)'), findsOneWidget);
    expect(find.byKey(const Key('campo-cse_nome')), findsNothing);
    await tester.tap(find.text('Sì, con posa'));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('tipo-manodopera')), findsOneWidget);
    expect(find.byKey(const Key('tipo-oneri_sicurezza')), findsOneWidget);
  });

  testWidgets('DL in rosso finché manca; date con tre tendine; offerta a PU; importi compilati dal preventivo', (tester) async {
    final corpi = <String, Object?>{};
    await monta(tester, corpi: corpi, altri: {
      'opzione': true, 'data_completamento': '2027-01-31',
      'allegati': [{'id': 'a1', 'nome_file': 'preventivo.pdf', 'tipo_nome': 'Preventivo', 'mime': 'application/pdf', 'testo_estratto': true}],
    }); // fmt: skip
    await tester.tap(find.byKey(const Key('voce-p1')));
    await tester.pumpAndSettle();
    // DL: rosso da subito, poi via col nome e di nuovo rosso se si svuota
    expect(erroreDi(tester, 'dec_nome'), isNotNull);
    await tester.enterText(find.byKey(const Key('campo-dec_nome')), 'Geom. Libero Nome');
    await tester.pumpAndSettle(const Duration(milliseconds: 300));
    expect(erroreDi(tester, 'dec_nome'), isNull);
    await tester.enterText(find.byKey(const Key('campo-dec_nome')), '');
    await tester.pumpAndSettle(const Duration(milliseconds: 300));
    expect(erroreDi(tester, 'dec_nome'), isNotNull);
    expect(find.text('Scegli il codice CPV: è obbligatorio'), findsOneWidget);
    // i preventivi stanno subito dopo il DL, prima dei dati dei lavori e dell'oggetto
    double y(Finder f) => tester.getTopLeft(f).dy;
    expect(y(find.byKey(const Key('campo-dec_nome'))) < y(find.text('Preventivi')), isTrue);
    expect(y(find.text('Preventivi')) < y(find.byKey(const Key('campo-cse_nome'))), isTrue);
    expect(find.byKey(const Key('campo-importo_preventivo')), findsNothing);
    // data: il mese cambia e il giorno 31 diventa l'ultimo di febbraio
    Future<void> scegli(String chiave, String voce) async {
      await tester.ensureVisible(find.byKey(ValueKey(chiave)));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(ValueKey(chiave)));
      await tester.pumpAndSettle();
      await tester.tap(find.text(voce).last);
      await tester.pumpAndSettle();
    }

    await scegli('data-data_completamento-Mese-1', 'febbraio');
    expect(find.byKey(const ValueKey('data-data_completamento-Giorno-28')), findsOneWidget);
    // la seconda data vale solo quando ci sono giorno, mese e anno
    await scegli('data-data_opzione-Giorno-null', '5');
    await scegli('data-data_opzione-Mese-null', 'marzo');
    await scegli('data-data_opzione-Anno-null', '${DateTime.now().year + 2}');
    // importi dal preventivo
    await tester.ensureVisible(find.byKey(const Key('compila-importi')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('compila-importi')));
    await tester.pumpAndSettle();
    await tester.tap(find.byType(FilledButton).last);
    await tester.pumpAndSettle();
    expect(corpi['POST /api/v1/contratti/proposte/p1/compila-importi'], {'sostituisci': true});
    final salvato = corpi['PUT /api/v1/contratti/proposte/p1'] as Map;
    expect((salvato['data_completamento'], salvato['data_opzione']), ('2027-02-28', '${DateTime.now().year + 2}-03-05'));
    expect(tester.widget<TextField>(find.byKey(const ValueKey('campo-importo_base'))).controller!.text, contains('100'));
    expect(find.byKey(const ValueKey('iva-10')), findsOneWidget);
    expect(find.textContaining('per l\'importo di 95.000,00 €'), findsOneWidget); // congruità: importo dal calcolo
    // offerta a prezzi unitari
    await tester.ensureVisible(find.text('Offerta a PU'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Offerta a PU'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('campo-importo_offerto')), '92000');
    await tester.pumpAndSettle();
    expect(find.textContaining('per l\'importo di 97.000,00 €'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('motivazione dal preventivo: si propone, si corregge e solo dopo entra nel modulo', (tester) async {
    final corpi = <String, Object?>{};
    await monta(tester, corpi: corpi, altri: {
      'allegati': [{'id': 'a1', 'nome_file': 'preventivo.pdf', 'tipo_nome': 'Preventivo', 'mime': 'application/pdf', 'testo_estratto': true}],
    }); // fmt: skip
    await tester.tap(find.byKey(const Key('voce-p1')));
    await tester.pumpAndSettle();
    String motivazione() => tester.widget<TextField>(find.byKey(const ValueKey('campo-motivazione'))).controller!.text;
    await tester.ensureVisible(find.byKey(const ValueKey('campo-motivazione')));
    await tester.enterText(find.byKey(const ValueKey('campo-motivazione')), 'infiltrazioni');
    await tester.pumpAndSettle();
    Future<void> proponi() async {
      await tester.ensureVisible(find.byKey(const Key('proponi-motivazione')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('proponi-motivazione')));
      await tester.pumpAndSettle();
    }

    await proponi();
    expect(corpi['POST /api/v1/contratti/proposte/p1/motivazione/suggerisci'], {'appunti': 'infiltrazioni'});
    expect((corpi['PUT /api/v1/contratti/proposte/p1'] as Map)['motivazione'], 'infiltrazioni'); // salvato prima
    expect(find.text('• Da quando perde'), findsOneWidget);
    await tester.tap(find.text('Annulla'));
    await tester.pumpAndSettle();
    expect(motivazione(), 'infiltrazioni');
    await proponi();
    await tester.enterText(find.byKey(const Key('motivazione-proposta')), 'La copertura perde da ottobre.');
    await tester.tap(find.byKey(const Key('usa-motivazione')));
    await tester.pumpAndSettle();
    expect(motivazione(), 'La copertura perde da ottobre.');
    expect(tester.takeException(), isNull);
  });

  testWidgets('motivazione dal preventivo: senza preventivo il pulsante è spento', (tester) async {
    await monta(tester);
    await tester.tap(find.byKey(const Key('voce-p1')));
    await tester.pumpAndSettle();
    expect(tester.widget<ButtonStyleButton>(find.byKey(const Key('proponi-motivazione'))).onPressed, isNull);
    expect(find.text('Allega prima il preventivo'), findsOneWidget);
  });

  testWidgets('respinto: in rosso nell\'elenco del RUP col motivo; il motivo è obbligatorio per respingere', (tester) async {
    await monta(tester, stato: 'respinta', altri: {'motivo_respinta': 'Manca il secondo preventivo'});
    expect(find.textContaining('Respinto', findRichText: true), findsWidgets);
    expect(find.textContaining('Manca il secondo preventivo', findRichText: true), findsWidgets);
    final corpi = <String, Object?>{};
    await monta(tester, stato: 'presa_in_carico', sonoRup: false, amministrativo: true, corpi: corpi,
        altri: {'cpv_rup': '45261000-4', 'oggetto_compatto': 'Copertura'}); // fmt: skip
    await tester.pumpWidget(const SizedBox());
    await monta(tester, stato: 'presa_in_carico', sonoRup: false, amministrativo: true, corpi: corpi,
        altri: {'cpv_rup': '45261000-4', 'oggetto_compatto': 'Copertura'}); // fmt: skip
    await tester.tap(find.byKey(const Key('voce-p1')));
    await tester.pumpAndSettle();
    expect(tester.widget<TextField>(find.byKey(const ValueKey('campo-oggetto_compatto'))).controller!.text, 'Copertura');
    await tester.tap(find.byKey(const Key('conferma-cpv-rup')));
    await tester.pumpAndSettle();
    expect(find.text('Codice confermato'), findsOneWidget);
    await tester.tap(find.text('Respingi'));
    await tester.pumpAndSettle();
    final pulsante = find.byKey(const Key('conferma-respinta'));
    expect(tester.widget<FilledButton>(pulsante).onPressed, isNull);
    await tester.enterText(find.byKey(const Key('motivo-respinta')), 'Manca il DUVRI');
    await tester.pump();
    await tester.tap(pulsante);
    await tester.pumpAndSettle();
    expect(corpi['POST /api/v1/contratti/proposte/p1/respingi'], {'motivo': 'Manca il DUVRI'});
    expect(tester.takeException(), isNull);
  });

  testWidgets('servizi intellettuali: niente oneri né manodopera', (tester) async {
    await monta(tester, altri: {'categoria': 'I', 'natura': 'servizi_intellettuali'});
    await tester.tap(find.byKey(const Key('voce-p1')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('tipo-oneri_sicurezza')), findsNothing);
    expect(find.byKey(const Key('scelta-oneri_inclusi')), findsNothing);
    expect(find.byKey(const Key('tipo-manodopera')), findsNothing);
    expect(find.byKey(const Key('scelta-posa')), findsNothing);
  });

  testWidgets('chi non è RUP vede il messaggio al posto di «Nuovo affidamento»', (tester) async {
    await monta(tester, sonoRup: false);
    expect(find.byKey(const Key('nuovo')), findsNothing);
    expect(find.text(messaggioNonRup), findsOneWidget);
  });

  testWidgets('attivatore: titolo con titoli simili, Crea contratto elenca quello che manca', (tester) async {
    final corpi = <String, Object?>{};
    final chiamate = await monta(tester, stato: 'presa_in_carico', sonoRup: false, amministrativo: true, corpi: corpi);
    expect(chiamate, contains('GET /api/v1/contratti/proposte?vista=amministrativi&stato=inviata%2Cpresa_in_carico'));
    await tester.tap(find.byKey(const Key('voce-p1')));
    await tester.pumpAndSettle();
    expect(find.text('Attivazione (ufficio amministrativo)'), findsOneWidget);
    // i campi del RUP in sola lettura
    expect(tester.widget<TextField>(find.byKey(const ValueKey('campo-oggetto_rup'))).enabled, isFalse);
    await tester.tap(find.text('Titoli simili'));
    await tester.pumpAndSettle();
    expect(find.text('82%'), findsOneWidget);
    await tester.tap(find.byKey(const Key('crea-contratto')));
    await tester.pumpAndSettle();
    expect(find.text('Scegli il codice CPV'), findsWidgets); // nella schermata e sopra il campo
    expect(find.text('Scegli il CCNL'), findsWidgets);
  });

  testWidgets('attivatore: i pulsanti di conferma hanno la spunta solo dopo il clic', (tester) async {
    await monta(tester, stato: 'presa_in_carico', sonoRup: false, amministrativo: true, altri: {'cpv_rup': '45331000-6',
        'oggetto_esteso': 'Rifacimento della copertura', 'oggetto_confermato': false}); // fmt: skip
    await tester.tap(find.byKey(const Key('voce-p1')));
    await tester.pumpAndSettle();
    Finder spunta(String k) => find.descendant(of: find.byKey(Key(k)), matching: find.byIcon(Icons.check));
    for (final k in ['conferma-titolo', 'conferma-cpv-rup']) {
      expect(tester.widget(find.byKey(Key(k))), isA<OutlinedButton>());
      expect(spunta(k), findsNothing);
    }
    await tester.ensureVisible(find.byKey(const Key('conferma-cpv-rup')));
    await tester.tap(find.byKey(const Key('conferma-cpv-rup')));
    await tester.pumpAndSettle();
    expect(spunta('conferma-cpv-rup'), findsOneWidget);
    expect(find.text('Codice confermato'), findsOneWidget);
    expect(spunta('conferma-titolo'), findsNothing);
  });

  testWidgets('attivatore: l\'oggetto confermato perde la spunta se si cambia', (tester) async {
    await monta(tester, stato: 'presa_in_carico', sonoRup: false, amministrativo: true,
        altri: {'oggetto_esteso': 'Rifacimento della copertura', 'oggetto_confermato': true}); // fmt: skip
    await tester.tap(find.byKey(const Key('voce-p1')));
    await tester.pumpAndSettle();
    expect(find.text('Oggetto confermato'), findsOneWidget);
    await tester.enterText(find.byKey(const Key('campo-oggetto_esteso')), 'Altro oggetto');
    await tester.pumpAndSettle();
    expect(find.text('Conferma l\'oggetto'), findsOneWidget);
    expect(find.text('Oggetto confermato'), findsNothing);
  });

  testWidgets('attivatore: CPV secondari uno alla volta, il dialogo riparte dall\'ultimo scelto', (tester) async {
    final corpi = <String, Object?>{};
    final chiamate = await monta(tester, stato: 'presa_in_carico', sonoRup: false, amministrativo: true, corpi: corpi,
        altri: {'cpv': '45331000-6', 'cpv_secondari': <String>[]}); // fmt: skip
    await tester.tap(find.byKey(const Key('voce-p1')));
    await tester.pumpAndSettle();
    expect(find.text('nessuno'), findsOneWidget);
    await tester.tap(find.byKey(const Key('aggiungi-cpv-secondario')));
    await tester.pumpAndSettle();
    // l'albero riparte dal CPV principale: ramo aperto e voce evidenziata
    expect(chiamate, contains('GET /api/v1/cpv/45331000-6'));
    expect(chiamate.last, contains('padre=45330000-9'));
    final principale = find.ancestor(of: find.textContaining('45331000-6  Impianti'), matching: find.byType(ListTile));
    expect(tester.widget<ListTile>(principale).selected, isTrue);
    final tubature = find.ancestor(of: find.textContaining('45332000-3  Lavori di posa'), matching: find.byType(ListTile));
    await tester.tap(find.descendant(of: tubature, matching: find.widgetWithText(TextButton, 'Scegli')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('cpv-secondario-45332000-3')), findsOneWidget);
    // riaperto: posizionato sull'ultimo scelto (il secondario)
    await tester.tap(find.byKey(const Key('aggiungi-cpv-secondario')));
    await tester.pumpAndSettle();
    expect(chiamate, contains('GET /api/v1/cpv/45332000-3'));
    final ultimo = find.ancestor(of: find.textContaining('45332000-3  Lavori di posa'), matching: find.byType(ListTile));
    expect(tester.widget<ListTile>(ultimo).selected, isTrue);
    await tester.tap(find.text('Annulla'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Salva'));
    await tester.pumpAndSettle();
    expect((corpi['PUT /api/v1/contratti/proposte/p1/amministrativo'] as Map)['cpv_secondari'], ['45332000-3']);
  });

  testWidgets('Organizzazione → Destinatari delle e-mail: Attivatori scelti solo fra gli Amministrativi', (tester) async {
    tester.view.physicalSize = const Size(1600, 1400);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    Object? salvato;
    final client = MockClient((r) async {
      if (r.method == 'PUT') salvato = jsonDecode(r.body);
      return switch (r.url.path) {
        '/api/v1/amministrazione/email-destinatari' || '/api/v1/amministrazione/email-destinatari/attivatori' => json({
          'tipi': [
            {'codice': 'attivatori', 'nome': 'Attivatori', 'descrizione': 'Ricevono l\'avviso', 'ripiego': 'AMMINISTRATIVI',
                'utenti': ['u3'], 'effettivi': [{'id': 'u1'}], 'solo_gruppo': 'Amministrativi',
                'candidati': [
                  {'id': 'u1', 'nome_completo': 'Utente di prova', 'email': 'u1@esempio.it'},
                  {'id': 'u2', 'nome_completo': 'Collega di prova', 'email': 'u2@esempio.it'},
                ]}, // fmt: skip
          ],
        }),
        '/api/v1/amministrazione/utenti' => json([
          {'id': 'u1', 'nome_completo': 'Utente di prova', 'email': 'u1@esempio.it', 'attivo': true},
          {'id': 'u2', 'nome_completo': 'Collega di prova', 'email': 'u2@esempio.it', 'attivo': true},
          {'id': 'u3', 'nome_completo': 'Tecnico non amministrativo', 'email': 'u3@esempio.it', 'attivo': true},
        ]),
        _ => json(<String, Object>{}),
      };
    });
    await tester.pumpWidget(Provider<ApiClient>.value(
      value: ApiClient('', client: client),
      child: const MaterialApp(home: Scaffold(body: DestinatariEmailPage())),
    ));
    await tester.pumpAndSettle();
    // solo gli Amministrativi; la scelta di prima fuori dal gruppo (u3) non si ripropone
    expect(find.byKey(const Key('destinatario-attivatori-u3')), findsNothing);
    expect(find.text('Tecnico non amministrativo'), findsNothing);
    expect(find.textContaining('Nessuno scelto'), findsOneWidget);
    await tester.tap(find.byKey(const Key('destinatario-attivatori-u2')));
    await tester.pump();
    await tester.tap(find.byKey(const Key('salva-destinatari-attivatori')));
    await tester.pumpAndSettle();
    expect(salvato, {'utenti': ['u2']});
  });
}
