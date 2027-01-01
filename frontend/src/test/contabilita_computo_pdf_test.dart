import 'dart:convert';
import 'dart:typed_data';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/contabilita/computi.dart';
import 'package:atti_pa/ui/contabilita/computo_pdf.dart';
import 'package:atti_pa/ui/contabilita/comune.dart';
import 'package:atti_pa/ui/permessi.dart';
import 'package:atti_pa/util/scelta_file.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

typedef Dati = Map<String, dynamic>;
const _k = '/api/v1/contabilita';
final _png = base64Decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==');

Dati _voce(String id, String codice, {String importo = '1000.00', List<Dati> misure = const []}) => {
      'id': id, 'numero': id.substring(1), 'codice': codice, 'descrizione': 'Voce di prova $codice', 'um': 'm²', 'categoria': 'Murature', 'quantita': '100.00', 'prezzo': '10.00',
      'importo': importo, 'misure': misure, 'pagina': 1, 'pagina_fine': 1, 'y0': 0.2, 'y1': 0.3, 'certezza': 100.0, 'controllata': false,
    };

Dati _letto({bool giusto = false, String tipo = 'computo'}) => {
      'id': 'p1', 'nome_file': 'computo.pdf', 'stato': 'pronto', 'tipo': tipo, 'pagine': 2, 'lette': 2, 'versione': giusto ? 2 : 1, 'numero_voci': 2,
      'totale_pdf': giusto ? '2000.00' : '2100.00', 'avvisi': <String>[],
      'voci': [
        _voce('v1', 'X.1'),
        _voce('v2', 'X.2', importo: giusto ? '1000.00' : '1100.00', misure: [{'descrizione': 'parete', 'parti': '2', 'lunghezza': '10.00', 'larghezza': '', 'altezza': '5.00', 'quantita': '100.00', 'detrazione': false}]),
      ],
      'verifica': {
        'voci': [for (final i in ['v1', 'v2']) {'id': i, 'quantita': '100.00', 'importo': '1000.00', 'misure': <String>[]}],
        'segnalazioni': giusto ? <Dati>[] : [{'gravita': 'errore', 'controllo': 'importo', 'voce_id': 'v2', 'voce': '2 X.2', 'pagina': 1, 'messaggio': 'Importo: nel PDF 1.100,00, il conto dà 1.000,00', 'controllata': false}],
        'dubbie': giusto ? <String>[] : ['v2'], 'totale': '2000.00', 'totale_pdf': giusto ? '2000.00' : '2100.00', 'uguale': giusto,
        'messaggio': giusto ? 'Il totale coincide con quello del PDF: 2.000,00 €' : 'Il totale del PDF è 2.100,00 €, il conto di AURA dà 2.000,00 €: 100,00 € in meno',
      },
    };

Future<List<http.BaseRequest>> _apri(WidgetTester tester, Widget pagina, {double larghezza = 1400, bool sola = false, List<Dati> elenco = const [], Dati? caricato}) async {
  tester.view.physicalSize = Size(larghezza, larghezza < 500 ? 780 : 1200);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  PermessoScheda.azzera();
  final richieste = <http.BaseRequest>[];
  final client = MockClient((r) async {
    richieste.add(r);
    if (r.url.path.contains('/pagina/')) return http.Response.bytes(_png, 200);
    final risposta = switch ('${r.method} ${r.url.path}') {
      'GET $_k/lavori' => {'file': [], 'sal': []},
      'GET $_k/bozze' => {'bozze': []},
      'GET $_k/computi-pdf' => {'pdf': elenco},
      'POST $_k/computi-pdf' => caricato ?? _letto(),
      'GET $_k/computi-pdf/p1' => _letto(),
      'PUT $_k/computi-pdf/p1' => _letto(giusto: true),
      'GET $_k/prezzari' => {'prezzari': [{'id': 'z', 'nome': 'Prezzi 2026', 'anno': 2026, 'numero_voci': 3}], 'tipi': <String, String>{}, 'campi': <String, String>{}},
      'POST $_k/computi-pdf/p1/archivia' => {'file_id': 'f1', 'nota': 'Letto dal PDF «computo.pdf». Lo scarto è 100,00 €.', 'totale': '2000.00'},
      'POST $_k/computi-pdf/p1/bozza' => {'bozza': <String, dynamic>{}, 'nota': 'Letto dal PDF.', 'voci': {'legate': 1, 'prezzo_diverso': 1, 'fuori_prezzario': 0}},
      _ => <String, dynamic>{},
    };
    return http.Response(jsonEncode(risposta), 200, headers: {'content-type': 'application/json; charset=utf-8'});
  });
  await tester.pumpWidget(const SizedBox());
  await tester.pumpWidget(MultiProvider(
    providers: [Provider<ApiClient>(create: (_) => ApiClient('http://x', client: client)), ChangeNotifierProvider(create: (_) => ContrattoScelto())],
    child: MaterialApp(home: Scaffold(body: PermessoScheda(soloConsultazione: sola, voce: 'contabilita.computi', child: pagina))),
  ));
  await tester.pumpAndSettle();
  return richieste;
}

Widget _con(Widget Function(ApiClient api) f) => Builder(builder: (c) => f(c.read<ApiClient>()));
Dati _corpo(List<http.BaseRequest> r, String metodo) => jsonDecode((r.lastWhere((x) => x.method == metodo) as http.Request).body) as Dati;

