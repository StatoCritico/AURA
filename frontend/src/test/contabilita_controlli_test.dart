// Controlli di un computo: prezzi, altro prezzario, TOL e categorie SOA, anche a 360 px e in sola consultazione.
import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/contabilita/bozza.dart';
import 'package:atti_pa/ui/contabilita/comune.dart';
import 'package:atti_pa/ui/contabilita/computi_cambio.dart';
import 'package:atti_pa/ui/contabilita/computi_file.dart';
import 'package:atti_pa/ui/contabilita/computi_prezzi.dart';
import 'package:atti_pa/ui/contabilita/computi_soa.dart';
import 'package:atti_pa/ui/contabilita/computi_tol.dart';
import 'package:atti_pa/ui/permessi.dart';
import 'package:atti_pa/ui/scarica_tabella.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

typedef Dati = Map<String, dynamic>;
const _k = '/api/v1/contabilita', _ver = '$_k/computi-verifiche/file/f1', _tol = '$_k/computi-tol/file/f1';
const _computo = (oggetto: 'file', id: 'f1', titolo: 'Ambulatori di prova', contratto: 1);

final Dati _prezzari = {
  'prezzari': [{'id': 'p1', 'nome': 'Elenco 2026', 'anno': 2026}, {'id': 'p0', 'nome': 'Elenco 2025', 'anno': 2025}],
  'predefinito': 'p1', 'perche': 'Prezzario del contratto', 'del_computo': null, //
};
final Dati _prezzi = {
  'titolo': 'x', 'prezzario': {'id': 'p1', 'nome': 'Elenco 2026', 'validita': {'stato': 'vigente', 'messaggio': 'Valido fino al 31/12/2026'}}, 'totale': '1100.00',
  'ribasso': {'percentuale': '12.5', 'articoli': 9, 'confrontati': 10}, 'avvisi': ['Avviso di prova'],
  'riepilogo': [
    {'esito': 'prezzo', 'nome': 'Prezzo diverso', 'articoli': 1, 'importo': '100.00', 'percentuale': '9.09', 'effetto': '20.00'},
    {'esito': 'uguale', 'nome': 'Prezzo uguale', 'articoli': 1, 'importo': '1000.00', 'percentuale': '90.91', 'effetto': '0'},
  ],
  'righe': [
    {'codice': 'A1', 'descrizione': 'Scavo', 'um': 'm³', 'prezzo': '10', 'quantita': '10', 'importo': '100.00', 'esito': 'prezzo', 'nome_esito': 'Prezzo diverso', 'prezzo_prezzario': '8', 'um_prezzario': 'm³',
      'differenza': '2', 'percentuale': '25.00', 'effetto': '20.00', 'note': 'il prezzo è quello di «Elenco 2025»'},
    {'codice': 'B1', 'descrizione': 'Muratura', 'um': 'm²', 'prezzo': '50', 'quantita': '20', 'importo': '1000.00', 'esito': 'uguale', 'nome_esito': 'Prezzo uguale', 'prezzo_prezzario': '50', 'um_prezzario': 'm²',
      'differenza': '0', 'percentuale': '0.00', 'effetto': '0', 'note': ''},
  ],
};
final _c1 = 'a' * 64, _c2 = 'b' * 64;

Dati _articolo(String chiave, String codice, String testo, {String? valore, String? proposta, int versione = 0}) => {
      'chiave': chiave, 'codice': codice, 'descrizione': testo, 'um': 'm', 'capitolo': 'Impianti', 'categorie': ['Piano terra'], 'voci': [1], 'importo': '500.00', 'sicurezza': false, //
      'valore': valore, 'proprio': valore, 'versione': versione, 'proposta': proposta == null ? null : {'valore': proposta, 'origine': 'regola', 'motivo': 'la voce dice «quadro»'}, //
    };

