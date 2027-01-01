import 'dart:convert';
import 'dart:typed_data';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/contabilita/certificati.dart';
import 'package:atti_pa/ui/contabilita/computi.dart';
import 'package:atti_pa/ui/contabilita/comune.dart';
import 'package:atti_pa/ui/permessi.dart';
import 'package:atti_pa/util/scelta_file.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

const _k = '/api/v1/contabilita';
const _lungo = 'OPERE STRADALI E SISTEMAZIONI ESTERNE > Percorso pedonale > Pavimentazioni in calcestre';

final _file = {
  'id': 'f1', 'tipo': 'contabilita', 'titolo': null, 'nome_file': 'Contabilità dei lavori di riqualificazione al 31 maggio.xpwe', 'totale': '57700.00',
  'numero_voci': 5, 'data_documento': '2026-05-31', 'conteggi': {'errore': 1, 'avviso': 2, 'nota': 0}, //
};
final _computo = {..._file, 'id': 'f0', 'tipo': 'computo', 'nome_file': 'Computo.xpwe', 'totale': '105000.00'};
final _riepilogo = {
  'totale': '57700.00', 'numero_voci': 5, 'numero_prezzi': 4, 'programma': 'PriMus', 'dati_generali': {'oggetto': 'Lavori di prova'}, 'manodopera': null,
  'manodopera_media': null, 'senza_manodopera': 4, 'sicurezza': '2500.00', 'sicurezza_segnata': '2500.00', 'dal': '2026-03-01', 'al': '2026-05-02',
  'categorie': [
    {'nome': _lungo, 'voci': 3, 'importo': '45200.00', 'percentuale': '78.34'},
    {'nome': 'Impianti', 'voci': 2, 'importo': '12500.00', 'percentuale': '21.66'},
  ],
  'capitoli': [], 'pesanti': [{'codice': 'A1', 'descrizione': 'Lavorazione lunga ' * 12, 'um': 'm2', 'quantita': '900', 'importo': '45000.00', 'percentuale': '77.99'}],
};
final _avvisi = [
  {'gravita': 'errore', 'messaggio': 'La quantità scritta è 11,00, la somma delle misure è 10,00', 'voce': 1, 'codice': 'A1'},
  {'gravita': 'nota', 'messaggio': '2 voci senza data', 'voce': null, 'codice': null},
];
final _sal = {
  'id': 's1', 'numero': 1, 'data': '2026-03-31', 'file_id': 'f1', 'totale': '29500.00', 'ribasso': '10', 'descrizione_criterio': 'voci da 1 a 3 del file',
  'criterio': {'modo': 'voci', 'fino_voce': 3, 'prezzi_ribassati': false, 'sicurezza': {'flag': true, 'categorie': []}, 'aliquota': '22'}, 'certificato': null,
};
final _calcolo = {
  'passaggi': [
    {'codice': 'netto', 'etichetta': 'Netto progressivo', 'come': 'somma delle quote del SAL', 'importo': '29500.00', 'segno': '='},
    {'codice': 'ritenuta', 'etichetta': 'Ritenuta 0,50% a garanzia dei contributi', 'come': '0,50% di 29.500,00', 'importo': '147.50', 'segno': '-'},
    {'codice': 'credito', 'etichetta': "Credito dell'impresa, IVA esclusa", 'come': '', 'importo': '29352.50', 'segno': '='},
  ],
  'importo_in_lettere': 'ventinovemilatrecentocinquantadue/50', 'dicitura_iva': "IVA versata all'Erario", 'avvisi': ['Manca il riscontro'],
  'termini': {'certificato': '2026-04-07', 'pagamento': '2026-04-30'},
};
final _verifiche = [
  {'chiave': 'durc', 'etichetta': "DURC regolare dell'impresa e dei subappaltatori", 'serve': true, 'fatta': false, 'data': null},
];
final _elencoCertificati = {
  'certificati': [
    {'id': 'c1', 'numero': 1, 'data': '2026-04-02', 'stato': 'emesso', 'tipo': 'acconto', 'sal_id': 's1', 'importo': '29352.50', 'iva': '6457.55'},
    {'id': 'c2', 'numero': 2, 'data': null, 'stato': 'bozza', 'tipo': 'saldo', 'sal_id': 's1', 'importo': '147.50', 'iva': '32.45'},
  ],
  'sal': [_sal], 'importo': '95000.00', 'regimi_iva': {'scissione': 'Scissione dei pagamenti'}, 'recuperi': {'proporzionale': 'In proporzione', 'percentuale': 'Percentuale fissa'},
  'proposta': {'numero': 3, 'sal_id': 's1', 'scelte': {'tipo': 'acconto', 'anticipazione': {'modo': 'proporzionale', 'importo': '19000'}, 'data_riferimento': '2026-03-31'}},
};

