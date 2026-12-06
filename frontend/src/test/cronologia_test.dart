import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/contratti/cronologia.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// Cronologia del contratto (D2): raggruppamento per anno, lacune al loro posto, conflitti
/// evidenziati con tutte le date, data parziale mostrata con la sua precisione, filtro per tipo.
void main() {
  final dati = {
    'eventi': [
      {
        'id': 'e-1', 'tipo': 'inizio', 'tipo_etichetta': 'Inizio / consegna', 'data': '2025-04-01',
        'precisione': 'giorno', 'data_testo': '01/04/2025', 'anno': 2025, 'descrizione': 'Inizio del contratto',
        'fase': '41', 'affidabilita': 'alta', 'indicativa': false, 'futura': false,
        'fonti': [
          {'tipo': 'campo', 'etichetta': 'contratti.data_inizio (riga 1)', 'affidabilita': 'alta', 'data_testo': '01/04/2025'},
          {'tipo': 'file', 'etichetta': '41_Consegna/2025-04-10 Verbale.pdf', 'percorso': '41_Consegna/2025-04-10 Verbale.pdf',
           'affidabilita': 'media', 'data_testo': '10/04/2025'},
        ],
        'conflitto': [
          {'data': '2025-04-01', 'data_testo': '01/04/2025', 'fonti': [0]},
          {'data': '2025-04-10', 'data_testo': '10/04/2025', 'fonti': [1]},
        ],
      },
      {
        'id': 'e-2', 'tipo': 'sal', 'tipo_etichetta': 'SAL / contabilità', 'data': '2025-07', 'precisione': 'mese',
        'data_testo': 'luglio 2025', 'anno': 2025, 'descrizione': 'SAL 1 luglio 2025', 'affidabilita': 'media',
        'indicativa': false, 'futura': false, 'conflitto': null,
        'fonti': [{'tipo': 'file', 'etichetta': '45_Contab/SAL 1 luglio 2025.pdf', 'percorso': '45_Contab/SAL 1 luglio 2025.pdf',
                   'affidabilita': 'media'}],
      },
      {
        'id': 'e-3', 'tipo': 'ultimazione', 'tipo_etichetta': 'Ultimazione', 'data': '2026-02-20', 'precisione': 'giorno',
        'data_testo': '20/02/2026', 'anno': 2026, 'descrizione': 'Certificato di ultimazione', 'affidabilita': 'media',
        'indicativa': false, 'futura': false, 'conflitto': null,
        'fonti': [{'tipo': 'file', 'etichetta': '51_Ultimazione/c.pdf', 'percorso': '51_Ultimazione/c.pdf', 'affidabilita': 'media'}],
      },
    ],
    'lacune': [
      {'dal': '2025-07-31', 'al': '2026-02-20', 'giorni': 204, 'fino_a_oggi': false, 'prima_di': 'e-3'},
    ],
    'tipi': [
      {'tipo': 'inizio', 'etichetta': 'Inizio / consegna', 'conteggio': 1},
      {'tipo': 'sal', 'etichetta': 'SAL / contabilità', 'conteggio': 1},
      {'tipo': 'ultimazione', 'etichetta': 'Ultimazione', 'conteggio': 1},
    ],
    'riepilogo': {'eventi': 3, 'conflitti': 1, 'lacune': 1, 'scadenze': 0},
    'soglia_lacune': 90,
    'avvisi': <String>[],
    'avvertenza': 'Strumento di lavoro: verificare.',
  };

  test('righe: anni, lacune al loro posto, filtro senza lacune', () {
    final righe = righeCronologia(dati);
    expect(righe.map((r) => r.$1).toList(), ['anno', 'evento', 'evento', 'lacuna', 'anno', 'evento']);
    final filtrate = righeCronologia(dati, tipi: {'sal'});
    expect(filtrate.map((r) => r.$1).toList(), ['anno', 'evento']);
    expect(filtrate.last.$2['id'], 'e-2');
  });

  testWidgets('scheda Cronologia: conflitto, lacuna, data al mese, filtro', (tester) async {
    tester.view.physicalSize = const Size(2000, 1400);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final chiamate = <String>[];
    final client = MockClient((r) async {
      chiamate.add(r.url.toString());
      return http.Response.bytes(utf8.encode(jsonEncode(dati)), 200, headers: {'content-type': 'application/json'});
    });
    await tester.pumpWidget(Provider<ApiClient>.value(
      value: ApiClient('', client: client),
      child: const MaterialApp(home: Scaffold(body: CronologiaContratto(contrattoId: 1))),
    ));
    await tester.pumpAndSettle();
    expect(chiamate.single, contains('/api/v1/contratti/contratti/1/cronologia'));
    expect(chiamate.single, contains('soglia_lacune=90'));
    expect(find.text('2025'), findsOneWidget);
    expect(find.text('2026'), findsOneWidget);
    expect(find.text('luglio 2025'), findsOneWidget);
    expect(find.textContaining('Le fonti indicano date diverse'), findsOneWidget);
    expect(find.textContaining('Lacuna: nessun evento documentato dal 31/07/2025 al 20/02/2026'), findsOneWidget);
    await tester.tap(find.textContaining('SAL / contabilità (1)'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Lacuna'), findsNothing);
    expect(find.text('Certificato di ultimazione'), findsNothing);
    expect(find.text('SAL 1 luglio 2025'), findsOneWidget);
  });
}
