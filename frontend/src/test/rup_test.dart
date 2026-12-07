import 'dart:convert';
import 'dart:typed_data';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/contratti/contratti_api.dart';
import 'package:atti_pa/ui/contratti/rup.dart';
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
    expect(find.text('Importa RUP da Word'), findsOneWidget);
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
    await tester.tap(find.text('Titolo: Ing. → Arch.'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Importa le righe selezionate'));
    await tester.pumpAndSettle();
    final righe = ((inviati['conferma'] as Map)['righe'] as List).cast<Map<String, dynamic>>();
    expect(righe.map((r) => r['indice']), [2, 3]);
    expect((righe[0]['dati'] as Map)['email'], 'm.rossi@esempio.it');
    expect(righe[1]['campi'], ['unita_operativa']);
    expect(find.textContaining('Nuovi: 1'), findsOneWidget);
  });
}
