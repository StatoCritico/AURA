import 'dart:convert';
import 'dart:typed_data';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/contratti/contratti_api.dart';
import 'package:atti_pa/ui/contratti/rup.dart';
import 'package:atti_pa/ui/contratti/rup_guida.dart';
import 'package:atti_pa/util/scelta_file.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// Scheda RUP di Contratti: codice fiscale e data di nascita mascherati senza «Usa»; importazione
/// da Word con anteprima (nuovo, da aggiornare con le differenze, non riconosciuto con il testo
/// originale), correzione dell'e-mail e conferma delle sole righe selezionate. Dati inventati.
void main() {
  http.Response json(Object corpo) =>
      http.Response.bytes(utf8.encode(jsonEncode(corpo)), 200, headers: {'content-type': 'application/json'});

  testWidgets('elenco con i dati riservati mascherati', (tester) async {
    tester.view.physicalSize = const Size(2400, 1000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final client = MockClient((r) async => json({
          'riservati_visibili': false,
          'rup': [
            {
              'id': 1, 'nome_rup': 'Mario Rossi', 'email': 'mario.rossi@esempio.it', 'titolo': 'Ing.', 'attivo': true,
              'codice_fiscale': null, 'codice_fiscale_presente': true, 'data_nascita': null, 'data_nascita_presente': true,
              'unita_operativa': 'U.O. Prova',
            },
          ],
        }));
    await tester.pumpWidget(Provider<ApiClient>.value(
      value: ApiClient('', client: client),
      child: const MaterialApp(home: Scaffold(body: RupPage(solaLettura: true))),
    ));
    await tester.pumpAndSettle();
    expect(find.text('Mario Rossi'), findsOneWidget);
    expect(find.text('•••••• (riservato)'), findsNWidgets(2));
    expect(find.text('Importa o aggiorna RUP'), findsOneWidget);
  });

  testWidgets('anteprima, correzione e conferma delle righe selezionate', (tester) async {
    tester.view.physicalSize = const Size(2400, 1600);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final inviati = <String, Object?>{};
    final anteprima = {
      'file': 'Elenco RUP.docx',
      'conteggi': {'nuovo': 1, 'aggiorna': 1, 'non_riconosciuto': 1},
      'ad': {'consultato': false, 'messaggio': 'Active Directory non configurato'},
      'righe': [
        {
          'indice': 1, 'azione': 'non_riconosciuto', 'testo': 'Il sottoscritto, vedi elenco allegato', 'selezionata': false,
          'avvisi': [
            {'livello': 'errore', 'testo': 'non trovo nome, luogo di nascita e codice fiscale nella forma attesa'},
          ],
          'differenze': [], 'rup_id': null,
        },
        {
          'indice': 2, 'azione': 'nuovo', 'testo': 'Il sottoscritto Ing. Mario Rossi …', 'selezionata': true,
          'titolo': 'Ing.', 'nome_completo': 'Mario Rossi', 'rup_id': null, 'differenze': [], 'avvisi': [],
          'dati': {
            'titolo': 'Ing.', 'nome': 'Mario', 'cognome': 'Rossi', 'forma': 'maschile', 'email': 'mario.rossi@esempio.it',
            'unita_operativa': 'U.O. Prova', 'luogo_nascita': 'Forlì', 'data_nascita': '1970-03-01',
            'codice_fiscale': 'RSSMRA70C01D704F',
          },
          'email': {'proposta': 'mario.rossi@esempio.it', 'provenienza': 'modello', 'stato': 'solo_modello'},
          'testi': {'dichiarazione': 'Il sottoscritto Ing. Mario Rossi, …', 'servizio': 'in servizio presso l’U.O. Prova individuato quale'},
        },
        {
          'indice': 3, 'azione': 'aggiorna', 'testo': 'Il sottoscritto Arch. Paolo Bianco …', 'selezionata': true,
          'titolo': 'Arch.', 'nome_completo': 'Paolo Bianco', 'rup_id': 7, 'corrispondenza': 'nome',
          'rup_esistente': {'id': 7, 'nome': 'Paolo Bianco', 'email': 'p.bianco@esempio.it'}, 'avvisi': [],
          'dati': {'titolo': 'Arch.', 'nome': 'Paolo', 'cognome': 'Bianco', 'forma': 'maschile', 'email': 'p.bianco@esempio.it',
            'unita_operativa': 'U.O. Nuova'},
          'email': {'proposta': 'p.bianco@esempio.it', 'provenienza': 'esistente', 'stato': 'esistente'},
          'differenze': [
            {'campo': 'titolo', 'etichetta': 'Titolo', 'attuale': 'Ing.', 'nuovo': 'Arch.', 'proposta': true},
            {'campo': 'unita_operativa', 'etichetta': 'Unità operativa', 'attuale': null, 'nuovo': 'U.O. Nuova', 'proposta': true},
          ],
        },
      ],
    };
    final client = MockClient((r) async {
      final percorso = r.url.path;
      if (percorso.endsWith('/rup/import/impostazioni') && r.method == 'GET') {
        return json({'modello': '{nome}.{cognome}@esempio.it', 'nomi': 'tutti', 'cognomi': 'tutti', 'separatore': '',
          'parole_multiple': 'nome_doppio', 'ad_configurato': false});
      }
      if (percorso.endsWith('/rup/import/impostazioni')) {
        inviati['impostazioni'] = jsonDecode(r.body);
        return json(jsonDecode(r.body) as Object);
      }
      if (percorso.endsWith('/rup/import/anteprima')) return json(anteprima);
      if (percorso.endsWith('/rup/import/ricontrolla')) {
        final corpo = jsonDecode(r.body) as Map<String, dynamic>;
        inviati['ricontrolla'] = corpo;
        return json({
          'righe': [
            for (final x in (corpo['righe'] as List).cast<Map<String, dynamic>>())
              {'indice': x['indice'], 'dati': x['dati'], 'avvisi': <Object>[], 'bloccanti': <Object>[], 'errori': 0},
          ],
        });
      }
      if (percorso.endsWith('/rup/import/conferma')) {
        inviati['conferma'] = jsonDecode(r.body);
        return json({'nuovi': 1, 'aggiornati': 1, 'invariati': 0, 'righe': []});
      }
      return json({});
    });
    final api = ContrattiApi(ApiClient('', client: client));
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(
        body: ImportaRupDialog(api: api, file: FileScelto('Elenco RUP.docx', Uint8List.fromList([1, 2, 3]))),
      ),
    ));
    await tester.pumpAndSettle();
    expect(find.text('{nome}.{cognome}@esempio.it'), findsOneWidget); // modello ricordato per l'ente
    await tester.tap(find.text('Mostra l\'anteprima'));
    await tester.pumpAndSettle();
    expect((inviati['impostazioni'] as Map)['modello'], '{nome}.{cognome}@esempio.it');
    expect(find.text('Righe selezionate: 2'), findsOneWidget);
    await tester.tap(find.text('Non riconosciuto (1)'));
    await tester.pumpAndSettle();
    expect(find.text('Il sottoscritto, vedi elenco allegato'), findsOneWidget); // testo originale visibile
    // correzione dell'e-mail del nuovo RUP
    await tester.tap(find.text('Nuovo (1)'));
    await tester.pumpAndSettle();
    await tester.enterText(find.widgetWithText(TextField, 'mario.rossi@esempio.it'), 'm.rossi@esempio.it');
    // Bianco: si aggiorna l'unità operativa ma non il titolo
    await tester.tap(find.text('Da aggiornare (1)'));
    await tester.pumpAndSettle();
    expect(find.text('Titolo: Ing. → Arch.'), findsOneWidget);
    await tester.ensureVisible(find.text('Titolo: Ing. → Arch.'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Titolo: Ing. → Arch.'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Importa le righe selezionate'));
    await tester.pumpAndSettle();
    final righe = ((inviati['conferma'] as Map)['righe'] as List).cast<Map<String, dynamic>>();
    expect(righe.map((r) => r['indice']), [2, 3]);
    expect((righe[0]['dati'] as Map)['email'], 'm.rossi@esempio.it');
    expect(righe[1]['campi'], ['unita_operativa']);
    expect(find.textContaining('Nuovi: 1'), findsOneWidget);
    expect((inviati['conferma'] as Map)['modalita'], 'importazione');
  });

  testWidgets('aggiornamento da CSV: formato, colonne, e-mail a cascata e una sola conferma', (tester) async {
    tester.view.physicalSize = const Size(2400, 1600);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final inviati = <String, Object?>{};
    final anteprima = {
      'file': 'aggiorna.csv',
      'modalita': 'aggiornamento',
      'nota': 'Un campo vuoto nel file non cancella il dato presente in AURA',
      'lettura': {
        'formato': 'csv', 'nome_formato': 'CSV', 'tabellare': true, 'riga_intestazione': 1,
        'dettagli': ['separatore «punto e virgola», codifica UTF-8'],
        'colonne': [
          {'colonna': 1, 'intestazione': 'Cognome', 'campo': 'cognome', 'etichetta': 'cognome'},
          {'colonna': 2, 'intestazione': 'Telefono', 'campo': null, 'etichetta': null},
        ],
      },
      'conteggi': {'aggiorna': 1, 'non_presente': 1},
      'ad': {'consultato': false, 'messaggio': ''},
      'righe': [
        {
          'indice': 1, 'origine': 'riga 2', 'azione': 'aggiorna', 'testo': 'Bianco | Paolo', 'selezionata': true,
          'nome_completo': 'Paolo Bianco', 'rup_id': 7, 'avvisi': [],
          'dati': {'nome': 'Paolo', 'cognome': 'Bianco', 'email': 'paolo.bianco@esempio.it', 'titolo': 'Arch.'},
          'email': {'proposta': 'paolo.bianco@esempio.it', 'provenienza': 'esistente', 'stato': 'esistente'},
          'differenze': [
            {'campo': 'titolo', 'etichetta': 'Titolo', 'attuale': 'Ing.', 'nuovo': 'Arch.', 'proposta': true},
            {'campo': 'email', 'etichetta': 'E-mail', 'attuale': 'paolo.bianco@esempio.it', 'nuovo': 'p.bianco@esempio.it',
              'proposta': true, 'contratti': 3},
          ],
        },
        {
          'indice': 2, 'origine': 'riga 3', 'azione': 'non_presente', 'testo': 'Neri | Anna', 'selezionata': false,
          'nome_completo': 'Anna Neri', 'rup_id': null, 'avvisi': [], 'differenze': [],
          'dati': {'nome': 'Anna', 'cognome': 'Neri'},
          'email': {'proposta': null, 'provenienza': null, 'stato': 'mancante'},
        },
      ],
    };
    final client = MockClient((r) async {
      final percorso = r.url.path;
      if (percorso.endsWith('/rup/import/impostazioni') && r.method == 'GET') {
        return json({'modello': '', 'ad_configurato': false});
      }
      if (percorso.endsWith('/rup/import/impostazioni')) return json(jsonDecode(r.body) as Object);
      if (percorso.endsWith('/rup/import/anteprima')) {
        inviati['anteprima'] = r.body;
        return json(anteprima);
      }
      if (percorso.endsWith('/rup/import/conferma')) {
        inviati['conferma'] = jsonDecode(r.body);
        return json({'nuovi': 0, 'aggiornati': 1, 'invariati': 0, 'email_cambiate': 1, 'contratti_aggiornati': 3, 'righe': []});
      }
      return json({});
    });
    final api = ContrattiApi(ApiClient('', client: client));
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: ImportaRupDialog(api: api, file: FileScelto('aggiorna.csv', Uint8List.fromList([1])))),
    ));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Aggiornamento'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Mostra l\'anteprima'));
    await tester.pumpAndSettle();
    expect('${inviati['anteprima']}', contains('aggiornamento'));
    expect(find.textContaining('Formato riconosciuto: CSV'), findsOneWidget);
    expect(find.text('Telefono → non riconosciuta'), findsOneWidget);
    expect(find.text('Non presente in AURA (1)'), findsOneWidget);
    expect(find.textContaining('3 contratti passeranno alla nuova e-mail'), findsOneWidget);
    expect(find.text('Accetta tutte le modifiche'), findsNothing); // in Aggiornamento si applica tutto
    await tester.tap(find.text('Aggiorna i RUP'));
    await tester.pumpAndSettle();
    final conferma = inviati['conferma'] as Map;
    expect(conferma['modalita'], 'aggiornamento');
    final righe = (conferma['righe'] as List).cast<Map<String, dynamic>>();
    expect(righe.map((r) => r['indice']), [1]);
    expect(Set.of(righe.single['campi'] as List), {'titolo', 'email'});
    expect(find.textContaining('contratti passati alla nuova e-mail: 3'), findsOneWidget);
  });

  testWidgets('il «?» accanto alla scelta del file apre la guida per preparare il file', (tester) async {
    tester.view.physicalSize = const Size(2400, 1600);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final client = MockClient((r) async => json({'modello': '', 'ad_configurato': false}));
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: ImportaRupDialog(api: ContrattiApi(ApiClient('', client: client)))),
    ));
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('Come preparare il file'));
    await tester.pumpAndSettle();
    expect(find.text('Come preparare il file dei RUP'), findsOneWidget);
    for (final t in titoliGuidaRup) {
      await tester.scrollUntilVisible(find.text('■ $t'), 200, scrollable: find.byType(Scrollable).last);
      expect(find.text('■ $t'), findsOneWidget, reason: t);
      if (t == titoliGuidaRup[2]) {
        await tester.scrollUntilVisible(find.textContaining(intestazioniRup.join(' · ')), 100,
            scrollable: find.byType(Scrollable).last);
        expect(find.textContaining(intestazioniRup.join(' · ')), findsOneWidget);
      }
    }
    await tester.tap(find.byTooltip('Chiudi la guida'));
    await tester.pumpAndSettle();
    expect(find.text('Come preparare il file dei RUP'), findsNothing);
  });

  testWidgets('correzioni al volo: data, codice fiscale, unità operativa dalle strutture, compila a mano', (tester) async {
    tester.view.physicalSize = const Size(2400, 1600);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final inviati = <String, Object?>{};
    final ricontrolli = <Map<String, dynamic>>[];
    final anteprima = {
      'file': 'Elenco RUP.docx',
      'ad': {'consultato': false, 'messaggio': ''},
      'righe': [
        {
          'indice': 1, 'azione': 'da_sistemare', 'testo': 'La sottoscritta Anna Verdi, nata a Cesena il 3l/02/1980 …',
          'selezionata': false, 'nome_completo': 'Anna Verdi', 'rup_id': null, 'differenze': [],
          'avvisi': [
            {'livello': 'errore', 'testo': 'data di nascita non riconosciuta in «Cesena il 3l/02/1980»'},
            {'livello': 'errore', 'testo': 'codice fiscale non valido: il codice fiscale ha 15 caratteri invece di 16'},
          ],
          'dati': {'nome': 'Anna', 'cognome': 'Verdi', 'forma': 'femminile', 'email': 'anna.verdi@esempio.it',
            'luogo_nascita': 'Cesena', 'data_nascita': null, 'codice_fiscale': 'VRDNNA80B43C57', 'unita_operativa': null},
          'email': {'proposta': 'anna.verdi@esempio.it', 'provenienza': 'modello', 'stato': 'solo_modello'},
        },
        {
          'indice': 2, 'azione': 'non_riconosciuto', 'testo': 'Il sottoscritto, vedi allegato', 'selezionata': false,
          'avvisi': <Object>[], 'differenze': <Object>[], 'rup_id': null,
        },
      ],
    };
    final client = MockClient((r) async {
      final percorso = r.url.path;
      if (percorso.endsWith('/ente/strutture')) {
        return json([
          {'id': 1, 'codice': 'UOR', 'descrizione': 'U.O. Attività Tecniche di Rimini', 'attiva': true},
          {'id': 2, 'codice': 'UOC', 'descrizione': 'U.O. Attività Tecniche di Cesena', 'attiva': true},
          {'id': 3, 'codice': 'OLD', 'descrizione': 'U.O. Soppressa', 'attiva': false},
        ]);
      }
      if (percorso.endsWith('/rup/import/impostazioni') && r.method == 'GET') {
        return json({'modello': '', 'ad_configurato': false});
      }
      if (percorso.endsWith('/rup/import/impostazioni')) return json(jsonDecode(r.body) as Object);
      if (percorso.endsWith('/rup/import/anteprima')) return json(anteprima);
      if (percorso.endsWith('/rup/import/ricontrolla')) {
        final corpo = jsonDecode(r.body) as Map<String, dynamic>;
        final righe = <Map<String, dynamic>>[];
        for (final x in (corpo['righe'] as List).cast<Map<String, dynamic>>()) {
          ricontrolli.add(x);
          final d = Map<String, dynamic>.of(x['dati'] as Map<String, dynamic>);
          final bloccanti = <String>[];
          final data = x['data_scritta'] as String?;
          if (data == '31/02/1980') {
            bloccanti.add('la data «31/02/1980» non esiste');
          } else if (data == '13/02/1980') {
            d['data_nascita'] = '1980-02-13';
          }
          final cf = '${d['codice_fiscale'] ?? ''}'.toUpperCase();
          if (cf.length != 16) bloccanti.add('il codice fiscale ha ${cf.length} caratteri invece di 16');
          d['codice_fiscale'] = cf;
          final avvisi = [for (final b in bloccanti) {'livello': 'errore', 'testo': b}];
          if (d['unita_operativa'] == null) avvisi.add({'livello': 'errore', 'testo': "manca l'unità operativa"});
          righe.add({'indice': x['indice'], 'dati': d, 'avvisi': avvisi, 'bloccanti': bloccanti, 'errori': avvisi.length});
        }
        return json({'righe': righe});
      }
      if (percorso.endsWith('/rup/import/conferma')) {
        inviati['conferma'] = jsonDecode(r.body);
        return json({'nuovi': 1, 'aggiornati': 0, 'invariati': 0, 'righe': []});
      }
      return json({});
    });
    final api = ContrattiApi(ApiClient('', client: client));
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: ImportaRupDialog(api: api, file: FileScelto('Elenco RUP.docx', Uint8List.fromList([1])))),
    ));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Mostra l\'anteprima'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Da sistemare (1)'));
    await tester.pumpAndSettle();
    // campi correggibili: luogo, data, codice fiscale
    final data = find.widgetWithText(TextField, 'Data di nascita');
    final cf = find.widgetWithText(TextField, 'Codice fiscale');
    expect(find.widgetWithText(TextField, 'Luogo di nascita'), findsOneWidget);
    expect(find.text('VRDNNA80B43C57'), findsOneWidget);
    // data impossibile: errore sotto il campo e importazione bloccata
    await tester.enterText(data, '31/02/1980');
    await tester.pump(const Duration(milliseconds: 800));
    await tester.pumpAndSettle();
    expect(ricontrolli.last['data_scritta'], '31/02/1980');
    expect(find.text('la data «31/02/1980» non esiste'), findsWidgets);
    // la riga sistemata resta visibile anche se cambia stato sotto il filtro
    await tester.enterText(data, '13/02/1980');
    await tester.enterText(cf, 'vrdnna80b53c573x');
    await tester.pump(const Duration(milliseconds: 800));
    await tester.pumpAndSettle();
    expect(find.text('VRDNNA80B53C573X'), findsOneWidget); // codice fiscale normalizzato dal server
    // unità operativa mancante: elenco delle strutture attive (non quella soppressa)
    expect(find.text('scegli dall\'elenco delle strutture'), findsOneWidget);
    await tester.tap(find.widgetWithText(TextField, 'Unità operativa'));
    await tester.pumpAndSettle();
    expect(find.text('U.O. Attività Tecniche di Rimini'), findsOneWidget);
    expect(find.text('U.O. Soppressa'), findsNothing);
    await tester.enterText(find.widgetWithText(TextField, 'Unità operativa'), 'cesena');
    await tester.pumpAndSettle();
    expect(find.text('U.O. Attività Tecniche di Rimini'), findsNothing);
    await tester.tap(find.text('U.O. Attività Tecniche di Cesena'));
    await tester.pump(const Duration(milliseconds: 800));
    await tester.pumpAndSettle();
    expect(find.text('Righe selezionate: 1'), findsOneWidget); // sistemata: proposta per l'importazione
    // blocco non riconosciuto: si può compilare a mano
    await tester.tap(find.text('Tutti (2)'));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.text('Compila a mano come nuovo RUP'));
    await tester.tap(find.text('Compila a mano come nuovo RUP'));
    await tester.pumpAndSettle();
    expect(find.widgetWithText(TextField, 'Nome'), findsNWidgets(2));
    await tester.tap(find.text('Importa le righe selezionate'));
    await tester.pumpAndSettle();
    final righe = ((inviati['conferma'] as Map)['righe'] as List).cast<Map<String, dynamic>>();
    expect(righe.single['indice'], 1);
    final d = righe.single['dati'] as Map;
    expect(d['data_nascita'], '1980-02-13');
    expect(d['codice_fiscale'], 'VRDNNA80B53C573X');
    expect(d['unita_operativa'], 'U.O. Attività Tecniche di Cesena');
    expect(d['articolo_uo'], 'l’');
  });

  test('colonne: nome e cognome ed e-mail modificabili solo dall\'amministratore', () {
    Map<String, bool> mod(bool admin) => {
      for (final c in colonneRup(modificabili: true, riservati: true, amministratore: admin)) c.campo: c.modificabile,
    };
    expect((mod(false)['nome_rup'], mod(false)['email'], mod(false)['nome']), (false, false, true));
    expect((mod(true)['nome_rup'], mod(true)['email'], mod(true)['codice_fiscale']), (true, true, true));
  });

  testWidgets('unisci RUP: doppione proposto per cognome, scelte campo per campo, scambio', (tester) async {
    tester.view.physicalSize = const Size(2000, 1600);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final inviati = <String, Object?>{};
    final righe = [
      {'id': 7, 'nome_rup': 'Grazia Rossi', 'cognome': 'Rossi', 'email': 'grazia.rossi@esempio.it', 'attivo': true},
      {'id': 30, 'nome_rup': 'Aldo Bianchi', 'cognome': 'Bianchi', 'email': 'a.bianchi@esempio.it', 'attivo': true},
      {'id': 59, 'nome_rup': 'Maria Grazia Rossi', 'cognome': 'Rossi', 'email': 'mariagrazia.rossi@esempio.it', 'attivo': true},
    ];
    Map<String, dynamic> dati(int id) => {
      ...righe.firstWhere((r) => r['id'] == id),
      'nome': id == 7 ? 'Grazia' : 'Maria Grazia',
      'codice_fiscale': id == 7 ? null : 'RSSMGR70A41C573X',
      'luogo_nascita': 'Cesena',
      'contratti': id == 7 ? 4 : 1,
    };
    final client = MockClient((r) async {
      if (r.url.path.endsWith('/rup/unione')) {
        final q = r.url.queryParameters;
        inviati['unione'] = q;
        return json({
          'tieni': dati(int.parse(q['tieni']!)),
          'doppione': dati(int.parse(q['doppione']!)),
          'campi': [
            {'campo': 'nome_rup', 'etichetta': 'Nome e cognome (tabella RUP)'},
            {'campo': 'nome', 'etichetta': 'Nome'},
            {'campo': 'codice_fiscale', 'etichetta': 'Codice fiscale'},
            {'campo': 'luogo_nascita', 'etichetta': 'Luogo di nascita'},
          ],
        });
      }
      if (r.url.path.endsWith('/unisci')) {
        inviati['unisci'] = {'percorso': r.url.path, ...jsonDecode(r.body) as Map<String, dynamic>};
        return json({'contratti_spostati': 1});
      }
      return json({});
    });
    final api = ContrattiApi(ApiClient('', client: client));
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: UnisciRupDialog(api: api, tieni: righe[0], tutti: righe)),
    ));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('unisci-doppione')));
    await tester.pumpAndSettle();
    // stesso cognome per primo
    final voci = tester.widgetList<Text>(find.textContaining('(id ')).map((t) => t.data!).toList();
    expect(voci.indexWhere((v) => v.contains('id 59')) < voci.indexWhere((v) => v.contains('id 30')), isTrue, reason: '$voci');
    await tester.tap(find.textContaining('Maria Grazia Rossi').last);
    await tester.pumpAndSettle();
    expect(inviati['unione'], {'tieni': '7', 'doppione': '59'});
    // codice fiscale vuoto in chi resta: proposto quello del doppione
    expect(tester.widget<RadioListTile<String>>(find.byKey(const Key('unisci-codice_fiscale-doppione'))).checked, isTrue);
    expect(tester.widget<RadioListTile<String>>(find.byKey(const Key('unisci-nome-tieni'))).checked, isTrue);
    await tester.tap(find.byKey(const Key('unisci-nome-doppione')));
    await tester.tap(find.byKey(const Key('unisci-nome_rup-doppione')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Unisci'));
    await tester.pumpAndSettle();
    final u = inviati['unisci']! as Map;
    expect(u['percorso'], '/api/v1/contratti/rup/7/unisci');
    expect(u['doppione_id'], 59);
    expect(u['scelte'], {'nome_rup': 'doppione', 'nome': 'doppione', 'codice_fiscale': 'doppione', 'luogo_nascita': 'tieni'});
    // casella «Elimina il doppione dopo l'unione» spuntata per impostazione
    expect(u['elimina_doppione'], isTrue);
  });

  testWidgets('unisci RUP: senza la casella il doppione resta', (tester) async {
    tester.view.physicalSize = const Size(2000, 1600);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    Map<String, dynamic>? inviato;
    final righe = [
      {'id': 7, 'nome_rup': 'Grazia Rossi', 'cognome': 'Rossi', 'email': 'grazia.rossi@esempio.it', 'attivo': true},
      {'id': 59, 'nome_rup': 'Maria Grazia Rossi', 'cognome': 'Rossi', 'email': 'mg.rossi@esempio.it', 'attivo': true},
    ];
    final client = MockClient((r) async {
      if (r.url.path.endsWith('/rup/unione')) {
        return json({
          'tieni': {...righe[0], 'contratti': 2},
          'doppione': {...righe[1], 'contratti': 1},
          'campi': [
            {'campo': 'nome', 'etichetta': 'Nome'},
          ],
        });
      }
      inviato = jsonDecode(r.body) as Map<String, dynamic>;
      return json({'contratti_spostati': 1, 'doppione_eliminato': false});
    });
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(body: UnisciRupDialog(api: ContrattiApi(ApiClient('', client: client)), tieni: righe[0], tutti: righe)),
    ));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('unisci-doppione')));
    await tester.pumpAndSettle();
    await tester.tap(find.textContaining('Maria Grazia Rossi').last);
    await tester.pumpAndSettle();
    expect(find.textContaining('si elimina'), findsOneWidget);
    await tester.tap(find.byKey(const Key('unisci-elimina-doppione')));
    await tester.pumpAndSettle();
    expect(find.textContaining('59 resta nella tabella, non attivo'), findsOneWidget);
    await tester.tap(find.text('Unisci'));
    await tester.pumpAndSettle();
    expect(inviato!['elimina_doppione'], isFalse);
  });

  test('colonna Contratti subito dopo Attivo, non modificabile', () {
    final colonne = colonneRup(modificabili: true, riservati: true, amministratore: true);
    final campi = colonne.map((c) => c.campo).toList();
    expect(campi.indexOf('contratti'), campi.indexOf('attivo') + 1);
    final c = colonne.firstWhere((c) => c.campo == 'contratti');
    expect((c.titolo, c.modificabile), ('Contratti', false));
  });

  final righeElimina = [
    {'id': 7, 'nome_rup': 'Grazia Rossi', 'cognome': 'Rossi', 'email': 'grazia.rossi@esempio.it', 'attivo': true},
    {'id': 30, 'nome_rup': 'Aldo Bianchi', 'cognome': 'Bianchi', 'email': 'a.bianchi@esempio.it', 'attivo': true},
    {'id': 41, 'nome_rup': 'Carla Neri', 'cognome': 'Neri', 'email': 'c.neri@esempio.it', 'attivo': false},
    {'id': 59, 'nome_rup': 'Maria Grazia Rossi', 'cognome': 'Rossi', 'email': 'mariagrazia.rossi@esempio.it', 'attivo': false},
  ];

  Future<List<http.Request>> apriElimina(WidgetTester tester, Map<String, dynamic> anteprima, int id) async {
    tester.view.physicalSize = const Size(1600, 1200);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final richieste = <http.Request>[];
    final client = MockClient((r) async {
      richieste.add(r);
      if (r.method == 'GET') return json(anteprima);
      return http.Response('', 204);
    });
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(
        body: EliminaRupDialog(
          api: ContrattiApi(ApiClient('', client: client)),
          rup: righeElimina.firstWhere((r) => r['id'] == id),
          tutti: righeElimina,
        ),
      ),
    ));
    await tester.pumpAndSettle();
    return richieste;
  }

  bool confermaAttiva(WidgetTester tester) =>
      tester.widget<ButtonStyleButton>(find.byKey(const Key('elimina-conferma'))).onPressed != null;

  testWidgets('elimina RUP senza contratti: basta la conferma', (tester) async {
    final richieste = await apriElimina(
        tester, {'id': 59, 'contratti': 0, 'contratti_chiusi': 0, 'da_riversare': 0, 'altri_riferimenti': []}, 59);
    expect(richieste.single.url.path, '/api/v1/contratti/rup/59/eliminazione');
    expect(find.textContaining('Non ha contratti'), findsOneWidget);
    expect(find.byKey(const Key('elimina-riversa')), findsNothing);
    expect(confermaAttiva(tester), isTrue);
    await tester.tap(find.byKey(const Key('elimina-conferma')));
    await tester.pumpAndSettle();
    expect(richieste.last.method, 'DELETE');
    expect(richieste.last.url.toString(), '/api/v1/contratti/rup/59');
  });

  testWidgets('elimina RUP con contratti: scelta obbligatoria, stesso cognome in cima, solo attivi', (tester) async {
    final richieste = await apriElimina(
        tester,
        {'id': 30, 'contratti': 3, 'contratti_chiusi': 1, 'da_riversare': 4, 'altri_riferimenti': ['2 interventi di Bitrix24']},
        7);
    expect(find.textContaining('Ha 3 contratti (più 1 chiusi)'), findsOneWidget);
    expect(find.text('2 interventi di Bitrix24'), findsOneWidget);
    expect(confermaAttiva(tester), isFalse);
    await tester.tap(find.byKey(const Key('elimina-riversa')));
    await tester.pumpAndSettle();
    final voci = tester.widgetList<Text>(find.textContaining('(id ')).map((t) => t.data!).toList();
    expect(voci.any((v) => v.contains('id 41')), isFalse, reason: 'non attivo: $voci');
    expect(voci.any((v) => v.contains('id 59')), isFalse, reason: 'non attivo: $voci');
    await tester.tap(find.textContaining('Aldo Bianchi').last);
    await tester.pumpAndSettle();
    expect(confermaAttiva(tester), isTrue);
    await tester.tap(find.byKey(const Key('elimina-conferma')));
    await tester.pumpAndSettle();
    expect(richieste.last.method, 'DELETE');
    expect(richieste.last.url.path, '/api/v1/contratti/rup/7');
    expect(richieste.last.url.queryParameters, {'riversa_a': '30'});
  });

  test('altri RUP: prima lo stesso cognome', () {
    final altri = altriRupPerCognome(righeElimina[0], righeElimina).map((r) => r['id']).toList();
    expect(altri, [59, 30, 41]);
  });
}
