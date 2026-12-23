import 'dart:convert';
import 'dart:typed_data';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/energia/da_associare.dart';
import 'package:atti_pa/ui/energia/edifici.dart';
import 'package:atti_pa/ui/energia/importa.dart';
import 'package:atti_pa/ui/energia/interventi.dart';
import 'package:atti_pa/ui/energia/mappa_impianti.dart';
import 'package:atti_pa/ui/energia/produzione.dart';
import 'package:atti_pa/ui/energia/scheda_sede.dart';
import 'package:atti_pa/ui/patrimonio/navigazione.dart';
import 'package:atti_pa/ui/patrimonio/pagina_tabella.dart';
import 'package:atti_pa/ui/permessi.dart';
import 'package:atti_pa/util/scelta_file.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

http.Response _json(Object? corpo, [int stato = 200]) =>
    http.Response.bytes(utf8.encode(jsonEncode(corpo)), stato, headers: {'content-type': 'application/json'});

Map<String, Object?> _col(String campo, String etichetta, [String tipo = 'testo', String? rif]) =>
    {'campo': campo, 'etichetta': etichetta, 'tipo': tipo, 'rif': ?rif, 'sola_lettura': campo == 'id'};

final _tabelle = {
  'energia_ape': {'colonne': [_col('id', 'ID', 'intero'), _col('sede_id', 'Sede', 'rif', 'sedi'), _col('codice_sace', 'Codice SACE'),
      _col('documento', 'Documento')]},
  'energia_interventi': {'colonne': [_col('id', 'ID', 'intero'), _col('sede_id', 'Sede', 'rif', 'sedi'), _col('intervento', 'Intervento'),
      _col('documento', 'Documento')]},
  'energia_impianti': {'colonne': [_col('id', 'ID', 'intero'), _col('sede_id', 'Sede', 'rif', 'sedi'),
      _col('denominazione', 'Denominazione'), _col('officina_id', 'Officina elettrica', 'rif', 'energia_officine'),
      _col('cartella_documenti', 'Cartella dei documenti')]},
}; // fmt: skip

const _copertura = {
  'tipo': 'ape', 'soglia_mq': 250,
  'stati': {'valido': 'valido', 'scaduto': 'scaduto', 'mancante': 'mancante', 'da_verificare': 'da verificare'},
  'conteggi': {'scaduto': 1, 'mancante': 1, 'da_verificare': 1},
  'sedi': [
    {'sede_id': 7, 'codice': '1ABC', 'denominazione': 'Edificio A', 'superficie_mq': 1000.5, 'obbligo': 'si',
     'stato': 'scaduto', 'data_redazione': '2014-01-17', 'data_scadenza': '2024-01-17', 'altri_da_aggiornare': 2},
    {'sede_id': 8, 'codice': '1DEF', 'denominazione': 'Edificio B', 'superficie_mq': 300, 'obbligo': 'si', 'stato': 'mancante'},
    {'sede_id': 9, 'codice': '1GHI', 'denominazione': 'Edificio C', 'superficie_mq': null, 'obbligo': 'da_verificare',
     'stato': 'da_verificare'},
  ],
}; // fmt: skip

/// Server finto: descrizione delle tabelle, righe, voci (le officine non sono permesse), copertura.
Future<http.Response> _server(http.Request r) async {
  final p = r.url.path;
  if (p.endsWith('/patrimonio/tabelle')) return _json(_tabelle);
  if (p.endsWith('/energia_officine/voci')) return _json({'detail': 'Permesso negato'}, 403);
  if (p.endsWith('/voci')) return _json({'voci': [{'id': 7, 'etichetta': '1ABC – Edificio A'}]});
  if (p.endsWith('/edifici/copertura')) return _json(_copertura);
  if (p.endsWith('/patrimonio/energia_impianti')) {
    return _json({'righe': [{'id': 1, 'sede_id': 7, 'denominazione': 'FV del tetto', 'officina_id': 3,
        'cartella_documenti': 'impianti/fv'}], 'totale': 1, 'etichette': {'sede_id': {'7': '1ABC – Edificio A'},
        'officina_id': {'3': 'Officina di prova'}}}); // fmt: skip
  }
  if (p.endsWith('/patrimonio/energia_ape')) return _json({'righe': <Object>[], 'totale': 0, 'etichette': <String, Object>{}});
  return _json(<String, Object>{});
}

