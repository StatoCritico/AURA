import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/energia/arera.dart';
import 'package:atti_pa/ui/energia/cer.dart';
import 'package:atti_pa/ui/energia/gse.dart';
import 'package:atti_pa/ui/energia/sottoschede.dart';
import 'package:atti_pa/ui/patrimonio/navigazione.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

const _tabelle = [
  'energia_cer', 'energia_cer_cabine', 'energia_cer_ruoli', 'energia_cer_pod', 'energia_gse_convenzioni',
  'energia_gse_conto_termico', 'energia_gse_car', 'energia_arera_anagrafica', 'energia_arera_adempimenti',
  'energia_arera_produzioni', 'energia_rendicontazioni', //
];

/// Apre [pagina] con un server finto: tabelle vuote, più le [risposte] per percorso. Restituisce le richieste.
Future<List<String>> _apri(WidgetTester tester, Widget pagina, [Map<String, Object> risposte = const {}]) async {
  tester.view.physicalSize = const Size(1600, 1000);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final richieste = <String>[];
  final client = MockClient((r) async {
    richieste.add('${r.method} ${r.url.path}${r.url.hasQuery ? '?${Uri.decodeFull(r.url.query)}' : ''}${r.body}');
    final Object corpo;
    if (risposte.containsKey(r.url.path)) {
      corpo = risposte[r.url.path]!;
    } else if (r.url.path.endsWith('/patrimonio/tabelle')) {
      corpo = {
        for (final t in _tabelle)
          t: {
            'colonne': [
              {'campo': 'id', 'etichetta': 'ID', 'tipo': 'intero', 'sola_lettura': true, 'sistema': true},
              {'campo': 'nome', 'etichetta': 'Nome', 'tipo': 'testo'},
            ],
          },
      };
    } else if (r.url.path.endsWith('/voci')) {
      corpo = {'voci': []};
    } else {
      corpo = {'righe': [], 'totale': 0, 'etichette': {}};
    }
    return http.Response(jsonEncode(corpo), 200, headers: {'content-type': 'application/json; charset=utf-8'});
  });
  await tester.pumpWidget(MultiProvider(
    providers: [
      Provider<ApiClient>.value(value: ApiClient('http://prova', client: client)),
      ChangeNotifierProvider(create: (_) => NavigatorePatrimonio()),
    ],
    child: MaterialApp(home: Scaffold(body: pagina)),
  ));
  await tester.pumpAndSettle();
  return richieste;
}

