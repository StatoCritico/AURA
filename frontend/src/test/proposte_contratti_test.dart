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
/// segna in rosso i campi e apre il popup; il modulo inviato è in sola lettura; chi non è RUP vede il
/// messaggio al posto di «Nuovo modulo»; nella presa in carico si modifica solo l'oggetto esteso (con
/// l'anteprima del compatto), i tre pulsanti sono sempre visibili, «Crea contratto» senza presa in
/// carico o senza oggetto confermato apre un popup, «Assegna a collega» e «Respingi». Dati inventati.
void main() {
  final riferimenti = {
    'tipi': [
      {'id': 3, 'sigla': 'AD', 'denominazione': 'Affidamento diretto', 'macro': 'affidamento'},
      {'id': 1, 'sigla': 'AQ', 'denominazione': 'Accordo quadro', 'macro': 'accordo_quadro'},
    ],
    'categorie': [
      {'id': 'F', 'codice': 'F', 'nome': 'Forniture'},
      {'id': 'L', 'codice': 'L', 'nome': 'Lavori'},
      {'id': 'S', 'codice': 'S', 'nome': 'Servizi'},
    ],
    'procedure': ['affidamento_diretto', 'negoziata', 'contratto_applicativo'],
    'finanziamenti': ['aziendale', 'pnrr'],
    'ambiti': ['RA', 'FC', 'RN', 'RA FC RN', 'SSD'],
  };

  Map<String, dynamic> modulo(String stato, [Map<String, dynamic> altri = const {}]) => {
    'id': 'p1',
    'stato': stato,
    'anno': 2026,
    'oggetto_rup': 'Sostituzione della caldaia della sede di prova',
    'oggetto_compatto': 'CaldaiaProva',
    'motivazione': null,
    'importo_stimato': 12500,
    'cup': ['J12B12345678901'],
    'updated_at': '2026-12-10T10:00:00',
    'motivo_respinta': stato == 'respinta' ? 'Manca il DEC' : null,
    'errori': <String, String>{},
    ...altri,
  };

  final colleghi = [
    {'id': 'u1', 'nome': 'Utente di prova', 'sigla': 'UP', 'io': true},
    {'id': 'u2', 'nome': 'Collega di prova', 'sigla': 'CP', 'email': 'collega@esempio.it', 'io': false},
    {'id': 'u3', 'nome': 'Collega senza sigla', 'sigla': null, 'io': false},
  ];

  http.Response json(Object corpo, [int stato = 200]) =>
      http.Response.bytes(utf8.encode(jsonEncode(corpo)), stato, headers: {'content-type': 'application/json'});

  Future<List<String>> monta(
    WidgetTester tester,
    Widget pagina, {
    required String stato,
    bool invioRifiutato = true,
    bool sonoRup = true,
    Map<String, dynamic> altri = const {},
    Map<String, Object?>? corpi,
  }) async {
    tester.view.physicalSize = const Size(2400, 1600);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final chiamate = <String>[];
    final client = MockClient((r) async {
      chiamate.add('${r.method} ${r.url.path}');
      corpi?['${r.method} ${r.url.path}'] = r.body.isEmpty ? null : jsonDecode(r.body);
      return switch ((r.method, r.url.path)) {
        (_, '/api/v1/contratti/riferimenti') => json(riferimenti),
        ('GET', '/api/v1/contratti/proposte') => json({
          'proposte': sonoRup ? [modulo(stato, altri)] : <Object>[],
          'sono_rup': sonoRup,
          'messaggio': sonoRup ? null : messaggioNonRup,
        }),
        ('GET', '/api/v1/contratti/presa-in-carico') => json({
          'proposte': [modulo(stato, altri)],
        }),
        ('GET', '/api/v1/contratti/proposte/p1') => json(modulo(stato, altri)),
        ('GET', '/api/v1/contratti/contratti/assegnatari') => json({'assegnatari': colleghi}),
        ('POST', '/api/v1/contratti/proposte/p1/assegna') => json({
          ...modulo('presa_in_carico', altri),
          'assegnatario_id': 'u2',
          'assegnatario_nome': 'Collega di prova',
          'avvisi': <Object>[],
        }),
        ('PUT', '/api/v1/contratti/proposte/p1/oggetti') => json({
          ...modulo(stato, altri),
          'oggetto_esteso': (jsonDecode(r.body) as Map)['oggetto_esteso'],
          'oggetto_compatto': proponiCompatto('${(jsonDecode(r.body) as Map)['oggetto_esteso']}'),
          'oggetto_confermato': true,
          'oggetto_confermato_il': '2026-12-11T09:00:00',
        }),
        ('POST', '/api/v1/contratti/proposte/p1/crea-contratto') => json({
          'contratto': {'id': 7, 'codice': '26L20'},
          'cartella': 'CONTRATTI\\26\\L\\26L20_UP_Caldaia',
          'documenti': ['01_DichiarazioneConflittoRUP_26L20.odt', '01_DichiarazioneConflittoDL_26L20.odt'],
          'avvisi': <Object>[],
        }, 201),
        ('PUT', '/api/v1/contratti/proposte/p1') => json({
          ...modulo(stato),
          ...(jsonDecode(r.body) as Map<String, dynamic>),
          'errori': {'motivazione': 'Scrivi l\'esigenza'},
        }),
        ('POST', '/api/v1/contratti/proposte/p1/invia') =>
          invioRifiutato
              ? json({
                  'errore': 'Mancano alcuni dati',
                  'errori': {'motivazione': 'Scrivi l\'esigenza', 'dec_nome': 'Indica il DEC'},
                }, 422)
              : json(modulo('inviata')),
        _ => json({'contratti': <Object>[]}),
      };
    });
    await tester.pumpWidget(
      Provider<ApiClient>.value(
        value: ApiClient('', client: client),
        child: MaterialApp(home: Scaffold(body: pagina)),
      ),
    );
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
    expect(chiamate.where((c) => c.startsWith('PUT ') || c.endsWith('/invia')).toList(), [
      'PUT /api/v1/contratti/proposte/p1',
      'POST /api/v1/contratti/proposte/p1/invia',
    ]);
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

  testWidgets('CUP a più valori e categorie L o S per gli accordi quadro', (tester) async {
    await monta(tester, const ProposteRupPage(), stato: 'bozza');
    await tester.tap(find.byKey(const ValueKey('proposta-p1')));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('cup-J12B12345678901')), findsOneWidget);
    await tester.enterText(find.byKey(const ValueKey('campo-cup')), 'h34c98765432109');
    await tester.testTextInput.receiveAction(TextInputAction.done);
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('cup-H34C98765432109')), findsOneWidget);
    // un clic sul secondo lo fa principale (primo dell'elenco)
    await tester.tap(find.byKey(const ValueKey('cup-H34C98765432109')));
    await tester.pumpAndSettle();
    final stato = tester.state<EditorPropostaState>(find.byType(EditorProposta));
    expect(stato.valori()['cup'], ['H34C98765432109', 'J12B12345678901']);
    // tipo accordo quadro: nel menu della categoria restano L e S
    await tester.tap(find.byKey(const ValueKey('campo-tipo_contratto_id-p1-bozza-true')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('AQ – Accordo quadro').last);
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('campo-categoria-p1-bozza-true')));
    await tester.pumpAndSettle();
    expect(find.text('L – Lavori'), findsWidgets);
    expect(find.text('S – Servizi'), findsWidgets);
    expect(find.text('F – Forniture'), findsNothing);
  });

  testWidgets('modulo respinto: motivo in evidenza e di nuovo modificabile', (tester) async {
    await monta(tester, const ProposteRupPage(), stato: 'respinta');
    await tester.tap(find.byKey(const ValueKey('proposta-p1')));
    await tester.pumpAndSettle();
    expect(find.textContaining('Manca il DEC'), findsOneWidget);
    expect(find.text('Crea'), findsOneWidget);
    expect(tester.widget<TextField>(find.byKey(const ValueKey('campo-oggetto_rup'))).readOnly, isFalse);
  });

  testWidgets('utente non RUP: messaggio al posto di Nuovo modulo', (tester) async {
    await monta(tester, const ProposteRupPage(), stato: 'bozza', sonoRup: false);
    expect(find.text('Nuovo modulo'), findsNothing);
    expect(find.byKey(const ValueKey('non-rup')), findsOneWidget);
    expect(find.textContaining('non è registrato come RUP'), findsOneWidget);
  });

  testWidgets('modulo RUP: niente oggetto esteso, compatto né sedi', (tester) async {
    await monta(tester, const ProposteRupPage(), stato: 'bozza');
    await tester.tap(find.byKey(const ValueKey('proposta-p1')));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('campo-oggetto_rup')), findsOneWidget);
    expect(find.byKey(const ValueKey('campo-oggetto_esteso')), findsNothing);
    expect(find.byKey(const ValueKey('campo-oggetto_compatto')), findsNothing);
    expect(find.text('Sedi interessate'), findsNothing);
    expect(find.textContaining('Note dell\'ufficio'), findsNothing);
    final valori = tester.state<EditorPropostaState>(find.byType(EditorProposta)).valori();
    expect(valori.keys, isNot(contains('oggetto_esteso')));
    expect(valori.keys, isNot(contains('sedi')));
  });

  testWidgets('presa in carico: solo l\'oggetto esteso, anteprima del compatto, Crea senza presa → popup', (
    tester,
  ) async {
    final chiamate = await monta(tester, const PresaInCaricoPage(), stato: 'inviata');
    // si apre sulle proposte da prendere in carico
    expect(chiamate, contains('GET /api/v1/contratti/presa-in-carico'));
    await tester.tap(find.byKey(const ValueKey('presa-p1')));
    await tester.pumpAndSettle();
    expect(tester.widget<ListTile>(find.byKey(const ValueKey('presa-p1'))).selected, isTrue);
    expect(tester.widget<TextField>(find.byKey(const ValueKey('campo-oggetto_rup'))).readOnly, isTrue);
    final esteso = tester.widget<TextField>(find.byKey(const ValueKey('campo-oggetto_esteso')));
    expect(esteso.readOnly, isFalse);
    // precompilato con l'oggetto del RUP; il compatto è un'anteprima, non un campo
    expect(esteso.controller!.text, 'Sostituzione della caldaia della sede di prova');
    expect(find.byKey(const ValueKey('campo-oggetto_compatto')), findsNothing);
    expect(tester.widget<Text>(find.byKey(const ValueKey('anteprima-compatto'))).data, 'SostituzioneCaldaiaSede');
    await tester.enterText(find.byKey(const ValueKey('campo-oggetto_esteso')), 'Lavori PNRR all\'Ospedale di Faenza');
    await tester.pump();
    expect(tester.widget<Text>(find.byKey(const ValueKey('anteprima-compatto'))).data, 'LavoriPNRROspedaleFaenza');
    expect(find.textContaining('Note dell\'ufficio'), findsNothing);
    // i tre pulsanti
    for (final t in ['Prendi in carico', 'Assegna a collega', 'Crea contratto']) {
      expect(find.text(t), findsOneWidget);
    }
    expect(find.text('Assegna a'), findsNothing); // niente più menu
    await tester.tap(find.text('Crea contratto'));
    await tester.pumpAndSettle();
    expect(find.text(messaggioPrimaPrendi), findsOneWidget);
    await tester.tap(find.text('Ho capito'));
    await tester.pumpAndSettle();
    expect(chiamate.any((c) => c.endsWith('/crea-contratto')), isFalse);
    // Respingi vuole il motivo
    await tester.tap(find.text('Respingi'));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(FilledButton, 'Respingi'));
    await tester.pumpAndSettle();
    expect(find.text('Scrivi il motivo'), findsOneWidget);
    expect(chiamate.any((c) => c.endsWith('/respingi')), isFalse);
  });

  testWidgets('presa in carico: oggetto da confermare, poi Crea contratto senza corpo', (tester) async {
    final corpi = <String, Object?>{};
    final chiamate = await monta(
      tester,
      const PresaInCaricoPage(),
      stato: 'presa_in_carico',
      corpi: corpi,
      altri: {'assegnatario_id': 'u1', 'assegnatario_nome': 'Utente di prova', 'oggetto_confermato': false},
    );
    await tester.tap(find.byKey(const ValueKey('presa-p1')));
    await tester.pumpAndSettle();
    expect(find.text('Assegnata a Utente di prova'), findsOneWidget);
    await tester.tap(find.text('Crea contratto'));
    await tester.pumpAndSettle();
    expect(find.textContaining(messaggioConfermaOggetto), findsWidgets);
    await tester.tap(find.text('Ho capito'));
    await tester.pumpAndSettle();
    expect(chiamate.any((c) => c.endsWith('/crea-contratto')), isFalse);
    // Conferma oggetto: solo l'oggetto esteso
    await tester.tap(find.text('Conferma oggetto'));
    await tester.pumpAndSettle();
    expect(corpi['PUT /api/v1/contratti/proposte/p1/oggetti'], {
      'oggetto_esteso': 'Sostituzione della caldaia della sede di prova',
    });
    await tester.tap(find.text('Crea contratto'));
    await tester.pumpAndSettle();
    expect(find.text('Creare il contratto?'), findsOneWidget);
    await tester.tap(find.widgetWithText(FilledButton, 'Conferma').last);
    await tester.pumpAndSettle();
    expect(chiamate, contains('POST /api/v1/contratti/proposte/p1/crea-contratto'));
    expect(corpi['POST /api/v1/contratti/proposte/p1/crea-contratto'], isNull); // niente assegnatario
    expect(find.textContaining('26L20'), findsWidgets);
    expect(find.textContaining('01_DichiarazioneConflittoRUP_26L20.odt'), findsWidgets);
  });

  testWidgets('Assegna a collega: elenco con la sigla, chi non l\'ha non si sceglie', (tester) async {
    final corpi = <String, Object?>{};
    await monta(tester, const PresaInCaricoPage(), stato: 'inviata', corpi: corpi);
    await tester.tap(find.byKey(const ValueKey('presa-p1')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Assegna a collega'));
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('collega-u1')), findsNothing); // non io
    expect(tester.widget<ListTile>(find.byKey(const ValueKey('collega-u3'))).enabled, isFalse);
    await tester.tap(find.byKey(const ValueKey('collega-u2')));
    await tester.pumpAndSettle();
    expect(corpi['POST /api/v1/contratti/proposte/p1/assegna'], {'assegnatario_id': 'u2'});
    expect(find.text('Assegnata a Collega di prova'), findsOneWidget);
  });

  test('aiuti: oggetto compatto, numeri, CUP, assegnatari, errori del 422', () {
    expect(proponiCompatto('Sostituzione della caldaia di Riccione'), 'SostituzioneCaldaia');
    expect(proponiCompatto('Manutenzione è urgente'), 'ManutenzioneUrgente');
    expect(proponiCompatto('').isEmpty, isTrue);
    // come proponi_oggetto_compatto di common/contratti/proposte.py
    expect(proponiCompatto('Manutenzione del verde delle sedi di Ravenna'), 'ManutenzioneVerdeSedi');
    expect(proponiCompatto('Lavori PNRR all\'Ospedale di Faenza'), 'LavoriPNRROspedaleFaenza');
    expect(proponiCompatto('Città più già'), 'CittaPiuGia');
    expect(
      proponiCompatto('Lavori di rifacimento della copertura del padiglione principale dell\'Ospedale di prova'),
      'LavoriRifacimento',
    );
    expect(proponiCompatto('Elettrocardiografopolifunzionale portatile').length, 25);
    expect(numeroDaTesto('12.500,50'), 12500.5);
    expect(numeroDaTesto('12500.50'), 12500.5);
    expect(numeroDaTesto(''), isNull);
    expect(numeroDaTesto('dodici')!.isNaN, isTrue);
    expect(testoDaNumero(12500), '12500');
    expect(testoDaNumero('12500.5'), '12500,50');
    expect(cupValido('J12B12345678901'), isTrue);
    expect(cupValido('J12B1234567890'), isFalse);
    expect(
      etichettaAssegnatario({'id': 'u1', 'nome_completo': 'Utente di prova', 'sigla_contratti': 'UP'}),
      'Utente di prova · UP',
    );
    expect(siglaAssegnatario({'id': 'u2', 'nome_completo': 'Altro utente'}), isNull);
    expect(etichettaAssegnatario({'id': 'u2', 'nome_completo': 'Altro utente'}), 'Altro utente (senza sigla)');
    expect(scelteRiferimento(const {}, 'procedure', etichetteProcedure).first, (
      'affidamento_diretto',
      'Affidamento diretto',
    ));
    expect(
      scelteRiferimento(
        const {
          'procedure': [
            {'valore': 'aperta', 'etichetta': 'Aperta'},
          ],
        },
        'procedure',
        etichetteProcedure,
      ),
      [('aperta', 'Aperta')],
    );
    final e = ApiException(
      422,
      'x',
      corpo: {
        'detail': {
          'messaggio': 'x',
          'errori': {'cup': 'Formato non valido'},
        },
      },
    );
    expect(erroriProposta(e), {'cup': 'Formato non valido'});
    expect(erroriProposta(Exception('altro')), isEmpty);
  });
}
