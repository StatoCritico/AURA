import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/energia/collegamenti.dart';
import 'package:atti_pa/ui/permessi.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// Energia → Collegamenti: avviso finché le API non sono documentate, segreto inviato ma mai mostrato, prova, anteprima
/// della sincronizzazione con la scelta della sede e la conferma delle sole righe spuntate, sola consultazione.
Map<String, dynamic> _fonte(String fonte, String nome, {bool documentato = false, Map<String, dynamic> altro = const {}}) => {
      'fonte': fonte, 'nome': nome, 'url': null, 'autenticazione': 'nessuna', 'intestazione': null, 'utente': null,
      'url_token': null, 'segreto_impostato': false, 'ha_mcp': fonte == 'ento', 'url_mcp': null,
      'segreto_mcp_impostato': false, 'attivo': false, 'note': null, 'documentato': documentato, 'ultimo_controllo': null,
      'ultimo_esito': null, 'ultimo_messaggio': null, 'ultima_sincronizzazione': null, ...altro,
    };

Future<List<String>> _apri(WidgetTester tester, Widget pagina, Object? Function(http.Request) server) async {
  tester.view.physicalSize = const Size(1500, 2200);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final richieste = <String>[];
  await tester.pumpWidget(Provider<ApiClient>.value(
    value: ApiClient('http://prova', client: MockClient((r) async {
      richieste.add('${r.method} ${r.url.path} ${r.body}');
      return http.Response(jsonEncode(server(r)), 200, headers: {'content-type': 'application/json'});
    })),
    child: MaterialApp(home: Scaffold(body: pagina)),
  ));
  await tester.pumpAndSettle();
  return richieste;
}

