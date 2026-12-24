import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/affitti/affitti_page.dart';
import 'package:atti_pa/ui/affitti/documenti.dart';
import 'package:atti_pa/ui/affitti/rapporto.dart';
import 'package:atti_pa/ui/comuni.dart';
import 'package:atti_pa/ui/patrimonio/pagina_tabella.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

http.Response _json(Object? corpo) =>
    http.Response.bytes(utf8.encode(jsonEncode(corpo)), 200, headers: {'content-type': 'application/json'});

Map<String, Object?> _col(String campo, String etichetta, [String tipo = 'testo']) => {'campo': campo, 'etichetta': etichetta, 'tipo': tipo};

final _colonne = {
  'colonne': [
    {'campo': 'id', 'etichetta': 'ID', 'tipo': 'intero', 'sola_lettura': true},
    {'campo': 'controparte', 'etichetta': 'Controparte', 'tipo': 'testo', 'sola_lettura': false},
  ],
};

Future<http.Response> _server(http.Request r) async {
  final p = r.url.path;
  if (p.endsWith('/patrimonio/tabelle')) {
    return _json({for (final t in ['attive', 'passive', 'incassi', 'pagamenti', 'condomini', 'spese', 'stime', 'costi', 'aste', 'offerte', 'indici', 'tassi']) 'affitti_$t': _colonne});
  }
  if (p.endsWith('/voci')) return _json({'voci': <Object>[]});
  if (p.endsWith('/affitti/quadro')) {
    return _json({'voci': [{'scheda': 'attive', 'titolo': 'Canoni attivi all\'anno', 'valore': 12360.5, 'nota': '1 contratti', 'tipo': 'euro'}]});
  }
  if (p.endsWith('/affitti/scadenze')) {
    return _json({'messaggio': '1 passata, 0 entro 180 giorni.', 'colonne': [_col('data', 'Data', 'data'), _col('giorni', 'Giorni', 'numero'), _col('soggetto', 'Riguarda')],
      'righe': [{'data': '2026-12-01', 'giorni': -22, 'soggetto': 'Bar Prova', 'scheda': 'passive', 'tabella': 'affitti_pagamenti', 'id': 5}]});
  }
  if (p.endsWith('/affitti/documenti')) {
    if (r.method == 'POST') return _json({'id': 'b1', 'precompilati': 12});
    return _json({
      'modelli': [
        {'codice': 'AFFITTI_SOLLECITO', 'titolo': 'Sollecito e messa in mora', 'descrizione': 'Rate non pagate.', 'tabelle': ['affitti_attive'], 'installato': true},
        {'codice': 'AFFITTI_AVVISO_ASTA', 'titolo': 'Avviso d\'asta', 'descrizione': null, 'tabelle': ['affitti_aste'], 'installato': false},
      ],
      'intestazione': {'scelta': null, 'usata': 'S.S.D. Esempio', 'predefinita': 'S.S.D. Esempio', 'mancano': ['PEC']},
      'strutture': [{'id': 's1', 'nome': 'S.S.D. Esempio'}, {'id': 's2', 'nome': 'U.O. Altra'}],
    });
  }
  if (p.endsWith('/documenti/intestazione')) return _json({'scelta': 's2'});
  if (p.endsWith('/indici/istat')) {
    return _json({'in_corso': r.method == 'POST', 'ultimo': '2027-01-17T08:00:00', 'esito': 'OK', 'messaggio': 'Aggiunti: 12/2026.', 'manca': null});
  }
  if (r.method == 'POST' && p.endsWith('/istat')) return _json({'aggiornati': 1, 'rate': 3});
  if (p.endsWith('/istat')) {
    return _json({'messaggio': '2 contratti', 'colonne': [_col('contratto', 'Contratto'), _col('canone_dopo', 'Nuovo canone', 'euro')], 'righe': [
      {'id': 4, 'contratto': 'Bar Prova', 'canone_dopo': 12360, 'stato': 'da_applicare'},
      {'id': 6, 'contratto': 'Edicola', 'canone_dopo': null, 'stato': 'manca_indice'},
    ]});
  }
  if (r.method == 'POST' && p.endsWith('/rate')) return _json({'create': 1});
  if (p.contains('/api/v1/affitti/')) {
    return _json({'messaggio': '1 riga', 'colonne': [_col('contratto', 'Contratto')], 'righe': [{'id': 4, 'contratto': 'Riga di ${p.split('/').last}'}]});
  }
  if (RegExp(r'/affitti_\w+/\d+$').hasMatch(p)) {
    return _json({'riga': {'id': 5, 'controparte': 'Riga cinque'}, 'etichetta': 'Riga cinque', 'etichette': <String, Object>{}, 'collegati': <String, Object>{}});
  }
  return _json({'righe': <Object>[], 'totale': 0, 'etichette': <String, Object>{}});
}

Future<List<String>> _apri(WidgetTester tester, {Size misura = const Size(4200, 1000)}) async {
  tester.view.physicalSize = misura;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final richieste = <String>[];
  await tester.pumpWidget(Provider<ApiClient>.value(
    value: ApiClient('http://prova', client: MockClient((r) {
      richieste.add('${r.method} ${r.url.path}${r.url.hasQuery ? '?${r.url.query}' : ''} ${r.body}'.trim());
      return _server(r);
    })),
    child: const MaterialApp(home: Scaffold(body: AffittiPage())),
  ));
  await tester.pumpAndSettle();
  return richieste;
}

