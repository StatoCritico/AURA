import 'dart:convert';
import 'dart:io';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/contabilita/collegamento.dart';
import 'package:atti_pa/ui/contabilita/comune.dart';
import 'package:atti_pa/ui/permessi.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// Contabilità → Gestionale contabile: avviso finché mancano i riferimenti, password mandata e mai mostrata, abbinamento proposto,
/// prova, anteprima e registrazione delle sole righe scelte, esiti incerti. Dati da test/dati (vista vera dell'API su un servizio finto).
final _finti = jsonDecode(File('test/dati/contabilita_collegamento.json').readAsStringSync()) as Map<String, dynamic>;

Map<String, dynamic> _vista(String quale, [Map<String, dynamic> altro = const {}]) => {..._finti[quale] as Map<String, dynamic>, ...altro};

Object? _server(http.Request r, Map<String, dynamic> vista) => switch ((r.method, r.url.path.split('/collegamento').last)) {
      ('GET', '') || ('PUT', '') || ('PUT', '/mappatura') => {...vista, 'avviso': null},
      ('GET', '/operazioni') => r.url.queryParameters.containsKey('chiave') ? _finti['campi'] : {'operazioni': _finti['operazioni']},
      ('POST', '/proposta') => (jsonDecode(r.body) as Map).containsKey('operazione') ? _finti['proposta'] : {'probabili': _finti['probabili']},
      ('POST', '/prova') => {
          'esito': 'OK', 'quante': 1, 'avvisi': <String>[], 'messaggio': null, 'richiesta': '<busta>***</busta>', 'risposta': '<ok/>',
          'righe': [{'numero': '1', 'totale': '1220.00'}],
        },
      ('GET', '/sincronizzazioni') => {
          'giri': [{
            'id': 'g', 'origine': 'periodica', 'dal': '2026-10-01', 'al': '2026-12-23', 'esito': 'PARZIALE', 'avviata_il': '2026-12-23T05:00:00',
            'conteggi': {'trovate': {'nuova': 2}, 'registrate': null, 'avvisi': <String>[]}, 'errori': ['D9: file mancante'],
          }],
        },
      ('POST', '/sincronizza') => (jsonDecode(r.body) as Map)['conferma'] == true
          ? {'registrate': 1, 'aggiornate': 0, 'non_salvate': <Object>[]}
          : {
              'conteggi': {'nuova': 1, 'senza_contratto': 1}, 'avvisi': <String>[], 'errori': <String>[], 'righe': [
                for (final (k, e, si) in [('D1', 'nuova', true), ('D3', 'senza_contratto', false)])
                  {
                    'chiave': k, 'impronta': 'i$k', 'esito': e, 'numero': '1', 'data': '2026-11-05', 'fornitore': 'Impresa di prova con un nome piuttosto lungo srl',
                    'totale': '1220.00', 'cig': ['A00000000A'], 'contratti': <String>[], 'messaggio': null, 'applicabile': true, 'consigliata': si,
                  },
              ],
            },
      _ => <String, dynamic>{},
    };

Future<List<(String, dynamic)>> _apri(WidgetTester tester, Map<String, dynamic> vista, {double larghezza = 1280, bool sola = false}) async {
  tester.view.physicalSize = Size(larghezza, 6000);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  PermessoScheda.azzera();
  final richieste = <(String, dynamic)>[];
  await tester.pumpWidget(MultiProvider(
    providers: [
      Provider<ApiClient>.value(
        value: ApiClient('http://prova', client: MockClient((r) async {
          richieste.add(('${r.method} ${r.url.path.split('/collegamento').last}', r.body.isEmpty ? null : jsonDecode(r.body)));
          return http.Response.bytes(utf8.encode(jsonEncode(_server(r, vista))), 200, headers: {'content-type': 'application/json; charset=utf-8'});
        })),
      ),
      ChangeNotifierProvider(create: (_) => ContrattoScelto()),
    ],
    child: MaterialApp(home: Scaffold(body: PermessoScheda(soloConsultazione: sola, child: const CollegamentoContabilePagina()))),
  ));
  await tester.pumpAndSettle();
  return richieste;
}

