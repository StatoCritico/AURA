import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/affitti/rapporto.dart';
import 'package:atti_pa/ui/contabilita/incentivi.dart';
import 'package:atti_pa/ui/patrimonio/pagina_tabella.dart';
import 'package:atti_pa/ui/programmazione/finanziamenti.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

http.Response _json(Object? corpo) => http.Response.bytes(utf8.encode(jsonEncode(corpo)), 200, headers: {'content-type': 'application/json'});

Map<String, Object?> _rapporto(List<(String, String, String)> colonne, List<Map<String, Object?>> righe) => {
      'messaggio': '${righe.length} righe',
      'colonne': [for (final c in colonne) {'campo': c.$1, 'etichetta': c.$2, 'tipo': c.$3}],
      'righe': righe,
    };

const _tabelle = [
  'finanziamenti', 'finanziamenti_riparto', 'finanziamenti_scadenze', 'finanziamenti_documenti', 'incentivi_regolamenti', 'incentivi_aliquote', 'incentivi_funzioni',
  'incentivi_riduzioni', 'incentivi_fondi', 'incentivi_persone', 'incentivi_limiti', 'incentivi_incarichi', 'incentivi_liquidazioni',
]; // fmt: skip

final _colonne = {
  'colonne': [
    {'campo': 'id', 'etichetta': 'ID', 'tipo': 'intero', 'sola_lettura': true},
    {'campo': 'nome', 'etichetta': 'Nome', 'tipo': 'testo', 'sola_lettura': false},
  ],
};

Future<http.Response> _server(http.Request r) async {
  final p = r.url.path;
  if (p.endsWith('/patrimonio/tabelle')) return _json({for (final t in _tabelle) t: _colonne});
  if (p.endsWith('/voci')) return _json({'voci': [{'id': 7, 'etichetta': 'Fondo A'}]});
  if (r.method == 'POST') return _json({'attestate': 1, 'fatture': 1});
  if (p.endsWith('/finanziamenti/quadro')) {
    return _json(_rapporto([('finanziamento', 'Finanziamento', 'testo'), ('assegnato', 'Assegnato', 'euro')], [
      {'id': 7, 'tabella': 'finanziamenti', 'finanziamento': 'Fondo A', 'assegnato': 1200000.5},
    ]));
  }
  if (p.endsWith('/finanziamenti/fatture')) {
    return _json(_rapporto([('numero', 'Fattura', 'testo'), ('fonte', 'Fonte', 'testo')], [
      {'fattura_id': 'f1', 'contratto_id': 1, 'numero': '12', 'fonte': 'da scegliere', 'possibili': [{'id': 7, 'nome': 'Fondo A'}, {'id': 8, 'nome': 'Fondo B'}]},
      {'fattura_id': 'f2', 'contratto_id': 2, 'numero': '13', 'fonte': 'Fondo A', 'possibili': [{'id': 7, 'nome': 'Fondo A'}]},
    ]));
  }
  if (p.endsWith('/incentivi/attivita')) {
    return _json(_rapporto([('persona', 'Persona', 'testo'), ('stato', 'Stato', 'testo')], [
      {'id': 3, 'persona': 'Anna Esempio', 'contratto': '26L01', 'funzione': 'Direzione dei lavori', 'quota': 960, 'stato': 'da attestare', 'svolta_al': '2026-11-30'},
      {'id': 4, 'persona': 'Ugo Esempio', 'contratto': '26L01', 'funzione': 'Collaudo statico', 'quota': 40, 'stato': 'attestata', 'svolta_al': '2026-11-30'},
    ]));
  }
  if (p.contains('/api/v1/finanziamenti/') || p.contains('/api/v1/incentivi/')) return _json(_rapporto([('nome', 'Nome', 'testo')], [{'id': 1, 'nome': p}]));
  return _json({'righe': <Object>[], 'totale': 0, 'etichette': <String, Object>{}});
}

