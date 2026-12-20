import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/archivi/webhook.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// Archivi → Webhook: elenco con l'avviso delle copie notturne, indirizzo mascherato e inviato solo
/// se scritto, prova della connessione con i campi utente, mappatura, anteprima con la conferma
/// dell'invio delle e-mail (webhook esterno) e conteggi.
void main() {
  testWidgets('webhook Bitrix24: prova, mappatura e anteprima', (tester) async {
    tester.view.physicalSize = const Size(1400, 2400);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final w = <String, dynamic>{
      'id': 'w1', 'tipo': 'BITRIX24', 'nome': 'Portale Bitrix24', 'url_mascherato': 'https://portale.example.it/rest/7/••••••/',
      'url_impostato': true, 'portale': 'portale.example.it', 'attivo': false, 'esterno': true, 'automatica': false,
      'mappatura': {'entity_type_id': 1044, 'campi_rup': {'ufCrm13Rup': true, 'assignedById': true}, 'multipli': [],
                    'dominio': 'ausl.example.it'},
      'mappatura_problema': null, 'ultima_prova': null, 'prova': null,
    };
    final inviati = <String, Object?>{};
    final client = MockClient((r) async {
      Object? corpo = {'webhook': [w], 'avviso': 'AURA alimenta Bitrix24: le copie notturne lo fanno ogni notte.'};
      final p = r.url.path;
      if (r.method != 'GET') inviati['${r.method} $p'] = r.body.isEmpty ? null : jsonDecode(r.body);
      if (p == '/api/v1/archivi/webhook/w1/prova') {
        w
          ..['ultima_prova'] = '2026-12-08T10:00:00'
          ..['ultimo_esito'] = 'OK'
          ..['ultimo_messaggio'] = 'portale.example.it: utente del webhook Servizio AURA'
          ..['prova'] = {
            'portale': 'portale.example.it', 'utente': 'Servizio AURA', 'permessi': ['crm', 'user'], 'utenti_attivi': 40,
            'entita': [{'entity_type_id': 2, 'titolo': 'Trattative'}, {'entity_type_id': 1044, 'titolo': 'Contratti'}],
            'campi': [
              {'nome': 'assignedById', 'titolo': 'Responsabile', 'tipo': 'user', 'multiplo': false},
              {'nome': 'ufCrm13Rup', 'titolo': 'RUP', 'tipo': 'user', 'multiplo': false},
              {'nome': 'title', 'titolo': 'Nome', 'tipo': 'string', 'multiplo': false},
            ],
            'avvisi': [],
          };
        corpo = w;
      } else if (p == '/api/v1/archivi/webhook/w1') {
        corpo = w;
      } else if (p == '/api/v1/archivi/webhook/w1/giri' && r.method == 'POST') {
        corpo = {'id': 'g1', 'modalita': 'ANTEPRIMA', 'stato': 'IN_CODA'};
      } else if (p == '/api/v1/archivi/webhook/w1/giri') {
        corpo = {'giri': []};
      } else if (p == '/api/v1/archivi/webhook/giri/g1') {
        corpo = {
          'id': 'g1', 'modalita': 'ANTEPRIMA', 'stato': 'COMPLETATO', 'messaggio': '1 da aggiornare su 3 contratti',
          'conteggi': {'da_aggiornare': 1, 'allineato': 1, 'rup_non_in_bitrix': 1},
          'righe': [
            {'contratto_id': 1, 'codice': '25L07', 'elemento_id': 101, 'titolo_bitrix': '25L07', 'stato': 'da_aggiornare',
             'rup_email': 'paolo.bianco@ausl.example.it', 'utente_nome': 'Paolo Bianco', 'campi': ['ufCrm13Rup']},
          ],
        };
      }
      return http.Response(jsonEncode(corpo), 200, headers: {'content-type': 'application/json'});
    });
    await tester.pumpWidget(Provider<ApiClient>.value(
      value: ApiClient('http://prova', client: client),
      child: const MaterialApp(home: Scaffold(body: WebhookPanel())),
    ));
    await tester.pumpAndSettle();
    expect(find.textContaining('copie notturne lo fanno'), findsOneWidget);
    expect(find.text('Indirizzo: https://portale.example.it/rest/7/••••••/'), findsOneWidget);
    expect(find.text('Responsabile'), findsOneWidget); // campi predefiniti anche prima della prova

    // 20/12/2026: «Salva indirizzo» con la casella vuota non invia nulla (non cancella l'indirizzo salvato)
    await tester.tap(find.text('Salva indirizzo'));
    await tester.pumpAndSettle();
    expect(inviati.containsKey('PUT /api/v1/archivi/webhook/w1'), isFalse);
    expect(find.textContaining("quello salvato resta com'è"), findsOneWidget);
    ScaffoldMessenger.of(tester.element(find.byType(WebhookPanel))).removeCurrentSnackBar();
    await tester.pumpAndSettle();

    await tester.tap(find.text('Prova connessione'));
    await tester.pumpAndSettle();
    expect(inviati['POST /api/v1/archivi/webhook/w1/prova'], {'entity_type_id': 1044});
    expect(find.textContaining('utente del webhook: Servizio AURA'), findsOneWidget);
    expect(find.text('Contratti (1044)'), findsOneWidget);

    // mappatura: si toglie il Responsabile e si salva
    await tester.tap(find.widgetWithText(CheckboxListTile, 'Responsabile'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Salva mappatura'));
    await tester.pumpAndSettle();
    final mappatura = (inviati['PUT /api/v1/archivi/webhook/w1'] as Map)['mappatura'] as Map;
    expect(mappatura['campi_rup'], {'ufCrm13Rup': true, 'assignedById': false});
    expect(mappatura['entity_type_id'], 1044);

    // anteprima: webhook esterno, prima la conferma dell'invio delle e-mail
    await tester.tap(find.text('Anteprima'));
    await tester.pumpAndSettle();
    expect(find.text('Invio verso Bitrix24'), findsOneWidget);
    await tester.tap(find.text('Conferma'));
    await tester.pump();
    await tester.pump(const Duration(seconds: 3));
    await tester.pumpAndSettle();
    expect(inviati['POST /api/v1/archivi/webhook/w1/giri'], {'modalita': 'anteprima', 'conferma_uscita': true});
    expect(find.text('Da aggiornare: 1'), findsOneWidget);
    expect(find.text('RUP non in Bitrix24: 1'), findsOneWidget);
    expect(find.textContaining('Paolo Bianco'), findsOneWidget);
    // applica: disattivato finché il webhook non è attivo
    final applica = tester.widget<FilledButton>(find.ancestor(of: find.text('Applica'), matching: find.byWidgetPredicate((x) => x is FilledButton)));
    expect(applica.onPressed, isNull);
  });
}