Dati _tolDati({bool completa = false}) => {
      'valori': {'14': 'TOL.14 Impianti elettrici', '15': 'TOL.15 Impianti meccanici'}, 'mesi': ['2026-04', '2026-05', '2026-06'], 'sal': [{'id': 's2', 'numero': 2}], //
      'articoli': [_articolo(_c1, 'E1', 'Quadro elettrico', valore: completa ? '14' : null, proposta: completa ? null : '14', versione: completa ? 1 : 0),
        _articolo(_c2, 'M1', 'Lavorazione ignota', valore: completa ? '15' : null)],
      'categorie': [{'chiave': 'c' * 64, 'nome': 'Piano terra', 'valore': null, 'versione': 0}],
      'scomposizione': {
        'righe': [if (completa) ...[{'tol': 14, 'nome': 'TOL.14 Impianti elettrici', 'importo': '500.00', 'peso': '50.00', 'esclusa': false}, {'tol': 15, 'nome': 'TOL.15 Impianti meccanici', 'importo': '500.00', 'peso': '50.00', 'esclusa': false}]],
        'totale': '1000.00', 'somma_pesi': completa ? '100.00' : '0', 'completa': completa, 'avvisi': [if (!completa) 'Voci senza TOL: 2'], //
      },
    };
final Dati _pesi = {
  'metodo': 'C', 'problemi': [], 'pronti': true, 'sal': {'id': 's2', 'numero': 2, 'precedente': 1, 'importo_periodo': '300.00', 'totale': '310.00'},
  'indici': [{'nome': 'TOL.14 Impianti elettrici', 'peso': '50.00', 'peso_sal': '100.00', 'base': '106.7', 'periodo': ['108.2']}, {'nome': 'TOL.15 Impianti meccanici', 'peso': '50.00', 'peso_sal': '0', 'base': '105.5', 'periodo': ['108.8']}],
  'sintetico': [{'mese': '2026-04', 'indice': '100.000'}],
};
Dati _soa({bool completo = true}) => {
      'valori': {'OG1': 'OG1 Edifici', 'OS30': 'OS30 Impianti elettrici'}, 'articoli': [_articolo(_c1, 'E1', 'Quadro elettrico', valore: 'OS30', versione: 1), _articolo(_c2, 'M1', 'Muro', proposta: 'OG1')], //
      'categorie': [{'chiave': 'c' * 64, 'nome': 'Piano terra', 'valore': null, 'versione': 0}],
      'prospetto': {
        'completo': completo, 'lavori': '900.00', 'sicurezza': '100.00', 'totale': '1000.00', 'manodopera': '300.00', 'manodopera_percentuale': '33.33', 'importo_senza_incidenza': '50.00', 'avvisi': ['Avviso SOA'], 'fonte': 'Norme',
        'righe': [
          {'codice': 'OG1', 'nome': 'Edifici', 'ruolo': 'prevalente', 'nome_ruolo': 'Prevalente', 'lavori': '700.00', 'sicurezza': '80.00', 'totale': '780.00', 'percentuale': '78.00', 'manodopera': '200.00', 'manodopera_percentuale': '30.00', 'qualificazione': 'x'},
          {'codice': 'OS30', 'nome': 'Elettrici', 'ruolo': 'scorporabile', 'nome_ruolo': 'Scorporabile', 'lavori': '180.00', 'sicurezza': '19.00', 'totale': '199.00', 'percentuale': '19.90', 'manodopera': null, 'manodopera_percentuale': null, 'qualificazione': 'y'},
          {'codice': 'OS1', 'nome': 'Terra', 'ruolo': 'assorbita', 'nome_ruolo': 'Sotto le soglie', 'lavori': '20.00', 'sicurezza': '1.00', 'totale': '21.00', 'percentuale': '2.10', 'manodopera': null, 'manodopera_percentuale': null, 'qualificazione': 'z'},
        ],
      },
    };

Dati _piano(Dati corpo) {
  final scelte = corpo['scelte'] as Map;
  final presa = scelte[_c1] == 7;
  return {
    'prezzario': {'id': 'p0', 'nome': 'Elenco 2025'}, 'versione': null, 'totale': '100.00', 'totale_nuovo': presa ? '130.00' : '110.00', 'differenza': presa ? '30.00' : '10.00', //
    'conteggi': {'applicata': 1, 'da_decidere': presa ? 0 : 1, 'vecchio': 0}, 'stati': {'applicata': 'Prezzo nuovo', 'da_decidere': 'Da decidere', 'vecchio': 'Resta il prezzo vecchio'},
    'categorie': [{'nome': 'A', 'prima': '50.00', 'dopo': '60.00', 'differenza': '10.00'}, {'nome': '', 'prima': '50.00', 'dopo': '50.00', 'differenza': '0'}], 'avvisi': ['Il computo usa più prezzari'],
    'righe': [
      {'chiave': _c1, 'codice': 'Z1', 'descrizione': 'Intonaco', 'um': 'm²', 'prezzo': '5', 'importo': '50.00', 'importo_nuovo': '50.00', 'differenza': '0', 'stato': presa ? 'applicata' : 'da_decidere', 'metodo': 'descrizione',
        'motivo': 'Il codice non è nel prezzario scelto', 'nuova': {'id': 7, 'codice': 'N7', 'descrizione': 'Intonaco civile', 'um': 'm²', 'prezzo': '7'},
        'candidati': [{'id': 7, 'codice': 'N7', 'descrizione': 'Intonaco civile', 'um': 'm²', 'prezzo': '7', 'somiglianza': 88, 'um_uguale': true}]},
      {'chiave': _c2, 'codice': 'A1', 'descrizione': 'Scavo', 'um': 'm³', 'prezzo': '5', 'importo': '50.00', 'importo_nuovo': '60.00', 'differenza': '10.00', 'stato': 'applicata', 'metodo': 'codice', 'motivo': '',
        'nuova': {'id': 8, 'codice': 'A1', 'descrizione': 'Scavo', 'um': 'm³', 'prezzo': '6'}, 'candidati': []},
    ],
  };
}

