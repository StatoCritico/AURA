import 'dart:convert';
import 'dart:typed_data';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/contabilita/comune.dart';
import 'package:atti_pa/ui/contabilita/revisione.dart';
import 'package:atti_pa/ui/permessi.dart';
import 'package:atti_pa/ui/procedimento/adeguamento.dart';
import 'package:atti_pa/ui/contabilita/prezzari_albero.dart';
import 'package:atti_pa/ui/procedimento/prezzi.dart';
import 'package:atti_pa/util/scelta_file.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

Map<String, dynamic> _p(String id, String nome, String regione, {String tipo = 'regionale'}) => {
      'id': id, 'nome': nome, 'tipo': tipo, 'anno': 2026, 'territorio': regione, 'contratto_id': null, 'contratto': null, 'numero_voci': 12, 'modificabile': false,
      'validita': {'stato': 'vigente', 'messaggio': 'Valido fino al 31/12/2026'}, //
    };

Map<String, dynamic> _riga(int n, String stato) => {
      'n': n, 'codice': 'RER22-A.$n', 'descrizione': 'Scavo $n', 'um': 'mc', 'quantita': '100', 'prezzo': '10', 'sicurezza': false, 'nuovo_prezzo': stato == 'abbinata' ? '12' : null,
      'nuovo_codice': stato == 'abbinata' ? 'RER26-A.$n' : null, 'voce_id': 1, 'descrizione_diversa': false, 'a_mano': false, 'importo': '1000.00',
      'nuovo_importo': stato == 'abbinata' ? '1200.00' : '1000.00', 'stato': stato, //
    };

final _esito = {
  'righe': [_riga(1, 'abbinata'), _riga(2, 'da_abbinare')], 'conteggi': {'abbinata': 1, 'da_abbinare': 1}, 'stati': {'da_abbinare': 'Da abbinare', 'esclusa': 'Esclusa dal confronto'},
  'quota': '80', 'contratto': '1800.00', 'aggiornato': '1980.00', 'differenza': '180.00', 'lordo': '144.00', 'gia_riconosciuto': '0', 'riconosciuto': '144.00', 'messaggio': 'Maggior importo',
  'avvisi': ['1 voci senza un prezzo aggiornato'], 'completo': false, 'copertura': null, //
};

final _file = {
  'nome_file': 'sal.ods', 'formato': 'OpenDocument', 'totale': '2000.00', 'avvisi': [], 'fogli': [{'nome': 'SAL', 'scelto': true}],
  'colonne': [{'titolo': 'Tariffa', 'campo': 'codice', 'esempi': ['RER22-A.1']}, {'titolo': 'Q.tà', 'campo': 'quantita', 'esempi': ['100']}],
  'campi': {'codice': 'Codice', 'quantita': 'Quantità'},
  'righe': [for (final n in [1, 2]) {'n': n, 'codice': 'RER22-A.$n', 'descrizione': 'Scavo $n', 'um': 'mc', 'quantita': '100', 'prezzo': '10', 'importo': '1000.00', 'data': null, 'sicurezza': false}], //
};