void main() {
  testWidgets('da Computi e SAL si apre la finestra, vuota, anche a 360 px', (tester) async {
    for (final l in [1400.0, 360.0]) {
      await _apri(tester, const ComputiPagina(), larghezza: l);
      if (l < 700) {
        await tester.tap(find.byKey(const ValueKey('strumenti-computo')));
        await tester.pumpAndSettle();
      }
      await tester.tap(find.byKey(const ValueKey('computo-da-pdf')));
      await tester.pumpAndSettle();
      expect(find.textContaining('Nessun PDF caricato'), findsOneWidget);
      expect(find.byKey(const ValueKey('pdf-carica')), findsOneWidget);
      expect(tester.takeException(), isNull);
    }
  });

  testWidgets('un PDF caricato si apre con la voce dubbia in evidenza; corretto, si conferma', (tester) async {
    final r = await _apri(tester, _con((api) => FinestraPdf(api: api, ambito: const {'contratto_id': '7'}, scegli: (_) async => FileScelto('computo.pdf', Uint8List.fromList([1])))));
    await tester.tap(find.byKey(const ValueKey('pdf-carica')));
    await tester.pumpAndSettle();
    expect(find.textContaining('100,00 € in meno'), findsOneWidget);
    expect(find.byKey(const ValueKey('voce-v2')), findsOneWidget);
    expect(find.byKey(const ValueKey('voce-v1')), findsNothing);  // solo quelle da controllare
    expect(find.textContaining('nel PDF 1.100,00'), findsOneWidget);
    expect(r.where((x) => x.url.path.endsWith('/pagina/1')).length, 1);
    await tester.tap(find.byKey(const ValueKey('pdf-dubbie')));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('voce-v1')), findsOneWidget);
    await tester.tap(find.text('2 · X.2'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const ValueKey('pdf-importo')), '1.000,00');
    await tester.tap(find.byKey(const ValueKey('pdf-voce-ok')));
    await tester.pumpAndSettle();
    expect(find.textContaining('Correzioni da salvare'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('pdf-salva')));
    await tester.pumpAndSettle();
    final salvato = _corpo(r, 'PUT');
    expect([salvato['versione'], (salvato['voci'] as List)[1]['importo'], (salvato['voci'] as List)[1]['misure'][0]['lunghezza']], [1, '1000.00', '10,00']);
    expect(find.textContaining('Il totale coincide'), findsOneWidget);
    // file: niente da accettare
    await tester.tap(find.byKey(const ValueKey('pdf-conferma')));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('pdf-accetta')), findsNothing);
    await tester.tap(find.byKey(const ValueKey('pdf-crea')));
    await tester.pumpAndSettle();
    expect(_corpo(r, 'POST')['accetta'], false);
    expect(find.text('File archiviato'), findsOneWidget);
    expect(find.textContaining('Lo scarto è 100,00'), findsOneWidget);
  });

  testWidgets('con uno scarto si conferma solo dopo averlo accettato; computo in preparazione con il prezzario', (tester) async {
    final r = await _apri(tester, _con((api) => FinestraPdfLetto(api: api, letto: _letto())));
    await tester.tap(find.byKey(const ValueKey('pdf-conferma')));
    await tester.pumpAndSettle();
    FilledButton crea() => tester.widget(find.byKey(const ValueKey('pdf-crea')));
    expect(crea().onPressed, isNull);
    await tester.tap(find.byKey(const ValueKey('pdf-in-bozza')));
    await tester.tap(find.byKey(const ValueKey('pdf-accetta')));
    await tester.pumpAndSettle();
    expect(crea().onPressed, isNull);  // manca il prezzario
    await tester.tap(find.byType(DropdownButtonFormField<String?>));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Prezzi 2026').last);
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('pdf-crea')));
    await tester.pumpAndSettle();
    final c = _corpo(r, 'POST');
    expect([c['accetta'], c['prezzario_id'], c['titolo']], [true, 'z', 'computo']);
    expect(find.textContaining('Voci legate al prezzario: 1'), findsOneWidget);
  });

  testWidgets('a 360 px la pagina si apre a parte; in sola lettura non si modifica', (tester) async {
    await _apri(tester, _con((api) => FinestraPdfLetto(api: api, letto: _letto())), larghezza: 360, sola: true);
    expect(tester.takeException(), isNull);
    expect(find.byKey(const ValueKey('pdf-conferma')), findsNothing);
    await tester.tap(find.byKey(const ValueKey('pdf-pagina')));
    await tester.pumpAndSettle();
    expect(find.text('Pagina 1 di 2'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('pdf-pagina')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('2 · X.2'));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('pdf-voce-ok')), findsNothing);
    expect(tester.takeException(), isNull);
  });

  testWidgets('un PDF lungo resta in elenco finché non è letto; un errore si legge', (tester) async {
    final inCorso = {'id': 'p1', 'nome_file': 'lungo.pdf', 'stato': 'in_corso', 'pagine': 200, 'lette': 12, 'numero_voci': 0};
    final errore = {'id': 'p2', 'nome_file': 'foto.pdf', 'stato': 'errore', 'pagine': 1, 'lette': 0, 'messaggio': 'Non trovo i titoli delle colonne', 'numero_voci': 0};
    final r = await _apri(tester, _con((api) => FinestraPdf(api: api, ambito: const {})), elenco: [inCorso, errore]);
    expect(find.textContaining('12 pagine su 200'), findsOneWidget);
    expect(find.textContaining('Non trovo i titoli'), findsOneWidget);
    await tester.pump(const Duration(seconds: 4));
    expect(r.where((x) => x.url.path == '$_k/computi-pdf').length, greaterThan(1));
    await tester.pumpWidget(const SizedBox());
  });
}