Object? _risposta(String rotta) => switch (rotta) {
      'GET $_k/contratti/1' => {'id': 1, 'ordini': [{'id': 'o1', 'numero': 1, 'oggetto': 'Manutenzione straordinaria delle coperture'}]},
      'GET $_k/lavori' => {'file': [_file, _computo], 'sal': [_sal], 'importo': '95000.00', 'iva_percentuale': '22', 'ribasso_proposto': '10'},
      'POST $_k/file' => {'tipo': 'contabilita', 'riepilogo': _riepilogo, 'avvisi': _avvisi, 'confronto': null, 'salvato': false},
      'GET $_k/file/f1' => {..._file, 'riepilogo': _riepilogo, 'avvisi': _avvisi},
      'GET $_k/file/f1/voci' => {
          'voci': [
            {'numero': 1, 'codice': 'A1', 'descrizione': 'Lavorazione ' * 20, 'um': 'm2', 'quantita': '400', 'prezzo': '50', 'importo': '20000.00', 'data': '2026-03-01', 'categoria': _lungo, 'avvisi': ['x']},
          ],
          'totale_voci': 250, 'importo': '57700.00', 'pagina': 1, 'per_pagina': 100,
        },
      'GET $_k/file/f1/voci/1' => {
          'misure': [{'descrizione': 'tratto nord', 'parti': '2*(1+0.5)', 'lunghezza': '10', 'larghezza': '', 'altezza': '', 'quantita': '30.00'}],
          'somma_misure': '30.00', 'capitolo': 'Edilizia', 'manodopera': '35',
        },
      'GET $_k/file/f1/progressivi' => {
          'voci': [for (var i = 1; i <= 5; i++) {'numero': i, 'codice': 'A$i', 'descrizione': 'Voce $i', 'data': '2026-03-0$i', 'progressivo': '${i * 1000}.00'}],
        },
      'POST $_k/sal/calcola' => {
          'lavori_lordo': '30000.00', 'ribasso': '10', 'lavori_netto': '27000.00', 'sicurezza': '2500.00', 'altri_non_ribassabili': '0', 'totale': '29500.00', 'nel_periodo': '29500.00',
          'precedente': null, 'ripartizione': [{'voce': 'Lavori al netto del ribasso', 'importo': '27000.00', 'aliquota_iva': '22'}], 'avvisi': _avvisi,
        },
      'GET $_k/raffronto' => {
          'a': 'Computo', 'b': 'Contabilità', 'stati': {'variata': 'Quantità variata'},
          'totali': {'prima': '105000.00', 'dopo': '57700.00', 'in_piu': '200.00', 'in_meno': '47500.00', 'differenza': '-47300.00', 'scostamento': '-45.05'},
          'righe': [{'codice': 'A1', 'descrizione': 'Lavorazione', 'um': 'm2', 'categoria': '', 'quantita_a': '1000', 'quantita_b': '900', 'prezzo_a': '50', 'prezzo_b': '50', 'differenza': '-5000.00', 'scostamento': '-10.00', 'stato': 'variata'}],
        },
      'GET $_k/certificati' => _elencoCertificati,
      'POST $_k/certificati/calcola' => {'calcolo': _calcolo, 'verifiche': _verifiche},
      'GET $_k/certificati/c1' => {'id': 'c1', 'numero': 1, 'stato': 'emesso', 'sal_id': 's1', 'scelte': {}, 'calcolo': _calcolo, 'verifiche': _verifiche},
      'GET $_k/certificati/c1/valori' => {'righe': [{'nome': 'Credito', 'valore': '29.352,50'}], 'sa1': [{'nome': 'Importo cumulato', 'valore': '29.500,00'}], 'testo': 'x', 'testo_sa1': 'y'},
      _ => const <String, dynamic>{},
    };