void main() {
  final inviati = <String, dynamic>{};
  final chieste = <Uri>[];

  ApiClient api() => ApiClient('', client: MockClient((r) async {
        final p = r.url.path;
        chieste.add(r.url);
        Object? o;
        if (r.method == 'POST' && r.headers['content-type']?.startsWith('application/json') == true) inviati[p.split('/').last] = jsonDecode(r.body);
        if (p.endsWith('/prezzari')) {
          o = {'prezzari': [_p('a', 'Emilia 2026', 'Emilia-Romagna'), _p('b', 'Marche 2026', 'Marche'), _p('c', 'Elenco 26L01', '', tipo: 'contratto')], 'tipi': {}, 'campi': {}};
        } else if (p.endsWith('/contabilita/contratti/7')) {
          o = {'id': 7, 'prezzario': {'id': 'x', 'nome': 'Emilia 2023', 'anno': 2023, 'territorio': 'Emilia-Romagna', 'ereditato': false}};
        } else if (p.endsWith('/capitoli')) {
          o = {
            'capitoli': [
              {'percorso': 'A - Edilizia', 'nome': 'A - Edilizia', 'livello': 0, 'voci': 10}, {'percorso': 'A - Edilizia > Scavi', 'nome': 'Scavi', 'livello': 1, 'voci': 4},
              {'percorso': 'A - Edilizia > Murature', 'nome': 'Murature', 'livello': 1, 'voci': 6}, {'percorso': 'D - Impianti', 'nome': 'D - Impianti', 'livello': 0, 'voci': 2}, //
            ],
            'um': [],
          };
        } else if (p.endsWith('/voci')) {
          o = {'totale': 1, 'voci': [{'id': 5, 'codice': 'RER26-A.5', 'descrizione': 'Scavo di sbancamento', 'um': 'm³', 'prezzo': '12', 'capitolo': 'A - Edilizia > Scavi', 'prezzario': 'Emilia 2026'}]};
        } else if (p.endsWith('/file')) {
          o = _file;
        } else if (p.endsWith('/prezzi/adeguamento/calcola')) {
          o = _esito;
        } else if (p.endsWith('/prezzi/importo')) {
          o = {'voci': 2, 'lavori': '2000.00', 'sicurezza': '0', 'importo': '1800.00', 'avvisi': []};
        } else if (p.endsWith('/prezzi/indici')) {
          o = {'tol': [for (var n = 1; n <= 20; n++) {'n': n, 'nome': 'TOL.$n prova'}], 'mesi': ['2026-05', '2026-08', '2026-09'], 'fonti': ['ISTAT'],
            'valori': {for (var n = 1; n <= 20; n++) '$n': {'2026-05': '100', '2026-08': '107', '2026-09': '109'}}};
        } else if (p.endsWith('/prezzi/regole')) {
          o = {'adeguamento': null, 'revisione': null};
        } else if (p.endsWith('/revisioni/regole')) {
          o = {'regole': [{'codice': 'lavori', 'nome': 'Lavori: 3% e 90%', 'soglia': '3', 'quota': '90', 'solo_eccedenza': true}]};
        } else if (p.contains('/adeguamento/contratto/')) {
          o = r.method == 'POST' ? {'id': 'x'} : {'adeguamenti': [], 'totale': '0'};
        } else if (p.contains('/revisioni/')) {
          o = {'revisioni': [], 'totale': '0', 'variazione': '0.08', 'indice_base': '100', 'indice_periodo': '108', 'variazione_applicata': '0.05', 'quota': '90', 'importo_periodo': '1800',
            'revisione': '81.00', 'messaggio': 'ok'};
        }
        return http.Response.bytes(utf8.encode(jsonEncode(o ?? {})), 200, headers: {'content-type': 'application/json'});
      }));

  Future<void> apri(WidgetTester t, Widget pagina, double larghezza, {bool mostra = false}) async {
    t.view.physicalSize = Size(larghezza, 1000);
    t.view.devicePixelRatio = 1;
    addTearDown(t.view.reset);
    addTearDown(PermessoScheda.azzera);
    inviati.clear();
    chieste.clear();
    await t.pumpWidget(MultiProvider(
      providers: [
        Provider<ApiClient>.value(value: api()),
        ChangeNotifierProvider<ContrattoScelto>.value(value: ContrattoScelto()..scegli({'id': 7, 'codice': '26L01', 'titolo': 'Prova'})),
      ],
      child: MaterialApp(home: Scaffold(body: PermessoScheda(soloConsultazione: mostra, child: pagina))),
    ));
    await t.pumpAndSettle();
  }

  Future<FileScelto?> scegli(List<String> estensioni) async {
    expect(estensioni, containsAll(['xlsx', 'csv', 'xpwe', 'ods']));
    return FileScelto('sal.ods', Uint8List.fromList([1]));
  }

  for (final larghezza in [360.0, 1280.0]) {
    testWidgets('albero dei prezzari a ${larghezza.toInt()} px', (t) async {
      await apri(t, const AlberoPrezzariPagina(), larghezza);
      expect(find.text('Emilia-Romagna'), findsOneWidget);
      expect(find.text('Marche'), findsOneWidget);
      expect(find.text('Marche 2026'), findsNothing); // Regione chiusa
      expect(find.textContaining('Elenco 26L01'), findsNothing);
      await t.tap(find.descendant(of: find.byKey(const ValueKey('ramo-p:a')), matching: find.byType(IconButton)));
      await t.pumpAndSettle();
      expect(find.text('A - Edilizia'), findsOneWidget);
      expect(find.text('Scavi'), findsNothing);
      await t.tap(find.descendant(of: find.byKey(const ValueKey('ramo-c:a:A - Edilizia')), matching: find.byType(IconButton)));
      await t.pumpAndSettle();
      await t.tap(find.text('Scavi'));
      await t.pumpAndSettle();
      expect(find.text('RER26-A.5'), findsOneWidget);
      expect(chieste.last.queryParameters['capitolo'], 'A - Edilizia > Scavi');
      if (larghezza < 900) {
        await t.tap(find.text('Categorie'));
        await t.pumpAndSettle();
      }
      await t.enterText(find.byKey(const ValueKey('filtro-categorie')), 'mura');
      await t.pumpAndSettle();
      expect(find.text('Murature'), findsOneWidget);
      expect(find.text('D - Impianti'), findsNothing);
      expect(t.takeException(), isNull);
    });

    testWidgets('adeguamento dal file a ${larghezza.toInt()} px', (t) async {
      await apri(t, AdeguamentoPagina(scegli: scegli), larghezza);
      await t.tap(find.byKey(const ValueKey('nuovo-adeguamento')));
      await t.pumpAndSettle();
      await t.tap(find.byKey(const ValueKey('carica-file')));
      await t.pumpAndSettle();
      expect(find.textContaining('sal.ods: 2 voci, 2.000,00'), findsOneWidget);
      await t.enterText(find.widgetWithText(TextField, 'Ribasso %'), '10,5');
      await t.pumpAndSettle();
      final pagina = find.byType(Scrollable).first;
      await t.ensureVisible(find.byKey(const ValueKey('calcola')));
      await t.pumpAndSettle();
      await t.tap(find.byKey(const ValueKey('calcola')));
      await t.pumpAndSettle();
      expect(inviati['calcola']['ribasso'], '10.5');
      expect(inviati['calcola']['prezzario_id'], 'a'); // l'edizione in vigore della Regione del contratto
      expect((inviati['calcola']['righe'] as List).length, 2);
      expect(find.text('Adeguamento: 144,00 €'), findsOneWidget);
      await t.scrollUntilVisible(find.byKey(const ValueKey('voce-2')), 200, scrollable: pagina); // «Da guardare»: solo la voce non abbinata
      expect(find.byKey(const ValueKey('voce-1')), findsNothing);
      await t.ensureVisible(find.byTooltip('Cambia la voce'));
      await t.pumpAndSettle();
      await t.tap(find.byTooltip('Cambia la voce'));
      await t.pumpAndSettle();
      await t.tap(find.text('Escludi dal confronto'));
      await t.pumpAndSettle();
      expect(inviati['calcola']['scelte'], {'2': {'escludi': true}});
      await t.enterText(find.widgetWithText(TextField, 'Titolo'), 'SAL 7');
      await t.ensureVisible(find.byKey(const ValueKey('salva')));
      await t.pumpAndSettle();
      await t.tap(find.byKey(const ValueKey('salva')));
      await t.pumpAndSettle();
      expect(inviati['7']['titolo'], 'SAL 7');
      expect(t.takeException(), isNull);
    });
  }

  testWidgets('revisione: indici dalle TOL', (t) async {
    await apri(t, const RevisionePagina(), 1280);
    await t.tap(find.byKey(const ValueKey('nuova-revisione')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const ValueKey('da-tol')));
    await t.pumpAndSettle();
    for (final (k, v) in [('Mese di aggiudicazione', '05/2026'), ('Periodo dal', '08/2026'), ('Periodo al', '09/2026')]) {
      await t.tap(find.byKey(ValueKey('mese-$k')));
      await t.pumpAndSettle();
      await t.tap(find.text(v).last);
      await t.pumpAndSettle();
    }
    await t.enterText(find.byKey(const ValueKey('peso-tol-1')), '60');
    await t.enterText(find.byKey(const ValueKey('peso-tol-3')), '40');
    await t.pumpAndSettle();
    await t.tap(find.byKey(const ValueKey('usa-tol')));
    await t.pumpAndSettle();
    await t.enterText(find.byKey(const ValueKey('importo')), '1.800,00');
    await t.tap(find.text('Lavori: 3% e 90%'));
    await t.tap(find.byKey(const ValueKey('calcola')));
    await t.pumpAndSettle();
    expect(inviati['calcola']['indici'], [
      {'nome': 'TOL.1 prova', 'peso': '60', 'base': '100', 'periodo': ['107', '109']}, {'nome': 'TOL.3 prova', 'peso': '40', 'base': '100', 'periodo': ['107', '109']}, //
    ]);
    expect(t.takeException(), isNull);
  });

  testWidgets('le quattro schede di Prezzi si aprono, anche in sola consultazione', (t) async {
    await apri(t, const PrezziPagina(), 1280, mostra: true);
    for (final s in ['Revisione', 'Indici TOL', 'Quale si applica', 'Adeguamento']) {
      await t.tap(find.text(s).first);
      await t.pumpAndSettle();
      expect(t.takeException(), isNull, reason: s);
    }
  });
}
