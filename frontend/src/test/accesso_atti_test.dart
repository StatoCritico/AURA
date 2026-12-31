import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/atti/accesso_atti.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

http.Response _json(Object? corpo) => http.Response.bytes(utf8.encode(jsonEncode(corpo)), 200, headers: {'content-type': 'application/json'});

final _richiesta = {
  'id': 7, 'numero': 3, 'anno': 2026, 'tipo': 'civico_generalizzato', 'tipo_nome': 'Civico generalizzato (D.Lgs. 33/2013, art. 5 c. 2)', 'richiedente': 'Giulia Prova',
  'data': '2026-05-04', 'contratto_id': 901, 'contratto': '26L99 – Tetto', 'oggetto': 'Offerta tecnica', 'stato': 'In istruttoria', 'scadenza': '2026-06-03', 'giorni': 14,
  'sospeso': false, 'provvisorio': false, 'note_termini': ['Trenta giorni'],
}; // fmt: skip

final _scheda = {
  'richiesta': _richiesta,
  'controinteressati': <Object>[],
  'proposti': [{'nome': 'Alfa Prova srl', 'contatti': null, 'perche': 'affidatario'}],
  'documenti': [
    {'id': 4, 'nome': 'offerta.pdf', 'formato': 'pdf', 'decisione': 'integrale', 'impedimento': null},
    {'id': 5, 'nome': 'conti.xlsx', 'formato': 'xlsx', 'decisione': 'integrale', 'impedimento': 'Foglio di calcolo'},
    {'id': 6, 'nome': 'Documento non visibile con i tuoi permessi', 'nascosto': true},
  ],
  'lettere': [{'id': 1, 'tipo': 'diniego', 'titolo': 'Diniego motivato', 'testo': 'Motivi: Da verificare: norma'}],
  'tipi_lettera': {'diniego': 'Diniego motivato'},
};

Map<String, Object?> _oscuramento({Object? copri, bool cercata = true}) => {
      'id': 4, 'nome': 'offerta.pdf', 'copia_il': null,
      'pagine': [{'pagina': 1, 'senza_testo': false, 'immagini': false, 'cercata': cercata}, {'pagina': 2, 'senza_testo': true, 'immagini': true, 'cercata': cercata, 'avviso': cercata ? 'Pagina senza testo' : null}],
      'dati': [if (cercata) {'id': '1-3-14', 'pagina': 1, 'contesto': 'Il signor [Mario Rossi] abita qui', 'categoria': 'NOME', 'motivo': 'persona', 'copri': copri}],
      'intere': <int>[], 'escluse': <int>[], 'viste': <int>[],
    }; // fmt: skip

void main() {
  testWidgets('registro, scheda e oscuramento confermato voce per voce', (tester) async {
    tester.view.physicalSize = const Size(1600, 1800);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final richieste = <String>[];
    await tester.pumpWidget(Provider<ApiClient>.value(
      value: ApiClient('http://prova', client: MockClient((r) async {
        final p = r.url.path;
        richieste.add('${r.method} $p ${r.body}'.trim());
        if (p.endsWith('/accesso-atti')) return _json({'richieste': [_richiesta], 'tipi': <String, String>{}, 'stati': <String>[], 'esiti': <String>[]});
        if (p.endsWith('/copia')) return _json({'pagine': 1, 'coperte': 1});
        if (p.contains('/oscuramento/pagine/')) return _json(_oscuramento());
        if (p.endsWith('/oscuramento')) return _json(_oscuramento(copri: r.method == 'PUT' ? true : null, cercata: r.method == 'PUT'));
        return _json(_scheda);
      })),
      child: const MaterialApp(home: Scaffold(body: AccessoAttiPagina())),
    ));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Giulia Prova'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Rispondere entro il 03/06/2026 (14 giorni)'), findsOneWidget);
    expect(find.text('Punti da verificare: 1'), findsOneWidget);
    await tester.tap(find.text('Conferma'));
    await tester.pumpAndSettle();
    expect(richieste.last, contains('Alfa Prova srl'));
    expect(tester.widget<IconButton>(find.ancestor(of: find.byTooltip('Foglio di calcolo'), matching: find.byType(IconButton)).first).onPressed, isNull);

    await tester.tap(find.byTooltip('Oscura'));
    await tester.pumpAndSettle();
    await tester.tap(find.textContaining('Cerca i dati'));
    await tester.pumpAndSettle();
    expect(richieste.where((r) => r.contains('/oscuramento/pagine/')), hasLength(2));
    expect(find.text('Da decidere: 1'), findsOneWidget);
    await tester.tap(find.text('Copri'));
    await tester.pumpAndSettle();
    expect(richieste.last, 'PUT /api/v1/accesso-atti/documenti/4/oscuramento {"dati":{"1-3-14":true}}');
    await tester.tap(find.text('Lasciala fuori').last);
    await tester.pumpAndSettle();
    expect(richieste.last, contains('"escluse":[2]'));
    await tester.tap(find.text('Produci la copia'));
    await tester.pumpAndSettle();
    expect(richieste.where((r) => r.startsWith('POST') && r.contains('/copia')), hasLength(1));
  });

  testWidgets('sul telefono si apre e si registra una richiesta', (tester) async {
    tester.view.physicalSize = const Size(390, 800);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final corpi = <Map<String, dynamic>>[];
    await tester.pumpWidget(Provider<ApiClient>.value(
      value: ApiClient('http://prova', client: MockClient((r) async {
        if (r.method == 'POST') corpi.add(jsonDecode(r.body) as Map<String, dynamic>);
        return _json(r.method == 'GET' && r.url.path.endsWith('/accesso-atti') ? {'richieste': <Object>[]} : _scheda);
      })),
      child: const MaterialApp(home: Scaffold(body: AccessoAttiPagina())),
    ));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Nuova richiesta'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const ValueKey('casella-richiedente')), 'Giulia Prova');
    await tester.enterText(find.byKey(const ValueKey('casella-oggetto')), 'Offerta');
    await tester.tap(find.text('Salva'));
    await tester.pumpAndSettle();
    expect(corpi.single, containsPair('richiedente', 'Giulia Prova'));
    expect(find.text('Richiesta 3/2026'), findsOneWidget);
  });
}
