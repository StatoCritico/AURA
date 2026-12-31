import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/atti/relazione_domande.dart';
import 'package:atti_pa/ui/atti/relazioni_guidate.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

const _p = '/api/v1/redazione';

Map<String, dynamic> _relazione(String stato, {List<Map<String, dynamic>> sezioni = const [], int daFare = 0, List nuove = const [], Map risposte = const {}}) => {
      'id': 'r1', 'tipo': 'variante', 'tipo_nome': 'Istruttoria', 'titolo': 'Istruttoria 26L01', 'sottotitolo': 'Lavori di prova', 'stato': stato, 'stato_nome': 'Stato $stato',
      'contratto_id': 1, 'sede_id': null, 'oggetto': '26L01', 'fase': '43', 'riservata': false, 'autore': 'prova', 'versione': 1, 'file': null, 'atto_id': null, 'da_rivedere': 2,
      'created_at': '2026-12-31T10:00:00', 'updated_at': '2026-12-31T10:00:00', 'da_fare': daFare, 'fatte': sezioni.where((s) => s['stato'] == 'scritta').length, 'prossima': null,
      'mancanti': ['Manca il quadro economico'], 'ipotesi': [{'domanda': 'Giorni in più?', 'valore': '0'}], 'rilievi': ['Sezione vuota: Tempi'], 'foglio': stato == 'pronta', 'modello': true,
      'domande': [
        {'codice': 'causa', 'testo': 'Che cosa è successo?', 'tipo': 'testo_lungo', 'opzioni': [], 'obbligatoria': true, 'aiuto': '', 'ipotesi': null},
        {'codice': 'importo', 'testo': 'Importo in più', 'tipo': 'numero', 'opzioni': [], 'obbligatoria': false, 'aiuto': 'IVA esclusa', 'ipotesi': null},
        {'codice': 'perizia', 'testo': 'C\'è la perizia?', 'tipo': 'si_no', 'opzioni': [], 'obbligatoria': false, 'aiuto': '', 'ipotesi': 'no'},
      ],
      'domande_nuove': nuove, 'risposte': risposte, 'sezioni': sezioni,
    };

Map<String, dynamic> _sezione(String testo, {List avvisi = const []}) => {
      'id': 'limiti', 'titolo': 'Limiti', 'testo': testo, 'origine': 'modello', 'stato': 'scritta', 'riscrivibile': true, 'da_verificare': ['la perizia'], 'confermati': [], 'tolte': ['Frase inventata.'],
      'avvisi': avvisi,
      'tabelle': [{'titolo': 'Margini', 'intestazioni': ['Limite', 'Euro'], 'righe': [['Quinto', '1.000,00']]}],
      'fonti': [{'etichetta': 'Contratto 26L01', 'voce': 'contratti.contratti', 'id': '1', 'documento': null, 'pagina': null}, {'etichetta': 'Lettera', 'voce': '', 'id': null, 'documento': null, 'pagina': 2}],
    };