Future<List<http.Request>> _apri(WidgetTester tester, Widget pagina, {double larghezza = 1280, bool contratto = true}) async {
  tester.view.physicalSize = Size(larghezza, larghezza < 500 ? 760 : 1400);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final richieste = <http.Request>[];
  final client = MockClient((r) async {
    richieste.add(r);
    return http.Response(jsonEncode(_risposta('${r.method} ${r.url.path}')), 200, headers: {'content-type': 'application/json; charset=utf-8'});
  });
  final scelto = ContrattoScelto();
  if (contratto) scelto.scegli({'id': 1, 'codice': '26L01', 'titolo': 'Riqualificazione del percorso pedonale'});
  await tester.pumpWidget(MultiProvider(
    providers: [
      Provider<ApiClient>.value(value: ApiClient('http://prova', client: client)),
      ChangeNotifierProvider<ContrattoScelto>.value(value: scelto),
    ],
    child: MaterialApp(
      locale: const Locale('it'),
      supportedLocales: const [Locale('it')],
      localizationsDelegates: GlobalMaterialLocalizations.delegates,
      home: Scaffold(body: pagina),
    ),
  ));
  await tester.pumpAndSettle();
  return richieste;
}

Map<String, dynamic> _corpo(List<http.Request> r, String fine) =>
    jsonDecode(r.lastWhere((x) => x.url.path.endsWith(fine) && x.method == 'POST').body) as Map<String, dynamic>;

/// Scorre l'ultimo elenco finché [f] compare: gli elenchi costruiscono solo ciò che si vede.
Future<void> _mostra(WidgetTester t, Finder f) async {
  for (final passo in [-200.0, 200.0]) {
    for (var i = 0; i < 30 && f.evaluate().isEmpty; i++) {
      await t.drag(find.byType(ListView).last, Offset(0, passo), warnIfMissed: false);
      await t.pumpAndSettle();
    }
  }
}

Future<void> _tocca(WidgetTester t, Finder f) async {
  await _mostra(t, f);
  await t.ensureVisible(f);
  await t.pumpAndSettle();
  await t.tap(f);
  await t.pumpAndSettle();
}

