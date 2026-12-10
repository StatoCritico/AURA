import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/contratti/contratti_api.dart';
import 'package:atti_pa/ui/contratti/presa_in_carico.dart';
import 'package:atti_pa/ui/contratti/proposte.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// Proposte di contratto dei RUP (modulo RUP) e presa in carico: «Crea» con una risposta 422
/// segna in rosso i campi e apre il popup; il modulo inviato è in sola lettura; «Respingi» vuole
/// il motivo. Dati inventati.
void main() {
  final riferimenti = {
    'tipi': [
      {'id': 3, 'sigla': 'AD', 'denominazione': 'Affidamento diretto', 'macro': 'affidamento'},
    ],
    'categorie': [
      {'id': 'L', 'codice': 'L', 'nome': 'Lavori'},
    ],
    'procedure': ['affidamento_diretto', 'negoziata', 'contratto_applicativo'],
    'finanziamenti': ['aziendale', 'pnrr'],
    'ambiti': ['RA', 'FC', 'RN', 'RA FC RN', 'SSD'],
  };

  Map<String, dynamic> modulo(String stato) => {
        'id': 'p1',
        'stato': stato,
        'anno': 2026,
        'oggetto_rup': 'Sostituzione della caldaia della sede di prova',
        'oggetto_compatto': 'CaldaiaProva',
        'motivazione': null,
        'importo_stimato': 12500,
        'updated_at': '2026-12-10T10:00:00',
        'motivo_respinta': stato == 'respinta' ? 'Manca il DEC' : null,
        'errori': <String, String>{},
      };

  http.Response json(Object corpo, [int stato = 200]) =>
      http.Response.bytes(utf8.encode(jsonEncode(corpo)), stato, headers: {'content-type': 'application/json'});

  Future<List<String>> monta(WidgetTester tester, Widget pagina, {required String stato, bool invioRifiutato = true}) async {
    tester.view.physicalSize = const Size(2400, 1600);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final chiamate = <String>[];
    final client = MockClient((r) async {
      chiamate.add('${r.method} ${r.url.path}');
      return switch ((r.method, r.url.path)) {
        (_, '/api/v1/contratti/riferimenti') => json(riferimenti),
        ('GET', '/api/v1/contratti/proposte') || ('GET', '/api/v1/contratti/presa-in-carico') => json({
            'proposte': [modulo(stato)],
          }),
        ('GET', '/api/v1/contratti/proposte/p1') => json(modulo(stato)),
        ('PUT', '/api/v1/contratti/proposte/p1') => json({
            ...modulo(stato),
            ...(jsonDecode(r.body) as Map<String, dynamic>),
            'errori': {'motivazione': 'Scrivi l\'esigenza'},
          }),
        ('POST', '/api/v1/contratti/proposte/p1/invia') => invioRifiutato
            ? json({
                'errore': 'Mancano alcuni dati',
                'errori': {'motivazione': 'Scrivi l\'esigenza', 'dec_nome': 'Indica il DEC'},
              }, 422)
            : json(modulo('inviata')),
        _ => json({'contratti': <Object>[]}),
      };
    });
    await tester.pumpWidget(Provider<ApiClient>.value(
      value: ApiClient('', client: client),
      child: MaterialApp(home: Scaffold(body: pagina)),
    ));
    await tester.pumpAndSettle();
    return chiamate;
  }

  /// Il testo d'errore sotto il campo [campo] (null se non è rosso).
  String? erroreDi(WidgetTester tester, String campo) =>
      tester.widget<TextField>(find.byKey(ValueKey('campo-$campo'))).decoration?.errorText;

  testWidgets('Crea con 422: campi rossi e popup con i campi da sistemare', (tester) async {
    final chiamate = await monta(tester, const ProposteRupPage(), stato: 'bozza');
    await tester.tap(find.byKey(const ValueKey('proposta-p1')));
    await tester.pumpAndSettle();
    expect(find.text('Salva'), findsOneWidget);
    expect(erroreDi(tester, 'motivazione'), isNull);
    // l'importo arriva come numero e si scrive all'italiana
    expect(find.text('12500'), findsOneWidget);

    await tester.tap(find.text('Crea'));
    await tester.pumpAndSettle();
    // prima Salva (PUT) poi l'invio
    expect(chiamate.where((c) => c.startsWith('PUT ') || c.endsWith('/invia')).toList(),
        ['PUT /api/v1/contratti/proposte/p1', 'POST /api/v1/contratti/proposte/p1/invia']);
    expect(find.text('Mancano alcuni dati'), findsOneWidget);
    expect(find.textContaining('Esigenza: perché serve il contratto: Scrivi l\'esigenza'), findsOneWidget);
    expect(find.textContaining('DEC o DL: nome e cognome: Indica il DEC'), findsOneWidget);
    await tester.tap(find.text('Ho capito'));
    await tester.pumpAndSettle();
    expect(erroreDi(tester, 'motivazione'), 'Scrivi l\'esigenza');
    expect(erroreDi(tester, 'dec_nome'), 'Indica il DEC');

    // scrivendo nel campo l'errore se ne va
    await tester.enterText(find.byKey(const ValueKey('campo-motivazione')), 'Caldaia guasta da sostituire');
    await tester.pump();
    expect(erroreDi(tester, 'motivazione'), isNull);
    expect(erroreDi(tester, 'dec_nome'), 'Indica il DEC');
  });

  testWidgets('Crea riuscito: conferma e modulo in sola lettura', (tester) async {
    await monta(tester, const ProposteRupPage(), stato: 'bozza', invioRifiutato: false);
    await tester.tap(find.byKey(const ValueKey('proposta-p1')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Crea'));
    await tester.pumpAndSettle();
    expect(find.text('Proposta inviata all\'ufficio amministrativo'), findsOneWidget);
    await tester.tap(find.text('Chiudi'));
    await tester.pumpAndSettle();
    expect(find.text('Salva'), findsNothing);
    expect(tester.widget<TextField>(find.byKey(const ValueKey('campo-oggetto_rup'))).readOnly, isTrue);
  });

  testWidgets('modulo respinto: motivo in evidenza e di nuovo modificabile', (tester) async {
    await monta(tester, const ProposteRupPage(), stato: 'respinta');
    await tester.tap(find.byKey(const ValueKey('proposta-p1')));
    await tester.pumpAndSettle();
    expect(find.textContaining('Manca il DEC'), findsOneWidget);
    expect(find.text('Crea'), findsOneWidget);
    expect(tester.widget<TextField>(find.byKey(const ValueKey('campo-oggetto_rup'))).readOnly, isFalse);
  });

  testWidgets('presa in carico: solo oggetti e note modificabili, Respingi vuole il motivo', (tester) async {
    final chiamate = await monta(tester, const PresaInCaricoPage(), stato: 'inviata');
    expect(chiamate, contains('GET /api/v1/contratti/presa-in-carico'));
    await tester.tap(find.byKey(const ValueKey('presa-p1')));
    await tester.pumpAndSettle();
    expect(tester.widget<TextField>(find.byKey(const ValueKey('campo-oggetto_rup'))).readOnly, isTrue);
    expect(tester.widget<TextField>(find.byKey(const ValueKey('campo-oggetto_esteso'))).readOnly, isFalse);
    expect(tester.widget<TextField>(find.byKey(const ValueKey('campo-oggetto_compatto'))).readOnly, isFalse);
    expect(find.text('Prendi in carico'), findsOneWidget);
    await tester.tap(find.text('Respingi'));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(FilledButton, 'Respingi'));
    await tester.pumpAndSettle();
    expect(find.text('Scrivi il motivo'), findsOneWidget);
    expect(chiamate.any((c) => c.endsWith('/respingi')), isFalse);
  });

  test('aiuti: oggetto compatto, numeri, CUP, sigla, errori del 422', () {
    expect(proponiCompatto('Sostituzione della caldaia di Riccione'), 'SostituzioneCaldaia');
    expect(proponiCompatto('Manutenzione è urgente'), 'ManutenzioneUrgente');
    expect(proponiCompatto('').isEmpty, isTrue);
    expect(numeroDaTesto('12.500,50'), 12500.5);
    expect(numeroDaTesto('12500.50'), 12500.5);
    expect(numeroDaTesto(''), isNull);
    expect(numeroDaTesto('dodici')!.isNaN, isTrue);
    expect(testoDaNumero(12500), '12500');
    expect(testoDaNumero('12500.5'), '12500,50');
    expect(cupValido('J12B12345678901'), isTrue);
    expect(cupValido('J12B1234567890'), isFalse);
    expect(siglaValida('AB'), isTrue);
    expect(siglaValida('ABCDE'), isFalse);
    expect(siglaValida('ab'), isFalse);
    expect(scelteRiferimento(const {}, 'procedure', etichetteProcedure).first, ('affidamento_diretto', 'Affidamento diretto'));
    expect(
      scelteRiferimento(const {
        'procedure': [
          {'valore': 'aperta', 'etichetta': 'Aperta'},
        ],
      }, 'procedure', etichetteProcedure),
      [('aperta', 'Aperta')],
    );
    final e = ApiException(422, 'x', corpo: {
      'detail': {
        'messaggio': 'x',
        'errori': {'cup': 'Formato non valido'},
      },
    });
    expect(erroriProposta(e), {'cup': 'Formato non valido'});
    expect(erroriProposta(Exception('altro')), isEmpty);
  });
}