Future<void> _scheda(WidgetTester tester, String nome) async {
  await tester.tap(find.widgetWithText(Tab, nome).first);
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('tutte le schede e le sottoschede si aprono', (tester) async {
    await _apri(tester);
    expect([for (final s in tester.widgetList<Scheda>(find.byType(Scheda))) s.testo], [for (final v in AffittiPage.voci) v.$2]);
    expect(find.text('12.360,50 €'), findsOneWidget);
    for (final (voce, sotto) in [
      ('Locazioni attive', ['Incassi', 'Crea rate', 'Arretrati', 'ISTAT']), ('Locazioni passive', ['Pagamenti', 'Crea rate', 'Arretrati', 'ISTAT']),
      ('Spese condominiali', ['Spese', 'Da recuperare']), ('Immobili da reddito', ['Stime', 'Costi']), ('Aste', ['Offerte', 'Controllo']),
      ('Scadenze', <String>[]), ('Indagini', <String>[]), ('Indici', ['Interesse legale', 'Indice FOI']),
    ]) {
      await _scheda(tester, voce);
      for (final s in sotto) {
        await _scheda(tester, s);
        expect(find.byType(PaginaTabella).evaluate().length + find.byType(Rapporto).evaluate().length, 1, reason: '$voce $s');
      }
      expect(tester.takeException(), isNull, reason: voce);
    }
  });

  testWidgets('ISTAT: si scelgono solo i contratti con l\'indice; alla conferma si applica', (tester) async {
    final richieste = await _apri(tester);
    await _scheda(tester, 'Locazioni attive');
    await _scheda(tester, 'ISTAT');
    final applica = find.byKey(const ValueKey('azione-rapporto'));
    expect(tester.widget<FilledButton>(applica).onPressed, isNull);
    await tester.tap(find.byType(Checkbox).first); // tutti
    await tester.pumpAndSettle();
    expect(find.text('Applica ai contratti scelti (1)'), findsOneWidget);
    await tester.tap(applica);
    await tester.pumpAndSettle();
    expect(richieste.where((r) => r.startsWith('POST')), isEmpty);
    await tester.tap(find.text('Conferma'));
    await tester.pumpAndSettle();
    expect(richieste, contains('POST /api/v1/affitti/attive/istat {"contratti":[4]}'));
  });

  testWidgets('Crea rate: l\'anno va nella richiesta', (tester) async {
    final richieste = await _apri(tester);
    await _scheda(tester, 'Locazioni passive');
    await _scheda(tester, 'Crea rate');
    await tester.tap(find.byKey(const ValueKey('azione-rapporto')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Conferma'));
    await tester.pumpAndSettle();
    expect(richieste, contains('POST /api/v1/affitti/passive/rate?anno=${DateTime.now().year} {}'));
  });

  testWidgets('Scadenze: il clic apre la riga nella sua sottoscheda', (tester) async {
    final richieste = await _apri(tester);
    await _scheda(tester, 'Scadenze');
    await tester.tap(find.text('Bar Prova'));
    await tester.pumpAndSettle();
    expect(tester.widget<PaginaTabella>(find.byType(PaginaTabella)).tabella, 'affitti_pagamenti');
    expect(richieste, contains('GET /api/v1/patrimonio/affitti_pagamenti/5'));
  });

  testWidgets('Documenti: intestazione, modelli caricati e creazione', (tester) async {
    final richieste = await _apri(tester);
    await _scheda(tester, 'Documenti');
    expect(find.textContaining('Da completare in Amministrazione'), findsOneWidget);
    expect(find.textContaining('Modelli non ancora caricati: 1'), findsOneWidget);
    expect(tester.widget<IconButton>(find.byKey(const ValueKey('nuovo-AFFITTI_AVVISO_ASTA'))).onPressed, isNull);
    await tester.tap(find.text('Predefinita: S.S.D. Esempio'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('U.O. Altra').last);
    await tester.pumpAndSettle();
    expect(richieste, contains('PUT /api/v1/affitti/documenti/intestazione {"struttura_id":"s2"}'));
    await tester.tap(find.byKey(const ValueKey('nuovo-AFFITTI_SOLLECITO')));
    await tester.pump();
    await tester.pump();
    expect(richieste, contains('POST /api/v1/affitti/documenti {"modello":"AFFITTI_SOLLECITO"}'));
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('Crea documento dalla scheda di una riga', (tester) async {
    final richieste = <String>[];
    await tester.pumpWidget(Provider<ApiClient>.value(
      value: ApiClient('http://prova', client: MockClient((r) {
        richieste.add('${r.method} ${r.url.path} ${r.body}'.trim());
        return _server(r);
      })),
      child: const MaterialApp(home: Scaffold(body: PulsanteDocumento(tabella: 'affitti_attive', riga: {'id': 4}))),
    ));
    await tester.tap(find.text('Crea documento'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Avviso d\'asta'), findsNothing);
    await tester.tap(find.text('Sollecito e messa in mora'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 50));
    expect(richieste, contains('POST /api/v1/affitti/documenti {"modello":"AFFITTI_SOLLECITO","tabella":"affitti_attive","id":4}'));
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('Indici: stato e aggiornamento dall\'ISTAT', (tester) async {
    final richieste = await _apri(tester);
    await _scheda(tester, 'Indici');
    expect(find.textContaining('Aggiunti: 12/2026.'), findsOneWidget);
    expect(find.textContaining('istat_mcp_server'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('aggiorna-foi')));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 50));
    expect(find.textContaining('in corso'), findsOneWidget);
    expect(richieste, contains('POST /api/v1/affitti/indici/istat {}'));
    await tester.pump(const Duration(seconds: 10)); // il controllo successivo lo trova finito
    await tester.pumpAndSettle();
    expect(find.textContaining('Aggiunti: 12/2026.'), findsOneWidget);
  });
}
