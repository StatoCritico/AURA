import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/bozze/nuovo_atto.dart';
import 'package:atti_pa/ui/contratti/contratti_elenco.dart';
import 'package:atti_pa/ui/contratti/contratti_page.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// Contratti sulle tabelle reali di NocoBase: sottovoci (Servizi professionali al posto degli
/// incarichi, D87), filtri per famiglia e categoria, colonne fisse in sola lettura, fase e
/// classificazione modificabili in AURA (18/12/2026).
void main() {
  final riferimenti = {
    'tipi': [
      {'id': 1, 'sigla': 'AQ', 'denominazione': 'Accordo quadro', 'macro': 'accordo_quadro'},
      {'id': 3, 'sigla': 'AD', 'denominazione': 'Affidamento diretto', 'macro': 'affidamento'},
      {'id': 4, 'sigla': 'BG', 'denominazione': 'Bando di gara', 'macro': 'gara'},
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
      {'id': 1, 'nome': 'Paolo Bianco', 'email': 'paolo.bianco@ausl.example.it'},
    ],
    'famiglie': ['affidamento', 'accordo_quadro', 'contratto_applicativo', 'servizio_professionale', 'gara', 'global'],
    'sottovoci': ['diretto', 'accordo_quadro', 'contratto_applicativo', 'gara', 'global'],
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
    'schede': ['ordini_lavoro', 'ruoli'],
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
        // la sottovoce Global è vuota: nessun tipo global service in archivio
        '/api/v1/contratti/contratti' => r.url.queryParameters['macro'] == 'global'
            ? {'contratti': <Object>[], 'totale': 0}
            : {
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
    // sottovoci del 18/12/2026, nell'ordine: Diretti (imprese e professionisti insieme), Accordi
    // quadro, Contratti applicativi, Gare, Global
    final ordine = ['Diretti', 'Accordi quadro', 'Contratti applicativi', 'Gare', 'Global'];
    final x = [for (final s in ordine) tester.getTopLeft(find.text(s).first).dx];
    for (var i = 1; i < x.length; i++) {
      expect(x[i], greaterThan(x[i - 1]), reason: '${ordine[i]} dopo ${ordine[i - 1]}');
    }
    expect(find.text('Affidamenti'), findsNothing);
    expect(find.text('Servizi professionali'), findsNothing);
    expect(find.textContaining('Incarichi'), findsNothing);
    expect(chiamate.any((c) => c.contains('macro=diretto')), isTrue, reason: '$chiamate');
    expect(find.text('25L07'), findsOneWidget);
    // tutte le lettere insieme, il nome al passaggio del mouse
    expect(find.byTooltip('L · Lavori'), findsOneWidget);
    expect(find.byTooltip('I · Servizi professionali'), findsOneWidget);
    String ultimaCategoria() {
      final u = chiamate.lastWhere((c) => c.contains('/contratti/contratti'));
      return Uri.parse(u).queryParameters['categoria'] ?? '';
    }

    // un clic accende la lettera
    await tester.tap(find.byTooltip('L · Lavori'));
    await tester.pumpAndSettle();
    expect(ultimaCategoria(), 'L');
    // una seconda lettera: OR
    await tester.tap(find.byTooltip('I · Servizi professionali'));
    await tester.pumpAndSettle();
    expect(ultimaCategoria(), 'I|L');
    // un secondo clic spegne
    await tester.tap(find.byTooltip('L · Lavori'));
    await tester.pumpAndSettle();
    expect(ultimaCategoria(), 'I');
    await tester.tap(find.byTooltip('I · Servizi professionali'));
    await tester.pumpAndSettle();
    expect(ultimaCategoria(), '');
    // «Tutte» spegne tutto
    await tester.tap(find.byTooltip('L · Lavori'));
    await tester.tap(find.byTooltip('I · Servizi professionali'));
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('Tutte le categorie'));
    await tester.pumpAndSettle();
    expect(ultimaCategoria(), '');

    // Gare: famiglia gara, filtro rapido per lettera anche qui
    await tester.tap(find.text('Gare').first);
    await tester.pumpAndSettle();
    expect(chiamate.last, contains('macro=gara'));
    await tester.tap(find.byTooltip('L · Lavori'));
    await tester.pumpAndSettle();
    expect(chiamate.last, allOf(contains('macro=gara'), contains('categoria=L')));
    // Global: vuota, con la spiegazione
    await tester.tap(find.text('Global').first);
    await tester.pumpAndSettle();
    expect(chiamate.last, contains('macro=global'));
    expect(find.textContaining('Nessun global service'), findsOneWidget);
    expect(find.byTooltip('I · Servizi professionali'), findsOneWidget);
  });

  test('colonne del contratto: fissi in sola lettura, fase e classificazione modificabili (18/12/2026)', () {
    final colonne = {for (final c in colonneContratti(riferimenti)) c.campo: c};
    // CIG e CUP (0..n) si gestiscono nella scheda «CIG e CUP»; titolo = primi 255 caratteri dell'oggetto esteso;
    // l'assistente al RUP si sceglie in Contratti → Assistenti (19/12/2026)
    for (final campo in ['codice', 'anno', 'categoria', 'sigla_operatore', 'uuid', 'bitrix_id', 'progressivo',
        'cig', 'cup', 'titolo', 'oggetto_rup', 'assistente_rup_email']) {
      expect(colonne[campo]!.modificabile, isFalse, reason: campo);
    }
    expect(colonne['stato']!.scelte!.map((s) => s.$1), ['istruttoria', 'esecuzione']);
    expect(colonne['classificazione_id']!.scelte!.single.$2, 'MSTR – Manutenzione straordinaria');
    expect(colonne['stato']!.titolo, 'Fase');
    for (final campo in ['oggetto_esteso', 'oggetto_compatto', 'rup_email', 'importo', 'percorso_cartella',
        'codice_appalti_aura_id', 'stato', 'classificazione_id', 'procedura', 'finanziamento', 'data_avvio_procedura']) {
      expect(colonne[campo]!.modificabile, isTrue, reason: campo);
    }
    expect(campoApiContratto('codice_appalti_aura_id'), 'codice_appalti_id');
    expect(colonne.containsKey('data_nascita'), isFalse); // contratti_aura non c'è più
    // i tre oggetti: senza i campi nuovi valgono titolo e oggetto_breve
    expect(colonne['oggetto_esteso']!.testo!({'titolo': 'Caldaia'}), 'Caldaia');
    expect(colonne['oggetto_compatto']!.testo!({'oggetto_breve': 'CaldaiaProva'}), 'CaldaiaProva');
    expect(colonne['cig']!.testo!({'cig': 'ZC81A2B3C4', 'cig_tutti': [{}, {}, {}]}), 'ZC81A2B3C4 (+2)');
    expect(categorieDellaFamiglia(riferimenti, 'affidamento').map((c) => c.$1), ['F', 'L']);
    expect(categorieDellaFamiglia(riferimenti, 'servizio_professionale').map((c) => c.$1), ['I', 'E']);
    expect(categorieDellaFamiglia(riferimenti, 'affidamento|servizio_professionale').map((c) => c.$1), ['F', 'L', 'I', 'E']);
    for (final m in ['diretto', 'gara', 'global']) {
      expect(categorieDellaFamiglia(riferimenti, m).map((c) => c.$1), ['F', 'L', 'I', 'E'], reason: m);
    }
  });

  test('modelli di atto adatti alla famiglia del contratto', () {
    expect(tipoContrattoAdatto(['affidamento'], 'affidamento'), isTrue);
    expect(tipoContrattoAdatto(['diretto'], 'servizio_professionale'), isTrue);
    expect(tipoContrattoAdatto(['diretto'], 'gara'), isFalse);
    expect(tipoContrattoAdatto(['gara'], 'gara'), isTrue);
    // gare e global service erano affidamenti: i modelli per gli affidamenti restano proposti
    expect(tipoContrattoAdatto(['affidamento'], 'gara'), isTrue);
    expect(tipoContrattoAdatto(['affidamento'], 'global'), isTrue);
    expect(tipoContrattoAdatto(['accordo_quadro'], 'global'), isFalse);
  });
}
