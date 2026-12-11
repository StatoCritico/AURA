import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/admin/registro_ia.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// Amministrazione → Registro IA (S2): riepilogo in alto, righe con il collegamento al controllo delle
/// uscite, filtri e pagine nella query, conservazione (0 = mai, con conferma).
void main() {
  Map<String, dynamic> riga(int id, {String esito = 'riuscito', Map<String, dynamic>? uscita}) => {
        'id': id, 'data': '2026-12-11T10:0$id:00', 'utente': id == 1 ? null : 'mario', 'funzione': 'assistente',
        'funzione_etichetta': 'Assistente (messaggi)', 'compito': 'assistente_sistema', 'oggetto': 'bozza',
        'oggetto_id': 'b-$id', 'modello': 'risposte', 'provider': 'openai_compatibile', 'destinazione': 'esterno',
        'livello': 'PUBBLICO', 'pseudonimizzato': true, 'caratteri_inviati': 120, 'caratteri_ricevuti': 30,
        'durata_ms': 900, 'esito': esito, 'segnalazioni': {'citazioni_non_verificate': 1}, 'uscita': uscita,
      };

  testWidgets('riepilogo, righe, filtri, pagine e conservazione', (tester) async {
    tester.view.physicalSize = const Size(1800, 1400);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final richieste = <String>[];
    Object? corpoPut;
    var giorni = 90;
    final client = MockClient((r) async {
      richieste.add('${r.method} ${r.url.path}${r.url.hasQuery ? '?${r.url.query}' : ''}');
      Object corpo;
      if (r.url.path == '/api/v1/registro-ia') {
        corpo = {
          'righe': [riga(1), riga(2, esito: 'rifiutato', uscita: {'id': 7, 'esito': 'blocca', 'motivo': 'Dati riservati'})],
          'totale': 60, 'pagina': int.parse(r.url.queryParameters['pagina'] ?? '1'), 'per_pagina': 50, 'pagine': 2,
          'funzioni': {'assistente': 'Assistente (messaggi)', 'verifica': 'Verifica degli atti'},
          'esiti': {'riuscito': 'Riuscito', 'rifiutato': 'Rifiutato dal controllo delle uscite'},
          'destinazioni': ['interno', 'esterno'],
        };
      } else if (r.url.path == '/api/v1/registro-ia/riepilogo') {
        corpo = {
          'dal': '2026-11-12', 'al': '2026-12-11', 'totale': 60, 'caratteri_inviati': 7200, 'caratteri_ricevuti': 1800,
          'per_funzione': [{'chiave': 'assistente', 'etichetta': 'Assistente (messaggi)', 'conteggio': 60}],
          'per_utente': [{'chiave': 'mario', 'etichetta': 'mario', 'conteggio': 59},
                         {'chiave': '(automatico)', 'etichetta': '(automatico)', 'conteggio': 1}],
          'per_destinazione': [{'chiave': 'esterno', 'etichetta': 'esterno', 'conteggio': 60}],
          'per_esito': [{'chiave': 'riuscito', 'etichetta': 'Riuscito', 'conteggio': 59}],
        };
      } else {
        if (r.method == 'PUT') {
          corpoPut = jsonDecode(r.body);
          giorni = ((corpoPut as Map)['giorni'] as int?) ?? 90;
        }
        corpo = {
          'giorni': giorni, 'predefiniti': 90, 'scelti_dall_ente': giorni != 90, 'massimo': 3650,
          'avviso': giorni == 0 ? 'Con 0 giorni il registro non si cancella mai.' : null,
        };
      }
      return http.Response(jsonEncode(corpo), 200, headers: {'content-type': 'application/json'});
    });
    await tester.pumpWidget(Provider<ApiClient>.value(
      value: ApiClient('http://prova', client: client),
      child: const MaterialApp(home: Scaffold(body: RegistroIaPage())),
    ));
    await tester.pumpAndSettle();

    expect(find.textContaining('60 attività con l\'IA'), findsOneWidget);
    expect(find.text('Assistente (messaggi): 60'), findsOneWidget);
    expect(find.text('Pagina 1 di 2 (60)'), findsOneWidget);
    expect(find.text('blocca – Dati riservati'), findsOneWidget);
    expect(find.text('automatico'), findsOneWidget);
    expect(find.text('Conservazione: 90 giorni'), findsOneWidget);

    // pagina successiva
    await tester.tap(find.byTooltip('Pagina successiva'));
    await tester.pumpAndSettle();
    expect(richieste.where((x) => x.startsWith('GET /api/v1/registro-ia?')).last, contains('pagina=2'));

    // filtro della funzione: si torna alla prima pagina
    await tester.tap(find.text('Tutte').first);
    await tester.pumpAndSettle();
    await tester.tap(find.text('Verifica degli atti').last);
    await tester.pumpAndSettle();
    final ultima = richieste.where((x) => x.startsWith('GET /api/v1/registro-ia?')).last;
    expect(ultima, contains('funzione=verifica'));
    expect(ultima, contains('pagina=1'));
    expect(richieste.where((x) => x.startsWith('GET /api/v1/registro-ia/riepilogo?')).last, contains('funzione=verifica'));

    // conservazione: 0 = mai, con la conferma
    await tester.tap(find.text('Conservazione: 90 giorni'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField).last, '0');
    await tester.tap(find.text('Salva'));
    await tester.pumpAndSettle();
    expect(find.text('Non cancellare mai il registro?'), findsOneWidget);
    await tester.tap(find.text('Conferma'));
    await tester.pumpAndSettle();
    expect(corpoPut, {'giorni': 0});
    expect(find.text('Conservazione: non si cancella mai'), findsOneWidget);
    expect(find.text('Con 0 giorni il registro non si cancella mai.'), findsOneWidget);
  });
}