void main() {
  test('numeri all\'italiana, come li legge l\'API', () {
    expect({for (final t in ['1.500', '1.500.000', '1.500,50', '1500,5', '0,5', '12.5']) t: leggiNumero(t)},
        {'1.500': 1500, '1.500.000': 1500000, '1.500,50': 1500.5, '1500,5': 1500.5, '0,5': 0.5, '12.5': 12.5});
    expect(leggiNumero('1.50.000'), isNull);
    expect(scriviNumero(-1234567.5), '-1.234.567,50');
  });

  for (final (nome, misura) in [('schermo grande', const Size(1400, 2400)), ('telefono', const Size(390, 2400))]) {
    testWidgets('elenco, domande, scrittura a passi e revisione: $nome', (tester) async {
      tester.view.physicalSize = misura;
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      final chiamate = <(String, String)>[];
      var passi = 0;
      final client = MockClient((r) async {
        http.Response json(Object? corpo, [int stato = 200]) => http.Response.bytes(utf8.encode(jsonEncode(corpo)), stato, headers: {'content-type': 'application/json'});
        final corpo = r.body.isEmpty ? null : jsonDecode(r.body);
        if (r.method != 'GET') chiamate.add(('${r.method} ${r.url.path.replaceFirst(_p, '')}', jsonEncode(corpo)));
        switch ((r.method, r.url.path.replaceFirst(_p, ''))) {
          case ('GET', '/relazioni'):
            return json([_relazione('domande')]);
          case ('GET', '/relazioni/r1'):
            return json(_relazione('domande', nuove: _relazione('domande')['domande'] as List));
          case ('POST', '/relazioni/r1/risposte'):
            if (corpo['numeri_confermati'] != true) return json({'detail': 'Confermi i numeri? Ho letto: «Importo in più» 1,500 = 1,50'}, 409);
            return json(_relazione('raccolta', daFare: 1));
          case ('POST', '/relazioni/r1/avanti'):
            passi++;
            if (passi == 2) return json({'detail': 'Il modello non ha risposto'}, 502);
            return json(passi == 1
                ? _relazione('scrittura', daFare: 1, sezioni: [_sezione('')..['stato'] = 'da_scrivere'])
                : _relazione('pronta', sezioni: [_sezione('Importo 99', avvisi: [{'tipo': 'numero', 'testo': '99', 'motivo': 'Non è nei dati raccolti', 'grave': false}])]));
          case ('PUT', '/relazioni/r1/sezioni/limiti'):
            return json(_relazione('pronta', sezioni: [_sezione('${corpo['testo'] ?? 'Importo 99'}')]));
        }
        return json([]);
      });
      await tester.pumpWidget(Provider<ApiClient>.value(
        value: ApiClient('http://prova', client: client),
        child: const MaterialApp(home: Scaffold(body: RelazioniGuidatePagina())),
      ));
      await tester.pumpAndSettle();
      expect(find.text('Istruttoria 26L01'), findsOneWidget);
      await tester.tap(nome == 'telefono' ? find.text('Istruttoria 26L01') : find.text('Apri'));
      await tester.pumpAndSettle();

      await tester.tap(find.text('Avanti'));
      await tester.pump();
      expect(find.textContaining('Manca la risposta'), findsOneWidget);
      await tester.enterText(find.byKey(const ValueKey('domanda-causa')), 'Una vecchia fondazione');
      await tester.enterText(find.byKey(const ValueKey('domanda-importo')), '1,500');
      await tester.pump();
      expect(find.text('Letto: 1,50'), findsOneWidget);
      await tester.tap(find.text('Avanti'));
      await tester.pumpAndSettle();
      expect(find.textContaining('1,500 = 1,50'), findsOneWidget); // numero da confermare
      await tester.tap(find.descendant(of: find.byType(AlertDialog), matching: find.byType(FilledButton)));
      await tester.pumpAndSettle();

      expect(find.text('Il modello non ha risposto'), findsOneWidget);
      await tester.tap(find.text('Vai avanti con i soli dati'));
      await tester.pumpAndSettle();
      expect(chiamate.last, ('POST /relazioni/r1/avanti', jsonEncode({'senza_modello': true})));

      for (final t in ['Foglio di calcolo', 'Margini', 'Controlli sul documento', 'Ipotesi usate', '• Giorni in più? 0', '• Manca il quadro economico', 'Frasi tolte: 1', 'Contratto 26L01']) {
        expect(find.text(t), findsOneWidget, reason: t);
      }
      await tester.tap(find.text('Controllato').first);
      await tester.pumpAndSettle();
      expect(chiamate.last, ('PUT /relazioni/r1/sezioni/limiti', jsonEncode({'confermati': ['99']})));
      await tester.enterText(find.byKey(const ValueKey('testo-limiti')), 'Testo corretto');
      await tester.pump();
      await tester.tap(find.text('Salva la sezione'));
      await tester.pumpAndSettle();
      expect(chiamate.last, ('PUT /relazioni/r1/sezioni/limiti', jsonEncode({'testo': 'Testo corretto', 'prima': 'Importo 99'})));
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('nuova relazione: tipo e contratto', (tester) async {
    tester.view.physicalSize = const Size(1200, 1400);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    Object? inviata;
    final client = MockClient((r) async {
      http.Response json(Object? corpo) => http.Response.bytes(utf8.encode(jsonEncode(corpo)), 200, headers: {'content-type': 'application/json'});
      if (r.url.path == '$_p/tipi') {
        return json({'modello': true, 'tipi': [
          {'codice': 'variante', 'titolo': 'Istruttoria', 'descrizione': 'Limiti e margini', 'soggetto': 'contratto', 'riservata': false, 'disponibile': true},
        ]});
      }
      if (r.url.path.endsWith('/contratti/contratti')) return json({'contratti': [{'id': 1, 'codice': '26L01', 'titolo': 'Lavori di prova'}]});
      if (r.method == 'POST') {
        inviata = jsonDecode(r.body);
        return json(_relazione('domande', nuove: _relazione('domande')['domande'] as List));
      }
      return json([]);
    });
    await tester.pumpWidget(Provider<ApiClient>.value(
      value: ApiClient('http://prova', client: client),
      child: const MaterialApp(home: Scaffold(body: RelazioniGuidatePagina())),
    ));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Nuova relazione'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Istruttoria'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Scegli contratto'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextField).last, '26L');
    await tester.pumpAndSettle();
    await tester.tap(find.text('26L01 – Lavori di prova'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Comincia'));
    await tester.pumpAndSettle();
    expect(inviata, {'tipo': 'variante', 'contratto_id': 1});
    expect(find.text('Domande'), findsOneWidget);
  });
}