Future<List<String>> _apri(WidgetTester tester, Widget pagina, {Future<http.Response> Function(http.Request)? server}) async {
  tester.view.physicalSize = const Size(1700, 1000);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final richieste = <String>[];
  await tester.pumpWidget(MultiProvider(
    providers: [
      Provider<ApiClient>.value(value: ApiClient('http://prova', client: MockClient((r) {
        richieste.add('${r.method} ${r.url.path}${r.url.hasQuery ? '?${Uri.decodeQueryComponent(r.url.query)}' : ''}');
        return (server ?? _server)(r);
      }))),
      ChangeNotifierProvider(create: (_) => NavigatorePatrimonio()),
    ],
    child: MaterialApp(home: Scaffold(body: pagina)),
  ));
  await tester.pumpAndSettle();
  return richieste;
}

void main() {
  testWidgets('Interventi: riepilogo per anno e per sede, clic sulla sede apre i suoi interventi', (tester) async {
    Map<String, Object?> s(int n, num t, num e, num tep, num euro) =>
        {'numero': n, 'termico_kwh': t, 'elettrico_kwh': e, 'tep': tep, 'euro': euro, 'idrico_mc': 0};
    final richieste = await _apri(tester, const InterventiPagina(), server: (r) async {
      if (r.url.path.endsWith('/edifici/interventi')) {
        return _json({'totale': s(3, -500, 12000.4, 2.2, 1500), 'da_realizzare': 1, 'fattori': {'termico': 0.086, 'elettrico': 0.187},
            'anni': [{'anno': 2021, ...s(3, -500, 12000.4, 2.2, 1500)}],
            'sedi': [{'sede_id': 7, 'sede': '1ABC – Edificio A', ...s(3, -500, 12000.4, 2.2, 1500)}]}); // fmt: skip
      }
      if (r.url.path.endsWith('/patrimonio/energia_interventi')) {
        return _json({'righe': <Object>[], 'totale': 0, 'etichette': <String, Object>{}});
      }
      return _server(r);
    });
    expect(find.byKey(const ValueKey('importa-energia')), findsOneWidget);
    await tester.tap(find.text('Riepilogo'));
    await tester.pumpAndSettle();
    expect(find.textContaining('3 interventi realizzati: -500 kWh termici, 12.000 kWh elettrici'), findsOneWidget);
    expect(find.textContaining('Fuori dal conto 1 intervento in corso'), findsOneWidget);
    await tester.tap(find.text('1ABC – Edificio A'));
    await tester.pumpAndSettle();
    expect(richieste.where((r) => r.contains('energia_interventi') && r.contains('sede_id')), isNotEmpty);
  });

  testWidgets('Copertura delle sedi: situazione, filtri e apertura dei documenti della sede', (tester) async {
    final richieste = await _apri(tester, const ApePagina());
    await tester.tap(find.text('Copertura delle sedi'));
    await tester.pumpAndSettle();
    expect(richieste, contains('GET /api/v1/energia/edifici/copertura?tipo=ape'));
    expect(find.textContaining('3 sedi e padiglioni autonomi · obbligo da 250 m²'), findsOneWidget);
    expect(find.textContaining('1000,50 m² · obbligo · redazione 17/01/2014 · scadenza 17/01/2024 · altri 2'), findsOneWidget);
    expect(find.textContaining('superficie non indicata · obbligo da verificare'), findsOneWidget);
    // filtro sull'obbligo
    await tester.tap(find.byKey(const ValueKey('filtro-obbligo')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Superficie mancante').last);
    await tester.pumpAndSettle();
    expect(find.text('1GHI – Edificio C'), findsOneWidget);
    expect(find.text('1ABC – Edificio A'), findsNothing);
    await tester.tap(find.byKey(const ValueKey('filtro-obbligo')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Tutte').last);
    await tester.pumpAndSettle();
    // filtro sulla situazione, con quante sono
    await tester.tap(find.byKey(const ValueKey('filtro-stato')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('scaduto (1)').last);
    await tester.pumpAndSettle();
    expect(find.text('1DEF – Edificio B'), findsNothing);
    // clic sulla sede: gli APE di quella sede
    await tester.tap(find.text('1ABC – Edificio A'));
    await tester.pumpAndSettle();
    expect(richieste.where((r) => r.contains('/patrimonio/energia_ape?') && r.contains('f.sede_id=7')), isNotEmpty);
  });

  testWidgets('Copertura delle diagnosi: chiede le diagnosi', (tester) async {
    final richieste = await _apri(tester, const CoperturaSedi(tipo: 'diagnosi'));
    expect(richieste, ['GET /api/v1/energia/edifici/copertura?tipo=diagnosi']);
  });

  testWidgets('Autoproduzione: elenco anche senza il permesso sulle officine; sottoscheda Mappa', (tester) async {
    await _apri(tester, const AutoproduzionePagina());
    expect(find.text('FV del tetto'), findsOneWidget);
    expect(find.text('Officina di prova'), findsOneWidget); // il nome arriva con la riga
    expect(find.byKey(const ValueKey('importa-energia')), findsOneWidget);
    await tester.tap(find.text('Mappa'));
    await tester.pumpAndSettle();
    expect(find.byType(MappaImpiantiPagina), findsOneWidget);
    await tester.tap(find.text('Impianti'));
    await tester.pumpAndSettle();
    expect(find.byType(PaginaTabella), findsOneWidget);
  });

  testWidgets('Con «Mostra» l\'importazione è disattivata', (tester) async {
    await _apri(tester, const PermessoScheda(soloConsultazione: true, child: AutoproduzionePagina()));
    await tester.tap(find.byKey(const ValueKey('importa-energia')), warnIfMissed: false);
    await tester.pumpAndSettle();
    expect(find.byType(FinestraImporta), findsNothing);
    expect(find.byTooltip(suggerimentoSoloConsultazione), findsWidgets);
  });

  testWidgets('Importa da Excel o CSV: anteprima, abbinamento della sede e conferma', (tester) async {
    var chiamate = 0;
    var importato = false;
    late String ultimo;
    await _apri(
      tester,
      ImportaEnergia(
        suImportato: () => importato = true,
        scegli: () async => FileScelto('elenco.xlsx', Uint8List.fromList([1, 2])),
      ),
      server: (r) async {
        if (!r.url.path.endsWith('/energia/importa')) return _server(r);
        chiamate++;
        ultimo = latin1.decode(r.bodyBytes);
        final conferma = ultimo.contains(RegExp(r'name="conferma"\r\n\r\n1'));
        return _json({
          'importatori': [{'codice': 'ape', 'nome': 'Elenco degli APE'}],
          'conteggi': {'nuove': conferma ? 1 : 0, 'aggiornate': 0, 'invariate': 0, 'senza_sede': conferma ? 0 : 1, 'errori': 0},
          'righe': [{'origine': 'DE riga 2', 'esito': 'nuove', 'avvisi': ['Data illeggibile']}],
          'sedi_mancanti': conferma ? <Object>[] : [{'riferimento': '1VE', 'righe': 1, 'proposte': [{'id': 7, 'etichetta': '1ABC – Edificio A'}]}],
          'applicata': conferma,
        }); // fmt: skip
      },
    );
    await tester.tap(find.byKey(const ValueKey('importa-energia')));
    await tester.pumpAndSettle();
    expect(find.textContaining('1 senza sede'), findsOneWidget);
    expect(find.textContaining('DE riga 2: Data illeggibile'), findsOneWidget);
    expect(tester.widget<FilledButton>(find.byKey(const ValueKey('conferma-importa'))).onPressed, isNull);
    await tester.tap(find.byKey(const ValueKey('abbina-1VE')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('★ 1ABC – Edificio A').last);
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('conferma-importa')));
    await tester.pumpAndSettle();
    expect(chiamate, 2);
    expect(ultimo, contains('{"1VE":7}'));
    expect(find.text('Importazione completata'), findsOneWidget);
    await tester.tap(find.text('Chiudi'));
    await tester.pumpAndSettle();
    expect(importato, isTrue);
  });

  testWidgets('Modelli CSV: elenco delle tabelle importabili', (tester) async {
    await _apri(
      tester,
      const ImportaEnergia(),
      server: (r) async => r.url.path.endsWith('/energia/importa')
          ? _json({
              'importatori': <Object>[],
              'modelli_csv': [{'tabella': 'energia_ape', 'scheda': 'ape', 'nome': 'APE'}],
            })
          : _server(r),
    );
    expect(find.text('Importa da Excel o CSV'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('modelli-csv')));
    await tester.pumpAndSettle();
    expect(find.text('Modello CSV da compilare'), findsOneWidget);
    expect(find.text('APE'), findsOneWidget);
  });

  testWidgets('Importa: ambito degli impianti senza sede e «Riempi solo i campi vuoti»', (tester) async {
    final corpi = <String>[];
    String campo(String corpo, String nome) => RegExp('name="$nome"\r\n\r\n([^\r]*)').firstMatch(corpo)![1]!;
    await _apri(
      tester,
      ImportaEnergia(scegli: () async => FileScelto('impianti.xlsx', Uint8List.fromList([1]))),
      server: (r) async {
        if (!r.url.path.endsWith('/energia/importa')) return _server(r);
        corpi.add(latin1.decode(r.bodyBytes));
        final applicata = campo(corpi.last, 'conferma') == '1';
        return _json({
          'importatori': [{'codice': 'impianti_progetti', 'nome': 'Impianti in progetto'}],
          'conteggi': {'nuove': 1, 'aggiornate': 0, 'invariate': 0, 'senza_sede': 1, 'errori': 0, 'da_associare': 1, 'campi_tenuti': 2},
          'righe': <Object>[], 'applicata': applicata,
          'ambiti': [{'numero': 1, 'nome': 'Nord'}, {'numero': 2, 'nome': 'Sud'}],
          'sedi_mancanti': [
            {'riferimento': 'PAESE', 'righe': 1, 'proposte': <Object>[], 'ambito': {'numero': 1, 'nome': 'Nord'}, 'ambiti_ammessi': true},
            {'riferimento': 'IGNOTO', 'righe': 1, 'proposte': <Object>[], 'ambito': null, 'ambiti_ammessi': true},
          ],
        }); // fmt: skip
      },
    );
    await tester.tap(find.byKey(const ValueKey('importa-energia')));
    await tester.pumpAndSettle();
    expect(find.textContaining('1 impianti andranno sulla sede del loro ambito'), findsOneWidget);
    expect(find.text('Ambito Nord, da associare'), findsOneWidget);
    expect(campo(corpi.last, 'solo_vuoti'), '0');
    await tester.tap(find.byKey(const ValueKey('solo-vuoti'))); // rifà l'anteprima
    await tester.pumpAndSettle();
    expect([corpi.length, campo(corpi.last, 'solo_vuoti'), campo(corpi.last, 'conferma')], [2, '1', '0']);
    expect(find.textContaining('2 valori già presenti in AURA'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('abbina-IGNOTO')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Ambito Sud (da associare)').last);
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('conferma-importa')));
    await tester.pumpAndSettle();
    expect([campo(corpi.last, 'conferma'), campo(corpi.last, 'ambiti'), campo(corpi.last, 'abbinamenti')], ['1', '{"IGNOTO":2}', '{}']);
  });

  testWidgets('Da associare: impianti per ambito, sede proposta, associazione', (tester) async {
    tester.view.physicalSize = const Size(1700, 1000);
    var resta = true;
    Object? inviato;
    Future<http.Response> server(http.Request r) async {
      if (r.url.path.endsWith('/impianti/associa')) {
        inviato = jsonDecode(r.body);
        resta = false;
        return _json({'id': 5, 'sede_id': 7, 'ricordato': true});
      }
      if (r.url.path.endsWith('/impianti/da_associare')) {
        return _json({
          'totale': resta ? 1 : 0, 'modificabile': true,
          'ambiti': [
            if (resta)
              {'numero': 2, 'nome': 'Sud', 'impianti': [
                {'id': 5, 'denominazione': 'Casa nuova', 'tipo': 'Fotovoltaico', 'stato': 'progetto', 'ubicazione': 'PAESE',
                 'potenza_kw': 55.2, 'luogo_nel_file': 'PAESE', 'proposte': [{'id': 7, 'etichetta': '1ABC – Edificio A'}]},
              ]},
          ],
        }); // fmt: skip
      }
      return _server(r);
    }

    await _apri(tester, const AutoproduzionePagina(), server: server);
    expect(find.text('Da associare (1)'), findsWidgets);
    await tester.tap(find.text('Da associare (1)').first);
    await tester.pumpAndSettle();
    expect(find.byType(ImpiantiDaAssociare), findsOneWidget);
    expect(find.text('Ambito 2 – Sud (1)'), findsOneWidget);
    expect(find.text('Fotovoltaico · 55,20 kW · progetto · PAESE'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('associa-5')));
    await tester.pumpAndSettle();
    expect(inviato, {'id': 5, 'sede_id': 7});
    expect(find.text('Nessun impianto da associare.'), findsOneWidget);
    expect(find.text('Da associare'), findsWidgets);
    expect(find.textContaining('«PAESE» si ricorda'), findsOneWidget);
  });

  testWidgets('Scheda della sede: sezioni con lo stato e il pulsante della scheda', (tester) async {
    String? aperta;
    await _apri(tester, SchedaSedeEnergia(sedeId: 7, suApri: (s) => aperta = s), server: (r) async => _json({
          'sede': {'id': 7, 'codice': '1ABC', 'denominazione': 'Edificio A', 'superficie_mq': 1000.5, 'superficie_tipo': 'interna'},
          'sezioni': [
            {'titolo': 'Autoproduzione', 'scheda': 'autoproduzione', 'stato': 'attenzione', 'messaggio': 'senza officina: 1',
             'campi': [{'etichetta': 'In esercizio', 'valore': '1 impianti'}], 'colonne': ['Impianto'], 'righe': [['FV del tetto']]},
          ],
        })); // fmt: skip
    expect(find.textContaining('superficie interna 1000,5 m²'), findsOneWidget);
    expect(find.text('senza officina: 1'), findsOneWidget);
    expect(find.text('FV del tetto'), findsOneWidget);
    await tester.tap(find.text('Apri Autoproduzione'));
    expect(aperta, 'autoproduzione');
  });
}