void main() {
  testWidgets('Configurazione: avviso, segreto cifrato mai mostrato, MCP solo per Ento, prova', (tester) async {
    final richieste = await _apri(tester, const CollegamentiPagina(), (r) {
      if (r.method == 'GET') return {'collegamenti': [_fonte('elyx', 'Elyx'), _fonte('ento', 'Ento')]};
      if (r.url.path.endsWith('/prova')) {
        return _fonte('elyx', 'Elyx', altro: {'url': 'https://api.example.org', 'ultimo_controllo': '2026-12-23T10:00:00',
          'ultimo_esito': 'PARZIALE', 'ultimo_messaggio': 'Il sito risponde (HTTP 200)'});
      }
      return _fonte('elyx', 'Elyx', altro: {'url': 'https://api.example.org', 'autenticazione': 'bearer', 'segreto_impostato': true});
    });
    expect(find.text('Le API di Elyx non sono ancora state consegnate'), findsOneWidget);
    expect(find.byKey(const ValueKey('campo-url_mcp')), findsNothing);
    expect(tester.widget<OutlinedButton>(find.byKey(const ValueKey('confronta'))).onPressed, isNull);
    await tester.enterText(find.byKey(const ValueKey('campo-url')), 'https://api.example.org');
    await tester.tap(find.byKey(const ValueKey('campo-autenticazione')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Token (Bearer)').last);
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const ValueKey('campo-segreto')), 'token-finto');
    await tester.tap(find.byKey(const ValueKey('salva-collegamento')));
    await tester.pumpAndSettle();
    final inviato = jsonDecode(richieste.last.substring(richieste.last.indexOf('{'))) as Map<String, dynamic>;
    expect((inviato['url'], inviato['autenticazione'], inviato['segreto']), ('https://api.example.org', 'bearer', 'token-finto'));
    expect(inviato.containsKey('url_mcp'), isFalse);
    expect(inviato.containsKey('segreto_mcp'), isFalse);
    expect(find.text('token-finto'), findsNothing);
    expect(find.textContaining('Impostato (cifrato, non si rilegge)'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('prova-api')));
    await tester.pumpAndSettle();
    expect(find.textContaining('Il sito risponde (HTTP 200)'), findsOneWidget);
    await tester.tap(find.text('Ento').first);
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('campo-url_mcp')), findsOneWidget);
  });

  testWidgets('Sincronizzazione: sede scelta, riga tolta che resta tolta, conferma con le impronte', (tester) async {
    Map<String, dynamic> riga(String oggetto, String rif, String esito, {List proposte = const []}) => {
          'chiave': '$oggetto:$rif', 'impronta': 'i$rif', 'oggetto': oggetto, 'riferimento': rif, 'descrizione': 'Prova $rif',
          'esito': esito, 'messaggio': null, 'proposte': proposte, 'applicabile': esito == 'nuovo' || esito == 'aggiorna',
          'campi': [if (esito == 'aggiorna') {'etichetta': 'Matricola', 'prima': 'M1', 'dopo': 'M2'}],
        };
    final richieste = await _apri(
        tester, CollegamentoFonte(iniziale: _fonte('elyx', 'Elyx', documentato: true, altro: {'attivo': true, 'url': 'https://a.example.org'})),
        (r) {
      if (r.url.path.endsWith('/voci')) return {'voci': [{'id': 7, 'etichetta': '1ABC – Edificio di prova'}]};
      final corpo = jsonDecode(r.body) as Map<String, dynamic>;
      if (corpo['conferma'] == true) return {'righe': [], 'applicata': true, 'salvate': 1, 'non_salvate': []};
      final scelta = (corpo['siti'] as Map).isNotEmpty;
      return {'applicata': false, 'righe': [
        riga('sito', 'S1', scelta ? 'nuovo' : 'senza_sede', proposte: [{'id': 7, 'etichetta': '1ABC – Edificio di prova'}]),
        riga('punto', 'P1', 'aggiorna'), riga('punto', 'P2', 'invariato')]};
    });
    expect(find.textContaining('non sono ancora state consegnate'), findsNothing);
    await tester.tap(find.byKey(const ValueKey('confronta')));
    await tester.pumpAndSettle();
    expect(find.textContaining('Matricola: M1 → M2'), findsOneWidget);
    expect(find.text('Invariate: 1'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('riga-punto:P1')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('sede-S1')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('★ 1ABC – Edificio di prova').last);
    await tester.pumpAndSettle();
    expect(richieste.last, contains('"siti":{"S1":7}'));
    expect(find.text('Salva le 1 scelte'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('applica')));
    await tester.pumpAndSettle();
    expect(richieste.last, contains('"righe":{"sito:S1":"iS1"}'));
    expect(find.textContaining('1 righe salvate'), findsOneWidget);
  });

  testWidgets('Siti abbinati dal codice: nessuna spunta, si salvano con la conferma', (tester) async {
    final richieste = await _apri(
        tester, CollegamentoFonte(iniziale: _fonte('elyx', 'Elyx', documentato: true, altro: {'attivo': true, 'url': 'https://a.example.org'})),
        (r) {
      if (r.url.path.endsWith('/voci')) return {'voci': []};
      if ((jsonDecode(r.body) as Map)['conferma'] == true) return {'righe': [], 'applicata': true, 'salvate': 1, 'non_salvate': []};
      return {'applicata': false, 'righe': [
        {'chiave': 'sito:S1', 'impronta': 'i1', 'oggetto': 'sito', 'riferimento': 'S1', 'descrizione': '1ABC Edificio', 'esito': 'nuovo',
          'messaggio': null, 'proposte': [], 'automatico': true, 'applicabile': true,
          'campi': [{'etichetta': 'Sede', 'prima': '–', 'dopo': '1ABC – Edificio di prova'}]},
      ]};
    });
    await tester.tap(find.byKey(const ValueKey('confronta')));
    await tester.pumpAndSettle();
    expect(find.textContaining('abbinato dal codice della sede'), findsOneWidget);
    expect(find.byType(CheckboxListTile), findsNothing);
    await tester.tap(find.text('Salva le 0 scelte e i 1 siti abbinati'));
    await tester.pumpAndSettle();
    expect(richieste.last, contains('"righe":{}'));
    expect(find.textContaining('1 righe salvate'), findsOneWidget);
  });

  testWidgets('Lettura dei dati: ferma senza documentazione; anteprima, impianto scelto, salvataggio', (tester) async {
    final richieste = await _apri(
        tester, const LettureFonte(base: '/api/v1/energia/collegamenti/ento', nome: 'Ento', pronta: true, documentato: true), (r) {
      if (r.url.path.endsWith('/voci')) return {'voci': [{'id': 7, 'etichetta': 'FV di prova'}]};
      final c = jsonDecode(r.body) as Map<String, dynamic>;
      return {'cosa': c['cosa'], 'applicata': c['conferma'], 'senza_dati': [], 'punti': [
        {'codice': 'IMP3', 'descrizione': 'Tetto', 'errore': null, 'mesi': [{'mese': '2026-10', 'esito': 'nuovo', 'avviso': ''}]},
      ], 'da_abbinare': [
        if ((c['impianti'] as Map).isEmpty) {'riferimento': 'X1', 'descrizione': 'Centrale', 'messaggio': 'Impianto da scegliere', 'proposte': []},
      ]};
    });
    await tester.tap(find.byKey(const ValueKey('leggi-cosa')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Produzione degli impianti').last);
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('leggi-salva')), findsNothing);
    await tester.tap(find.byKey(const ValueKey('leggi-anteprima')));
    await tester.pumpAndSettle();
    expect(find.text('IMP3 Tetto: 2026-10 nuovo'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('impianto-X1')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('FV di prova').last);
    await tester.pumpAndSettle();
    expect(richieste.last, contains('"impianti":{"X1":7}'));
    await tester.tap(find.byKey(const ValueKey('leggi-salva')));
    await tester.pumpAndSettle();
    expect(richieste.last, contains('"conferma":true'));
    expect(find.text('Salvato.'), findsOneWidget);
    await _apri(tester, const LettureFonte(base: '/x', nome: 'Ento', pronta: false, documentato: false), (r) => fail('nessuna richiesta'));
    expect(tester.widget<OutlinedButton>(find.byKey(const ValueKey('leggi-anteprima'))).onPressed, isNull);
    expect(find.textContaining('si attiva quando Ento consegna'), findsOneWidget);
  });

  testWidgets('Impostazioni: ordine delle fonti, lo cambia solo l\'amministratore', (tester) async {
    Map<String, dynamic> dati(List<String> consumi, bool admin) => {'modificabile': admin, 'ordini': [
          {'ambito': 'consumi', 'etichetta': 'Consumi', 'fonti': [for (final f in consumi) {'chiave': f, 'etichetta': f}]},
        ]};
    final richieste = await _apri(tester, const ImpostazioniFonti(), (r) => r.method == 'GET'
        ? dati(['elyx', 'distributore', 'ento'], true)
        : dati(((jsonDecode(r.body) as Map)['ordine']['consumi'] as List).cast<String>(), true));
    expect(find.text('elyx – prevale'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('su-consumi-ento')));
    await tester.pumpAndSettle();
    expect(richieste.last, contains('{"ordine":{"consumi":["elyx","ento","distributore"]}}'));
    await tester.tap(find.byKey(const ValueKey('giu-consumi-elyx')));
    await tester.pumpAndSettle();
    expect(find.text('ento – prevale'), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
    await _apri(tester, const ImpostazioniFonti(), (r) => dati(['elyx', 'ento'], false));
    expect(find.textContaining('lo cambia l\'amministratore'), findsOneWidget);
    expect(tester.widget<IconButton>(find.byKey(const ValueKey('giu-consumi-elyx'))).onPressed, isNull);
  });

  testWidgets('«Mostra»: niente salvataggio né prova', (tester) async {
    await _apri(
        tester,
        PermessoScheda(
            soloConsultazione: true,
            child: CollegamentoFonte(iniziale: _fonte('ento', 'Ento', altro: {'url': 'https://a.example.org'}))),
        (r) => fail('nessuna richiesta attesa'));
    await tester.tap(find.byKey(const ValueKey('salva-collegamento')), warnIfMissed: false);
    await tester.tap(find.byKey(const ValueKey('prova-api')), warnIfMissed: false);
    await tester.pumpAndSettle();
    expect(tester.widget<TextField>(find.byKey(const ValueKey('campo-url'))).readOnly, isTrue);
  });
}