void main() {
  testWidgets('senza riferimenti lo dice e non offre abbinamenti', (tester) async {
    await _apri(tester, _vista('vuoto'));
    expect(find.text('Web service: riferimenti non ancora disponibili'), findsOneWidget);
    expect(find.text('Abbinamento delle operazioni'), findsNothing);
    await tester.tap(find.byKey(const ValueKey('richiesta-fornitore')));
    await tester.pumpAndSettle();
    expect(find.textContaining('WSDL e schemi XSD'), findsOneWidget);
  });

  testWidgets('la password si manda e non si mostra', (tester) async {
    final richieste = await _apri(tester, _vista('pieno'));
    await tester.enterText(find.byKey(const ValueKey('campo-segreto')), 'segretissima');
    await tester.tap(find.byKey(const ValueKey('salva-collegamento')));
    await tester.pumpAndSettle();
    final (_, corpo) = richieste.firstWhere((r) => r.$1 == 'PUT ');
    expect(corpo['segreto'], 'segretissima');
    expect(corpo['intervallo_ore'], isNull);
    expect(find.text('segretissima'), findsNothing);
  });

  testWidgets('abbinamento proposto, prova e salvataggio', (tester) async {
    final richieste = await _apri(tester, _vista('pieno'));
    await tester.tap(find.text('Elenco delle fatture'));
    await tester.pumpAndSettle();
    expect(find.text('Elemento che si ripete *'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('operazione-elenco_fatture-0-3')));
    await tester.pumpAndSettle();
    expect(find.textContaining('InserisciFattura'), findsNothing); // le operazioni che scrivono non si offrono per leggere
    await tester.tap(find.textContaining('★ ListaFatture').last);
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const ValueKey('prova-elenco_fatture-cig')), 'A00000000A');
    await tester.tap(find.byKey(const ValueKey('prova-elenco_fatture')));
    await tester.pumpAndSettle();
    expect(find.text('Risposta letta: 1 righe'), findsOneWidget);
    expect(richieste.lastWhere((r) => r.$1 == 'POST /prova').$2['parametri'], {'cig': 'A00000000A'});
    await tester.tap(find.byKey(const ValueKey('salva-mappatura')));
    await tester.pumpAndSettle();
    final m = richieste.lastWhere((r) => r.$1 == 'PUT /mappatura').$2['mappatura'];
    expect(m['funzioni']['elenco_fatture']['elenco'], 'Fatture/Fattura');
    expect(tester.takeException(), isNull);
  });

  testWidgets('anteprima, scelta e registrazione', (tester) async {
    final richieste = await _apri(tester, _vista('pieno'));
    await tester.tap(find.byKey(const ValueKey('anteprima')));
    await tester.pumpAndSettle();
    expect(find.text('Registra le 1 scelte'), findsOneWidget); // quella senza contratto non è preselezionata
    await tester.tap(find.byKey(const ValueKey('registra')));
    await tester.pumpAndSettle();
    final (_, corpo) = richieste.lastWhere((r) => r.$1 == 'POST /sincronizza');
    expect(corpo['righe'], {'D1': 'iD1'});
    expect(corpo['conferma'], true);
  });

  for (final larghezza in [360.0, 1280.0]) {
    testWidgets('niente sovrapposizioni a $larghezza', (tester) async {
      await _apri(tester, _vista('pieno'), larghezza: larghezza);
      for (final t in ['Accesso a sessione', 'Elenco delle fatture', 'Esito, valori fissi e pagine']) {
        await tester.ensureVisible(find.text(t).first);
        await tester.tap(find.text(t).first);
        await tester.pumpAndSettle();
      }
      await tester.scrollUntilVisible(find.byKey(const ValueKey('anteprima')), 300, scrollable: find.byType(Scrollable).first);
      await tester.tap(find.byKey(const ValueKey('anteprima')));
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('sola consultazione: nessuna chiamata', (tester) async {
    final richieste = await _apri(tester, _vista('pieno'), sola: true);
    for (final k in ['anteprima', 'prova', 'salva-collegamento', 'leggi-wsdl', 'attivo']) {
      await tester.tap(find.byKey(ValueKey(k)), warnIfMissed: false);
    }
    await tester.pumpAndSettle();
    expect(richieste.where((r) => !r.$1.startsWith('GET')), isEmpty);
  });
}
