import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/admin/riservatezza.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// Amministrazione → Riservatezza: modalità (cambiata con conferma), modelli in sola lettura,
/// registro delle uscite con i filtri; pseudonimizzazione (interruttore e prova).
void main() {
  Map<String, dynamic> stato(String modalita, {bool admin = true}) => {
        'modalita': modalita,
        'scelta_dall_ente': false,
        'predefinita': 'bilanciata',
        'modalita_possibili': [
          {'codice': 'rigida', 'descrizione': 'Rigida: non esce nessun testo con dati rilevati.'},
          {'codice': 'bilanciata', 'descrizione': 'Bilanciata: i dati forti non escono.'},
          {'codice': 'aperta', 'descrizione': 'Aperta: non escono solo i testi marcati.'},
        ],
        'modelli': {
          'interno': {'configurato': true, 'provider': 'openai_compatibile', 'modello': 'risposte', 'host': 'gateway',
                      'variabili': 'LLM_*'},
          'esterno': {'configurato': false},
          'nota': 'Solo il modello interno: nessun contenuto va a un modello esterno.',
        },
        'conservazione_mesi': 12,
        'puo_modificare': admin,
        'pseudonimi': {'attiva': true, 'scelta_dall_ente': false, 'predefinita': true, 'con_modello': false,
                       'con_effetto': false},
      };

  testWidgets('modalità, modelli e registro delle uscite', (tester) async {
    tester.view.physicalSize = const Size(1400, 2400);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    var attuale = stato('bilanciata');
    final richieste = <String>[];
    final client = MockClient((r) async {
      richieste.add('${r.method} ${r.url.path}${r.url.hasQuery ? '?${r.url.query}' : ''}');
      Object? corpo = attuale;
      if (r.method == 'PUT' && r.url.path == '/api/v1/riservatezza/modalita') {
        attuale = stato((jsonDecode(r.body) as Map)['modalita'] as String);
        corpo = attuale;
      } else if (r.url.path == '/api/v1/riservatezza/uscite') {
        corpo = {
          'uscite': [
            {'id': 1, 'data': '2026-12-06T10:00:00', 'esito': 'blocca', 'destinazione': 'Modello esterno gemini',
             'contesto': 'verifica', 'utente': null, 'categorie': ['CODICE_FISCALE'], 'motivo': 'Dati riservati rilevati'},
          ],
        };
      }
      return http.Response(jsonEncode(corpo), 200, headers: {'content-type': 'application/json'});
    });
    await tester.pumpWidget(Provider<ApiClient>.value(
      value: ApiClient('http://prova', client: client),
      child: const MaterialApp(home: Scaffold(body: RiservatezzaPage())),
    ));
    await tester.pumpAndSettle();
    expect(find.text('Solo il modello interno: nessun contenuto va a un modello esterno.'), findsOneWidget);
    expect(find.text('Non configurato'), findsOneWidget);
    expect(find.text('CODICE_FISCALE'), findsOneWidget);
    expect(find.text('lavoro automatico'), findsOneWidget);

    await tester.tap(find.text('Aperta'));
    await tester.pumpAndSettle();
    expect(find.textContaining('escono verso l\'esterno più contenuti'), findsOneWidget);
    await tester.tap(find.text('Conferma'));
    await tester.pumpAndSettle();
    expect(richieste, contains('PUT /api/v1/riservatezza/modalita'));
    expect(attuale['modalita'], 'aperta');

    await tester.tap(find.text('Tutti'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Bloccate').last);
    await tester.pumpAndSettle();
    expect(richieste.last, contains('esito=blocca'));
  });

  testWidgets('pseudonimizzazione: interruttore con conferma e prova', (tester) async {
    tester.view.physicalSize = const Size(1400, 2600);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    var attuale = stato('bilanciata');
    final corpi = <String, Object?>{};
    final client = MockClient((r) async {
      Object? corpo = attuale;
      if (r.method == 'PUT' && r.url.path == '/api/v1/riservatezza/pseudonimi') {
        final attiva = (jsonDecode(r.body) as Map)['attiva'];
        corpi['PUT'] = attiva;
        attuale = {
          ...attuale,
          'pseudonimi': {...(attuale['pseudonimi'] as Map), 'attiva': attiva ?? true, 'scelta_dall_ente': attiva != null},
        };
        corpo = attuale;
      } else if (r.url.path == '/api/v1/riservatezza/prova-pseudonimi') {
        corpi['prova'] = jsonDecode(r.body);
        corpo = {
          'pseudonimizzato': 'Il sig. [PERSONA_01] scrive da [EMAIL_01]',
          'segnaposto': [
            {'segnaposto': '[PERSONA_01]', 'valore': 'Mario Inventato'},
            {'segnaposto': '[EMAIL_01]', 'valore': 'mario@esempio.it'},
          ],
          'categorie': {'PERSONA': 1, 'EMAIL': 1},
        };
      } else if (r.url.path == '/api/v1/riservatezza/uscite') {
        corpo = {'uscite': []};
      }
      return http.Response(jsonEncode(corpo), 200, headers: {'content-type': 'application/json'});
    });
    await tester.pumpWidget(Provider<ApiClient>.value(
      value: ApiClient('http://prova', client: client),
      child: const MaterialApp(home: Scaffold(body: RiservatezzaPage())),
    ));
    await tester.pumpAndSettle();
    expect(find.text('Pseudonimizzazione verso il modello esterno'), findsOneWidget);
    expect(find.textContaining('interruttore non ha effetto'), findsOneWidget);
    expect(find.textContaining('restano dati personali'), findsOneWidget);

    await tester.tap(find.byType(Switch));
    await tester.pumpAndSettle();
    expect(find.textContaining('dati personali in chiaro'), findsOneWidget);
    await tester.tap(find.text('Conferma'));
    await tester.pumpAndSettle();
    expect(corpi['PUT'], false);
    expect(find.text('Scelta dell\'ente.'), findsOneWidget);
    await tester.tap(find.text('Torna all\'impostazione predefinita'));
    await tester.pumpAndSettle();
    expect(corpi['PUT'], isNull);
    expect(find.text('Torna all\'impostazione predefinita'), findsNothing);

    await tester.enterText(find.widgetWithText(TextField, 'Testo di prova (non viene salvato)'),
        'Il sig. Mario Inventato scrive da mario@esempio.it');
    await tester.enterText(find.byType(TextField).at(1), 'Anna Bianchi, ');
    await tester.tap(find.text('Pseudonimizza'));
    await tester.pumpAndSettle();
    expect((corpi['prova'] as Map)['nomi'], ['Anna Bianchi']);
    expect(find.text('Il sig. [PERSONA_01] scrive da [EMAIL_01]'), findsOneWidget);
    expect(find.text('• [PERSONA_01] = Mario Inventato'), findsOneWidget);
  });
}
