import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/affitti/rapporto.dart';
import 'package:atti_pa/ui/contratti/garanzie.dart';
import 'package:atti_pa/ui/patrimonio/pagina_tabella.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

http.Response _json(Object? corpo) => http.Response.bytes(utf8.encode(jsonEncode(corpo)), 200, headers: {'content-type': 'application/json'});

const _esame = {
  'id': 'e1', 'nome': 'polizza.pdf', 'contratto_id': 4, 'contratto': '26L012 – Copertura Prova', 'garanzia_id': null, 'tipo': 'Definitiva', 'stato': 'completato', 'creato_il': '2026-12-31T10:00:00',
  'verde': 1, 'giallo': 0, 'rosso': 1, 'da_controllare': 1,
}; // fmt: skip

Future<http.Response> _server(http.Request r) async {
  final p = r.url.path;
  if (p.endsWith('/patrimonio/tabelle')) {
    return _json({
      'garanzie': {
        'colonne': [
          {'campo': 'id', 'etichetta': 'ID', 'tipo': 'intero', 'sola_lettura': true},
          {'campo': 'garante', 'etichetta': 'Garante', 'tipo': 'testo', 'sola_lettura': false},
        ],
      },
    });
  }
  if (p.endsWith('/voci')) return _json({'voci': <Object>[]});
  if (p.endsWith('/garanzie/controlli')) {
    return _json({
      'messaggio': '1 con gravità alta.',
      'colonne': [{'campo': 'avviso', 'etichetta': 'Avviso', 'tipo': 'testo'}, {'campo': 'mancano', 'etichetta': 'Mancano', 'tipo': 'euro'}],
      'righe': [
        {'id': 7, 'contratto_id': 4, 'contratto': '26L012', 'tipo': 'Definitiva', 'gravita': 'alta', 'avviso': 'Importo insufficiente', 'mancano': 3000, 'codice': 'insufficiente', 'integrabile': true},
      ],
    });
  }
  if (p.endsWith('/garanzie/calcoli')) return _json({'messaggio': '0 garanzie attive.', 'colonne': <Object>[], 'righe': <Object>[]});
  if (p.endsWith('/garanzie/integrazione')) return _json({'titolo': 'Richiesta garanzia 26L012', 'testo': 'Importo da integrare: 3.000,00 €', 'norma': 'art. 53'});
  if (p.endsWith('/documento')) return http.Response('file', 200);
  if (p.endsWith('/registra')) return _json({'garanzia_id': 7, 'nuova': true});
  if (p.endsWith('/garanzie/esami')) return _json({'esami': [_esame]});
  if (p.endsWith('/esami/e1')) {
    return _json({
      ..._esame,
      'proposta': {'tipo': 'Definitiva', 'garante': 'Assicurazioni Prova', 'numero': 'AB1', 'importo_prestato': 12000.0, 'decorrenza': '2026-03-01', 'documento': 'polizza.pdf'},
      'esito': {
        'avvertenze': ['AURA non accerta che la firma sia valida.'],
        'modifiche': ['portare l\'importo garantito ad almeno 15.000,00 €'],
        'dati': {'garante': {'etichetta': 'Garante', 'valore': 'Assicurazioni Prova', 'pagina': 1}},
        'punti': [
          {'codice': 'importo', 'titolo': 'Importo', 'colore': 'rosso', 'esito': 'Mancano 3.000,00 €', 'frase': 'Somma garantita: 12.000,00', 'pagina': 1, 'norma': 'art. 53', 'chiedi': 'x'},
          {'codice': 'escussione', 'titolo': 'Rinuncia alla preventiva escussione', 'colore': 'verde', 'esito': 'Clausola presente', 'frase': 'rinuncia al beneficio', 'pagina': 2, 'norma': ''},
          {'codice': 'firma', 'titolo': 'Firma', 'colore': 'da_controllare', 'esito': 'Nessuna firma digitale nel file', 'frase': null, 'pagina': null, 'norma': ''},
        ],
      },
    });
  }
  return _json({'righe': <Object>[], 'totale': 0, 'etichette': <String, Object>{}, 'riga': {'id': 7, 'garante': 'Assicurazioni Prova'}, 'etichetta': 'Garanzia sette', 'collegati': <String, Object>{}});
}

Future<List<http.Request>> _apri(WidgetTester tester, {Size misura = const Size(1800, 1100)}) async {
  tester.view.physicalSize = misura;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final richieste = <http.Request>[];
  await tester.pumpWidget(Provider<ApiClient>.value(
    value: ApiClient('http://prova', client: MockClient((r) {
      richieste.add(r);
      return _server(r);
    })),
    child: const MaterialApp(home: Scaffold(body: GaranziePagina())),
  ));
  await tester.pumpAndSettle();
  return richieste;
}

Future<void> _tocca(WidgetTester tester, Finder f) async {
  await tester.ensureVisible(f);
  await tester.pumpAndSettle();
  await tester.tap(f);
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('registro, controlli con la bozza della richiesta e calcoli', (tester) async {
    final richieste = await _apri(tester);
    expect(find.byType(PaginaTabella), findsOneWidget);
    await _tocca(tester, find.text('Controlli').first);
    expect(find.byType(Rapporto), findsOneWidget);
    await _tocca(tester, find.text('Importo insufficiente'));
    await _tocca(tester, find.text('Bozza della richiesta all\'impresa'));
    expect(find.textContaining('Importo da integrare'), findsOneWidget);
    await tester.enterText(find.byKey(const ValueKey('testo-bozza')), 'Testo corretto');
    await _tocca(tester, find.text('Scarica in Word'));
    expect(jsonDecode(richieste.last.body), {'titolo': 'Richiesta garanzia 26L012', 'testo': 'Testo corretto', 'formato': 'docx'});
    await _tocca(tester, find.text('Chiudi'));
    await _tocca(tester, find.text('Calcoli').first);
    expect(find.text('Nessuna garanzia attiva nel registro.'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  for (final misura in const [Size(1800, 1100), Size(400, 800)]) {
    testWidgets('esito dell\'esame e aggiunta al registro, larghezza ${misura.width}', (tester) async {
      final richieste = await _apri(tester, misura: misura);
      if (misura.width > 1000) {
        await _tocca(tester, find.text('Esame delle polizze').first);
      } else {
        final c = tester.widget<TabBarView>(find.byType(TabBarView).first).controller!;
        c.index = 3;
        await tester.pumpAndSettle();
      }
      expect(find.byKey(const ValueKey('nuovo-esame')), findsOneWidget);
      await _tocca(tester, find.text('polizza.pdf'));
      expect(find.text('Mancano 3.000,00 €'), findsOneWidget);
      await _tocca(tester, find.text('Pagina 1'));
      expect(find.textContaining('/esami/e1/file#page=1'), findsOneWidget);
      if (misura.width < 1000) await tester.pageBack();
      await tester.pumpAndSettle();
      await _tocca(tester, find.byKey(const ValueKey('registra-esame')));
      expect(find.text('12.000'), findsOneWidget);
      await _tocca(tester, find.byKey(const ValueKey('conferma-registro')));
      final corpo = jsonDecode(richieste.firstWhere((r) => r.url.path.endsWith('/registra')).body) as Map<String, dynamic>;
      expect([corpo['importo_prestato'], corpo['decorrenza'], corpo['tipo'], corpo.containsKey('scadenza')], ['12.000', '01/03/2026', 'Definitiva', false]);
      expect(tester.takeException(), isNull);
    });
  }
}