void main() {
  test('Numeri e date in italiano', () {
    expect(numeroItaliano(1234567), '1.234.567');
    expect(numeroItaliano(-1234.5), '-1.234,50');
    expect(numeroItaliano(null), '–');
    expect(dataItaliana('2026-12-14'), '14/12/2026');
    expect(dataItaliana(null), '–');
  });

  testWidgets('CER: quadro con ruoli, POD, avvisi e soli link web; poi le tabelle', (tester) async {
    final richieste = await _apri(tester, const CerPagina(), {
      '/api/v1/energia/gse/cer/riepilogo': {
        'avvisi': ['Il POD IT001E00000001 è in più CER nello stesso periodo: CER Prova, Altra'],
        'cer': [
          {'denominazione': 'CER Prova', 'stato': 'attiva', 'ruoli': ['socio fondatore', 'prosumer'], 'cabine': <String>[],
           'pod': 3, 'pod_per_ruolo': {'prosumer': 1, 'consumer': 2}, 'potenza_kw': 1050.5, 'atto_adesione': 'Delibera 1',
           'atto_link': 'https://esempio.it/atto', 'documenti_link': 'javascript:alert(1)', 'sito': null,
           'cartella_documenti': null},
        ],
      },
    }); // fmt: skip
    expect(find.text('CER Prova (attiva)'), findsOneWidget);
    expect(find.text('Ruoli dell\'ente: socio fondatore, prosumer'), findsOneWidget);
    expect(find.text('Cabine primarie: non indicati'), findsOneWidget);
    expect(find.text('POD: 3 (1 prosumer, 2 consumer) · impianti 1.050,50 kW'), findsOneWidget);
    expect(find.textContaining('in più CER'), findsOneWidget);
    expect(find.text('Atto di adesione'), findsOneWidget);
    expect(find.text('Documenti'), findsNothing); // non è un indirizzo http
    await tester.tap(find.text('POD'));
    await tester.pumpAndSettle();
    expect(richieste.any((r) => r.startsWith('GET /api/v1/patrimonio/energia_cer_pod?')), isTrue);
    expect(tester.takeException(), isNull);
  });

  testWidgets('GSE: solo attive all\'inizio, filtro istituzionale/commerciale, CAR', (tester) async {
    final richieste = await _apri(tester, const GsePagina());
    String ultima(String t) => richieste.lastWhere((r) => r.startsWith('GET /api/v1/patrimonio/$t?'));
    expect(ultima('energia_gse_convenzioni'), contains('f.stato=attiva'));
    expect(ultima('energia_gse_convenzioni'), isNot(contains('f.attivita')));
    await tester.tap(find.text('Commerciale'));
    await tester.pumpAndSettle();
    expect(ultima('energia_gse_convenzioni'), contains('f.attivita=commerciale'));
    await tester.tap(find.text('Solo attive'));
    await tester.pumpAndSettle();
    expect(ultima('energia_gse_convenzioni'), isNot(contains('f.stato')));
    await tester.tap(find.text('Conto termico'));
    await tester.pumpAndSettle();
    expect(ultima('energia_gse_conto_termico'), contains('f.attivita=commerciale'));
    await tester.tap(find.text('CAR'));
    await tester.pumpAndSettle();
    expect(ultima('energia_gse_car'), isNotEmpty);
    expect(tester.takeException(), isNull);
  });

  testWidgets('ARERA: anagrafica, scadenze del contributo, controlli e preparazione dell\'anno', (tester) async {
    final richieste = await _apri(tester, const AreraPagina(), {
      '/api/v1/energia/arera/riepilogo': {
        'potenza_kw': 250.0, 'impianti': 3, 'senza_potenza': 1, 'soglia_esonero_kw': 100, 'oltre_soglia': true,
        'scadenze': [
          {'tipo': 'contributo', 'anno': 2026, 'scadenza': '2026-12-14', 'stato': 'da fare', 'importo': 72.0,
           'giorni': -9},
          {'tipo': 'indagine produttori', 'anno': 2026, 'scadenza': '2027-04-09', 'stato': 'da fare', 'importo': null, 'giorni': 100},
        ],
        'variazioni': [{'voce': 'delegato: Anna Verdi', 'termine': '2026-12-30', 'giorni': 7}],
      },
      '/api/v1/energia/arera/produzioni': {
        'anno': 2025, 'righe': 1, 'mancanti': ['FV Prova'],
        'da_controllare': [{'impianto': 'CHP Prova', 'controlli': ['potenza netta maggiore della lorda']}],
        'totali': {'generazione_netta_kwh': 1000.0, 'autoconsumi_kwh': 900.0, 'immissioni_kwh': 100.0},
      },
      '/api/v1/energia/arera/produzioni/prepara': {'anno': 2025, 'create': 1},
    }); // fmt: skip
    expect(find.textContaining('3, 250 kW in tutto (1 senza potenza)'), findsOneWidget);
    expect(find.textContaining('è dovuta'), findsOneWidget);
    expect(find.textContaining('30/12/2026 (tra 7 giorni): delegato: Anna Verdi'), findsOneWidget);
    await tester.tap(find.text('Contributo'));
    await tester.pumpAndSettle();
    expect(find.textContaining('14/12/2026 (scaduta da 9 giorni) – contributo 2026, da fare, 72 €'), findsOneWidget);
    expect(find.textContaining('indagine produttori 2026'), findsNothing);
    expect(richieste.any((r) => r.contains('f.tipo=contributo|comunicazione contributo|separazione contabile')
        || r.contains('f.tipo=contributo|comunicazione+contributo|separazione+contabile')), isTrue);
    await tester.tap(find.text('Produzione'));
    await tester.pumpAndSettle();
    expect(find.text('Impianti in esercizio senza dati: FV Prova'), findsOneWidget);
    expect(find.text('CHP Prova: potenza netta maggiore della lorda'), findsOneWidget);
    await tester.tap(find.text('Prepara le righe mancanti'));
    await tester.pumpAndSettle();
    expect(richieste.any((r) => r.startsWith('POST /api/v1/energia/arera/produzioni/prepara{"anno":')), isTrue);
    expect(tester.takeException(), isNull);
  });

  testWidgets('Rendicontazioni: solo la Regione, con la spiegazione', (tester) async {
    final richieste = await _apri(tester, const RendicontazioniEnergiaPagina());
    expect(find.text('Regione'), findsOneWidget);
    expect(find.textContaining('non sono ancora definiti'), findsOneWidget);
    expect(richieste.any((r) => r.contains('energia_rendicontazioni?') && r.contains('f.destinatario=Regione')), isTrue);
  });
}
