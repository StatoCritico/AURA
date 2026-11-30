import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/contratti/contratti_elenco.dart';
import 'package:atti_pa/ui/contratti/contratti_page.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// Contratti sulle tabelle reali di NocoBase: sottovoci (Servizi professionali al posto degli
/// incarichi, D87), filtri per famiglia e categoria, colonne fisse e decise da Bitrix24 in sola
/// lettura, vocabolari di NocoBase non modificabili.
void main() {
  final riferimenti = {
    'tipi': [
      {'id': 1, 'sigla': 'AQ', 'denominazione': 'Accordo quadro', 'macro': 'accordo_quadro'},
      {'id': 3, 'sigla': 'AD', 'denominazione': 'Affidamento diretto', 'macro': 'affidamento'},
    ],
    'classificazioni': [
      {'id': 2, 'sigla': 'MSTR', 'denominazione': 'Manutenzione straordinaria'},
    ],
    'categorie': [
      for (final c in const [
        ('F', 'Forniture'),
        ('L', 'Lavori'),
        ('I', 'Servizi professionali'),
        ('E', 'Servizi professionali energy'),
      ])
        {'id': c.$1, 'codice': c.$1, 'nome': c.$2},
    ],
    'fasi': ['istruttoria', 'esecuzione'],
    'tipi_ruolo': ['Direttore dei lavori'],
    'codici': [
      {'id': 6, 'ccnn': 'CC06', 'denominazione': 'Correttivo'},
    ],
    'rup': [
      {'id': 1, 'nome': 'Paolo Bianco', 'email': 'paolo.bianco@auslromagna.it'},
    ],
    'famiglie': ['affidamento', 'accordo_quadro', 'contratto_applicativo', 'servizio_professionale'],
  };
  final contratto = {
    'id': 1,
    'codice': '25L07',
    'anno': 2025,
    'categoria': 'L',
    'sigla_operatore': 'DV',
    'titolo': 'Caldaia Riccione',
    'oggetto_breve': 'CaldaiaRiccione',
    'stato': 'esecuzione',
    'macro': 'affidamento',
    'famiglia': 'Affidamenti',
    'schede': ['ordini_lavoro', 'interventi', 'ruoli'],
    'ccnn': 'CC06',
  };

  testWidgets('sottovoci, filtri e servizi professionali', (tester) async {
    // il carattere dei test (Ahem) è circa il doppio di Roboto: serve una finestra larga per i nomi delle voci
    tester.view.physicalSize = const Size(2400, 1000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final chiamate = <String>[];
    final client = MockClient((r) async {
      chiamate.add('${r.url.path}?${Uri.decodeQueryComponent(r.url.query)}');
      final Object corpo = switch (r.url.path) {
        '/api/v1/contratti/riferimenti' => riferimenti,
        '/api/v1/contratti/contratti/anni' => {
          'anni': [2025],
        },
        '/api/v1/contratti/contratti' => {
          'contratti': [contratto],
          'totale': 1,
        },
        _ => {'voci': <Object>[], 'operatori': <Object>[]},
      };
      return http.Response.bytes(utf8.encode(jsonEncode(corpo)), 200, headers: {'content-type': 'application/json'});
    });
    await tester.pumpWidget(
      Provider<ApiClient>.value(
        value: ApiClient('', client: client),
        child: const MaterialApp(home: Scaffold(body: ContrattiPage())),
      ),
    );
    await tester.pumpAndSettle();
    for (final s in ['Affidamenti', 'Accordi quadro', 'Contratti applicativi', 'Servizi professionali']) {
      expect(find.text(s), findsWidgets);
    }
    expect(find.textContaining('Incarichi'), findsNothing);
    expect(chiamate.any((c) => c.contains('macro=affidamento')), isTrue, reason: '$chiamate');
    expect(find.text('25L07'), findsOneWidget);
    await tester.tap(find.text('Servizi professionali').first);
    await tester.pumpAndSettle();
    expect(chiamate.any((c) => c.contains('macro=servizio_professionale')), isTrue, reason: '$chiamate');
    // filtro rapido per categoria: solo I ed E, la lettera con il nome al passaggio del mouse
    expect(find.byTooltip('I · Servizi professionali'), findsOneWidget);
    expect(find.byTooltip('L · Lavori'), findsNothing);
    await tester.tap(find.byTooltip('E · Servizi professionali energy'));
    await tester.pumpAndSettle();
    expect(chiamate.any((c) => c.contains('categoria=E')), isTrue, reason: '$chiamate');
  });

  test('colonne del contratto: fissi e Bitrix24 in sola lettura', () {
    final colonne = {for (final c in colonneContratti(riferimenti)) c.campo: c};
    for (final campo in ['codice', 'anno', 'categoria', 'sigla_operatore', 'stato', 'classificazione_id', 'uuid']) {
      expect(colonne[campo]!.modificabile, isFalse, reason: campo);
    }
    for (final campo in ['titolo', 'rup_email', 'cig', 'importo', 'percorso_cartella', 'codice_appalti_aura_id']) {
      expect(colonne[campo]!.modificabile, isTrue, reason: campo);
    }
    expect(campoApiContratto('codice_appalti_aura_id'), 'codice_appalti_id');
    expect(categorieDellaFamiglia(riferimenti, 'affidamento').map((c) => c.$1), ['F', 'L']);
  });
}
