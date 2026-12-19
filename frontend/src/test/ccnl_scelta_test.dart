import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/archivi/ccnl_fonte.dart';
import 'package:atti_pa/ui/contratti/ccnl_scelta.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// Campo CCNL degli affidamenti (20/12/2026): valore = codice del CNEL o «NA», dialogo con le proposte di
/// AURA (motivo, CCNL indicato nel preventivo), ricerca, elenco per settore, «Non applicabile»; riquadro
/// «Contratti collettivi (CNEL)» di Archivi → Aggiornamenti con «Aggiorna ora».
void main() {
  final richieste = <String>[];
  final corpi = <String, Object?>{};

  Map<String, dynamic> voce(String codice, String titolo, {String settore = 'Edilizia, legno e arredamento'}) => {
        'codice': codice, 'titolo': titolo, 'settore': settore, 'macrosettore': codice.substring(0, 1),
        'principale': true, 'di_settore': true, 'proponibile': true, 'dipendenti': 445037, 'scaduto': false,
      };

  ApiClient client() => ApiClient('http://prova', client: MockClient((r) async {
        richieste.add('${r.method} ${r.url.path}${r.url.query.isEmpty ? '' : '?${r.url.query}'}');
        if (r.body.isNotEmpty) corpi['${r.method} ${r.url.path}'] = jsonDecode(r.body);
        Object? corpo = const {};
        final p = r.url.path;
        if (p == '/api/v1/ccnl/F012') {
          corpo = voce('F012', 'CCNL edili ed affini');
        } else if (p == '/api/v1/ccnl/suggerisci') {
          corpo = {
            'proposte': [
              {...voce('F015', 'CCNL edilizia artigianato'), 'fonte': 'preventivo', 'motivo': 'Indicato nel preventivo'},
              {...voce('F012', 'CCNL edili ed affini'), 'fonte': 'calcolo', 'motivo': 'Campo di applicazione: ATECO 43'},
            ]
          };
        } else if (p == '/api/v1/ccnl/cerca') {
          corpo = {'contratti': [voce('HV17', 'CCNL vigilanza privata', settore: 'Terziario')]};
        } else if (p == '/api/v1/ccnl/settori') {
          corpo = {
            'settori': [
              {'lettera': 'F', 'nome': 'Edilizia, legno e arredamento', 'vigenti': 3, 'tutti': 5},
            ],
            'attribuzione': 'Fonte: CNEL',
            'versione': 'CNEL 2026-11-30',
          };
        } else if (p == '/api/v1/ccnl/elenco') {
          corpo = {'contratti': [voce('F018', 'CCNL PMI edili')]};
        } else if (p == '/api/v1/ccnl/stato') {
          corpo = {
            'versione': 'CNEL 2026-11-30', 'validi': 1667, 'di_settore': 362, 'collegamenti': 4987, 'giorni': 7,
            'pagina_cnel': 'https://www.cnel.it/archivio-contratti', 'attribuzione': 'Fonte: CNEL',
            'storico': [
              {'fonte': 'cnel', 'stato': 'fatto', 'contratti': 1667, 'aggiunti': 3, 'modificati': 2, 'ritirati': 1,
               'versione': 'CNEL 2026-11-30', 'concluso_il': '2026-12-20T10:00:00'},
            ],
          };
        } else if (p == '/api/v1/ccnl/aggiorna') {
          corpo = {'id': 2, 'stato': 'in_coda', 'messaggio': 'Scaricamento dal CNEL in coda'};
        }
        return http.Response(jsonEncode(corpo), 200, headers: {'content-type': 'application/json; charset=utf-8'});
      }));

  Future<List<String?>> campo(WidgetTester tester, {String? valore, bool conCallback = false}) async {
    tester.view.physicalSize = const Size(1400, 1100);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    richieste.clear();
    corpi.clear();
    final api = client();
    final scelti = <String?>[];
    await tester.pumpWidget(Provider<ApiClient>.value(
      value: api,
      child: MaterialApp(
        home: Scaffold(
          body: StatefulBuilder(
            builder: (c, aggiorna) => CampoCcnl(
              valore: valore,
              natura: 'lavori',
              testoProposte: 'Sostituzione serramenti',
              cpv: const ['45421100-5'],
              suggerimenti: conCallback
                  ? () async => [
                        {...voce('C011', 'CCNL metalmeccanici'), 'fonte': 'calcolo', 'motivo': 'Dalla proposta'},
                      ]
                  : null,
              onChanged: (v) => aggiorna(() {
                scelti.add(v);
                valore = v;
              }),
            ),
          ),
        ),
      ),
    ));
    await tester.pumpAndSettle();
    return scelti;
  }

  testWidgets('mostra codice e titolo e sceglie fra le proposte di AURA', (tester) async {
    final scelti = await campo(tester, valore: 'F012');
    expect(find.text('F012 — CCNL edili ed affini'), findsOneWidget);
    await tester.tap(find.byTooltip('Scegli il CCNL'));
    await tester.pumpAndSettle();
    expect(find.text('Proposte di AURA'), findsOneWidget);
    expect(find.text('Indicato nel preventivo'), findsWidgets);
    expect(find.text('CGIL, CISL, UIL'), findsWidgets);
    expect(find.text('445.037 dipendenti'), findsWidgets);
    final corpo = corpi['POST /api/v1/ccnl/suggerisci'] as Map;
    expect((corpo['testo'], corpo['natura'], (corpo['cpv'] as List).join()), ('Sostituzione serramenti', 'lavori', '45421100-5'));
    await tester.tap(find.text('F015 — CCNL edilizia artigianato'));
    await tester.pumpAndSettle();
    expect(scelti, ['F015']);
    expect(find.text('F015 — CCNL edilizia artigianato'), findsOneWidget);
  });

  testWidgets('la callback della proposta sostituisce l\'endpoint generico', (tester) async {
    final scelti = await campo(tester, conCallback: true);
    expect(find.text('Nessun CCNL scelto'), findsOneWidget);
    await tester.tap(find.byTooltip('Scegli il CCNL'));
    await tester.pumpAndSettle();
    expect(find.text('Dalla proposta'), findsOneWidget);
    expect(richieste.where((r) => r.contains('suggerisci')), isEmpty);
    await tester.tap(find.text('C011 — CCNL metalmeccanici'));
    await tester.pumpAndSettle();
    expect(scelti, ['C011']);
  });

  testWidgets('cerca, per settore, non applicabile e togli', (tester) async {
    final scelti = await campo(tester);
    await tester.tap(find.byTooltip('Scegli il CCNL'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Cerca'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField), 'vigil');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();
    expect(richieste.any((r) => r.startsWith('GET /api/v1/ccnl/cerca?q=vigil&natura=lavori')), isTrue);
    expect(find.text('HV17 — CCNL vigilanza privata'), findsOneWidget);
    await tester.tap(find.text('Per settore'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Edilizia, legno e arredamento'));
    await tester.pumpAndSettle();
    expect(find.text('F018 — CCNL PMI edili'), findsOneWidget);
    expect(find.textContaining('Fonte: CNEL'), findsOneWidget);
    await tester.tap(find.text('Non applicabile'));
    await tester.pumpAndSettle();
    expect(scelti, ['NA']);
    expect(find.text('Non applicabile'), findsOneWidget);
    await tester.tap(find.byTooltip('Togli il CCNL'));
    await tester.pumpAndSettle();
    expect(scelti, ['NA', null]);
  });

  testWidgets('sola lettura: nessun pulsante', (tester) async {
    tester.view.physicalSize = const Size(1200, 800);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(Provider<ApiClient>.value(
      value: client(),
      child: const MaterialApp(home: Scaffold(body: CampoCcnl(valore: 'NA'))),
    ));
    await tester.pumpAndSettle();
    expect(find.text('Non applicabile'), findsOneWidget);
    expect(find.byTooltip('Scegli il CCNL'), findsNothing);
  });

  testWidgets('riquadro di Archivi: stato e «Aggiorna ora»', (tester) async {
    tester.view.physicalSize = const Size(1400, 1100);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    richieste.clear();
    await tester.pumpWidget(Provider<ApiClient>.value(
      value: client(),
      child: const MaterialApp(home: Scaffold(body: SingleChildScrollView(child: RiquadroCcnl()))),
    ));
    await tester.pumpAndSettle();
    expect(find.text('Contratti collettivi (CNEL)'), findsOneWidget);
    expect(find.textContaining('1667 CCNL validi, 362 di settore'), findsOneWidget);
    expect(find.textContaining('ogni 7 giorni'), findsOneWidget);
    expect(find.textContaining('3 aggiunti, 2 modificati, 1 ritirati'), findsOneWidget);
    await tester.tap(find.text('Aggiorna ora'));
    await tester.pumpAndSettle();
    expect(richieste, contains('POST /api/v1/ccnl/aggiorna'));
    expect(find.text('Scaricamento dal CNEL in coda'), findsOneWidget);
  });
}