void main() {
  setUp(PermessoScheda.azzera);

  for (final larghezza in [360.0, 1280.0]) {
    testWidgets('Computi e SAL a $larghezza', (tester) async {
      final pagina = ComputiPagina(scegli: () async => [FileScelto('nuovo.xpwe', Uint8List.fromList([1]))]);
      final r = await _apri(tester, pagina, larghezza: larghezza);
      expect(find.textContaining('57.700,00 € lordi'), findsOneWidget);
      // caricamento: anteprima, poi salvataggio
      await _tocca(tester, find.text('Carica XPWE'));
      expect(find.text('57.700,00 €'), findsOneWidget);
      expect(r.where((x) => x.url.path == '$_k/file'), hasLength(1));
      await _tocca(tester, find.text('Salva il file'));
      expect(latin1.decode(r.lastWhere((x) => x.url.path == '$_k/file').bodyBytes), contains('name="conferma"'));
      // dettaglio del file con le misure
      await _tocca(tester, find.textContaining('57.700,00 € lordi'));
      await tester.drag(find.textContaining('Totale lordo delle'), const Offset(0, -200));
      await tester.pumpAndSettle();
      expect(find.text('Voci più pesanti'), findsOneWidget);
      await _tocca(tester, find.text('Voci'));
      expect(find.text('Pagina 1 di 3'), findsOneWidget);
      await _tocca(tester, find.textContaining('400,00 m2'));
      expect(find.text('2*(1+0,5)'), findsOneWidget);
      await _tocca(tester, find.byTooltip('Chiudi'));
      // confronto
      await _tocca(tester, find.text('Confronta'));
      expect(find.text('-47.300,00 €'), findsOneWidget);
      expect(r.last.url.queryParameters, containsPair('a', 'f0'));
      await _tocca(tester, find.byTooltip('Chiudi'));
      // nuovo SAL: il totale cambia con l'ultima voce
      await _tocca(tester, find.byKey(const ValueKey('nuovo-sal')));
      await _mostra(tester, find.widgetWithText(TextField, 'Ultima voce'));
      await tester.enterText(find.widgetWithText(TextField, 'Ultima voce'), '4');
      await tester.pumpAndSettle();
      expect(find.textContaining('voce: 4.000,00 €'), findsOneWidget);
      await _tocca(tester, find.byTooltip('Voce seguente'));
      expect(find.textContaining('voce: 5.000,00 €'), findsOneWidget);
      await _tocca(tester, find.text('Calcola'));
      final dati = _corpo(r, '/sal/calcola');
      expect(dati['numero'], 2);
      expect(dati['ribasso'], '10');
      expect(dati['criterio'], containsPair('fino_voce', 5));
      expect(dati['criterio'], containsPair('prezzi_ribassati', false));
      await _mostra(tester, find.text('Totale progressivo, IVA esclusa'));
      expect(find.text('Totale progressivo, IVA esclusa'), findsOneWidget);
      await _tocca(tester, find.text('Salva il SAL'));
      expect(r.any((x) => x.method == 'POST' && x.url.path == '$_k/sal'), isTrue);
    });

    testWidgets('Certificati a $larghezza', (tester) async {
      final r = await _apri(tester, const CertificatiPagina(), larghezza: larghezza);
      expect(find.textContaining('Certificato n. 1: 29.352,50 €'), findsOneWidget);
      await _tocca(tester, find.byKey(const ValueKey('nuovo-certificato')));
      final dati = _corpo(r, '/certificati/calcola');
      expect(dati['numero'], 3);
      expect((dati['scelte'] as Map)['importo_contratto'], '95000.00');
      expect(((dati['scelte'] as Map)['anticipazione'] as Map)['importo'], '19000');
      await _tocca(tester, find.byTooltip('Aggiungi: Pagamenti diretti ai subappaltatori, IVA esclusa'));
      await tester.enterText(find.widgetWithText(TextField, 'Impresa'), 'Beta');
      await _mostra(tester, find.widgetWithText(TextField, 'Importo'));
      await tester.enterText(find.widgetWithText(TextField, 'Importo').last, '1.500');
      await tester.pumpAndSettle();
      await _tocca(tester, find.text('Calcola'));
      expect(((_corpo(r, '/certificati/calcola')['scelte'] as Map)['subappaltatori'] as List).single, {'nome': 'Beta', 'importo': '1500'});
      await _mostra(tester, find.textContaining('In lettere: ventinovemila'));
      expect(find.textContaining('In lettere: ventinovemila'), findsOneWidget);
      await _tocca(tester, find.textContaining('DURC regolare'));
      await _tocca(tester, find.text('Salva la bozza'));
      expect(((_corpo(r, '/certificati')['scelte'] as Map)['verifiche'] as Map)['durc'], containsPair('fatta', true));
      // emesso: si legge soltanto; valori da copiare
      await _tocca(tester, find.textContaining('Certificato n. 1: 29.352,50 €'));
      expect(find.text('Salva la bozza'), findsNothing);
      await _tocca(tester, find.byTooltip('Chiudi'));
      await _tocca(tester, find.byTooltip('Altre azioni').first);
      expect(find.text('Annulla il certificato'), findsOneWidget);
      await _tocca(tester, find.text('Valori da copiare'));
      expect(find.text('29.500,00'), findsOneWidget);
    });
  }

  testWidgets('Senza contratto e con il solo permesso Mostra', (tester) async {
    await _apri(tester, const PermessoScheda(soloConsultazione: true, child: CertificatiPagina()), contratto: false);
    expect(find.textContaining('Scegli un contratto'), findsOneWidget);
    await _apri(tester, const PermessoScheda(soloConsultazione: true, child: ComputiPagina()));
    await tester.tap(find.text('Carica XPWE'), warnIfMissed: false);
    await tester.pumpAndSettle();
    expect(find.text('Salva il file'), findsNothing);
  });
}
