// Capoversi «da verificare» (22/12/2026): gialli con la nota finché chi compila non preme «Verificato».
import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/bozze/bozza_editor_page.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

// bozza di prova come la restituisce l'API (Valutazione.riepilogo): prima e dopo la conferma
const _bozze = r'''[{"id": "b1", "oggetto": "Prova", "tipologia_atto": "DETERMINA", "modello": {"id": "m", "codice": "PROVA", "versione": 1, "titolo": "Prova", "provvedimento": "Determinazione", "formula_dispositivo": "DETERMINA", "foglio": false}, "risposte": {"importo": "10"}, "valori": {"oggetto": "prova"}, "personalizzazioni": {"testi": {}}, "riferimenti": [], "stato": {"domande": [{"id": "importo", "testo": "Importo", "tipo": "importo", "opzioni": null, "descrizioni": null, "aiuto": null, "messaggio_blocco": null, "risposta": "10", "mancante": false, "suggerimento": null}, {"id": "caratteristiche", "testo": "Caratteristiche", "tipo": "scelta_multipla", "opzioni": null, "descrizioni": null, "aiuto": null, "messaggio_blocco": null, "risposta": null, "mancante": false, "suggerimento": null}], "blocchi": [], "domande_complete": true, "fasi": [{"numero": 1, "titolo": "Preambolo", "descrizione": null, "formula": null, "premessa": null, "numerazione": null, "sezioni": [{"titolo": "Visti", "formula": null, "aiuto": null, "riferimenti_libreria": false, "oggetto": false, "capoversi": [{"id": "visto_base", "testo": "il Codice;", "personalizzato": false, "facoltativo": false, "incluso_predefinito": true, "escluso": false, "modificabile": true, "verifica": null, "aiuto": null, "norme": [], "fonte": null, "campi": [], "segmenti": [{"testo": "il Codice;"}]}, {"id": "delibera", "testo": "la delibera 1/2020 su prova;", "personalizzato": false, "facoltativo": false, "incluso_predefinito": true, "escluso": false, "modificabile": true, "verifica": "Verifica che sia ancora valida", "aiuto": null, "norme": [], "fonte": null, "campi": ["oggetto"], "segmenti": [{"testo": "la delibera 1/2020 su "}, {"testo": "prova", "segnaposto": "{{oggetto}}"}, {"testo": ";"}]}]}], "campi": [{"nome": "oggetto", "etichetta": "Oggetto", "tipo": "testo", "obbligatorio": true, "aiuto": null, "fonte": "utente", "sottocampi": null, "minimo": null, "valore": "prova", "impostato": true, "proposto": null, "origine": null, "mancante": false, "errore": null}], "completa": true}], "completa": true}}, {"id": "b1", "oggetto": "Prova", "tipologia_atto": "DETERMINA", "modello": {"id": "m", "codice": "PROVA", "versione": 1, "titolo": "Prova", "provvedimento": "Determinazione", "formula_dispositivo": "DETERMINA", "foglio": false}, "risposte": {"importo": "10"}, "valori": {"oggetto": "prova"}, "personalizzazioni": {"testi": {"delibera": "la delibera 1/2020 su {{oggetto}};"}}, "riferimenti": [], "stato": {"domande": [{"id": "importo", "testo": "Importo", "tipo": "importo", "opzioni": null, "descrizioni": null, "aiuto": null, "messaggio_blocco": null, "risposta": "10", "mancante": false, "suggerimento": null}, {"id": "caratteristiche", "testo": "Caratteristiche", "tipo": "scelta_multipla", "opzioni": null, "descrizioni": null, "aiuto": null, "messaggio_blocco": null, "risposta": null, "mancante": false, "suggerimento": null}], "blocchi": [], "domande_complete": true, "fasi": [{"numero": 1, "titolo": "Preambolo", "descrizione": null, "formula": null, "premessa": null, "numerazione": null, "sezioni": [{"titolo": "Visti", "formula": null, "aiuto": null, "riferimenti_libreria": false, "oggetto": false, "capoversi": [{"id": "visto_base", "testo": "il Codice;", "personalizzato": false, "facoltativo": false, "incluso_predefinito": true, "escluso": false, "modificabile": true, "verifica": null, "aiuto": null, "norme": [], "fonte": null, "campi": [], "segmenti": [{"testo": "il Codice;"}]}, {"id": "delibera", "testo": "la delibera 1/2020 su prova;", "personalizzato": false, "facoltativo": false, "incluso_predefinito": true, "escluso": false, "modificabile": true, "verifica": null, "aiuto": null, "norme": [], "fonte": null, "campi": ["oggetto"], "segmenti": [{"testo": "la delibera 1/2020 su "}, {"testo": "prova", "segnaposto": "{{oggetto}}"}, {"testo": ";"}]}]}], "campi": [{"nome": "oggetto", "etichetta": "Oggetto", "tipo": "testo", "obbligatorio": true, "aiuto": null, "fonte": "utente", "sottocampi": null, "minimo": null, "valore": "prova", "impostato": true, "proposto": null, "origine": null, "mancante": false, "errore": null}], "completa": true}], "completa": true}}]''';

void main() {
  testWidgets('giallo con la nota, tolto da «Verificato»', (tester) async {
    tester.view.physicalSize = const Size(1800, 1600);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final bozze = jsonDecode(_bozze) as List;
    Map? inviato;
    http.Response json(Object o) => http.Response.bytes(utf8.encode(jsonEncode(o)), 200, headers: {'content-type': 'application/json'});
    final client = MockClient((r) async {
      if (!r.url.path.endsWith('/bozze/b1')) return json(r.url.path.endsWith('s') ? [] : {});
      if (r.method == 'PUT') inviato = jsonDecode(r.body) as Map;
      return json(bozze[inviato == null ? 0 : 1] as Object);
    });
    await tester.pumpWidget(Provider<ApiClient>.value(
      value: ApiClient('', client: client),
      child: const MaterialApp(home: Scaffold(body: BozzaEditorPage(bozzaId: 'b1'))),
    ));
    await tester.pumpAndSettle();
    expect(find.text('Da verificare: Verifica che sia ancora valida'), findsOneWidget);
    await tester.tap(find.byKey(const Key('verificato-delibera')));
    await tester.pumpAndSettle();
    expect((inviato!['personalizzazioni'] as Map)['testi'], {'delibera': 'la delibera 1/2020 su {{oggetto}};'});
    expect(find.byKey(const Key('da-verificare-delibera')), findsNothing);
    expect(find.text('Testo riscritto'), findsNothing);
  });
}