Dati _corpo(http.BaseRequest r) => jsonDecode((r as http.Request).body) as Dati;

Future<List<http.BaseRequest>> _apri(WidgetTester tester, Widget Function(ApiClient api) pagina, {double larghezza = 1280, bool sola = false, bool soaCompleto = true, Dati? prezzari}) async {
  tester.view.physicalSize = Size(larghezza, larghezza < 500 ? 780 : 1600);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  PermessoScheda.azzera();
  final richieste = <http.BaseRequest>[];
  final client = MockClient((r) async {
    richieste.add(r);
    final Object risposta = switch ('${r.method} ${r.url.path}') {
      'GET $_ver/prezzari' => prezzari ?? _prezzari,
      'GET $_ver/prezzi' => _prezzi,
      'POST $_ver/cambio' => _piano(_corpo(r)),
      'POST $_ver/cambio/crea' => {'id': 'b9', 'titolo': 'Nuovo', 'totale': '130.00', 'da_verificare': 1},
      'GET $_tol' => _tolDati(),
      'PUT $_tol' => _tolDati(completa: true),
      'POST $_tol/modello' => {'proposte': {_c2: {'valore': '15', 'origine': 'modello', 'motivo': 'proposta dal modello'}}, 'chieste': 1, 'rimaste': 0, 'avviso': null},
      'GET $_tol/pesi' => _pesi,
      'GET $_ver/soa' || 'PUT $_ver/soa' => _soa(completo: soaCompleto),
      'GET $_k/file/f1' => {'id': 'f1', 'titolo': 'Ambulatori di prova', 'nome_file': 'a.xpwe', 'contratto_id': 1, 'avvisi': [], 'riepilogo': {'totale': '1', 'numero_voci': 1, 'categorie': [], 'capitoli': [], 'pesanti': []}},
      'GET $_k/file/f1/voci' => {'voci': [], 'totale_voci': 0, 'importo': '0', 'per_pagina': 100},
      'GET $_k/revisioni/regole' => {'regole': []},
      _ => <String, dynamic>{},
    };
    return http.Response(jsonEncode(risposta), 200, headers: {'content-type': 'application/json; charset=utf-8'});
  });
  await tester.pumpWidget(const SizedBox());
  await tester.pumpWidget(MultiProvider(
    providers: [Provider<ApiClient>(create: (_) => ApiClient('http://x', client: client)), ChangeNotifierProvider(create: (_) => ContrattoScelto())],
    child: MaterialApp(home: Scaffold(body: PermessoScheda(soloConsultazione: sola, voce: 'contabilita.computi', child: Builder(builder: (c) => pagina(c.read<ApiClient>()))))),
  ));
  await tester.pumpAndSettle();
  return richieste;
}