Future<List<String>> _apri(WidgetTester tester, Widget pagina, {Size misura = const Size(2600, 1000)}) async {
  tester.view.physicalSize = misura;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final richieste = <String>[];
  await tester.pumpWidget(Provider<ApiClient>.value(
    value: ApiClient('http://prova', client: MockClient((r) {
      richieste.add('${r.method} ${r.url.path} ${r.body}'.trim());
      return _server(r);
    })),
    child: MaterialApp(home: Scaffold(body: pagina)),
  ));
  await tester.pumpAndSettle();
  return richieste;
}

Future<void> _scheda(WidgetTester tester, String nome) async {
  await tester.tap(find.widgetWithText(Tab, nome).first);
  await tester.pumpAndSettle();
}

int _contenuti() => find.byType(PaginaTabella).evaluate().length + find.byType(Rapporto).evaluate().length;

void main() {
  testWidgets('Finanziamenti: ogni scheda si apre e la fonte si sceglie solo dove ce n\'è più di una', (tester) async {
    final richieste = await _apri(tester, const FinanziamentiPagina());
    expect(find.text('1.200.000,50 €'), findsOneWidget);
    for (final s in ['Avvisi', 'Fonti', 'Quote', 'Contratti', 'Scadenze', 'Documenti', 'Rendicontazione', 'Fatture']) {
      await _scheda(tester, s);
      expect(_contenuti(), 1, reason: s);
      expect(tester.takeException(), isNull, reason: s);
    }
    await tester.tap(find.byType(Checkbox).first); // tutte: solo quella con due fonti
    await tester.pumpAndSettle();
    await tester.tap(find.text('Scegli la fonte (1)'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Fondo B'));
    await tester.pumpAndSettle();
    expect(richieste, contains('POST /api/v1/finanziamenti/fatture/fonte {"finanziamento_id":8,"fatture":[["f1",1]]}'));
  });

  testWidgets('Incentivi: ogni scheda si apre; si attesta solo dopo la dichiarazione', (tester) async {
    final richieste = await _apri(tester, const IncentiviPagina());
    for (final (gruppo, sotto) in [
      ('Fondi', ['Contratti senza fondo', 'Dati dei fondi', 'Quadro dei fondi']), ('Liquidazione', ['Prospetti', 'Quote liquidate', 'Da liquidare']),
      ('Persone', ['Elenco', 'Limiti', 'Totale dell\'anno']), ('Regole', ['Regolamenti', 'Aliquote', 'Quote per funzione', 'Riduzioni', 'Controllo']),
      ('Gruppo di lavoro', ['Proposte', 'Incarichi', 'Attività']),
    ]) {
      await _scheda(tester, gruppo);
      for (final s in sotto) {
        await _scheda(tester, s);
        expect(_contenuti(), 1, reason: '$gruppo $s');
        expect(tester.takeException(), isNull, reason: '$gruppo $s');
      }
    }
    final attesta = find.byKey(const ValueKey('azione-rapporto'));
    await tester.tap(find.byType(Checkbox).at(1)); // la prima riga, da attestare
    await tester.pumpAndSettle();
    expect(tester.widget<OutlinedButton>(find.byKey(const ValueKey('azione-Annulla attestazione'))).onPressed, isNull);
    await tester.tap(attesta);
    await tester.pumpAndSettle();
    final conferma = find.widgetWithText(FilledButton, 'Attesta');
    expect(tester.widget<FilledButton>(conferma).onPressed, isNull);
    await tester.tap(find.byKey(const ValueKey('dichiaro')));
    await tester.pumpAndSettle();
    await tester.tap(conferma);
    await tester.pumpAndSettle();
    final inviata = richieste.singleWhere((r) => r.startsWith('POST'));
    expect(inviata, contains('/incentivi/attivita/attesta {"incarichi":[3],"svolta":100'));
    expect(inviata, contains('"svolta_al":"2026-11-30","dichiara_svolta":true'));
  });

  testWidgets('si usano anche sul telefono', (tester) async {
    for (final p in [const FinanziamentiPagina(), const IncentiviPagina()]) {
      await _apri(tester, p, misura: const Size(390, 760));
      expect(tester.takeException(), isNull);
    }
  });
}