void main() {
  testWidgets('le quattro finestre stanno a 360 px, si scaricano e aprono i gruppi', (tester) async {
    for (final f in <Widget Function(ApiClient)>[
      (a) => FinestraPrezzi(api: a, computo: _computo),
      (a) => FinestraCambio(api: a, computo: _computo),
      (a) => FinestraTol(api: a, computo: _computo),
      (a) => FinestraSoa(api: a, computo: _computo),
      (a) => FinestraUsaTol(api: a, computo: _computo, dati: _tolDati(completa: true)),
    ]) {
      await _apri(tester, f, larghezza: 360);
      expect(tester.takeException(), isNull);
    }
    await _apri(tester, (a) => FinestraTol(api: a, computo: _computo));
    expect(find.byType(ScaricaTabella), findsWidgets);
  });

  testWidgets('prezzi: parte dal prezzario del contratto, dice il ribasso, filtra per esito', (tester) async {
    final r = await _apri(tester, (a) => FinestraPrezzi(api: a, computo: _computo));
    expect(r.last.url.queryParameters['prezzario_id'], 'p1');
    expect(find.byKey(const ValueKey('ribasso')), findsOneWidget);
    expect(find.textContaining('Muratura'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('esito-prezzo')));
    await tester.pumpAndSettle();
    expect(find.textContaining('Muratura'), findsNothing);
    expect(find.textContaining('Scavo'), findsOneWidget);
  });

  testWidgets('senza prezzari si dice dove importarli', (tester) async {
    final vuoto = {'prezzari': [], 'predefinito': null, 'del_computo': null};
    await _apri(tester, (a) => FinestraPrezzi(api: a, computo: _computo), prezzari: vuoto);
    expect(find.textContaining('importane uno'), findsOneWidget);
    await _apri(tester, (a) => FinestraCambio(api: a, computo: _computo), prezzari: vuoto);
    expect(find.textContaining('importalo'), findsOneWidget);
  });

  testWidgets('altro prezzario: proposte da accettare, ricalcolo, bozza nuova con il totale dell\'anteprima', (tester) async {
    final r = await _apri(tester, (a) => FinestraCambio(api: a, computo: _computo));
    await tester.tap(find.byType(DropdownButtonFormField<String?>));
    await tester.pumpAndSettle();
    await tester.tap(find.textContaining('Elenco 2025').last);
    await tester.pumpAndSettle();
    expect(find.text('100,00 €  →  110,00 €'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('accetta-proposte')));
    await tester.pumpAndSettle();
    expect(_corpo(r.last)['scelte'], {_c1: 7});
    expect(_corpo(r.last)['soglia'], 0.75);
    expect(find.text('100,00 €  →  130,00 €'), findsOneWidget);
    // una scelta a mano blocca la creazione finché non si ricalcola
    await tester.tap(find.byKey(ValueKey('scegli-$_c2')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Resta il prezzo vecchio').last);
    await tester.pumpAndSettle();
    expect(tester.widget<FilledButton>(find.byKey(const ValueKey('cambio-crea'))).onPressed, isNull);
    await tester.tap(find.byKey(const ValueKey('ricalcola')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('cambio-crea')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('cambio-ok')));
    await tester.pumpAndSettle();
    final corpo = _corpo(r.last);
    expect((r.last.url.path, corpo['totale_atteso']), ('$_ver/cambio/crea', '130.00'));
    expect(corpo['scelte'], {_c1: 7, _c2: 0});
  });

  testWidgets('TOL: conferma delle proposte, modello, scelta a mano', (tester) async {
    final r = await _apri(tester, (a) => FinestraTol(api: a, computo: _computo));
    expect(find.textContaining('Nessuna voce confermata'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('chiedi-modello')));
    await tester.pumpAndSettle();
    expect(find.text('Conferma le proposte (2)'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('conferma-tutte')));
    await tester.pumpAndSettle();
    expect(_corpo(r.last)['righe'], [
      {'ambito': 'articolo', 'chiave': _c1, 'valore': '14', 'versione': 0, 'origine': 'regola'},
      {'ambito': 'articolo', 'chiave': _c2, 'valore': '15', 'versione': 0, 'origine': 'modello'},
    ]);
    expect(find.text('Somma dei pesi: 100,00%'), findsOneWidget);
    await tester.tap(find.byKey(ValueKey('voce-$_c1')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('valore-15')));
    await tester.pumpAndSettle();
    expect((_corpo(r.last)['righe'] as List).single, {'ambito': 'articolo', 'chiave': _c1, 'valore': '15', 'versione': 1, 'origine': 'manuale'});
  });

  testWidgets('i pesi arrivano nella revisione dei prezzi già compilata', (tester) async {
    await _apri(tester, (a) => FinestraUsaTol(api: a, computo: _computo, dati: _tolDati(completa: true)));
    await tester.tap(find.byKey(const ValueKey('apri-revisione')));
    await tester.pumpAndSettle();
    final testi = [for (final t in tester.widgetList<TextField>(find.byType(TextField))) t.controller?.text];
    expect(testi, containsAll(['300,00', 'TOL.14 Impianti elettrici', '50,00', '100,00', '106,7', '108,2', '2']));
    expect(tester.widget<FilterChip>(find.byKey(const ValueKey('tabella-c'))).selected, isTrue);
  });

  testWidgets('SOA: una categoria intera e la bozza in Nuovi affidamenti', (tester) async {
    final r = await _apri(tester, (a) => FinestraSoa(api: a, computo: _computo));
    await tester.tap(find.byKey(const ValueKey('assegna-gruppo-Piano terra')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('valore-OG1')));
    await tester.pumpAndSettle();
    expect((_corpo(r.last)['righe'] as List).single, {'ambito': 'categoria', 'chiave': 'c' * 64, 'valore': 'OG1', 'versione': 0, 'origine': 'manuale'});
    await tester.tap(find.byKey(const ValueKey('porta-affidamento')));
    await tester.pumpAndSettle();
    expect(find.textContaining('50,00 €'), findsWidgets);  // le voci senza incidenza si dicono
    await tester.tap(find.byType(FilledButton).last);
    await tester.pumpAndSettle();
    final c = _corpo(r.last);
    expect(r.last.url.path, '/api/v1/contratti/proposte');
    expect((c['importo_base'], c['oneri_sicurezza'], c['manodopera_euro'], c['oneri_inclusi']), ('900.00', '100.00', '300.00', false));
    expect(c['soa_categorie'], ['OG1', 'OS30']);
    // con il prospetto incompleto non si porta nulla
    await _apri(tester, (a) => FinestraSoa(api: a, computo: _computo), soaCompleto: false);
    expect(tester.widget<ButtonStyleButton>(find.byKey(const ValueKey('porta-affidamento'))).onPressed, isNull);
  });

  testWidgets('sola consultazione: si guarda e non si conferma', (tester) async {
    final r = await _apri(tester, (a) => FinestraTol(api: a, computo: _computo), sola: true);
    await tester.tap(find.byKey(const ValueKey('conferma-tutte')), warnIfMissed: false);
    await tester.tap(find.byKey(ValueKey('voce-$_c1')));
    await tester.pumpAndSettle();
    expect(r.where((x) => x.method != 'GET'), isEmpty);
    expect(find.byKey(const ValueKey('valore-15')), findsNothing);
  });

  testWidgets('il menu «Controlli e gara» è nella scheda del file e della bozza', (tester) async {
    await _apri(tester, (a) => FinestraFile(api: a, fileId: 'f1'), larghezza: 360);
    await tester.tap(find.byKey(const ValueKey('controlli')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Controlla i prezzi'));
    await tester.pumpAndSettle();
    expect(find.byType(FinestraPrezzi), findsOneWidget);
    expect(tester.takeException(), isNull);
    final bozza = {'id': 'b1', 'titolo': 'Prova', 'versione': 1, 'totale': '1', 'prezzario': 'E', 'contratto_id': null, 'avvisi': [], 'importi': [], 'voci': [{'voce_id': 1, 'codice': 'A', 'descrizione': 'a', 'prezzo': '1', 'misure': []}]};
    await _apri(tester, (a) => FinestraBozza(api: a, bozza: bozza), larghezza: 360);
    expect(tester.widget<ButtonStyleButton>(find.byKey(const ValueKey('controlli'))).onPressed, isNotNull);
    expect(tester.takeException(), isNull);
  });

  testWidgets('la X di una bozza modificata chiede conferma', (tester) async {
    final bozza = {'id': 'b1', 'titolo': 'Prova', 'versione': 1, 'totale': '1', 'prezzario': 'E', 'contratto_id': null, 'avvisi': [], 'importi': [], //
      'voci': [for (final c in ['A', 'B']) {'voce_id': 1, 'codice': c, 'descrizione': c, 'prezzo': '1', 'misure': []}]};
    await _apri(tester, (a) => Builder(builder: (c) => TextButton(onPressed: () => showDialog<bool>(context: c, builder: (_) => FinestraBozza(api: a, bozza: bozza)), child: const Text('apri'))));
    await tester.tap(find.text('apri'));
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('Altre azioni').first);
    await tester.pumpAndSettle();
    await tester.tap(find.text('Togli'));
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('Chiudi'));
    await tester.pumpAndSettle();
    expect(find.text('Modifiche non salvate'), findsOneWidget);
  });
}
